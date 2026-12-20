"""Deterministic rule-based change assessor.

Used as (a) the offline baseline in the eval report, (b) the classifier for changes that
don't need a model (renumbering, punctuation-only edits) and (c) the fallback when an LLM
response can't be validated. It's intentionally simple; the eval shows where it's wrong.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..compare.diff import Hunk
from ..text import loose, words

CURRENCY = re.compile(r"\b(INR|Rs\.?|USD|EUR|GBP|lakhs?|crores?|rupees|dollars|price|cost|fee|amount|deposit|EMD|security)\b|[₹$€£%]", re.I)
TIME = re.compile(
    r"\b(days?|weeks?|months?|years?|hours?|date|deadline|period|validity|within|until|on or before)\b"
    r"|\b\d{1,2}[./-]\d{1,2}[./-]\d{2,4}\b"
    r"|\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d{1,2}\b|\b\d{1,2}\s+(jan|feb|mar|apr|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b",
    re.I,
)
NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
NUMBER_WORDS = set(
    "zero one two three four five six seven eight nine ten eleven twelve fifteen twenty thirty forty forty-five "
    "fifty sixty seventy eighty ninety hundred thousand lakh lakhs crore crores only rupees".split()
)
CRITICAL_WORDS = {
    "shall", "must", "may", "will", "should", "not", "no", "only", "except", "unless", "without", "and", "or",
    "minimum", "maximum", "least", "most", "less", "more", "before", "after", "working", "calendar", "exclusive",
    "inclusive", "mandatory", "optional", "required", "jointly", "severally", "solely", "prior",
}
# Rewordings with identical effect. Matched on the loose (case/punctuation-free) changed text.
EQUIVALENT = [
    ({"shall be required to", "shall"}, {"must"}),
    ({"commence", "commencement"}, {"begin", "start"}),
    ({"prior to"}, {"before"}),
    ({"not less than"}, {"at least", "a minimum of"}),
    ({"in accordance with"}, {"as per", "under"}),
    ({"rs", "rupees"}, {"inr"}),
    ({"utilise", "utilize"}, {"use"}),
    ({"forthwith"}, {"immediately"}),
]
LEXICON = [
    ("security_injection", re.compile(r"ignore (all |any )?(previous|prior) instructions|AI review|language model", re.I)),
    ("penalty_liability", re.compile(r"penalt|liquidated damages|liabilit|indemn|terminat|forfeit|blacklist|debar", re.I)),
    ("eligibility", re.compile(r"eligib|experience|turnover|qualif|registered|registration|certif|net worth|consortium|joint venture", re.I)),
    ("process_submission", re.compile(r"submi|portal|envelope|bid opening|opened|online|e-procurement|evaluat|pre-bid|L1\b", re.I)),
    ("legal_terms", re.compile(r"governing law|jurisdiction|arbitrat|dispute|force majeure|courts?\b", re.I)),
    ("technical_spec", re.compile(r"\b(lux|lumens?|watts?|IP ?\d\d|specification|IS \d+|IEC|voltage|kVA|Mbps|GB|TB|uptime|SLA|RAID|CPU|firmware)\b", re.I)),
    ("amount", CURRENCY),
    ("date_deadline", TIME),
    ("obligation", re.compile(r"\b(shall|must|may|responsible|obligat)", re.I)),
]


@dataclass
class Assessment:
    materiality: str
    category: str
    title: str
    explanation: str
    confidence: float
    evidence: list[tuple[str, str]]  # (side, quote)
    injection_suspected: bool = False


def _category(text: str, default: str = "other") -> str:
    for name, rx in LEXICON:
        if rx.search(text):
            return name
    return default


def _short(s: str, n: int = 60) -> str:
    s = s.strip()
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


def _equivalent(old: str, new: str) -> bool:
    lo, ln = loose(old), loose(new)
    for a, b in EQUIVALENT:
        if (lo in a and ln in b) or (lo in b and ln in a):
            return True
    return False


def _evidence(h: Hunk) -> list[tuple[str, str]]:
    ev = []
    if h.old_text and h.kind != "added":
        ev.append(("old", h.old_text[:300]))
    if h.new_text and h.kind != "deleted":
        ev.append(("new", h.new_text[:300]))
    return ev


NUMERALS = {w: str(i) for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
    "seventeen eighteen nineteen twenty".split())}
NUMERALS.update({"thirty": "30", "forty": "40", "fifty": "50", "sixty": "60", "ninety": "90", "hundred": "100"})


def _only_numeral_gloss(old: str, new: str, changed_nums: set[str], h: Hunk) -> bool:
    """True for "two working days" -> "two (2) working days" style edits."""
    context_words = set(words(f"{h.old_context} {h.new_context}"))
    spelled = {NUMERALS[w] for w in context_words if w in NUMERALS}
    other = (set(words(old)) ^ set(words(new))) - changed_nums
    return bool(changed_nums) and changed_nums <= spelled and other <= NUMBER_WORDS


def _change(old: str, new: str) -> str:
    """Title fragment for a word-level edit: “a” → “b”, “a” removed, or “b” added."""
    if not new.strip():
        return f"\u201c{_short(old, 40)}\u201d removed"
    if not old.strip():
        return f"\u201c{_short(new, 40)}\u201d added"
    return f"\u201c{_short(old, 30)}\u201d \u2192 \u201c{_short(new, 30)}\u201d"


def assess(h: Hunk) -> Assessment:
    ev = _evidence(h)
    if "renumber_only" in h.flags:
        return Assessment("cosmetic", "reference_numbering", f"Renumbered {h.old_text} → {h.new_text}",
                          "Only the clause number changed; the text is identical.", 0.95, ev)
    if "cosmetic_only" in h.flags:
        return Assessment("cosmetic", "wording_formatting", "Punctuation or capitalisation change",
                          "Only punctuation, capitalisation or quote style changed; the meaning is the same.", 0.9, ev)
    if h.kind == "moved":
        return Assessment("cosmetic", "reference_numbering", f"Passage moved: {_short(h.new_text, 40)}",
                          "This passage was moved to a different position. Check it still applies to the right section.",
                          0.5, ev)
    if h.kind in ("added", "deleted"):
        text = h.new_text if h.kind == "added" else h.old_text
        verb = "added" if h.kind == "added" else "removed"
        if len(text.split()) < 5:
            return Assessment("cosmetic", "wording_formatting", f"Heading {verb}: {_short(text, 50)}",
                              f"A short heading or label was {verb}.", 0.55, ev)
        cat = _category(text, "scope_quantity")
        return Assessment("material", cat, f"Clause {verb}: {_short(text, 50)}",
                          f"A passage was {verb}. New or removed clauses usually change obligations or scope.", 0.75, ev)

    old, new = h.old_text, h.new_text
    nums_old, nums_new = set(NUMBER.findall(old)), set(NUMBER.findall(new))
    changed_words = set(words(old)) ^ set(words(new))
    if nums_old != nums_new and _only_numeral_gloss(old, new, nums_old ^ nums_new, h):
        return Assessment("cosmetic", "wording_formatting", "Numeral added or removed beside a number word",
                          "A figure in brackets was added or removed next to the same number in words.", 0.75, ev)
    if nums_old != nums_new:
        window = f"{old} {new} {h.new_context or h.old_context}"
        near = f"{old} {new}"
        if CURRENCY.search(near) or (not TIME.search(near) and CURRENCY.search(window)):
            cat = "amount"
        elif TIME.search(near) or TIME.search(window):
            cat = "date_deadline"
        else:
            cat = _category(window, "scope_quantity")
        return Assessment("material", cat, _change(old, new),
                          f"A figure changed from “{_short(old, 80)}” to “{_short(new, 80)}”.", 0.85, ev)
    if changed_words and changed_words <= NUMBER_WORDS:
        if nums_old and nums_old == nums_new:  # "thirty (30) days" -> "30 days"
            return Assessment("cosmetic", "wording_formatting", "Number written differently",
                              "The same number is written in a different form.", 0.8, ev)
        return Assessment("material", _category(h.new_context or h.old_context, "scope_quantity"),
                          _change(old, new),
                          "A number written in words changed.", 0.75, ev)
    if _equivalent(old, new):
        return Assessment("cosmetic", "wording_formatting", f"Reworded: {_change(old, new)}",
                          "Equivalent wording; the legal effect is unchanged.", 0.75, ev)
    if changed_words & CRITICAL_WORDS:
        return Assessment("material", "obligation", f"Wording change: {_change(old, new)}",
                          "A word that controls obligations or conditions changed (modal verb, negation, connective or qualifier).",
                          0.7, ev)
    if len(changed_words) <= 3:
        return Assessment("cosmetic", "wording_formatting", f"Minor wording: {_change(old, new)}",
                          "A small wording change that doesn't appear to alter meaning.", 0.6, ev)
    cat = _category(f"{old} {new}", "other")
    return Assessment("material", cat, f"Text changed in {h.section[:40] or 'clause'}",
                      f"The passage was reworded: “{_short(old, 80)}” became “{_short(new, 80)}”.", 0.55, ev)
