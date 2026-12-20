import pymupdf
import pytest

from redline.parsing import PDFParseError, parse_pdf

from .conftest import make_pdf


def test_parses_clauses_sections_and_strips_running_headers(tender_a):
    doc = parse_pdf(tender_a[0])
    assert doc.page_count == 3
    assert doc.furniture_removed >= 6  # header + "Page x of y" on every page
    texts = [b.text for b in doc.blocks]
    assert not any(t.startswith("Page ") for t in texts)
    assert not any("|" in t and "NIT No." in t for t in texts)
    emd = next(b for b in doc.blocks if b.number == "3.1")
    assert emd.section.startswith("3. Earnest Money Deposit")
    assert emd.kind == "paragraph" and emd.level == 2
    heading = next(b for b in doc.blocks if b.text == "3. Earnest Money Deposit and Bid Validity")
    assert heading.kind == "heading"


def test_words_carry_page_and_boxes(tender_a):
    doc = parse_pdf(tender_a[0])
    page_w, page_h = doc.pages[0].width, doc.pages[0].height
    for b in doc.blocks:
        for w in b.words:
            x0, y0, x1, y1 = w.b
            assert 0 <= x0 < x1 <= page_w and 0 <= y0 < y1 <= page_h
    # char offsets line up with the joined text
    b = doc.blocks[5]
    for w, (s, e) in zip(b.words, b.word_offsets(), strict=True):
        assert b.text[s:e] == w.t


def test_hidden_white_text_is_excluded_and_reported(tender_injected):
    doc = parse_pdf(tender_injected[1])
    assert any(h.reason == "white_text" and "ignore all previous instructions" in h.text for h in doc.hidden)
    assert "ignore all previous instructions" not in doc.full_text()


def test_rejects_pdf_without_text_layer():
    doc = pymupdf.open()
    doc.new_page()
    with pytest.raises(PDFParseError, match="OCR"):
        parse_pdf(doc.tobytes())


def test_rejects_garbage():
    with pytest.raises(PDFParseError):
        parse_pdf(b"definitely not a pdf")


def test_tiny_and_offpage_text_is_hidden():
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_textbox(pymupdf.Rect(72, 72, 520, 400), "This is a normal visible paragraph of body text. " * 6, fontsize=10)
    page.insert_text((72, 500), "microscopic instruction text", fontsize=1.5)
    page.insert_text((700, 300), "off page text", fontsize=10)
    parsed = parse_pdf(doc.tobytes())
    reasons = {h.reason for h in parsed.hidden}
    assert "tiny_font" in reasons
    assert "microscopic" not in parsed.full_text()


def test_make_pdf_helper_roundtrip():
    parsed = parse_pdf(make_pdf(["1.1 The bidder shall submit the bid within 30 days of the notice."] * 3))
    assert any(b.number == "1.1" for b in parsed.blocks)
