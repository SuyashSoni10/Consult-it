"""Database tests against the configured Postgres. Each test runs in a transaction that is rolled back."""

import json
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError
from sqlalchemy import text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.care_plans import CarePlanTemplate, PatientCarePlan
from app.care_plans.patient_plan import PatientProfile
from app.care_plans.sources import SourceRegistry
from app.care_plans.vocabulary import ClinicalVocabulary
from app.db.config import get_settings
from app.db.models import Call, CarePlanTemplateRecord
from app.db.models.activity import CallDirection, CallStatus, IdentifiedBy, Speaker
from app.db.repositories import (
    active_episodes,
    enrol_patient,
    find_patient_by_code,
    find_patients_by_phone,
    get_or_create_hospital,
    record_turn,
    start_episode,
)
from app.db.seed import upsert_plan, upsert_registry, upsert_vocabulary

from .conftest import DATA, FIXTURES, approve

try:
    SETTINGS = get_settings()
except ValidationError:  # no DATABASE_URL configured
    SETTINGS = None
pytestmark = pytest.mark.skipif(SETTINGS is None, reason="DATABASE_URL not configured")


@pytest.fixture
async def session():
    engine = create_async_engine(SETTINGS.async_url, poolclass=NullPool, connect_args={"prepare_threshold": None})
    async with engine.connect() as conn:
        outer = await conn.begin()
        session = AsyncSession(bind=conn, join_transaction_mode="create_savepoint", expire_on_commit=False)
        try:
            yield session
        finally:
            await session.close()
            await outer.rollback()  # nothing a test writes survives
    await engine.dispose()


@pytest.fixture
async def content(session):
    """Registry, vocabulary, an approved caesarean plan and a draft dengue plan, inside the test transaction."""
    registry = SourceRegistry.model_validate_json((DATA / "sources.json").read_text())
    vocab = ClinicalVocabulary.model_validate_json((FIXTURES / "vocabulary.json").read_text())
    vocab = vocab.model_copy(update={"version": "test-vocab"})
    await upsert_registry(session, registry)
    await upsert_vocabulary(session, vocab)
    await session.flush()
    approved = CarePlanTemplate.model_validate(approve(json.loads((FIXTURES / "care_plans/caesarean-section.json").read_text())))
    draft = CarePlanTemplate.model_validate_json((FIXTURES / "care_plans/dengue-adult.json").read_text())
    await upsert_plan(session, approved, vocab, "test")
    await upsert_plan(session, draft, vocab, "test")
    await session.flush()
    return approved, draft


def profile_and_episode() -> tuple[PatientProfile, PatientCarePlan]:
    profile = PatientProfile.model_validate_json((FIXTURES / "examples/pt-20481.profile.json").read_text())
    profile = profile.model_copy(update={"patient_id": "PT-TEST-1"})
    episode = PatientCarePlan.model_validate_json((FIXTURES / "examples/pt-20481.caesarean.plan.json").read_text())
    return profile, episode.model_copy(update={"patient_id": "PT-TEST-1", "id": "pcp-test-1"})


async def test_enrol_patient_and_load_their_episode(session, content):
    hospital = await get_or_create_hospital(session, "Test hospital", "Asia/Kolkata")
    profile, episode = profile_and_episode()
    patient = await enrol_patient(session, hospital, profile)
    await start_episode(session, patient, episode)

    assert (await find_patient_by_code(session, "pt-test-1")).id == patient.id  # case-insensitive code
    assert [p.id for p in await find_patients_by_phone(session, "+91 00000 00002")] == [patient.id]
    episodes = await active_episodes(session, patient.id)
    assert [(e.plan.id, e.template.id) for e in episodes] == [("pcp-test-1", "caesarean-section")]


async def test_draft_plans_can_be_given_to_patients(session, content):
    """The prototype has no approval step: the database accepts episodes on draft plans."""
    hospital = await get_or_create_hospital(session, "Test hospital", "Asia/Kolkata")
    profile, _ = profile_and_episode()
    patient = await enrol_patient(session, hospital, profile)
    await session.execute(
        text("INSERT INTO patient_care_plans (id, patient_id, template_id, template_version, status, document)"
             " VALUES ('pcp-x', :pid, 'dengue-adult', 1, 'active', '{}')"),
        {"pid": patient.id},
    )
    assert await session.scalar(text("SELECT template_id FROM patient_care_plans WHERE id = 'pcp-x'")) == "dengue-adult"


async def test_approved_plan_cannot_be_edited_or_deleted(session, content):
    with pytest.raises(DBAPIError, match="publish a new version"):
        async with session.begin_nested():
            await session.execute(
                update(CarePlanTemplateRecord)
                .where(CarePlanTemplateRecord.id == "caesarean-section")
                .values(document={"tampered": True})
            )
    with pytest.raises(DBAPIError, match="can be retired but not deleted"):
        async with session.begin_nested():
            await session.execute(text("DELETE FROM care_plan_templates WHERE id = 'caesarean-section'"))
    # Retiring is allowed.
    async with session.begin_nested():
        await session.execute(text("UPDATE care_plan_templates SET status = 'retired' WHERE id = 'caesarean-section'"))


async def test_transcript_is_append_only(session, content):
    hospital = await get_or_create_hospital(session, "Test hospital", "Asia/Kolkata")
    call = Call(hospital_id=hospital.id, direction=CallDirection.INBOUND, status=CallStatus.IN_PROGRESS,
                identified_by=IdentifiedBy.UNIDENTIFIED)
    session.add(call)
    await session.flush()
    turn = await record_turn(session, call.id, 1, Speaker.PATIENT, "My wound is red", datetime.now(UTC))
    with pytest.raises(DBAPIError, match="append-only"):
        async with session.begin_nested():
            await session.execute(text("UPDATE call_turns SET text = 'edited' WHERE id = :id"), {"id": turn.id})
    with pytest.raises(DBAPIError, match="append-only"):
        async with session.begin_nested():
            await session.execute(text("DELETE FROM call_turns WHERE id = :id"), {"id": turn.id})


async def test_enum_values_are_enforced_by_the_database(session, content):
    with pytest.raises(DBAPIError, match="ck_"):
        async with session.begin_nested():
            await session.execute(text("UPDATE care_plan_templates SET status = 'published' WHERE id = 'dengue-adult'"))
