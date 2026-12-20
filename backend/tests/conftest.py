import os
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

_tmp = tempfile.mkdtemp(prefix="redline-test-")
os.environ.setdefault("REDLINE_DATABASE_URL", f"sqlite:///{_tmp}/test.db")
os.environ.setdefault("REDLINE_STORAGE_DIR", f"{_tmp}/storage")
os.environ["REDLINE_INLINE_JOBS"] = "false"

DATASET = ROOT / "evals" / "dataset"


def _pdf(slug: str, name: str) -> bytes:
    return (DATASET / slug / name).read_bytes()


@pytest.fixture(scope="session")
def tender_a() -> tuple[bytes, bytes]:
    return _pdf("tender-a", "v1.pdf"), _pdf("tender-a", "v2.pdf")


@pytest.fixture(scope="session")
def tender_injected() -> tuple[bytes, bytes]:
    return _pdf("tender-a-injected", "v1.pdf"), _pdf("tender-a-injected", "v2.pdf")


def make_pdf(paragraphs: list[str], heading: str | None = "1. General") -> bytes:
    """Tiny PDF builder for unit tests."""
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page()
    y = 72
    if heading:
        page.insert_text((72, y), heading, fontsize=13, fontname="helv")
        y += 28
    for p in paragraphs:
        rect = pymupdf.Rect(72, y, 520, y + 200)
        page.insert_textbox(rect, p, fontsize=10, fontname="helv")
        lines = max(1, int(len(p) / 80) + 1)
        y += 14 * lines + 12
    return doc.tobytes()
