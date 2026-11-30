"""Readable text for criteria trees, for the agent's prompt and the doctor pages."""

from app.care_plans.criteria import (
    AllOf,
    AnyOf,
    AtLeast,
    Criterion,
    Not,
    Observation,
    Op,
    Unresolved,
)
from app.care_plans.vocabulary import ClinicalVocabulary

_OPS = {
    Op.EQ: "=",
    Op.NE: "is not",
    Op.GT: ">",
    Op.GTE: ">=",
    Op.LT: "<",
    Op.LTE: "<=",
}
UNIT_NAMES = {"Cel": "°C", "[degF]": "°F", "/min": "per minute", "mm[Hg]": "mmHg", "kg": "kg", "h": "hours", "%": "%"}


def unit_name(unit: str | None) -> str:
    return "" if unit is None else UNIT_NAMES.get(unit, unit)


def _hours(h: float) -> str:
    if h < 1:
        return f"{round(h * 60)} minutes"
    if h >= 48 and h % 24 == 0:
        return f"{int(h // 24)} days"
    return f"{h:g} hours"


def reading_text(vocab: ClinicalVocabulary, parameter_id: str, num: float | None, text: str | None) -> tuple[str, str]:
    """A recorded value for people: ("Body temperature", "38.3 °C"), ("Calf pain or swelling", "no")."""
    from app.care_plans.vocabulary import ValueType

    p = vocab.parameters_by_id.get(parameter_id)
    if p is None:
        return parameter_id, str(text if num is None else num)
    if p.value_type is ValueType.BOOLEAN:
        return p.name, "yes" if text == "true" else "no"
    if p.value_type is ValueType.CATEGORY:
        labels = {c.id: c.label for c in p.categories}
        return p.name, labels.get(text, text or "")
    return p.name, f"{num:g} {unit_name(p.unit)}".strip()


def describe(c: Criterion, vocab: ClinicalVocabulary | None = None) -> str:
    if isinstance(c, Observation):
        return _observation(c, vocab)
    if isinstance(c, Unresolved):
        return f"[no threshold: {c.unresolved}]"
    if isinstance(c, AllOf):
        return "ALL OF (" + "; ".join(describe(x, vocab) for x in c.all_of) + ")"
    if isinstance(c, AnyOf):
        return "ANY OF (" + "; ".join(describe(x, vocab) for x in c.any_of) + ")"
    if isinstance(c, AtLeast):
        return f"AT LEAST {c.at_least} OF (" + "; ".join(describe(x, vocab) for x in c.of) + ")"
    if isinstance(c, Not):
        return f"NOT ({describe(c.not_, vocab)})"
    return str(c)


def _observation(o: Observation, vocab: ClinicalVocabulary | None) -> str:
    name = o.parameter
    if vocab and (p := vocab.parameters_by_id.get(o.parameter)):
        name = f"{p.name} [{p.id}]"
    unit = f" {unit_name(o.unit)}" if o.unit else ""
    op = o.op
    if op is Op.PRESENT:
        text = f"{name}: yes"
    elif op is Op.ABSENT:
        text = f"{name}: no"
    elif op is Op.IN:
        text = f"{name} is one of {', '.join(o.values)}"
    elif op is Op.BETWEEN:
        text = f"{name} between {o.value:g} and {o.value_high:g}{unit}"
    elif op in _OPS:
        value = f"{o.value:g}" if isinstance(o.value, int | float) else o.value
        text = f"{name} {_OPS[op]} {value}{unit}"
    elif op in (Op.INCREASED_BY, Op.DECREASED_BY):
        word = "up" if op is Op.INCREASED_BY else "down"
        amount = f"{o.value:g}%" if o.percent else f"{o.value:g}{unit}"
        ref = "since the baseline" if o.from_baseline else f"within {_hours(o.over_hours)}"
        text = f"{name} {word} by {amount} or more {ref}"
    else:
        text = f"{name} {op.value.replace('_', ' ')} over {_hours(o.over_hours)}"
    if o.sustained_hours:
        text += f", lasting {_hours(o.sustained_hours)} or more"
    return text
