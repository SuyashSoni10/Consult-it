"""Load the validated content in `data/` into Postgres: `uv run python -m app.db.seed [--dry-run]`.

Loads the source registry, the vocabulary and every care plan template. It is all-or-nothing:
every plan is checked against the vocabulary and the source registry (and, with SOURCES_ROOT
set, every quote against its PDF) before anything is written. Published plan versions are
never overwritten (the database also enforces this). Re-running is safe.
"""

import argparse
import asyncio
import sys
from pathlib import Path

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.care_plans.sources import DocumentText, SourceRegistry
from app.care_plans.template import CarePlanTemplate, PlanStatus
from app.care_plans.validation import (
    check_template_against_sources,
    check_template_against_vocabulary,
    review_queue,
)
from app.care_plans.vocabulary import ClinicalVocabulary

from .config import get_settings
from .models import (
    CarePlanTemplateRecord,
    Condition,
    ExtractionRun,
    SourceDocument,
    VocabularyVersion,
)
from .models.content import ExtractionStatus
from .repositories import get_or_create_hospital
from .session import get_engine, get_session_factory


class SeedError(RuntimeError):
    pass


def load_content(data: Path, sources_root: Path | None):
    registry = SourceRegistry.model_validate_json((data / "sources.json").read_text())
    vocab = ClinicalVocabulary.model_validate_json((data / "vocabulary.json").read_text())
    text = DocumentText(registry, sources_root) if sources_root else None
    plans, problems = [], []
    for path in sorted((data / "care_plans").glob("*.json")):
        plan = CarePlanTemplate.model_validate_json(path.read_text())
        found = check_template_against_vocabulary(plan, vocab) + check_template_against_sources(plan, registry, text)
        problems += [f"{path.name}: {p}" for p in found]
        plans.append(plan)
    if problems:
        raise SeedError("content has problems; nothing was written:\n  - " + "\n  - ".join(problems))
    return registry, vocab, plans


async def upsert_registry(session: AsyncSession, registry: SourceRegistry) -> None:
    conditions = [c.model_dump(include={"id", "name", "folder", "status", "reason"}) for c in registry.conditions]
    stmt = insert(Condition).values(conditions)
    await session.execute(
        stmt.on_conflict_do_update(
            index_elements=[Condition.id],
            set_={k: stmt.excluded[k] for k in ("name", "folder", "status", "reason")},
        )
    )
    docs = [
        {**d.model_dump(exclude={"condition"}, mode="json"), "condition_id": d.condition} for d in registry.documents
    ]
    stmt = insert(SourceDocument).values(docs)
    await session.execute(
        stmt.on_conflict_do_update(
            index_elements=[SourceDocument.id],
            set_={k: stmt.excluded[k] for k in docs[0] if k != "id"},
        )
    )


async def upsert_vocabulary(session: AsyncSession, vocab: ClinicalVocabulary) -> bool:
    document = vocab.model_dump(mode="json")
    existing = await session.get(VocabularyVersion, vocab.version)
    if existing is None:
        session.add(VocabularyVersion(version=vocab.version, document=document, parameter_count=len(vocab.parameters)))
        return True
    if existing.document != document:
        raise SeedError(f"vocabulary {vocab.version} already loaded with different content; bump `version`")
    return False


async def upsert_plan(session: AsyncSession, plan: CarePlanTemplate, vocab: ClinicalVocabulary, method: str) -> str:
    document = plan.model_dump(mode="json", by_alias=True)
    todo = review_queue(plan, vocab)
    record = await session.get(CarePlanTemplateRecord, (plan.id, plan.version))
    if record is not None and record.document == document:
        return "unchanged"
    if record is not None and record.status in (PlanStatus.APPROVED, PlanStatus.RETIRED):
        raise SeedError(f"{plan.id} v{plan.version} is {record.status} and its file has changed; bump `version`")
    values = {
        "condition_id": plan.condition.catalog_id,
        "name": plan.condition.name,
        "status": plan.status,
        "schema_version": plan.schema_version,
        "vocabulary_version": vocab.version,
        "document": document,
        "review_tasks": todo,
        "approved_at": plan.governance.approved_at,
    }
    if record is None:
        session.add(CarePlanTemplateRecord(id=plan.id, version=plan.version, **values))
        outcome = "added"
    else:
        for key, value in values.items():
            setattr(record, key, value)
        outcome = "updated"
    await session.flush()
    session.add(
        ExtractionRun(
            condition_id=plan.condition.catalog_id,
            template_id=plan.id,
            template_version=plan.version,
            method=method,
            documents=plan.source_documents,
            status=ExtractionStatus.SUCCEEDED,
            review_tasks=todo,
        )
    )
    return outcome


async def seed(data: Path, sources_root: Path | None, method: str, dry_run: bool) -> None:
    registry, vocab, plans = load_content(data, sources_root)
    settings = get_settings()
    async with get_session_factory()() as session:
        await get_or_create_hospital(session, settings.hospital_name, settings.hospital_timezone)
        await upsert_registry(session, registry)
        vocab_added = await upsert_vocabulary(session, vocab)
        await session.flush()
        outcomes = {p.id: await upsert_plan(session, p, vocab, method) for p in plans}
        if dry_run:
            await session.rollback()
        else:
            await session.commit()
    await get_engine().dispose()
    verb = "would load" if dry_run else "loaded"
    print(f"{verb}: {len(registry.conditions)} conditions, {len(registry.documents)} source documents, "
          f"vocabulary {vocab.version} ({'new' if vocab_added else 'unchanged'}, {len(vocab.parameters)} parameters)")
    for plan_id, outcome in outcomes.items():
        print(f"  plan {plan_id}: {outcome}")


def main() -> int:
    settings = get_settings()
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--sources-root", type=Path, default=settings.sources_root)
    parser.add_argument("--method", default="claude-code-session", help="how the plans were extracted")
    parser.add_argument("--dry-run", action="store_true", help="validate and write inside a transaction, then roll back")
    args = parser.parse_args()
    try:
        asyncio.run(seed(args.data, args.sources_root, args.method, args.dry_run))
    except SeedError as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
