"""Background jobs: a Postgres queue (FOR UPDATE SKIP LOCKED) and the comparison job.

Run a worker with `python -m redline.worker`. In dev (REDLINE_INLINE_JOBS=true) the API
drains the queue in a background thread so no second process is needed.
"""

from __future__ import annotations

import logging
import os
import socket
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from . import billing, storage
from .analysis.pipeline import compare_parsed
from .config import get_settings
from .db import Chunk, Comparison, Document, FindingRow, Job, SecurityFlagRow, get_sessionmaker, now
from .embeddings import get_embedder
from .llm.base import ProviderError
from .llm.registry import get_classifier
from .parsing import ParsedDocument, parse_pdf

log = logging.getLogger(__name__)
WORKER_ID = f"{socket.gethostname()}:{os.getpid()}"


def enqueue(db: Session, kind: str, payload: dict) -> Job:
    job = Job(kind=kind, payload=payload)
    db.add(job)
    return job


def claim(db: Session) -> Job | None:
    stmt = (
        select(Job)
        .where(Job.status == "queued", Job.run_after <= now())
        .order_by(Job.created_at)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    job = db.scalars(stmt).first()
    if job is None:
        return None
    job.status, job.locked_by, job.locked_at = "running", WORKER_ID, now()
    job.attempts += 1
    db.commit()
    return job


def ensure_parsed(db: Session, doc: Document) -> ParsedDocument:
    if doc.parsed:
        return ParsedDocument.model_validate(doc.parsed)
    parsed = parse_pdf(storage.get(doc.storage_key), get_settings().max_pages)
    doc.parsed = parsed.model_dump(mode="json")
    doc.page_count = parsed.page_count
    db.commit()
    return parsed


def ensure_chunks(db: Session, doc: Document, parsed: ParsedDocument) -> None:
    s = get_settings()
    embedder = get_embedder(s.embedder, s.embedding_dim)
    existing = db.scalars(select(Chunk.id).where(Chunk.document_id == doc.id, Chunk.embedder == embedder.name)).first()
    if existing or not parsed.blocks:
        return
    vecs = embedder.embed([f"{b.section}\n{b.text}" if b.kind == "paragraph" else b.text for b in parsed.blocks])
    for i, (b, v) in enumerate(zip(parsed.blocks, vecs, strict=False)):
        db.add(Chunk(document_id=doc.id, block_id=b.id, ordinal=i, page=b.page, section=b.section[:500], text=b.text,
                     embedding=v, embedder=embedder.name))
    db.commit()


def run_comparison(db: Session, comparison_id: str) -> None:
    s = get_settings()
    c = db.get(Comparison, comparison_id)
    if c is None:
        return
    c.status, c.started_at, c.error = "parsing", now(), None
    db.commit()

    old_doc, new_doc = db.get(Document, c.old_document_id), db.get(Document, c.new_document_id)
    old, new = ensure_parsed(db, old_doc), ensure_parsed(db, new_doc)

    def progress(stage: str) -> None:
        c.status = stage
        db.commit()

    embedder = get_embedder(s.embedder, s.embedding_dim)
    result = compare_parsed(old, new, get_classifier(c.model), embedder, c.doc_type, progress)

    db.execute(delete(FindingRow).where(FindingRow.comparison_id == c.id))
    db.execute(delete(SecurityFlagRow).where(SecurityFlagRow.comparison_id == c.id))
    for i, f in enumerate(result.findings):
        db.add(FindingRow(
            comparison_id=c.id, ordinal=i, kind=f.kind, materiality=f.materiality, category=f.category, title=f.title,
            explanation=f.explanation, confidence=f.confidence, section=f.section[:500], old_text=f.old_text,
            new_text=f.new_text, old_context=f.old_context, new_context=f.new_context,
            citations=[ct.model_dump(mode="json") for ct in f.citations], injection_suspected=f.injection_suspected,
            needs_review=f.needs_review, grounding=f.grounding, model=f.model, flags=f.flags,
        ))
    for flag in result.security:
        d = flag.as_dict()
        db.add(SecurityFlagRow(comparison_id=c.id, kind=d["kind"], severity=d["severity"], side=d["side"], text=d["text"],
                               detail=d["detail"], page=d["page"], highlights=d["highlights"], patterns=d["patterns"]))
    c.stats = result.stats
    c.usage = result.usage.model_dump()
    c.cost_usd = result.usage.cost_usd
    c.status, c.completed_at = "done", now()

    # Billing events commit atomically with the results they bill for.
    billing.record(db, c.workspace_id, "comparisons", 1, comparison_id=c.id, model=c.model)
    billing.record(db, c.workspace_id, "pages_processed", old.page_count + new.page_count, comparison_id=c.id)
    billing.record(db, c.workspace_id, "llm_input_tokens", result.usage.input_tokens, comparison_id=c.id, model=c.model)
    billing.record(db, c.workspace_id, "llm_output_tokens", result.usage.output_tokens, comparison_id=c.id, model=c.model)
    billing.record(db, c.workspace_id, "llm_cost_usd", round(result.usage.cost_usd, 6), comparison_id=c.id, model=c.model)
    db.commit()

    # Retrieval index for Ask; failure here shouldn't fail the comparison.
    try:
        ensure_chunks(db, old_doc, old)
        ensure_chunks(db, new_doc, new)
    except Exception:  # noqa: BLE001
        log.exception("chunk indexing failed for comparison %s", c.id)
        db.rollback()


HANDLERS = {"compare": lambda db, p: run_comparison(db, p["comparison_id"])}


def process_one() -> bool:
    """Claim and run one job. Returns False when the queue is empty."""
    Session_ = get_sessionmaker()
    with Session_() as db:
        job = claim(db)
        if job is None:
            return False
        job_id, kind, payload = job.id, job.kind, dict(job.payload)
    started = time.monotonic()
    with Session_() as db:
        try:
            HANDLERS[kind](db, payload)
            job = db.get(Job, job_id)
            job.status, job.finished_at = "done", now()
            db.commit()
            log.info("job %s %s %s done in %d ms", job_id[:8], kind, payload, (time.monotonic() - started) * 1000)
        except Exception as e:  # noqa: BLE001
            db.rollback()
            job = db.get(Job, job_id)
            retryable = isinstance(e, ProviderError) and job.attempts < job.max_attempts
            job.error = f"{type(e).__name__}: {e}"[:2000]
            if retryable:
                job.status = "queued"
                job.run_after = now() + timedelta(seconds=30 * 2 ** (job.attempts - 1))
            else:
                job.status, job.finished_at = "failed", now()
                if kind == "compare":
                    c = db.get(Comparison, payload["comparison_id"])
                    if c:
                        c.status, c.error = "failed", str(e)[:2000]
            db.commit()
            if retryable:
                log.warning("job %s %s failed (attempt %d), retrying at %s: %s", job_id[:8], kind, job.attempts,
                            job.run_after.isoformat(timespec="seconds"), e)
            else:
                log.error("job %s %s failed: %s\n%s", job_id[:8], kind, e, traceback.format_exc())
    return True


_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="inline-jobs")
_lock = threading.Lock()


def drain_inline() -> None:
    """Dev mode: process queued jobs in a background thread of the API process."""

    def _drain():
        with _lock:
            while process_one():
                pass

    _executor.submit(_drain)
