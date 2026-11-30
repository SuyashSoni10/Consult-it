"""Every rule in the schema is tested by breaking it on purpose: the bad document must be rejected."""

import copy

import pytest
from pydantic import ValidationError

from app.care_plans import CarePlanTemplate, PatientCarePlan
from app.care_plans.patient_plan import PatientProfile
from app.care_plans.validation import (
    check_patient_plan,
    check_template_against_sources,
    check_template_against_vocabulary,
    review_queue,
)

from .conftest import approve, needs_pdfs


def by_id(items, item_id):
    return next(i for i in items if i["id"] == item_id)


def rule(d, i):
    return by_id(d["symptom_rules"], i)


def guide(d, i):
    return by_id(d["guidance"], i)


def problems_for(plan_dict, vocab, registry, doc_text) -> list[str]:
    """All problems, whether raised on load or found by the cross-document checks."""
    try:
        plan = CarePlanTemplate.model_validate(plan_dict)
    except ValidationError as exc:
        return [str(exc)]
    return check_template_against_vocabulary(plan, vocab) + check_template_against_sources(plan, registry, doc_text)


# ---------------------------------------------------------------- the fixtures themselves are valid


def test_fixture_plans_are_valid(dengue, caesarean, vocab, registry, doc_text):
    assert problems_for(dengue, vocab, registry, doc_text) == []
    assert problems_for(caesarean, vocab, registry, doc_text) == []


def test_fahrenheit_threshold_is_converted_not_rejected(dengue, vocab, registry):
    rule(dengue, "den.rf.persistent_fever")["criteria"]["any_of"][0] |= {"value": 102.2, "unit": "[degF]"}
    assert problems_for(dengue, vocab, registry, None) == []


def test_approval_blocked_only_by_unresolved_threshold_then_succeeds(dengue):
    plan = approve(dengue)
    with pytest.raises(ValidationError, match="unresolved criterion `frequent vomiting`"):
        CarePlanTemplate.model_validate(plan)
    rule(plan, "den.rf.dehydration")["criteria"]["any_of"][0] = {"parameter": "vomiting_episodes_24h", "op": "gte", "value": 3}
    assert CarePlanTemplate.model_validate(plan).status == "approved"


def test_review_queue_lists_open_work(dengue, vocab):
    todo = review_queue(CarePlanTemplate.model_validate(dengue), vocab)
    assert any("frequent vomiting" in t for t in todo)
    assert any(t.startswith("review ") for t in todo)


# ---------------------------------------------------------------- plan documents that must be rejected

PLAN_CASES = {
    "threshold without unit": ("dengue", lambda d: rule(d, "den.rf.persistent_fever")["criteria"]["any_of"][0].pop("unit")),
    "implausible temperature": ("dengue", lambda d: rule(d, "den.rf.persistent_fever")["criteria"]["any_of"][0].update(value=102)),
    "value off the scale": ("dengue", lambda d: rule(d, "den.rf.danger_signs")["criteria"]["any_of"][0].update(value=15)),
    "gte on a boolean": ("dengue", lambda d: rule(d, "den.rf.bleeding")["criteria"]["any_of"][0].update(op="gte", value=1)),
    "unknown parameter": ("dengue", lambda d: rule(d, "den.rf.bleeding")["criteria"]["any_of"][0].update(parameter="bleeding")),
    "misspelt field": ("dengue", lambda d: guide(d, "den.hyd.fluids").update(statment="x")),
    "unknown phase": ("dengue", lambda d: guide(d, "den.hyd.fluids").update(phases=["den.ph.typo"])),
    "duplicate id": ("dengue", lambda d: guide(d, "den.hyd.heart_kidney").update(id="den.hyd.fluids")),
    "emergency not verbatim": ("dengue", lambda d: rule(d, "den.rf.bleeding")["action"].update(speak_verbatim=False)),
    "emergency that only reassures": ("dengue", lambda d: rule(d, "den.rf.bleeding")["action"].update(kind="reassure")),
    "no emergency rules": ("dengue", lambda d: d.update(symptom_rules=[r for r in d["symptom_rules"] if r["tier"] != "emergency"])),
    "worsens to a less urgent rule": ("dengue", lambda d: rule(d, "den.rf.bleeding").update(worsens_to=["den.exp.fatigue"])),
    "undeclared translation language": ("dengue", lambda d: guide(d, "den.hyd.fluids")["statement"]["translations"].append({"language": "ta", "text": "x"})),
    "provenance document not declared": ("dengue", lambda d: d.update(source_documents=[])),
    "unusable source document": ("dengue", lambda d: d["source_documents"].append("doc.168")),
    "skipped condition": ("dengue", lambda d: d["condition"].update(catalog_id="tuberculosis")),
    "extracted without provenance": ("dengue", lambda d: guide(d, "den.bath").update(origin="extracted")),
    "quote page beyond the document": ("dengue", lambda d: by_id(d["medication_rules"], "den.med.no_nsaids")["provenance"][0].update(pages=[9])),
    "approved with unreviewed items": ("dengue", lambda d: d.update(status="approved", governance=d["governance"] | {"approved_by": {"name": "X", "role": "r"}, "approved_at": "2026-11-29T10:00:00Z"})),
    "change without window or baseline": ("dengue", lambda d: rule(d, "den.rf.persistent_fever")["criteria"]["any_of"].append({"parameter": "body_weight", "op": "increased_by", "value": 1, "unit": "kg"})),
    "percent change with a unit": ("dengue", lambda d: rule(d, "den.rf.persistent_fever")["criteria"]["any_of"].append({"parameter": "body_weight", "op": "increased_by", "value": 5, "percent": True, "unit": "kg", "over_hours": 24})),
    "change op on a boolean": ("dengue", lambda d: rule(d, "den.rf.persistent_fever")["criteria"]["any_of"].append({"parameter": "fatigue", "op": "increased_by", "value": 1, "over_hours": 24})),
    "if_no_better to a less urgent rule": ("dengue", lambda d: rule(d, "den.rf.persistent_fever").update(if_no_better={"after_hours": 24, "escalate_to": "den.sc.fever"})),
    "symbol in spoken text": ("dengue", lambda d: guide(d, "den.bath").update(statement={"text": "Lukewarm water.", "spoken": "Water at 37° is fine"})),
    "symbol in verbatim script": ("dengue", lambda d: rule(d, "den.rf.bleeding")["action"].update(script="If bleeding lasts ≥ 10 minutes go to emergency.")),
    "lifelong item that ends": ("caesarean", lambda d: guide(d, "cs.drive").update(lifelong=True)),
    "chasing a patient-booked visit": ("caesarean", lambda d: by_id(d["care_schedule"], "cs.evt.six_week").update(chase_if_unbooked_by={"offset_days": 35})),
    "unknown drug class": ("caesarean", lambda d: guide(d, "cs.drive").update(applies_when={"prescribed_drug_classes_any": ["narcotic"]})),
    "unknown variant option": ("caesarean", lambda d: by_id(d["care_schedule"], "cs.evt.suture_removal")["applies_when"].update(variants_any=["cs.closure.glue"])),
}


@pytest.mark.parametrize("case", PLAN_CASES, ids=list(PLAN_CASES))
def test_bad_plan_is_rejected(case, dengue, caesarean, vocab, registry, doc_text):
    base_name, mutate = PLAN_CASES[case]
    plan = copy.deepcopy({"dengue": dengue, "caesarean": caesarean}[base_name])
    mutate(plan)
    assert problems_for(plan, vocab, registry, doc_text), f"{case} was not caught"


@needs_pdfs
def test_quote_not_in_pdf_is_rejected(dengue, vocab, registry, doc_text):
    by_id(dengue["medication_rules"], "den.med.no_nsaids")["provenance"][0]["quote"] = "Take ibuprofen four times a day."
    found = problems_for(dengue, vocab, registry, doc_text)
    assert any("quote not found" in p for p in found)


# ---------------------------------------------------------------- patient documents that must be rejected


def rx(plan, i):
    return by_id(plan["prescriptions"], i)


PATIENT_CASES = {
    "missing surgery date": (lambda p: p.update(anchors=[a for a in p["anchors"] if a["event"] != "procedure"]), None),
    "required variant missing": (lambda p: p.update(variants=[v for v in p["variants"] if v["group"] != "cs.closure"]), None),
    "no crisis line": (None, lambda f: f.update(contacts=[c for c in f["contacts"] if c["role"] != "crisis_line"])),
    "another patient's plan": (lambda p: p.update(patient_id="PT-99999"), None),
    "caregiver respondent without caregiver": (None, lambda f: f.update(respondent="caregiver", caregivers=[])),
    "suppressed emergency rule": (lambda p: p["overrides"].append({"id": "ovr.x", "action": "suppress", "target": "cs.rf.heavy_bleeding", "reason": "r", "authorized_by": "a", "authorized_at": "2026-11-23T11:00:00+05:30"}), None),
    "downgraded emergency rule": (lambda p: (by_id(p["overrides"], "ovr.bp_headache")["symptom_rule"].update(tier="contact_doctor"), by_id(p["overrides"], "ovr.bp_headache")["symptom_rule"]["action"].update(kind="call_care_team", within_hours=4)), None),
    "two dose patterns": (lambda p: rx(p, "rx.enoxaparin")["schedule"].update(every_hours=24), None),
    "eye drops without a side": (lambda p: rx(p, "rx.enoxaparin").update(route="eye_drops"), None),
    "overlapping taper": (lambda p: rx(p, "rx.enoxaparin").update(taper=[{"from_day": 1, "to_day": 5}, {"from_day": 5, "to_day": 10}]), None),
    "baseline in unknown unit": (lambda p: p["baselines"][0].update(unit="stone"), None),
    "patient code with spaces": (None, lambda f: f.update(patient_id="PT 20481")),
    "naive datetime": (lambda p: p["anchors"][0].update(at="2026-11-20T10:30:00"), None),
}


def test_fixture_patient_is_valid(profile, episode, caesarean, vocab):
    template = CarePlanTemplate.model_validate(caesarean)
    found = check_patient_plan(
        PatientProfile.model_validate(profile), PatientCarePlan.model_validate(episode), template, vocab,
        require_approved=False,
    )
    assert found == []


def test_approval_can_be_required(profile, episode, caesarean, vocab):
    """The prototype serves draft plans; a deployment can still insist on approved ones."""
    template = CarePlanTemplate.model_validate(caesarean)
    args = (PatientProfile.model_validate(profile), PatientCarePlan.model_validate(episode), template, vocab)
    assert not any("only use approved plans" in p for p in check_patient_plan(*args))
    assert any("only use approved plans" in p for p in check_patient_plan(*args, require_approved=True))


@pytest.mark.parametrize("case", PATIENT_CASES, ids=list(PATIENT_CASES))
def test_bad_patient_data_is_rejected(case, profile, episode, caesarean, vocab):
    mutate_plan, mutate_profile = PATIENT_CASES[case]
    profile, episode = copy.deepcopy(profile), copy.deepcopy(episode)
    if mutate_plan:
        mutate_plan(episode)
    if mutate_profile:
        mutate_profile(profile)
    template = CarePlanTemplate.model_validate(caesarean)
    try:
        found = check_patient_plan(
            PatientProfile.model_validate(profile), PatientCarePlan.model_validate(episode), template, vocab,
            require_approved=False,
        )
    except ValidationError:
        return
    assert found, f"{case} was not caught"
