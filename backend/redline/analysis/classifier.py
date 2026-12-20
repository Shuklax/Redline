"""Turn hunks into reviewed-ready findings.

- Trivial hunks (renumbering, punctuation-only) are resolved deterministically: no tokens spent.
- Everything else is sent to the configured model in batches, validated (schema, ids,
  verbatim quotes) and retried with feedback; whatever still fails falls back to the
  heuristic assessor and is marked `needs_review`.
- Each finding carries citations: the changed words themselves plus every evidence quote,
  resolved to page + rectangle so the UI can jump to and highlight them.
"""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from ..compare.diff import Highlight, Hunk
from ..llm.base import LLMProvider, ProviderError
from ..llm.prompts import (
    SYSTEM_PROMPT,
    BatchAssessment,
    HunkAssessment,
    PromptHunk,
    build_user_prompt,
    sanitize,
)
from ..parsing.models import Block, ParsedDocument
from ..schemas import CATEGORIES, Citation, Finding, HighlightBox, Usage
from ..security import match_patterns, severity_for
from ..text import find_span
from . import heuristic
from .structured import structured_call

log = logging.getLogger(__name__)


@dataclass
class AnalysisContext:
    old: ParsedDocument
    new: ParsedDocument
    doc_type: str = "tender document"
    old_blocks: dict[str, Block] = field(init=False)
    new_blocks: dict[str, Block] = field(init=False)

    def __post_init__(self):
        self.old_blocks = self.old.block_by_id()
        self.new_blocks = self.new.block_by_id()


def _boxes(hs: list[Highlight]) -> list[HighlightBox]:
    return [HighlightBox(**h.as_dict()) for h in hs]


def quote_highlights(block: Block, quote: str) -> list[Highlight] | None:
    """Resolve a verbatim quote to highlight rectangles inside a block, or None if absent."""
    from ..compare.diff import words_to_highlights

    span = find_span(sanitize(block.text), quote)
    if span is None:
        return None
    start, end = span
    sel = [w for w, (a, b) in zip(block.words, block.word_offsets(), strict=False) if a < end and b > start]
    return words_to_highlights(sel)


def _change_citations(h: Hunk) -> list[Citation]:
    cites = []
    if h.old_block and h.kind != "added":
        cites.append(Citation(side="old", block_id=h.old_block, quote=h.old_text[:500], role="change",
                              highlights=_boxes(h.old_highlights)))
    if h.new_block and h.kind != "deleted":
        cites.append(Citation(side="new", block_id=h.new_block, quote=h.new_text[:500], role="change",
                              highlights=_boxes(h.new_highlights)))
    return cites


def _evidence_citations(h: Hunk, evidence: list[tuple[str, str]], ctx: AnalysisContext) -> tuple[list[Citation], bool]:
    """Returns (citations, all_quotes_grounded)."""
    cites, ok = [], True
    for side, quote in evidence:
        block_id = h.old_block if side == "old" else h.new_block
        block = (ctx.old_blocks if side == "old" else ctx.new_blocks).get(block_id or "")
        hl = quote_highlights(block, quote) if block else None
        if not hl:
            ok = False
            continue
        cites.append(Citation(side=side, block_id=block_id, quote=quote, role="evidence", highlights=_boxes(hl)))
    return cites, ok


def _finding(h: Hunk, a: heuristic.Assessment, ctx: AnalysisContext, model: str, needs_review: bool = False) -> Finding:
    ev_cites, grounded = _evidence_citations(h, a.evidence, ctx)
    injected = a.injection_suspected
    materiality, category = a.materiality, a.category if a.category in CATEGORIES else "other"
    # Defence in depth: if the changed text itself matches an injection pattern, the
    # deterministic scanner overrides whatever the model said.
    pats = match_patterns(f"{h.old_text} {h.new_text}")
    if pats and severity_for(pats) == "high":
        injected, materiality, category = True, "material", "security_injection"
    return Finding(
        id="",
        hunk_ids=[h.id],
        kind=h.kind,
        materiality=materiality,
        category=category,
        title=a.title.strip()[:160] or "Change",
        explanation=a.explanation.strip(),
        confidence=max(0.0, min(1.0, a.confidence)),
        section=h.section,
        old_text=h.old_text,
        new_text=h.new_text,
        old_context=h.old_context,
        new_context=h.new_context,
        citations=_change_citations(h) + ev_cites,
        injection_suspected=injected,
        needs_review=needs_review or injected or a.confidence < 0.5,
        grounding="verified" if grounded else "partial",
        model=model,
        flags=list(h.flags),
    )


def _merge_renumbering(findings: list[Finding], hunks: dict[str, Hunk]) -> list[Finding]:
    renum = [f for f in findings if "renumber_only" in f.flags]
    if len(renum) < 2:
        return findings
    first = renum[0]
    merged = first.model_copy(
        update={
            "hunk_ids": [hid for f in renum for hid in f.hunk_ids],
            "title": f"{len(renum)} clauses renumbered",
            "explanation": "Clause numbers shifted (typically because a clause was inserted or removed). "
            "The clause text is unchanged.",
            "citations": [c for f in renum for c in f.citations],
            "old_text": ", ".join(f.old_text for f in renum)[:500],
            "new_text": ", ".join(f.new_text for f in renum)[:500],
        }
    )
    out, done = [], False
    for f in findings:
        if "renumber_only" in f.flags:
            if not done:
                out.append(merged)
                done = True
            continue
        out.append(f)
    return out


def _finalize(findings: list[Finding], hunks: list[Hunk]) -> list[Finding]:
    by_id = {h.id: h for h in hunks}
    order = {h.id: i for i, h in enumerate(hunks)}
    findings = sorted(findings, key=lambda f: order[f.hunk_ids[0]])
    findings = _merge_renumbering(findings, by_id)
    for i, f in enumerate(findings, 1):
        f.id = f"f{i}"
    return findings


class HeuristicClassifier:
    name = "heuristic"
    model = "heuristic"

    def classify(self, hunks: list[Hunk], ctx: AnalysisContext) -> tuple[list[Finding], Usage]:
        return _finalize([_finding(h, heuristic.assess(h), ctx, self.name) for h in hunks], hunks), Usage()


class LLMClassifier:
    def __init__(self, provider: LLMProvider, batch_size: int = 12, max_retries: int = 2, concurrency: int = 4,
                 max_batch_chars: int = 14000):
        self.provider = provider
        self.name = provider.name
        self.model = provider.model
        self.batch_size = batch_size
        self.max_retries = max_retries
        self.concurrency = concurrency
        self.max_batch_chars = max_batch_chars

    def _batches(self, hunks: list[Hunk]) -> list[list[Hunk]]:
        batches, cur, size, seen_pairs = [], [], 0, set()
        for h in hunks:
            pair = (h.old_block, h.new_block)
            cost = 0 if pair in seen_pairs else len(h.old_context) + len(h.new_context)
            cost += len(h.old_text) + len(h.new_text) + 80
            if cur and (len(cur) >= self.batch_size or size + cost > self.max_batch_chars):
                batches.append(cur)
                cur, size, seen_pairs = [], 0, set()
                cost = len(h.old_context) + len(h.new_context) + len(h.old_text) + len(h.new_text) + 80
            cur.append(h)
            seen_pairs.add(pair)
            size += cost
        if cur:
            batches.append(cur)
        return batches

    @staticmethod
    def _check(batch: list[Hunk]):
        by_id = {h.id: h for h in batch}

        def check(value: BatchAssessment) -> list[str]:
            errors = []
            ids = [a.hunk_id for a in value.assessments]
            missing = [i for i in by_id if i not in ids]
            if missing:
                errors.append(f"Missing assessments for hunk ids: {', '.join(missing)}")
            extra = [i for i in ids if i not in by_id]
            if extra:
                errors.append(f"Unknown hunk ids (assess only the listed ids): {', '.join(extra)}")
            if len(set(ids)) != len(ids):
                errors.append("Each hunk id must appear exactly once")
            for a in value.assessments:
                h = by_id.get(a.hunk_id)
                if h is None:
                    continue
                if not a.explanation.strip():
                    errors.append(f"{a.hunk_id}: explanation is empty")
                if not a.evidence:
                    errors.append(f"{a.hunk_id}: at least one evidence quote is required")
                for ev in a.evidence:
                    passage = h.old_context if ev.side == "old" else h.new_context
                    if not passage:
                        errors.append(f"{a.hunk_id}: there is no {ev.side.upper()} passage for this hunk; quote the other side")
                    elif find_span(sanitize(passage), ev.quote) is None:
                        errors.append(f'{a.hunk_id}: quote not found verbatim in the {ev.side.upper()} passage: "{ev.quote[:100]}"')
            return errors

        return check

    def _run_batch(self, batch: list[Hunk], ctx: AnalysisContext) -> tuple[dict[str, HunkAssessment], Usage, bool]:
        prompt_hunks = [
            PromptHunk(h.id, h.kind, h.section, h.old_block, h.new_block, h.old_context, h.new_context, h.old_text, h.new_text)
            for h in batch
        ]
        try:
            res = structured_call(
                self.provider,
                system=SYSTEM_PROMPT.format(doc_type=ctx.doc_type),
                user=build_user_prompt(prompt_hunks, ctx.doc_type),
                output=BatchAssessment,
                check=self._check(batch),
                max_retries=self.max_retries,
            )
        except ProviderError as e:
            log.error("batch failed on %s: %s", self.provider.name, e)
            return {}, Usage(), False
        got = {a.hunk_id: a for a in (res.value.assessments if res.value else [])}
        return got, res.usage, not res.errors

    def classify(self, hunks: list[Hunk], ctx: AnalysisContext) -> tuple[list[Finding], Usage]:
        trivial = [h for h in hunks if h.is_trivially_cosmetic]
        todo = [h for h in hunks if not h.is_trivially_cosmetic]
        findings = [_finding(h, heuristic.assess(h), ctx, "rules") for h in trivial]
        usage = Usage()
        batches = self._batches(todo)
        with ThreadPoolExecutor(max_workers=max(1, self.concurrency)) as pool:
            results = list(pool.map(lambda b: self._run_batch(b, ctx), batches))
        for batch, (got, u, _clean) in zip(batches, results, strict=False):
            usage = usage.add(u)
            for h in batch:
                a = got.get(h.id)
                if a is None:
                    # Model failed for this hunk: fall back, and make a human look at it.
                    findings.append(_finding(h, heuristic.assess(h), ctx, "heuristic-fallback", needs_review=True))
                    continue
                valid_ev = [(e.side, e.quote) for e in a.evidence]
                findings.append(
                    _finding(
                        h,
                        heuristic.Assessment(
                            materiality=a.materiality,
                            category=a.category,
                            title=a.title,
                            explanation=a.explanation,
                            confidence=a.confidence,
                            evidence=valid_ev,
                            injection_suspected=a.injection_suspected,
                        ),
                        ctx,
                        self.provider.name,
                    )
                )
        return _finalize(findings, hunks), usage
