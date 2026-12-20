from __future__ import annotations

import csv
import io
import re

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import Response
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .. import billing, jobs, storage
from ..ask import answer_question
from ..config import get_settings
from ..db import Comparison, Document, FindingRow, SecurityFlagRow, User, get_db, now
from ..llm.base import ProviderError
from ..llm.registry import missing_key
from ..parsing import PDFParseError, parse_pdf
from .auth import current_user, membership
from .routes_workspaces import audit
from .schemas import (
    AskIn,
    ComparisonDetail,
    ComparisonSummary,
    DocumentOut,
    FindingOut,
    RerunIn,
    ReviewIn,
    SecurityFlagOut,
)

router = APIRouter(tags=["comparisons"])


def _review_progress(db: Session, comparison_id: str) -> dict:
    rows = dict(db.execute(select(FindingRow.review_status, func.count()).where(FindingRow.comparison_id == comparison_id)
                           .group_by(FindingRow.review_status)).all())
    return {k: rows.get(k, 0) for k in ("pending", "accepted", "rejected")}


def _summary(db: Session, c: Comparison) -> ComparisonSummary:
    return ComparisonSummary(
        id=c.id, title=c.title, status=c.status, model=c.model, created_at=c.created_at, completed_at=c.completed_at,
        old_filename=c.old_document.filename, new_filename=c.new_document.filename, stats=c.stats, cost_usd=c.cost_usd,
        review_progress=_review_progress(db, c.id),
    )


def _doc_out(d: Document) -> DocumentOut:
    pages = (d.parsed or {}).get("pages", [])
    return DocumentOut(id=d.id, filename=d.filename, page_count=d.page_count, pages=pages)


def _finding_out(f: FindingRow) -> FindingOut:
    return FindingOut.model_validate(f, from_attributes=True)


def _check_model(model: str) -> None:
    if model not in get_settings().allowed_model_list:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Model {model!r} is not enabled")
    if key := missing_key(model):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Model {model!r} is unavailable: set {key} on the server")


def _get_comparison(db: Session, user: User, comparison_id: str, minimum: str = "viewer") -> tuple[Comparison, str]:
    c = db.get(Comparison, comparison_id)
    if c is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Comparison not found")
    m = membership(db, user, c.workspace_id, minimum)
    return c, m.role


def _store_upload(db: Session, workspace_id: str, upload: UploadFile, user: User) -> Document:
    s = get_settings()
    limit = s.max_upload_mb * 1024 * 1024
    data = upload.file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, f"{upload.filename} exceeds {s.max_upload_mb} MB")
    if not data.startswith(b"%PDF"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"{upload.filename} is not a PDF")
    key, digest = storage.put(workspace_id, data)
    existing = db.scalars(select(Document).where(Document.workspace_id == workspace_id, Document.sha256 == digest)).first()
    if existing and existing.parsed:
        return existing
    try:
        parsed = parse_pdf(data, s.max_pages)  # fail fast on scanned/encrypted files, before queueing
    except PDFParseError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"{upload.filename}: {e}") from e
    doc = Document(workspace_id=workspace_id, filename=upload.filename or "document.pdf", sha256=digest, size_bytes=len(data),
                   page_count=parsed.page_count, storage_key=key, parsed=parsed.model_dump(mode="json"), uploaded_by=user.id)
    db.add(doc)
    db.flush()
    return doc


@router.get("/workspaces/{workspace_id}/comparisons", response_model=list[ComparisonSummary])
def list_comparisons(workspace_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    membership(db, user, workspace_id)
    cs = db.scalars(select(Comparison).where(Comparison.workspace_id == workspace_id).order_by(Comparison.created_at.desc())).all()
    return [_summary(db, c) for c in cs]


@router.post("/workspaces/{workspace_id}/comparisons", response_model=ComparisonSummary, status_code=201)
def create_comparison(  # sync on purpose: parsing is CPU-bound, so it runs in the threadpool
    workspace_id: str,
    old_file: UploadFile = File(...),
    new_file: UploadFile = File(...),
    title: str = Form(""),
    model: str = Form(""),
    doc_type: str = Form("tender document"),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    s = get_settings()
    membership(db, user, workspace_id, "reviewer")
    model = model or s.default_model
    _check_model(model)
    old_doc = _store_upload(db, workspace_id, old_file, user)
    new_doc = _store_upload(db, workspace_id, new_file, user)
    c = Comparison(workspace_id=workspace_id, title=title.strip() or f"{old_doc.filename} → {new_doc.filename}",
                   old_document_id=old_doc.id, new_document_id=new_doc.id, model=model, doc_type=doc_type[:80],
                   created_by=user.id)
    db.add(c)
    db.flush()
    jobs.enqueue(db, "compare", {"comparison_id": c.id})
    audit(db, workspace_id, user, "comparison.created", "comparison", c.id, model=model)
    db.commit()
    db.refresh(c)
    if s.inline_jobs:
        jobs.drain_inline()
    return _summary(db, c)


@router.get("/comparisons/{comparison_id}", response_model=ComparisonDetail)
def get_comparison(comparison_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c, role = _get_comparison(db, user, comparison_id)
    findings = db.scalars(select(FindingRow).where(FindingRow.comparison_id == c.id).order_by(FindingRow.ordinal)).all()
    flags = db.scalars(select(SecurityFlagRow).where(SecurityFlagRow.comparison_id == c.id)).all()
    base = _summary(db, c).model_dump()
    return ComparisonDetail(
        **base, workspace_id=c.workspace_id, doc_type=c.doc_type, error=c.error, usage=c.usage,
        old_document=_doc_out(c.old_document), new_document=_doc_out(c.new_document),
        findings=[_finding_out(f) for f in findings],
        security_flags=[SecurityFlagOut.model_validate(f, from_attributes=True) for f in flags],
        your_role=role,
    )


@router.post("/comparisons/{comparison_id}/rerun", response_model=ComparisonSummary)
def rerun(comparison_id: str, body: RerunIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = get_settings()
    c, _ = _get_comparison(db, user, comparison_id, "reviewer")
    _check_model(body.model)
    if c.status not in ("done", "failed"):
        raise HTTPException(status.HTTP_409_CONFLICT, "Comparison is still running")
    # Clear the previous run so a failed re-run never shows stale findings next to a "failed" status.
    db.execute(delete(FindingRow).where(FindingRow.comparison_id == c.id))
    db.execute(delete(SecurityFlagRow).where(SecurityFlagRow.comparison_id == c.id))
    c.model, c.status, c.error = body.model, "queued", None
    c.stats = c.usage = c.started_at = c.completed_at = None
    c.cost_usd = 0.0
    jobs.enqueue(db, "compare", {"comparison_id": c.id})
    audit(db, c.workspace_id, user, "comparison.rerun", "comparison", c.id, model=body.model)
    db.commit()
    if s.inline_jobs:
        jobs.drain_inline()
    return _summary(db, c)


@router.delete("/comparisons/{comparison_id}", status_code=204)
def delete_comparison(comparison_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c, _ = _get_comparison(db, user, comparison_id, "owner")
    audit(db, c.workspace_id, user, "comparison.deleted", "comparison", c.id, title=c.title)
    db.delete(c)
    db.commit()


@router.patch("/findings/{finding_id}", response_model=FindingOut)
def review_finding(finding_id: str, body: ReviewIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    f = db.get(FindingRow, finding_id)
    if f is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Finding not found")
    c, _ = _get_comparison(db, user, f.comparison_id, "reviewer")
    old = f.review_status
    f.review_status = body.review_status
    f.review_note = body.note
    f.reviewed_by = user.email if body.review_status != "pending" else None
    f.reviewed_at = now() if body.review_status != "pending" else None
    audit(db, c.workspace_id, user, f"finding.{body.review_status}", "finding", f.id, old=old, title=f.title,
          note=body.note)
    db.commit()
    return _finding_out(f)


@router.get("/documents/{document_id}/file")
def document_file(document_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    d = db.get(Document, document_id)
    if d is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
    membership(db, user, d.workspace_id)
    safe_name = re.sub(r"[^A-Za-z0-9._ -]", "_", d.filename)[:150] or "document.pdf"
    return Response(storage.get(d.storage_key), media_type="application/pdf",
                    headers={"Cache-Control": "private, max-age=3600", "Content-Disposition": f'inline; filename="{safe_name}"'})


@router.post("/comparisons/{comparison_id}/ask")
def ask(comparison_id: str, body: AskIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    from ..parsing import ParsedDocument

    c, _ = _get_comparison(db, user, comparison_id)
    if c.status != "done":
        raise HTTPException(status.HTTP_409_CONFLICT, "Comparison is not finished yet")
    model = body.model or c.model
    _check_model(model)
    old = ParsedDocument.model_validate(c.old_document.parsed)
    new = ParsedDocument.model_validate(c.new_document.parsed)
    jobs.ensure_chunks(db, c.old_document, old)
    jobs.ensure_chunks(db, c.new_document, new)
    try:
        result = answer_question(db, c, body.question, model, old, new)
    except ProviderError as e:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(e)) from e
    usage = result.get("usage", {})
    billing.record(db, c.workspace_id, "questions_asked", 1, comparison_id=c.id, model=model)
    billing.record(db, c.workspace_id, "llm_input_tokens", usage.get("input_tokens", 0), comparison_id=c.id, model=model)
    billing.record(db, c.workspace_id, "llm_output_tokens", usage.get("output_tokens", 0), comparison_id=c.id, model=model)
    billing.record(db, c.workspace_id, "llm_cost_usd", round(usage.get("cost_usd", 0.0), 6), comparison_id=c.id, model=model)
    db.commit()
    return result


@router.get("/comparisons/{comparison_id}/export.csv")
def export_csv(comparison_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c, _ = _get_comparison(db, user, comparison_id)
    findings = db.scalars(select(FindingRow).where(FindingRow.comparison_id == c.id).order_by(FindingRow.ordinal)).all()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["#", "materiality", "category", "title", "explanation", "section", "old_text", "new_text", "old_pages",
                "new_pages", "review_status", "reviewed_by", "review_note", "model", "confidence"])
    for f in findings:
        pages = {side: sorted({h["page"] + 1 for ct in f.citations if ct["side"] == side for h in ct["highlights"]})
                 for side in ("old", "new")}
        w.writerow([f.ordinal + 1, f.materiality, f.category, f.title, f.explanation, f.section, f.old_text, f.new_text,
                    " ".join(map(str, pages["old"])), " ".join(map(str, pages["new"])), f.review_status,
                    f.reviewed_by or "", f.review_note or "", f.model, f"{f.confidence:.2f}"])
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="redline-{c.id[:8]}.csv"'})
