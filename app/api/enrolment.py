"""Adding a patient from the web app: what a care plan needs, and validate-then-enrol."""

from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.care_plans.common import TimePoint, iter_models
from app.care_plans.patient_plan import PatientCarePlan, PatientProfile
from app.care_plans.template import CarePlanTemplate, PlanStatus
from app.care_plans.validation import check_patient_plan
from app.db.config import get_settings
from app.db.models import CarePlanTemplateRecord, Patient
from app.db.repositories import (
    enrol_patient,
    find_patient_by_code,
    find_patients_by_phone,
    get_or_create_hospital,
    get_template,
    latest_template,
    load_vocabulary,
    start_episode,
)

EVENT_LABELS = {
    "symptom_onset": "When symptoms started",
    "diagnosis": "Date of diagnosis",
    "admission": "Admission",
    "procedure": "Date and time of surgery / procedure",
    "delivery": "Date and time of delivery",
    "discharge": "Discharge from hospital",
    "treatment_start": "Treatment started",
}


class CarePlanOption(BaseModel):
    id: str
    version: int
    name: str
    status: str


class VariantGroupView(BaseModel):
    id: str
    name: str
    question: str
    required: bool
    multiple: bool
    options: list[dict[str, str]]


class Requirements(BaseModel):
    id: str
    version: int
    name: str
    duration_days: int
    languages: list[str]
    anchor: str
    events: list[dict[str, str]]  # [{"event": "procedure", "label": "...", "main": "yes"}]
    variant_groups: list[VariantGroupView]
    contact_roles: list[str]


class NewPatient(BaseModel):
    """What the form sends: a patient profile and their first care-plan episode (raw JSON, validated here).

    `recovery_day` sets the timeline: "today is day N" of the plan. The plan's dates (surgery,
    discharge, symptom onset, ...) are then filled in relative to today, unless `plan.anchors`
    gives exact dates. The patient ID is generated when the profile has none.
    """

    profile: dict[str, Any]
    plan: dict[str, Any]
    recovery_day: int | None = Field(default=None, ge=0, le=3650)


# Other plan dates relative to the plan's main date ("day 0"), in days. Dates that would fall
# after today are pulled back to an hour ago: the patient is calling from home.
EVENT_OFFSETS: dict[str, dict[str, float]] = {
    "procedure": {"admission": -1, "diagnosis": -2, "symptom_onset": -4, "discharge": 2, "treatment_start": 0},
    "delivery": {"admission": -1, "diagnosis": -1, "symptom_onset": -1, "discharge": 2, "procedure": 0},
    "discharge": {"admission": -4, "procedure": -3, "delivery": -3, "diagnosis": -4, "symptom_onset": -6, "treatment_start": -4},
    "symptom_onset": {"diagnosis": 2, "treatment_start": 2, "admission": 2, "procedure": 2, "discharge": 5},
    "treatment_start": {"diagnosis": 0, "symptom_onset": -2, "admission": 0, "procedure": 0, "discharge": 3},
    "diagnosis": {"symptom_onset": -2, "treatment_start": 0, "admission": 0, "procedure": 1, "discharge": 4},
    "admission": {"symptom_onset": -2, "diagnosis": 0, "procedure": 1, "treatment_start": 0, "discharge": 4},
}


def anchors_for_day(t: CarePlanTemplate, day: int, now: datetime, tz: str) -> list[dict[str, str]]:
    """Dates for every event the plan needs, so that today is `day` of the plan."""
    local_now = now.astimezone(ZoneInfo(tz))
    main = (local_now - timedelta(days=day)).replace(hour=10, minute=0, second=0, microsecond=0)
    latest = local_now - timedelta(hours=1)
    main = min(main, latest)
    needed = {t.anchor} | {m.event for _, m in iter_models(t) if isinstance(m, TimePoint) and m.event}
    offsets = EVENT_OFFSETS.get(str(t.anchor), {})
    out = []
    for event in sorted(needed):
        at = main if event == t.anchor else main + timedelta(days=offsets.get(str(event), 0))
        out.append({"event": str(event), "at": min(at, latest).isoformat()})
    return out


async def next_patient_code(session: AsyncSession) -> str:
    codes = await session.scalars(select(Patient.patient_code).where(Patient.patient_code.op("~")(r"^PT-[0-9]+$")))
    numbers = [int(c.split("-")[1]) for c in codes]
    return f"PT-{max([40000, *numbers]) + 1}"


class EnrolResult(BaseModel):
    ok: bool
    patient_code: str | None = None
    plan_id: str | None = None
    problems: list[str] = Field(default_factory=list)


class EnrolmentOptions(BaseModel):
    """Everything the enrolment UI needs to render care-plan, medication and profile choices."""

    plans: list[CarePlanOption]
    drug_classes: list[dict[str, str]]
    comorbidities: list[dict[str, str]]
    routes: list[str]
    timezone: str


async def enrolment_options(session: AsyncSession) -> EnrolmentOptions:
    from app.care_plans.patient_plan import Route

    vocab = await load_vocabulary(session)
    return EnrolmentOptions(
        plans=await care_plan_options(session),
        drug_classes=[{"id": d.id, "name": d.name} for d in vocab.drug_classes],
        comorbidities=[{"id": c.id, "name": c.name} for c in vocab.comorbidities],
        routes=[r.value for r in Route],
        timezone=get_settings().hospital_timezone,
    )


async def care_plan_options(session: AsyncSession) -> list[CarePlanOption]:
    rows = await session.scalars(
        select(CarePlanTemplateRecord)
        .where(CarePlanTemplateRecord.status != PlanStatus.RETIRED)
        .order_by(CarePlanTemplateRecord.name, CarePlanTemplateRecord.version.desc())
    )
    seen, out = set(), []
    for r in rows:
        if r.id not in seen:  # newest version of each plan
            seen.add(r.id)
            out.append(CarePlanOption(id=r.id, version=r.version, name=r.name, status=str(r.status)))
    return out


def requirements(t: CarePlanTemplate) -> Requirements:
    events = {t.anchor} | {m.event for _, m in iter_models(t) if isinstance(m, TimePoint) and m.event}
    ordered = [e for e in EVENT_LABELS if e in events]
    roles = sorted({str(r.action.contact) for r in t.symptom_rules if r.action.contact})
    return Requirements(
        id=t.id,
        version=t.version,
        name=t.condition.name,
        duration_days=t.duration_days,
        languages=list(t.languages),
        anchor=str(t.anchor),
        events=[{"event": e, "label": EVENT_LABELS[e], "main": "yes" if e == t.anchor else "no"} for e in ordered],
        variant_groups=[
            VariantGroupView(
                id=g.id, name=g.name, question=g.question, required=g.required, multiple=g.multiple,
                options=[{"id": o.id, "name": o.name} for o in g.options],
            )
            for g in t.variant_groups
        ],
        contact_roles=roles,
    )


async def plan_requirements(session: AsyncSession, template_id: str) -> Requirements | None:
    t = await latest_template(session, template_id)
    return requirements(t) if t else None


def _errors(exc: ValidationError, prefix: str) -> list[str]:
    return [f"{prefix}.{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()]


def _localise(plan: dict[str, Any], tz: str) -> None:
    """The form sends local times without a zone ("2026-11-28T10:30"); attach the patient's zone."""
    zone = ZoneInfo(tz)
    for a in plan.get("anchors", []):
        at = a.get("at")
        if isinstance(at, str) and at:
            dt = datetime.fromisoformat(at)
            a["at"] = (dt if dt.tzinfo else dt.replace(tzinfo=zone)).isoformat()


def _default_course_starts(plan: dict[str, Any]) -> None:
    """A course with a length but no start date starts on the discharge date (or the plan's first date)."""
    anchors = {a.get("event"): a.get("at") for a in plan.get("anchors", [])}
    start = anchors.get("discharge") or next(iter(anchors.values()), None)
    if not start:
        return
    for rx in plan.get("prescriptions", []):
        if rx.get("duration_days") and not rx.get("start_date") and not rx.get("long_term"):
            rx["start_date"] = datetime.fromisoformat(start).date().isoformat()


async def enrol_new_patient(session: AsyncSession, data: NewPatient) -> EnrolResult:
    """Validate everything first; write nothing unless the patient and plan are both valid."""
    profile_data = dict(data.profile)
    plan_data = dict(data.plan)
    code = str(profile_data.get("patient_id") or await next_patient_code(session)).strip().upper()
    profile_data["patient_id"] = code
    plan_data["patient_id"] = code
    plan_data.setdefault("id", f"pcp-{code.lower()}-{plan_data.get('template_id', 'plan')}")
    tz = profile_data.get("timezone") or get_settings().hospital_timezone
    if data.recovery_day is not None and not plan_data.get("anchors"):
        try:
            t = await get_template(session, plan_data.get("template_id", ""), int(plan_data.get("template_version", 1)))
        except LookupError as exc:
            return EnrolResult(ok=False, problems=[str(exc)])
        plan_data["anchors"] = anchors_for_day(t, data.recovery_day, datetime.now(UTC), tz)
    _localise(plan_data, tz)
    _default_course_starts(plan_data)

    problems: list[str] = []
    try:
        profile = PatientProfile.model_validate(profile_data)
    except ValidationError as exc:
        problems += _errors(exc, "patient")
        profile = None
    try:
        plan = PatientCarePlan.model_validate(plan_data)
    except ValidationError as exc:
        problems += _errors(exc, "plan")
        plan = None
    if problems:
        return EnrolResult(ok=False, problems=problems)

    try:
        template = await get_template(session, plan.template_id, plan.template_version)
    except LookupError as exc:
        return EnrolResult(ok=False, problems=[str(exc)])
    problems += check_patient_plan(profile, plan, template, await load_vocabulary(session))
    if await find_patient_by_code(session, code):
        problems.append(f"patient ID {code} is already in use")
    for phone in profile.registered_phones:
        if taken := await find_patients_by_phone(session, phone):
            problems.append(f"phone {phone} is already registered to {taken[0].patient_code}")
    if problems:
        return EnrolResult(ok=False, problems=problems)

    s = get_settings()
    hospital = await get_or_create_hospital(session, s.hospital_name, s.hospital_timezone)
    patient = await enrol_patient(session, hospital, profile)
    await start_episode(session, patient, plan)
    await session.commit()
    return EnrolResult(ok=True, patient_code=patient.patient_code, plan_id=plan.id)
