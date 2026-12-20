"""Domain models produced by the analysis pipeline (provider-independent)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Materiality = Literal["material", "cosmetic"]
Category = Literal[
    "amount",
    "date_deadline",
    "obligation",
    "scope_quantity",
    "eligibility",
    "penalty_liability",
    "party_entity",
    "legal_terms",
    "process_submission",
    "technical_spec",
    "reference_numbering",
    "wording_formatting",
    "security_injection",
    "other",
]
CATEGORIES: tuple[str, ...] = Category.__args__  # type: ignore[attr-defined]


class HighlightBox(BaseModel):
    page: int
    x0: float
    y0: float
    x1: float
    y1: float


class Citation(BaseModel):
    side: Literal["old", "new"]
    block_id: str | None
    quote: str
    role: Literal["change", "evidence"]  # the changed words themselves, or a supporting quote
    highlights: list[HighlightBox]


class Finding(BaseModel):
    id: str
    hunk_ids: list[str]
    kind: Literal["modified", "added", "deleted", "moved"]
    materiality: Materiality
    category: Category
    title: str
    explanation: str
    confidence: float = Field(ge=0, le=1)
    section: str = ""
    old_text: str = ""
    new_text: str = ""
    old_context: str = ""
    new_context: str = ""
    citations: list[Citation] = Field(default_factory=list)
    injection_suspected: bool = False
    needs_review: bool = False  # validation fell back or model unsure; a human must look
    grounding: Literal["verified", "partial"] = "verified"
    model: str = ""
    flags: list[str] = Field(default_factory=list)


class Usage(BaseModel):
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: int = 0
    retries: int = 0
    validation_failures: int = 0
    refusals: int = 0

    def add(self, other: Usage) -> Usage:
        return Usage(**{k: getattr(self, k) + getattr(other, k) for k in Usage.model_fields})
