"""The patient side: who the patient is, and each care plan episode they are on.

- `PatientProfile`: one per patient. Holds the unique patient ID they give when they call,
  language, who answers the calls, caregivers, and patient-wide contacts.
- `PatientCarePlan`: one per episode (a surgery, a dengue illness). Pins one template version
  and adds this episode's dates, variants, prescriptions, baselines and doctor overrides.
  A patient can have several active plans at once (e.g. hernia repair while on heart failure care).

The agent's source of truth for a call is each active template with its plan's overrides
applied, plus the prescriptions, dates and contacts here.
"""

from datetime import date, time
from enum import StrEnum
from itertools import pairwise
from typing import Annotated, Self
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import (
    AwareDatetime,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from .common import (
    AnchorEvent,
    ContactRole,
    Id,
    LanguageCode,
    Phone,
    Sex,
    StrictModel,
    Text,
)
from .template import GuidanceItem, ScheduledCareEvent, SymptomRule

PatientCode = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9-]{3,31}$")]
"""The unique patient ID a patient gives (says or keys in) when they call, e.g. `PT-20481`."""


# ------------------------------------------------------------------ patient profile


class DietPreference(StrEnum):
    VEGETARIAN = "vegetarian"
    EGGETARIAN = "eggetarian"
    NON_VEGETARIAN = "non_vegetarian"
    VEGAN = "vegan"
    JAIN = "jain"  # no root vegetables, onion or garlic


class Respondent(StrEnum):
    """Who usually answers the agent's calls."""

    PATIENT = "patient"
    CAREGIVER = "caregiver"  # children, frail or confused patients
    EITHER = "either"


class PatientContext(StrictModel):
    """Facts that decide which plan items apply (see `Applicability`)."""

    birth_year: int = Field(ge=1900, le=2100)  # often all that is known; age is worked out per call
    sex: Sex
    weight_kg: float | None = Field(default=None, gt=0, le=400)
    pregnant: bool = False
    breastfeeding: bool = False
    comorbidities: list[Id] = Field(default_factory=list)  # vocabulary comorbidity ids
    allergies: list[str] = Field(default_factory=list)
    diet: DietPreference | None = None  # so diet advice suggests foods the patient actually eats


class Contact(StrictModel):
    role: ContactRole
    name: str
    phone: Phone
    available: str | None = None  # "24x7", "Mon-Sat 09:00-17:00"


class Caregiver(StrictModel):
    name: str
    relation: str  # "daughter", "husband"
    phone: Phone | None = None
    preferred_language: LanguageCode | None = None


class PatientProfile(StrictModel):
    patient_id: PatientCode
    display_name: str  # how the agent greets them: "Mrs Sharma"
    registered_phones: list[Phone] = Field(default_factory=list)  # caller-ID numbers expected for this patient
    preferred_language: LanguageCode
    timezone: str  # IANA name, e.g. "Asia/Kolkata"; turns day offsets into real dates
    respondent: Respondent = Respondent.PATIENT
    caregivers: list[Caregiver] = Field(default_factory=list)
    context: PatientContext
    contacts: list[Contact] = Field(default_factory=list)  # patient-wide: ambulance, crisis line, family doctor

    @field_validator("timezone")
    @classmethod
    def _known_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError(f"unknown timezone `{value}`") from exc
        return value

    @model_validator(mode="after")
    def _caregiver_named(self) -> Self:
        if self.respondent is not Respondent.PATIENT and not self.caregivers:
            raise ValueError("a caregiver answers the calls, so list at least one caregiver")
        return self


# ------------------------------------------------------------------ prescriptions


class Route(StrEnum):
    ORAL = "oral"
    SUBLINGUAL = "sublingual"
    EYE_DROPS = "eye_drops"
    EYE_OINTMENT = "eye_ointment"
    EAR_DROPS = "ear_drops"
    NASAL = "nasal"
    INHALED = "inhaled"
    NEBULISED = "nebulised"
    INJECTION_SUBCUTANEOUS = "injection_subcutaneous"
    INJECTION_INTRAMUSCULAR = "injection_intramuscular"
    TOPICAL = "topical"
    RECTAL = "rectal"
    OTHER = "other"


SIDED_ROUTES = {Route.EYE_DROPS, Route.EYE_OINTMENT, Route.EAR_DROPS, Route.TOPICAL}


class Laterality(StrEnum):
    LEFT = "left"
    RIGHT = "right"
    BOTH = "both"


class FoodTiming(StrEnum):
    BEFORE_FOOD = "before_food"
    AFTER_FOOD = "after_food"
    WITH_FOOD = "with_food"
    EMPTY_STOMACH = "empty_stomach"
    ANY = "any"


class DoseSchedule(StrictModel):
    """When doses are due. Give clock `times` when the prescription has them, otherwise
    `times_per_day` or `every_hours`. As-needed medicines may give none of these."""

    times: list[time] = Field(default_factory=list)  # local clock times, e.g. ["08:00", "14:00", "20:00"]
    times_per_day: int | None = Field(default=None, ge=1, le=24)
    every_hours: float | None = Field(default=None, gt=0)
    as_needed: bool = False
    max_doses_per_day: int | None = Field(default=None, ge=1)
    food: FoodTiming | None = None

    @model_validator(mode="after")
    def _one_pattern(self) -> Self:
        given = sum([bool(self.times), self.times_per_day is not None, self.every_hours is not None])
        if given > 1:
            raise ValueError("give only one of `times`, `times_per_day` or `every_hours`")
        if given == 0 and not self.as_needed:
            raise ValueError("a scheduled medicine needs `times`, `times_per_day` or `every_hours`")
        if self.times != sorted(set(self.times)):
            raise ValueError("`times` must be in order, without repeats")
        return self


class TaperStep(StrictModel):
    """A change in dose or frequency during the course, e.g. steroid drops tapering weekly."""

    from_day: int = Field(ge=1)  # day 1 = first day of the course
    to_day: int = Field(ge=1)
    dose: str | None = None  # new dose, when it changes
    times_per_day: int | None = Field(default=None, ge=1, le=24)

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.from_day > self.to_day:
            raise ValueError("`from_day` must not be after `to_day`")
        return self


class PrescribedMedication(StrictModel):
    """Copied from the prescription. The agent explains and tracks these; it never changes them."""

    id: Id
    name: str  # as written on the prescription, brand included
    generic_name: str | None = None
    drug_class: Id | None = None  # vocabulary drug class: links to medication rules and applicability
    purpose: Text | None = None  # "This is to prevent blood clots"
    dose: str  # "1 tablet (500 mg)", "1 drop"
    route: Route = Route.ORAL
    side: Laterality | None = None  # which eye / ear / side, for sided routes
    schedule: DoseSchedule
    start_date: date | None = None
    duration_days: int | None = Field(default=None, gt=0)
    long_term: bool = False  # continues after this episode (e.g. statins after a heart attack)
    taper: list[TaperStep] = Field(default_factory=list)
    instructions: Text | None = None  # "shake well", "wait 5 minutes between eye drops"
    missed_dose: Text | None = None  # what to do if a dose is missed
    side_effects_to_report: list[Text] = Field(default_factory=list)
    track_adherence: bool = True  # the agent asks about it on check-in calls

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.side is not None and self.route not in SIDED_ROUTES:
            raise ValueError(f"`{self.id}`: `side` only applies to eye, ear and topical medicines")
        if self.route in {Route.EYE_DROPS, Route.EYE_OINTMENT, Route.EAR_DROPS} and self.side is None:
            raise ValueError(f"`{self.id}`: say which eye or ear (`side`)")
        if self.long_term and self.duration_days:
            raise ValueError(f"`{self.id}`: a long-term medicine has no `duration_days`")
        steps = sorted(self.taper, key=lambda s: s.from_day)
        for a, b in pairwise(steps):
            if b.from_day <= a.to_day:
                raise ValueError(f"`{self.id}`: taper steps overlap (days {a.from_day}-{a.to_day} and {b.from_day})")
        if self.duration_days and steps and steps[-1].to_day > self.duration_days:
            raise ValueError(f"`{self.id}`: taper runs past `duration_days`")
        return self


# ------------------------------------------------------------------ care plan episode


class OverrideAction(StrEnum):
    ADD = "add"  # a new item only this patient gets
    REPLACE = "replace"  # swap a template item (same id) for a patient-specific version
    SUPPRESS = "suppress"  # this template item doesn't apply to this patient


class Override(StrictModel):
    """A clinician's patient-specific change to the template. Overrides always win."""

    id: Id
    action: OverrideAction
    target: Id | None = None  # the template item being replaced or suppressed
    guidance: GuidanceItem | None = None
    symptom_rule: SymptomRule | None = None
    care_event: ScheduledCareEvent | None = None
    reason: str
    authorized_by: str
    authorized_at: AwareDatetime

    @property
    def item(self) -> GuidanceItem | SymptomRule | ScheduledCareEvent | None:
        return self.guidance or self.symptom_rule or self.care_event

    @model_validator(mode="after")
    def _shape_matches_action(self) -> Self:
        payloads = [p for p in (self.guidance, self.symptom_rule, self.care_event) if p is not None]
        if self.action is OverrideAction.SUPPRESS:
            if self.target is None or payloads:
                raise ValueError(f"`{self.id}`: suppress needs `target` and no new item")
        elif len(payloads) != 1:
            raise ValueError(f"`{self.id}`: {self.action} needs exactly one of guidance, symptom_rule, care_event")
        elif self.action is OverrideAction.REPLACE and self.target != payloads[0].id:
            raise ValueError(f"`{self.id}`: a replacement keeps the target's id (`{self.target}`)")
        elif self.action is OverrideAction.ADD and self.target is not None:
            raise ValueError(f"`{self.id}`: add takes no `target`")
        return self


class Episode(StrictModel):
    """What actually happened, in the clinician's words: patients ask "what operation did I have?"."""

    diagnosis: str
    procedure: str | None = None  # "Emergency lower segment caesarean section, staples"
    hospital: str | None = None
    treating_doctor: str | None = None
    discharge_summary_document: str | None = None  # storage key of the uploaded discharge summary


class AnchorDate(StrictModel):
    event: AnchorEvent
    at: AwareDatetime


class VariantChoice(StrictModel):
    group: Id
    options: list[Id] = Field(min_length=1)


class MilestoneReached(StrictModel):
    milestone: Id
    at: AwareDatetime


class Baseline(StrictModel):
    """A reference reading that changes are measured against, e.g. weight at discharge."""

    parameter: Id
    value: float | str
    unit: str | None = None
    measured_at: AwareDatetime
    note: str | None = None


class PatientPlanStatus(StrEnum):
    ACTIVE = "active"
    COMPLETED = "completed"
    DISCONTINUED = "discontinued"


def _unique(values: list[str], what: str) -> None:
    if len(values) != len(set(values)):
        raise ValueError(f"each {what} may appear only once")


class PatientCarePlan(StrictModel):
    id: Id
    patient_id: PatientCode
    template_id: Id
    template_version: int = Field(ge=1)
    status: PatientPlanStatus = PatientPlanStatus.ACTIVE
    episode: Episode
    anchors: list[AnchorDate] = Field(min_length=1)
    variants: list[VariantChoice] = Field(default_factory=list)
    milestones_reached: list[MilestoneReached] = Field(default_factory=list)
    baselines: list[Baseline] = Field(default_factory=list)
    prescriptions: list[PrescribedMedication] = Field(default_factory=list)
    overrides: list[Override] = Field(default_factory=list)
    contacts: list[Contact] = Field(default_factory=list)  # this episode's care team
    clinician_notes: list[str] = Field(default_factory=list)  # discharge notes the agent may read out

    @model_validator(mode="after")
    def _no_repeats(self) -> Self:
        _unique([a.event for a in self.anchors], "anchor event")
        _unique([v.group for v in self.variants], "variant group")
        _unique([m.milestone for m in self.milestones_reached], "milestone")
        _unique([b.parameter for b in self.baselines], "baseline parameter")
        _unique([p.id for p in self.prescriptions], "prescription id")
        _unique([o.id for o in self.overrides], "override id")
        return self

    def anchor_dates(self) -> dict[AnchorEvent, AwareDatetime]:
        return {a.event: a.at for a in self.anchors}

    def chosen_options(self) -> set[str]:
        return {o for v in self.variants for o in v.options}
