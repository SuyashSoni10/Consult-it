"""The rule engine against the real extracted plans: does each reading trigger the right tier?"""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app.agent.rules import Evaluator, Reading, evaluate, most_urgent
from app.agent.timeline import PlanClock, Timing
from app.agent.tools import ValueProblem, parse_value
from app.care_plans.criteria import Observation
from app.care_plans.template import CarePlanTemplate, Tier
from app.care_plans.vocabulary import ClinicalVocabulary

from .factories import episode, profile

DATA = Path(__file__).parent.parent / "data"
NOW = datetime(2026, 11, 30, 6, 0, tzinfo=UTC)


@pytest.fixture(scope="module")
def vocab() -> ClinicalVocabulary:
    return ClinicalVocabulary.model_validate_json((DATA / "vocabulary.json").read_text())


def plan(name: str) -> CarePlanTemplate:
    return CarePlanTemplate.model_validate_json((DATA / "care_plans" / f"{name}.json").read_text())


def triage(vocab, template, readings, *, day=5, now=NOW, **episode_extra):
    ep = episode(template, now, day, **episode_extra)
    clock = PlanClock(template, ep, profile(), now)
    return evaluate(clock, Evaluator(vocab, readings, now))


def r(param, value, hours_ago=0.0, onset_hours_ago=None):
    onset = NOW - timedelta(hours=onset_hours_ago) if onset_hours_ago is not None else None
    return Reading(param, value, NOW - timedelta(hours=hours_ago), onset)


def top(matches):
    m = most_urgent(matches)
    return (m.rule.id, m.rule.tier) if m else None


# ---------------------------------------------------------------- emergencies


@pytest.mark.parametrize(
    ("plan_id", "readings", "rule"),
    [
        ("knee-replacement", [r("calf_pain_or_swelling", True)], "knee.rf.dvt"),
        ("knee-replacement", [r("breathing_difficulty", True)], "knee.rf.chest_breathing"),
        ("dengue", [r("bleeding_gums_or_nose", True)], None),  # checked below for the tier only
        ("cabg", [r("chest_pain_like_before_surgery", True)], "cabg.rf.emergency"),
        ("heart-attack", [r("chest_pain", True, onset_hours_ago=0.5)], "mi.rf.heart_attack"),
        ("stroke", [r("face_droop", True)], None),
    ],
)
def test_red_flags_reach_emergency_or_urgent(vocab, plan_id, readings, rule):
    rule_id, tier = top(triage(vocab, plan(plan_id), readings))
    assert tier in (Tier.EMERGENCY, Tier.URGENT_VISIT)
    if rule:
        assert rule_id == rule


def test_every_plan_has_a_reachable_emergency(vocab):
    """Each plan's emergency rules can actually fire: a single 'yes' or threshold breach somewhere triggers one."""
    for f in sorted((DATA / "care_plans").glob("*.json")):
        t = plan(f.stem)
        fired = False
        for rule in (x for x in t.symptom_rules if x.tier is Tier.EMERGENCY):
            readings = _satisfying(vocab, rule.criteria)
            if readings and any(m.rule.tier is Tier.EMERGENCY for m in triage(vocab, t, readings, day=_day_for(t, rule))):
                fired = True
                break
        assert fired, f"{t.id}: no emergency rule could be triggered"


def _day_for(t: CarePlanTemplate, rule) -> float:
    if not rule.phases:
        return 1
    phase = next(p for p in t.phases if p.id in rule.phases)
    start = phase.window.start.offset_days if phase.window.start and phase.window.start.milestone is None else 0
    return start + 0.5


def _satisfying(vocab, c) -> list[Reading]:
    """Readings that make one branch of `c` true, built from its first satisfiable leaves."""
    from app.care_plans.criteria import AllOf, AnyOf, AtLeast, Op

    if isinstance(c, Observation):
        param = vocab.parameters_by_id[c.parameter]
        onset = c.sustained_hours + 1 if c.sustained_hours else None
        if c.op is Op.PRESENT:
            return [r(c.parameter, True, onset_hours_ago=onset)]
        if c.op is Op.IN:
            return [r(c.parameter, c.values[0], onset_hours_ago=onset)]
        if c.op in (Op.GT, Op.GTE, Op.LT, Op.LTE):
            x = param.to_canonical(c.value, c.unit) if c.unit else c.value
            x = x + 1 if c.op in (Op.GT, Op.GTE) else x - 1
            return [r(c.parameter, x, onset_hours_ago=onset)]
        return []
    if isinstance(c, AnyOf):
        return next((rs for x in c.any_of if (rs := _satisfying(vocab, x))), [])
    if isinstance(c, AllOf):
        parts = [_satisfying(vocab, x) for x in c.all_of]
        return [x for p in parts for x in p] if all(parts) else []
    if isinstance(c, AtLeast):
        parts = [p for x in c.of if (p := _satisfying(vocab, x))]
        return [x for p in parts[: c.at_least] for x in p] if len(parts) >= c.at_least else []
    return []


# ---------------------------------------------------------------- thresholds and time


def test_temperature_threshold_and_units(vocab):
    knee = plan("knee-replacement")
    assert top(triage(vocab, knee, [r("body_temperature", 38.0)])) is None
    assert top(triage(vocab, knee, [r("body_temperature", 38.6)])) == ("knee.rf.wound_pain", Tier.CONTACT_DOCTOR)


def test_fahrenheit_is_inferred_from_plausibility(vocab):
    temp = vocab.parameters_by_id["body_temperature"]
    assert parse_value(temp, 102, None) == pytest.approx(38.89, abs=0.01)  # "my temperature is 102"
    assert parse_value(temp, 38.5, None) == 38.5
    with pytest.raises(ValueProblem):
        parse_value(temp, 3, None)


@pytest.mark.parametrize("unit", ["F", "°F", "fahrenheit", "degF", "[degF]", None])
def test_fahrenheit_spellings(vocab, unit):
    """101 F is 38.3 C: over the knee plan's 38.3 threshold whichever way the model writes the unit."""
    assert parse_value(vocab.parameters_by_id["body_temperature"], 101, unit) == pytest.approx(38.33, abs=0.01)


def test_value_parsing(vocab):
    p = vocab.parameters_by_id
    assert parse_value(p["chest_pain"], "haan", None) is True
    assert parse_value(p["chest_pain"], "no", None) is False
    assert parse_value(p["wound_discharge"], "Pus", None) == "pus"
    with pytest.raises(ValueProblem):
        parse_value(p["wound_discharge"], "purple", None)
    with pytest.raises(ValueProblem):
        parse_value(p["incision_pain_score"], 14, None)


def test_sustained_chest_pain_needs_15_minutes(vocab):
    mi = plan("heart-attack")
    short = top(triage(vocab, mi, [r("chest_pain", True, onset_hours_ago=0.05)]))
    assert short == ("mi.sc.angina", Tier.SELF_CARE)
    long = top(triage(vocab, mi, [r("chest_pain", True, onset_hours_ago=0.5)]))
    assert long == ("mi.rf.heart_attack", Tier.EMERGENCY)


def test_weight_gain_over_24_hours(vocab):
    hf = plan("heart-failure")
    readings = [r("body_weight", 70.0, hours_ago=20), r("body_weight", 71.2)]
    assert top(triage(vocab, hf, readings)) == ("hf.rf.fluid_build_up", Tier.CONTACT_DOCTOR)
    steady = [r("body_weight", 70.0, hours_ago=20), r("body_weight", 70.3)]
    assert not [m for m in triage(vocab, hf, steady) if m.rule.tier is Tier.CONTACT_DOCTOR]


def test_stale_readings_do_not_count(vocab):
    knee = plan("knee-replacement")
    assert top(triage(vocab, knee, [r("calf_pain_or_swelling", True, hours_ago=30)])) is None
    assert top(triage(vocab, knee, [r("calf_pain_or_swelling", False)])) is None


def test_a_later_no_clears_an_earlier_yes(vocab):
    knee = plan("knee-replacement")
    readings = [r("calf_pain_or_swelling", True, hours_ago=2), r("calf_pain_or_swelling", False)]
    assert top(triage(vocab, knee, readings)) is None


def test_phase_limits_rules(vocab):
    """The heart attack 'expected tiredness' rule applies in the first weeks only."""
    mi = plan("heart-attack")
    early = {m.rule.id for m in triage(vocab, mi, [r("fatigue", True)], day=3)}
    late = {m.rule.id for m in triage(vocab, mi, [r("fatigue", True)], day=40)}
    assert "mi.exp.tired_low" in early and "mi.exp.tired_low" not in late


def test_self_care_escalates_when_no_better(vocab):
    """Angina that hasn't settled within 15 minutes escalates to the heart attack rule."""
    mi = plan("heart-attack")
    matches = triage(vocab, mi, [r("chest_pain", True, onset_hours_ago=0.3)])
    assert most_urgent(matches).rule.id == "mi.rf.heart_attack"


def test_variant_applicability(vocab):
    """CABG leg-wound check-in only applies when the vein came from the leg."""
    cabg = plan("cabg")
    leg = episode(cabg, NOW, 5, variants=[{"group": "cabg.graft", "options": ["cabg.graft.leg"]}])
    chest = episode(cabg, NOW, 5, variants=[{"group": "cabg.graft", "options": ["cabg.graft.chest_only"]}])
    q = next(q for q in cabg.check_in_questions if q.id == "cabg.ci.leg")
    assert PlanClock(cabg, leg, profile(), NOW).applies(q.applies_when) is True
    assert PlanClock(cabg, chest, profile(), NOW).applies(q.applies_when) is False
    unknown = episode(cabg, NOW, 5, variants=[])
    assert PlanClock(cabg, unknown, profile(), NOW).applies(q.applies_when) is None


def test_clock_phases_and_timing(vocab):
    knee = plan("knee-replacement")
    clock = PlanClock(knee, episode(knee, NOW, 20), profile(), NOW)
    assert clock.day_number == 20
    assert [p.id for p in clock.current_phases] == ["knee.ph.mid"]
    sports = next(g for g in knee.guidance if g.id == "knee.sports")
    assert clock.timing(sports) is Timing.BEFORE
