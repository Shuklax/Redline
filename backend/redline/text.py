"""Text normalisation shared by the differ, the citation validator and the evals."""

from __future__ import annotations

import re
import unicodedata

_TRANSLATE = str.maketrans(
    {
        "‘": "'",
        "’": "'",
        "“": '"',
        "”": '"',
        "–": "-",
        "—": "-",
        "−": "-",
        " ": " ",
        "₹": "INR ",
    }
)
_WS = re.compile(r"\s+")
_WORD = re.compile(r"[A-Za-z0-9]+(?:[.,'][A-Za-z0-9]+)*")


def norm_token(t: str) -> str:
    """Token identity used by the differ (case and punctuation preserved)."""
    return unicodedata.normalize("NFKC", t).translate(_TRANSLATE)


def norm_text(s: str) -> str:
    """Whitespace/quote/dash-insensitive form used to verify quotes."""
    return _WS.sub(" ", unicodedata.normalize("NFKC", s).translate(_TRANSLATE)).strip()


def loose(s: str) -> str:
    """Case- and punctuation-insensitive form ("cosmetic equality")."""
    return " ".join(_WORD.findall(norm_text(s).lower()))


def words(s: str) -> list[str]:
    return _WORD.findall(norm_text(s).lower())


def find_span(haystack: str, needle: str) -> tuple[int, int] | None:
    """Find `needle` in `haystack` tolerating whitespace/quote/case differences.

    Returns char offsets in the *original* haystack, or None. Used to ground every
    quote the LLM returns against the actual passage text.
    """
    if not needle.strip():
        return None
    idx = haystack.find(needle)
    if idx >= 0:
        return idx, idx + len(needle)
    # Build a normalised haystack with an index map back to original offsets.
    norm_chars, index = [], []
    prev_space = True
    for i, ch in enumerate(haystack):
        c = unicodedata.normalize("NFKC", ch).translate(_TRANSLATE)
        for cc in c:
            if cc.isspace():
                if prev_space:
                    continue
                cc, prev_space = " ", True
            else:
                prev_space = False
            norm_chars.append(cc.lower())
            index.append(i)
    nh = "".join(norm_chars)
    nn = norm_text(needle).lower()
    j = nh.find(nn)
    if j < 0:
        return None
    return index[j], index[j + len(nn) - 1] + 1
