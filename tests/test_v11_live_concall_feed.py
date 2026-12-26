"""Tests for Bhav v11.1 Live Any-Stock NSE/BSE Concall Feed & Translator."""

from __future__ import annotations

import datetime
from types import SimpleNamespace
from unittest.mock import patch

import pymupdf
import pytest
from fastapi.testclient import TestClient

from backend import live_concall_feed as lcf
from backend.main import app


def _make_sample_concall_pdf_bytes() -> bytes:
    """Build a realistic 3-page concall PDF: p1 cover letter, p2 title page, p3 spoken commentary."""
    doc = pymupdf.open()

    # Page 1: BSE Regulation 30 cover letter (should be skipped)
    p1 = doc.new_page()
    p1.insert_textbox(
        pymupdf.Rect(50, 50, 540, 750),
        "ETERNAL LIMITED (Formerly known as Zomato Limited)\n"
        "Registered Address: Ground Floor 12A, 94 Meghdoot, New Delhi\n"
        "Department of Corporate Services\n"
        "BSE Limited, Phiroze Jeejeebhoy Towers\n"
        "Listing Department, National Stock Exchange of India\n"
        "Sub: Intimation pursuant to Regulation 30 of SEBI LODR\n"
        "Dear Sir/Madam,\n"
        "Please find enclosed the transcript of the Q2 FY27 earnings call.\n"
        "Yours faithfully,\n"
        "Company Secretary and Compliance Officer\n",
    )

    # Page 2: Short title page (should be skipped)
    p2 = doc.new_page()
    p2.insert_textbox(
        pymupdf.Rect(50, 50, 540, 750),
        "Page 1 of 15\n"
        "Eternal Limited\n"
        "Q2FY27 Earnings Conference Call Transcript\n"
        "October 21, 2026\n"
        "Management representatives:\n"
        "1. Chief Executive Officer\n"
        "2. Chief Financial Officer\n",
    )

    # Page 3: Substantive management opening remarks (should be extracted)
    p3 = doc.new_page()
    p3.insert_textbox(
        pymupdf.Rect(50, 50, 540, 750),
        "Page 2 of 15\n"
        "Moderator: Ladies and gentlemen, welcome to Eternal Limited Q2 FY27 earnings call.\n"
        "CEO: Thank you everyone for joining. Our quick commerce business Blinkit delivered "
        "strong GOV growth of 68% YoY in Q2 FY27 while expanding contribution margin by 90 bps.\n"
        "Food delivery adjusted EBITDA margin reached 4.2% of GOV, up from 3.5% last year.\n"
        "CFO: Consolidated revenue grew 54% YoY to Rs. 7,820 crore and cash balance stood at "
        "Rs. 18,400 crore at the end of September 2026. We remain disciplined on dark store payback.\n",
    )

    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


@pytest.fixture(autouse=True)
def _reset_cache():
    lcf.clear_live_concall_cache()
    yield
    lcf.clear_live_concall_cache()


def test_symbol_normalization_and_zomato_alias():
    assert lcf.normalize_concall_symbol("zomato") == ("ZOMATO", "ETERNAL")
    assert lcf.normalize_concall_symbol("ZOMATO.NS") == ("ZOMATO", "ETERNAL")
    assert lcf.normalize_concall_symbol("tcs.bo") == ("TCS", "TCS")
    assert lcf.normalize_concall_symbol("M&M") == ("M&M", "M&M")

    for bad in ["", "   ", "TCS;DROP", "../etc", "BAD SYMBOL", "A" * 25]:
        with pytest.raises(ValueError):
            lcf.normalize_concall_symbol(bad)


def test_pdf_excerpt_skips_cover_and_title_pages():
    pdf_bytes = _make_sample_concall_pdf_bytes()
    excerpt, page_count = lcf.extract_concall_excerpt_from_pdf(pdf_bytes)
    assert page_count == 3
    assert "Department of Corporate Services" not in excerpt
    assert "Yours faithfully" not in excerpt
    assert "Management representatives" not in excerpt
    flat = " ".join(excerpt.split())
    assert "Blinkit delivered strong GOV growth of 68% YoY" in flat
    assert "Rs. 7,820 crore" in flat


def test_bse_attachlive_404_falls_back_to_attachhis_and_uses_6_month_window():
    pdf_bytes = _make_sample_concall_pdf_bytes()
    seen_calls: list[tuple[str, dict | None]] = []

    def fake_http_get(url, *, params=None, headers=None, impersonate="chrome", timeout=18.0):
        seen_calls.append((url, params))
        if "AnnSubCategoryGetData" in url:
            # Verify rolling window is <= 185 days (never 18 months)
            d1 = datetime.datetime.strptime(params["strPrevDate"], "%Y%m%d").date()
            d2 = datetime.datetime.strptime(params["strToDate"], "%Y%m%d").date()
            assert 170 <= (d2 - d1).days <= 185
            assert headers.get("Referer") == "https://www.bseindia.com/"
            return SimpleNamespace(
                status_code=200,
                json=lambda: {
                    "Table": [
                        {
                            "SLONGNAME": "Eternal Ltd",
                            "SUBCATNAME": "Earnings Call Transcript",
                            "NEWSSUB": "Announcement under Regulation 30 (LODR)-Earnings Call Transcript",
                            "NEWS_DT": "2026-10-27T16:52:01.373",
                            "ATTACHMENTNAME": "test-transcript.pdf",
                        },
                        {
                            "SLONGNAME": "Eternal Ltd",
                            "SUBCATNAME": "Financial Results",
                            "NEWSSUB": "Results For The Quarter Ended September 30, 2026",
                            "NEWS_DT": "2026-10-21T15:31:19.92",
                            "ATTACHMENTNAME": "test-results.pdf",
                        },
                    ]
                },
            )
        if "AttachLive/test-transcript.pdf" in url:
            return SimpleNamespace(status_code=404, content=b"Not found")
        if "AttachHis/test-transcript.pdf" in url:
            return SimpleNamespace(status_code=200, content=pdf_bytes)
        return SimpleNamespace(status_code=404, content=b"")

    with patch.object(lcf, "_http_get", side_effect=fake_http_get):
        res = lcf._fetch_live_concall_sync("ZOMATO")
        assert res["live"] is True
        assert res["symbol"] == "ZOMATO"
        assert res["resolved_symbol"] == "ETERNAL"
        assert res["bse_code"] == "543320"
        assert res["source"] == "BSE India"
        assert res["pdf_url"].endswith("AttachHis/test-transcript.pdf")
        assert res["announced_date"] == "27 Oct 2026, 16:52 IST"
        assert res["latest_results_pdf_url"].endswith("AttachLive/test-results.pdf")
        assert res["latest_results_date"] == "21 Oct 2026, 15:31 IST"
        assert res["page_count"] == 3
        assert "Blinkit delivered" in res["excerpt"]
        assert res["cached"] is False

        # Second call hits 15-minute in-memory cache (no new HTTP calls)
        call_count_before = len(seen_calls)
        res2 = lcf._fetch_live_concall_sync("ETERNAL")
        assert res2["live"] is True
        assert res2["cached"] is True
        assert len(seen_calls) == call_count_before


def test_screener_fallback_when_bse_returns_403():
    pdf_bytes = _make_sample_concall_pdf_bytes()
    screener_html = """
    <html><body>
      <h1>Tata Consultancy Services Ltd</h1>
      <h3>Concalls</h3>
      <div class="show-more-box"><ul class="list-links">
        <li>
          <div>Dec 2026</div>
          <div class="button-chip">Transcript</div>
          <a href="https://www.bseindia.com/stockinfo/AnnPdfOpen.aspx?Pname=ppt.pdf">PPT</a>
        </li>
        <li>
          <div>Oct 2026</div>
          <a class="button-chip" href="https://example.com/tcs-q2-transcript.pdf">Transcript</a>
        </li>
      </ul></div>
    </body></html>
    """

    def fake_http_get(url, *, params=None, headers=None, impersonate="chrome", timeout=18.0):
        if "bseindia.com" in url:
            return SimpleNamespace(status_code=403, text="Forbidden", content=b"")
        if "screener.in/company/TCS/" in url:
            return SimpleNamespace(status_code=200, text=screener_html, content=screener_html.encode())
        if url == "https://example.com/tcs-q2-transcript.pdf":
            return SimpleNamespace(status_code=200, content=pdf_bytes)
        return SimpleNamespace(status_code=404, text="", content=b"")

    with patch.object(lcf, "_http_get", side_effect=fake_http_get):
        res = lcf._fetch_live_concall_sync("TCS")
        assert res["live"] is True
        assert res["source"] == "Screener.in"
        assert res["announced_date"] == "Oct 2026"
        assert res["pdf_url"] == "https://example.com/tcs-q2-transcript.pdf"
        assert "Consolidated revenue grew 54% YoY" in res["excerpt"]


def test_upstream_failure_returns_clean_live_false_never_fabricates():
    def fake_http_get(url, *, params=None, headers=None, impersonate="chrome", timeout=18.0):
        return SimpleNamespace(status_code=503, text="", content=b"")

    with patch.object(lcf, "_http_get", side_effect=fake_http_get):
        res = lcf._fetch_live_concall_sync("TCS")
        assert res["live"] is False
        assert res["excerpt"] == ""
        assert res["pdf_url"] is None
        assert "No live earnings call transcript PDF found" in res["note"]


def test_api_endpoints_validation_and_translate_flow():
    client = TestClient(app)

    # 400 guard for invalid tickers
    r_bad_get = client.get("/api/concall/live/BAD%20TICKER!")
    assert r_bad_get.status_code == 400

    r_bad_post = client.post("/api/concall/live/BAD%20TICKER!/translate", json={"target_language": "hi-IN"})
    assert r_bad_post.status_code == 400

    r_bad_lang = client.post("/api/concall/live/TCS/translate", json={"target_language": "xx-XX"})
    assert r_bad_lang.status_code == 400

    # Valid GET & POST /translate with mocked live feed and offline Sarvam client
    mock_feed = {
        "live": True,
        "symbol": "ZOMATO",
        "resolved_symbol": "ETERNAL",
        "company": "Eternal Ltd",
        "bse_code": "543320",
        "source": "BSE India",
        "headline": "Q2 FY27 Earnings Call Transcript",
        "announced_date": "27 Oct 2026, 16:52 IST",
        "pdf_url": "https://www.bseindia.com/xml-data/corpfiling/AttachLive/64f36e3b.pdf",
        "page_count": 16,
        "excerpt": (
            "CEO: Blinkit GOV grew 68% YoY in Q2 FY27 while contribution margin improved 90 bps. "
            "Consolidated revenue reached Rs. 7,820 crore and cash balance stood at Rs. 18,400 crore."
        ),
        "latest_results_pdf_url": "https://www.bseindia.com/xml-data/corpfiling/AttachLive/5e5ee67c.pdf",
        "latest_results_date": "21 Oct 2026, 15:31 IST",
        "cached": False,
    }

    with patch("backend.main.fetch_live_concall", return_value=mock_feed):
        r_get = client.get("/api/concall/live/ZOMATO")
        assert r_get.status_code == 200
        body = r_get.json()
        assert body["live"] is True
        assert body["resolved_symbol"] == "ETERNAL"
        assert body["source"] == "BSE India"

    offline_sarvam = SimpleNamespace(is_configured=False)
    with (
        patch("backend.live_concall_feed.fetch_live_concall", return_value=mock_feed),
        patch("backend.main._get_sarvam_client", return_value=offline_sarvam),
    ):
        r_tr = client.post("/api/concall/live/ZOMATO/translate", json={"target_language": "hi-IN"})
        assert r_tr.status_code == 200
        tr = r_tr.json()
        assert tr["live"] is True
        assert tr["resolved_symbol"] == "ETERNAL"
        assert tr["pdf_url"] == mock_feed["pdf_url"]
        assert tr["target_language"] == "hi-IN"
        assert len(tr["takeaways"]) >= 1
        assert "Blinkit GOV grew 68% YoY" in tr["original_excerpt"]
        products = [step["product"] for step in tr["pipeline_trace"]]
        assert "BSE India Live Feed" in products
        assert "PyMuPDF" in products
        assert "Sarvam Translate" in products
        assert "Sarvam 105B" in products
        assert "Bulbul" in products
