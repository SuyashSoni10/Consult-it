"""JSON API for the doctors' web app: patients, transcripts and alerts."""

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Query, status

from app.db.config import get_settings
from app.db.models.activity import ActorKind, AuditEntry, Escalation, EscalationStatus

from . import enrolment, views
from .deps import SessionDep

router = APIRouter(prefix="/api", tags=["clinic"])


@router.get("/capabilities")
async def capabilities() -> dict[str, object]:
    """Runtime capabilities exposed to the web UI without revealing secret keys."""
    s = get_settings()
    return {
        "hospital_name": s.hospital_name,
        "emergency_number": s.emergency_number,
        "timezone": s.hospital_timezone,
        "llm_provider": s.llm_provider,
        "llm_ready": s.llm_key_set,
        "speech_ready": s.gnani_api_key is not None,
    }


@router.get("/enrolment/options")
async def get_enrolment_options(session: SessionDep) -> enrolment.EnrolmentOptions:
    """Templates, vocabulary items, routes and timezone for the patient enrolment form."""
    return await enrolment.enrolment_options(session)


@router.get("/patients")
async def list_patients(session: SessionDep) -> list[views.PatientSummary]:
    return await views.list_patients(session)


@router.post("/patients", status_code=status.HTTP_201_CREATED)
async def add_patient(body: enrolment.NewPatient, session: SessionDep) -> enrolment.EnrolResult:
    """Enrol a patient on a care plan. Nothing is written unless everything validates."""
    result = await enrolment.enrol_new_patient(session, body)
    if not result.ok:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, result.problems)
    await audit(session, "enrol_patient", "patient", result.patient_code)
    return result


@router.get("/care-plans")
async def list_care_plans(session: SessionDep) -> list[enrolment.CarePlanOption]:
    return await enrolment.care_plan_options(session)


@router.get("/care-plans/{template_id}/requirements")
async def care_plan_requirements(template_id: Annotated[str, Path(max_length=80)], session: SessionDep) -> enrolment.Requirements:
    """Dates, choices and contacts a patient needs before they can be put on this plan."""
    req = await enrolment.plan_requirements(session, template_id)
    if req is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"no care plan {template_id}")
    return req


@router.get("/patients/{code}")
async def get_patient(code: Annotated[str, Path(max_length=32)], session: SessionDep) -> views.PatientDetail:
    detail = await views.patient_detail(session, code)
    if detail is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"no patient {code}")
    return detail


@router.get("/calls")
async def list_calls(session: SessionDep, limit: Annotated[int, Query(ge=1, le=200)] = 30) -> list[views.CallSummary]:
    return await views.recent_calls(session, limit)


@router.get("/calls/{call_id}")
async def get_call(call_id: uuid.UUID, session: SessionDep) -> views.CallDetail:
    detail = await views.call_detail(session, call_id)
    if detail is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"no call {call_id}")
    await audit(session, "view_transcript", "call", str(call_id))
    return detail


@router.get("/escalations")
async def list_escalations(
    session: SessionDep, state: Annotated[EscalationStatus | None, Query(alias="status")] = EscalationStatus.OPEN
) -> list[views.EscalationView]:
    return await views.list_escalations(session, state)


@router.post("/escalations/{escalation_id}/{action}")
async def update_escalation(
    escalation_id: uuid.UUID,
    action: Annotated[str, Path(pattern="^(acknowledge|resolve)$")],
    session: SessionDep,
) -> dict[str, str]:
    e = await session.get(Escalation, escalation_id)
    if e is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such escalation")
    now = datetime.now(UTC)
    if action == "acknowledge":
        e.status, e.acknowledged_at = EscalationStatus.ACKNOWLEDGED, now
    else:
        e.status, e.resolved_at = EscalationStatus.RESOLVED, now
    await audit(session, f"{action}_escalation", "escalation", str(escalation_id), commit=False)
    await session.commit()
    return {"status": str(e.status)}


async def audit(session, action: str, entity: str, entity_id: str, *, commit: bool = True) -> None:
    """Who looked at or changed what. Clinician login is not built yet, so the actor is anonymous."""
    session.add(AuditEntry(actor_kind=ActorKind.CLINICIAN, action=action, entity=entity, entity_id=entity_id))
    if commit:
        await session.commit()
