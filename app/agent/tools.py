"""The agent's tools. Each one does its own validation and writes to the database itself;
the model only chooses when to call them and with what it heard."""

from datetime import datetime, timedelta
from typing import Literal

from langchain.tools import ToolRuntime
from langchain_core.tools import tool
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.care_plans.template import ActionKind, SymptomRule, Tier
from app.care_plans.vocabulary import ClinicalParameter, ValueType
from app.db.models.activity import (
    AnswerSource,
    CheckInAnswer,
    DetectedBy,
    DoseStatus,
    Escalation,
    EscalationStatus,
    MedicationDose,
    UnansweredQuestion,
)

from .context import CallContext
from .prompt import rule_parameters
from .rules import NEEDS_CARE_TEAM, Evaluator, Reading, RuleMatch, evaluate
from .timeline import PlanClock

HISTORY_DAYS = 14
YES = {"true", "yes", "y", "1", "haan", "han", "ha", "हाँ", "हां", "जी"}
NO = {"false", "no", "n", "0", "nahi", "nahin", "नहीं", "ना"}

CALL_NOW = {
    "en": "The number to call is {phone}.",
    "hi": "कॉल करने का नंबर है {phone}।",
}


class ObservationIn(BaseModel):
    parameter: str = Field(description="A parameter id from 'Parameters you can record'.")
    value: bool | float | str = Field(
        description="true or false for yes-or-no symptoms; a number for measurements, counts and scores; "
        "a category id for category parameters."
    )
    unit: str | None = Field(
        default=None,
        description="The unit the caller used, e.g. 'F' for Fahrenheit or 'lb'. Give the number exactly as the "
        "caller said it; never convert it yourself.",
    )
    started_hours_ago: float | None = Field(
        default=None, ge=0, description="How many hours ago it started, if the caller said (e.g. 'since yesterday')."
    )


# ------------------------------------------------------------------ values


class ValueProblem(ValueError):
    pass


def parse_value(param: ClinicalParameter, raw: bool | float | str, unit: str | None) -> bool | float | str:
    """Turn what the model heard into a canonical value, or raise ValueProblem with a reason."""
    t = param.value_type
    if t is ValueType.BOOLEAN:
        if isinstance(raw, bool):
            return raw
        word = str(raw).strip().lower()
        if word in YES:
            return True
        if word in NO:
            return False
        raise ValueProblem(f"{param.id} is yes or no; got {raw!r}")
    if t is ValueType.CATEGORY:
        word = str(raw).strip().lower()
        for c in param.categories:
            if word in (c.id, c.label.lower(), *(p.lower() for p in c.lay_phrases)):
                return c.id
        raise ValueProblem(f"{param.id} must be one of {', '.join(c.id for c in param.categories)}; got {raw!r}")
    try:
        number = float(raw)
    except (TypeError, ValueError):
        raise ValueProblem(f"{param.id} needs a number; got {raw!r}") from None
    if t is ValueType.SCALE:
        if not param.scale.min <= number <= param.scale.max:
            raise ValueProblem(f"{param.id} is a score from {param.scale.min} to {param.scale.max}; got {number:g}")
        return number
    if t is ValueType.COUNT:
        if number < 0 or number != int(number):
            raise ValueProblem(f"{param.id} is a whole number; got {number:g}")
        return number
    return _canonical_number(param, number, unit)


UNIT_ALIASES = {
    "f": "[degF]", "°f": "[degF]", "degf": "[degF]", "deg f": "[degF]", "fahrenheit": "[degF]", "farenheit": "[degF]",
    "c": "Cel", "°c": "Cel", "degc": "Cel", "deg c": "Cel", "celsius": "Cel", "centigrade": "Cel",
    "lb": "[lb_av]", "lbs": "[lb_av]", "pound": "[lb_av]", "pounds": "[lb_av]",
    "kgs": "kg", "kilo": "kg", "kilos": "kg", "kilogram": "kg", "kilograms": "kg",
    "bpm": "/min", "beats per minute": "/min", "per minute": "/min", "mmhg": "mm[Hg]",
    "hours": "h", "hour": "h", "hrs": "h", "hr": "h", "percent": "%",
}


def normalise_unit(param: ClinicalParameter, unit: str | None) -> str | None:
    """Map everyday spellings ("F", "°F", "lbs") to the vocabulary's unit codes; unknown -> None (inferred)."""
    if unit is None or not unit.strip():
        return None
    known = [param.unit] + [c.unit for c in param.accepted_units]
    if unit in known:
        return unit
    code = UNIT_ALIASES.get(unit.strip().lower()) or next((k for k in known if k and k.lower() == unit.strip().lower()), None)
    return code if code in known else None


def _canonical_number(param: ClinicalParameter, number: float, unit: str | None) -> float:
    unit = normalise_unit(param, unit)
    try:
        value = param.to_canonical(number, unit)
    except ValueError as exc:
        raise ValueProblem(str(exc)) from None
    plausible = param.plausible
    if plausible is None or _within(value, plausible.min, plausible.max):
        return value
    if unit is None:  # "my temperature is 102": try the other accepted units
        fits = [c for c in param.accepted_units if _within(param.to_canonical(number, c.unit), plausible.min, plausible.max)]
        if len(fits) == 1:
            return param.to_canonical(number, fits[0].unit)
    raise ValueProblem(
        f"{number:g} {unit or param.unit} is not a plausible {param.name.lower()}; ask the caller to check and repeat it"
    )


def _within(x: float, lo: float | None, hi: float | None) -> bool:
    return (lo is None or x >= lo) and (hi is None or x <= hi)


def to_columns(value: bool | float | str) -> tuple[float | None, str | None]:
    if isinstance(value, bool):
        return None, "true" if value else "false"
    if isinstance(value, int | float):
        return float(value), None
    return None, value


def from_columns(param: ClinicalParameter | None, num: float | None, text: str | None) -> bool | float | str | None:
    if param is not None and param.value_type is ValueType.BOOLEAN:
        return text == "true"
    return num if num is not None else text


async def load_readings(session: AsyncSession, ctx: CallContext, plan_id: str, now: datetime) -> list[Reading]:
    rows = await session.scalars(
        select(CheckInAnswer).where(
            CheckInAnswer.patient_care_plan_id == plan_id,
            CheckInAnswer.recorded_at >= now - timedelta(days=HISTORY_DAYS),
        )
    )
    params = ctx.vocab.parameters_by_id
    readings = []
    for row in rows:
        value = from_columns(params.get(row.parameter_id), row.value_num, row.value_text)
        if value is not None:
            readings.append(Reading(row.parameter_id, value, row.recorded_at, row.onset_at))
    return readings


# ------------------------------------------------------------------ triage text


def _rule_ref(match: RuleMatch) -> dict[str, str]:
    return {"plan": match.plan_id, "item": match.rule.id}


def _describe_action(ctx: CallContext, match: RuleMatch) -> str:
    rule: SymptomRule = match.rule
    a = rule.action
    lines = [f"MATCHED: {rule.tier.upper()} - {rule.name} [{rule.id}]"]
    if match.because:
        lines.append(
            "Because of: " + ", ".join(match.because) + ". When you explain the instruction, name these as the "
            "reason (including readings from earlier calls), not whatever the caller just said."
        )
    if match.escalated_from:
        lines.append(f"(escalated because [{match.escalated_from}] has not got better in time)")
    lines.append(f"Instruction for the caller: {a.script.voice(ctx.language)}")
    contact = ctx.contact(a.contact)
    if a.within_hours is not None:
        lines.append(f"How soon: within {a.within_hours:g} hours" if a.within_hours else "How soon: now")
    if contact:
        lines.append(f"Who to contact: {contact.name}, {contact.phone}")
    if rule.self_care:
        lines.append("Self-care meanwhile: " + "; ".join(s.voice(ctx.language) for s in rule.self_care))
    if a.notify_care_team or rule.tier in NEEDS_CARE_TEAM:
        lines.append("The care team has been notified in the system.")
    return "\n".join(lines)


def _verbatim(ctx: CallContext, match: RuleMatch) -> str:
    a = match.rule.action
    text = a.script.voice(ctx.language)
    contact = ctx.contact(a.contact)
    if contact and a.kind in (ActionKind.CALL_AMBULANCE, ActionKind.GO_TO_EMERGENCY, ActionKind.CALL_CARE_TEAM):
        text += " " + CALL_NOW.get(ctx.language, CALL_NOW["en"]).format(phone=contact.phone)
    return text


async def _escalate(session: AsyncSession, ctx: CallContext, match: RuleMatch, readings: list[str]) -> None:
    exists = await session.scalar(
        select(Escalation.id).where(
            Escalation.call_id == ctx.call_id,
            Escalation.patient_care_plan_id == match.plan_id,
            Escalation.symptom_rule_id == match.rule.id,
        )
    )
    if exists:
        return
    session.add(
        Escalation(
            patient_care_plan_id=match.plan_id,
            call_id=ctx.call_id,
            symptom_rule_id=match.rule.id,
            tier=match.rule.tier,
            detected_by=DetectedBy.RULE_ENGINE,
            status=EscalationStatus.OPEN,
            details={"rule": match.rule.name, "readings": readings, "escalated_from": match.escalated_from},
        )
    )
    ctx.turn.escalations.append({"rule": match.rule.id, "tier": match.rule.tier.value, "name": match.rule.name})


# ------------------------------------------------------------------ tools


@tool
async def record_observations(observations: list[ObservationIn], runtime: ToolRuntime[CallContext]) -> str:
    """Record symptoms and measurements the caller reports, and check them against the doctor's warning signs.

    Call this before replying whenever the caller mentions a symptom, a measurement or how the
    patient feels, including when they say something is absent ("no fever", "no bleeding").
    Record everything mentioned in one call. The result says how urgent it is and what to do.
    """
    ctx = runtime.context
    ctx.turn.observations_attempted = True
    now = ctx.clock()
    params = ctx.vocab.parameters_by_id
    accepted, problems = [], []
    for o in observations:
        param = params.get(o.parameter)
        if param is None:
            problems.append(f"unknown parameter `{o.parameter}`: use an id from the list")
            continue
        try:
            value = parse_value(param, o.value, o.unit)
        except ValueProblem as exc:
            problems.append(str(exc))
            continue
        onset = now - timedelta(hours=o.started_hours_ago) if o.started_hours_ago is not None else None
        accepted.append((param, value, onset))
    if not ctx.episodes:
        return "No active care plan for this patient, so nothing could be checked. Use raise_concern if worried."

    matches: list[RuleMatch] = []
    fresh_positive: set[str] = set()
    async with ctx.session_factory() as session, session.begin():
        for ep in ctx.episodes:
            for param, value, onset in accepted:
                num, text = to_columns(value)
                session.add(
                    CheckInAnswer(
                        patient_care_plan_id=ep.plan.id,
                        call_id=ctx.call_id,
                        parameter_id=param.id,
                        value_num=num,
                        value_text=text,
                        unit=param.unit if num is not None and param.value_type is ValueType.NUMBER else None,
                        source=AnswerSource.CALL,
                        recorded_at=now,
                        onset_at=onset,
                    )
                )
            await session.flush()
            readings = await load_readings(session, ctx, ep.plan.id, now)
            fresh_positive |= {r.parameter for r in readings if r.value is True and r.recorded_at >= now - timedelta(hours=24)}
            baselines = {}
            for b in ep.plan.baselines:
                param = params.get(b.parameter)
                if param and isinstance(b.value, int | float):
                    baselines[b.parameter] = param.to_canonical(b.value, b.unit)
            clock = PlanClock(ep.template, ep.plan, ctx.profile, now)
            matches += evaluate(clock, Evaluator(ctx.vocab, readings, now, baselines))
        matches.sort(key=lambda m: m.urgency, reverse=True)
        recorded = [f"{p.id}={v}" for p, v, _ in accepted]
        for m in matches:
            if m.rule.tier in NEEDS_CARE_TEAM or m.rule.action.notify_care_team:
                await _escalate(session, ctx, m, recorded)

    ctx.turn.recorded += [p.id for p, _, _ in accepted]
    ctx.turn.plan_refs += [_rule_ref(m) for m in matches]
    for m in matches:
        used = rule_parameters(m.rule)
        m.because = sorted({p.id for p, _, _ in accepted if p.id in used} | {r for r in fresh_positive if r in used})
    unmatched = [p.id for p, _, _ in accepted if not any(p.id in m.because for m in matches)]
    out = []
    if accepted:
        out.append("Recorded: " + ", ".join(f"{p.id}={v}" for p, v, _ in accepted) + ".")
    if problems:
        out.append("Not recorded (ask again): " + "; ".join(problems) + ".")
    if not matches:
        out.append(
            "No warning sign matches what has been recorded. If the description was vague, ask the "
            "clarifying question for the closest warning sign; otherwise answer from the care plan."
        )
        return "\n".join(out)

    top = matches[0]
    verbatim = top.rule.action.speak_verbatim or top.rule.tier is Tier.EMERGENCY
    if verbatim and top.rule.id in ctx.spoken_rules:
        out.append(
            f"STILL AN EMERGENCY: {top.rule.name} [{top.rule.id}]. The emergency instruction was already given on "
            f"this call: \"{top.rule.action.script.voice(ctx.language)}\" Answer briefly, then remind them to act on it now."
        )
        return "\n".join(out)
    if verbatim:
        ctx.spoken_rules.add(top.rule.id)
        ctx.turn.verbatim = _verbatim(ctx, top)
        if top.rule.action.transfer_call and (c := ctx.contact(top.rule.action.contact)):
            ctx.turn.transfer_to = c.phone
        out.append(
            f"EMERGENCY: {top.rule.name} [{top.rule.id}]. The system is now speaking the emergency "
            "instruction to the caller word for word and has alerted the care team. Do not add anything this turn."
        )
        return "\n".join(out)
    out.append(_describe_action(ctx, top))
    if top.rule.tier in NEEDS_CARE_TEAM:
        out.append("Tell the caller clearly, in your own words, keeping every instruction above. Then check they understood.")
    elif top.rule.tier is Tier.SELF_CARE:
        out.append("Explain the self-care. Tell them to call back or seek help if it does not get better.")
    else:
        out.append("This is expected for this stage of recovery: reassure the caller and say what to watch for.")
    if unmatched:
        out.append("No warning sign matched for: " + ", ".join(unmatched) + ". Do not describe these as expected or normal unless the plan says so.")
    others = [f"{m.rule.tier}: {m.rule.name}" for m in matches[1:4]]
    if others:
        out.append("Also matched (less urgent): " + "; ".join(others))
    return "\n".join(out)


@tool
async def record_medication_dose(
    prescription_id: str,
    status: Literal["taken", "missed", "skipped"],
    runtime: ToolRuntime[CallContext],
    plan_id: str | None = None,
) -> str:
    """Record whether a prescribed medicine dose was taken, missed or skipped (on a doctor's advice).

    Use the prescription id shown in brackets in the Prescriptions list.
    """
    ctx = runtime.context
    for ep in ctx.episodes if plan_id is None else [e for e in ctx.episodes if e.plan.id == plan_id]:
        rx = next((r for r in ep.plan.prescriptions if r.id == prescription_id), None)
        if rx is None:
            continue
        async with ctx.session_factory() as session, session.begin():
            session.add(
                MedicationDose(
                    patient_care_plan_id=ep.plan.id,
                    prescription_id=rx.id,
                    status=DoseStatus(status),
                    call_id=ctx.call_id,
                    reported_at=ctx.clock(),
                )
            )
        ctx.turn.plan_refs.append({"plan": ep.plan.id, "item": rx.id})
        if status == "missed":
            advice = rx.missed_dose.voice(ctx.language) if rx.missed_dose else None
            return (
                f"Recorded {rx.name}: missed. "
                + (f"Missed-dose advice from the prescription: {advice}" if advice else
                   "The prescription has no missed-dose advice: tell them to ask their doctor or pharmacist, and not to double the next dose.")
            )
        return f"Recorded {rx.name}: {status}."
    return f"No prescription `{prescription_id}`. Use an id from the Prescriptions list."


@tool
async def log_unanswered_question(question: str, runtime: ToolRuntime[CallContext]) -> str:
    """Log a question the care plan does not answer, so the care team can follow up and improve the plan."""
    ctx = runtime.context
    ep = ctx.episode(None)
    async with ctx.session_factory() as session, session.begin():
        session.add(UnansweredQuestion(call_id=ctx.call_id, patient_care_plan_id=ep.plan.id if ep else None, question=question))
    return "Logged for the care team. Tell the caller you have passed the question on and someone from the care team will follow up."


@tool
async def raise_concern(
    summary: str,
    urgency: Literal["today", "routine"],
    runtime: ToolRuntime[CallContext],
) -> str:
    """Alert the care team about something worrying that no recordable parameter covers.

    `summary` is one or two sentences for the doctor, in English, with what the caller said.
    Use "today" if a doctor should look at it today.
    """
    ctx = runtime.context
    ep = ctx.episode(None)
    if ep is None:
        return "No active care plan: tell the caller to contact their doctor."
    async with ctx.session_factory() as session, session.begin():
        session.add(
            Escalation(
                patient_care_plan_id=ep.plan.id,
                call_id=ctx.call_id,
                symptom_rule_id="agent.concern",
                tier=Tier.CONTACT_DOCTOR if urgency == "today" else Tier.SELF_CARE,
                detected_by=DetectedBy.AGENT,
                status=EscalationStatus.OPEN,
                details={"summary": summary, "urgency": urgency},
            )
        )
    ctx.turn.escalations.append({"rule": "agent.concern", "tier": urgency, "name": summary})
    team = ctx.contact("care_team")
    number = f" Their number is {team.phone}." if team else ""
    return f"The care team has been alerted ({urgency}). Tell the caller.{number}"


@tool
def end_call(reason: str, runtime: ToolRuntime[CallContext]) -> str:
    """End the call after saying goodbye, when the caller is finished or asks to hang up."""
    runtime.context.turn.end_call = True
    return "The call is ending. If you have already said goodbye, reply with nothing more; otherwise one short goodbye."


TOOLS = [record_observations, record_medication_dose, log_unanswered_question, raise_concern, end_call]

