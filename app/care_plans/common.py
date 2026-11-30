"""Building blocks shared by every care plan document."""

from collections.abc import Iterator
from enum import StrEnum
from typing import Annotated, Any, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

Id = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_.-]*$", max_length=80)]
"""Stable identifier: lowercase letters, digits, `_`, `.`, `-` (e.g. `den.rf.bleeding`).

Never reuse an id for a different meaning: call transcripts, check-in answers and
escalations point at it long after the plan has moved to a newer version.
"""

LanguageCode = Annotated[str, StringConstraints(pattern=r"^[a-z]{2,3}(-[A-Z]{2})?$")]
"""BCP 47 language tag such as `en`, `hi`, `ta` or `en-IN`."""

Phone = Annotated[str, StringConstraints(pattern=r"^\+?[0-9][0-9 ()-]{1,19}$")]

# Characters a text-to-speech engine reads badly or not at all. Spoken text spells them out
# ("38 degrees", "at least", "per day") so the voice agent never says something unclear.
TTS_UNSAFE = frozenset("≥≤<>°±×→←•~/\\|*#")


class StrictModel(BaseModel):
    """Unknown keys are errors, so a misspelt field can never silently drop clinical content."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


def tts_problem(text: str | None) -> str | None:
    bad = sorted({c for c in text or "" if c in TTS_UNSAFE})
    return f"spell out {' '.join(bad)} for text-to-speech" if bad else None


class Translation(StrictModel):
    language: LanguageCode
    text: str = Field(min_length=1)
    spoken: str | None = None

    @field_validator("spoken")
    @classmethod
    def _speakable(cls, value: str | None) -> str | None:
        if problem := tts_problem(value):
            raise ValueError(problem)
        return value


class Text(StrictModel):
    """Patient-facing wording.

    `text` is the written form (web app, SMS). `spoken` is what the voice agent says: short
    sentences, no symbols or abbreviations, numbers said the way people say them. The agent
    falls back to `text` when `spoken` is missing. A plain string is accepted as shorthand
    for `{"text": ...}`.
    """

    text: str = Field(min_length=1)
    spoken: str | None = None
    translations: list[Translation] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _from_string(cls, data: Any) -> Any:
        return {"text": data} if isinstance(data, str) else data

    @field_validator("spoken")
    @classmethod
    def _speakable(cls, value: str | None) -> str | None:
        if problem := tts_problem(value):
            raise ValueError(problem)
        return value

    @model_validator(mode="after")
    def _one_translation_per_language(self) -> Self:
        langs = [t.language for t in self.translations]
        if len(langs) != len(set(langs)):
            raise ValueError("one translation per language")
        return self

    def voice(self, language: str | None = None) -> str:
        """What the agent should say, in `language` if a translation exists."""
        for t in self.translations:
            if t.language == language:
                return t.spoken or t.text
        return self.spoken or self.text


class Phrasings(StrictModel):
    """Example wordings in one language, e.g. how patients describe a symptom."""

    language: LanguageCode
    phrases: list[str] = Field(min_length=1)


class CodeSystem(StrEnum):
    ICD10 = "icd10"
    ICD11 = "icd11"
    SNOMED = "snomed"
    LOINC = "loinc"
    ATC = "atc"
    RXNORM = "rxnorm"
    LOCAL = "local"


class Coding(StrictModel):
    """A code in a standard terminology, for interoperability with hospital systems."""

    system: CodeSystem
    code: str
    display: str | None = None


class Range(StrictModel):
    min: float | None = None
    max: float | None = None

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.min is None and self.max is None:
            raise ValueError("set at least one of `min` or `max`")
        if self.min is not None and self.max is not None and self.min > self.max:
            raise ValueError("`min` must not exceed `max`")
        return self


class Per(StrEnum):
    HOUR = "hour"
    DAY = "day"
    WEEK = "week"
    MEAL = "meal"
    SESSION = "session"


class Amount(Range):
    """A quantity a patient should aim for or stay under.

    `{"min": 2.5, "max": 3, "unit": "L", "per": "day"}`  -> 2.5 to 3 litres a day
    `{"max": 5, "unit": "kg"}`                            -> no more than 5 kg
    """

    unit: str
    per: Per | None = None
    spoken: str | None = None  # "about ten to twelve glasses a day"

    @field_validator("spoken")
    @classmethod
    def _speakable(cls, value: str | None) -> str | None:
        if problem := tts_problem(value):
            raise ValueError(problem)
        return value


class Sex(StrEnum):
    FEMALE = "female"
    MALE = "male"
    OTHER = "other"


class AnchorEvent(StrEnum):
    """Real-world events that recovery time is counted from. Each patient plan records the dates."""

    SYMPTOM_ONSET = "symptom_onset"  # dengue and malaria phases count from the first day of fever
    DIAGNOSIS = "diagnosis"
    ADMISSION = "admission"
    PROCEDURE = "procedure"  # the day of surgery
    DELIVERY = "delivery"
    DISCHARGE = "discharge"
    TREATMENT_START = "treatment_start"  # first dose of e.g. antimalarials


class ContactRole(StrEnum):
    """Who to contact. Resolved to a real name and number from the patient's contacts."""

    CARE_TEAM = "care_team"
    HOSPITAL_HELPLINE = "hospital_helpline"
    EMERGENCY_SERVICES = "emergency_services"
    NEAREST_EMERGENCY_DEPARTMENT = "nearest_emergency_department"
    CRISIS_LINE = "crisis_line"
    FAMILY_DOCTOR = "family_doctor"
    PHARMACY = "pharmacy"


class TimePoint(StrictModel):
    """A moment relative to a patient event or a plan milestone.

    `{"offset_days": 3}`                          -> day 3 after the plan's anchor event
    `{"event": "discharge", "offset_days": 7}`    -> 7 days after discharge
    `{"milestone": "cs.ms.sutures_removed"}`      -> whenever the sutures come out
    """

    event: AnchorEvent | None = None
    milestone: Id | None = None
    offset_days: float = 0  # fractions allowed: 0.5 = 12 hours

    @model_validator(mode="after")
    def _one_reference(self) -> Self:
        if self.event is not None and self.milestone is not None:
            raise ValueError("use either `event` or `milestone`, not both")
        return self


class TimeWindow(StrictModel):
    """Interval from `start` (inclusive) to `end` (exclusive).

    A missing `start` means from day 0; a missing `end` means until the plan ends.
    """

    start: TimePoint | None = None
    end: TimePoint | None = None

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        s, e = self.start, self.end
        if s and e and (s.event, s.milestone) == (e.event, e.milestone) and s.offset_days >= e.offset_days:
            raise ValueError("window `end` must come after `start`")
        return self


class Recurrence(StrictModel):
    every_hours: float = Field(gt=0)
    until: TimePoint | None = None
    max_occurrences: int | None = Field(default=None, gt=0)


class Applicability(StrictModel):
    """Which patients an item applies to. Every field that is set must match; unset = anyone."""

    age_years: Range | None = None
    sex: list[Sex] | None = None
    weight_kg: Range | None = None
    pregnant: bool | None = None
    breastfeeding: bool | None = None
    variants_any: list[Id] = Field(default_factory=list)  # patient has at least one of these options
    variants_none: list[Id] = Field(default_factory=list)  # patient has none of these options
    comorbidities_any: list[Id] = Field(default_factory=list)
    comorbidities_none: list[Id] = Field(default_factory=list)
    # e.g. "don't drive while taking opioid painkillers": matched against current prescriptions
    prescribed_drug_classes_any: list[Id] = Field(default_factory=list)
    prescribed_drug_classes_none: list[Id] = Field(default_factory=list)


class Origin(StrEnum):
    """Where a plan item's content came from."""

    EXTRACTED = "extracted"  # taken from a source document; must carry `provenance`
    CLINICIAN = "clinician"  # written directly by a clinician
    GENERATED = "generated"  # written by AI with no source (the safe default: it must be reviewed)


class Provenance(StrictModel):
    """The exact place in a source document that supports an item."""

    document: Id  # a document id from the source registry, e.g. "doc.164"
    pages: list[int] = Field(default_factory=list)  # 1-based; empty = anywhere in the document
    quote: str = Field(min_length=8)  # verbatim excerpt; code checks it really is in the document

    @field_validator("pages")
    @classmethod
    def _positive(cls, pages: list[int]) -> list[int]:
        if any(p < 1 for p in pages):
            raise ValueError("pages are 1-based")
        return pages


class Reviewable(StrictModel):
    """Clinical content that a clinician must check before the plan can be approved."""

    origin: Origin = Origin.GENERATED
    provenance: list[Provenance] = Field(default_factory=list)
    reviewed: bool = False  # a clinician has checked this item, including its voice wording and translations
    review_notes: list[str] = Field(default_factory=list)  # open questions; all must be resolved to approve

    @model_validator(mode="after")
    def _extracted_has_source(self) -> Self:
        if self.origin is Origin.EXTRACTED and not self.provenance:
            raise ValueError("extracted items need `provenance` (document, pages and quote)")
        return self


def iter_models(obj: Any, path: str = "") -> Iterator[tuple[str, BaseModel]]:
    """Yield `(path, model)` for every nested model, e.g. `("guidance[3].active.end", TimePoint)`."""
    if isinstance(obj, BaseModel):
        yield path or "<root>", obj
        for name in type(obj).model_fields:
            yield from iter_models(getattr(obj, name), f"{path}.{name}" if path else name)
    elif isinstance(obj, list | tuple):
        for i, item in enumerate(obj):
            yield from iter_models(item, f"{path}[{i}]")
    elif isinstance(obj, dict):
        for key, item in obj.items():
            yield from iter_models(item, f"{path}.{key}")
