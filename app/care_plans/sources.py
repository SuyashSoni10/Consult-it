"""Registry of the source documents care plans are extracted from, and which conditions are covered.

Every extracted plan item points at a document here (see `common.Provenance`), so a reviewer
can open the exact page, and code can check the quoted text really is in that document.
Documents that failed to download, or saved an error page instead of the document, stay
in the registry as unusable with the reason, so it is clear what still needs fetching.
"""

import re
import unicodedata
from enum import StrEnum
from functools import cached_property
from pathlib import Path
from typing import Self

from pydantic import Field, HttpUrl, model_validator

from .common import Id, StrictModel


class DocumentKind(StrEnum):
    DISCHARGE_INSTRUCTIONS = "discharge_instructions"
    RECOVERY_GUIDE = "recovery_guide"
    PATIENT_BOOKLET = "patient_booklet"
    SELF_MANAGEMENT_PLAN = "self_management_plan"
    REHAB_PROTOCOL = "rehab_protocol"
    NATIONAL_GUIDELINE = "national_guideline"  # Indian national programme guidelines
    TREATMENT_WORKFLOW = "treatment_workflow"  # ICMR standard treatment workflows
    CLINICAL_GUIDELINE = "clinical_guideline"
    ERAS_PATHWAY = "eras_pathway"
    NURSING_CARE_PLAN = "nursing_care_plan"


class Audience(StrEnum):
    PATIENT = "patient"  # written for patients: can be extracted almost directly
    CLINICIAN = "clinician"  # written for staff: facts need rewording for patients
    MIXED = "mixed"  # has sections for both


class SourceDocument(StrictModel):
    id: Id  # "doc.164"
    condition: Id  # catalog condition id, e.g. "dengue"
    title: str
    kind: DocumentKind
    audience: Audience
    publisher: str | None = None
    url: HttpUrl | None = None
    path: str | None = None  # relative to the registry root; None if never downloaded
    sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    pages: int | None = Field(default=None, ge=1)
    words: int | None = Field(default=None, ge=0)
    population: str | None = None  # e.g. "children" when the document is not for adults
    usable: bool
    unusable_reason: str | None = None
    notes: str | None = None

    @model_validator(mode="after")
    def _usable_has_file(self) -> Self:
        if self.usable and not (self.path and self.sha256 and self.pages):
            raise ValueError(f"`{self.id}`: a usable document needs `path`, `sha256` and `pages`")
        if self.usable == bool(self.unusable_reason):
            raise ValueError(f"`{self.id}`: give `unusable_reason` exactly when the document is unusable")
        return self


class ConditionStatus(StrEnum):
    INCLUDED = "included"
    SKIPPED = "skipped"


class ConditionEntry(StrictModel):
    id: Id  # "dengue", "caesarean-section"
    name: str
    folder: str  # source folder name, e.g. "21 Dengue"
    status: ConditionStatus
    reason: str  # why it is included or skipped
    plan_ids: list[Id] = Field(default_factory=list)  # care plan templates built for it so far
    documents: list[Id] = Field(default_factory=list)


class SourceRegistry(StrictModel):
    version: str
    root_hint: str  # where the files were when the registry was built; pass the real root at runtime
    conditions: list[ConditionEntry]
    documents: list[SourceDocument]

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        problems: list[str] = []
        for name, ids in (("condition", [c.id for c in self.conditions]), ("document", [d.id for d in self.documents])):
            dupes = sorted({i for i in ids if ids.count(i) > 1})
            if dupes:
                problems.append(f"duplicate {name} ids: {', '.join(dupes)}")
        docs = {d.id: d for d in self.documents}
        for c in self.conditions:
            for d in c.documents:
                if d not in docs:
                    problems.append(f"condition `{c.id}`: unknown document `{d}`")
                elif docs[d].condition != c.id:
                    problems.append(f"condition `{c.id}`: document `{d}` belongs to `{docs[d].condition}`")
            if c.status is ConditionStatus.INCLUDED and not any(docs.get(d) and docs[d].usable for d in c.documents):
                problems.append(f"condition `{c.id}` is included but has no usable document")
        if problems:
            raise ValueError("source registry is inconsistent:\n  - " + "\n  - ".join(problems))
        return self

    @cached_property
    def documents_by_id(self) -> dict[str, SourceDocument]:
        return {d.id: d for d in self.documents}

    @cached_property
    def conditions_by_id(self) -> dict[str, ConditionEntry]:
        return {c.id: c for c in self.conditions}


def normalise_for_match(text: str) -> str:
    """Lowercase letters and digits only, so PDF extraction quirks (ligatures, dropped
    apostrophes, curly quotes, line breaks) don't break quote matching."""
    text = unicodedata.normalize("NFKD", text).lower()
    return re.sub(r"[^a-z0-9]+", "", text)


class DocumentText:
    """Reads and caches page text of registry documents, for quote checks and extraction."""

    def __init__(self, registry: SourceRegistry, root: Path):
        self.registry, self.root = registry, root
        self._pages: dict[str, list[str]] = {}

    def pages(self, document_id: str) -> list[str]:
        if document_id not in self._pages:
            from pypdf import (
                PdfReader,  # imported lazily: only needed when checking quotes
            )

            doc = self.registry.documents_by_id[document_id]
            reader = PdfReader(self.root / doc.path)
            self._pages[document_id] = [page.extract_text() or "" for page in reader.pages]
        return self._pages[document_id]

    def contains(self, document_id: str, quote: str, pages: list[int]) -> bool:
        texts = self.pages(document_id)
        chosen = [texts[p - 1] for p in pages if 1 <= p <= len(texts)] if pages else texts
        # Join neighbouring pages too, so a quote that runs across a page break still matches.
        return normalise_for_match(quote) in normalise_for_match(" ".join(chosen))
