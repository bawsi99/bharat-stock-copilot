"""Bhav v11.5: unified NSE + BSE instrument master, aliases, BSE quotes, honest labels, search.

All network calls are mocked; no broker tokens are needed or used.
"""

from __future__ import annotations

import asyncio
import gzip
import json
from datetime import datetime
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from backend import instruments, market
from backend import live_concall_feed as lcf
from backend.main import app

SUNDAY_NOON = datetime(2026, 12, 27, 12, 0, tzinfo=market.IST)
MONDAY_NOON = datetime(2026, 12, 28, 12, 0, tzinfo=market.IST)
MONDAY_EVENING = datetime(2026, 12, 28, 18, 30, tzinfo=market.IST)

NSE_ROWS = [
    {"segment": "NSE_EQ", "instrument_type": "EQ", "trading_symbol": "HDFCBANK", "isin": "INE040A01034", "name": "HDFC BANK LTD"},
    {"segment": "NSE_EQ", "instrument_type": "EQ", "trading_symbol": "INFY", "isin": "INE009A01021", "name": "INFOSYS LIMITED"},
    {"segment": "NSE_EQ", "instrument_type": "EQ", "trading_symbol": "RELIANCE", "isin": "INE002A01018", "name": "RELIANCE INDUSTRIES LTD"},
    {"segment": "NSE_EQ", "instrument_type": "EQ", "trading_symbol": "ETERNAL", "isin": "INE758T01015", "name": "ETERNAL LIMITED"},
    {"segment": "NSE_EQ", "instrument_type": "EQ", "trading_symbol": "TMPV", "isin": "INE155A01022", "name": "TATA MOTORS PASS VEH LTD"},
    {"segment": "NSE_EQ", "instrument_type": "EQ", "trading_symbol": "TMCV", "isin": "INE1TAE01010", "name": "TATA MOTORS LIMITED"},
    {"segment": "NSE_EQ", "instrument_type": "EQ", "trading_symbol": "LTM", "isin": "INE214T01019", "name": "LTM LIMITED"},
    {"segment": "NSE_EQ", "instrument_type": "EQ", "trading_symbol": "TRENT", "isin": "INE849A01020", "name": "TRENT LTD"},
    {"segment": "NSE_EQ", "instrument_type": "EQ", "trading_symbol": "IDFCFIRSTB", "isin": "INE092T01019", "name": "IDFC FIRST BANK LIMITED"},
    {"segment": "NSE_EQ", "instrument_type": "SM", "trading_symbol": "NSMESMALL", "isin": "INE111A01011", "name": "NSE SME SMALL LTD"},
    {"segment": "NSE_FO", "instrument_type": "FUT", "trading_symbol": "INFY", "isin": ""},
    {"segment": "NSE_EQ", "instrument_type": "SG", "trading_symbol": "GOLDBOND", "isin": "IN0020200010"},
]
BSE_ROWS = [
    {"segment": "BSE_EQ", "instrument_type": "A", "trading_symbol": "HDFCBANK", "isin": "INE040A01034", "name": "HDFC Bank Ltd.", "exchange_token": "500180"},
    {"segment": "BSE_EQ", "instrument_type": "A", "trading_symbol": "INFY", "isin": "INE009A01021", "name": "Infosys Limited", "exchange_token": "500209"},
    {"segment": "BSE_EQ", "instrument_type": "A", "trading_symbol": "RELIANCE", "isin": "INE002A01018", "name": "Reliance Industries Ltd.", "exchange_token": "500325"},
    {"segment": "BSE_EQ", "instrument_type": "A", "trading_symbol": "ETERNAL", "isin": "INE758T01015", "name": "Eternal Limited", "exchange_token": "543320"},
    {"segment": "BSE_EQ", "instrument_type": "A", "trading_symbol": "TMPV", "isin": "INE155A01022", "name": "TATA MOTORS PASSENGER VEHICLES", "exchange_token": "500570"},
    {"segment": "BSE_EQ", "instrument_type": "B", "trading_symbol": "TMCV", "isin": "INE1TAE01010", "name": "Tata Motors Limited", "exchange_token": "544569"},
    {"segment": "BSE_EQ", "instrument_type": "A", "trading_symbol": "LTM", "isin": "INE214T01019", "name": "LTM Limited", "exchange_token": "540005"},
    {"segment": "BSE_EQ", "instrument_type": "B", "trading_symbol": "BSEONLYCO", "isin": "INE222B01012", "name": "BSE Only Microcap Limited", "exchange_token": "512345"},
    {"segment": "BSE_EQ", "instrument_type": "X", "trading_symbol": "DIFFSYM", "isin": "INE849A01020", "name": "Trent Ltd", "exchange_token": "500251"},
    {"segment": "BSE_EQ", "instrument_type": "F", "trading_symbol": "775IRFC33", "isin": "INE053F08270", "name": "IRFC BOND", "exchange_token": "974629"},
    {"segment": "BSE_EQ", "instrument_type": "G", "trading_symbol": "GS22FEB31C", "isin": "IN000231C026", "name": "GS22FEB31C", "exchange_token": "800394"},
]


def _gz(rows):
    return gzip.compress(json.dumps(rows).encode())


def _resp(status, payload=None, content=b""):
    r = MagicMock()
    r.status_code = status
    r.json.return_value = payload
    r.content = content
    return r


class Router:
    def __init__(self, upstox=None, yahoo=None):
        self.upstox = upstox
        self.yahoo = yahoo
        self.calls = []

    async def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        if url.startswith(instruments.UPSTOX_NSE_MASTER_URL):
            return _resp(200, None, _gz(NSE_ROWS))
        if url.startswith(instruments.UPSTOX_BSE_MASTER_URL):
            return _resp(200, None, _gz(BSE_ROWS))
        if url.startswith(market.UPSTOX_QUOTES_URL):
            key = kwargs.get("params", {}).get("instrument_key")
            if callable(self.upstox):
                return self.upstox(key)
            return self.upstox if self.upstox is not None else _resp(503, None)
        if "finance.yahoo.com" in url:
            return self.yahoo if self.yahoo is not None else _resp(404, None)
        raise AssertionError(f"unexpected URL {url}")

    def quote_keys(self):
        return [kw["params"]["instrument_key"] for u, kw in self.calls if u.startswith(market.UPSTOX_QUOTES_URL)]


def _upstox_quote(key, symbol, price=1000.0, ts="2026-12-24T15:29:59.000+05:30", last_trade=None):
    exch = key.split("|")[0]
    row = {
        "ohlc": {"open": 990.0, "high": 1006.0, "low": 986.0, "close": 995.0},
        "timestamp": ts,
        "instrument_token": key,
        "symbol": symbol,
        "last_price": price,
        "net_change": 5.0,
    }
    if last_trade is not None:
        row["last_trade_time"] = last_trade
    return _resp(200, {"status": "success", "data": {f"{exch}:{symbol}": row}})


def _default_upstox(key):
    sym = {
        "INE040A01034": "HDFCBANK",
        "INE758T01015": "ETERNAL",
        "INE155A01022": "TMPV",
        "INE002A01018": "RELIANCE",
        "INE222B01012": "BSEONLYCO",
        "INE009A01021": "INFY",
    }.get(key.split("|")[1], "X")
    return _upstox_quote(key, sym)


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    for name in ("KITE_API_KEY", "KITE_ACCESS_TOKEN", "ZERODHA_API_KEY", "ZERODHA_ACCESS_TOKEN", "UPSTOX_EXTENDED_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("UPSTOX_ACCESS_TOKEN", "fake-upstox-token")
    market.clear_market_cache()
    yield
    market.clear_market_cache()


@pytest.fixture
def loaded():
    instruments.set_catalog_for_tests(NSE_ROWS, BSE_ROWS)


def _run(coro):
    return asyncio.run(coro)


# --- master -----------------------------------------------------------------


def test_unified_master_merges_nse_and_bse_by_isin():
    recs = instruments.build_unified_catalog(NSE_ROWS, BSE_ROWS)
    by_isin = {r["isin"]: r for r in recs}
    hdfc = by_isin["INE040A01034"]
    assert hdfc["nse_symbol"] == "HDFCBANK"
    assert hdfc["bse_code"] == "500180"
    assert hdfc["bse_symbol"] == "HDFCBANK"
    assert hdfc["nse_instrument_key"] == "NSE_EQ|INE040A01034"
    assert hdfc["bse_instrument_key"] == "BSE_EQ|INE040A01034"
    assert hdfc["exchanges"] == ["NSE", "BSE"]
    assert hdfc["name"] == "HDFC Bank Ltd."  # fuller BSE name preferred
    # Same ISIN, different BSE trading symbol -> still one merged record.
    trent = by_isin["INE849A01020"]
    assert trent["nse_symbol"] == "TRENT" and trent["bse_symbol"] == "DIFFSYM"
    # Non-equity rows (F&O, bonds, gilts, gold bonds) excluded.
    assert "INE053F08270" not in by_isin and "IN000231C026" not in by_isin
    assert "IN0020200010" not in by_isin


def test_bse_only_and_nse_only_records():
    recs = instruments.build_unified_catalog(NSE_ROWS, BSE_ROWS)
    by_isin = {r["isin"]: r for r in recs}
    bse_only = by_isin["INE222B01012"]
    assert bse_only["exchanges"] == ["BSE"]
    assert bse_only["nse_symbol"] is None and bse_only["nse_instrument_key"] is None
    assert bse_only["bse_code"] == "512345"
    nse_only = by_isin["INE111A01011"]
    assert nse_only["exchanges"] == ["NSE"] and nse_only["bse_code"] is None
    idfc = by_isin["INE092T01019"]
    assert idfc["exchanges"] == ["NSE"]


def test_lookup_by_symbol_code_suffix_isin_alias_and_name(loaded):
    assert instruments.lookup_instrument("HDFCBANK")["isin"] == "INE040A01034"
    assert instruments.lookup_instrument("500180")["nse_symbol"] == "HDFCBANK"
    assert instruments.lookup_instrument("500209")["requested_exchange"] == "BSE"
    assert instruments.lookup_instrument("RELIANCE.BO")["requested_exchange"] == "BSE"
    assert instruments.lookup_instrument("reliance.ns")["requested_exchange"] == "NSE"
    assert instruments.lookup_instrument("INE009A01021")["nse_symbol"] == "INFY"
    assert instruments.lookup_instrument("DIFFSYM")["nse_symbol"] == "TRENT"
    z = instruments.lookup_instrument("ZOMATO")
    assert z["nse_symbol"] == "ETERNAL" and z["alias_of"] == "ZOMATO"
    for old in ("TATAMOTORS", "TATAMOTOR"):
        assert instruments.lookup_instrument(old)["nse_symbol"] == "TMPV"
    assert instruments.lookup_instrument("TMPV")["bse_code"] == "500570"
    assert instruments.lookup_instrument("TMCV")["bse_code"] == "544569"
    for old in ("LTIM", "LTI", "MINDTREE"):
        assert instruments.lookup_instrument(old)["nse_symbol"] == "LTM"
    assert instruments.lookup_instrument("HDFC")["nse_symbol"] == "HDFCBANK"
    assert instruments.lookup_instrument("IDFC")["nse_symbol"] == "IDFCFIRSTB"
    assert instruments.lookup_instrument("Infosys")["nse_symbol"] == "INFY"
    assert instruments.lookup_instrument("BSE Only Microcap")["bse_code"] == "512345"
    bse_only = instruments.lookup_instrument("BSEONLYCO")
    assert bse_only["exchanges"] == ["BSE"]
    assert instruments.lookup_instrument("NOTAREALTICKERXYZ") is None


def test_search_ranks_and_handles_aliases(loaded):
    assert instruments.search_instruments("infosys")[0]["symbol"] == "INFY"
    z = instruments.search_instruments("zomato")[0]
    assert z["symbol"] == "ETERNAL" and z["matched_alias"] == "ZOMATO"
    assert instruments.search_instruments("500180")[0]["symbol"] == "HDFCBANK"
    assert instruments.search_instruments("trent")[0]["symbol"] == "TRENT"
    bse_only = instruments.search_instruments("microcap")[0]
    assert bse_only["symbol"] == "BSEONLYCO" and bse_only["exchange_label"] == "BSE only"
    assert instruments.search_instruments("") == []


# --- quotes -----------------------------------------------------------------


def test_zomato_alias_quotes_eternal_on_nse(loaded, monkeypatch):
    monkeypatch.setattr(market, "_now_ist", lambda: SUNDAY_NOON)
    router = Router(upstox=_default_upstox)
    q = _run(market.fetch_nse_quote("ZOMATO", http_client=router))
    assert router.quote_keys() == ["NSE_EQ|INE758T01015"]
    assert q["symbol"] == "ETERNAL.NS"
    assert q["alias_of"] == "ZOMATO"
    assert q["exchange"] == "NSE"
    assert q["live"] is False  # Sunday: market closed, last close (v11.8 honesty)


def test_tatamotors_alias_quotes_tmpv(loaded):
    router = Router(upstox=_default_upstox)
    q = _run(market.fetch_nse_quote("TATAMOTORS", http_client=router))
    assert router.quote_keys() == ["NSE_EQ|INE155A01022"]
    assert q["symbol"] == "TMPV.NS"
    assert q["alias_of"] == "TATAMOTORS"


def test_bse_scrip_code_and_bo_suffix_quote_from_bse(loaded):
    router = Router(upstox=_default_upstox)
    q = _run(market.fetch_nse_quote("500180", http_client=router))
    assert router.quote_keys() == ["BSE_EQ|INE040A01034"]
    assert q["exchange"] == "BSE"
    assert q["symbol"] == "HDFCBANK.BO"
    assert "BSE" in q["freshness_label"] and "NSE" not in q["freshness_label"]
    assert q["source"] == "Upstox (BSE)"

    market.clear_market_cache()
    instruments.set_catalog_for_tests(NSE_ROWS, BSE_ROWS)
    router = Router(upstox=_default_upstox)
    q = _run(market.fetch_nse_quote("RELIANCE.BO", http_client=router))
    assert router.quote_keys() == ["BSE_EQ|INE002A01018"]
    assert q["exchange"] == "BSE" and q["symbol"] == "RELIANCE.BO"


def test_bse_only_stock_quotes_from_bse(loaded):
    router = Router(upstox=_default_upstox)
    q = _run(market.fetch_nse_quote("BSEONLYCO", http_client=router))
    assert router.quote_keys() == ["BSE_EQ|INE222B01012"]
    assert q["exchange"] == "BSE"
    assert q["symbol"] == "BSEONLYCO.BO"
    assert q["company"] == "BSE Only Microcap Limited"


def test_company_name_lookup_quotes(loaded):
    router = Router(upstox=_default_upstox)
    q = _run(market.fetch_nse_quote("Infosys", http_client=router))
    assert router.quote_keys() == ["NSE_EQ|INE009A01021"]
    assert q["symbol"] == "INFY.NS"


def test_weekend_quote_shows_last_close_not_live(loaded, monkeypatch):
    monkeypatch.setattr(market, "_now_ist", lambda: SUNDAY_NOON)
    router = Router(upstox=_default_upstox)
    q = _run(market.fetch_nse_quote("HDFCBANK", http_client=router))
    assert q["is_realtime"] is False
    assert q["freshness_label"] == "NSE (Last close · 24 Dec)"
    assert q["market_state"] == "CLOSED"
    assert "24 Dec 2026" in q["as_of_ist"]


def test_market_hours_quote_is_live(loaded, monkeypatch):
    monkeypatch.setattr(market, "_now_ist", lambda: MONDAY_NOON)
    router = Router(upstox=lambda key: _upstox_quote(key, "HDFCBANK", ts="2026-12-28T11:45:00.000+05:30"))
    q = _run(market.fetch_nse_quote("HDFCBANK", http_client=router))
    assert q["is_realtime"] is True
    assert q["freshness_label"] == "Live NSE (Upstox)"

    market.clear_market_cache()
    instruments.set_catalog_for_tests(NSE_ROWS, BSE_ROWS)
    router = Router(upstox=lambda key: _upstox_quote(key, "HDFCBANK", ts="2026-12-28T11:45:00.000+05:30"))
    q = _run(market.fetch_nse_quote("500180", http_client=router))
    assert q["is_realtime"] is True
    assert q["freshness_label"] == "Live BSE (Upstox)"


def test_after_hours_and_stale_trade_timestamp(loaded, monkeypatch):
    monkeypatch.setattr(market, "_now_ist", lambda: MONDAY_EVENING)
    router = Router(upstox=lambda key: _upstox_quote(key, "HDFCBANK", ts="2026-12-28T15:29:00.000+05:30"))
    q = _run(market.fetch_nse_quote("HDFCBANK", http_client=router))
    assert q["is_realtime"] is False
    assert q["freshness_label"] == "NSE (Last close · 28 Dec)"

    # Session open by clock, but broker timestamp is from a previous session (holiday) -> not live.
    market.clear_market_cache()
    instruments.set_catalog_for_tests(NSE_ROWS, BSE_ROWS)
    monkeypatch.setattr(market, "_now_ist", lambda: MONDAY_NOON)
    router = Router(upstox=lambda key: _upstox_quote(key, "HDFCBANK", ts="2026-12-24T15:29:00.000+05:30"))
    q = _run(market.fetch_nse_quote("HDFCBANK", http_client=router))
    assert q["is_realtime"] is False
    assert q["freshness_label"] == "NSE (Last close · 24 Dec)"


def test_broker_freshness_without_timestamp():
    assert market.broker_freshness("NSE", "Upstox", None, SUNDAY_NOON) == (False, "NSE (Market closed)")
    assert market.broker_freshness("BSE", "Upstox", None, MONDAY_NOON) == (True, "Live BSE (Upstox)")


def test_unknown_ticker_response(loaded):
    router = Router(upstox=_resp(200, {"status": "success", "data": {}}), yahoo=_resp(404, None))
    q = _run(market.fetch_nse_quote("NOTAREALTICKERXYZ", http_client=router))
    assert q["status"] == "unknown_ticker"
    assert "Ticker not found in NSE/BSE master" in q["note"]
    assert q["live"] is False
    assert router.quote_keys() == []


def test_search_endpoint(loaded):
    client = TestClient(app)
    r = client.get("/api/instruments/search", params={"q": "zomato"})
    assert r.status_code == 200
    d = r.json()
    assert d["results"][0]["symbol"] == "ETERNAL"
    assert d["universe"]["total"] == len(instruments.build_unified_catalog(NSE_ROWS, BSE_ROWS))
    r = client.get("/api/instruments/search", params={"q": "500180", "limit": 3})
    assert r.json()["results"][0]["bse_code"] == "500180"
    assert client.get("/api/market/NOTAREALTICKERXYZ").status_code == 200


# --- concall resolver ---------------------------------------------------------


def test_concall_resolver_uses_unified_master(loaded, monkeypatch):
    monkeypatch.setattr(lcf, "_http_get", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no network")))
    assert lcf._resolve_bse_scrip("BSEONLYCO") == ("512345", "BSE Only Microcap Limited")
    assert lcf._resolve_bse_scrip("TMPV")[0] == "500570"
    assert lcf._resolve_bse_scrip("512345")[0] == "512345"
    assert lcf.normalize_concall_symbol("TATAMOTORS") == ("TATAMOTORS", "TMPV")
    assert lcf.normalize_concall_symbol("zomato") == ("ZOMATO", "ETERNAL")
