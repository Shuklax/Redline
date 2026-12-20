"""Seed demo data: users with each role, a workspace, and the sample tender comparisons.

    python -m redline.seed            # uses REDLINE_DEFAULT_MODEL (heuristic unless configured)
    python -m redline.seed --model anthropic:claude-opus-5-5
"""

from __future__ import annotations

import argparse

from sqlalchemy import select

from . import jobs, storage
from .api.auth import hash_password
from .config import BACKEND_DIR, get_settings
from .db import Comparison, Document, Membership, User, Workspace, get_sessionmaker, init_db
from .parsing import parse_pdf

DEMO_PASSWORD = "redline-demo"
USERS = [
    ("demo@redline.dev", "Dana Owner", "owner"),
    ("reviewer@redline.dev", "Riya Reviewer", "reviewer"),
    ("viewer@redline.dev", "Victor Viewer", "viewer"),
]
SAMPLES = [
    ("tender-a", "LED street lighting tender: Corrigendum 1"),
    ("tender-b", "Data centre AMC tender: Addendum 2"),
    ("tender-a-injected", "LED street lighting tender: vendor-supplied copy (contains hidden text)"),
]


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=None)
    args = ap.parse_args(argv)
    model = args.model or get_settings().default_model
    init_db()
    Session = get_sessionmaker()
    with Session() as db:
        if db.scalars(select(User).where(User.email == USERS[0][0])).first():
            print("demo data already present")
            return
        ws = Workspace(name="Acme Procurement")
        db.add(ws)
        db.flush()
        users = {}
        for email, name, role in USERS:
            u = User(email=email, name=name, password_hash=hash_password(DEMO_PASSWORD))
            db.add(u)
            db.flush()
            db.add(Membership(workspace_id=ws.id, user_id=u.id, role=role))
            users[role] = u
        dataset = BACKEND_DIR / "evals" / "dataset"
        for slug, title in SAMPLES:
            docs = []
            for name, label in (("v1.pdf", "original"), ("v2.pdf", "amended")):
                data = (dataset / slug / name).read_bytes()
                key, digest = storage.put(ws.id, data)
                existing = db.scalars(select(Document).where(Document.workspace_id == ws.id, Document.sha256 == digest)).first()
                if existing:
                    docs.append(existing)
                    continue
                parsed = parse_pdf(data)
                d = Document(workspace_id=ws.id, filename=f"{slug}-{label}.pdf", sha256=digest, size_bytes=len(data),
                             page_count=parsed.page_count, storage_key=key, parsed=parsed.model_dump(mode="json"),
                             uploaded_by=users["owner"].id)
                db.add(d)
                db.flush()
                docs.append(d)
            c = Comparison(workspace_id=ws.id, title=title, old_document_id=docs[0].id, new_document_id=docs[1].id,
                           model=model, created_by=users["owner"].id)
            db.add(c)
            db.flush()
            jobs.enqueue(db, "compare", {"comparison_id": c.id})
        db.commit()
    while jobs.process_one():
        pass
    print(f"Seeded workspace 'Acme Procurement' with model {model}.")
    print("Sign in as demo@redline.dev / reviewer@redline.dev / viewer@redline.dev, password: " + DEMO_PASSWORD)


if __name__ == "__main__":
    main()
