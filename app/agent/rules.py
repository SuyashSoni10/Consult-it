"""Deterministic symptom triage.

The agent records what the caller reports as readings; this module evaluates every symptom
rule's criteria tree against them and returns the matches, most urgent first. Urgency is
decided here, in code the clinician's thresholds drive, never by the language model.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from app.care_plans.criteria import (
    CHANGE_OPS,
    AllOf,
    AnyOf,
    AtLeast,
    Criterion,
    Not,
    Observation,
    Op,
    Unresolved,
)
from app.care_plans.patient_plan import OverrideAction
from app.care_plans.template import TIER_ORDER, SymptomRule, Tier
from app.care_plans.vocabulary import ClinicalParameter, ClinicalVocabulary, ValueType

from .timeline import PlanClock

FRESH_HOURS = 24  # a reading older than this no longer describes how the patient is now

Value = bool | float | str


@dataclass(frozen=True)
class Reading:
    """One recorded value, already in the parameter's canonical unit."""

    parameter: str
    value: Value
    recorded_at: datetime
    onset_at: datetime | None = None  # when the patient says it started


@dataclass
class RuleMatch:
    rule: SymptomRule
    plan_id: str
    escalated_from: str | None = None  # a self-care rule that didn't get better in time
    because: list[str] = field(default_factory=list)  # parameters behind the match, for the agent

    @property
    def urgency(self) -> int:
        return TIER_ORDER.index(self.rule.tier)


@dataclass
class Evaluator:
    vocab: ClinicalVocabulary
    readings: list[Reading]
    now: datetime
    baselines: dict[str, Value] = field(default_factory=dict)  # canonical units
    fresh_hours: float = FRESH_HOURS

    def __post_init__(self) -> None:
        self._by_param: dict[str, list[Reading]] = defaultdict(list)
        for r in sorted(self.readings, key=lambda r: r.recorded_at):
            self._by_param[r.parameter].append(r)

    # ---------------------------------------------------------------- public

    def holds(self, c: Criterion) -> bool:
        return self.since(c) is not None

    def since(self, c: Criterion) -> datetime | None:
        """When `c` became true (None if it isn't true now). Used for `sustained_hours` and
        "no better after N hours" escalations."""
        if isinstance(c, Observation):
            return self._observation_since(c)
        if isinstance(c, Unresolved):
            return None  # never treated as met
        if isinstance(c, AllOf):
            times = [self.since(x) for x in c.all_of]
            return None if None in times else max(times)
        if isinstance(c, AnyOf):
            times = [t for x in c.any_of if (t := self.since(x)) is not None]
            return min(times) if times else None
        if isinstance(c, AtLeast):
            times = sorted(t for x in c.of if (t := self.since(x)) is not None)
            return times[c.at_least - 1] if len(times) >= c.at_least else None
        if isinstance(c, Not):
            return None if self.holds(c.not_) else self.now
        raise TypeError(f"unknown criterion {type(c).__name__}")

    def latest(self, parameter: str) -> Reading | None:
        history = self._by_param.get(parameter, [])
        if history and history[-1].recorded_at >= self.now - timedelta(hours=self.fresh_hours):
            return history[-1]
        return None

    # --------------------------------------------------------------- leaves

    def _param(self, obs: Observation) -> ClinicalParameter | None:
        return self.vocab.parameters_by_id.get(obs.parameter)

    def _observation_since(self, obs: Observation) -> datetime | None:
        param = self._param(obs)
        latest = self.latest(obs.parameter)
        if param is None or latest is None:
            return None
        if obs.op in CHANGE_OPS:
            return latest.recorded_at if self._change_holds(obs, param, latest) else None
        if obs.op in (Op.RISING, Op.FALLING, Op.NOT_IMPROVING):
            return latest.recorded_at if self._trend_holds(obs, param, latest) else None

        test = self._value_test(obs, param)
        if test is None or not test(latest.value):
            return None
        # Start of the current run of matching readings, or the onset the patient gave.
        history = self._by_param[obs.parameter]
        start = latest
        for r in reversed(history):
            if not test(r.value):
                break
            start = r
        since = min(t for t in (start.recorded_at, start.onset_at, latest.onset_at) if t is not None)
        if obs.sustained_hours and self.now - since < timedelta(hours=obs.sustained_hours):
            return None
        return since

    def _threshold(self, param: ClinicalParameter, value: float, unit: str | None, *, difference=False) -> float:
        return param.to_canonical(value, unit, difference=difference) if param.value_type is ValueType.NUMBER else value

    def _value_test(self, obs: Observation, param: ClinicalParameter):
        op = obs.op
        if op is Op.PRESENT:
            return lambda v: v is True
        if op is Op.ABSENT:
            return lambda v: v is False
        if op is Op.IN:
            allowed = set(obs.values)
            return lambda v: v in allowed
        if op in (Op.EQ, Op.NE):
            target = (
                self._threshold(param, obs.value, obs.unit) if isinstance(obs.value, int | float) else obs.value
            )
            return (lambda v: v == target) if op is Op.EQ else (lambda v: v != target)
        if not isinstance(obs.value, int | float):
            return None
        x = self._threshold(param, obs.value, obs.unit)

        def numeric(test):
            return lambda v: isinstance(v, int | float) and not isinstance(v, bool) and test(v)

        if op is Op.GT:
            return numeric(lambda v: v > x)
        if op is Op.GTE:
            return numeric(lambda v: v >= x)
        if op is Op.LT:
            return numeric(lambda v: v < x)
        if op is Op.LTE:
            return numeric(lambda v: v <= x)
        if op is Op.BETWEEN:
            hi = self._threshold(param, obs.value_high, obs.unit)
            return numeric(lambda v: x <= v <= hi)
        return None

    def _earlier(self, obs: Observation, latest: Reading) -> list[Reading]:
        window_start = latest.recorded_at - timedelta(hours=obs.over_hours or 0)
        return [
            r
            for r in self._by_param[obs.parameter]
            if window_start <= r.recorded_at < latest.recorded_at and _is_number(r.value)
        ]

    def _change_holds(self, obs: Observation, param: ClinicalParameter, latest: Reading) -> bool:
        if not _is_number(latest.value):
            return False
        if obs.from_baseline:
            base = self.baselines.get(obs.parameter)
            refs = [base] if _is_number(base) else []
        else:
            refs = [r.value for r in self._earlier(obs, latest)]
        if not refs:
            return False
        rising = obs.op is Op.INCREASED_BY
        ref = min(refs) if rising else max(refs)
        delta = (latest.value - ref) if rising else (ref - latest.value)
        if obs.percent:
            return ref != 0 and delta / abs(ref) * 100 >= obs.value
        return delta >= self._threshold(param, obs.value, obs.unit, difference=True)

    def _trend_holds(self, obs: Observation, param: ClinicalParameter, latest: Reading) -> bool:
        earlier = self._earlier(obs, latest)
        if not earlier or not _is_number(latest.value):
            return False
        first = earlier[0].value
        if obs.op is Op.RISING:
            return latest.value > first
        if obs.op is Op.FALLING:
            return latest.value < first
        if param.worse_when == "higher":
            return latest.value >= first
        if param.worse_when == "lower":
            return latest.value <= first
        return latest.value == first


def _is_number(v) -> bool:
    return isinstance(v, int | float) and not isinstance(v, bool)


# ------------------------------------------------------------------ rules


def effective_rules(clock: PlanClock) -> list[SymptomRule]:
    """The template's rules with this patient's overrides applied (replace, suppress, add)."""
    rules = {r.id: r for r in clock.template.symptom_rules}
    for o in clock.plan.overrides:
        if o.action is OverrideAction.SUPPRESS:
            rules.pop(o.target, None)
        elif isinstance(o.item, SymptomRule):
            rules[o.item.id] = o.item
    return list(rules.values())


def evaluate(clock: PlanClock, evaluator: Evaluator) -> list[RuleMatch]:
    """Every rule that matches now, most urgent first."""
    rules = [r for r in effective_rules(clock) if clock.is_current(r)]
    by_id = {r.id: r for r in rules}
    matches: dict[str, RuleMatch] = {}
    for rule in rules:
        since = evaluator.since(rule.criteria)
        if since is None:
            continue
        matches.setdefault(rule.id, RuleMatch(rule, clock.plan.id))
        nb = rule.if_no_better
        if nb and nb.escalate_to in by_id and evaluator.now - since >= timedelta(hours=nb.after_hours):
            target = by_id[nb.escalate_to]
            matches.setdefault(target.id, RuleMatch(target, clock.plan.id, escalated_from=rule.id))
    return sorted(matches.values(), key=lambda m: m.urgency, reverse=True)


def most_urgent(matches: list[RuleMatch]) -> RuleMatch | None:
    return max(matches, key=lambda m: m.urgency, default=None)


NEEDS_CARE_TEAM = frozenset({Tier.CONTACT_DOCTOR, Tier.URGENT_VISIT, Tier.EMERGENCY})
