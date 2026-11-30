"""Hospital, staff, patients and their care plan episodes."""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.care_plans.patient_plan import PatientPlanStatus

from .base import UUIDV7, Base, Timestamps, enum_column


class Hospital(Timestamps, Base):
    __tablename__ = "hospitals"

    id: Mapped[uuid.UUID] = mapped_column(UUID, primary_key=True, server_default=UUIDV7)
    name: Mapped[str] = mapped_column(String(200), unique=True)
    timezone: Mapped[str] = mapped_column(String(64))


class ClinicianRole(StrEnum):
    DOCTOR = "doctor"
    NURSE = "nurse"
    REVIEWER = "reviewer"  # approves care plans
    ADMIN = "admin"


class Clinician(Timestamps, Base):
    __tablename__ = "clinicians"

    id: Mapped[uuid.UUID] = mapped_column(UUID, primary_key=True, server_default=UUIDV7)
    hospital_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("hospitals.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str] = mapped_column(String(320))
    role: Mapped[ClinicianRole] = mapped_column(enum_column(ClinicianRole))
    registration_id: Mapped[str | None] = mapped_column(String(64))  # medical council number
    active: Mapped[bool] = mapped_column(server_default=text("true"))

    __table_args__ = (Index("uq_clinicians_email_lower", func.lower(email), unique=True),)


class Patient(Timestamps, Base):
    __tablename__ = "patients"

    id: Mapped[uuid.UUID] = mapped_column(UUID, primary_key=True, server_default=UUIDV7)
    hospital_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("hospitals.id"), index=True)
    patient_code: Mapped[str] = mapped_column(String(32), unique=True)  # the ID the patient gives when calling
    display_name: Mapped[str] = mapped_column(String(200))
    preferred_language: Mapped[str] = mapped_column(String(16))
    profile: Mapped[dict[str, Any]] = mapped_column(JSONB)  # a validated PatientProfile


class PatientPhone(Base):
    """Caller-ID lookup: which patients a phone number belongs to (a family may share one)."""

    __tablename__ = "patient_phones"

    phone: Mapped[str] = mapped_column(String(24), primary_key=True)  # digits only, normalised
    patient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("patients.id", ondelete="CASCADE"), primary_key=True)


class PatientCarePlanRecord(Timestamps, Base):
    """One care plan episode. May only point at an approved template (DB trigger)."""

    __tablename__ = "patient_care_plans"

    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    patient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("patients.id"))
    template_id: Mapped[str] = mapped_column(String(80))
    template_version: Mapped[int] = mapped_column(Integer)
    status: Mapped[PatientPlanStatus] = mapped_column(enum_column(PatientPlanStatus))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # the template's anchor date
    document: Mapped[dict[str, Any]] = mapped_column(JSONB)  # a validated PatientCarePlan

    __table_args__ = (
        ForeignKeyConstraint(
            ["template_id", "template_version"], ["care_plan_templates.id", "care_plan_templates.version"]
        ),
        Index("ix_patient_care_plans_patient_status", "patient_id", "status"),
    )
