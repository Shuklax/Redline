"""Data model for a layout-aware parsed PDF.

Coordinates are PDF points with a top-left origin (PyMuPDF convention), relative to the
page's visible rectangle. The frontend multiplies by its render scale to draw highlights.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

BBox = tuple[float, float, float, float]


class Word(BaseModel):
    t: str  # text
    p: int  # 0-based page index
    b: BBox  # bounding box
    # Second fragment when a hyphenated word was re-joined across a line break.
    b2: tuple[int, BBox] | None = None


class Block(BaseModel):
    id: str
    kind: Literal["heading", "paragraph"]
    text: str  # words joined by single spaces; char offsets are derived from this
    words: list[Word]
    number: str | None = None  # clause number, e.g. "4.2"
    level: int = 0
    section: str = ""  # nearest heading above this block
    page: int = 0

    def word_offsets(self) -> list[tuple[int, int]]:
        """(start, end) char offsets of each word inside `text`."""
        out, pos = [], 0
        for w in self.words:
            out.append((pos, pos + len(w.t)))
            pos += len(w.t) + 1
        return out


class HiddenSpan(BaseModel):
    text: str
    page: int
    bbox: BBox
    reason: Literal["white_text", "tiny_font", "off_page", "transparent", "zero_width"]


class PageInfo(BaseModel):
    width: float
    height: float


class ParsedDocument(BaseModel):
    pages: list[PageInfo]
    blocks: list[Block]
    hidden: list[HiddenSpan] = Field(default_factory=list)
    furniture_removed: int = 0  # running headers/footers/page numbers dropped
    body_font_size: float = 10.0

    @property
    def page_count(self) -> int:
        return len(self.pages)

    def block_by_id(self) -> dict[str, Block]:
        return {b.id: b for b in self.blocks}

    def full_text(self) -> str:
        return "\n\n".join(b.text for b in self.blocks)
