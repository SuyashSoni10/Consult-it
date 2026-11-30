"""Call lifecycle: identify the caller, run the agent turn by turn, keep the transcript.

The speech layer (Gnani STT/TTS, or the browser simulator) sends what the caller said as
text and speaks back the reply. Everything said on both sides is stored as call turns, which
are append-only, so doctors read exactly what was heard and said.

State for calls in progress is kept in memory (one server process). A restart ends them.
"""

import asyncio
import logging
import re
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.care_plans.patient_plan import PatientProfile
from app.care_plans.vocabulary import ClinicalVocabulary
from app.db.config import get_settings
from app.db.models import CallTurn
from app.db.models.activity import (
    Call,
    CallDirection,
    CallStatus,
    CheckInAnswer,
    DoseStatus,
    Escalation,
    EscalationStatus,
    IdentifiedBy,
    MedicationDose,
    Speaker,
)
from app.db.models.people import Patient
from app.db.repositories import (
    active_episodes,
    find_patient_by_code,
    find_patients_by_phone,
    get_or_create_hospital,
    load_vocabulary,
    normalise_phone,
)

from .context import CallContext, TurnOutcome, utcnow
from .describe import reading_text
from .identify import find_patient_by_spoken_code
from .prompt import History, PromptInputs, render_system_prompt
from .safety import build_symptom_terms, speakable

log = logging.getLogger(__name__)

MAX_ID_ATTEMPTS = 3

PHRASES = {
    "en": {
        "ask_id": "Hello, this is the {hospital} recovery helpline. Please tell me your patient ID. It is printed on your discharge papers.",
        "greet": "Hello {name}, this is the {hospital} recovery helpline. How are you feeling today, and how can I help?",
        "greet_outbound": "Hello {name}, this is the {hospital} recovery helpline calling for your check-in. Is this a good time to talk for a few minutes?",
        "found": "Thank you, {name}. How are you feeling today, and how can I help?",
        "retry_id": "Sorry, I could not find that patient ID. Could you say it again slowly, letter by letter and digit by digit?",
        "give_up": "I'm sorry, I could not find your patient ID. Please call the hospital directly. If this is an emergency, call {emergency} now.",
        "no_plan": "Thank you, {name}. I can't find an active recovery plan for you, so please call the hospital directly. If this is an emergency, call {emergency} now.",
        "repeat": "Sorry, I didn't catch that clearly. Could you say it again?",
        "no_key": "The helpline assistant is not set up yet: no language model API key is configured. In an emergency, call {emergency} now.",
        "error": "Sorry, I'm having a technical problem. If you feel unwell, please call your care team. In an emergency, call {emergency} now.",
    },
    "hi": {
        "ask_id": "नमस्ते, यह {hospital} की रिकवरी हेल्पलाइन है। कृपया अपना पेशेंट आईडी बताइए। यह आपके डिस्चार्ज पेपर पर लिखा है।",
        "greet": "नमस्ते {name}, यह {hospital} की रिकवरी हेल्पलाइन है। आज आपकी तबीयत कैसी है, और मैं आपकी क्या मदद करूँ?",
        "greet_outbound": "नमस्ते {name}, यह {hospital} की रिकवरी हेल्पलाइन से आपकी जाँच के लिए कॉल है। क्या अभी कुछ मिनट बात करना ठीक रहेगा?",
        "found": "धन्यवाद, {name}। आज आपकी तबीयत कैसी है, और मैं आपकी क्या मदद करूँ?",
        "retry_id": "माफ़ कीजिए, यह पेशेंट आईडी नहीं मिला। क्या आप इसे धीरे-धीरे, एक-एक अक्षर और अंक करके दोबारा बता सकते हैं?",
        "give_up": "माफ़ कीजिए, आपका पेशेंट आईडी नहीं मिला। कृपया सीधे अस्पताल को कॉल करें। अगर यह इमरजेंसी है, तो अभी {emergency} पर कॉल करें।",
        "no_plan": "धन्यवाद, {name}। आपकी कोई चालू रिकवरी योजना नहीं मिली, इसलिए कृपया सीधे अस्पताल को कॉल करें। इमरजेंसी में अभी {emergency} पर कॉल करें।",
        "repeat": "माफ़ कीजिए, आपकी आवाज़ साफ़ नहीं आई। क्या आप दोबारा बता सकते हैं?",
        "no_key": "हेल्पलाइन सहायक अभी तैयार नहीं है: भाषा मॉडल की API कुंजी सेट नहीं है। इमरजेंसी में अभी {emergency} पर कॉल करें।",
        "error": "माफ़ कीजिए, अभी तकनीकी समस्या है। अगर तबीयत ठीक नहीं है तो अपनी केयर टीम को कॉल करें। इमरजेंसी में अभी {emergency} पर कॉल करें।",
    },
}


def phrase(language: str, key: str, **kw: str) -> str:
    return PHRASES.get(language, PHRASES["en"])[key].format(**kw)


class CallNotActive(LookupError):
    pass


@dataclass
class TurnResult:
    call_id: uuid.UUID
    reply: str
    language: str
    identified: bool
    patient_code: str | None = None
    end_call: bool = False
    transfer_to: str | None = None
    escalations: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class _Call:
    id: uuid.UUID
    hospital_id: uuid.UUID
    direction: CallDirection
    language: str
    seq: int = 0
    patient_code: str | None = None
    ctx: CallContext | None = None
    id_attempts: int = 0
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)


Summariser = Callable[[str], Awaitable[str]]


class CallService:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        agent=None,
        *,
        clock: Callable[[], datetime] = utcnow,
        summariser: Summariser | None = None,
    ) -> None:
        self.session_factory = session_factory
        self._agent = agent
        self.clock = clock
        self._summariser = summariser
        self.settings = get_settings()
        self._calls: dict[uuid.UUID, _Call] = {}
        # Loaded once per process: both only change when the data is re-seeded (restart afterwards).
        self._hospital_id: uuid.UUID | None = None
        self._vocab: ClinicalVocabulary | None = None

    @property
    def agent(self):
        if self._agent is None:
            from .agent import get_agent

            self._agent = get_agent()
        return self._agent

    # ---------------------------------------------------------------- calls

    async def start_call(
        self,
        *,
        direction: CallDirection = CallDirection.INBOUND,
        caller_number: str | None = None,
        patient_code: str | None = None,
        provider: str = "gnani",
        provider_call_id: str | None = None,
        language: str | None = None,
    ) -> TurnResult:
        s = self.settings
        async with self.session_factory() as session, session.begin():
            if self._hospital_id is None:
                hospital = await get_or_create_hospital(session, s.hospital_name, s.hospital_timezone)
                self._hospital_id = hospital.id
            patient, how = None, IdentifiedBy.UNIDENTIFIED
            if patient_code:
                patient = await find_patient_by_code(session, patient_code)
                how = IdentifiedBy.PATIENT_CODE if patient else how
            elif caller_number:
                matches = await find_patients_by_phone(session, caller_number)
                if len(matches) == 1:
                    patient, how = matches[0], IdentifiedBy.PHONE
            if direction is CallDirection.OUTBOUND and patient is None:
                raise LookupError(f"no patient `{patient_code}` to call")
            lang = language or (patient.preferred_language if patient else "en")
            call = Call(
                hospital_id=self._hospital_id,
                patient_id=patient.id if patient else None,
                direction=direction,
                status=CallStatus.IN_PROGRESS,
                identified_by=how,
                caller_number=normalise_phone(caller_number) if caller_number else None,
                language=lang,
                provider=provider,
                provider_call_id=provider_call_id,
                started_at=self.clock(),
            )
            session.add(call)
            await session.flush()
            state = _Call(call.id, self._hospital_id, direction, lang)
            self._calls[call.id] = state

            if patient is None:
                reply = phrase(lang, "ask_id", hospital=s.hospital_name)
            else:
                reply = await self._identified(session, state, patient, greeting=True)
            await self._turn(session, state, Speaker.AGENT, reply)
        return self._result(state, reply)

    async def handle_turn(
        self,
        call_id: uuid.UUID,
        text: str,
        *,
        language: str | None = None,
        stt_confidence: float | None = None,
        speaker: Speaker = Speaker.PATIENT,
    ) -> TurnResult:
        state = self._calls.get(call_id)
        if state is None:
            raise CallNotActive(f"call {call_id} is not in progress")
        async with state.lock:
            heard_at = self.clock()
            low_confidence = stt_confidence is not None and stt_confidence < self.settings.min_stt_confidence
            if low_confidence or not text.strip():
                result = self._result(state, phrase(state.language, "repeat"))
            elif state.ctx is None:
                result = await self._identify_from_speech(state, text)
            else:
                result = await self._agent_turn(state, text, language)

            # Both sides of the exchange in one transaction: one round trip to the database per turn.
            async with self.session_factory() as session, session.begin():
                await self._turn(
                    session, state, speaker, text, language=language, stt_confidence=stt_confidence, at=heard_at
                )
                refs = state.ctx.turn.plan_refs if state.ctx else []
                await self._turn(session, state, Speaker.AGENT, result.reply, plan_refs=refs)
        if result.end_call:
            await self.end_call(call_id)
        return result

    async def end_call(self, call_id: uuid.UUID, status: CallStatus = CallStatus.COMPLETED) -> str | None:
        state = self._calls.pop(call_id, None)
        async with self.session_factory() as session, session.begin():
            call = await session.get(Call, call_id)
            if call is None:
                raise CallNotActive(f"no call {call_id}")
            if call.ended_at is not None:
                return call.summary
            call.status = status
            call.ended_at = self.clock()
            if state is not None and state.ctx is not None:
                call.summary = await self._summary(session, call_id)
        if state is not None and self._agent is not None:
            checkpointer = getattr(self._agent, "checkpointer", None)
            if checkpointer is not None:
                await checkpointer.adelete_thread(str(call_id))
        return call.summary

    def call_language(self, call_id: uuid.UUID) -> str | None:
        state = self._calls.get(call_id)
        return state.language if state else None

    def is_active(self, call_id: uuid.UUID) -> bool:
        return call_id in self._calls

    def context_snapshot(self, call_id: uuid.UUID) -> dict[str, Any] | None:
        """Exactly what the agent is working from on a live call (for debugging)."""
        state = self._calls.get(call_id)
        if state is None:
            return None
        ctx = state.ctx
        if ctx is None:
            return {"identified": False, "system_prompt": None, "profile": None, "episodes": []}
        return {
            "identified": True,
            "language": ctx.language,
            "system_prompt": ctx.system_prompt,
            "profile": ctx.profile.model_dump(mode="json"),
            "episodes": [
                {"template": f"{e.template.id} v{e.template.version}", "plan": e.plan.model_dump(mode="json")}
                for e in ctx.episodes
            ],
            "spoken_rules": sorted(ctx.spoken_rules),
        }

    async def close_stale_calls(self) -> int:
        """Calls left "in progress" by a previous server process can't continue: mark them failed."""
        async with self.session_factory() as session, session.begin():
            stale = list(
                await session.scalars(select(Call).where(Call.status == CallStatus.IN_PROGRESS, Call.ended_at.is_(None)))
            )
            for call in stale:
                if call.id not in self._calls:
                    call.status, call.ended_at = CallStatus.FAILED, self.clock()
        return len(stale)

    # ------------------------------------------------------------ internals

    async def _identified(self, session: AsyncSession, state: _Call, patient: Patient, *, greeting: bool) -> str:
        s = self.settings
        profile = PatientProfile.model_validate(patient.profile)
        episodes = await active_episodes(session, patient.id)
        state.patient_code = patient.patient_code
        name = profile.display_name
        if not episodes:
            return phrase(state.language, "no_plan", name=name, emergency=s.emergency_number)
        now = self.clock()
        last = await session.execute(
            select(CheckInAnswer.patient_care_plan_id, CheckInAnswer.parameter_id, func.max(CheckInAnswer.recorded_at))
            .where(CheckInAnswer.patient_care_plan_id.in_([e.plan.id for e in episodes]))
            .group_by(CheckInAnswer.patient_care_plan_id, CheckInAnswer.parameter_id)
        )
        if self._vocab is None:
            self._vocab = await load_vocabulary(session)
        vocab = self._vocab
        history = await load_history(session, patient, episodes, vocab, now, exclude=state.id)
        prompt = render_system_prompt(
            PromptInputs(
                hospital_name=s.hospital_name,
                profile=profile,
                episodes=episodes,
                vocab=vocab,
                now=now,
                outbound=state.direction is CallDirection.OUTBOUND,
                language=state.language,
                last_recorded={(plan, param): at for plan, param, at in last},
                history=history,
            )
        )
        state.ctx = CallContext(
            call_id=state.id,
            hospital_id=state.hospital_id,
            patient_id=patient.id,
            profile=profile,
            episodes=episodes,
            vocab=vocab,
            session_factory=self.session_factory,
            language=state.language,
            system_prompt=prompt,
            clock=self.clock,
            symptom_terms=build_symptom_terms(episodes, vocab),
        )
        if not greeting:
            return phrase(state.language, "found", name=name)
        key = "greet_outbound" if state.direction is CallDirection.OUTBOUND else "greet"
        return phrase(state.language, key, name=name, hospital=s.hospital_name)

    async def _identify_from_speech(self, state: _Call, text: str) -> TurnResult:
        async with self.session_factory() as session, session.begin():
            patient = await find_patient_by_spoken_code(session, text)
            if patient is not None:
                call = await session.get(Call, state.id)
                call.patient_id, call.identified_by = patient.id, IdentifiedBy.PATIENT_CODE
                state.language = patient.preferred_language
                call.language = state.language
                return self._result(state, await self._identified(session, state, patient, greeting=False))
        state.id_attempts += 1
        if state.id_attempts >= MAX_ID_ATTEMPTS:
            return self._result(state, phrase(state.language, "give_up", emergency=self.settings.emergency_number), end=True)
        return self._result(state, phrase(state.language, "retry_id"))

    async def _agent_turn(self, state: _Call, text: str, language: str | None) -> TurnResult:
        ctx = state.ctx
        ctx.turn = TurnOutcome()
        if language and language != ctx.language:
            ctx.language = state.language = language
        if not self.settings.llm_key_set and self._agent is None:
            reply = phrase(state.language, "no_key", emergency=self.settings.emergency_number)
            return TurnResult(call_id=state.id, reply=reply, language=state.language, identified=True,
                              patient_code=state.patient_code)
        try:
            result = await self.agent.ainvoke(
                {"messages": [HumanMessage(content=text)]},
                config={"configurable": {"thread_id": str(state.id)}},
                context=ctx,
            )
            # A verbatim instruction is clinician wording and already speech-safe; model text is cleaned.
            raw = _new_reply(result["messages"])
            ctx.turn.plan_refs += _cited_items(ctx, raw)
            reply = ctx.turn.verbatim or speakable(raw)
        except Exception:
            log.exception("agent turn failed on call %s", state.id)
            reply = phrase(state.language, "error", emergency=self.settings.emergency_number)
        if not reply:
            reply = phrase(state.language, "repeat")
        return TurnResult(
            call_id=state.id,
            reply=reply,
            language=state.language,
            identified=True,
            patient_code=state.patient_code,
            end_call=ctx.turn.end_call,
            transfer_to=ctx.turn.transfer_to,
            escalations=list(ctx.turn.escalations),
        )

    async def _turn(
        self,
        session: AsyncSession,
        state: _Call,
        speaker: Speaker,
        text: str,
        *,
        language: str | None = None,
        stt_confidence: float | None = None,
        plan_refs: list[dict[str, str]] | None = None,
        at: datetime | None = None,
    ) -> None:
        refs = list({(r["plan"], r["item"]): r for r in plan_refs or []}.values())
        session.add(
            CallTurn(
                call_id=state.id,
                seq=state.seq,
                speaker=speaker,
                text=text,
                language=language or state.language,
                started_at=at or self.clock(),
                stt_confidence=stt_confidence,
                plan_refs=refs,
            )
        )
        state.seq += 1
        await session.flush()

    def _result(self, state: _Call, reply: str, *, end: bool = False) -> TurnResult:
        return TurnResult(
            call_id=state.id,
            reply=reply,
            language=state.language,
            identified=state.ctx is not None,
            patient_code=state.patient_code,
            end_call=end,
        )

    async def _summary(self, session: AsyncSession, call_id: uuid.UUID) -> str | None:
        turns = list(await session.scalars(select(CallTurn).where(CallTurn.call_id == call_id).order_by(CallTurn.seq)))
        if len(turns) <= 1:
            return None
        escalations = list(await session.scalars(select(Escalation).where(Escalation.call_id == call_id)))
        transcript = "\n".join(f"{t.speaker}: {t.text}" for t in turns)
        flags = "\n".join(f"- {e.tier}: {e.details.get('rule') or e.details.get('summary')}" for e in escalations)
        material = f"Transcript:\n{transcript}\n\nAlerts raised by the system:\n{flags or '- none'}"
        try:
            return await (self._summariser or self._model_summary)(material)
        except Exception:
            log.exception("summary failed for call %s", call_id)
            alerts = f" Alerts: {', '.join(str(e.tier) for e in escalations)}." if escalations else ""
            return f"{len(turns)} turns.{alerts} (Automatic summary unavailable.)"

    async def _model_summary(self, material: str) -> str:
        from .agent import build_model

        model = build_model(effort=self.settings.summary_effort)
        msg = await model.ainvoke(
            [
                SystemMessage(
                    "You write call summaries for a patient's doctor. Using only the transcript, write 3 to 6 short "
                    "bullet points in English: symptoms and readings reported (with values), advice given, alerts, "
                    "medicine adherence, questions the helpline could not answer, and follow-up needed. No preamble."
                ),
                HumanMessage(material),
            ]
        )
        return msg.text.strip()


def _cited_items(ctx: CallContext, text: str) -> list[dict[str, str]]:
    """Plan items the model cited as [item.id], kept only if they exist in the patient's plans."""
    refs = []
    for item in dict.fromkeys(re.findall(r"\[([a-z0-9][a-z0-9_.-]*)\]", text)):
        for ep in ctx.episodes:
            if item in ep.template.item_ids() or any(rx.id == item for rx in ep.plan.prescriptions):
                refs.append({"plan": ep.plan.id, "item": item})
                break
    return refs


async def load_history(session, patient, episodes, vocab, now, *, exclude=None) -> History:
    """Earlier calls, recent readings, missed doses and open alerts, for continuity."""
    plan_ids = [e.plan.id for e in episodes]
    calls = await session.execute(
        select(Call.started_at, Call.summary)
        .where(Call.patient_id == patient.id, Call.id != exclude, Call.ended_at.is_not(None), Call.started_at < now, Call.summary.is_not(None))
        .order_by(Call.started_at.desc())
        .limit(5)
    )
    answers = await session.execute(
        select(CheckInAnswer.recorded_at, CheckInAnswer.parameter_id, CheckInAnswer.value_num, CheckInAnswer.value_text)
        .where(CheckInAnswer.patient_care_plan_id.in_(plan_ids), CheckInAnswer.recorded_at >= now - timedelta(days=7))
        .order_by(CheckInAnswer.recorded_at.desc())
        .limit(60)
    )
    seen, readings = set(), []
    for at, pid, num, text in answers:  # one row per reading, even with several plans
        if (pid, at) not in seen:
            seen.add((pid, at))
            readings.append((at, *reading_text(vocab, pid, num, text)))
    names = {rx.id: rx.name for e in episodes for rx in e.plan.prescriptions}
    doses = await session.execute(
        select(MedicationDose.reported_at, MedicationDose.prescription_id)
        .where(
            MedicationDose.patient_care_plan_id.in_(plan_ids),
            MedicationDose.status == DoseStatus.MISSED,
            MedicationDose.reported_at >= now - timedelta(days=7),
        )
        .order_by(MedicationDose.reported_at.desc())
    )
    alerts = await session.execute(
        select(Escalation.created_at, Escalation.tier, Escalation.details)
        .where(Escalation.patient_care_plan_id.in_(plan_ids), Escalation.status == EscalationStatus.OPEN)
        .order_by(Escalation.created_at.desc())
        .limit(5)
    )
    return History(
        calls=list(calls.all()),
        readings=readings,
        missed_doses=[(at, names.get(rx, rx)) for at, rx in doses],
        open_alerts=[(at, str(tier), d.get("rule") or d.get("summary") or "alert") for at, tier, d in alerts],
    )


def _new_reply(messages: list) -> str:
    """Text the agent produced after the caller's latest message, joined in order."""
    out: list[str] = []
    for m in reversed(messages):
        if isinstance(m, HumanMessage):
            break
        if isinstance(m, AIMessage) and m.text.strip():
            out.append(m.text.strip())
    return " ".join(reversed(out))

