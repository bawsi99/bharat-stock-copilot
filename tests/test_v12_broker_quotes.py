"""Broker real-time NSE quotes (Zerodha Kite / Upstox) with automatic Yahoo Finance fallback.

All network calls are mocked; no live broker tokens are needed or used.
"""

from __future__ import annotations

import asyncio
import gzip
import json
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient

from backend import market
from backend.main import app

BROKER_ENV = (
    "KITE_API_KEY",
    "KITE_ACCESS_TOKEN",
    "ZERODHA_API_KEY",
    "ZERODHA_ACCESS_TOKEN",
    "UPSTOX_ACCESS_TOKEN",
    "UPSTOX_EXTENDED_TOKEN",
)

FAKE_KITE_KEY = "fake-kite-key"
FAKE_KITE_TOKEN = "fake-kite-token"
FAKE_UPSTOX_TOKEN = "fake-upstox-token"


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for name in BROKER_ENV:
        monkeypatch.delenv(name, raising=False)
    market.clear_market_cache()
    # v11.5: broker quotes are "Live" only during market hours with a trade from today.
    # Pin the clock to Monday 28 Dec 2026 12:00 IST so the mocked 28 Dec broker
    # timestamps are evaluated as an open session regardless of when tests run.
    monkeypatch.setattr(market, "_now_ist", lambda: datetime(2026, 12, 28, 12, 0, tzinfo=market.IST))
    yield
    market.clear_market_cache()


@pytest.fixture
def client():
    return TestClient(app)


def _resp(status: int, payload=None, content: bytes = b""):
    r = MagicMock()
    r.status_code = status
    r.json.return_value = payload
    r.content = content
    return r


def _yahoo(price: float = 859.8):
    return _resp(
        200,
        {
            "chart": {
                "result": [
                    {
                        "meta": {
                            "symbol": "HDFCBANK.NS",
                            "regularMarketPrice": price,
                            "chartPreviousClose": 865.0,
                            "regularMarketDayHigh": 865.0,
                            "regularMarketDayLow": 854.0,
                            "fiftyTwoWeekHigh": 1006.4,
                            "fiftyTwoWeekLow": 669.2,
                            "regularMarketTime": 1798106887,
                            "marketState": "CLOSED",
                            "shortName": "HDFC Bank Ltd",
                        }
                    }
                ]
            }
        },
    )


def _kite_ok(price: float = 1001.25):
    return _resp(
        200,
        {
            "status": "success",
            "data": {
                "NSE:HDFCBANK": {
                    "instrument_token": 341249,
                    "timestamp": "2026-12-28 11:02:03",
                    "last_price": price,
                    "ohlc": {"open": 990.0, "high": 1005.0, "low": 985.5, "close": 995.0},
                }
            },
        },
    )


def _upstox_ok(price: float = 1002.5):
    return _resp(
        200,
        {
            "status": "success",
            "data": {
                "NSE_EQ:HDFCBANK": {
                    "ohlc": {"open": 990.0, "high": 1006.0, "low": 986.0, "close": 995.0},
                    "timestamp": "2026-12-28T11:02:03.099+05:30",
                    "instrument_token": "NSE_EQ|INE040A01034",
                    "symbol": "HDFCBANK",
                    "last_price": price,
                    "net_change": 7.5,
                }
            },
        },
    )


def _master():
    rows = [
        {"segment": "NSE_EQ", "instrument_type": "EQ", "trading_symbol": "HDFCBANK", "isin": "INE040A01034"},
        {"segment": "NSE_EQ", "instrument_type": "EQ", "trading_symbol": "RELIANCE", "isin": "INE002A01018"},
        {"segment": "NSE_FO", "instrument_type": "FUT", "trading_symbol": "HDFCBANK", "isin": ""},
    ]
    return _resp(200, None, gzip.compress(json.dumps(rows).encode()))


class Router:
    """Routes mocked GETs by URL prefix; records calls."""

    def __init__(self, kite=None, upstox=None, yahoo=None, master=None):
        self.kite = kite
        self.upstox = upstox
        self.yahoo = yahoo
        self.master = master if master is not None else _master()
        self.calls: list[tuple[str, dict]] = []

    async def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        if url.startswith(market.KITE_QUOTE_URL):
            out = self.kite
        elif url.startswith(market.UPSTOX_QUOTES_URL):
            out = self.upstox
        elif url.startswith(market.UPSTOX_NSE_MASTER_URL):
            out = self.master
        elif "finance.yahoo.com" in url:
            out = self.yahoo
        else:
            raise AssertionError(f"unexpected URL {url}")
        if isinstance(out, Exception):
            raise out
        if callable(out) and not isinstance(out, MagicMock):
            out = out()
        if out is None:
            return _resp(503, None)
        return out

    def count(self, needle: str) -> int:
        return sum(1 for u, _ in self.calls if needle in u)


def _run(coro):
    return asyncio.run(coro)


def _enable_kite(monkeypatch, alias=False):
    monkeypatch.setenv("ZERODHA_API_KEY" if alias else "KITE_API_KEY", FAKE_KITE_KEY)
    monkeypatch.setenv("ZERODHA_ACCESS_TOKEN" if alias else "KITE_ACCESS_TOKEN", FAKE_KITE_TOKEN)


def _enable_upstox(monkeypatch):
    monkeypatch.setenv("UPSTOX_ACCESS_TOKEN", FAKE_UPSTOX_TOKEN)


# ---------------------------------------------------------------------------


def test_kite_live_quote_success(monkeypatch):
    _enable_kite(monkeypatch)
    router = Router(kite=_kite_ok(), yahoo=_yahoo())
    q = _run(market.fetch_nse_quote("hdfc_bank_q2_fy27", http_client=router))
    assert q["source"] == "Zerodha Kite (NSE)"
    assert q["is_realtime"] is True
    assert q["freshness_label"] == "Live NSE (Kite)"
    assert q["live"] is True
    assert q["price_inr"] == 1001.25
    assert q["prev_close_inr"] == 995.0
    assert q["change_inr"] == 6.25
    assert q["change_pct"] == 0.63
    assert q["day_high_inr"] == 1005.0
    assert q["day_low_inr"] == 985.5
    assert q["as_of_ist"] == "28 Dec 2026, 11:02 AM IST"
    assert q["filing_id"] == "hdfc_bank_q2_fy27"
    assert q["company"] == "HDFC Bank"
    url, kwargs = router.calls[0]
    assert url == "https://api.kite.trade/quote"
    assert kwargs["params"] == {"i": "NSE:HDFCBANK"}
    assert kwargs["headers"]["Authorization"] == f"token {FAKE_KITE_KEY}:{FAKE_KITE_TOKEN}"
    assert kwargs["headers"]["X-Kite-Version"] == "3"
    assert router.count("finance.yahoo.com") == 0


def test_kite_zerodha_env_aliases_and_bse_key(monkeypatch):
    _enable_kite(monkeypatch, alias=True)
    router = Router(
        kite=_resp(200, {"status": "success", "data": {"BSE:TCS": {"last_price": 3900.25, "ohlc": {"close": 3880.0}}}})
    )
    q = _run(market.fetch_nse_quote("TCS.BO", http_client=router))
    assert q["source"] == "Zerodha Kite (BSE)"  # v11.5: .BO quotes are labelled BSE, not NSE
    kite_calls = [kw for u, kw in router.calls if u.startswith(market.KITE_QUOTE_URL)]
    assert kite_calls[0]["params"] == {"i": "BSE:TCS"}


def test_upstox_live_quote_success_with_isin_mapping(monkeypatch):
    _enable_upstox(monkeypatch)
    router = Router(upstox=_upstox_ok(), yahoo=_yahoo())
    q = _run(market.fetch_nse_quote("HDFCBANK", http_client=router))
    assert q["source"] == "Upstox (NSE)"
    assert q["is_realtime"] is True
    assert q["freshness_label"] == "Live NSE (Upstox)"
    assert q["price_inr"] == 1002.5
    assert q["change_inr"] == 7.5
    assert q["prev_close_inr"] == 995.0
    assert q["change_pct"] == 0.75
    assert q["as_of_ist"] == "28 Dec 2026, 11:02 AM IST"
    quote_calls = [kw for u, kw in router.calls if u.startswith(market.UPSTOX_QUOTES_URL)]
    assert quote_calls[0]["params"] == {"instrument_key": "NSE_EQ|INE040A01034"}
    assert quote_calls[0]["headers"]["Authorization"] == f"Bearer {FAKE_UPSTOX_TOKEN}"
    assert router.count("finance.yahoo.com") == 0
    assert router.count(market.KITE_QUOTE_URL) == 0

    # Instrument master is cached: a second symbol does not re-download it.
    router.upstox = _resp(
        200,
        {"status": "success", "data": {"NSE_EQ:RELIANCE": {"last_price": 1500.0, "net_change": -3.0, "instrument_token": "NSE_EQ|INE002A01018"}}},
    )
    q2 = _run(market.fetch_nse_quote("RELIANCE", http_client=router))
    assert q2["source"] == "Upstox (NSE)" and q2["prev_close_inr"] == 1503.0
    assert router.count(market.UPSTOX_NSE_MASTER_URL) == 1


@pytest.mark.parametrize("status", [401, 403])
def test_kite_auth_failure_falls_back_to_upstox(monkeypatch, status):
    _enable_kite(monkeypatch)
    _enable_upstox(monkeypatch)
    router = Router(
        kite=_resp(status, {"status": "error", "error_type": "TokenException"}),
        upstox=_upstox_ok(),
        yahoo=_yahoo(),
    )
    q = _run(market.fetch_nse_quote("HDFCBANK", http_client=router))
    assert q["source"] == "Upstox (NSE)"
    assert q["is_realtime"] is True
    assert router.count("finance.yahoo.com") == 0

    # Kite is on cool-down after the auth failure: next symbol skips straight to Upstox.
    router.upstox = _resp(200, {"data": {"NSE_EQ:RELIANCE": {"last_price": 1500.0, "net_change": 1.0}}})
    before = router.count(market.KITE_QUOTE_URL)
    q2 = _run(market.fetch_nse_quote("RELIANCE", http_client=router))
    assert q2["source"] == "Upstox (NSE)"
    assert router.count(market.KITE_QUOTE_URL) == before


def test_kite_token_exception_body_falls_back(monkeypatch):
    _enable_kite(monkeypatch)
    router = Router(kite=_resp(400, {"status": "error", "error_type": "TokenException"}), yahoo=_yahoo())
    q = _run(market.fetch_nse_quote("HDFCBANK", http_client=router))
    assert q["source"] == "Yahoo Finance (NSE)"
    assert "kite" in market._BROKER_COOLDOWN_UNTIL


@pytest.mark.parametrize("kite_status,upstox_status", [(403, 401), (401, 403)])
def test_both_brokers_expired_fall_back_to_yahoo(monkeypatch, kite_status, upstox_status):
    _enable_kite(monkeypatch)
    _enable_upstox(monkeypatch)
    router = Router(
        kite=_resp(kite_status, {"status": "error"}),
        upstox=_resp(upstox_status, {"status": "error"}),
        yahoo=_yahoo(861.0),
    )
    q = _run(market.fetch_nse_quote("HDFCBANK", http_client=router))
    assert q["live"] is False  # Yahoo fallback: not real-time (v11.8 honesty)
    assert q["price_inr"] == 861.0
    assert q["source"] == "Yahoo Finance (NSE)"
    assert q["is_realtime"] is False
    assert q["freshness_label"] in ("NSE (~15m delayed)", "NSE (Last close)")


def test_broker_network_error_falls_back_to_yahoo(monkeypatch):
    _enable_kite(monkeypatch)
    _enable_upstox(monkeypatch)
    router = Router(kite=httpx.ConnectTimeout("boom"), upstox=httpx.ConnectTimeout("boom"), yahoo=_yahoo())
    q = _run(market.fetch_nse_quote("HDFCBANK", http_client=router))
    assert q["source"] == "Yahoo Finance (NSE)"
    assert q["live"] is False  # Yahoo fallback: not real-time (v11.8 honesty)


def test_upstox_master_failure_falls_back_to_yahoo(monkeypatch):
    _enable_upstox(monkeypatch)
    router = Router(upstox=_upstox_ok(), yahoo=_yahoo(), master=_resp(500, None))
    q = _run(market.fetch_nse_quote("HDFCBANK", http_client=router))
    assert q["source"] == "Yahoo Finance (NSE)"
    assert router.count(market.UPSTOX_QUOTES_URL) == 0


def test_no_broker_env_uses_yahoo_only():
    router = Router(kite=_kite_ok(), upstox=_upstox_ok(), yahoo=_yahoo())
    q = _run(market.fetch_nse_quote("HDFCBANK", http_client=router))
    assert q["source"] == "Yahoo Finance (NSE)"
    assert router.count(market.KITE_QUOTE_URL) == 0
    assert router.count(market.UPSTOX_QUOTES_URL) == 0


def test_yahoo_freshness_labels_market_hours_vs_closed(monkeypatch):
    monday_noon = datetime(2026, 12, 28, 12, 0, tzinfo=market.IST)
    monday_evening = datetime(2026, 12, 28, 18, 0, tzinfo=market.IST)
    sunday_noon = datetime(2026, 12, 27, 12, 0, tzinfo=market.IST)
    pre_open = datetime(2026, 12, 29, 9, 0, tzinfo=market.IST)
    assert market.is_nse_session_open(monday_noon) is True
    assert market.is_nse_session_open(monday_evening) is False
    assert market.is_nse_session_open(sunday_noon) is False
    assert market.is_nse_session_open(pre_open) is False

    monkeypatch.setattr(market, "_now_ist", lambda: monday_noon)
    q = _run(market.fetch_nse_quote("HDFCBANK", http_client=Router(yahoo=_yahoo())))
    assert q["freshness_label"] == "NSE (~15m delayed)"
    assert q["is_realtime"] is False

    market.clear_market_cache()
    monkeypatch.setattr(market, "_now_ist", lambda: sunday_noon)
    q = _run(market.fetch_nse_quote("HDFCBANK", http_client=Router(yahoo=_yahoo())))
    assert q["freshness_label"].startswith("NSE (Last close")  # v11.5: includes last trade date when known


def test_realtime_cache_15s_and_refresh_floor(monkeypatch):
    _enable_kite(monkeypatch)
    clock = {"t": 1000.0}
    monkeypatch.setattr(market.time, "monotonic", lambda: clock["t"])
    router = Router(kite=_kite_ok(1000.0))
    q1 = _run(market.fetch_nse_quote("HDFCBANK", http_client=router))
    assert q1["price_inr"] == 1000.0
    clock["t"] += 10
    _run(market.fetch_nse_quote("HDFCBANK", http_client=router))
    assert router.count(market.KITE_QUOTE_URL) == 1  # within 15s realtime TTL
    clock["t"] += 4
    _run(market.fetch_nse_quote("HDFCBANK", http_client=router, refresh=True))
    assert router.count(market.KITE_QUOTE_URL) == 1  # 14s < 15s refresh floor
    clock["t"] += 2
    router.kite = _kite_ok(1003.0)
    q = _run(market.fetch_nse_quote("HDFCBANK", http_client=router))
    assert router.count(market.KITE_QUOTE_URL) == 2  # 16s > 15s realtime TTL
    assert q["price_inr"] == 1003.0
    assert market.REALTIME_CACHE_TTL_SECONDS == 15.0
    assert market.REFRESH_FLOOR_SECONDS == 15.0


def test_yahoo_cache_still_5_minutes(monkeypatch):
    clock = {"t": 5000.0}
    monkeypatch.setattr(market.time, "monotonic", lambda: clock["t"])
    router = Router(yahoo=_yahoo)
    _run(market.fetch_nse_quote("HDFCBANK", http_client=router))
    clock["t"] += 120
    _run(market.fetch_nse_quote("HDFCBANK", http_client=router))
    assert router.count("finance.yahoo.com") == 1
    clock["t"] += 200
    _run(market.fetch_nse_quote("HDFCBANK", http_client=router))
    assert router.count("finance.yahoo.com") == 2
    assert market.CACHE_TTL_SECONDS == 300.0


def _patch_client(router):
    mock_cm = AsyncMock()
    mock_cm.__aenter__.return_value = router
    mock_cm.__aexit__.return_value = None
    return patch("backend.market.httpx.AsyncClient", return_value=mock_cm)


def test_endpoint_broker_expired_returns_200_yahoo(client, monkeypatch):
    _enable_kite(monkeypatch)
    router = Router(kite=_resp(403, {"status": "error", "error_type": "TokenException"}), yahoo=_yahoo())
    with _patch_client(router):
        resp = client.get("/api/market/hdfc_bank_q2_fy27?refresh=1")
    assert resp.status_code == 200
    d = resp.json()
    assert d["source"] == "Yahoo Finance (NSE)"
    assert d["is_realtime"] is False
    assert "freshness_label" in d
    assert FAKE_KITE_TOKEN not in resp.text and FAKE_KITE_KEY not in resp.text


def test_endpoint_kite_success(client, monkeypatch):
    _enable_kite(monkeypatch)
    router = Router(kite=_kite_ok(), yahoo=_yahoo())
    with _patch_client(router):
        resp = client.get("/api/market/HDFCBANK")
    assert resp.status_code == 200
    d = resp.json()
    assert d["source"] == "Zerodha Kite (NSE)"
    assert d["freshness_label"] == "Live NSE (Kite)"
    assert d["is_realtime"] is True


def test_frontend_shows_freshness_badge():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    js = (root / "frontend" / "app.js").read_text()
    css = (root / "frontend" / "styles.css").read_text()
    assert "_marketFreshnessBadgeHtml" in js
    assert "freshness_label" in js
    assert "NSE LIVE" not in js
    assert ".market-freshness-badge" in css
