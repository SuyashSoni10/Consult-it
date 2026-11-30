"""Checks that need more than one document.

`CarePlanTemplate` checks itself on load. These functions compare documents with each other
and return a list of problems (empty when valid), so a whole library can be reported in one
pass:

- a plan against the shared vocabulary
- a plan against the source registry, including whether quoted text is really in the PDF
- a patient's plan against their profile and the template it pins

`review_queue()` lists what a clinician still has to do before a plan can be approved.
"""

from .common import Applicability, Reviewable, TimePoint, iter_models
from .criteria import CHANGE_OPS, THRESHOLD_OPS, TREND_OPS, Observation, Op, Unresolved
from .patient_plan import OverrideAction, PatientCarePlan, PatientProfile
from .sources import ConditionStatus, DocumentText, SourceRegistry
from .template import (
    CarePlanTemplate,
    CheckInQuestion,
    ClarifyingQuestion,
    GuidanceItem,
    HomeProcedure,
    MedicationRule,
    PlanStatus,
    ScheduledCareEvent,
    SymptomRule,
    Tier,
)
from .vocabulary import (
    ClinicalParameter,
    ClinicalVocabulary,
    ParameterStatus,
    ValueType,
)

NUMERIC_OPS = THRESHOLD_OPS | TREND_OPS | CHANGE_OPS | {Op.EQ, Op.NE, Op.BETWEEN}
OPS_FOR_TYPE: dict[ValueType, frozenset[Op]] = {
    ValueType.NUMBER: NUMERIC_OPS,
    ValueType.COUNT: NUMERIC_OPS,
    ValueType.SCALE: NUMERIC_OPS,
    ValueType.BOOLEAN: frozenset({Op.PRESENT, Op.ABSENT}),
    ValueType.CATEGORY: frozenset({Op.EQ, Op.NE, Op.IN}),
}


# ------------------------------------------------------------------ plan vs vocabulary


def check_template_against_vocabulary(plan: CarePlanTemplate, vocab: ClinicalVocabulary) -> list[str]:
    params = vocab.parameters_by_id
    approved = plan.status is PlanStatus.APPROVED
    problems: list[str] = []

    def known(path: str, pid: str | None) -> None:
        if pid is None:
            return
        if pid not in params:
            problems.append(f"{path}: unknown parameter `{pid}`")
        elif approved and params[pid].status is ParameterStatus.PROPOSED:
            problems.append(f"{path}: parameter `{pid}` is only proposed; approve it in the vocabulary first")

    for path, m in iter_models(plan):
        if isinstance(m, Observation):
            known(path, m.parameter)
            if m.parameter in params:
                problems += _check_observation(path, m, params[m.parameter])
        elif isinstance(m, CheckInQuestion | ClarifyingQuestion | Unresolved):
            known(path, m.parameter)
        elif isinstance(m, HomeProcedure):
            for pid in m.records:
                known(f"{path}.records", pid)
        elif isinstance(m, Applicability):
            for c in m.comorbidities_any + m.comorbidities_none:
                if c not in vocab.comorbidity_ids:
                    problems.append(f"{path}: unknown comorbidity `{c}`")
            for d in m.prescribed_drug_classes_any + m.prescribed_drug_classes_none:
                if d not in vocab.drug_class_ids:
                    problems.append(f"{path}: unknown drug class `{d}`")
        elif isinstance(m, MedicationRule):
            for d in m.drug_classes:
                if d not in vocab.drug_class_ids:
                    problems.append(f"{path}: unknown drug class `{d}`")
    return problems


def _check_observation(path: str, obs: Observation, param: ClinicalParameter) -> list[str]:
    where = f"{path} ({obs.parameter})"
    t = param.value_type
    if obs.op not in OPS_FOR_TYPE[t]:
        return [f"{where}: `{obs.op}` can't be used on a {t} parameter"]
    if obs.op is Op.NOT_IMPROVING and param.worse_when is None:
        return [f"{where}: `not_improving` needs `worse_when` on the parameter"]

    if t is ValueType.CATEGORY:
        allowed = {c.id for c in param.categories}
        bad = [v for v in [obs.value, *obs.values] if v is not None and v not in allowed]
        return [f"{where}: unknown categories {bad}"] if bad else []

    numbers = [v for v in (obs.value, obs.value_high) if isinstance(v, int | float)]
    if obs.value is not None and not numbers:
        return [f"{where}: needs a numeric value"]
    is_change = obs.op in CHANGE_OPS
    if t is ValueType.NUMBER and numbers and obs.unit is None and not obs.percent:
        return [f"{where}: give a `unit` (e.g. `{param.unit}`) so the threshold is unambiguous"]
    if t is ValueType.SCALE and param.scale:
        lo, hi = param.scale.min, param.scale.max
        if is_change:
            return [
                f"{where}: a change of {v:g} is more than the whole {lo}-{hi} scale" for v in numbers if v > hi - lo
            ]
        return [f"{where}: {v:g} is outside the {lo}-{hi} scale" for v in numbers if not lo <= v <= hi]
    if obs.percent:
        return []
    try:
        canonical = [param.to_canonical(v, obs.unit, difference=is_change) for v in numbers]
    except ValueError as exc:
        return [f"{where}: {exc}"]
    if param.plausible and not is_change:
        lo, hi = param.plausible.min, param.plausible.max
        return [
            f"{where}: {v:g} {param.unit} is outside the plausible range"
            for v in canonical
            if (lo is not None and v < lo) or (hi is not None and v > hi)
        ]
    return []


# ------------------------------------------------------------------ plan vs source registry


def check_template_against_sources(
    plan: CarePlanTemplate, registry: SourceRegistry, text: DocumentText | None = None
) -> list[str]:
    """Check source documents and, when `text` is given, that every quote is really in its document."""
    problems: list[str] = []
    condition = registry.conditions_by_id.get(plan.condition.catalog_id)
    if condition is None:
        problems.append(f"condition.catalog_id: `{plan.condition.catalog_id}` is not in the source registry")
    elif condition.status is ConditionStatus.SKIPPED:
        problems.append(f"condition.catalog_id: `{condition.id}` is marked skipped ({condition.reason})")
    for doc_id in plan.source_documents:
        doc = registry.documents_by_id.get(doc_id)
        if doc is None:
            problems.append(f"source_documents: unknown document `{doc_id}`")
        elif not doc.usable:
            problems.append(f"source_documents: `{doc_id}` is unusable ({doc.unusable_reason})")

    for path, m in iter_models(plan):
        if not isinstance(m, Reviewable):
            continue
        for i, prov in enumerate(m.provenance):
            doc = registry.documents_by_id.get(prov.document)
            if doc is None or not doc.usable:
                continue  # reported above
            where = f"{path}.provenance[{i}]"
            if doc.pages and any(p > doc.pages for p in prov.pages):
                problems.append(f"{where}: `{doc.id}` has only {doc.pages} pages")
            elif text is not None and not text.contains(doc.id, prov.quote, prov.pages):
                pages = f" pages {prov.pages}" if prov.pages else ""
                problems.append(f'{where}: quote not found in `{doc.id}`{pages}: "{prov.quote[:60]}"')
    return problems


# ------------------------------------------------------------------ patient vs template


def check_patient_plan(
    profile: PatientProfile,
    pp: PatientCarePlan,
    template: CarePlanTemplate,
    vocab: ClinicalVocabulary | None = None,
    *,
    require_approved: bool = False,
) -> list[str]:
    """Check a patient's plan against their profile and its template.

    The prototype runs on draft plans. Pass `require_approved=True` to allow approved plans only.
    """
    problems: list[str] = []
    if pp.patient_id != profile.patient_id:
        problems.append(f"plan belongs to patient `{pp.patient_id}`, not `{profile.patient_id}`")
    if (pp.template_id, pp.template_version) != (template.id, template.version):
        problems.append(f"plan pins {pp.template_id} v{pp.template_version}, not {template.id} v{template.version}")
    if profile.preferred_language not in template.languages:
        problems.append(f"the patient's language `{profile.preferred_language}` is not offered by this plan")
    if require_approved and template.status is not PlanStatus.APPROVED:
        problems.append(
            f"template {template.id} v{template.version} is {template.status}; the agent may only use approved plans"
        )

    needed_events = {template.anchor} | {
        m.event for _, m in iter_models(template) if isinstance(m, TimePoint) and m.event
    }
    for event in sorted(needed_events - set(pp.anchor_dates())):
        problems.append(f"anchors: missing `{event}` date")

    groups = {g.id: g for g in template.variant_groups}
    chosen = {v.group: v.options for v in pp.variants}
    problems += [f"variants: unknown variant group `{gid}`" for gid in sorted(set(chosen) - set(groups))]
    for g in template.variant_groups:
        options = chosen.get(g.id, [])
        if g.required and not options:
            problems.append(f"variants: `{g.id}` must be chosen ({g.question})")
        if not g.multiple and len(options) > 1:
            problems.append(f"variants: `{g.id}` allows one option")
        valid = {o.id for o in g.options}
        problems += [f"variants: `{c}` is not an option of `{g.id}`" for c in options if c not in valid]

    milestones = {m.id for m in template.milestones}
    problems += [
        f"milestones_reached: unknown milestone `{m.milestone}`"
        for m in pp.milestones_reached
        if m.milestone not in milestones
    ]

    ids = template.item_ids()
    payload_kind = {GuidanceItem: "guidance", SymptomRule: "symptom rule", ScheduledCareEvent: "care event"}
    suppressible = {"guidance", "medication rule", "symptom rule", "home procedure", "care event", "check-in question"}
    emergency_rules = {r.id for r in template.symptom_rules if r.tier is Tier.EMERGENCY}
    for o in pp.overrides:
        if o.action is OverrideAction.ADD:
            if o.item.id in ids:
                problems.append(f"overrides.{o.id}: new item id `{o.item.id}` already exists in the template")
        elif o.action is OverrideAction.REPLACE:
            expected = payload_kind[type(o.item)]
            if ids.get(o.target) != expected:
                problems.append(f"overrides.{o.id}: `{o.target}` is not a {expected} in the template")
            if o.target in emergency_rules and isinstance(o.item, SymptomRule) and o.item.tier is not Tier.EMERGENCY:
                problems.append(f"overrides.{o.id}: an emergency rule can't be downgraded to {o.item.tier}")
        else:
            if ids.get(o.target) not in suppressible:
                problems.append(f"overrides.{o.id}: `{o.target}` is not a suppressible template item")
            if o.target in emergency_rules:
                problems.append(f"overrides.{o.id}: emergency rules can be replaced but never suppressed")

    rules = list(template.symptom_rules) + [o.item for o in pp.overrides if isinstance(o.item, SymptomRule)]
    roles_needed = {r.action.contact for r in rules if r.action.contact}
    roles_given = {c.role for c in profile.contacts + pp.contacts}
    problems += [f"contacts: no `{role}` contact on the profile or plan" for role in sorted(roles_needed - roles_given)]

    if vocab:
        params = vocab.parameters_by_id
        problems += [
            f"profile.context.comorbidities: unknown `{c}`"
            for c in profile.context.comorbidities
            if c not in vocab.comorbidity_ids
        ]
        problems += [
            f"prescriptions.{rx.id}: unknown drug class `{rx.drug_class}`"
            for rx in pp.prescriptions
            if rx.drug_class and rx.drug_class not in vocab.drug_class_ids
        ]
        for b in pp.baselines:
            param = params.get(b.parameter)
            if param is None:
                problems.append(f"baselines: unknown parameter `{b.parameter}`")
            elif isinstance(b.value, int | float):
                try:
                    param.to_canonical(b.value, b.unit)
                except ValueError as exc:
                    problems.append(f"baselines.{b.parameter}: {exc}")
    return problems


# ------------------------------------------------------------------ review queue


def review_queue(plan: CarePlanTemplate, vocab: ClinicalVocabulary | None = None) -> list[str]:
    """What a clinician still has to do before this plan can be approved."""
    todo: list[str] = []
    for path, u in plan.unresolved_criteria():
        hint = f" (suggestion: {u.suggestion})" if u.suggestion else ""
        todo.append(f'set a threshold for "{u.unresolved}" at {path}{hint}')
    for path, item in plan.reviewables():
        for note in item.review_notes:
            todo.append(f"resolve note at {path}: {note}")
    unreviewed = [(p, i) for p, i in plan.reviewables() if not i.reviewed]
    by_origin: dict[str, int] = {}
    for _, item in unreviewed:
        by_origin[item.origin] = by_origin.get(item.origin, 0) + 1
    if unreviewed:
        counts = ", ".join(f"{n} {origin}" for origin, n in sorted(by_origin.items()))
        todo.append(f"review {len(unreviewed)} items ({counts})")
    if vocab:
        used = {m.parameter for _, m in iter_models(plan) if isinstance(m, Observation)}
        proposed = sorted(
            p
            for p in used
            if p in vocab.parameters_by_id and vocab.parameters_by_id[p].status is ParameterStatus.PROPOSED
        )
        if proposed:
            todo.append(f"approve proposed vocabulary parameters: {', '.join(proposed)}")
    return todo
