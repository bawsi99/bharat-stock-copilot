"""Step 3 (v11.6) tests: unified stock context, on-demand BSE filing indexing, and single price strip."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock, patch

import pymupdf
import pytest
from fastapi.testclient import TestClient

from backend import instruments, live_concall_feed, main


def _make_sample_pdf(pages: list[str]) -> bytes:
    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page()
        page.insert_text((50, 72), text, fontsize=11)
    raw = doc.tobytes()
    doc.close()
    return raw


@pytest.fixture(autouse=True)
def _isolated_live_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    live_dir = tmp_path / "live_filings"
    monkeypatch.setattr(main, "LIVE_FILINGS_DIR", live_dir)
    monkeypatch.setattr(main, "LIVE_FILINGS_MAX_ITEMS", 20)
    main.clear_live_filings_cache()

    # Deterministic unified NSE+BSE test catalog
    instruments.set_catalog_for_tests(
        [
            {"segment": "NSE_EQ", "instrument_type": "EQ", "trading_symbol": "INFY", "isin": "INE009A01021", "name": "INFOSYS LIMITED"},
            {"segment": "NSE_EQ", "instrument_type": "EQ", "trading_symbol": "ETERNAL", "isin": "INE758T01015", "name": "ETERNAL LIMITED"},
            {"segment": "NSE_EQ", "instrument_type": "EQ", "trading_symbol": "HDFCBANK", "isin": "INE040A01034", "name": "HDFC BANK LTD"},
            {"segment": "NSE_EQ", "instrument_type": "EQ", "trading_symbol": "MARUTI", "isin": "INE585B01010", "name": "MARUTI SUZUKI INDIA LTD"},
        ],
        [
            {"segment": "BSE_EQ", "instrument_type": "A", "trading_symbol": "INFY", "isin": "INE009A01021", "name": "Infosys Limited", "exchange_token": "500209"},
            {"segment": "BSE_EQ", "instrument_type": "A", "trading_symbol": "ETERNAL", "isin": "INE758T01015", "name": "Eternal Limited", "exchange_token": "543320"},
            {"segment": "BSE_EQ", "instrument_type": "A", "trading_symbol": "HDFCBANK", "isin": "INE040A01034", "name": "HDFC Bank Ltd.", "exchange_token": "500180"},
            {"segment": "BSE_EQ", "instrument_type": "B", "trading_symbol": "MICROSHL", "isin": "INE999Z01099", "name": "Microcap Shell Ltd", "exchange_token": "599999"},
            {"segment": "BSE_EQ", "instrument_type": "A", "trading_symbol": "MARUTI", "isin": "INE585B01010", "name": "Maruti Suzuki India Limited", "exchange_token": "532500"},
        ],
    )
    yield
    main.clear_live_filings_cache()
    instruments.clear_instrument_cache()


def test_index_live_happy_path_and_cited_ask():
    infy_pdf = _make_sample_pdf(
        [
            "Infosys Limited Q2 FY27 Financial Results\n"
            "Consolidated Revenue for Q2 FY27 was Rs 42,850 crore, up 8.4% YoY.\n"
            "Operating Margin stood at 21.3% in Q2 FY27 with large deal TCV of $3.1 billion.",
            "Page 2: Infosys Net Profit (PAT) was Rs 6,890 crore in Q2 FY27.\n"
            "Free Cash Flow was Rs 7,420 crore and attrition remained stable at 12.9%.",
        ]
    )
    mock_bse = {
        "found": True,
        "status": "indexed",
        "input_symbol": "INFY",
        "resolved_symbol": "INFY",
        "nse_symbol": "INFY",
        "bse_code": "500209",
        "exchange": "NSE + BSE",
        "alias_from": None,
        "company": "Infosys Limited",
        "filing_kind": "financial_results",
        "headline": "Outcome of Board Meeting - Q2 FY27 Financial Results",
        "announced_date": "16 Oct 2026, 04:15 PM IST",
        "pdf_url": "https://www.bseindia.com/xml-data/corpfiling/AttachLive/infy_q2.pdf",
        "page_count": 2,
        "pdf_bytes": infy_pdf,
    }
    client = TestClient(main.app)
    with patch.object(main, "fetch_latest_bse_filing_pdf_async", new=AsyncMock(return_value=mock_bse)):
        res = client.post("/api/filings/index-live/INFY")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "indexed"
    assert body["indexed"] is True
    assert body["is_curated"] is False
    assert body["cached"] is False
    assert body["filing_id"] == "live_infy"
    assert body["num_pages"] == 2
    assert body["company"] == "Infosys Limited"
    assert body["bse_code"] == "500209"

    # Page text & PNG rendering work on the live-indexed filing
    page_res = client.get("/api/filings/live_infy/page/1")
    assert page_res.status_code == 200
    assert "42,850" in page_res.json()["text"]

    img_res = client.get("/api/filings/live_infy/page/1/image")
    assert img_res.status_code == 200
    assert img_res.headers["content-type"].startswith("image/png")

    # Cited Q&A via POST /api/ask answers from Infosys (never HDFC Bank)
    with patch.object(main, "_get_sarvam_client", return_value=main.SarvamClient(api_key="")):
        ask_res = client.post(
            "/api/ask",
            json={"filing_id": "live_infy", "question": "What was Infosys revenue and operating margin?", "language_code": "en-IN"},
        )
    assert ask_res.status_code == 200
    ask_body = ask_res.json()
    assert "42,850" in ask_body["answer"] or "21.3%" in ask_body["answer"]
    assert "HDFC" not in ask_body["answer"]
    assert len(ask_body.get("citations") or []) >= 1
    assert ask_body["citations"][0]["page"] in (1, 2)


def test_index_live_no_filing_found_is_honest():
    mock_missing = {
        "found": False,
        "status": "no_filing_found",
        "input_symbol": "599999",
        "resolved_symbol": "MICROSHL",
        "nse_symbol": None,
        "bse_code": "599999",
        "exchange": "BSE",
        "alias_from": None,
        "company": "Microcap Shell Ltd",
        "message": "No recent BSE results or transcript PDF found for Microcap Shell Ltd — you can still upload any PDF below or check live BSE announcements.",
    }
    client = TestClient(main.app)
    with patch.object(main, "fetch_latest_bse_filing_pdf_async", new=AsyncMock(return_value=mock_missing)):
        res = client.post("/api/filings/index-live/599999")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "no_filing_found"
    assert body["indexed"] is False
    assert body["filing_id"] is None
    assert "Microcap Shell Ltd" in body["message"]


def test_index_live_alias_and_bse_code_and_cache_reuse():
    eternal_pdf = _make_sample_pdf(
        [
            "Eternal Limited (formerly Zomato) Q2 FY27 Results\n"
            "Consolidated GOV grew 31% YoY to Rs 19,400 crore. Blinkit quick-commerce revenue doubled."
        ]
    )
    mock_eternal = {
        "found": True,
        "status": "indexed",
        "input_symbol": "ZOMATO",
        "resolved_symbol": "ETERNAL",
        "nse_symbol": "ETERNAL",
        "bse_code": "543320",
        "exchange": "NSE + BSE",
        "alias_from": "ZOMATO",
        "company": "Eternal Limited",
        "filing_kind": "financial_results",
        "headline": "Q2 FY27 Financial Results",
        "announced_date": "22 Oct 2026, 05:00 PM IST",
        "pdf_url": "https://www.bseindia.com/xml-data/corpfiling/AttachLive/eternal.pdf",
        "page_count": 1,
        "pdf_bytes": eternal_pdf,
    }
    fetcher = AsyncMock(return_value=mock_eternal)
    client = TestClient(main.app)
    with patch.object(main, "fetch_latest_bse_filing_pdf_async", new=fetcher):
        r1 = client.post("/api/filings/index-live/ZOMATO")
        r2 = client.post("/api/filings/index-live/ETERNAL")

    assert r1.status_code == 200
    assert r1.json()["filing_id"] == "live_eternal"
    assert r1.json()["resolved_symbol"] == "ETERNAL"
    assert r1.json()["alias_from"] == "ZOMATO"
    assert r1.json()["cached"] is False

    # Second call hits LRU cache without re-fetching from BSE
    assert r2.status_code == 200
    assert r2.json()["filing_id"] == "live_eternal"
    assert r2.json()["cached"] is True
    assert fetcher.await_count == 1

    # 6-digit BSE code 500209 resolves to INFY
    infy_pdf = _make_sample_pdf(["Infosys Q2 FY27 Revenue Rs 42,850 crore and margin 21.3%."])
    mock_infy = {**mock_eternal, "input_symbol": "500209", "resolved_symbol": "INFY", "nse_symbol": "INFY", "bse_code": "500209", "alias_from": None, "company": "Infosys Limited", "pdf_bytes": infy_pdf}
    with patch.object(main, "fetch_latest_bse_filing_pdf_async", new=AsyncMock(return_value=mock_infy)):
        r_bse = client.post("/api/filings/index-live/500209")
    assert r_bse.status_code == 200
    assert r_bse.json()["filing_id"] == "live_infy"
    assert r_bse.json()["resolved_symbol"] == "INFY"


def test_index_live_bounded_lru_eviction(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(main, "LIVE_FILINGS_MAX_ITEMS", 2)
    client = TestClient(main.app)

    def _mock_for(sym: str, bse: str, company: str):
        return {
            "found": True,
            "status": "indexed",
            "input_symbol": sym,
            "resolved_symbol": sym,
            "nse_symbol": sym if sym != "MICROSHL" else None,
            "bse_code": bse,
            "exchange": "NSE + BSE",
            "alias_from": None,
            "company": company,
            "filing_kind": "financial_results",
            "headline": f"{company} Q2 Results",
            "announced_date": "20 Oct 2026",
            "pdf_url": f"https://www.bseindia.com/{sym}.pdf",
            "page_count": 1,
            "pdf_bytes": _make_sample_pdf([f"{company} Q2 revenue was Rs 10,000 crore with PAT Rs 1,500 crore."]),
        }

    with patch.object(main, "fetch_latest_bse_filing_pdf_async", new=AsyncMock(return_value=_mock_for("INFY", "500209", "Infosys Limited"))):
        assert client.post("/api/filings/index-live/INFY").json()["filing_id"] == "live_infy"
    with patch.object(main, "fetch_latest_bse_filing_pdf_async", new=AsyncMock(return_value=_mock_for("ETERNAL", "543320", "Eternal Limited"))):
        assert client.post("/api/filings/index-live/ETERNAL").json()["filing_id"] == "live_eternal"
    with patch.object(main, "fetch_latest_bse_filing_pdf_async", new=AsyncMock(return_value=_mock_for("MARUTI", "532500", "Maruti Suzuki India Limited"))):
        assert client.post("/api/filings/index-live/MARUTI").json()["filing_id"] == "live_maruti"

    assert len(main._LIVE_FILINGS_META) == 2
    assert "live_infy" not in main._LIVE_FILINGS_META
    assert not (main.LIVE_FILINGS_DIR / "live_infy.pdf").exists()
    assert (main.LIVE_FILINGS_DIR / "live_eternal.pdf").exists()
    assert (main.LIVE_FILINGS_DIR / "live_maruti.pdf").exists()


def test_index_live_curated_shortcut():
    client = TestClient(main.app)
    res = client.post("/api/filings/index-live/500180")
    assert res.status_code == 200
    body = res.json()
    assert body["is_curated"] is True
    assert body["filing_id"] == "hdfc_bank_q2_fy27"


def test_fetch_latest_bse_filing_pdf_skips_cover_letter():
    cover_pdf = _make_sample_pdf(
        [
            "Sub: Transcript of Earnings Conference Call\n"
            "Pursuant to Regulation 30 of SEBI LODR, the transcript of the earnings call has been uploaded on the company website at https://www.marutisuzuki.com/investors."
        ]
    )
    real_results_pdf = _make_sample_pdf(
        [
            "Maruti Suzuki India Limited - Unaudited Financial Results for Q2 FY27\n"
            "Revenue from operations stood at Rs 39,850 crore, Net Profit was Rs 3,620 crore, EBITDA margin 12.1%.",
            "Segment details and notes to accounts for Q2 FY27.",
        ]
    )
    rows = [
        {
            "SUBCATNAME": "Earnings Call Transcript",
            "NEWSSUB": "Transcript of Q2 FY27 Earnings Call",
            "ATTACHMENTNAME": "cover.pdf",
            "NEWS_DT": "2026-10-30T18:00:00",
            "SLONGNAME": "Maruti Suzuki India Limited",
        },
        {
            "SUBCATNAME": "Financial Results",
            "NEWSSUB": "Unaudited Financial Results for Q2 FY27",
            "ATTACHMENTNAME": "results.pdf",
            "NEWS_DT": "2026-10-29T15:30:00",
            "SLONGNAME": "Maruti Suzuki India Limited",
        },
    ]

    def _fake_download(att: str):
        if att == "cover.pdf":
            return cover_pdf, "https://bse/cover.pdf"
        if att == "results.pdf":
            return real_results_pdf, "https://bse/results.pdf"
        return None

    with patch.object(live_concall_feed, "_bse_announcement_rows", return_value=rows), patch.object(
        live_concall_feed, "_download_bse_pdf", side_effect=_fake_download
    ):
        res = live_concall_feed.fetch_latest_bse_filing_pdf("MARUTI")

    assert res["found"] is True
    assert res["filing_kind"] == "financial_results"
    assert res["page_count"] == 2
    assert res["pdf_url"] == "https://bse/results.pdf"


def test_frontend_single_price_strip_and_unified_search():
    app_js = (Path(main.ROOT_DIR) / "frontend" / "app.js").read_text(encoding="utf-8")
    assert 'id="mcMarketSnapshot"' not in app_js
    assert "selectLiveStock(val)" in app_js
    assert "/api/filings/index-live/" in app_js
