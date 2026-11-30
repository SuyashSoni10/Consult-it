"""Shared clinical vocabulary: the parameters, comorbidities and drug classes every plan refers to.

Plans never describe a symptom only in words ("high fever"). They point at a parameter
defined here, which fixes its unit, valid range, how it is measured and how the agent asks
about it, and then state an exact threshold. One vocabulary serves every care plan, so
`body_temperature` means the same thing in dengue, malaria and each surgical plan, and
check-in answers are comparable across all of them.
"""

from enum import StrEnum
from functools import cached_property
from typing import Literal, Self

from pydantic import Field, model_validator

from .common import Coding, Id, Provenance, Range, StrictModel, Text


class ValueType(StrEnum):
    NUMBER = "number"  # measured with a unit: temperature, platelet count, fluid intake
    COUNT = "count"  # whole number of events: vomiting episodes, loose stools
    SCALE = "scale"  # ordinal rating: pain 0-10
    BOOLEAN = "boolean"  # present / absent: gum bleeding, calf swelling
    CATEGORY = "category"  # one of a fixed set: type of wound discharge


class MeasurementSource(StrEnum):
    PATIENT_REPORTED = "patient_reported"  # what the patient feels or notices
    SELF_MEASURED = "self_measured"  # patient or caregiver uses a device (thermometer, BP cuff)
    LAB = "lab"
    CLINICIAN = "clinician"


class UnitConversion(StrictModel):
    """Another unit patients may answer in. canonical = value * factor + offset."""

    unit: str
    factor: float
    offset: float = 0


class ScaleAnchor(StrictModel):
    value: int
    label: str  # "no pain", "worst imaginable"


class ScaleSpec(StrictModel):
    min: int
    max: int
    anchors: list[ScaleAnchor] = Field(default_factory=list)

    @model_validator(mode="after")
    def _valid(self) -> Self:
        if self.min >= self.max:
            raise ValueError("scale `min` must be below `max`")
        if any(not self.min <= a.value <= self.max for a in self.anchors):
            raise ValueError("scale anchors must lie between `min` and `max`")
        return self


class CategoryOption(StrictModel):
    id: Id
    label: str
    lay_phrases: list[str] = Field(default_factory=list)


class ParameterStatus(StrEnum):
    APPROVED = "approved"
    PROPOSED = "proposed"  # suggested by extraction; approved plans may not use it until reviewed


class ClinicalParameter(StrictModel):
    """Something the agent can ask about, a patient can report, or a lab can measure."""

    id: Id
    status: ParameterStatus = ParameterStatus.APPROVED
    name: str
    description: str
    value_type: ValueType
    unit: str | None = None  # canonical UCUM unit, e.g. "Cel", "L/d", "10*3/uL"
    accepted_units: list[UnitConversion] = Field(default_factory=list)
    scale: ScaleSpec | None = None
    categories: list[CategoryOption] = Field(default_factory=list)
    plausible: Range | None = None  # outside this = mis-heard or mis-typed, ask again
    worse_when: Literal["higher", "lower"] | None = None  # direction for "not_improving"
    sources: list[MeasurementSource] = Field(min_length=1)
    ask: Text  # how the agent asks for it on a call
    lay_terms: list[str] = Field(default_factory=list)
    codes: list[Coding] = Field(default_factory=list)
    provenance: list[Provenance] = Field(default_factory=list)  # where a proposed parameter was seen

    @model_validator(mode="after")
    def _shape_matches_type(self) -> Self:
        t = self.value_type
        numeric = t in (ValueType.NUMBER, ValueType.COUNT)
        if t is ValueType.NUMBER and not self.unit:
            raise ValueError(f"`{self.id}`: number parameters need a canonical `unit`")
        if not numeric and (self.unit or self.accepted_units or self.plausible):
            raise ValueError(f"`{self.id}`: only number and count parameters take units or ranges")
        if self.accepted_units and not self.unit:
            raise ValueError(f"`{self.id}`: `accepted_units` needs a canonical `unit`")
        if (t is ValueType.SCALE) != (self.scale is not None):
            raise ValueError(f"`{self.id}`: `scale` is required for, and only for, scale parameters")
        if (t is ValueType.CATEGORY) != bool(self.categories):
            raise ValueError(f"`{self.id}`: `categories` is required for, and only for, category parameters")
        if self.worse_when and t in (ValueType.BOOLEAN, ValueType.CATEGORY):
            raise ValueError(f"`{self.id}`: `worse_when` only applies to numeric parameters")
        return self

    def to_canonical(self, value: float, unit: str | None, *, difference: bool = False) -> float:
        """Convert `value` in `unit` to the canonical unit.

        With `difference=True` the value is a change ("up by 2 °F"), so only the factor applies:
        a rise of 2 °F is a rise of about 1.1 °C, not -16.7 °C.
        """
        if unit is None or unit == self.unit:
            return value
        for conv in self.accepted_units:
            if conv.unit == unit:
                return value * conv.factor + (0 if difference else conv.offset)
        raise ValueError(f"`{unit}` is not an accepted unit for `{self.id}`")


class Concept(StrictModel):
    id: Id
    name: str
    synonyms: list[str] = Field(default_factory=list)  # brand names, local names
    codes: list[Coding] = Field(default_factory=list)


class ClinicalVocabulary(StrictModel):
    version: str
    parameters: list[ClinicalParameter]
    comorbidities: list[Concept] = Field(default_factory=list)
    drug_classes: list[Concept] = Field(default_factory=list)

    @model_validator(mode="after")
    def _unique_ids(self) -> Self:
        for name in ("parameters", "comorbidities", "drug_classes"):
            ids = [item.id for item in getattr(self, name)]
            dupes = sorted({i for i in ids if ids.count(i) > 1})
            if dupes:
                raise ValueError(f"duplicate {name} ids: {', '.join(dupes)}")
        return self

    @cached_property
    def parameters_by_id(self) -> dict[str, ClinicalParameter]:
        return {p.id: p for p in self.parameters}

    @cached_property
    def comorbidity_ids(self) -> frozenset[str]:
        return frozenset(c.id for c in self.comorbidities)

    @cached_property
    def drug_class_ids(self) -> frozenset[str]:
        return frozenset(d.id for d in self.drug_classes)
