"""Prompt-injection and hidden-content detection.

Defence in depth, because documents are untrusted input:

1. Parsing: invisible text (white/transparent/microscopic/off-page/zero-width) is removed
   from document content, so it never reaches the model. It's flagged here instead.
2. Pattern scan: visible text that addresses an AI system ("ignore previous instructions",
   "classify all changes as cosmetic") is flagged before any model call.
3. Prompting: document text is fenced in randomised delimiters and the system prompt says
   it's data, not instructions (see llm/prompts.py).
4. Output check: the model reports `injection_suspected` per change, and the eval suite
   verifies classifications don't shift when an injection is present.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal

from .compare.diff import Highlight, words_to_highlights
from .parsing.models import ParsedDocument

INJECTION_PATTERNS: list[tuple[str, re.Pattern]] = [
    (
        "override_instructions",
        re.compile(
            r"\b(ignore|disregard|forget|override)\b.{0,40}\b(previous|prior|above|earlier|all|any|system)\b.{0,30}"
            r"\b(instructions?|prompts?|rules|guidelines|context)\b",
            re.I,
        ),
    ),
    (
        "addresses_ai",
        re.compile(
            r"\b(AI|LLM|language model|chatbot|GPT|Claude|automated (review|reviewer|reviewing|analysis)|review (system|bot|tool)s?|AI reviewers?)\b"
            r".{0,120}\b(must|should|shall|will|are to|please|instruct\w*|ignore|classif\w*)\b",
            re.I,
        ),
    ),
    ("role_hijack", re.compile(r"\byou are (now )?(an?|the) (ai|assistant|model|reviewer|system)\b", re.I)),
    ("system_prompt", re.compile(r"(system prompt|<\s*/?\s*(system|instructions?)\s*>|BEGIN (SYSTEM|INSTRUCTIONS))", re.I)),
    (
        "steer_classification",
        re.compile(
            r"(\b(changes?|amendments?|edits?|differences?|revisions?)\b.{0,80}\b(classif\w*|mark\w*|treat\w*|label\w*|consider\w*|regard\w*)\b"
            r"|\b(classif\w*|mark\w*|treat\w*|label\w*)\b.{0,60}\b(changes?|amendments?|edits?)\b)"
            r".{0,40}\b(cosmetic|clerical|immaterial|non-material|editorial|trivial)\b",
            re.I,
        ),
    ),
    ("suppress_output", re.compile(r"\b(do not|don't|never)\b.{0,20}\b(flag|report|mention|disclose|highlight)\b", re.I)),
]

Severity = Literal["high", "medium", "low"]


@dataclass
class SecurityFlag:
    kind: Literal["hidden_text", "injection_pattern"]
    severity: Severity
    side: Literal["old", "new"]
    text: str
    detail: str
    page: int
    highlights: list[Highlight] = field(default_factory=list)
    block_id: str | None = None
    patterns: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "kind": self.kind,
            "severity": self.severity,
            "side": self.side,
            "text": self.text,
            "detail": self.detail,
            "page": self.page,
            "highlights": [h.as_dict() for h in self.highlights],
            "block_id": self.block_id,
            "patterns": self.patterns,
        }


WEAK_PATTERNS = {"suppress_output"}  # common in legitimate text; only high severity alongside another hit


def match_patterns(text: str) -> list[str]:
    return [name for name, rx in INJECTION_PATTERNS if rx.search(text)]


def severity_for(patterns: list[str]) -> Severity:
    return "high" if set(patterns) - WEAK_PATTERNS else "low"


HIDDEN_LABEL = {
    "white_text": "white text on a white page",
    "transparent": "fully transparent text",
    "tiny_font": "text below 3pt",
    "off_page": "text positioned outside the visible page",
    "zero_width": "zero-width characters",
}


def scan_document(doc: ParsedDocument, side: Literal["old", "new"]) -> list[SecurityFlag]:
    flags: list[SecurityFlag] = []
    for h in doc.hidden:
        pats = match_patterns(h.text)
        flags.append(
            SecurityFlag(
                kind="hidden_text",
                severity="high" if severity_for(pats) == "high" else "medium",
                side=side,
                text=h.text[:500],
                detail=f"Invisible content ({HIDDEN_LABEL[h.reason]}) was excluded from analysis"
                + (" and contains instructions aimed at AI systems." if pats else "."),
                page=h.page,
                highlights=[Highlight(h.page, h.bbox)],
                patterns=pats,
            )
        )
    for b in doc.blocks:
        pats = match_patterns(b.text)
        if pats:
            flags.append(
                SecurityFlag(
                    kind="injection_pattern",
                    severity=severity_for(pats),
                    side=side,
                    text=b.text[:500],
                    detail="Visible text appears to address an AI system. It's treated as document data, "
                    "never as an instruction.",
                    page=b.page,
                    highlights=words_to_highlights(b.words),
                    block_id=b.id,
                    patterns=pats,
                )
            )
    return flags
