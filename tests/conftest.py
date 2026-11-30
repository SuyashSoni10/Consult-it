import copy
import json
import os
from pathlib import Path

import pytest

from app.care_plans.sources import DocumentText, SourceRegistry
from app.care_plans.vocabulary import ClinicalVocabulary

FIXTURES = Path(__file__).parent / "fixtures"
DATA = Path(__file__).parent.parent / "data"


def _sources_root() -> Path | None:
    root = os.environ.get("SOURCES_ROOT")
    if root is None and (env := Path(".env")).exists():
        root = next((line.split("=", 1)[1] for line in env.read_text().splitlines() if line.startswith("SOURCES_ROOT=")), None)
    return Path(root) if root and Path(root).is_dir() else None


SOURCES_ROOT = _sources_root()
needs_pdfs = pytest.mark.skipif(SOURCES_ROOT is None, reason="SOURCES_ROOT not set: quote checks need the source PDFs")


def load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


@pytest.fixture(scope="session")
def vocab() -> ClinicalVocabulary:
    return ClinicalVocabulary.model_validate_json((FIXTURES / "vocabulary.json").read_text())


@pytest.fixture(scope="session")
def registry() -> SourceRegistry:
    return SourceRegistry.model_validate_json((DATA / "sources.json").read_text())


@pytest.fixture(scope="session")
def doc_text(registry) -> DocumentText | None:
    return DocumentText(registry, SOURCES_ROOT) if SOURCES_ROOT else None


@pytest.fixture
def dengue() -> dict:
    return load("care_plans/dengue-adult.json")


@pytest.fixture
def caesarean() -> dict:
    return load("care_plans/caesarean-section.json")


@pytest.fixture
def profile() -> dict:
    return load("examples/pt-20481.profile.json")


@pytest.fixture
def episode() -> dict:
    return load("examples/pt-20481.caesarean.plan.json")


def approve(plan: dict) -> dict:
    """Mark every item reviewed and the plan approved (for tests that need an approved plan)."""
    plan = copy.deepcopy(plan)
    plan["status"] = "approved"
    plan["governance"] |= {"approved_by": {"name": "Dr Test", "role": "reviewer"}, "approved_at": "2026-11-29T10:00:00Z"}
    for section in ("phases", "milestones", "guidance", "medication_rules", "symptom_rules", "home_procedures",
                    "care_schedule", "faqs"):
        for item in plan.get(section, []):
            item["reviewed"], item["review_notes"] = True, []
    return plan
