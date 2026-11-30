"""Validate every care plan file: `uv run python -m app.care_plans [--data DIR] [--sources-root DIR]`.

Reads `<data>/sources.json`, `<data>/vocabulary.json`, `<data>/care_plans/*.json` and the
examples in `<data>/examples/` (`*.profile.json` patient profiles, `*.plan.json` patient plans).
With `--sources-root` (or SOURCES_ROOT) pointing at the source PDFs, it also checks
that every quoted passage really is in its document. Exits non-zero on any problem.
"""

import argparse
import os
import sys
from pathlib import Path

from pydantic import BaseModel, ValidationError

from .patient_plan import PatientCarePlan, PatientProfile
from .sources import DocumentText, SourceRegistry
from .template import CarePlanTemplate
from .validation import (
    check_patient_plan,
    check_template_against_sources,
    check_template_against_vocabulary,
    review_queue,
)
from .vocabulary import ClinicalVocabulary


def _load[M: BaseModel](model: type[M], path: Path, failures: list[str]) -> M | None:
    try:
        return model.model_validate_json(path.read_text())
    except ValidationError as exc:
        failures.append(path.name)
        print(f"FAIL {path}\n{exc}\n")
        return None


def _report(path: Path, problems: list[str], failures: list[str], suffix: str = "") -> None:
    if problems:
        failures.append(path.name)
        print(f"FAIL {path}")
        for p in problems:
            print(f"  - {p}")
    else:
        print(f"ok   {path}{suffix}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--sources-root", type=Path, default=os.environ.get("SOURCES_ROOT"))
    args = parser.parse_args()
    data, failures = args.data, []

    registry = _load(SourceRegistry, data / "sources.json", failures)
    vocab = _load(ClinicalVocabulary, data / "vocabulary.json", failures)
    if registry is None or vocab is None:
        return 1
    usable = sum(d.usable for d in registry.documents)
    counts = f"{len(registry.conditions)} conditions, {usable}/{len(registry.documents)} documents usable"
    print(f"ok   {data / 'sources.json'} ({counts})")
    print(f"ok   {data / 'vocabulary.json'} ({len(vocab.parameters)} parameters)")
    text = DocumentText(registry, args.sources_root) if args.sources_root else None
    if text is None:
        print("note quotes not checked against the PDFs (pass --sources-root to check them)")

    templates: dict[tuple[str, int], CarePlanTemplate] = {}
    for path in sorted((data / "care_plans").glob("*.json")):
        plan = _load(CarePlanTemplate, path, failures)
        if plan is None:
            continue
        templates[(plan.id, plan.version)] = plan
        problems = check_template_against_vocabulary(plan, vocab) + check_template_against_sources(plan, registry, text)
        todo = review_queue(plan, vocab)
        _report(
            path, problems, failures, f"  [{plan.status}; {len(todo)} review tasks]" if todo else f"  [{plan.status}]"
        )

    examples = data / "examples"
    profiles = {
        p.patient_id: p
        for path in sorted(examples.glob("*.profile.json"))
        if (p := _load(PatientProfile, path, failures)) is not None
    }
    for path in sorted(examples.glob("*.plan.json")):
        pp = _load(PatientCarePlan, path, failures)
        if pp is None:
            continue
        template = templates.get((pp.template_id, pp.template_version))
        profile = profiles.get(pp.patient_id)
        if template is None or profile is None:
            missing = "template" if template is None else "patient profile"
            _report(path, [f"no {missing} for this plan"], failures)
            continue
        _report(path, check_patient_plan(profile, pp, template, vocab, require_approved=False), failures)

    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
