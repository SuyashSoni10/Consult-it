"""Per-call runtime context shared by the agent's tools and middleware."""

import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.care_plans.common import ContactRole
from app.care_plans.patient_plan import Contact, PatientProfile
from app.care_plans.vocabulary import ClinicalVocabulary
from app.db.repositories import ActiveEpisode


def utcnow() -> datetime:
    return datetime.now(UTC)


@dataclass
class TurnOutcome:
    """What happened during one caller turn, beyond the words spoken."""

    verbatim: str | None = None  # an instruction the system must speak word for word
    verbatim_spoken: bool = False
    observations_attempted: bool = False  # record_observations was called this turn
    nudged: bool = False  # the agent was sent back once to record a symptom
    end_call: bool = False
    transfer_to: str | None = None  # phone number to transfer the call to
    escalations: list[dict[str, Any]] = field(default_factory=list)
    plan_refs: list[dict[str, str]] = field(default_factory=list)
    recorded: list[str] = field(default_factory=list)  # parameter ids recorded this turn


@dataclass
class CallContext:
    call_id: uuid.UUID
    hospital_id: uuid.UUID
    patient_id: uuid.UUID
    profile: PatientProfile
    episodes: list[ActiveEpisode]
    vocab: ClinicalVocabulary
    session_factory: async_sessionmaker[AsyncSession]
    language: str
    system_prompt: str
    clock: Callable[[], datetime] = utcnow
    turn: TurnOutcome = field(default_factory=TurnOutcome)
    spoken_rules: set[str] = field(default_factory=set)  # verbatim scripts already said on this call
    symptom_terms: list[str] = field(default_factory=list)  # words that mean the caller described a symptom

    def contact(self, role: ContactRole | None) -> Contact | None:
        if role is None:
            return None
        for ep in self.episodes:
            for c in ep.plan.contacts:
                if c.role == role:
                    return c
        return next((c for c in self.profile.contacts if c.role == role), None)

    def episode(self, plan_id: str | None) -> ActiveEpisode | None:
        if plan_id is None:
            return self.episodes[0] if self.episodes else None
        return next((e for e in self.episodes if e.plan.id == plan_id), None)
