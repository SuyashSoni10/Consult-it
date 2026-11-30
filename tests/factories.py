"""Synthetic patients and episodes for any care plan, for tests."""

from datetime import datetime, timedelta

from app.care_plans.common import AnchorEvent, ContactRole, TimePoint, iter_models
from app.care_plans.patient_plan import PatientCarePlan, PatientProfile
from app.care_plans.template import CarePlanTemplate
from app.db.repositories import ActiveEpisode


def profile(code: str = "PT-TEST-1", language: str = "en", **context) -> PatientProfile:
    return PatientProfile.model_validate({
        "patient_id": code,
        "display_name": "Test Patient",
        "registered_phones": ["+91 00000 00099"],
        "preferred_language": language,
        "timezone": "Asia/Kolkata",
        "context": {"birth_year": 1980, "sex": "female", "weight_kg": 60} | context,
        "contacts": [{"role": role, "name": f"Test {role}", "phone": "+91 00000 00100"} for role in ContactRole],
    })


def episode(template: CarePlanTemplate, now: datetime, day: float = 5, code: str = "PT-TEST-1", **extra) -> PatientCarePlan:
    """An active episode `day` days after the template's anchor, with every needed date set."""
    events = {template.anchor} | {m.event for _, m in iter_models(template) if isinstance(m, TimePoint) and m.event}
    anchor_at = now - timedelta(days=day)
    anchors = [{"event": e, "at": (anchor_at if e == template.anchor else anchor_at - timedelta(days=1)).isoformat()} for e in sorted(events)]
    if AnchorEvent.DISCHARGE in events and template.anchor is AnchorEvent.PROCEDURE:
        anchors = [a | {"at": (anchor_at + timedelta(days=2)).isoformat()} if a["event"] == "discharge" else a for a in anchors]
    variants = [{"group": g.id, "options": [g.options[0].id]} for g in template.variant_groups if g.required]
    data = {
        "id": f"pcp-{code.lower()}-{template.id}",
        "patient_id": code,
        "template_id": template.id,
        "template_version": template.version,
        "episode": {"diagnosis": template.condition.name},
        "anchors": anchors,
        "variants": variants,
    } | extra
    return PatientCarePlan.model_validate(data)


def active(template: CarePlanTemplate, now: datetime, day: float = 5, **extra) -> ActiveEpisode:
    return ActiveEpisode(episode(template, now, day, **extra), template)
