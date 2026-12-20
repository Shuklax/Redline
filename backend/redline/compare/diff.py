"""Word-level diff of aligned block pairs into *hunks* with exact highlight boxes.

Hunks are the unit of analysis: deterministic, precisely located candidate changes. The
LLM never invents a location; it only classifies and explains hunks by id. That's the
foundation of the "every claim links to a highlighted passage" guarantee.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Literal

from ..parsing.models import BBox, Block, ParsedDocument, Word
from ..text import loose, norm_token
from .align import BlockPair

HunkKind = Literal["modified", "added", "deleted", "moved"]
MERGE_GAP = 2  # merge edits separated by <= this many unchanged tokens
REWRITE_RATIO = 0.65  # if more than this share of tokens changed, treat the block as rewritten

_NUM_ONLY = re.compile(r"^\(?[0-9ivxIVX]+(\.[0-9]+)*[.)]?$")


@dataclass
class Highlight:
    page: int
    rect: BBox

    def as_dict(self) -> dict:
        return {"page": self.page, "x0": self.rect[0], "y0": self.rect[1], "x1": self.rect[2], "y1": self.rect[3]}


@dataclass
class Hunk:
    id: str
    kind: HunkKind
    section: str
    old_block: str | None = None
    new_block: str | None = None
    old_range: tuple[int, int] | None = None  # word indices [start, end) in the old block
    new_range: tuple[int, int] | None = None
    old_text: str = ""  # the changed words only
    new_text: str = ""
    old_context: str = ""  # full passage text (what quotes are validated against)
    new_context: str = ""
    old_highlights: list[Highlight] = field(default_factory=list)
    new_highlights: list[Highlight] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)  # e.g. "renumber_only", "cosmetic_only", "rewrite"

    @property
    def is_trivially_cosmetic(self) -> bool:
        return "renumber_only" in self.flags or "cosmetic_only" in self.flags


def words_to_highlights(words: list[Word]) -> list[Highlight]:
    """Merge word boxes on the same visual line into one rectangle per line."""
    out: list[Highlight] = []
    for w in words:
        parts = [(w.p, w.b)] + ([w.b2] if w.b2 else [])
        for page, b in parts:
            if out:
                last = out[-1]
                lr = last.rect
                same_line = last.page == page and abs(lr[1] - b[1]) < 0.6 * (b[3] - b[1]) and b[0] >= lr[0] - 1
                if same_line:
                    last.rect = (min(lr[0], b[0]), min(lr[1], b[1]), max(lr[2], b[2]), max(lr[3], b[3]))
                    continue
            out.append(Highlight(page, tuple(b)))
    return out


def _caret(block: Block, index: int) -> list[Highlight]:
    """Zero-width insertion marker on the side where nothing was removed."""
    if not block.words:
        return []
    if index >= len(block.words):
        w = block.words[-1]
        x = w.b[2]
    else:
        w = block.words[index]
        x = w.b[0]
    return [Highlight(w.p, (x - 1.0, w.b[1], x + 1.0, w.b[3]))]


def _text(words: list[Word]) -> str:
    return " ".join(w.t for w in words)


def _flags(old_text: str, new_text: str) -> list[str]:
    flags = []
    if old_text and new_text and _NUM_ONLY.match(old_text) and _NUM_ONLY.match(new_text):
        flags.append("renumber_only")
    elif loose(old_text) == loose(new_text):
        flags.append("cosmetic_only")  # only case/punctuation/quote/dash differences
    return flags


class _Counter:
    def __init__(self):
        self.n = 0

    def next(self) -> str:
        self.n += 1
        return f"h{self.n}"


def _whole_block_hunk(ids: _Counter, kind: HunkKind, old: Block | None, new: Block | None) -> Hunk:
    h = Hunk(id=ids.next(), kind=kind, section=(new or old).section)
    if old:
        h.old_block, h.old_range = old.id, (0, len(old.words))
        h.old_text = h.old_context = old.text
        h.old_highlights = words_to_highlights(old.words)
    if new:
        h.new_block, h.new_range = new.id, (0, len(new.words))
        h.new_text = h.new_context = new.text
        h.new_highlights = words_to_highlights(new.words)
    if kind == "moved" and old and new:
        h.old_text, h.new_text = old.text, new.text
    return h


def diff_blocks(ids: _Counter, old: Block, new: Block) -> list[Hunk]:
    a = [norm_token(w.t) for w in old.words]
    b = [norm_token(w.t) for w in new.words]
    sm = SequenceMatcher(None, a, b, autojunk=False)
    ops = [op for op in sm.get_opcodes() if op[0] != "equal"]
    if not ops:
        return []
    changed = sum(max(i2 - i1, j2 - j1) for _, i1, i2, j1, j2 in ops)
    if changed / max(len(a), len(b), 1) > REWRITE_RATIO and min(len(a), len(b)) > 6:
        h = _whole_block_hunk(ids, "modified", old, new)
        h.flags.append("rewrite")
        return [h]

    # Merge nearby edits so "30 days ... 45 days" style edits read as one change.
    groups: list[list[int]] = []
    for _, i1, i2, j1, j2 in ops:
        if groups and i1 - groups[-1][1] <= MERGE_GAP and j1 - groups[-1][3] <= MERGE_GAP:
            groups[-1][1], groups[-1][3] = i2, j2
        else:
            groups.append([i1, i2, j1, j2])

    hunks = []
    for i1, i2, j1, j2 in groups:
        ow, nw = old.words[i1:i2], new.words[j1:j2]
        h = Hunk(
            id=ids.next(),
            kind="modified",
            section=new.section or old.section,
            old_block=old.id,
            new_block=new.id,
            old_range=(i1, i2),
            new_range=(j1, j2),
            old_text=_text(ow),
            new_text=_text(nw),
            old_context=old.text,
            new_context=new.text,
            old_highlights=words_to_highlights(ow) if ow else _caret(old, i1),
            new_highlights=words_to_highlights(nw) if nw else _caret(new, j1),
        )
        h.flags = _flags(h.old_text, h.new_text)
        # Renumbering only counts when the edit *is* the leading clause number.
        if "renumber_only" in h.flags and not (i1 == 0 and j1 == 0 and old.number and new.number):
            h.flags.remove("renumber_only")
        hunks.append(h)
    return hunks


def build_hunks(old: ParsedDocument, new: ParsedDocument, pairs: list[BlockPair]) -> list[Hunk]:
    ids = _Counter()
    hunks: list[Hunk] = []
    for p in pairs:
        ob = old.blocks[p.old] if p.old is not None else None
        nb = new.blocks[p.new] if p.new is not None else None
        if p.kind == "equal":
            continue
        if p.kind == "modified":
            hunks.extend(diff_blocks(ids, ob, nb))
        elif p.kind == "added":
            hunks.append(_whole_block_hunk(ids, "added", None, nb))
        elif p.kind == "deleted":
            hunks.append(_whole_block_hunk(ids, "deleted", ob, None))
        elif p.kind == "moved":
            h = _whole_block_hunk(ids, "moved", ob, nb)
            if p.text_changed:
                h.flags.append("moved_and_modified")
            hunks.append(h)
    return hunks
