from redline.compare import align, build_hunks
from redline.compare.diff import _Counter, diff_blocks
from redline.embeddings import HashingEmbedder
from redline.parsing import parse_pdf
from redline.parsing.models import Block, PageInfo, ParsedDocument, Word


def _block(bid: str, text: str, number: str | None = None, y: float = 100) -> Block:
    words, x = [], 72.0
    for t in text.split():
        w = 5.0 * len(t)
        words.append(Word(t=t, p=0, b=(x, y, x + w, y + 10)))
        x += w + 3
    return Block(id=bid, kind="paragraph", text=text, words=words, number=number, level=2, section="1. General")


def _doc(texts: list[str]) -> ParsedDocument:
    blocks = [_block(f"b{i}", t, t.split()[0] if t[0].isdigit() else None, 100 + 20 * i) for i, t in enumerate(texts)]
    return ParsedDocument(pages=[PageInfo(width=595, height=842)], blocks=blocks)


BASE = [
    "1.1 The bidder shall submit an earnest money deposit of Rs. 2,00,000 with the bid.",
    "1.2 Bids shall remain valid for 90 days from the last date of submission.",
    "1.3 The contractor shall complete the work within nine months of the work order.",
    "1.4 Disputes shall be settled by arbitration under the Arbitration and Conciliation Act.",
]


def test_modified_added_deleted():
    new = [BASE[0].replace("2,00,000", "5,00,000"), BASE[1], BASE[3], "1.5 The bidder must be registered on the GeM portal before submission."]
    old, nw = _doc(BASE), _doc(new)
    pairs = align(old, nw, HashingEmbedder())
    kinds = sorted(p.kind for p in pairs)
    assert kinds == ["added", "deleted", "equal", "equal", "modified"]
    hunks = build_hunks(old, nw, pairs)
    mod = next(h for h in hunks if h.kind == "modified")
    assert (mod.old_text, mod.new_text) == ("2,00,000", "5,00,000")
    assert mod.old_highlights and mod.new_highlights


def test_moved_block_detected():
    new = [BASE[1], BASE[2], BASE[3], BASE[0]]
    pairs = align(_doc(BASE), _doc(new), HashingEmbedder())
    assert any(p.kind == "moved" for p in pairs)


def test_nearby_edits_merge_into_one_hunk():
    a = _block("b0", "Payment is due within 30 or 60 days of the invoice and the fee is Rs. 500 per day")
    b = _block("b0", "Payment is due within 45 or 90 days of the invoice and the fee is Rs. 900 per day")
    hunks = diff_blocks(_Counter(), a, b)
    # "30 or 60" is one edit (gap of one token); the fee, far away, is a separate finding.
    assert [h.old_text for h in hunks] == ["30 or 60", "500"]


def test_renumber_only_flag_requires_leading_clause_number():
    a = _block("b0", "4.3 The contractor shall maintain spares.", number="4.3")
    b = _block("b0", "4.4 The contractor shall maintain spares.", number="4.4")
    assert diff_blocks(_Counter(), a, b)[0].flags == ["renumber_only"]
    c = _block("b1", "Bids are valid for 90 days.")
    d = _block("b1", "Bids are valid for 120 days.")
    assert "renumber_only" not in diff_blocks(_Counter(), c, d)[0].flags


def test_punctuation_only_change_is_flagged_cosmetic():
    a = _block("b0", "resolved by mutual discussion; failing which arbitration applies")
    b = _block("b0", "resolved by mutual discussion, failing which arbitration applies")
    assert diff_blocks(_Counter(), a, b)[0].flags == ["cosmetic_only"]


def test_real_documents_align_without_noise(tender_a):
    old, new = parse_pdf(tender_a[0]), parse_pdf(tender_a[1])
    pairs = align(old, new, HashingEmbedder())
    hunks = build_hunks(old, new, pairs)
    assert {p.kind for p in pairs} <= {"equal", "modified", "added", "deleted"}
    assert 20 <= len(hunks) <= 26  # 22 labelled edits; a couple split into two hunks


def test_heuristic_titles_for_pure_deletions_and_insertions():
    from redline.analysis.heuristic import _change

    assert _change("working", "") == "“working” removed"
    assert _change("", "not") == "“not” added"
    assert _change("may", "shall") == "“may” → “shall”"
