"""Layout-aware PDF parsing with PyMuPDF.

Pipeline: chars (rawdict) -> words with exact boxes and style -> lines -> drop running
headers/footers -> paragraphs and headings -> clause numbering and section paths.

Text that a human cannot see (white or transparent text, microscopic fonts, text placed
off the page, zero-width characters) is *not* treated as document content. It is kept
in `ParsedDocument.hidden` so the security scanner can flag it. This is the first layer
of the prompt-injection defence: hidden instructions never reach the LLM.
"""

from __future__ import annotations

import re
import statistics
import unicodedata
from collections import Counter
from dataclasses import dataclass, field

import pymupdf

from .models import BBox, Block, HiddenSpan, PageInfo, ParsedDocument, Word

ZERO_WIDTH = dict.fromkeys(map(ord, "​‌‍⁠﻿"), None)
CLAUSE_RE = re.compile(r"^(?:(?:section|clause|article)\s+)?((?:\d{1,3}\.)*\d{1,3})(?:[.)]|\s)", re.I)
SUBCLAUSE_RE = re.compile(r"^\(([a-z]|[ivx]{1,4})\)\s")
BULLET_RE = re.compile(r"^[•●▪\-\*]\s")
PAGE_NUM_RE = re.compile(r"^(page\s*)?[-–]?\s*\d+\s*([-–]|(of|/)\s*\d+)?\s*$", re.I)


class PDFParseError(ValueError):
    pass


@dataclass
class _Word:
    text: str
    page: int
    bbox: BBox
    size: float
    bold: bool


@dataclass
class _Line:
    page: int
    block_no: int
    bbox: BBox
    words: list[_Word] = field(default_factory=list)

    @property
    def text(self) -> str:
        return " ".join(w.text for w in self.words)

    @property
    def size(self) -> float:
        return max((w.size for w in self.words), default=0.0)

    @property
    def bold(self) -> bool:
        return bool(self.words) and all(w.bold for w in self.words)


def _union(a: BBox, b: BBox) -> BBox:
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))


def _r(b) -> BBox:
    return (round(b[0], 2), round(b[1], 2), round(b[2], 2), round(b[3], 2))


def _hidden_reason(span: dict, page_rect: pymupdf.Rect) -> str | None:
    if span.get("alpha", 255) == 0:
        return "transparent"
    color = span.get("color", 0)
    r, g, b = (color >> 16) & 255, (color >> 8) & 255, color & 255
    if min(r, g, b) >= 240:  # white on (assumed) white page
        return "white_text"
    if span.get("size", 10) < 3.0:
        return "tiny_font"
    sb = pymupdf.Rect(span["bbox"])
    if sb.is_empty or not sb.intersects(page_rect):
        return "off_page"
    inter = sb & page_rect
    if inter.get_area() < 0.5 * max(sb.get_area(), 1e-6):
        return "off_page"
    return None


def _span_words(span: dict, page: int) -> list[_Word]:
    """Group a span's characters into whitespace-separated words with exact boxes."""
    words: list[_Word] = []
    buf, box = [], None
    bold = bool(span.get("flags", 0) & 16) or "bold" in span.get("font", "").lower()
    size = float(span.get("size", 10))

    def flush():
        nonlocal buf, box
        if buf:
            text = "".join(buf).translate(ZERO_WIDTH)
            text = unicodedata.normalize("NFKC", text)
            if text.strip():
                words.append(_Word(text.strip(), page, _r(box), size, bold))
        buf, box = [], None

    for ch in span["chars"]:
        c = ch["c"]
        if c.isspace():
            flush()
            continue
        buf.append(c)
        box = ch["bbox"] if box is None else _union(box, ch["bbox"])
    flush()
    return words


def _extract_lines(doc: pymupdf.Document) -> tuple[list[_Line], list[HiddenSpan], list[PageInfo]]:
    lines: list[_Line] = []
    hidden: list[HiddenSpan] = []
    pages: list[PageInfo] = []
    for pno, page in enumerate(doc):
        rect = page.rect
        pages.append(PageInfo(width=round(rect.width, 2), height=round(rect.height, 2)))
        raw = page.get_text("rawdict", sort=True)
        for bno, block in enumerate(raw["blocks"]):
            if block.get("type", 0) != 0:
                continue
            for line in block["lines"]:
                cur = _Line(page=pno, block_no=bno, bbox=_r(line["bbox"]))
                for span in line["spans"]:
                    span_text = "".join(c["c"] for c in span["chars"])
                    if not span_text.strip():
                        continue
                    reason = _hidden_reason(span, rect)
                    if reason:
                        hidden.append(HiddenSpan(text=span_text.strip(), page=pno, bbox=_r(span["bbox"]), reason=reason))
                        continue
                    if any(ord(c) in ZERO_WIDTH for c in span_text):
                        hidden.append(
                            HiddenSpan(text=span_text.strip(), page=pno, bbox=_r(span["bbox"]), reason="zero_width")
                        )
                    cur.words.extend(_span_words(span, pno))
                if cur.words:
                    cur.bbox = _r(
                        (
                            min(w.bbox[0] for w in cur.words),
                            min(w.bbox[1] for w in cur.words),
                            max(w.bbox[2] for w in cur.words),
                            max(w.bbox[3] for w in cur.words),
                        )
                    )
                    lines.append(cur)
    return lines, _merge_hidden(hidden), pages


def _merge_hidden(spans: list[HiddenSpan]) -> list[HiddenSpan]:
    """Merge adjacent hidden spans on the same line so one injected sentence is one flag."""
    out: list[HiddenSpan] = []
    for s in spans:
        if out:
            p = out[-1]
            line_h = max(p.bbox[3] - p.bbox[1], 1.0)
            same_line = p.page == s.page and abs(p.bbox[1] - s.bbox[1]) < 2 and p.reason == s.reason
            next_line = p.page == s.page and p.reason == s.reason and 0 <= s.bbox[1] - p.bbox[3] < line_h
            same_line = same_line or next_line
            if same_line:
                out[-1] = HiddenSpan(text=f"{p.text} {s.text}", page=p.page, bbox=_union(p.bbox, s.bbox), reason=p.reason)
                continue
        out.append(s)
    return out


def _furniture_key(text: str) -> str:
    return re.sub(r"\d+", "#", text.lower()).strip()


def _remove_furniture(lines: list[_Line], pages: list[PageInfo]) -> tuple[list[_Line], int]:
    """Drop running headers, footers and page numbers (repeat across pages in top/bottom bands)."""
    n_pages = len(pages)

    def in_band(ln: _Line) -> bool:
        h = pages[ln.page].height
        return ln.bbox[3] < 0.08 * h or ln.bbox[1] > 0.92 * h

    counts: Counter[str] = Counter()
    for key in {(ln.page, _furniture_key(ln.text)) for ln in lines if in_band(ln)}:
        counts[key[1]] += 1
    min_repeat = max(2, int(0.5 * n_pages))
    kept, removed = [], 0
    for ln in lines:
        if in_band(ln) and (counts[_furniture_key(ln.text)] >= min_repeat or PAGE_NUM_RE.match(ln.text.strip())):
            removed += 1
            continue
        kept.append(ln)
    return kept, removed


def _clause_number(text: str) -> tuple[str | None, int]:
    m = CLAUSE_RE.match(text)
    if m:
        num = m.group(1)
        # Avoid treating amounts/years ("2026 the bidder...") as clause numbers.
        if len(num) <= 8 and not re.match(r"^\d{4}$", num):
            return num, num.count(".") + 1
    m = SUBCLAUSE_RE.match(text)
    if m:
        return f"({m.group(1)})", 9
    return None, 0


def _is_heading(ln_text: str, size: float, bold: bool, body: float) -> bool:
    words = ln_text.split()
    if not words or len(words) > 14:
        return False
    if ln_text.rstrip().endswith((".", ";", ",")) and not re.match(r"^\d+(\.\d+)*\.?$", words[0]):
        return False
    return size >= body + 1.5 or (bold and size >= body - 0.5)


def _to_words(line_words: list[_Word]) -> list[Word]:
    return [Word(t=w.text, p=w.page, b=w.bbox) for w in line_words]


def _append_line(words: list[Word], ln: _Line) -> None:
    new = _to_words(ln.words)
    # Re-join a word hyphenated across a line break: "conven-" + "tional".
    if words and new and words[-1].t.endswith("-") and len(words[-1].t) > 1 and new[0].t[:1].islower():
        last, first = words[-1], new[0]
        words[-1] = Word(t=last.t[:-1] + first.t, p=last.p, b=last.b, b2=(first.p, first.b))
        new = new[1:]
    words.extend(new)


def parse_pdf(data: bytes, max_pages: int = 500) -> ParsedDocument:
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as e:  # noqa: BLE001 - PyMuPDF raises several error types
        raise PDFParseError(f"Not a readable PDF: {e}") from e
    if doc.needs_pass:
        raise PDFParseError("Encrypted PDFs are not supported")
    if doc.page_count > max_pages:
        raise PDFParseError(f"PDF has {doc.page_count} pages; limit is {max_pages}")

    lines, hidden, pages = _extract_lines(doc)
    if sum(len(ln.words) for ln in lines) < 20:
        raise PDFParseError("No text layer found. Scanned PDFs need OCR, which Redline does not support.")
    lines, furniture = _remove_furniture(lines, pages)

    body = statistics.median([w.size for ln in lines for w in ln.words]) if lines else 10.0

    blocks: list[Block] = []
    section, cur_words, cur_kind, cur_line = "", [], "paragraph", None

    def emit():
        nonlocal cur_words
        if not cur_words:
            return
        text = " ".join(w.t for w in cur_words)
        number, level = _clause_number(text)
        blocks.append(
            Block(
                id=f"b{len(blocks)}",
                kind=cur_kind,
                text=text,
                words=cur_words,
                number=number,
                level=level,
                section=section if cur_kind == "paragraph" else text,
                page=cur_words[0].p,
            )
        )
        cur_words = []

    for ln in lines:
        text = ln.text
        heading = _is_heading(text, ln.size, ln.bold, body)
        starts_item = bool(CLAUSE_RE.match(text) or SUBCLAUSE_RE.match(text) or BULLET_RE.match(text))
        # A heading that wraps onto a second line continues the same heading block.
        heading_cont = (
            heading and cur_kind == "heading" and cur_line is not None and ln.page == cur_line.page
            and ln.block_no == cur_line.block_no and abs(ln.size - cur_line.size) < 0.5 and not starts_item
        )
        new_para = not heading_cont and (cur_line is None or heading or cur_kind == "heading" or starts_item)
        if cur_line is not None and not new_para:
            if ln.page != cur_line.page:
                # Continue a paragraph across a page break only if it clearly runs on.
                prev = cur_words[-1].t if cur_words else ""
                new_para = prev.endswith((".", ":", ";")) or not text[:1].islower()
            else:
                gap = ln.bbox[1] - cur_line.bbox[3]
                height = max(cur_line.bbox[3] - cur_line.bbox[1], 1.0)
                new_para = ln.block_no != cur_line.block_no and gap > 0.6 * height or gap > 1.2 * height
        if new_para:
            emit()
            cur_kind = "heading" if heading else "paragraph"
        _append_line(cur_words, ln)
        if cur_kind == "heading":
            section = " ".join(w.t for w in cur_words)
        cur_line = ln
    emit()

    return ParsedDocument(
        pages=pages, blocks=blocks, hidden=hidden, furniture_removed=furniture, body_font_size=round(body, 2)
    )
