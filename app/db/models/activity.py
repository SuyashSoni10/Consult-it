"""Everything that happens on and after calls: transcripts, tracking data, escalations, audit."""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Identity,
    Index,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.care_plans.template import Tier

from .base import UUIDV7, Base, enum_column


class CallDirection(StrEnum):
    INBOUND = "inbound"  # the patient called us
    OUTBOUND = "outbound"  # scheduled check-in call


class CallStatus(StrEnum):
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    NO_ANSWER = "no_answer"
    FAILED = "failed"
    TRANSFERRED = "transferred"  # handed to a clinician


class IdentifiedBy(StrEnum):
    PATIENT_CODE = "patient_code"
    PHONE = "phone"
    UNIDENTIFIED = "unidentified"


class Speaker(StrEnum):
    PATIENT = "patient"
    CAREGIVER = "caregiver"
    AGENT = "agent"
    CLINICIAN = "clinician"  # after a transfer
    SYSTEM = "system"  # e.g. "call transferred", "escalation raised"


class Call(Base):
    __tablename__ = "calls"

    id: Mapped[uuid.UUID] = mapped_column(UUID, primary_key=True, server_default=UUIDV7)
    hospital_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("hospitals.id"))
    patient_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("patients.id"))
    direction: Mapped[CallDirection] = mapped_column(enum_column(CallDirection))
    status: Mapped[CallStatus] = mapped_column(enum_column(CallStatus))
    identified_by: Mapped[IdentifiedBy] = mapped_column(enum_column(IdentifiedBy))
    caller_number: Mapped[str | None] = mapped_column(String(24))
    language: Mapped[str | None] = mapped_column(String(16))
    provider: Mapped[str] = mapped_column(String(40), server_default="gnani")  # speech provider
    provider_call_id: Mapped[str | None] = mapped_column(String(120), unique=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    summary: Mapped[str | None] = mapped_column(Text)  # short summary shown to doctors

    __table_args__ = (
        Index("ix_calls_patient_started", "patient_id", "started_at"),
        CheckConstraint("ended_at IS NULL OR ended_at >= started_at", name="ends_after_start"),
    )


class CallTurn(Base):
    """One utterance in a call transcript. Append-only (DB trigger): doctors read these as records."""

    __tablename__ = "call_turns"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    call_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("calls.id"))
    seq: Mapped[int]
    speaker: Mapped[Speaker] = mapped_column(enum_column(Speaker))
    text: Mapped[str] = mapped_column(Text)
    language: Mapped[str | None] = mapped_column(String(16))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    stt_confidence: Mapped[float | None] = mapped_column(Float)
    # Plan items the agent relied on for this answer: [{"plan": "pcp-...", "item": "den.rf.bleeding"}]
    plan_refs: Mapped[list[dict[str, str]]] = mapped_column(JSONB, server_default="[]")

    __table_args__ = (
        Index("uq_call_turns_call_seq", "call_id", "seq", unique=True),
        CheckConstraint("stt_confidence IS NULL OR stt_confidence BETWEEN 0 AND 1", name="confidence_range"),
    )


class AnswerSource(StrEnum):
    CALL = "call"
    WEB = "web"
    CLINICIAN = "clinician"


class CheckInAnswer(Base):
    """A tracked value: one parameter reading, e.g. body_temperature 38.4 Cel."""

    __tablename__ = "check_in_answers"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    patient_care_plan_id: Mapped[str] = mapped_column(ForeignKey("patient_care_plans.id"))
    call_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("calls.id"))
    question_id: Mapped[str | None] = mapped_column(String(80))
    parameter_id: Mapped[str] = mapped_column(String(80))
    value_num: Mapped[float | None] = mapped_column(Float)
    value_text: Mapped[str | None] = mapped_column(String(200))  # booleans as "true"/"false", category ids
    unit: Mapped[str | None] = mapped_column(String(40))
    source: Mapped[AnswerSource] = mapped_column(enum_column(AnswerSource))
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # When the patient says it started ("since this morning"); drives `sustained_hours` rules.
    onset_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint("value_num IS NOT NULL OR value_text IS NOT NULL", name="has_value"),
        CheckConstraint("onset_at IS NULL OR onset_at <= recorded_at", name="onset_before_recorded"),
        Index("ix_check_in_answers_plan_param_time", "patient_care_plan_id", "parameter_id", "recorded_at"),
    )


class DoseStatus(StrEnum):
    TAKEN = "taken"
    MISSED = "missed"
    SKIPPED = "skipped"  # deliberately, e.g. on a doctor's advice
    UNKNOWN = "unknown"


class MedicationDose(Base):
    __tablename__ = "medication_doses"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    patient_care_plan_id: Mapped[str] = mapped_column(ForeignKey("patient_care_plans.id"))
    prescription_id: Mapped[str] = mapped_column(String(80))
    scheduled_for: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[DoseStatus] = mapped_column(enum_column(DoseStatus))
    call_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("calls.id"))
    reported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (Index("ix_medication_doses_plan_rx", "patient_care_plan_id", "prescription_id"),)


class AppointmentStatus(StrEnum):
    PENDING = "pending"  # due, not yet booked
    BOOKED = "booked"
    COMPLETED = "completed"
    MISSED = "missed"
    CANCELLED = "cancelled"


class Appointment(Base):
    """A care event from the plan (follow-up, lab test, suture removal) for one patient."""

    __tablename__ = "appointments"

    id: Mapped[uuid.UUID] = mapped_column(UUID, primary_key=True, server_default=UUIDV7)
    patient_care_plan_id: Mapped[str] = mapped_column(ForeignKey("patient_care_plans.id"), index=True)
    care_event_id: Mapped[str] = mapped_column(String(80))
    due_from: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    due_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[AppointmentStatus] = mapped_column(enum_column(AppointmentStatus))
    location: Mapped[str | None] = mapped_column(String(200))
    notes: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class DetectedBy(StrEnum):
    RULE_ENGINE = "rule_engine"  # a symptom rule's criteria matched recorded answers
    AGENT = "agent"  # the voice agent recognised it in conversation
    CLINICIAN = "clinician"


class EscalationStatus(StrEnum):
    OPEN = "open"
    ACKNOWLEDGED = "acknowledged"
    RESOLVED = "resolved"


class Escalation(Base):
    __tablename__ = "escalations"

    id: Mapped[uuid.UUID] = mapped_column(UUID, primary_key=True, server_default=UUIDV7)
    patient_care_plan_id: Mapped[str] = mapped_column(ForeignKey("patient_care_plans.id"))
    call_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("calls.id"))
    symptom_rule_id: Mapped[str] = mapped_column(String(80))
    tier: Mapped[Tier] = mapped_column(enum_column(Tier))
    detected_by: Mapped[DetectedBy] = mapped_column(enum_column(DetectedBy))
    status: Mapped[EscalationStatus] = mapped_column(enum_column(EscalationStatus))
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    acknowledged_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("clinicians.id"))
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (Index("ix_escalations_status_created", "status", "created_at"),)


class UnansweredQuestion(Base):
    """Questions the plan didn't cover: shows clinicians what to add to the plans."""

    __tablename__ = "unanswered_questions"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    call_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("calls.id"))
    patient_care_plan_id: Mapped[str | None] = mapped_column(ForeignKey("patient_care_plans.id"))
    question: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    resolution: Mapped[str | None] = mapped_column(Text)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ActorKind(StrEnum):
    CLINICIAN = "clinician"
    AGENT = "agent"
    SYSTEM = "system"


class AuditEntry(Base):
    """Who viewed or changed what. Append-only (DB trigger)."""

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    actor_kind: Mapped[ActorKind] = mapped_column(enum_column(ActorKind))
    actor_clinician_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("clinicians.id"))
    action: Mapped[str] = mapped_column(String(80))  # "view_transcript", "approve_plan", "enrol_patient"
    entity: Mapped[str] = mapped_column(String(80))
    entity_id: Mapped[str] = mapped_column(String(120))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="{}")

    __table_args__ = (Index("ix_audit_log_entity", "entity", "entity_id", "at"),)
