"""Blob storage for uploaded PDFs. Local disk here; swap for S3/GCS behind the same two calls."""

from __future__ import annotations

import hashlib
from pathlib import Path

from .config import get_settings


def _root() -> Path:
    root = Path(get_settings().storage_dir)
    root.mkdir(parents=True, exist_ok=True)
    return root


def put(workspace_id: str, data: bytes) -> tuple[str, str]:
    """Content-addressed write. Returns (storage_key, sha256)."""
    digest = hashlib.sha256(data).hexdigest()
    key = f"{workspace_id}/{digest}.pdf"
    path = _root() / key
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_bytes(data)
    return key, digest


def get(key: str) -> bytes:
    path = (_root() / key).resolve()
    if _root().resolve() not in path.parents:
        raise ValueError("invalid storage key")
    return path.read_bytes()
