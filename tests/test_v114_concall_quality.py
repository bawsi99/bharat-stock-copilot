"""Bhav v11.4 Step 1 regressions: cover-letter-only BSE filings, exchange cover-page stripping,
and citation footnote markers glued onto dates."""

from __future__ import annotations

import pymupdf

from backend import live_concall_feed as lcf
from backend.rag import _figure_tokens, clean_glued_footnote_markers


def _pdf(pages: list[str]) -> bytes:
    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page()
        page.insert_textbox(pymupdf.Rect(40, 40, 555, 800), text, fontsize=9)
    data = doc.tobytes()
    doc.close()
    return data


MARUTI_COVER_LETTER = (
    "MSIL: COS: NSE&BSE: 2026/11_03\n"
    "2nd November 2026\n"
    "Vice President\n"
    "National Stock Exchange of India Limited\n"
    "Exchange Plaza, Bandra - Kurla Complex\n"
    "Bandra (E), Mumbai - 400 051\n"
    "General Manager\n"
    "Department of Corporate Services\n"
    "BSE Limited\n"
    "Phiroze Jeejeebhoy Towers\n"
    "Dalal Street, Mumbai - 400 001\n"
    "Subject: Transcript of investors' call\n"
    "Dear Sir(s),\n"
    "The transcript of investors' call held on 27th October 2026 on the financial results for the "
    "quarter ended on 30th September 2026, has been uploaded on the Company's website at the below link:\n"
    "https://www.marutisuzuki.com/corporate/investors/company-updates\n"
    "Kindly take the same on record.\n"
    "Thanking You,\n"
    "Yours truly,\n"
    "For Maruti Suzuki India Limited\n"
    "Sanjeev Grover\n"
    "Executive Officer & Company Secretary\n"
)

INFY_PAGES = [
    (
        "TO ALL STOCK EXCHANGES\n"
        "BSE LIMITED\n"
        "NATIONAL STOCK EXCHANGE OF INDIA LIMITED\n"
        "NEW YORK STOCK EXCHANGE\n"
        "October 28, 2026\n"
        "Dear Sir/ Madam,\n"
        "Sub: Transcripts of the press conference and earnings call conducted after the Meeting of "
        "Board of directors on October 23, 2026\n"
        "Please find enclosed the transcripts of the press conference and earnings call conducted after the Board "
        "meeting held on October 23, 2026, for your information and records.\n"
        "This information will also be hosted on the Company's website, at "
        "https://www.infosys.com/investors/reports-filings/quarterly-results/2026-2027/q2.html\n"
        "This is for your information and records.\n"
        "Yours Sincerely,\n"
        "For Infosys Limited\n"
        "A.G.S. Manikantha\n"
        "Company Secretary\n"
        "Membership No: A21918\n"
    ),
    (
        "Infosys Limited\nMedia Conference Call\nOctober 23, 2026\n"
        "CORPORATE PARTICIPANTS:\nSalil Parekh\nChief Executive Officer and Managing Director\n"
        "Jayesh Sanghrajka\nChief Financial Officer\n"
        "JOURNALISTS\nMeghna Sen\nCNBC-TV18\nMansee Dave\nET Now\nChandra Srikanth\nMoneycontrol\n"
    ),
    (
        "Rishi Basu\n"
        "A very good evening, everyone, and thank you for joining Infosys' Second Quarter Financial Results. "
        "My name is Rishi, and I would like to welcome all of you.\n"
        "Salil Parekh\n"
        "Thanks, Rishi. Good evening, and welcome, everyone. Our revenue growth for Q2 was 1.5% YoY and "
        "1.2% sequentially in constant currency terms. AI revenue was a standout at 10.5% of our revenue, "
        "growing at 29% sequentially. Large deals were another standout at $5.2 bn for the quarter.\n"
        "Operating margin was stable at 21%. Free cash flow was strong at $928 mn for the quarter. "
        "Our revenue growth guidance is 1% to 2% YoY in constant currency terms.\n"
    ),
]


def test_cover_letter_only_transcript_detected_maruti_style():
    is_cover, website = lcf.is_cover_letter_only_transcript(_pdf([MARUTI_COVER_LETTER]))
    assert is_cover is True
    assert website and "marutisuzuki.com" in website


def test_full_transcript_with_cover_page_is_not_cover_letter_only():
    is_cover, _ = lcf.is_cover_letter_only_transcript(_pdf(INFY_PAGES))
    assert is_cover is False


def test_exchange_cover_page_and_roster_stripped_infy_style():
    excerpt, page_count = lcf.extract_concall_excerpt_from_pdf(_pdf(INFY_PAGES))
    assert page_count == 3
    flat = " ".join(excerpt.split())
    assert "revenue growth for Q2 was 1.5% YoY" in flat
    for leaked in (
        "TO ALL STOCK EXCHANGES",
        "Please find enclosed",
        "infosys.com",
        "Membership No",
        "Yours Sincerely",
        "CORPORATE PARTICIPANTS",
        "CNBC-TV18",
    ):
        assert leaked not in excerpt, leaked


def test_month_year_labels_are_not_precision_restored():
    figures = [f for f, _, _ in _figure_tokens("HDFCB share rose from 8.3% in Sep'20 to 11.5% in Sep'26.")]
    assert "26" not in figures
    assert "20" not in figures
    assert "11.5" in figures


def test_glued_footnote_markers_are_cleaned():
    raw = (
        "HDFCB's share in system deposits increased from 8.3% in Sep'20 to 11.5% in Sep'26.1, "
        "and HDFCB's share in system CASA deposits increased from 8.3% in Sep'20 to 10.2% in Jun'26.1 p.40."
    )
    cleaned = clean_glued_footnote_markers(raw)
    assert "Sep'26.1" not in cleaned
    assert "Jun'26.1" not in cleaned
    assert "11.5% in Sep'26," in cleaned
    assert "10.2% in Jun'26 p.40." in cleaned
    # Genuine decimals and percentages are untouched.
    assert clean_glued_footnote_markers("Net profit grew 26.1% YoY; NIM 3.16%.") == "Net profit grew 26.1% YoY; NIM 3.16%."
