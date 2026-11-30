"""Where a patient is in their recovery right now.

Turns the plan's relative times ("day 3 after surgery", "until the wound has healed") into
real dates for one patient, and decides which plan items apply to them today.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from app.care_plans.common import Applicability, TimePoint, TimeWindow
from app.care_plans.patient_plan import PatientCarePlan, PatientProfile
from app.care_plans.template import CarePlanTemplate, Phase, Timed


class Timing(StrEnum):
    BEFORE = "later"  # hasn't started yet
    NOW = "now"
    AFTER = "ended"
    ALWAYS = "whole plan"


@dataclass(frozen=True)
class PlanClock:
    template: CarePlanTemplate
    plan: PatientCarePlan
    profile: PatientProfile
    now: datetime

    # ------------------------------------------------------------ time points

    @property
    def day_zero(self) -> datetime:
        return self.plan.anchor_dates()[self.template.anchor]

    @property
    def days_since_anchor(self) -> float:
        return (self.now - self.day_zero).total_seconds() / 86400

    @property
    def day_number(self) -> int:
        """Day 0 is the anchor day (the day of surgery, discharge, ...)."""
        return int(self.days_since_anchor // 1)

    @property
    def plan_end(self) -> datetime:
        return self.day_zero + timedelta(days=self.template.duration_days)

    def resolve(self, point: TimePoint) -> datetime | None:
        """The real moment of `point`, or None if it depends on a milestone not yet reached."""
        if point.milestone:
            reached = {m.milestone: m.at for m in self.plan.milestones_reached}
            base = reached.get(point.milestone)
        else:
            base = self.plan.anchor_dates().get(point.event or self.template.anchor)
        return None if base is None else base + timedelta(days=point.offset_days)

    def window(self, window: TimeWindow) -> Timing:
        if window.start is not None:
            start = self.resolve(window.start)
            if start is None or self.now < start:  # waiting for a date or a milestone
                return Timing.BEFORE
        if window.end is not None:
            end = self.resolve(window.end)
            if end is not None and self.now >= end:  # an unreached milestone keeps it open
                return Timing.AFTER
        return Timing.NOW

    def window_dates(self, window: TimeWindow) -> tuple[datetime | None, datetime | None]:
        start = self.resolve(window.start) if window.start else self.day_zero
        end = self.resolve(window.end) if window.end else None
        return start, end

    # ----------------------------------------------------------------- phases

    def phase_timing(self, phase: Phase) -> Timing:
        return self.window(phase.window)

    @property
    def current_phases(self) -> list[Phase]:
        return [
            p for p in self.template.phases if self.applies(p.applies_when) is not False and self.phase_timing(p) is Timing.NOW
        ]

    def timing(self, item: Timed) -> Timing:
        if item.phases:
            states = {self.phase_timing(p) for p in self.template.phases if p.id in item.phases}
            if Timing.NOW in states:
                return Timing.NOW
            if states == {Timing.AFTER}:
                return Timing.AFTER
            return Timing.BEFORE
        if item.active is not None:
            return self.window(item.active)
        return Timing.ALWAYS

    def is_current(self, item: Timed) -> bool:
        return self.timing(item) in (Timing.NOW, Timing.ALWAYS) and self.applies(item.applies_when) is not False

    # ---------------------------------------------------------- applicability

    def applies(self, when: Applicability | None) -> bool | None:
        """True if the item applies, False if it doesn't, None if we can't tell (e.g. variant unknown).

        Unknown counts as applying for safety rules; the agent sees the condition and can ask.
        """
        if when is None:
            return True
        ctx = self.profile.context
        checks: list[bool | None] = []
        if when.age_years:
            age = self.now.year - ctx.birth_year
            checks.append(_in_range(age, when.age_years.min, when.age_years.max))
        if when.sex:
            checks.append(ctx.sex in when.sex)
        if when.weight_kg:
            checks.append(None if ctx.weight_kg is None else _in_range(ctx.weight_kg, when.weight_kg.min, when.weight_kg.max))
        if when.pregnant is not None:
            checks.append(ctx.pregnant == when.pregnant)
        if when.breastfeeding is not None:
            checks.append(ctx.breastfeeding == when.breastfeeding)

        chosen = self.plan.chosen_options()
        decided_groups = {v.group for v in self.plan.variants}
        group_of = {o.id: g.id for g in self.template.variant_groups for o in g.options}
        if when.variants_any:
            if chosen & set(when.variants_any):
                checks.append(True)
            elif all(group_of.get(v) in decided_groups for v in when.variants_any):
                checks.append(False)
            else:
                checks.append(None)
        if when.variants_none:
            checks.append(not (chosen & set(when.variants_none)))

        comorbidities = set(ctx.comorbidities)
        if when.comorbidities_any:
            checks.append(bool(comorbidities & set(when.comorbidities_any)))
        if when.comorbidities_none:
            checks.append(not (comorbidities & set(when.comorbidities_none)))

        classes = self.prescribed_drug_classes
        if when.prescribed_drug_classes_any:
            checks.append(bool(classes & set(when.prescribed_drug_classes_any)))
        if when.prescribed_drug_classes_none:
            checks.append(not (classes & set(when.prescribed_drug_classes_none)))

        if False in checks:
            return False
        return None if None in checks else True

    @property
    def prescribed_drug_classes(self) -> set[str]:
        return {rx.drug_class for rx in self.plan.prescriptions if rx.drug_class and self.prescription_active(rx)}

    def prescription_active(self, rx) -> bool:
        today = self.now.astimezone(self.day_zero.tzinfo).date()
        if rx.start_date and today < rx.start_date:
            return False
        finished = bool(rx.duration_days and rx.start_date and today >= rx.start_date + timedelta(days=rx.duration_days))
        return not finished

    def describe_condition(self, when: Applicability | None) -> str | None:
        """Short label for an item whose applicability is unknown, e.g. 'only if: Keyhole'."""
        if when is None:
            return None
        names = {o.id: o.name for g in self.template.variant_groups for o in g.options}
        parts = [names.get(v, v) for v in when.variants_any]
        parts += [f"not {names.get(v, v)}" for v in when.variants_none]
        parts += when.comorbidities_any + [f"taking {c}" for c in when.prescribed_drug_classes_any]
        if when.age_years:
            parts.append(f"age {_fmt_range(when.age_years.min, when.age_years.max)}")
        return ", ".join(parts) or None


def _in_range(x: float, lo: float | None, hi: float | None) -> bool:
    return (lo is None or x >= lo) and (hi is None or x <= hi)


def _fmt_range(lo: float | None, hi: float | None) -> str:
    if lo is not None and hi is not None:
        return f"{lo:g} to {hi:g}"
    return f"{lo:g} or more" if lo is not None else f"up to {hi:g}"
