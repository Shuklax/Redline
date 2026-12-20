"""Section/paragraph alignment between two document versions.

1. Score every (old, new) block pair: embedding cosine + fuzzy text ratio, with a bonus
   for matching clause numbers and a penalty for heading/paragraph mismatches.
2. Monotonic global alignment (Needleman-Wunsch style DP) picks the best in-order matching,
   so a clause that stays in place is matched even if its wording changed.
3. Blocks left over on both sides are paired greedily as *moved* when they are similar
   enough; the rest are *added* or *deleted*.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import numpy as np
from rapidfuzz import fuzz

from ..embeddings import Embedder
from ..parsing.models import ParsedDocument
from ..text import loose, norm_text

PairKind = Literal["equal", "modified", "added", "deleted", "moved"]

MATCH_THRESHOLD = 0.45
MOVE_THRESHOLD = 0.62


@dataclass
class BlockPair:
    kind: PairKind
    old: int | None  # index into old.blocks
    new: int | None  # index into new.blocks
    score: float = 0.0
    text_changed: bool = False


def _similarity(old: ParsedDocument, new: ParsedDocument, embedder: Embedder) -> np.ndarray:
    a = embedder.embed([b.text for b in old.blocks])
    b = embedder.embed([b.text for b in new.blocks])
    sim = a @ b.T  # cosine (rows are L2-normalised)
    n, m = sim.shape
    for i, bo in enumerate(old.blocks):
        lo = loose(bo.text)
        for j in np.nonzero(sim[i] > 0.25)[0]:
            bn = new.blocks[j]
            ratio = fuzz.ratio(lo, loose(bn.text)) / 100.0
            s = 0.5 * sim[i, j] + 0.5 * ratio
            if bo.number and bo.number == bn.number:
                s += 0.12
            if bo.kind != bn.kind:
                s -= 0.25
            sim[i, j] = s
        sim[i, sim[i] <= 0.25] = 0.0
    return np.clip(sim, 0.0, 1.2)


def _dp_align(sim: np.ndarray) -> list[tuple[int, int]]:
    """Max-weight monotonic matching where only pairs above threshold may match."""
    n, m = sim.shape
    gain = np.where(sim >= MATCH_THRESHOLD, sim - MATCH_THRESHOLD + 1e-3, -1.0).tolist()
    # Plain lists: element access is ~10x faster than numpy scalars in a Python loop.
    score = [[0.0] * (m + 1) for _ in range(n + 1)]
    back = [[2] * (m + 1) for _ in range(n + 1)]  # 0 diag, 1 up (skip old), 2 left (skip new)
    for i in range(1, n + 1):
        back[i][0] = 1
        row_gain = gain[i - 1]
        prev = score[i - 1]
        cur = score[i]
        brow = back[i]
        for j in range(1, m + 1):
            best, arg = prev[j], 1
            if cur[j - 1] > best:
                best, arg = cur[j - 1], 2
            g = row_gain[j - 1]
            if g > 0 and prev[j - 1] + g > best:
                best, arg = prev[j - 1] + g, 0
            cur[j] = best
            brow[j] = arg
    i, j, pairs = n, m, []
    while i > 0 and j > 0:
        a = back[i][j]
        if a == 0:
            pairs.append((i - 1, j - 1))
            i, j = i - 1, j - 1
        elif a == 1:
            i -= 1
        else:
            j -= 1
    return pairs[::-1]


def align(old: ParsedDocument, new: ParsedDocument, embedder: Embedder) -> list[BlockPair]:
    if not old.blocks or not new.blocks:
        return [BlockPair("deleted", i, None) for i in range(len(old.blocks))] + [
            BlockPair("added", None, j) for j in range(len(new.blocks))
        ]
    sim = _similarity(old, new, embedder)
    matched = _dp_align(sim)
    used_old = {i for i, _ in matched}
    used_new = {j for _, j in matched}

    pairs: dict[int, BlockPair] = {}  # keyed by new index for ordering
    for i, j in matched:
        same = norm_text(old.blocks[i].text) == norm_text(new.blocks[j].text)
        pairs[j] = BlockPair("equal" if same else "modified", i, j, float(sim[i, j]), not same)

    # Moved blocks: leftovers that still look alike.
    free_old = [i for i in range(len(old.blocks)) if i not in used_old]
    free_new = [j for j in range(len(new.blocks)) if j not in used_new]
    candidates = sorted(
        ((float(sim[i, j]), i, j) for i in free_old for j in free_new if sim[i, j] >= MOVE_THRESHOLD),
        reverse=True,
    )
    moved_old, moved_new = set(), set()
    for s, i, j in candidates:
        if i in moved_old or j in moved_new:
            continue
        # A heading that was renamed in place is "modified", not moved; keep moves for real relocations.
        same = norm_text(old.blocks[i].text) == norm_text(new.blocks[j].text)
        pairs[j] = BlockPair("moved", i, j, s, not same)
        moved_old.add(i)
        moved_new.add(j)

    for j in free_new:
        if j not in moved_new:
            pairs[j] = BlockPair("added", None, j)

    # Merge deletions back into new-document order: place each after the pair holding the
    # nearest preceding old block.
    ordered = [pairs[j] for j in sorted(pairs)]
    deleted = [i for i in free_old if i not in moved_old]
    result: list[BlockPair] = []
    pending = sorted(deleted)
    for p in ordered:
        while pending and p.old is not None and p.kind != "moved" and pending[0] < p.old:
            result.append(BlockPair("deleted", pending.pop(0), None))
        result.append(p)
    result.extend(BlockPair("deleted", i, None) for i in pending)
    return result
