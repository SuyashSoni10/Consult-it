"""Care plan template: the clinician-approved source of truth for one condition or procedure.

There is one template per condition or procedure (dengue, caesarean section, hernia repair, ...).
Variations within a condition (malaria species, open vs laparoscopic, which eye) are variant
groups inside one template, not separate templates. Each patient episode gets a
`PatientCarePlan` that pins one template version and adds the patient's own details.

Content sections are `Reviewable`: each item records where it came from (a quoted source
document, a clinician, or AI) and whether a clinician has checked it. A plan can only be
approved when every item is reviewed, every review note is resolved and no criterion is
left `Unresolved`.
"""

from collections.abc import Iterator
from datetime import date, datetime
from enum import StrEnum
from typing import Literal, Self

from pydantic import Field, model_validator

from .common import (
    Amount,
    AnchorEvent,
    Applicability,
    Coding,
    ContactRole,
    Id,
    LanguageCode,
    Phrasings,
    Provenance,
    Recurrence,
    Reviewable,
    StrictModel,
    Text,
    TimePoint,
    TimeWindow,
    Translation,
    iter_models,
    tts_problem,
)
from .criteria import Criterion, Unresolved

SCHEMA_VERSION = "1.1"

# --------------------------------------------------------------------------- enums


class ConditionCategory(StrEnum):
    INFECTIOUS_DISEASE = "infectious_disease"
    SURGICAL = "surgical"
    OBSTETRIC = "obstetric"
    MEDICAL = "medical"
    INJURY = "injury"


class PlanStatus(StrEnum):
    DRAFT = "draft"
    IN_REVIEW = "in_review"
    APPROVED = "approved"  # the only status the agent may use
    RETIRED = "retired"


class Topic(StrEnum):
    WHAT_TO_EXPECT = "what_to_expect"
    DIET = "diet"
    HYDRATION = "hydration"
    MEDICATIONS = "medications"
    ACTIVITY = "activity"
    MOVEMENT_PRECAUTIONS = "movement_precautions"  # hip precautions, sternal precautions, sleeping position
    HOUSEHOLD_WORK = "household_work"
    LIFTING = "lifting"
    EXERCISE_SPORTS = "exercise_sports"
    DRIVING = "driving"
    WORK_SCHOOL = "work_school"
    TRAVEL = "travel"
    SEXUAL_ACTIVITY = "sexual_activity"
    BATHING_HYGIENE = "bathing_hygiene"
    WOUND_CARE = "wound_care"
    EYE_CARE = "eye_care"
    STOMA_CARE = "stoma_care"
    DEVICES_EQUIPMENT = "devices_equipment"  # eye shield, walker, oxygen, drains, catheters
    SELF_MONITORING = "self_monitoring"  # daily weight, temperature diary, BP readings
    PAIN_MANAGEMENT = "pain_management"
    SLEEP_REST = "sleep_rest"
    BREATHING_EXERCISES = "breathing_exercises"
    BOWEL_BLADDER = "bowel_bladder"
    BREASTFEEDING_NEWBORN = "breastfeeding_newborn"
    MENTAL_WELLBEING = "mental_wellbeing"
    INFECTION_PREVENTION = "infection_prevention"
    SMOKING_ALCOHOL = "smoking_alcohol"
    FOLLOW_UP_CARE = "follow_up_care"
    RECOVERY_TIPS = "recovery_tips"
    OTHER = "other"


class Directive(StrEnum):
    DO = "do"
    DONT = "dont"
    CAUTION = "caution"  # allowed with limits
    INFO = "info"  # neither instruction nor prohibition: what to know


class Importance(StrEnum):
    CRITICAL = "critical"  # getting this wrong can cause serious harm
    IMPORTANT = "important"
    ROUTINE = "routine"


class RiskLevel(StrEnum):
    LOW = "low"
    MODERATE = "moderate"
    HIGH = "high"


class Tier(StrEnum):
    """How serious a symptom is. Listed from least to most urgent."""

    EXPECTED = "expected"  # normal part of recovery: reassure
    SELF_CARE = "self_care"  # manage at home with the given steps
    CONTACT_DOCTOR = "contact_doctor"  # call the care team within `within_hours`
    URGENT_VISIT = "urgent_visit"  # be seen the same day
    EMERGENCY = "emergency"  # go to emergency / call an ambulance now


TIER_ORDER = list(Tier)


class ActionKind(StrEnum):
    REASSURE = "reassure"
    SELF_CARE = "self_care"
    CALL_CARE_TEAM = "call_care_team"
    VISIT_CLINIC = "visit_clinic"
    GO_TO_EMERGENCY = "go_to_emergency"
    CALL_AMBULANCE = "call_ambulance"
    TRANSFER_TO_CLINICIAN = "transfer_to_clinician"  # hand the live call to a person


ALLOWED_ACTIONS: dict[Tier, frozenset[ActionKind]] = {
    Tier.EXPECTED: frozenset({ActionKind.REASSURE}),
    Tier.SELF_CARE: frozenset({ActionKind.SELF_CARE}),
    Tier.CONTACT_DOCTOR: frozenset({ActionKind.CALL_CARE_TEAM}),
    Tier.URGENT_VISIT: frozenset({ActionKind.VISIT_CLINIC, ActionKind.GO_TO_EMERGENCY}),
    Tier.EMERGENCY: frozenset(
        {ActionKind.GO_TO_EMERGENCY, ActionKind.CALL_AMBULANCE, ActionKind.TRANSFER_TO_CLINICIAN}
    ),
}


class Performer(StrEnum):
    SELF = "self"
    CAREGIVER = "caregiver"
    HOME_NURSE = "home_nurse"
    CLINIC_NURSE = "clinic_nurse"
    DOCTOR = "doctor"
    PHYSIOTHERAPIST = "physiotherapist"
    LAB = "lab"


class CareLocation(StrEnum):
    HOME = "home"
    CLINIC = "clinic"
    HOSPITAL = "hospital"
    LAB = "lab"
    PHARMACY = "pharmacy"
    TELEHEALTH = "telehealth"


class CareEventType(StrEnum):
    FOLLOW_UP_VISIT = "follow_up_visit"
    LAB_TEST = "lab_test"
    WOUND_REVIEW = "wound_review"
    SUTURE_REMOVAL = "suture_removal"
    DRAIN_REMOVAL = "drain_removal"
    DRESSING_CHANGE = "dressing_change"
    IMAGING = "imaging"
    VACCINATION = "vaccination"
    REHABILITATION = "rehabilitation"  # physiotherapy, cardiac or pulmonary rehab sessions
    MEDICATION_COURSE_END = "medication_course_end"
    TELECONSULT = "teleconsult"


class MilestoneConfirmation(StrEnum):
    PATIENT_REPORT = "patient_report"
    CLINICIAN = "clinician"
    LAB_RESULT = "lab_result"
    COMPUTED = "computed"  # derived from check-in data using `criteria`


class FaqKind(StrEnum):
    QUESTION = "question"
    MYTH = "myth"  # a common belief the plan corrects (e.g. home remedies)


# ------------------------------------------------------------------- mixins


class Targeted(StrictModel):
    applies_when: Applicability | None = None


class Timed(Targeted):
    """Items limited to part of the recovery.

    Use `phases` for the usual case, or `active` for an exact window ("no driving for
    6 weeks", "until the sutures are removed"). Neither means the whole plan.
    """

    phases: list[Id] = Field(default_factory=list)
    active: TimeWindow | None = None

    @model_validator(mode="after")
    def _one_timing(self) -> Self:
        if self.phases and self.active:
            raise ValueError("use either `phases` or `active`, not both")
        return self


# ------------------------------------------------------------- plan sections


class ConditionInfo(StrictModel):
    catalog_id: Id  # condition id in the source registry, e.g. "dengue"
    name: str
    aliases: list[str] = Field(default_factory=list)  # what patients call it, in every language
    category: ConditionCategory
    codes: list[Coding] = Field(default_factory=list)
    summary: Text  # plain-language explanation of the condition
    population: Applicability | None = None  # e.g. adults only


class VariantOption(StrictModel):
    id: Id
    name: str
    description: str | None = None


class VariantGroup(StrictModel):
    """A choice made per patient at discharge, e.g. "approach: laparoscopic | open" or "which eye"."""

    id: Id
    name: str
    question: str  # what the discharging clinician is asked
    options: list[VariantOption] = Field(min_length=2)
    required: bool = True
    multiple: bool = False


class Milestone(Reviewable):
    """A recovery event without a fixed date: sutures removed, fever gone for 48 h, cleared to drive."""

    id: Id
    name: str
    description: str
    typical: TimeWindow | None = None  # when it usually happens
    confirmation: MilestoneConfirmation
    criteria: Criterion | None = None

    @model_validator(mode="after")
    def _computable(self) -> Self:
        if (self.confirmation is MilestoneConfirmation.COMPUTED) != (self.criteria is not None):
            raise ValueError(f"`{self.id}`: `criteria` is required for, and only for, computed milestones")
        return self


class Phase(Targeted, Reviewable):
    id: Id
    name: str
    window: TimeWindow
    risk: RiskLevel
    summary: Text  # what is happening in the body and what to expect
    goals: list[Text] = Field(default_factory=list)


class GuidanceItem(Timed, Reviewable):
    """One do, don't, caution or piece of information for the patient."""

    id: Id
    topic: Topic
    directive: Directive
    statement: Text
    rationale: Text | None = None  # the "why": patients follow advice they understand
    amount: Amount | None = None
    examples: list[Text] = Field(default_factory=list)  # foods that count, activities that are fine
    progression: Id | None = None  # items sharing this id form a timeline, e.g. lifting by week
    lifelong: bool = False  # still applies after the plan ends (e.g. no contact sports after hip replacement)
    importance: Importance = Importance.ROUTINE
    mention_proactively: bool = False  # the agent brings it up without being asked

    @model_validator(mode="after")
    def _lifelong_has_no_end(self) -> Self:
        if self.lifelong and (self.phases or (self.active and self.active.end)):
            raise ValueError(f"`{self.id}`: a lifelong item can't end with a phase or window")
        return self


class MedicationRule(Timed, Reviewable):
    """Plan-wide rules about medicines. Prescriptions themselves live on the patient plan.

    Empty `drug_classes` and `drugs` means the rule covers all medicines.
    """

    id: Id
    directive: Directive
    drug_classes: list[Id] = Field(default_factory=list)  # vocabulary drug classes, e.g. "nsaid"
    drugs: list[str] = Field(default_factory=list)  # generic names, e.g. "aspirin"
    statement: Text
    rationale: Text | None = None
    importance: Importance = Importance.IMPORTANT


class ClarifyingQuestion(StrictModel):
    """What the agent asks to turn a vague report ("I feel hot") into an observation."""

    ask: Text
    parameter: Id | None = None  # the answer is recorded as this parameter


class Action(StrictModel):
    kind: ActionKind
    within_hours: float | None = Field(default=None, ge=0)  # 0 = immediately
    contact: ContactRole | None = None
    script: Text  # what the agent says; clinician-approved
    speak_verbatim: bool = False  # say `script` exactly, no paraphrasing
    notify_care_team: bool = False
    transfer_call: bool = False


class NoImprovementEscalation(StrictModel):
    """Self-care first, escalate if it isn't working: "if no better in 48 hours, call your doctor"."""

    after_hours: float = Field(gt=0)
    escalate_to: Id  # a more urgent symptom rule


class SymptomRule(Timed, Reviewable):
    """A symptom or sign, how to recognise it exactly, and what the patient must do."""

    id: Id
    name: str  # clinical name, for staff
    tier: Tier
    criteria: Criterion
    description: Text  # plain-language description for the agent and web app
    lay_phrases: list[Phrasings] = Field(default_factory=list)  # how patients say it, per language
    clarifying_questions: list[ClarifyingQuestion] = Field(default_factory=list)
    action: Action
    self_care: list[Text] = Field(default_factory=list)
    worsens_to: list[Id] = Field(default_factory=list)  # more urgent rules to check if this gets worse
    if_no_better: NoImprovementEscalation | None = None
    rationale: str | None = None  # for clinicians

    @model_validator(mode="after")
    def _action_fits_tier(self) -> Self:
        a, tier = self.action, self.tier
        if a.kind not in ALLOWED_ACTIONS[tier]:
            allowed = ", ".join(sorted(ALLOWED_ACTIONS[tier]))
            raise ValueError(f"`{self.id}`: {tier} rules must use one of these actions: {allowed}")
        needs_timing = tier in (Tier.CONTACT_DOCTOR, Tier.URGENT_VISIT, Tier.EMERGENCY)
        if needs_timing and (a.contact is None or a.within_hours is None):
            raise ValueError(f"`{self.id}`: {tier} rules need `action.contact` and `action.within_hours`")
        if tier is Tier.URGENT_VISIT and a.within_hours > 24:
            raise ValueError(f"`{self.id}`: urgent visits must happen within 24 hours")
        if tier is Tier.EMERGENCY and not (a.within_hours == 0 and a.speak_verbatim and a.notify_care_team):
            raise ValueError(f"`{self.id}`: emergency rules need within_hours 0, speak_verbatim and notify_care_team")
        if tier is Tier.SELF_CARE and not self.self_care:
            raise ValueError(f"`{self.id}`: self_care rules need `self_care` steps")
        if a.speak_verbatim:
            for words in [a.script.voice(), *(t.spoken or t.text for t in a.script.translations)]:
                if problem := tts_problem(words):
                    raise ValueError(f"`{self.id}`: a verbatim script is read aloud as written; {problem}")
        return self


class HomeProcedure(Timed, Reviewable):
    """A care task done at home, taught step by step (eye drops, stoma bag change, daily weighing)."""

    id: Id
    name: str
    purpose: Text
    performed_by: Performer
    steps: list[Text] = Field(min_length=1)
    supplies: list[Text] = Field(default_factory=list)
    frequency: Recurrence | None = None
    records: list[Id] = Field(default_factory=list)  # parameters the patient notes down, e.g. "body_weight"
    stop_and_call_if: list[Id] = Field(default_factory=list)  # symptom rules to watch for


class ScheduledCareEvent(Targeted, Reviewable):
    """Something that must happen at a time: follow-up visit, lab test, suture removal."""

    id: Id
    type: CareEventType
    name: str
    due: TimeWindow  # earliest to latest acceptable time
    recurrence: Recurrence | None = None
    location: CareLocation
    performed_by: Performer
    purpose: Text
    preparation: list[Text] = Field(default_factory=list)  # fasting, documents to bring
    required: bool = True
    booked_by: Literal["hospital", "patient"] | None = None
    chase_if_unbooked_by: TimePoint | None = None  # "if you have no appointment by day 10, call us"
    remind_before_hours: list[float] = Field(default_factory=lambda: [24.0])
    completes_milestone: Id | None = None

    @model_validator(mode="after")
    def _has_start(self) -> Self:
        if self.due.start is None:
            raise ValueError(f"`{self.id}`: `due.start` is required")
        if self.chase_if_unbooked_by and self.booked_by != "hospital":
            raise ValueError(f"`{self.id}`: `chase_if_unbooked_by` only makes sense when the hospital books it")
        return self


class CheckInQuestion(Targeted):
    id: Id
    parameter: Id
    ask: Text | None = None  # overrides the vocabulary's wording for this plan
    required: bool = True


class CheckInSchedule(Timed):
    """How often the agent calls to track recovery, and what it asks."""

    id: Id
    every_hours: float = Field(gt=0)
    questions: list[Id] = Field(min_length=1)
    include_medication_check: bool = False  # also ask whether each prescribed medicine was taken
    remind_items: list[Id] = Field(default_factory=list)  # guidance / medication rules to repeat


class Faq(Reviewable):
    id: Id
    kind: FaqKind = FaqKind.QUESTION
    questions: list[Phrasings] = Field(min_length=1)  # example phrasings, per language
    answer: Text
    refs: list[Id] = Field(min_length=1)  # plan items the answer is based on


class Person(StrictModel):
    name: str
    role: str
    registration_id: str | None = None  # medical council number


class ChangeEntry(StrictModel):
    version: int
    date: date
    summary: str
    author: str


class Governance(StrictModel):
    authors: list[Person] = Field(min_length=1)
    reviewers: list[Person] = Field(default_factory=list)
    approved_by: Person | None = None
    approved_at: datetime | None = None
    review_due: date | None = None
    changelog: list[ChangeEntry] = Field(default_factory=list)


# ------------------------------------------------------------------ the plan


class CarePlanTemplate(StrictModel):
    schema_version: Literal["1.1"] = SCHEMA_VERSION
    id: Id
    version: int = Field(ge=1)  # a published version is never edited; changes create a new version
    status: PlanStatus
    condition: ConditionInfo
    default_language: LanguageCode = "en"
    languages: list[LanguageCode] = Field(min_length=1)
    anchor: AnchorEvent  # "day 0" for every offset that doesn't name another event
    duration_days: int = Field(gt=0)
    source_documents: list[Id] = Field(default_factory=list)  # registry documents this plan draws on

    variant_groups: list[VariantGroup] = Field(default_factory=list)
    milestones: list[Milestone] = Field(default_factory=list)
    phases: list[Phase] = Field(min_length=1)
    guidance: list[GuidanceItem] = Field(default_factory=list)
    medication_rules: list[MedicationRule] = Field(default_factory=list)
    symptom_rules: list[SymptomRule] = Field(min_length=1)
    home_procedures: list[HomeProcedure] = Field(default_factory=list)
    care_schedule: list[ScheduledCareEvent] = Field(default_factory=list)
    check_in_questions: list[CheckInQuestion] = Field(default_factory=list)
    check_in_schedules: list[CheckInSchedule] = Field(default_factory=list)
    faqs: list[Faq] = Field(default_factory=list)
    agent_instructions: list[str] = Field(default_factory=list)  # plan-specific rules for the agent
    governance: Governance

    @model_validator(mode="after")
    def _integrity(self) -> Self:
        problems = list(_integrity_problems(self))
        if problems:
            raise ValueError("care plan is inconsistent:\n  - " + "\n  - ".join(problems))
        return self

    def item_ids(self) -> dict[str, str]:
        """Every id in the plan mapped to the kind of item it names."""
        return {i: kind for kind, ids in _sections(self) for i in ids}

    def reviewables(self) -> Iterator[tuple[str, Reviewable]]:
        """Every item a clinician must check, with its location."""
        for path, m in iter_models(self):
            if isinstance(m, Reviewable):
                yield path, m

    def unresolved_criteria(self) -> Iterator[tuple[str, Unresolved]]:
        for path, m in iter_models(self):
            if isinstance(m, Unresolved):
                yield path, m


def _sections(plan: CarePlanTemplate) -> list[tuple[str, list[str]]]:
    return [
        ("variant group", [g.id for g in plan.variant_groups]),
        ("variant option", [o.id for g in plan.variant_groups for o in g.options]),
        ("milestone", [m.id for m in plan.milestones]),
        ("phase", [p.id for p in plan.phases]),
        ("guidance", [g.id for g in plan.guidance]),
        ("medication rule", [m.id for m in plan.medication_rules]),
        ("symptom rule", [r.id for r in plan.symptom_rules]),
        ("home procedure", [h.id for h in plan.home_procedures]),
        ("care event", [e.id for e in plan.care_schedule]),
        ("check-in question", [q.id for q in plan.check_in_questions]),
        ("check-in schedule", [s.id for s in plan.check_in_schedules]),
        ("faq", [f.id for f in plan.faqs]),
    ]


def _integrity_problems(plan: CarePlanTemplate) -> Iterator[str]:
    # Ids are unique across the whole plan, so any reference is unambiguous.
    seen: dict[str, str] = {}
    for kind, ids in _sections(plan):
        for i in ids:
            if i in seen:
                yield f"id `{i}` is used twice ({seen[i]} and {kind})"
            seen[i] = kind

    def ids_of(*kinds: str) -> set[str]:
        return {i for i, k in seen.items() if k in kinds}

    phases, milestones, options = ids_of("phase"), ids_of("milestone"), ids_of("variant option")
    rules, questions = ids_of("symptom rule"), ids_of("check-in question")
    teachable = ids_of("guidance", "medication rule")
    answerable = ids_of("guidance", "medication rule", "symptom rule", "home procedure", "care event")
    languages, documents = set(plan.languages), set(plan.source_documents)

    def unknown(path: str, refs: list[str] | set[str], valid: set[str], what: str) -> Iterator[str]:
        for ref in refs:
            if ref not in valid:
                yield f"{path}: unknown {what} `{ref}`"

    if plan.default_language not in languages:
        yield f"default_language `{plan.default_language}` is not in `languages`"

    tier_of = {r.id: r.tier for r in plan.symptom_rules}

    def more_urgent(path: str, source: SymptomRule, targets: list[str]) -> Iterator[str]:
        for target in targets:
            if target in tier_of and TIER_ORDER.index(tier_of[target]) <= TIER_ORDER.index(source.tier):
                yield f"{path}: `{target}` must be more urgent than `{source.id}`"

    for path, m in iter_models(plan):
        if isinstance(m, Timed):
            yield from unknown(f"{path}.phases", m.phases, phases, "phase")
        if isinstance(m, TimePoint) and m.milestone:
            yield from unknown(path, [m.milestone], milestones, "milestone")
        if isinstance(m, Applicability):
            yield from unknown(path, m.variants_any + m.variants_none, options, "variant option")
        if isinstance(m, Translation | Phrasings):
            yield from unknown(path, [m.language], languages, "language")
        if isinstance(m, Provenance):
            yield from unknown(path, [m.document], documents, "document (add it to `source_documents`)")
        if isinstance(m, SymptomRule):
            yield from unknown(f"{path}.worsens_to", m.worsens_to, rules, "symptom rule")
            yield from more_urgent(f"{path}.worsens_to", m, m.worsens_to)
            if m.if_no_better:
                target = [m.if_no_better.escalate_to]
                yield from unknown(f"{path}.if_no_better", target, rules, "symptom rule")
                yield from more_urgent(f"{path}.if_no_better", m, target)
        if isinstance(m, HomeProcedure):
            yield from unknown(f"{path}.stop_and_call_if", m.stop_and_call_if, rules, "symptom rule")
        if isinstance(m, ScheduledCareEvent) and m.completes_milestone:
            yield from unknown(path, [m.completes_milestone], milestones, "milestone")
        if isinstance(m, CheckInSchedule):
            yield from unknown(f"{path}.questions", m.questions, questions, "check-in question")
            yield from unknown(f"{path}.remind_items", m.remind_items, teachable, "guidance or medication rule")
        if isinstance(m, Faq):
            yield from unknown(f"{path}.refs", m.refs, answerable, "plan item")

    if not any(r.tier is Tier.EMERGENCY for r in plan.symptom_rules):
        yield "a plan needs at least one emergency symptom rule"

    if plan.status is PlanStatus.APPROVED:
        if not (plan.governance.approved_by and plan.governance.approved_at):
            yield "an approved plan needs `governance.approved_by` and `governance.approved_at`"
        for path, item in plan.reviewables():
            if not item.reviewed:
                yield f"{path}: not yet reviewed by a clinician"
            if item.review_notes:
                yield f"{path}: has open review notes"
        for path, u in plan.unresolved_criteria():
            yield f"{path}: unresolved criterion `{u.unresolved}` needs an exact threshold"
