"""v11.8: fast cold live BSE indexing (no 60s ALB 504) + honest quote JSON flags."""

from __future__ import annotations

import asyncio
import threading
import time
from datetime import datetime
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pymupdf
import pytest
from fastapi.testclient import TestClient

from backend import instruments, main, market
from backend import ingest


def _make_pdf(pages: int = 12) -> bytes:
    doc = pymupdf.open()
    for i in range(1, pages + 1):
        page = doc.new_page()
        page.insert_text(
            (50, 72),
            f"Infosys Limited Q2 FY27 Earnings Call Transcript page {i}\n"
            "Consolidated Revenue for Q2 FY27 was Rs 42,850 crore, up 8.4% YoY.\n"
            "Operating Margin stood at 21.3% in Q2 FY27.",
            fontsize=11,
        )
        # Draw a ruled grid so the table finder has real work / a table to find.
        for k in range(6):
            page.draw_line((50, 200 + 20 * k), (400, 200 + 20 * k))
        for k in range(5):
            page.draw_line((50 + 70 * k, 200), (50 + 70 * k, 300))
        for r in range(5):
            for c in range(4):
                page.insert_text((55 + 70 * c, 215 + 20 * r), f"R{r}C{c} {r * 10 + c}", fontsize=9)
    raw = doc.tobytes()
    doc.close()
    return raw


_CATALOG_NSE = [
    {"segment": "NSE_EQ", "instrument_type": "EQ", "trading_symbol": "INFY", "isin": "INE009A01021", "name": "INFOSYS LIMITED"},
    {"segment": "NSE_EQ", "instrument_type": "EQ", "trading_symbol": "HDFCBANK", "isin": "INE040A01034", "name": "HDFC BANK LTD"},
]
_CATALOG_BSE = [
    {"segment": "BSE_EQ", "instrument_type": "A", "trading_symbol": "INFY", "isin": "INE009A01021", "name": "Infosys Limited", "exchange_token": "500209"},
    {"segment": "BSE_EQ", "instrument_type": "A", "trading_symbol": "HDFCBANK", "isin": "INE040A01034", "name": "HDFC Bank Ltd.", "exchange_token": "500180"},
]


@pytest.fixture(autouse=True)
def _isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(main, "LIVE_FILINGS_DIR", tmp_path / "live_filings")
    monkeypatch.setattr(main, "LIVE_FILINGS_MAX_ITEMS", 20)
    main.clear_live_filings_cache()
    instruments.set_catalog_for_tests(_CATALOG_NSE, _CATALOG_BSE)
    market._QUOTE_CACHE.clear()
    yield
    main.clear_live_filings_cache()
    instruments.clear_instrument_cache()
    market._QUOTE_CACHE.clear()


def _mock_bse(pdf: bytes) -> dict:
    return {
        "found": True,
        "status": "indexed",
        "input_symbol": "INFY",
        "resolved_symbol": "INFY",
        "nse_symbol": "INFY",
        "bse_code": "500209",
        "exchange": "NSE + BSE",
        "alias_from": None,
        "company": "Infosys Limited",
        "filing_kind": "concall_transcript",
        "headline": "Earnings Call Transcript",
        "announced_date": "28 Oct 2026, 17:41 IST",
        "pdf_url": "https://www.bseindia.com/xml-data/corpfiling/AttachLive/infy.pdf",
        "page_count": 12,
        "pdf_bytes": pdf,
    }


def test_cold_index_live_does_not_block_on_tables_or_dense_embeddings(monkeypatch: pytest.MonkeyPatch):
    pdf = _make_pdf(12)
    release = threading.Event()
    embed_started = threading.Event()
    table_calls: list[str] = []
    real_tables = ingest._extract_tables_markdown

    def slow_tables(page):
        table_calls.append(threading.current_thread().name)
        release.wait(timeout=10)
        return real_tables(page)

    monkeypatch.setattr(ingest, "_extract_tables_markdown", slow_tables)

    class SlowEmbedClient:
        is_configured = True

        async def embed_documents(self, documents, **kwargs):
            embed_started.set()
            while not release.is_set():
                await asyncio.sleep(0.02)
            raise RuntimeError("released")

        async def embed_query(self, query, **kwargs):
            return []

    slow_client = SlowEmbedClient()
    monkeypatch.setattr(main, "_get_sarvam_client", lambda: slow_client)

    with TestClient(main.app) as client:
        with patch.object(main, "fetch_latest_bse_filing_pdf_async", new=AsyncMock(return_value=_mock_bse(pdf))):
            t0 = time.perf_counter()
            res = client.post("/api/filings/index-live/INFY")
            elapsed = time.perf_counter() - t0
        assert res.status_code == 200
        body = res.json()
        assert body["status"] == "indexed" and body["filing_id"] == "live_infy"
        assert body["num_pages"] == 12
        assert body["enrichment"] == "background"
        # Returned while table extraction / embeddings are still blocked.
        assert elapsed < 5.0, f"cold index-live blocked for {elapsed:.2f}s"
        assert not release.is_set()

        # /api/ask works immediately on the fast BM25 index, before enrichment finishes.
        with patch.object(main, "_get_sarvam_client", return_value=main.SarvamClient(api_key="")):
            ask = client.post(
                "/api/ask",
                json={"filing_id": "live_infy", "question": "What was Infosys revenue and operating margin?", "language_code": "en-IN"},
            )
        assert ask.status_code == 200
        ans = ask.json()
        assert "42,850" in ans["answer"] or "21.3%" in ans["answer"]
        assert len(ans.get("citations") or []) >= 1

        page = client.get("/api/filings/live_infy/page/1")
        assert page.status_code == 200 and "42,850" in page.json()["text"]

        release.set()
        # Let the background enrichment finish and confirm tables were added afterwards.
        deadline = time.time() + 15
        while time.time() < deadline:
            idx = main._INDEX_CACHE.get("live_infy")
            if idx is not None and any(c.tables_md for c in idx.chunks):
                break
            time.sleep(0.1)
        idx = main._INDEX_CACHE["live_infy"]
        assert table_calls, "background enrichment should run the table finder"
        assert any(c.tables_md for c in idx.chunks)
        assert idx.filing.num_pages == 12


def test_fast_text_parse_matches_full_parse_chunk_ids(tmp_path: Path):
    pdf_path = tmp_path / "x.pdf"
    pdf_path.write_bytes(_make_pdf(4))
    fast = ingest.parse_pdf_local(pdf_path, "live_x", extract_tables=False)
    full = ingest.parse_pdf_local(pdf_path, "live_x")
    assert [c.chunk_id for c in fast.chunks] == [c.chunk_id for c in full.chunks]
    assert [c.text for c in fast.chunks] == [c.text for c in full.chunks]
    assert all(not c.tables_md for c in fast.chunks)
    assert any(c.tables_md for c in full.chunks)


def test_bse_pdf_probe_timeouts_are_tight():
    from backend import live_concall_feed

    assert live_concall_feed.BSE_PDF_TIMEOUT_SECONDS <= 12.0


# --- quote JSON honesty -------------------------------------------------------

SUNDAY_NOON = datetime(2026, 12, 27, 12, 0, tzinfo=market.IST)


def _upstox_ok(price: float = 1620.5):
    from unittest.mock import MagicMock

    resp = MagicMock()
    resp.status_code = 200
    resp.json.return_value = {
        "status": "success",
        "data": {
            "NSE_EQ:INFY": {
                "last_price": price,
                "ohlc": {"open": 1640.0, "high": 1645.0, "low": 1615.0, "close": 1643.0},
                "net_change": price - 1643.0,
                "last_trade_time": "2026-12-24T15:59:00+05:30",
                "instrument_token": "NSE_EQ|INE009A01021",
            }
        },
    }
    return resp


def test_market_closed_quote_reports_live_false(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("UPSTOX_ACCESS_TOKEN", "test-token")
    monkeypatch.delenv("KITE_API_KEY", raising=False)
    monkeypatch.delenv("ZERODHA_API_KEY", raising=False)
    monkeypatch.setattr(market, "_now_ist", lambda: SUNDAY_NOON)
    monkeypatch.setattr(market, "is_nse_session_open", lambda *a, **k: False)

    async def fake_upstox(client, **kwargs):
        return market._broker_payload(
            symbol=kwargs["symbol"],
            filing_id=kwargs.get("filing_id"),
            known_company=kwargs.get("known_company"),
            price=1620.5,
            prev_close=1643.0,
            change_inr=None,
            day_high=1645.0,
            day_low=1615.0,
            as_of_ist="24 Dec 2026, 3:59 PM IST",
            source="Upstox (NSE)",
            label="NSE (Last close · 24 Dec)",
            exchange="NSE",
            is_realtime=False,
        )

    monkeypatch.setattr(market, "_fetch_upstox_quote", fake_upstox)
    monkeypatch.setattr(market, "_fetch_kite_quote", AsyncMock(return_value=None))
    q = asyncio.run(market.fetch_nse_quote("INFY"))
    assert q["price_inr"] == 1620.5
    assert q["is_realtime"] is False
    assert q["live"] is False
    assert "Last close" in q["freshness_label"]


def test_broker_payload_live_mirrors_is_realtime():
    closed = market._broker_payload(
        symbol="INFY.NS", filing_id=None, known_company=None, price=1.0, prev_close=1.0,
        change_inr=None, day_high=None, day_low=None, as_of_ist=None, source="Upstox (NSE)",
        label="NSE (Last close · 24 Dec)", is_realtime=False,
    )
    opened = market._broker_payload(
        symbol="INFY.NS", filing_id=None, known_company=None, price=1.0, prev_close=1.0,
        change_inr=None, day_high=None, day_low=None, as_of_ist=None, source="Upstox (NSE)",
        label="Live NSE (Upstox)", is_realtime=True,
    )
    assert closed["live"] is False and closed["is_realtime"] is False
    assert opened["live"] is True and opened["is_realtime"] is True


def test_unknown_ticker_source_is_nse_bse_master(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(market, "_fetch_with_client", AsyncMock(return_value=None))
    q = asyncio.run(market.fetch_nse_quote("NOTAREALTICKERXYZ"))
    assert q["status"] == "unknown_ticker"
    assert q["source"] == "NSE/BSE Master"
    assert q["live"] is False


def test_frontend_renders_last_close_quotes_and_syncs_concall_symbol():
    app_js = (Path(__file__).resolve().parents[1] / "frontend" / "app.js").read_text(encoding="utf-8")
    assert "function _quoteHasPrice(q)" in app_js
    assert "!q.live || !q.price_inr" not in app_js
    assert "_syncWorkspaceToConcallSymbol(val)" in app_js
    assert "_syncWorkspaceToConcallSymbol(sym)" in app_js
