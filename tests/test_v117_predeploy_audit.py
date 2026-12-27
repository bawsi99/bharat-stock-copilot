"""Regression tests for the 3 independent pre-deploy audit fixes (v11.7).

1. POST /api/filings/index-live/{symbol} never blocks the event loop / /health on a slow
   NSE+BSE master download, and a failed master download with no cached catalog backs off.
2. .dockerignore excludes tests/ and data/live_filings_cache/.
3. Live BSE PDFs are capped at 60 pages when indexed, and oversized PDF downloads are
   rejected from Content-Length / aborted while streaming past the 25 MB cap.
"""

from __future__ import annotations

import asyncio
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
import pymupdf
import pytest
from fastapi.testclient import TestClient

from backend import instruments, live_concall_feed as lcf, main

ROOT = Path(__file__).resolve().parent.parent

NSE_ROWS = [
    {"segment": "NSE_EQ", "instrument_type": "EQ", "trading_symbol": "INFY", "isin": "INE009A01021", "name": "INFOSYS LIMITED"},
]
BSE_ROWS = [
    {"segment": "BSE_EQ", "instrument_type": "A", "trading_symbol": "INFY", "isin": "INE009A01021", "name": "Infosys Limited", "exchange_token": "500209"},
    {"segment": "BSE_EQ", "instrument_type": "B", "trading_symbol": "MICROSHL", "isin": "INE999Z01099", "name": "Microcap Shell Ltd", "exchange_token": "599999"},
]


def _make_pdf(pages: int) -> bytes:
    doc = pymupdf.open()
    for i in range(1, pages + 1):
        page = doc.new_page()
        page.insert_text((50, 72), f"Microcap Shell Ltd Financial Results page {i}\nRevenue Rs {1000 + i} crore", fontsize=11)
    raw = doc.tobytes()
    doc.close()
    return raw


@pytest.fixture(autouse=True)
def _isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(main, "LIVE_FILINGS_DIR", tmp_path / "live_filings")
    main.clear_live_filings_cache()
    instruments.clear_instrument_cache()
    yield
    main.clear_live_filings_cache()
    instruments.clear_instrument_cache()


# ---------------------------------------------------------------- Fix 1: event loop


def test_index_live_does_not_block_health_during_slow_catalog_load(monkeypatch: pytest.MonkeyPatch):
    instruments.clear_instrument_cache()
    sync_calls: list[float] = []

    def slow_sync() -> bool:
        # Simulates the blocking Upstox master download (up to ~40s in the worst case).
        sync_calls.append(time.perf_counter())
        time.sleep(1.5)
        return False

    async def slow_async(client=None) -> bool:
        await asyncio.sleep(1.0)
        return False

    monkeypatch.setattr(instruments, "ensure_catalog_sync", slow_sync)
    monkeypatch.setattr(instruments, "ensure_catalog", slow_async)

    missing = {"found": False, "status": "no_filing_found", "message": "none"}

    async def scenario() -> tuple[float, int, int, list[str]]:
        transport = httpx.ASGITransport(app=main.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            with patch.object(main, "fetch_latest_bse_filing_pdf_async", new=AsyncMock(return_value=missing)):
                # Fire both together: if index-live blocks the loop, /health cannot be served
                # until the blocking download finishes. (A sleep here would itself be delayed
                # by a blocked loop and hide the stall.)
                t0 = time.perf_counter()
                task = asyncio.create_task(client.post("/api/filings/index-live/INFY"))
                health = await client.get("/health")
                health_elapsed = time.perf_counter() - t0
                res = await task
        return health_elapsed, health.status_code, res.status_code, []

    health_elapsed, health_status, index_status, _ = asyncio.run(scenario())
    assert health_status == 200
    assert index_status == 200
    # Before the fix, the blocking sync download ran on the event loop and /health waited ~1.5s.
    assert health_elapsed < 0.5, f"/health was blocked for {health_elapsed:.2f}s"


def test_empty_catalog_failure_backoff(monkeypatch: pytest.MonkeyPatch):
    instruments.clear_instrument_cache()
    calls = {"n": 0}

    def failing_get(*args, **kwargs):
        calls["n"] += 1
        raise httpx.ConnectError("cdn down")

    monkeypatch.setattr(instruments.httpx, "get", failing_get)
    clock = {"t": 1000.0}
    monkeypatch.setattr(instruments.time, "monotonic", lambda: clock["t"])

    assert instruments.ensure_catalog_sync() is False
    first = calls["n"]
    assert first == 2  # NSE + BSE masters attempted once

    # Repeated lookups right after a failure must not re-download.
    for _ in range(5):
        assert instruments.lookup_instrument("INFY") is None
    assert instruments.ensure_catalog_sync() is False
    assert calls["n"] == first

    # Still inside the 60s backoff.
    clock["t"] += instruments.EMPTY_CATALOG_FAILURE_BACKOFF_SECONDS - 1
    instruments.ensure_catalog_sync()
    assert calls["n"] == first

    # After the backoff expires, one retry is allowed.
    clock["t"] += 2
    instruments.ensure_catalog_sync()
    assert calls["n"] == first + 2


def test_empty_catalog_failure_backoff_async(monkeypatch: pytest.MonkeyPatch):
    instruments.clear_instrument_cache()
    calls = {"n": 0}

    class _Client:
        async def get(self, *args, **kwargs):
            calls["n"] += 1
            raise httpx.ConnectError("cdn down")

        async def aclose(self):
            pass

    monkeypatch.setattr(instruments.httpx, "AsyncClient", lambda *a, **k: _Client())
    clock = {"t": 5000.0}
    monkeypatch.setattr(instruments.time, "monotonic", lambda: clock["t"])

    async def run():
        assert await instruments.ensure_catalog() is False
        assert await instruments.ensure_catalog() is False

    asyncio.run(run())
    assert calls["n"] == 2


# ---------------------------------------------------------------- Fix 2: .dockerignore


def test_dockerignore_excludes_tests_and_live_filings_cache():
    lines = {ln.strip() for ln in (ROOT / ".dockerignore").read_text().splitlines() if ln.strip()}
    assert "tests/" in lines or "tests" in lines
    assert "data/live_filings_cache/" in lines or "data/live_filings_cache" in lines


# ---------------------------------------------------------------- Fix 3: page + size caps


def _mock_live(pdf: bytes, pages: int) -> dict:
    return {
        "found": True,
        "status": "indexed",
        "input_symbol": "599999",
        "resolved_symbol": "MICROSHL",
        "nse_symbol": None,
        "bse_code": "599999",
        "exchange": "BSE",
        "alias_from": None,
        "company": "Microcap Shell Ltd",
        "filing_kind": "financial_results",
        "headline": "Microcap Shell Ltd Annual Report",
        "announced_date": "16 Oct 2026, 04:15 PM IST",
        "pdf_url": "https://www.bseindia.com/xml-data/corpfiling/AttachLive/micro.pdf",
        "page_count": pages,
        "pdf_bytes": pdf,
    }


def test_live_pdf_indexing_caps_at_60_pages():
    instruments.set_catalog_for_tests(NSE_ROWS, BSE_ROWS)
    pdf = _make_pdf(75)
    client = TestClient(main.app)
    with patch.object(main, "fetch_latest_bse_filing_pdf_async", new=AsyncMock(return_value=_mock_live(pdf, 75))):
        res = client.post("/api/filings/index-live/599999")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "indexed"
    assert body["num_pages"] == main.MAX_UPLOAD_PDF_PAGES == 60
    assert body["total_pages"] == 75
    assert body["indexed_pages"] == 60
    assert body["pages_capped"] is True
    assert "60 of 75" in body["page_cap_note"]

    assert client.get("/api/filings/live_microshl/page/60").status_code == 200
    assert client.get("/api/filings/live_microshl/page/61").status_code == 404
    stored = pymupdf.open(main.LIVE_FILINGS_DIR / "live_microshl.pdf")
    assert stored.page_count == 60
    stored.close()

    # Cached response keeps the cap metadata.
    again = client.post("/api/filings/index-live/599999").json()
    assert again["cached"] is True and again["total_pages"] == 75


def test_live_pdf_under_cap_is_unchanged():
    instruments.set_catalog_for_tests(NSE_ROWS, BSE_ROWS)
    pdf = _make_pdf(3)
    client = TestClient(main.app)
    with patch.object(main, "fetch_latest_bse_filing_pdf_async", new=AsyncMock(return_value=_mock_live(pdf, 3))):
        body = client.post("/api/filings/index-live/599999").json()
    assert body["num_pages"] == 3
    assert body["total_pages"] == 3
    assert body["pages_capped"] is False


class _StreamResp:
    def __init__(self, chunks: list[bytes], headers: dict | None = None, status_code: int = 200):
        self.status_code = status_code
        self.headers = headers or {}
        self._stream = object()
        self._chunks = chunks
        self.yielded = 0
        self.closed = False
        self.content_accessed = False

    @property
    def content(self) -> bytes:
        self.content_accessed = True
        return b"".join(self._chunks)

    def iter_content(self):
        for c in self._chunks:
            self.yielded += 1
            yield c

    def close(self):
        self.closed = True


def test_pdf_download_rejects_oversized_content_length_before_reading():
    big = _StreamResp([b"%PDF" + b"x" * 10], headers={"Content-Length": str(lcf.MAX_PDF_BYTES + 1)})
    with patch.object(lcf, "_http_get", return_value=big):
        assert lcf._download_bse_pdf("big.pdf") is None
    assert big.content_accessed is False
    assert big.yielded == 0
    assert big.closed is True


def test_pdf_download_aborts_stream_when_chunks_exceed_cap(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(lcf, "MAX_PDF_BYTES", 1024)
    chunk = b"%PDF" + b"a" * 252
    resp = _StreamResp([chunk] * 20)  # 5 KB total, no Content-Length
    with patch.object(lcf, "_http_get", return_value=resp):
        assert lcf._download_bse_pdf("stream.pdf") is None
    assert resp.yielded < 20  # aborted early instead of buffering everything
    assert resp.closed is True


def test_pdf_download_stream_within_cap_ok():
    pdf = _make_pdf(1)
    resp = _StreamResp([pdf[:10], pdf[10:]], headers={"content-length": str(len(pdf))})
    with patch.object(lcf, "_http_get", return_value=resp):
        out = lcf._download_bse_pdf("ok.pdf")
    assert out is not None and out[0] == pdf


def test_pdf_download_non_stream_mock_still_works():
    pdf = _make_pdf(1)
    resp = SimpleNamespace(status_code=200, content=pdf)
    with patch.object(lcf, "_http_get", return_value=resp):
        out = lcf._download_direct_pdf("https://example.com/x.pdf")
    assert out is not None and out[0] == pdf
