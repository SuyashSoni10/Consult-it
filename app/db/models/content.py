"""Clinical content: conditions, source documents, vocabulary and care plan templates."""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.care_plans.sources import Audience, ConditionStatus, DocumentKind
from app.care_plans.template import PlanStatus

from .base import UUIDV7, Base, Timestamps, enum_column


class Condition(Timestamps, Base):
    __tablename__ = "conditions"

    id: Mapped[str] = mapped_column(String(80), primary_key=True)  # "dengue"
    name: Mapped[str] = mapped_column(String(200))
    folder: Mapped[str] = mapped_column(String(200))
    status: Mapped[ConditionStatus] = mapped_column(enum_column(ConditionStatus))
    reason: Mapped[str] = mapped_column(Text)


class SourceDocument(Timestamps, Base):
    __tablename__ = "source_documents"

    id: Mapped[str] = mapped_column(String(80), primary_key=True)  # "doc.164"
    condition_id: Mapped[str] = mapped_column(ForeignKey("conditions.id"), index=True)
    title: Mapped[str] = mapped_column(Text)
    kind: Mapped[DocumentKind] = mapped_column(enum_column(DocumentKind))
    audience: Mapped[Audience] = mapped_column(enum_column(Audience))
    publisher: Mapped[str | None] = mapped_column(String(200))
    url: Mapped[str | None] = mapped_column(Text)
    path: Mapped[str | None] = mapped_column(Text)
    sha256: Mapped[str | None] = mapped_column(String(64))
    pages: Mapped[int | None] = mapped_column(Integer)
    words: Mapped[int | None] = mapped_column(Integer)
    population: Mapped[str | None] = mapped_column(String(100))
    usable: Mapped[bool]
    unusable_reason: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (CheckConstraint("usable = (unusable_reason IS NULL)", name="usable_xor_reason"),)


class VocabularyVersion(Base):
    __tablename__ = "vocabulary_versions"

    version: Mapped[str] = mapped_column(String(40), primary_key=True)
    document: Mapped[dict[str, Any]] = mapped_column(JSONB)  # a validated ClinicalVocabulary
    parameter_count: Mapped[int] = mapped_column(Integer)
    loaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CarePlanTemplateRecord(Timestamps, Base):
    """One version of a care plan. Approved and retired versions are immutable (DB trigger)."""

    __tablename__ = "care_plan_templates"

    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    condition_id: Mapped[str] = mapped_column(ForeignKey("conditions.id"))
    name: Mapped[str] = mapped_column(String(300))
    status: Mapped[PlanStatus] = mapped_column(enum_column(PlanStatus))
    schema_version: Mapped[str] = mapped_column(String(10))
    vocabulary_version: Mapped[str] = mapped_column(ForeignKey("vocabulary_versions.version"))
    document: Mapped[dict[str, Any]] = mapped_column(JSONB)  # a validated CarePlanTemplate
    review_tasks: Mapped[list[str]] = mapped_column(JSONB, server_default="[]")
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("clinicians.id"))

    __table_args__ = (
        CheckConstraint("version >= 1", name="version_positive"),
        CheckConstraint("status <> 'approved' OR approved_at IS NOT NULL", name="approved_has_date"),
        Index("ix_care_plan_templates_condition_status", "condition_id", "status"),
    )


class ExtractionStatus(StrEnum):
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class ExtractionRun(Base):
    """How a template version was produced from source documents: for audit and re-runs."""

    __tablename__ = "extraction_runs"

    id: Mapped[uuid.UUID] = mapped_column(UUID, primary_key=True, server_default=UUIDV7)
    condition_id: Mapped[str] = mapped_column(ForeignKey("conditions.id"), index=True)
    template_id: Mapped[str | None] = mapped_column(String(80))
    template_version: Mapped[int | None] = mapped_column(Integer)
    method: Mapped[str] = mapped_column(String(80))  # "claude-code-session", "claude-api"
    model: Mapped[str | None] = mapped_column(String(80))
    documents: Mapped[list[str]] = mapped_column(ARRAY(String(80)))
    status: Mapped[ExtractionStatus] = mapped_column(enum_column(ExtractionStatus))
    problems: Mapped[list[str]] = mapped_column(JSONB, server_default="[]")
    review_tasks: Mapped[list[str]] = mapped_column(JSONB, server_default="[]")
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        ForeignKeyConstraint(
            ["template_id", "template_version"], ["care_plan_templates.id", "care_plan_templates.version"]
        ),
    )
