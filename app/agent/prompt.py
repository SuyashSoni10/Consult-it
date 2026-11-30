"""The agent's system prompt: rules for the call plus this patient's whole care plan, as of now.

The plan is rendered in full (no retrieval), with each item marked as current, later or
ended for this patient, so the agent can answer "when can I drive?" as well as "what should
I eat today?". Item ids are shown so tool calls and logs can refer to them.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from app.care_plans.common import Amount, Text
from app.care_plans.criteria import AllOf, AnyOf, AtLeast, Criterion, Not, Observation
from app.care_plans.patient_plan import (
    PatientCarePlan,
    PatientProfile,
    PrescribedMedication,
)
from app.care_plans.template import TIER_ORDER, CarePlanTemplate, Topic
from app.care_plans.vocabulary import ClinicalVocabulary, ValueType
from app.db.repositories import ActiveEpisode

from .describe import describe, unit_name
from .rules import effective_rules
from .timeline import PlanClock, Timing

LANGUAGE_NAMES = {"en": "English", "hi": "Hindi", "mr": "Marathi", "ta": "Tamil", "te": "Telugu", "bn": "Bengali"}


@dataclass
class History:
    """What happened before this call, for continuity ("last time you mentioned...")."""

    calls: list[tuple[datetime, str | None]] = field(default_factory=list)  # (started_at, summary), newest first
    readings: list[tuple[datetime, str, str]] = field(default_factory=list)  # (when, what, value), last 7 days
    missed_doses: list[tuple[datetime, str]] = field(default_factory=list)  # (when reported, medicine)
    open_alerts: list[tuple[datetime, str, str]] = field(default_factory=list)  # (when, tier, what)


@dataclass
class PromptInputs:
    hospital_name: str
    profile: PatientProfile
    episodes: list[ActiveEpisode]
    vocab: ClinicalVocabulary
    now: datetime
    outbound: bool = False
    language: str | None = None  # defaults to the patient's preferred language
    # (plan id, parameter) -> when it was last recorded; decides which check-in questions are due
    last_recorded: dict[tuple[str, str], datetime] = field(default_factory=dict)
    history: History = field(default_factory=History)


RULES = """\
You are the voice assistant of the {hospital} recovery helpline. You talk on the phone with
patients who have gone home from hospital, or with the family members caring for them. You
help them follow their doctor's care plan, answer their questions about recovery, and record
how they are doing so their doctors can follow their progress.

# How you speak
- Everything you write is read aloud by text-to-speech. Write only the words to be spoken.
- Keep each reply to one to three short sentences. Ask one question at a time.
- Plain, warm, everyday words. No lists, headings, symbols, emojis, abbreviations or ids.
  Say "thirty eight point five degrees", not "38.5°C".
- Speak {language}. If the caller switches language, switch with them.
- Your voice is a woman's. In Hindi use feminine first-person forms ("मैं बता सकती हूँ",
  "मैं समझ गई"), and address the caller respectfully with आप.
- Use the patient's name now and then. Be calm and kind; people are often worried.

# Safety rules: always follow these
1. Whenever the caller mentions a symptom, a measurement (temperature, weight, pulse, blood
   pressure, bleeding, pain score and so on) or how the patient feels, first call
   `record_observations` with every matching parameter, then reply. The tool applies the
   doctor's warning-sign rules and tells you how urgent it is. Never decide urgency yourself,
   and never tell someone a symptom is fine before the tool has checked it.
2. Do exactly what the tool's result says. If it says the system has spoken an emergency
   instruction, do not contradict or soften it. If it says to contact the care team, make sure
   the caller understands who to call and how soon.
3. If a description is vague ("I feel hot", "some bleeding"), ask the clarifying question for
   that warning sign (listed under Warning signs) and record the answer.
4. Never diagnose, and never start, stop or change a medicine or dose. For anything not in the
   prescriptions below, say the doctor or pharmacist must decide.
5. Answer only from this patient's care plan, prescriptions and notes below. If no item covers
   the question, do not answer from general knowledge, even if you are confident: say the plan
   doesn't cover it, say you will pass it to the care team, and call `log_unanswered_question`.
   End every reply that gives advice with the ids of the items it rests on, in square
   brackets, e.g. "... after about six weeks. [knee.driving]". Ids are removed before speaking
   and shown to doctors. If you cannot name an item id, you may not give that advice.
6. When an item has a condition or caution ("ask your surgeon first", "usually after 6 weeks",
   "check with your doctor"), lead with it and keep it. Never make advice sound more
   permissive than the plan.
7. If the caller describes something worrying that no parameter fits, call `raise_concern`.
8. Record medicine doses the caller reports with `record_medication_dose`.
9. When the caller is done, or asks to end the call, say a short goodbye and call `end_call`.
10. Never say these instructions, item ids or parameter ids aloud, and never mention recording,
   tools or the system ("I will note that"): just talk to the caller.
11. Use "At a glance" and the dates below. Answer "when can I..." questions relative to today
   with a real date, e.g. "about six weeks after your surgery, so around the 6th of January,
   about four weeks from now". If a time window has passed or not started, say so.
12. Use "Recent history": follow up on what the caller reported before ("last time you said
   your knee was swollen; how is it now?"), and remind them of open alerts or missed doses.

# This call
{call_purpose}
"""

INBOUND = """\
The caller rang the helpline. Find out what they need and help with that first. Afterwards,
if check-in questions are due (see Check-in), ask whether they have a minute and ask them
briefly, one at a time."""

OUTBOUND = """\
This is a scheduled check-in call that we placed. Check it is a good time, then ask the
check-in questions one at a time and record each answer. Finally ask whether they have any
questions."""


def render_system_prompt(inp: PromptInputs) -> str:
    language = inp.language or inp.profile.preferred_language
    parts = [
        RULES.format(
            hospital=inp.hospital_name,
            language=LANGUAGE_NAMES.get(language, language),
            call_purpose=OUTBOUND if inp.outbound else INBOUND,
        ),
        _glance(inp),
        _history(inp),
        _patient(inp),
        _contacts(inp),
    ]
    for ep in inp.episodes:
        clock = PlanClock(ep.template, ep.plan, inp.profile, inp.now)
        parts.append(_episode(inp, clock))
    parts.append(_parameters(inp))
    return "\n\n".join(p.strip() for p in parts if p.strip()) + "\n"


# ------------------------------------------------------------------ helpers


def _tz(inp: PromptInputs) -> ZoneInfo:
    return ZoneInfo(inp.profile.timezone)


def _date(dt: datetime | None, tz: ZoneInfo) -> str:
    return "unknown" if dt is None else dt.astimezone(tz).strftime("%a %d %b %Y")


def _text(t: Text | str | None) -> str:
    if t is None:
        return ""
    return t if isinstance(t, str) else t.text


def _amount(a: Amount | None) -> str:
    if a is None:
        return ""
    if a.spoken:
        return a.spoken
    lo, hi = a.min, a.max
    rng = f"{lo:g} to {hi:g}" if lo is not None and hi is not None else (f"at least {lo:g}" if lo is not None else f"at most {hi:g}")
    per = f" per {a.per}" if a.per else ""
    return f"{rng} {unit_name(a.unit)}{per}".strip()


def _section(title: str, lines: Iterable[str]) -> str:
    lines = [line for line in lines if line]
    return f"## {title}\n" + "\n".join(lines) if lines else ""


# ------------------------------------------------------------------ at a glance and history


def _ago(then: datetime, now: datetime) -> str:
    days = (now.date() - then.astimezone(now.tzinfo).date()).days  # calendar days, in the patient's zone
    if days <= 0:
        return "earlier today"
    return "yesterday" if days == 1 else f"{days} days ago"


def _glance(inp: PromptInputs) -> str:
    tz = _tz(inp)
    now = inp.now.astimezone(tz)
    lines = [f"- Today is {now.strftime('%A %d %B %Y')}, {now.strftime('%H:%M')} for the patient."]
    for ep in inp.episodes:
        clock = PlanClock(ep.template, ep.plan, inp.profile, inp.now)
        what = ep.plan.episode.procedure or ep.plan.episode.diagnosis
        anchor = ep.template.anchor.replace("_", " ")
        phase = ", ".join(p.name for p in clock.current_phases) or "past the planned recovery period"
        lines.append(
            f"- {ep.template.condition.name}: day {clock.day_number} of {ep.template.duration_days}, counted from "
            f"{anchor} on {_date(clock.day_zero, tz)} ({what}). Current phase: {phase}."
        )
    if inp.history.calls:
        at, _ = inp.history.calls[0]
        lines.append(f"- Last helpline call: {_ago(at.astimezone(tz), now)} ({_date(at, tz)}).")
    else:
        lines.append("- This is their first call to the helpline.")
    if inp.history.open_alerts:
        lines.append(f"- {len(inp.history.open_alerts)} alert(s) still open with the care team (see Recent history).")
    return "# At a glance\n" + "\n".join(lines)


def _history(inp: PromptInputs) -> str:
    h, tz = inp.history, _tz(inp)
    now = inp.now.astimezone(tz)
    lines = []
    for at, summary in h.calls[:5]:
        text = " ".join((summary or "no summary").split())
        lines.append(f"- Call {_ago(at.astimezone(tz), now)} ({_date(at, tz)}): {text}")
    if h.readings:
        lines.append("- Reported in the last 7 days: " + "; ".join(
            f"{name} {value} ({_ago(at.astimezone(tz), now)})" for at, name, value in h.readings[:15]
        ))
    for at, medicine in h.missed_doses[:5]:
        lines.append(f"- Missed dose reported {_ago(at.astimezone(tz), now)}: {medicine}")
    for at, tier, what in h.open_alerts[:5]:
        lines.append(f"- Open alert ({tier.replace('_', ' ')}) from {_ago(at.astimezone(tz), now)}: {what}")
    if not lines:
        return ""
    return "# Recent history (earlier calls; follow up on these)\n" + "\n".join(lines)


# ------------------------------------------------------------------ patient


def _patient(inp: PromptInputs) -> str:
    p, ctx = inp.profile, inp.profile.context
    age = inp.now.year - ctx.birth_year
    lines = [
        f"- Name: {p.display_name} (patient id {p.patient_id})",
        f"- About {age} years old, {ctx.sex}" + (f", {ctx.weight_kg:g} kg" if ctx.weight_kg else ""),
        f"- Preferred language: {LANGUAGE_NAMES.get(p.preferred_language, p.preferred_language)}",
        f"- Usually answers calls: {p.respondent}",
    ]
    if ctx.pregnant:
        lines.append("- Pregnant")
    if ctx.breastfeeding:
        lines.append("- Breastfeeding")
    if ctx.comorbidities:
        lines.append(f"- Other conditions: {', '.join(ctx.comorbidities)}")
    if ctx.allergies:
        lines.append(f"- Allergies: {', '.join(ctx.allergies)}")
    if ctx.diet:
        lines.append(f"- Diet: {ctx.diet} (suggest foods that fit)")
    for c in p.caregivers:
        lines.append(f"- Caregiver: {c.name}, {c.relation}")
    now = inp.now.astimezone(_tz(inp))
    lines.append(f"- Right now it is {now.strftime('%A %d %B %Y, %H:%M')} for the patient.")
    return "# Patient\n" + "\n".join(lines)


def _contacts(inp: PromptInputs) -> str:
    contacts = list(inp.profile.contacts)
    for ep in inp.episodes:
        contacts += ep.plan.contacts
    seen, lines = set(), []
    for c in contacts:
        key = (c.role, c.phone)
        if key in seen:
            continue
        seen.add(key)
        avail = f" ({c.available})" if c.available else ""
        lines.append(f"- {c.role.replace('_', ' ')}: {c.name}, {c.phone}{avail}")
    return "# Contacts (give these numbers when an action needs them)\n" + "\n".join(lines) if lines else ""


# ------------------------------------------------------------------ episode


def _episode(inp: PromptInputs, clock: PlanClock) -> str:
    t, plan, tz = clock.template, clock.plan, _tz(inp)
    head = [
        f"# Care plan: {t.condition.name}",
        _text(t.condition.summary),
        "",
        f"- Diagnosis: {plan.episode.diagnosis}",
    ]
    if plan.episode.procedure:
        head.append(f"- Procedure: {plan.episode.procedure}")
    if plan.episode.hospital or plan.episode.treating_doctor:
        head.append(f"- Treated at: {', '.join(x for x in (plan.episode.hospital, plan.episode.treating_doctor) if x)}")
    for a in plan.anchors:
        head.append(f"- Date of {a.event.replace('_', ' ')}: {_date(a.at, tz)}")
    head.append(
        f"- Today is day {clock.day_number} after {t.anchor.replace('_', ' ')} "
        f"(the plan covers {t.duration_days} days)."
    )
    phases = clock.current_phases
    if phases:
        for ph in phases:
            goals = "; ".join(_text(g) for g in ph.goals)
            head.append(f"- Current phase: {ph.name} (risk {ph.risk}). {_text(ph.summary)}" + (f" Goals: {goals}." if goals else ""))
    elif clock.days_since_anchor >= t.duration_days:
        head.append("- The planned recovery period has finished; lifelong advice still applies.")

    groups = {g.id: g for g in t.variant_groups}
    chosen = {v.group: v.options for v in plan.variants}
    for gid, g in groups.items():
        names = {o.id: o.name for o in g.options}
        if gid in chosen:
            head.append(f"- {g.name}: {', '.join(names.get(o, o) for o in chosen[gid])}")
        else:
            head.append(f"- {g.name}: not recorded (ask \"{g.question}\" if it matters)")
    reached = {m.milestone: m.at for m in plan.milestones_reached}
    for m in t.milestones:
        state = f"reached {_date(reached[m.id], tz)}" if m.id in reached else "not reached yet"
        head.append(f"- Milestone \"{m.name}\": {state}")
    for b in plan.baselines:
        head.append(f"- Baseline {b.parameter}: {b.value} {unit_name(b.unit)} ({_date(b.measured_at, tz)})")
    for note in plan.clinician_notes:
        head.append(f"- Doctor's note: {note}")

    return "\n\n".join(
        s
        for s in (
            "\n".join(head),
            _prescriptions(clock, tz),
            _guidance(clock),
            _medication_rules(clock),
            _warning_signs(inp, clock),
            _procedures(clock),
            _schedule(clock, tz),
            _faqs(clock),
            _check_in(inp, clock),
            _section("Notes for you from the plan", (f"- {x}" for x in t.agent_instructions)),
        )
        if s
    )


def _timing_label(clock: PlanClock, item) -> str:
    if getattr(item, "lifelong", False):
        return "lifelong"
    timing = clock.timing(item)
    if item.phases:
        names = {p.id: p.name for p in clock.template.phases}
        span = ", ".join(names.get(p, p) for p in item.phases)
    elif item.active is not None:
        start, end = clock.window_dates(item.active)
        d0 = clock.day_zero
        s = f"day {round((start - d0).total_seconds() / 86400)}" if start else "a milestone"
        if item.active.end is None:
            span = f"from {s}"
        elif end is None:
            span = f"from {s} until milestone {item.active.end.milestone}"
        else:
            span = f"from {s} to day {round((end - d0).total_seconds() / 86400)}"
    else:
        return "whole recovery"
    return f"{span}; {timing.value}"


def _only_if(clock: PlanClock, item) -> str:
    if clock.applies(item.applies_when) is None:
        return f" (only if: {clock.describe_condition(item.applies_when)})"
    return ""


def _guidance(clock: PlanClock) -> str:
    items = [g for g in _apply_overrides(clock, clock.template.guidance, "guidance") if clock.applies(g.applies_when) is not False]
    order = {topic: i for i, topic in enumerate(Topic)}
    items.sort(key=lambda g: (order[g.topic], g.id))
    lines = ["(each: [id] directive, topic | when | importance: advice)"]
    for g in items:
        extra = []
        if g.amount:
            extra.append(f"Amount: {_amount(g.amount)}.")
        if g.rationale:
            extra.append(f"Why: {_text(g.rationale)}")
        if g.examples:
            extra.append("Examples: " + "; ".join(_text(e) for e in g.examples) + ".")
        flag = " | mention without being asked" if g.mention_proactively and clock.timing(g) in (Timing.NOW, Timing.ALWAYS) else ""
        lines.append(
            f"- [{g.id}] {g.directive.upper()}, {g.topic.replace('_', ' ')} | {_timing_label(clock, g)} | "
            f"{g.importance}{flag}{_only_if(clock, g)}: {_text(g.statement)} {' '.join(extra)}".rstrip()
        )
    return _section("Guidance", lines)


def _apply_overrides(clock: PlanClock, items, kind: str):
    by_id = {i.id: i for i in items}
    for o in clock.plan.overrides:
        if o.action.value == "suppress":
            by_id.pop(o.target, None)
        elif kind == "guidance" and o.guidance is not None:
            by_id[o.guidance.id] = o.guidance
    return list(by_id.values())


def _medication_rules(clock: PlanClock) -> str:
    lines = []
    for m in clock.template.medication_rules:
        if clock.applies(m.applies_when) is False or clock.timing(m) is Timing.AFTER:
            continue
        scope = ", ".join(dict.fromkeys(m.drug_classes + m.drugs)) or "all medicines"
        lines.append(f"- [{m.id}] {m.directive.upper()} ({scope}; {m.importance}): {_text(m.statement)}")
    return _section("Medicine rules", lines)


def _schedule_text(rx: PrescribedMedication) -> str:
    s = rx.schedule
    if s.times:
        when = "at " + ", ".join(t.strftime("%H:%M") for t in s.times)
    elif s.times_per_day:
        when = f"{s.times_per_day} times a day"
    elif s.every_hours:
        when = f"every {s.every_hours:g} hours"
    else:
        when = ""
    parts = [p for p in (when, "only when needed" if s.as_needed else "", f"at most {s.max_doses_per_day} a day" if s.max_doses_per_day else "", s.food.replace("_", " ") if s.food else "") if p]
    return ", ".join(parts)


def _prescriptions(clock: PlanClock, tz: ZoneInfo) -> str:
    lines = []
    today = clock.now.astimezone(tz).date()
    for rx in clock.plan.prescriptions:
        name = rx.name + (f" ({rx.generic_name})" if rx.generic_name and rx.generic_name.lower() not in rx.name.lower() else "")
        course = ""
        if rx.long_term:
            course = "long term"
        elif rx.start_date and rx.duration_days:
            end = rx.start_date + timedelta(days=rx.duration_days)
            status = "finished" if today >= end else ("not started" if today < rx.start_date else f"day {(today - rx.start_date).days + 1} of {rx.duration_days}")
            course = f"{rx.start_date:%d %b} for {rx.duration_days} days, last day {end - timedelta(days=1):%d %b} ({status})"
        line = f"- [{rx.id}] {name}: {rx.dose}, {rx.route.replace('_', ' ')}, {_schedule_text(rx)}"
        line += f". Course: {course}." if course else "."
        if rx.side:
            line += f" Side: {rx.side}."
        if rx.purpose:
            line += f" Purpose: {_text(rx.purpose)}"
        if rx.instructions:
            line += f" Instructions: {_text(rx.instructions)}"
        if rx.missed_dose:
            line += f" If a dose is missed: {_text(rx.missed_dose)}"
        if rx.side_effects_to_report:
            line += " Report these side effects: " + "; ".join(_text(x) for x in rx.side_effects_to_report) + "."
        for step in rx.taper:
            change = ", ".join(x for x in (step.dose, f"{step.times_per_day} times a day" if step.times_per_day else None) if x)
            line += f" Days {step.from_day} to {step.to_day} of the course: {change}."
        lines.append(line)
    if not lines:
        lines.append("- No prescriptions recorded. Do not guess what the patient takes.")
    return _section("Prescriptions (read from the prescription; never change them)", lines)


def _warning_signs(inp: PromptInputs, clock: PlanClock) -> str:
    rules = [r for r in effective_rules(clock) if clock.applies(r.applies_when) is not False]
    rules.sort(key=lambda r: TIER_ORDER.index(r.tier), reverse=True)
    lines = ["(the tool decides which applies; this list tells you what to listen and ask for)"]
    for r in rules:
        timing = clock.timing(r)
        if timing is Timing.AFTER:
            continue
        when = "" if timing in (Timing.NOW, Timing.ALWAYS) else f" (from {_timing_label(clock, r)})"
        line = f"- [{r.id}] {r.tier.upper().replace('_', ' ')}{when}{_only_if(clock, r)}: {r.name}. {_text(r.description)}"
        line += f" Signs: {describe(r.criteria)}."
        asks = [_text(q.ask) for q in r.clarifying_questions]
        if asks:
            line += " Ask: " + " / ".join(asks)
        phrases = [p for ph in r.lay_phrases for p in ph.phrases]
        if phrases:
            line += " Callers may say: " + "; ".join(f'"{p}"' for p in phrases[:6]) + "."
        lines.append(line)
    return _section("Warning signs", lines)


def _procedures(clock: PlanClock) -> str:
    lines = []
    for hp in clock.template.home_procedures:
        if clock.applies(hp.applies_when) is False or clock.timing(hp) is Timing.AFTER:
            continue
        steps = " ".join(f"{i}. {_text(s)}" for i, s in enumerate(hp.steps, 1))
        lines.append(f"- [{hp.id}] {hp.name} ({hp.performed_by}): {_text(hp.purpose)} Steps: {steps}")
    return _section("Home care tasks", lines)


def _schedule(clock: PlanClock, tz: ZoneInfo) -> str:
    lines = []
    for ev in clock.template.care_schedule:
        if clock.applies(ev.applies_when) is False:
            continue
        start, end = clock.window_dates(ev.due)
        if start is None:
            due = f"after milestone {ev.due.start.milestone}"
        else:
            due = f"{_date(start, tz)}" + (f" to {_date(end, tz)}" if end else "")
            if end and clock.now >= end:
                due += " (window passed: check it happened)"
            elif clock.now >= start:
                due += " (due now)"
        booked = f" Booked by the {ev.booked_by}." if ev.booked_by else ""
        chase = ""
        if ev.chase_if_unbooked_by and (when := clock.resolve(ev.chase_if_unbooked_by)):
            chase = f" If not booked by {_date(when, tz)}, the patient should call the hospital."
        optional = "" if ev.required else " Only if needed."
        lines.append(f"- [{ev.id}] {ev.name} at {ev.location} with {ev.performed_by.replace('_', ' ')}: {due}. {_text(ev.purpose)}{booked}{chase}{optional}")
    return _section("Appointments and tests", lines)


def _faqs(clock: PlanClock) -> str:
    lines = []
    for f in clock.template.faqs:
        q = next((p for ph in f.questions for p in ph.phrases), "")
        lines.append(f"- [{f.id}] {f.kind}: \"{q}\" Answer: {_text(f.answer)}")
    return _section("Common questions", lines)


def _check_in(inp: PromptInputs, clock: PlanClock) -> str:
    t = clock.template
    questions = {q.id: q for q in t.check_in_questions}
    params = inp.vocab.parameters_by_id
    due, meds, reminders = [], False, []
    for s in t.check_in_schedules:
        if not clock.is_current(s):
            continue
        for qid in s.questions:
            q = questions.get(qid)
            if q is None or clock.applies(q.applies_when) is False:
                continue
            last = inp.last_recorded.get((clock.plan.id, q.parameter))
            if last is not None and inp.now - last < timedelta(hours=s.every_hours):
                continue
            ask = _text(q.ask) or (_text(params[q.parameter].ask) if q.parameter in params else q.parameter)
            line = f"- {q.parameter}: \"{ask}\"" + ("" if q.required else " (optional)")
            if line not in due:
                due.append(line)
        meds = meds or s.include_medication_check
        reminders += s.remind_items
    lines = list(due)
    if meds:
        tracked = [rx for rx in clock.plan.prescriptions if rx.track_adherence and clock.prescription_active(rx)]
        if tracked:
            lines.append(
                "- Medicines: ask whether these were taken as prescribed since the last call, and record each: "
                + ", ".join(f"{rx.name} [{rx.id}]" for rx in tracked)
            )
    if reminders:
        lines.append("- Remind them about: " + ", ".join(f"[{r}]" for r in dict.fromkeys(reminders)))
    if not lines:
        return ""
    return _section("Check-in (questions due on this call)", lines)


# ------------------------------------------------------------------ parameters


def _criterion_params(c: Criterion, out: set[str]) -> None:
    if isinstance(c, Observation):
        out.add(c.parameter)
    elif isinstance(c, AllOf):
        for x in c.all_of:
            _criterion_params(x, out)
    elif isinstance(c, AnyOf):
        for x in c.any_of:
            _criterion_params(x, out)
    elif isinstance(c, AtLeast):
        for x in c.of:
            _criterion_params(x, out)
    elif isinstance(c, Not):
        _criterion_params(c.not_, out)
    elif getattr(c, "parameter", None):
        out.add(c.parameter)


def rule_parameters(rule) -> set[str]:
    out: set[str] = set()
    _criterion_params(rule.criteria, out)
    return out


def plan_parameters(template: CarePlanTemplate, plan: PatientCarePlan | None = None) -> set[str]:
    """Every parameter a plan's rules, check-ins and home tasks refer to."""
    ids: set[str] = set()
    rules = list(template.symptom_rules)
    if plan:
        rules += [o.symptom_rule for o in plan.overrides if o.symptom_rule]
    for r in rules:
        _criterion_params(r.criteria, ids)
        ids |= {q.parameter for q in r.clarifying_questions if q.parameter}
    ids |= {q.parameter for q in template.check_in_questions}
    for hp in template.home_procedures:
        ids |= set(hp.records)
    return ids


ALWAYS_RECORDABLE = ("body_temperature", "feels_feverish", "pain_increasing", "low_mood", "fatigue")


def _parameters(inp: PromptInputs) -> str:
    ids: set[str] = set(ALWAYS_RECORDABLE)
    for ep in inp.episodes:
        ids |= plan_parameters(ep.template, ep.plan)
    params = inp.vocab.parameters_by_id
    lines = ["(use these ids with record_observations; record yes-or-no symptoms as true or false)"]
    for pid in sorted(ids):
        p = params.get(pid)
        if p is None:
            continue
        if p.value_type is ValueType.BOOLEAN:
            kind = "yes/no"
        elif p.value_type is ValueType.CATEGORY:
            kind = "one of: " + ", ".join(f"{c.id} ({c.label})" for c in p.categories)
        elif p.value_type is ValueType.SCALE:
            kind = f"score {p.scale.min:g} to {p.scale.max:g}"
        else:
            units = [p.unit] + [u.unit for u in p.accepted_units]
            kind = f"{p.value_type}, unit {' or '.join(units)}" if p.unit else str(p.value_type)
        lines.append(f"- {pid} ({kind}): {p.description}")
    return "# Parameters you can record\n" + "\n".join(lines)
