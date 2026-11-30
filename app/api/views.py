"""Read models for the doctor-facing API and pages: patients, calls, transcripts, alerts."""

import uuid
from datetime import UTC, datetime, timedelta

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.describe import reading_text
from app.agent.timeline import PlanClock
from app.care_plans.patient_plan import PatientProfile
from app.care_plans.vocabulary import ClinicalVocabulary
from app.db.models import CallTurn, Patient
from app.db.models.activity import (
    Call,
    CheckInAnswer,
    Escalation,
    EscalationStatus,
    MedicationDose,
    UnansweredQuestion,
)
from app.db.repositories import active_episodes, find_patient_by_code, load_vocabulary


class EpisodeView(BaseModel):
    plan_id: str
    condition: str
    template_id: str
    diagnosis: str
    procedure: str | None
    day_number: int
    anchor: str
    phases: list[str]
    prescriptions: list[str]


class ReadingView(BaseModel):
    at: datetime
    parameter: str
    name: str
    value: str
    call_id: uuid.UUID | None


class DoseView(BaseModel):
    at: datetime
    prescription_id: str
    status: str


class CallSummary(BaseModel):
    id: uuid.UUID
    started_at: datetime
    ended_at: datetime | None
    direction: str
    status: str
    identified_by: str
    summary: str | None
    turns: int
    patient_code: str | None = None
    patient_name: str | None = None


class EscalationView(BaseModel):
    id: uuid.UUID
    created_at: datetime
    tier: str
    rule_id: str
    name: str
    status: str
    detected_by: str
    call_id: uuid.UUID | None
    patient_code: str
    patient_name: str


class QuestionView(BaseModel):
    at: datetime
    question: str
    call_id: uuid.UUID


class PatientSummary(BaseModel):
    code: str
    name: str
    language: str
    conditions: list[str]
    open_escalations: int
    last_call_at: datetime | None


class PatientDetail(PatientSummary):
    age: int
    sex: str
    phones: list[str]
    allergies: list[str]
    comorbidities: list[str]
    episodes: list[EpisodeView]
    readings: list[ReadingView]
    doses: list[DoseView]
    calls: list[CallSummary]
    escalations: list[EscalationView]
    unanswered: list[QuestionView]


class TurnView(BaseModel):
    seq: int
    speaker: str
    text: str
    at: datetime
    language: str | None
    stt_confidence: float | None
    plan_refs: list[dict[str, str]]


class CallDetail(CallSummary):
    caller_number: str | None
    language: str | None
    transcript: list[TurnView]
    escalations: list[EscalationView]
    readings: list[ReadingView]


# ------------------------------------------------------------------ helpers


def display_value(vocab: ClinicalVocabulary, a: CheckInAnswer) -> tuple[str, str]:
    return reading_text(vocab, a.parameter_id, a.value_num, a.value_text)


def _escalation(e: Escalation, patient: Patient) -> EscalationView:
    return EscalationView(
        id=e.id,
        created_at=e.created_at,
        tier=str(e.tier),
        rule_id=e.symptom_rule_id,
        name=e.details.get("rule") or e.details.get("summary") or e.symptom_rule_id,
        status=str(e.status),
        detected_by=str(e.detected_by),
        call_id=e.call_id,
        patient_code=patient.patient_code,
        patient_name=patient.display_name,
    )


async def _turn_counts(session: AsyncSession, call_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    if not call_ids:
        return {}
    rows = await session.execute(
        select(CallTurn.call_id, func.count()).where(CallTurn.call_id.in_(call_ids)).group_by(CallTurn.call_id)
    )
    return dict(rows.all())


def _call(c: Call, turns: int, patient: Patient | None) -> CallSummary:
    return CallSummary(
        id=c.id,
        started_at=c.started_at,
        ended_at=c.ended_at,
        direction=str(c.direction),
        status=str(c.status),
        identified_by=str(c.identified_by),
        summary=c.summary,
        turns=turns,
        patient_code=patient.patient_code if patient else None,
        patient_name=patient.display_name if patient else None,
    )


# ------------------------------------------------------------------ queries


async def list_patients(session: AsyncSession) -> list[PatientSummary]:
    """Four queries in total, however many patients (the database may be far away)."""
    from app.care_plans.patient_plan import PatientPlanStatus
    from app.db.models import CarePlanTemplateRecord, PatientCarePlanRecord

    patients = list(await session.scalars(select(Patient).order_by(Patient.patient_code)))
    conditions: dict[uuid.UUID, list[str]] = {}
    for patient_id, name in await session.execute(
        select(PatientCarePlanRecord.patient_id, CarePlanTemplateRecord.name)
        .join(
            CarePlanTemplateRecord,
            (CarePlanTemplateRecord.id == PatientCarePlanRecord.template_id)
            & (CarePlanTemplateRecord.version == PatientCarePlanRecord.template_version),
        )
        .where(PatientCarePlanRecord.status == PatientPlanStatus.ACTIVE)
        .order_by(PatientCarePlanRecord.started_at)
    ):
        conditions.setdefault(patient_id, []).append(name)
    open_counts = dict(
        (
            await session.execute(
                select(PatientCarePlanRecord.patient_id, func.count(Escalation.id))
                .join(Escalation, Escalation.patient_care_plan_id == PatientCarePlanRecord.id)
                .where(Escalation.status == EscalationStatus.OPEN)
                .group_by(PatientCarePlanRecord.patient_id)
            )
        ).all()
    )
    last_calls = dict(
        (await session.execute(select(Call.patient_id, func.max(Call.started_at)).group_by(Call.patient_id))).all()
    )
    return [
        PatientSummary(
            code=p.patient_code,
            name=p.display_name,
            language=p.preferred_language,
            conditions=conditions.get(p.id, []),
            open_escalations=open_counts.get(p.id, 0),
            last_call_at=last_calls.get(p.id),
        )
        for p in patients
    ]


async def patient_detail(session: AsyncSession, code: str) -> PatientDetail | None:
    patient = await find_patient_by_code(session, code)
    if patient is None:
        return None
    profile = PatientProfile.model_validate(patient.profile)
    vocab = await load_vocabulary(session)
    now = datetime.now(UTC)
    episodes = await active_episodes(session, patient.id)
    plan_ids = [e.plan.id for e in episodes]

    eps = []
    for e in episodes:
        clock = PlanClock(e.template, e.plan, profile, now)
        eps.append(
            EpisodeView(
                plan_id=e.plan.id,
                condition=e.template.condition.name,
                template_id=f"{e.template.id} v{e.template.version} ({e.template.status})",
                diagnosis=e.plan.episode.diagnosis,
                procedure=e.plan.episode.procedure,
                day_number=clock.day_number,
                anchor=str(e.template.anchor).replace("_", " "),
                phases=[p.name for p in clock.current_phases],
                prescriptions=[f"{rx.name}: {rx.dose}" for rx in e.plan.prescriptions],
            )
        )

    answers = list(
        await session.scalars(
            select(CheckInAnswer)
            .where(CheckInAnswer.patient_care_plan_id.in_(plan_ids), CheckInAnswer.recorded_at >= now - timedelta(days=30))
            .order_by(CheckInAnswer.recorded_at.desc())
            .limit(200)
        )
    ) if plan_ids else []
    seen, readings = set(), []
    for a in answers:  # one row per reading even when the patient has several plans
        key = (a.parameter_id, a.recorded_at, a.call_id)
        if key in seen:
            continue
        seen.add(key)
        name, value = display_value(vocab, a)
        readings.append(ReadingView(at=a.recorded_at, parameter=a.parameter_id, name=name, value=value, call_id=a.call_id))

    doses = [
        DoseView(at=d.reported_at, prescription_id=d.prescription_id, status=str(d.status))
        for d in await session.scalars(
            select(MedicationDose).where(MedicationDose.patient_care_plan_id.in_(plan_ids)).order_by(MedicationDose.reported_at.desc()).limit(50)
        )
    ] if plan_ids else []

    calls = list(await session.scalars(select(Call).where(Call.patient_id == patient.id).order_by(Call.started_at.desc()).limit(50)))
    counts = await _turn_counts(session, [c.id for c in calls])
    escalations = list(
        await session.scalars(select(Escalation).where(Escalation.patient_care_plan_id.in_(plan_ids)).order_by(Escalation.created_at.desc()))
    ) if plan_ids else []
    questions = list(
        await session.scalars(
            select(UnansweredQuestion).where(UnansweredQuestion.call_id.in_([c.id for c in calls])).order_by(UnansweredQuestion.created_at.desc())
        )
    ) if calls else []

    ctx = profile.context
    return PatientDetail(
        code=patient.patient_code,
        name=patient.display_name,
        language=patient.preferred_language,
        conditions=[e.condition for e in eps],
        open_escalations=sum(1 for e in escalations if e.status is EscalationStatus.OPEN),
        last_call_at=calls[0].started_at if calls else None,
        age=now.year - ctx.birth_year,
        sex=str(ctx.sex),
        phones=profile.registered_phones,
        allergies=ctx.allergies,
        comorbidities=ctx.comorbidities,
        episodes=eps,
        readings=readings,
        doses=doses,
        calls=[_call(c, counts.get(c.id, 0), patient) for c in calls],
        escalations=[_escalation(e, patient) for e in escalations],
        unanswered=[QuestionView(at=q.created_at, question=q.question, call_id=q.call_id) for q in questions],
    )


async def call_detail(session: AsyncSession, call_id: uuid.UUID) -> CallDetail | None:
    call = await session.get(Call, call_id)
    if call is None:
        return None
    patient = await session.get(Patient, call.patient_id) if call.patient_id else None
    turns = list(await session.scalars(select(CallTurn).where(CallTurn.call_id == call_id).order_by(CallTurn.seq)))
    escalations = list(await session.scalars(select(Escalation).where(Escalation.call_id == call_id).order_by(Escalation.created_at)))
    vocab = await load_vocabulary(session)
    answers = list(await session.scalars(select(CheckInAnswer).where(CheckInAnswer.call_id == call_id).order_by(CheckInAnswer.recorded_at)))
    seen, readings = set(), []
    for a in answers:
        if (a.parameter_id, a.recorded_at) in seen:
            continue
        seen.add((a.parameter_id, a.recorded_at))
        name, value = display_value(vocab, a)
        readings.append(ReadingView(at=a.recorded_at, parameter=a.parameter_id, name=name, value=value, call_id=call_id))
    base = _call(call, len(turns), patient)
    return CallDetail(
        **base.model_dump(),
        caller_number=call.caller_number,
        language=call.language,
        transcript=[
            TurnView(
                seq=t.seq, speaker=str(t.speaker), text=t.text, at=t.started_at, language=t.language,
                stt_confidence=t.stt_confidence, plan_refs=t.plan_refs,
            )
            for t in turns
        ],
        escalations=[_escalation(e, patient) for e in escalations] if patient else [],
        readings=readings,
    )


async def rebuilt_context(session: AsyncSession, call_id: uuid.UUID) -> dict | None:
    """The agent's context rebuilt for a past call's start time (prompts are not stored)."""
    from app.agent.prompt import PromptInputs, render_system_prompt
    from app.agent.service import load_history
    from app.db.config import get_settings
    from app.db.models.activity import CallDirection

    call = await session.get(Call, call_id)
    if call is None or call.patient_id is None:
        return None
    patient = await session.get(Patient, call.patient_id)
    profile = PatientProfile.model_validate(patient.profile)
    episodes = await active_episodes(session, patient.id)
    vocab = await load_vocabulary(session)
    last = await session.execute(
        select(CheckInAnswer.patient_care_plan_id, CheckInAnswer.parameter_id, func.max(CheckInAnswer.recorded_at))
        .where(
            CheckInAnswer.patient_care_plan_id.in_([e.plan.id for e in episodes] or [""]),
            CheckInAnswer.recorded_at < call.started_at,
        )
        .group_by(CheckInAnswer.patient_care_plan_id, CheckInAnswer.parameter_id)
    )
    prompt = render_system_prompt(
        PromptInputs(
            hospital_name=get_settings().hospital_name,
            profile=profile,
            episodes=episodes,
            vocab=vocab,
            now=call.started_at,
            outbound=call.direction is CallDirection.OUTBOUND,
            language=call.language,
            last_recorded={(plan, param): at for plan, param, at in last},
            history=await load_history(session, patient, episodes, vocab, call.started_at, exclude=call.id),
        )
    )
    return {
        "system_prompt": prompt,
        "profile": profile.model_dump(mode="json"),
        "episodes": [{"template": f"{e.template.id} v{e.template.version}", "plan": e.plan.model_dump(mode="json")} for e in episodes],
    }


async def list_escalations(session: AsyncSession, status: EscalationStatus | None = EscalationStatus.OPEN) -> list[EscalationView]:
    from app.db.models import PatientCarePlanRecord

    query = (
        select(Escalation, Patient)
        .join(PatientCarePlanRecord, PatientCarePlanRecord.id == Escalation.patient_care_plan_id)
        .join(Patient, Patient.id == PatientCarePlanRecord.patient_id)
        .order_by(Escalation.created_at.desc())
        .limit(200)
    )
    if status is not None:
        query = query.where(Escalation.status == status)
    return [_escalation(e, p) for e, p in await session.execute(query)]


async def recent_calls(session: AsyncSession, limit: int = 30) -> list[CallSummary]:
    rows = list(await session.execute(
        select(Call, Patient).outerjoin(Patient, Patient.id == Call.patient_id).order_by(Call.started_at.desc()).limit(limit)
    ))
    counts = await _turn_counts(session, [c.id for c, _ in rows])
    return [_call(c, counts.get(c.id, 0), p) for c, p in rows]
