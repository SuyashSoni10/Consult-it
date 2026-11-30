"""A whole call through the real agent graph, tools, rule engine and database, with a scripted
model standing in for Claude. Everything runs inside a transaction that is rolled back."""

import json
from pathlib import Path

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.agent.agent import build_agent
from app.agent.context import utcnow
from app.agent.service import CallService
from app.care_plans.sources import SourceRegistry
from app.care_plans.template import CarePlanTemplate
from app.care_plans.vocabulary import ClinicalVocabulary
from app.db.config import get_settings
from app.db.models import CallTurn
from app.db.models.activity import (
    Call,
    CallStatus,
    CheckInAnswer,
    Escalation,
    MedicationDose,
    Speaker,
)
from app.db.repositories import enrol_patient, get_or_create_hospital, start_episode
from app.db.seed import upsert_plan, upsert_registry, upsert_vocabulary

from .factories import episode, profile

DATA = Path(__file__).parent.parent / "data"

try:
    SETTINGS = get_settings()
except ValidationError:
    SETTINGS = None
pytestmark = pytest.mark.skipif(SETTINGS is None, reason="DATABASE_URL not configured")


class ScriptedModel(GenericFakeChatModel):
    """Replays scripted replies; accepts tools like a real chat model."""

    def bind_tools(self, tools, **kwargs):
        return self


def tool_call(name: str, args: dict, n: int) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": f"call_{n}", "type": "tool_call"}])


@pytest.fixture
async def factory():
    engine = create_async_engine(SETTINGS.async_url, poolclass=NullPool, connect_args={"prepare_threshold": None})
    async with engine.connect() as conn:
        outer = await conn.begin()
        yield async_sessionmaker(bind=conn, join_transaction_mode="create_savepoint", expire_on_commit=False)
        await outer.rollback()
    await engine.dispose()


@pytest.fixture
async def knee_patient(factory):
    """PT-99001, five days after a total knee replacement."""
    vocab = ClinicalVocabulary.model_validate_json((DATA / "vocabulary.json").read_text())
    knee = CarePlanTemplate.model_validate_json((DATA / "care_plans/knee-replacement.json").read_text())
    async with factory() as s, s.begin():
        await upsert_registry(s, SourceRegistry.model_validate_json((DATA / "sources.json").read_text()))
        await upsert_vocabulary(s, vocab)
        await upsert_plan(s, knee, vocab, "test")
        hospital = await get_or_create_hospital(s, SETTINGS.hospital_name, SETTINGS.hospital_timezone)
        prof = profile("PT-99001")
        rx = [{
            "id": "rx.enox", "name": "Enoxaparin 40 mg", "drug_class": "anticoagulant", "dose": "40 mg",
            "route": "injection_subcutaneous", "schedule": {"times": ["18:00"]},
            "missed_dose": "Take it as soon as you remember the same day; never two at once.",
        }]
        patient = await enrol_patient(s, hospital, prof)
        await start_episode(s, patient, episode(knee, utcnow(), 5, code="PT-99001", prescriptions=rx))
    return knee


async def test_full_call_emergency_is_spoken_verbatim(factory, knee_patient):
    model = ScriptedModel(messages=iter([
        # turn: "my calf is swollen" -> record it; the engine finds a possible clot (emergency)
        tool_call("record_observations", {"observations": [{"parameter": "calf_pain_or_swelling", "value": True}]}, 1),
        # turn: temperature 37.9 and a missed injection -> recorded, nothing urgent
        tool_call("record_observations", {"observations": [{"parameter": "body_temperature", "value": 37.9}]}, 2),
        tool_call("record_medication_dose", {"prescription_id": "rx.enox", "status": "missed"}, 3),
        AIMessage(content="Thank you. Your temperature is fine. Please take the injection as soon as you remember today."),
        # turn: goodbye
        tool_call("end_call", {"reason": "caller finished"}, 4),
        AIMessage(content="Take care, goodbye."),
    ]))

    async def summariser(material: str) -> str:
        assert "calf" in material
        return "- Calf swelling reported: told to go to the emergency department."

    service = CallService(factory, build_agent(model), summariser=summariser)

    start = await service.start_call(caller_number="+91 55555 55555")  # unknown number: asks for the ID
    assert not start.identified and "patient ID" in start.reply

    found = await service.handle_turn(start.call_id, "my patient id is P T nine nine zero zero one")
    assert found.identified and found.patient_code == "PT-99001"

    clot = await service.handle_turn(start.call_id, "my calf is swollen and it hurts")
    dvt = next(r for r in knee_patient.symptom_rules if r.id == "knee.rf.dvt")
    assert clot.reply.startswith(dvt.action.script.text)  # word for word, then the number to call
    assert "+91 00000 00100" in clot.reply
    assert [e["rule"] for e in clot.escalations] == ["knee.rf.dvt"]

    fine = await service.handle_turn(start.call_id, "temperature is 37.9, and I forgot last night's injection")
    assert fine.reply.startswith("Thank you. Your temperature is fine.")
    assert fine.escalations == []

    bye = await service.handle_turn(start.call_id, "ok, thank you, bye")
    assert bye.end_call and bye.reply == "Take care, goodbye."
    assert not service.is_active(start.call_id)

    async with factory() as s:
        call = await s.get(Call, start.call_id)
        assert call.status is CallStatus.COMPLETED and call.summary.startswith("- Calf swelling")
        turns = list(await s.scalars(select(CallTurn).where(CallTurn.call_id == call.id).order_by(CallTurn.seq)))
        assert [t.speaker for t in turns] == [Speaker.AGENT] + [Speaker.PATIENT, Speaker.AGENT] * 4
        assert turns[4].plan_refs == [{"plan": "pcp-pt-99001-knee-replacement", "item": "knee.rf.dvt"}]
        answers = list(await s.scalars(select(CheckInAnswer).where(CheckInAnswer.call_id == call.id)))
        assert {(a.parameter_id, a.value_text or a.value_num) for a in answers} == {
            ("calf_pain_or_swelling", "true"), ("body_temperature", 37.9)}
        esc = list(await s.scalars(select(Escalation).where(Escalation.call_id == call.id)))
        assert [(e.symptom_rule_id, e.tier.value) for e in esc] == [("knee.rf.dvt", "emergency")]
        doses = list(await s.scalars(select(MedicationDose).where(MedicationDose.call_id == call.id)))
        assert [(d.prescription_id, d.status.value) for d in doses] == [("rx.enox", "missed")]


async def test_low_confidence_speech_asks_to_repeat_without_the_model(factory, knee_patient):
    service = CallService(factory, build_agent(ScriptedModel(messages=iter([]))))
    start = await service.start_call(patient_code="PT-99001")
    assert start.identified and "Test Patient" in start.reply
    again = await service.handle_turn(start.call_id, "mumble", stt_confidence=0.2)
    assert again.reply == "Sorry, I didn't catch that clearly. Could you say it again?"
    await service.end_call(start.call_id)


async def test_unknown_id_gives_up_after_three_tries(factory, knee_patient):
    service = CallService(factory, build_agent(ScriptedModel(messages=iter([]))))
    start = await service.start_call()
    for _ in range(2):
        assert not (await service.handle_turn(start.call_id, "one two three four five")).end_call
    last = await service.handle_turn(start.call_id, "one two three four five")
    assert last.end_call and "108" in last.reply
    async with factory() as s:
        assert (await s.get(Call, start.call_id)).status is CallStatus.COMPLETED


def test_prompt_has_every_rule(knee_patient):
    """Smoke check on the rendered prompt for the test patient's plan."""
    from app.agent.prompt import PromptInputs, render_system_prompt
    from app.db.repositories import ActiveEpisode

    vocab = ClinicalVocabulary.model_validate_json((DATA / "vocabulary.json").read_text())
    ep = ActiveEpisode(episode(knee_patient, utcnow(), 5, code="PT-99001"), knee_patient)
    text = render_system_prompt(PromptInputs("Main hospital", profile("PT-99001"), [ep], vocab, utcnow()))
    assert all(f"[{r.id}]" in text for r in knee_patient.symptom_rules)
    assert json.dumps(text)  # plain text, serialisable


async def test_symptom_answered_without_recording_is_sent_back(factory, knee_patient):
    """A model that skips record_observations on a symptom is made to record it; the red flag still fires."""
    model = ScriptedModel(messages=iter([
        AIMessage(content="Chest pain can happen. Try to rest and drink some water."),  # unsafe: nothing recorded
        tool_call("record_observations", {"observations": [{"parameter": "chest_pain", "value": True}]}, 1),
    ]))
    service = CallService(factory, build_agent(model))
    start = await service.start_call(patient_code="PT-99001")
    turn = await service.handle_turn(start.call_id, "I have some chest pain since this morning")
    rule = next(r for r in knee_patient.symptom_rules if r.id == "knee.rf.chest_breathing")
    assert turn.reply.startswith(rule.action.script.text)
    assert "drink some water" not in turn.reply
    await service.end_call(start.call_id)


async def test_reply_is_cleaned_for_speech(factory, knee_patient):
    model = ScriptedModel(messages=iter([
        AIMessage(content="<think>they ask about driving</think>**Driving:**\n- wait at least 6 weeks\n- check with your doctor"),
    ]))
    service = CallService(factory, build_agent(model))
    start = await service.start_call(patient_code="PT-99001")
    turn = await service.handle_turn(start.call_id, "when can I drive?")
    assert turn.reply == "Driving: wait at least 6 weeks check with your doctor"
    await service.end_call(start.call_id)


async def test_add_patient_validates_then_enrols(factory, knee_patient):
    """The Add patient form's payload: errors are reported and nothing is written; a valid one enrols."""
    from app.api.enrolment import NewPatient, enrol_new_patient, plan_requirements

    async with factory() as s:
        req = await plan_requirements(s, "knee-replacement")
        assert [e["event"] for e in req.events] == ["procedure"] and req.variant_groups[0].id == "knee.type"
        profile = {"patient_id": "pt-99002", "display_name": "Form Test", "registered_phones": ["+91 00000 00098"],
                   "preferred_language": "en", "timezone": "Asia/Kolkata",
                   "context": {"birth_year": 1960, "sex": "female"},
                   "contacts": [{"role": "emergency_services", "name": "Ambulance", "phone": "108"}]}
        plan = {"template_id": "knee-replacement", "template_version": 1, "episode": {"diagnosis": "OA knee"},
                "anchors": [{"event": "procedure", "at": "2026-11-25T10:00"}], "variants": []}
        bad = await enrol_new_patient(s, NewPatient(profile=profile, plan=plan))
        assert not bad.ok
        assert any("knee.type" in p for p in bad.problems) and any("care_team" in p for p in bad.problems)

        plan |= {"variants": [{"group": "knee.type", "options": ["knee.type.total"]}],
                 "contacts": [{"role": r, "name": r, "phone": "+91 00000 00100"}
                              for r in ("care_team", "nearest_emergency_department", "family_doctor")]}
        good = await enrol_new_patient(s, NewPatient(profile=profile, plan=plan))
        assert good.ok and good.patient_code == "PT-99002" and good.plan_id == "pcp-pt-99002-knee-replacement"
        again = await enrol_new_patient(s, NewPatient(profile=profile, plan=plan))
        assert any("already in use" in p for p in again.problems)


async def test_add_patient_by_recovery_day_generates_id_and_dates(factory, knee_patient):
    from app.api.enrolment import NewPatient, enrol_new_patient
    from app.db.repositories import active_episodes, find_patient_by_code

    profile = {"display_name": "Day Test", "registered_phones": [], "preferred_language": "hi", "timezone": "Asia/Kolkata",
               "context": {"birth_year": 1970, "sex": "male"},
               "contacts": [{"role": "emergency_services", "name": "Ambulance", "phone": "108"}]}
    plan = {"template_id": "knee-replacement", "template_version": 1, "episode": {"diagnosis": "OA knee"},
            "variants": [{"group": "knee.type", "options": ["knee.type.total"]}],
            "prescriptions": [{"id": "rx.para", "name": "Paracetamol", "dose": "1 g", "schedule": {"times_per_day": 3},
                               "duration_days": 10}],
            "contacts": [{"role": r, "name": r, "phone": "+91 00000 00100"}
                         for r in ("care_team", "nearest_emergency_department", "family_doctor")]}
    async with factory() as s:
        result = await enrol_new_patient(s, NewPatient(profile=profile, plan=plan, recovery_day=12))
        assert result.ok, result.problems
        assert result.patient_code.startswith("PT-") and int(result.patient_code[3:]) > 40000
        patient = await find_patient_by_code(s, result.patient_code)
        [ep] = await active_episodes(s, patient.id)
        from app.agent.timeline import PlanClock
        from app.care_plans.patient_plan import PatientProfile
        clock = PlanClock(ep.template, ep.plan, PatientProfile.model_validate(patient.profile), utcnow())
        assert clock.day_number == 12
        assert ep.plan.prescriptions[0].start_date is not None  # course start filled in


def test_prompt_has_glance_and_history(knee_patient):
    from datetime import timedelta

    from app.agent.prompt import History, PromptInputs, render_system_prompt
    from app.db.repositories import ActiveEpisode

    vocab = ClinicalVocabulary.model_validate_json((DATA / "vocabulary.json").read_text())
    now = utcnow()
    ep = ActiveEpisode(episode(knee_patient, now, 9, code="PT-99001"), knee_patient)
    history = History(
        calls=[(now - timedelta(days=2), "- Knee swelling reported; calf fine.\n- Missed rivaroxaban dose.")],
        readings=[(now - timedelta(days=2), "Ankle swelling", "yes")],
        missed_doses=[(now - timedelta(days=2), "Rivaroxaban 10 mg")],
    )
    text = render_system_prompt(PromptInputs("Main hospital", profile("PT-99001"), [ep], vocab, now, history=history))
    glance = text[text.index("# At a glance"):text.index("# Recent history")]
    assert "day 9 of 180" in glance and "Last helpline call: 2 days ago" in glance
    assert "Knee swelling reported; calf fine. - Missed rivaroxaban dose." in text
    assert "Missed dose reported 2 days ago: Rivaroxaban 10 mg" in text
    first = render_system_prompt(PromptInputs("Main hospital", profile("PT-99001"), [ep], vocab, now))
    assert "This is their first call to the helpline." in first and "# Recent history" not in first
