"""Machine-checkable clinical criteria.

A criterion is a tree. Each leaf is an observation about one vocabulary parameter, with an
exact threshold, unit and duration. Branches combine leaves. The agent reads the same tree
to understand what counts as "high fever", and code evaluates it against check-in answers,
so spotting a red flag never depends on the model's judgment alone.

    {"any_of": [
        {"parameter": "body_temperature", "op": "gte", "value": 38.0, "unit": "Cel"},
        {"parameter": "body_weight", "op": "increased_by", "value": 1, "unit": "kg", "over_hours": 24},
        {"unresolved": "frequent vomiting", "parameter": "vomiting_episodes_24h"}
    ]}
"""

from enum import StrEnum
from typing import Annotated, Any, ClassVar, Self

from pydantic import Discriminator, Field, Tag, model_validator

from .common import Id, StrictModel


class Op(StrEnum):
    EQ = "eq"
    NE = "ne"
    GT = "gt"
    GTE = "gte"
    LT = "lt"
    LTE = "lte"
    BETWEEN = "between"  # value <= x <= value_high
    IN = "in"  # category is one of `values`
    PRESENT = "present"  # boolean parameter reported true
    ABSENT = "absent"  # boolean parameter reported false
    RISING = "rising"  # higher now than `over_hours` ago (any amount)
    FALLING = "falling"  # lower now than `over_hours` ago (any amount)
    NOT_IMPROVING = "not_improving"  # no better than `over_hours` ago (uses the parameter's `worse_when`)
    INCREASED_BY = "increased_by"  # up by at least `value` within `over_hours`, or since the baseline
    DECREASED_BY = "decreased_by"  # down by at least `value` within `over_hours`, or since the baseline


THRESHOLD_OPS = frozenset({Op.GT, Op.GTE, Op.LT, Op.LTE})
TREND_OPS = frozenset({Op.RISING, Op.FALLING, Op.NOT_IMPROVING})
CHANGE_OPS = frozenset({Op.INCREASED_BY, Op.DECREASED_BY})
VALUELESS_OPS = frozenset({Op.PRESENT, Op.ABSENT}) | TREND_OPS


class Observation(StrictModel):
    """One statement about one parameter.

    `{"parameter": "body_temperature", "op": "gte", "value": 38.0, "unit": "Cel", "sustained_hours": 48}`
    reads "temperature of 38.0 °C or more, lasting at least 48 hours".

    `{"parameter": "body_weight", "op": "increased_by", "value": 2, "unit": "kg", "over_hours": 168}`
    reads "weight up by 2 kg or more within a week".
    """

    kind: ClassVar[str] = "observation"

    parameter: Id
    op: Op
    value: float | str | None = None  # number for thresholds and changes, category id for eq/ne
    value_high: float | None = None  # upper bound for `between`
    values: list[str] = Field(default_factory=list)  # category ids for `in`
    unit: str | None = None  # required for number parameters; checked against the vocabulary
    percent: bool = False  # change ops only: `value` is a percentage of the earlier reading
    from_baseline: bool = False  # change ops only: compare with the patient's recorded baseline
    sustained_hours: float | None = Field(default=None, gt=0)  # must hold continuously this long
    over_hours: float | None = Field(default=None, gt=0)  # look-back window for trend and change ops

    @model_validator(mode="after")
    def _shape_matches_op(self) -> Self:
        op, numeric = self.op, isinstance(self.value, int | float)
        if op in VALUELESS_OPS and (self.value is not None or self.value_high is not None or self.values):
            raise ValueError(f"`{op}` takes no value")
        if op in TREND_OPS and self.over_hours is None:
            raise ValueError(f"`{op}` needs `over_hours` (the look-back window)")
        if op in CHANGE_OPS:
            if not numeric or self.value <= 0:
                raise ValueError(f"`{op}` needs a positive numeric `value`")
            if (self.over_hours is None) == (not self.from_baseline):
                raise ValueError(f"`{op}` needs exactly one of `over_hours` or `from_baseline`")
            if self.percent and self.unit:
                raise ValueError("a percentage change takes no `unit`")
        else:
            if self.percent or self.from_baseline:
                raise ValueError("`percent` and `from_baseline` are only for increased_by / decreased_by")
            if op not in TREND_OPS and self.over_hours is not None:
                raise ValueError("`over_hours` is only for trend and change ops")
        if op in THRESHOLD_OPS and not numeric:
            raise ValueError(f"`{op}` needs a numeric `value`")
        if op in (Op.EQ, Op.NE) and self.value is None:
            raise ValueError(f"`{op}` needs a `value`")
        if op is Op.BETWEEN:
            if not numeric or self.value_high is None or self.value >= self.value_high:
                raise ValueError("`between` needs numeric `value` below `value_high`")
        elif self.value_high is not None:
            raise ValueError("`value_high` is only for `between`")
        if (op is Op.IN) != bool(self.values):
            raise ValueError("`values` is required for, and only for, `in`")
        if self.unit is not None and not numeric:
            raise ValueError("`unit` only goes with a numeric `value`")
        return self


class Unresolved(StrictModel):
    """Source wording that has no exact threshold yet, e.g. "frequent vomiting".

    Extraction uses this instead of inventing a number. Code never treats it as met (the agent
    still sees the wording), and a plan containing one cannot be approved until a clinician
    replaces it with an exact observation.
    """

    kind: ClassVar[str] = "unresolved"
    unresolved: str = Field(min_length=1)  # the wording from the source
    parameter: Id | None = None  # the parameter it most likely refers to
    suggestion: str | None = None  # a proposed threshold for the reviewer, in words


class AllOf(StrictModel):
    kind: ClassVar[str] = "all_of"
    all_of: list["Criterion"] = Field(min_length=2)


class AnyOf(StrictModel):
    kind: ClassVar[str] = "any_of"
    any_of: list["Criterion"] = Field(min_length=2)


class AtLeast(StrictModel):
    """At least `at_least` of `of` are true. Useful for scoring rules ("2 or more of ...")."""

    kind: ClassVar[str] = "at_least"
    at_least: int = Field(ge=1)
    of: list["Criterion"] = Field(min_length=2)

    @model_validator(mode="after")
    def _reachable(self) -> Self:
        if self.at_least > len(self.of):
            raise ValueError("`at_least` is larger than the number of criteria")
        return self


class Not(StrictModel):
    kind: ClassVar[str] = "not"
    not_: "Criterion" = Field(alias="not")


_BRANCH_KEYS = ("all_of", "any_of", "at_least", "not", "unresolved")


def _criterion_kind(value: Any) -> str | None:
    if isinstance(value, dict):
        return next((k for k in _BRANCH_KEYS if k in value), "observation")
    return getattr(value, "kind", None)


Criterion = Annotated[
    (
        Annotated[Observation, Tag("observation")]
        | Annotated[Unresolved, Tag("unresolved")]
        | Annotated[AllOf, Tag("all_of")]
        | Annotated[AnyOf, Tag("any_of")]
        | Annotated[AtLeast, Tag("at_least")]
        | Annotated[Not, Tag("not")]
    ),
    Discriminator(_criterion_kind),
]

for _model in (AllOf, AnyOf, AtLeast, Not):
    _model.model_rebuild()
