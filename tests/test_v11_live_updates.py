"""Tests for Bhav v11.2: auto-refreshing live NSE prices (?refresh=1) and Live BSE Updates feed."""

from __future__ import annotations

import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from backend import live_concall_feed as lcf
from backend import market
from backend.main import app

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def client():
    return TestClient(app)


def _yahoo_payload(price: float) -> dict:
    return {
        "chart": {
            "result": [
                {
                    "meta": {
                        "symbol": "HDFCBANK.NS",
                        "regularMarketPrice": price,
                        "chartPreviousClose": 865.00,
                        "regularMarketTime": 1798106887,
                        "marketState": "CLOSED",
                        "shortName": "HDFC Bank Ltd",
                    }
                }
            ]
        }
    }


def _mock_yahoo(prices: list[float]):
    responses = []
    for p in prices:
        r = MagicMock()
        r.status_code = 200
        r.json.return_value = _yahoo_payload(p)
        responses.append(r)
    mock_http = AsyncMock()
    mock_http.get = AsyncMock(side_effect=responses)
    mock_cm = AsyncMock()
    mock_cm.__aenter__.return_value = mock_http
    mock_cm.__aexit__.return_value = None
    return mock_http, mock_cm


def test_market_refresh_bypasses_ttl_but_respects_15s_floor(client):
    market.clear_market_cache()
    mock_http, mock_cm = _mock_yahoo([859.8, 861.0, 862.0, 863.0])
    clock = {"t": 1000.0}

    with patch("backend.market.httpx.AsyncClient", return_value=mock_cm), patch(
        "backend.market.time.monotonic", side_effect=lambda: clock["t"]
    ):
        r1 = client.get("/api/market/HDFCBANK")
        assert r1.json()["price_inr"] == 859.8
        assert mock_http.get.call_count == 1

        # Normal call within 5-min TTL -> cached
        clock["t"] += 30
        r2 = client.get("/api/market/HDFCBANK")
        assert r2.json()["price_inr"] == 859.8
        assert mock_http.get.call_count == 1

        # refresh=1 after 30s (> 15s floor) -> bypasses TTL and re-fetches
        r3 = client.get("/api/market/HDFCBANK?refresh=1")
        assert r3.json()["price_inr"] == 861.0
        assert mock_http.get.call_count == 2

        # refresh=1 again within 15s -> served from cache (anti-abuse floor)
        clock["t"] += 5
        r4 = client.get("/api/market/hdfc_bank_q2_fy27?refresh=1")
        assert r4.json()["price_inr"] == 861.0
        assert mock_http.get.call_count == 2

        # refresh=1 after the 15s floor -> re-fetches
        clock["t"] += 11
        r5 = client.get("/api/market/HDFCBANK?refresh=1")
        assert r5.json()["price_inr"] == 862.0
        assert mock_http.get.call_count == 3

    assert market.REFRESH_FLOOR_SECONDS == 15.0


def test_market_refresh_invalid_ticker_400(client):
    assert client.get("/api/market/BAD$TICKER?refresh=1").status_code == 400


def _bse_rows():
    return [
        {
            "SLONGNAME": "HDFC Bank Ltd",
            "NEWSSUB": "Announcement under Regulation 30 (LODR)-Allotment of ESOP / ESPS",
            "HEADLINE": "Allotment of equity shares pursuant to exercise of ESOP/RSU",
            "CATEGORYNAME": "Company Update",
            "SUBCATNAME": "Allotment of ESOP / ESPS",
            "NEWS_DT": "2026-12-24T12:43:28.13",
            "ATTACHMENTNAME": "live-one.pdf",
        },
        {
            "SLONGNAME": "HDFC Bank Ltd",
            "NEWSSUB": "Board Meeting Intimation for approval of results",
            "HEADLINE": "Board meeting scheduled",
            "CATEGORYNAME": "Board Meeting",
            "SUBCATNAME": "Board Meeting",
            "NEWS_DT": "2026-12-21T16:51:28.37",
            "ATTACHMENTNAME": "old-two.pdf",
        },
        {
            "SLONGNAME": "HDFC Bank Ltd",
            "NEWSSUB": "Intimation Of ESG Ratings",
            "HEADLINE": "ESG ratings",
            "CATEGORYNAME": "Company Update",
            "SUBCATNAME": "General",
            "NEWS_DT": "2026-12-16T16:43:54.983",
            "ATTACHMENTNAME": "",
        },
    ]


def _fake_bse(calls: list, rows=None, status=200):
    def fake_http_get(url, *, params=None, headers=None, impersonate="chrome", timeout=18.0):
        calls.append((url, params))
        if "AnnSubCategoryGetData" in url:
            d1 = datetime.datetime.strptime(params["strPrevDate"], "%Y%m%d").date()
            d2 = datetime.datetime.strptime(params["strToDate"], "%Y%m%d").date()
            assert 85 <= (d2 - d1).days <= 95  # 3-month rolling window
            return SimpleNamespace(status_code=status, json=lambda: {"Table": rows if rows is not None else _bse_rows()})
        return SimpleNamespace(status_code=404, content=b"", text="")

    return fake_http_get


def _fake_head(url, *, headers=None, timeout=8.0):
    if "AttachLive/old-two.pdf" in url:
        return SimpleNamespace(status_code=404)
    return SimpleNamespace(status_code=200)


def test_live_announcements_mocked_bse_and_cache(client):
    lcf.clear_live_announcements_cache()
    calls: list = []
    with patch.object(lcf, "_http_get", side_effect=_fake_bse(calls)), patch.object(lcf, "_http_head", side_effect=_fake_head):
        resp = client.get("/api/announcements/live/HDFCBANK")
        assert resp.status_code == 200
        d = resp.json()
        assert d["live"] is True
        assert d["symbol"] == "HDFCBANK"
        assert d["resolved_symbol"] == "HDFCBANK"
        assert d["company"] == "HDFC Bank Ltd"
        assert d["bse_code"] == "500180"
        assert d["source"] == "BSE India"
        assert len(d["items"]) == 3
        first = d["items"][0]
        assert set(first) == {"headline", "category", "announced_date_ist", "pdf_url"}
        # Generic Reg-30 NEWSSUB -> use the more descriptive HEADLINE
        assert first["headline"] == "Allotment of equity shares pursuant to exercise of ESOP/RSU"
        assert first["category"] == "Allotment of ESOP / ESPS"
        assert first["announced_date_ist"] == "24 Dec 2026, 12:43 IST"
        assert first["pdf_url"].endswith("AttachLive/live-one.pdf")
        # AttachLive 404 -> AttachHis fallback
        assert d["items"][1]["pdf_url"].endswith("AttachHis/old-two.pdf")
        assert d["items"][1]["headline"] == "Board Meeting Intimation for approval of results"
        assert d["items"][2]["pdf_url"] is None

        n = len(calls)
        resp2 = client.get("/api/announcements/live/HDFCBANK")
        assert resp2.json()["cached"] is True
        assert len(calls) == n  # 10-minute cache


def test_live_announcements_limit_five(client):
    lcf.clear_live_announcements_cache()
    rows = []
    for i in range(8):
        rows.append({
            "SLONGNAME": "Tata Consultancy Services Ltd",
            "NEWSSUB": f"Press Release {i}",
            "HEADLINE": f"Headline {i}",
            "SUBCATNAME": "General",
            "NEWS_DT": f"2026-12-{20 - i:02d}T10:00:00",
            "ATTACHMENTNAME": f"a{i}.pdf",
        })
    with patch.object(lcf, "_http_get", side_effect=_fake_bse([], rows=list(reversed(rows)))), patch.object(
        lcf, "_http_head", side_effect=_fake_head
    ):
        d = client.get("/api/announcements/live/TCS").json()
    assert len(d["items"]) == 5
    assert d["items"][0]["headline"] == "Press Release 0"  # newest first


def test_live_announcements_zomato_alias(client):
    lcf.clear_live_announcements_cache()
    calls: list = []
    with patch.object(lcf, "_http_get", side_effect=_fake_bse(calls)), patch.object(lcf, "_http_head", side_effect=_fake_head):
        d = client.get("/api/announcements/live/ZOMATO").json()
    assert d["symbol"] == "ZOMATO"
    assert d["resolved_symbol"] == "ETERNAL"
    assert d["bse_code"] == "543320"
    ann_calls = [c for c in calls if "AnnSubCategoryGetData" in c[0]]
    assert ann_calls and ann_calls[0][1]["strScrip"] == "543320"


def test_live_announcements_invalid_ticker_400(client):
    for bad in ["BAD$TICKER", "<script>", "TOOLONGSTOCKSYMBOLNAME12345"]:
        assert client.get("/api/announcements/live/" + bad).status_code == 400


def test_live_announcements_offline_fallback_never_fabricates(client):
    lcf.clear_live_announcements_cache()
    with patch.object(lcf, "_http_get", side_effect=RuntimeError("offline")):
        resp = client.get("/api/announcements/live/HDFCBANK")
    assert resp.status_code == 200
    d = resp.json()
    assert d["live"] is False
    assert d["items"] == []
    assert d["note"] == "Live BSE announcements temporarily unavailable"

    lcf.clear_live_announcements_cache()
    with patch.object(lcf, "_http_get", side_effect=_fake_bse([], status=403)):
        d = client.get("/api/announcements/live/TCS").json()
    assert d["live"] is False and d["items"] == []


def test_v112_frontend_wiring():
    html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    js = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    for token in ("marketRefreshBtn", "liveBseUpdates", "liveBseUpdatesToggle", "Live BSE Updates"):
        assert token in html
    for token in (
        "?refresh=1",
        "MARKET_AUTO_REFRESH_MS = 60000",
        'document.visibilityState !== "visible"',
        "/api/announcements/live/",
        "live-concall-quote",
        "ensureMarketAutoRefresh",
    ):
        assert token in js, token
