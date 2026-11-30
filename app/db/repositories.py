"""Data access used by the seed command, the voice agent and the web app.

Every clinical document goes through its Pydantic model on the way in and out, so nothing
invalid is written and callers always get typed, validated objects back.
"""

import re
import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.care_plans.patient_plan import (
    PatientCarePlan,
    PatientPlanStatus,
    PatientProfile,
)
from app.care_plans.template import CarePlanTemplate, PlanStatus
from app.care_plans.validation import check_patient_plan
from app.care_plans.vocabulary import ClinicalVocabulary

from .models import (
    CallTurn,
    CarePlanTemplateRecord,
    Hospital,
    Patient,
    PatientCarePlanRecord,
    PatientPhone,
    VocabularyVersion,
)
from .models.activity import Speaker


class EnrolmentError(ValueError):
    """The patient or plan failed validation; nothing was written."""


def normalise_phone(phone: str) -> str:
    """Digits only, keeping a leading +: "+91 98765 43210" -> "+919876543210"."""
    digits = re.sub(r"\D", "", phone)
    return f"+{digits}" if phone.strip().startswith("+") else digits


async def get_or_create_hospital(session: AsyncSession, name: str, timezone: str) -> Hospital:
    hospital = await session.scalar(select(Hospital).where(Hospital.name == name))
    if hospital is None:
        hospital = Hospital(name=name, timezone=timezone)
        session.add(hospital)
        await session.flush()
    return hospital


async def load_vocabulary(session: AsyncSession, version: str | None = None) -> ClinicalVocabulary:
    query = select(VocabularyVersion)
    query = query.where(VocabularyVersion.version == version) if version else query.order_by(
        VocabularyVersion.loaded_at.desc()
    )
    record = await session.scalar(query.limit(1))
    if record is None:
        raise LookupError(f"vocabulary {version or '(latest)'} is not loaded")
    return ClinicalVocabulary.model_validate(record.document)


async def get_template(session: AsyncSession, template_id: str, version: int) -> CarePlanTemplate:
    record = await session.get(CarePlanTemplateRecord, (template_id, version))
    if record is None:
        raise LookupError(f"care plan {template_id} v{version} not found")
    return CarePlanTemplate.model_validate(record.document)


async def latest_template(session: AsyncSession, template_id: str) -> CarePlanTemplate | None:
    """Newest version that hasn't been retired (drafts included: the prototype has no approval step)."""
    record = await session.scalar(
        select(CarePlanTemplateRecord)
        .where(CarePlanTemplateRecord.id == template_id, CarePlanTemplateRecord.status != PlanStatus.RETIRED)
        .order_by(CarePlanTemplateRecord.version.desc())
        .limit(1)
    )
    return CarePlanTemplate.model_validate(record.document) if record else None


async def find_patient_by_code(session: AsyncSession, patient_code: str) -> Patient | None:
    return await session.scalar(select(Patient).where(Patient.patient_code == patient_code.strip().upper()))


async def find_patients_by_phone(session: AsyncSession, phone: str) -> list[Patient]:
    rows = await session.scalars(
        select(Patient).join(PatientPhone).where(PatientPhone.phone == normalise_phone(phone))
    )
    return list(rows)


async def enrol_patient(session: AsyncSession, hospital: Hospital, profile: PatientProfile) -> Patient:
    patient = Patient(
        hospital_id=hospital.id,
        patient_code=profile.patient_id.upper(),
        display_name=profile.display_name,
        preferred_language=profile.preferred_language,
        profile=profile.model_dump(mode="json"),
    )
    session.add(patient)
    await session.flush()
    for phone in {normalise_phone(p) for p in profile.registered_phones}:
        session.add(PatientPhone(phone=phone, patient_id=patient.id))
    await session.flush()
    return patient


async def start_episode(session: AsyncSession, patient: Patient, plan: PatientCarePlan) -> PatientCarePlanRecord:
    """Put a patient on a care plan. Validates against the profile, the template and the vocabulary."""
    template = await get_template(session, plan.template_id, plan.template_version)
    profile = PatientProfile.model_validate(patient.profile)
    problems = check_patient_plan(profile, plan, template, await load_vocabulary(session))
    if problems:
        raise EnrolmentError("; ".join(problems))
    record = PatientCarePlanRecord(
        id=plan.id,
        patient_id=patient.id,
        template_id=plan.template_id,
        template_version=plan.template_version,
        status=plan.status,
        started_at=plan.anchor_dates().get(template.anchor),
        document=plan.model_dump(mode="json"),
    )
    session.add(record)
    await session.flush()
    return record


@dataclass
class ActiveEpisode:
    plan: PatientCarePlan
    template: CarePlanTemplate


async def active_episodes(session: AsyncSession, patient_id: uuid.UUID) -> list[ActiveEpisode]:
    """Everything the agent needs for a call: each active plan with its pinned template."""
    rows = await session.execute(
        select(PatientCarePlanRecord, CarePlanTemplateRecord)
        .join(
            CarePlanTemplateRecord,
            (CarePlanTemplateRecord.id == PatientCarePlanRecord.template_id)
            & (CarePlanTemplateRecord.version == PatientCarePlanRecord.template_version),
        )
        .where(PatientCarePlanRecord.patient_id == patient_id, PatientCarePlanRecord.status == PatientPlanStatus.ACTIVE)
        .order_by(PatientCarePlanRecord.started_at)
    )
    return [
        ActiveEpisode(PatientCarePlan.model_validate(p.document), CarePlanTemplate.model_validate(t.document))
        for p, t in rows
    ]


async def record_turn(
    session: AsyncSession,
    call_id: uuid.UUID,
    seq: int,
    speaker: Speaker,
    text: str,
    started_at,
    **extra,
) -> CallTurn:
    turn = CallTurn(call_id=call_id, seq=seq, speaker=speaker, text=text, started_at=started_at, **extra)
    session.add(turn)
    await session.flush()
    return turn
