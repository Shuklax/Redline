"""The comparison pipeline as a pure function: bytes in, findings out.

The API worker and the eval runner both call `compare_documents`, so what the eval
measures is exactly what users get.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field

from ..compare import BlockPair, Hunk, align, build_hunks
from ..embeddings import Embedder, HashingEmbedder
from ..parsing import ParsedDocument, parse_pdf
from ..schemas import Finding, Usage
from ..security import SecurityFlag, scan_document
from .classifier import AnalysisContext

Progress = Callable[[str], None]


@dataclass
class ComparisonResult:
    old: ParsedDocument
    new: ParsedDocument
    pairs: list[BlockPair]
    hunks: list[Hunk]
    findings: list[Finding]
    security: list[SecurityFlag]
    usage: Usage
    model: str
    timings_ms: dict[str, int] = field(default_factory=dict)

    @property
    def stats(self) -> dict:
        kinds: dict[str, int] = {}
        for p in self.pairs:
            kinds[p.kind] = kinds.get(p.kind, 0) + 1
        return {
            "pages_old": self.old.page_count,
            "pages_new": self.new.page_count,
            "blocks_old": len(self.old.blocks),
            "blocks_new": len(self.new.blocks),
            "alignment": kinds,
            "hunks": len(self.hunks),
            "findings": len(self.findings),
            "material": sum(f.materiality == "material" for f in self.findings),
            "cosmetic": sum(f.materiality == "cosmetic" for f in self.findings),
            "needs_review": sum(f.needs_review for f in self.findings),
            "security_flags": len(self.security),
            "timings_ms": self.timings_ms,
        }


def compare_parsed(
    old: ParsedDocument,
    new: ParsedDocument,
    classifier,
    embedder: Embedder | None = None,
    doc_type: str = "tender document",
    progress: Progress | None = None,
) -> ComparisonResult:
    say = progress or (lambda _s: None)
    embedder = embedder or HashingEmbedder()
    t: dict[str, int] = {}

    say("aligning")
    t0 = time.monotonic()
    pairs = align(old, new, embedder)
    hunks = build_hunks(old, new, pairs)
    t["align_diff"] = int((time.monotonic() - t0) * 1000)

    security = scan_document(old, "old") + scan_document(new, "new")

    say("analyzing")
    t0 = time.monotonic()
    findings, usage = classifier.classify(hunks, AnalysisContext(old, new, doc_type))
    t["classify"] = int((time.monotonic() - t0) * 1000)

    return ComparisonResult(old, new, pairs, hunks, findings, security, usage, classifier.name, t)


def compare_documents(
    old_pdf: bytes,
    new_pdf: bytes,
    classifier,
    embedder: Embedder | None = None,
    doc_type: str = "tender document",
    progress: Progress | None = None,
    max_pages: int = 500,
) -> ComparisonResult:
    say = progress or (lambda _s: None)
    say("parsing")
    t0 = time.monotonic()
    old = parse_pdf(old_pdf, max_pages)
    new = parse_pdf(new_pdf, max_pages)
    parse_ms = int((time.monotonic() - t0) * 1000)
    res = compare_parsed(old, new, classifier, embedder, doc_type, progress)
    res.timings_ms = {"parse": parse_ms, **res.timings_ms}
    return res
