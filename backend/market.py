"""NSE market quotes for Bhav.

Source priority (each step falls through silently to the next, never raising):
  1. Zerodha Kite REST  GET https://api.kite.trade/quote (NSE:SYMBOL keys) when
     KITE_API_KEY/ZERODHA_API_KEY + KITE_ACCESS_TOKEN/ZERODHA_ACCESS_TOKEN are set.
  2. Upstox REST GET https://api.upstox.com/v2/market-quote/quotes (NSE_EQ|ISIN keys,
     resolved from Upstox's public BOD instrument master) when UPSTOX_ACCESS_TOKEN or
     UPSTOX_EXTENDED_TOKEN is set.
  3. Yahoo Finance public v8 chart API (.NS), ~15 minutes delayed during NSE hours.

Broker access tokens expire daily, so a 401/403 (or Kite TokenException) puts that broker
on a short cool-down and the quote is served from the next source instead.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import gzip
import json
import logging
import os
import re
import time
from typing import Any
from urllib.parse import quote

import httpx

logger = logging.getLogger(__name__)

IST = timezone(timedelta(hours=5, minutes=30))
CACHE_TTL_SECONDS = 300.0  # Yahoo (~15m delayed) quotes
REALTIME_CACHE_TTL_SECONDS = 15.0  # Kite / Upstox quotes
REFRESH_FLOOR_SECONDS = 15.0  # anti-abuse floor: ?refresh=1 never re-hits a provider within 15s per symbol
REQUEST_TIMEOUT_SECONDS = 4.0
BROKER_TIMEOUT_SECONDS = 3.0
BROKER_AUTH_COOLDOWN_SECONDS = 300.0  # after 401/403, skip that broker for 5 minutes
BROKER_ERROR_COOLDOWN_SECONDS = 30.0  # after network/5xx errors, skip that broker briefly
UPSTOX_MASTER_TTL_SECONDS = 12 * 3600.0
UPSTOX_MASTER_RETRY_SECONDS = 600.0

KITE_QUOTE_URL = "https://api.kite.trade/quote"
UPSTOX_QUOTES_URL = "https://api.upstox.com/v2/market-quote/quotes"
UPSTOX_NSE_MASTER_URL = "https://assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz"

SOURCE_KITE = "Zerodha Kite (NSE)"
SOURCE_UPSTOX = "Upstox (NSE)"
SOURCE_YAHOO = "Yahoo Finance (NSE)"
LABEL_KITE = "Live NSE (Kite)"
LABEL_UPSTOX = "Live NSE (Upstox)"
LABEL_YAHOO_DELAYED = "NSE (~15m delayed)"
LABEL_YAHOO_CLOSE = "NSE (Last close)"

FILING_TO_SYMBOL: dict[str, tuple[str, str]] = {
    "hdfc_bank_q2_fy27": ("HDFCBANK.NS", "HDFC Bank"),
    "reliance_q2_fy27": ("RELIANCE.NS", "Reliance Industries"),
    "icici_bank_q2_fy27": ("ICICIBANK.NS", "ICICI Bank"),
    "bharti_airtel_q2_fy27": ("BHARTIARTL.NS", "Bharti Airtel"),
    "wipro_q2_fy27": ("WIPRO.NS", "Wipro"),
}

SYMBOL_TO_FILING: dict[str, tuple[str, str]] = {
    sym: (fid, name) for fid, (sym, name) in FILING_TO_SYMBOL.items()
}

TICKER_RE = re.compile(r"^[A-Z0-9&-]{1,20}(\.NS|\.BO)?$")

_QUOTE_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
# broker name -> monotonic time until which the broker is skipped
_BROKER_COOLDOWN_UNTIL: dict[str, float] = {}
# Upstox NSE instrument master: trading_symbol -> ISIN
_UPSTOX_ISIN_MAP: dict[str, str] = {}
_UPSTOX_ISIN_MAP_LOADED_AT: float | None = None
_UPSTOX_ISIN_MAP_FAILED_AT: float | None = None
_UPSTOX_ISIN_LOCK: asyncio.Lock | None = None


def clear_market_cache() -> None:
    """Clear the in-memory quote TTL cache, broker cool-downs and ISIN map (useful for tests)."""
    global _UPSTOX_ISIN_MAP_LOADED_AT, _UPSTOX_ISIN_MAP_FAILED_AT
    _QUOTE_CACHE.clear()
    _BROKER_COOLDOWN_UNTIL.clear()
    _UPSTOX_ISIN_MAP.clear()
    _UPSTOX_ISIN_MAP_LOADED_AT = None
    _UPSTOX_ISIN_MAP_FAILED_AT = None


def resolve_market_symbol(symbol_or_filing_id: str) -> tuple[str, str | None, str | None]:
    """Validate and normalize a filing_id or NSE/BSE ticker.

    Returns (normalized_symbol, filing_id_or_none, known_company_name_or_none).
    Raises ValueError on invalid input.
    """
    raw = (symbol_or_filing_id or "").strip()
    if not raw or len(raw) > 80:
        raise ValueError("Invalid ticker or filing ID.")

    low = raw.lower()
    if low in FILING_TO_SYMBOL:
        sym, company = FILING_TO_SYMBOL[low]
        return sym, low, company

    upper = raw.upper()
    if not TICKER_RE.match(upper):
        raise ValueError(
            "Invalid NSE ticker format. Use letters, digits, '&', or '-' (e.g., HDFCBANK, RELIANCE.NS, M&M)."
        )

    if not upper.endswith((".NS", ".BO")):
        upper = f"{upper}.NS"

    if upper in SYMBOL_TO_FILING:
        fid, company = SYMBOL_TO_FILING[upper]
        return upper, fid, company

    return upper, None, None


def _format_ist_timestamp(epoch_seconds: Any) -> str | None:
    if epoch_seconds is None:
        return None
    try:
        dt = datetime.fromtimestamp(float(epoch_seconds), tz=IST)
        hour_12 = dt.strftime("%I").lstrip("0") or "12"
        return f"{dt.day} {dt.strftime('%b %Y')}, {hour_12}:{dt.strftime('%M %p')} IST"
    except Exception:
        return None


def _format_ist_datetime(dt: datetime) -> str:
    dt = dt.astimezone(IST)
    hour_12 = dt.strftime("%I").lstrip("0") or "12"
    return f"{dt.day} {dt.strftime('%b %Y')}, {hour_12}:{dt.strftime('%M %p')} IST"


def _parse_broker_timestamp(value: Any) -> str | None:
    """Parse Kite ('YYYY-MM-DD HH:MM:SS', IST) or Upstox (ISO-8601 with offset) timestamps."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        v = float(value)
        if v > 1e11:  # epoch milliseconds
            v /= 1000.0
        return _format_ist_timestamp(v)
    text = str(value).strip()
    if text.isdigit():
        return _parse_broker_timestamp(int(text))
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=IST)
    return _format_ist_datetime(dt)


def _safe_round(value: Any, digits: int = 2) -> float | None:
    if value is None:
        return None
    try:
        num = float(value)
        if num != num:  # NaN guard
            return None
        return round(num, digits)
    except (TypeError, ValueError):
        return None


def _now_ist() -> datetime:
    return datetime.now(tz=IST)


def is_nse_session_open(now_ist: datetime | None = None) -> bool:
    """True during the NSE cash session (Mon-Fri 09:15-15:30 IST). Exchange holidays not modelled."""
    now_ist = now_ist or _now_ist()
    if now_ist.weekday() >= 5:
        return False
    minutes = now_ist.hour * 60 + now_ist.minute
    return (9 * 60 + 15) <= minutes <= (15 * 60 + 30)


def _yahoo_freshness_label() -> str:
    return LABEL_YAHOO_DELAYED if is_nse_session_open() else LABEL_YAHOO_CLOSE


def _split_symbol(symbol: str) -> tuple[str, str]:
    """'HDFCBANK.NS' -> ('HDFCBANK', 'NSE'); 'TCS.BO' -> ('TCS', 'BSE')."""
    if symbol.endswith(".BO"):
        return symbol[:-3], "BSE"
    if symbol.endswith(".NS"):
        return symbol[:-3], "NSE"
    return symbol, "NSE"


def _unavailable_payload(
    symbol: str,
    filing_id: str | None,
    company: str | None,
    note: str = "Live NSE quote temporarily unavailable",
) -> dict[str, Any]:
    return {
        "symbol": symbol,
        "filing_id": filing_id,
        "company": company or symbol.replace(".NS", "").replace(".BO", ""),
        "price_inr": None,
        "prev_close_inr": None,
        "change_inr": None,
        "change_pct": None,
        "day_high_inr": None,
        "day_low_inr": None,
        "week52_high_inr": None,
        "week52_low_inr": None,
        "market_state": "UNAVAILABLE",
        "as_of_ist": None,
        "source": SOURCE_YAHOO,
        "live": False,
        "is_realtime": False,
        "freshness_label": "NSE quote unavailable",
        "note": note,
    }


def _parse_yahoo_chart_payload(
    data: dict[str, Any],
    *,
    symbol: str,
    filing_id: str | None,
    known_company: str | None,
) -> dict[str, Any] | None:
    chart = data.get("chart") or {}
    results = chart.get("result") or []
    if not results or not isinstance(results[0], dict):
        return None

    meta = results[0].get("meta") or {}
    price = _safe_round(meta.get("regularMarketPrice"))
    if price is None or price <= 0:
        return None

    prev_close = _safe_round(meta.get("chartPreviousClose") or meta.get("previousClose"))
    change_inr = _safe_round(meta.get("fulldayChange"))
    if change_inr is None and prev_close is not None:
        change_inr = round(price - prev_close, 2)

    change_pct = _safe_round(meta.get("fulldayChangePercent") or meta.get("regularMarketChangePercent"))
    if change_pct is None and change_inr is not None and prev_close and prev_close > 0:
        change_pct = round((change_inr / prev_close) * 100.0, 2)

    day_high = _safe_round(meta.get("regularMarketDayHigh"))
    day_low = _safe_round(meta.get("regularMarketDayLow"))
    w52_high = _safe_round(meta.get("fiftyTwoWeekHigh"))
    w52_low = _safe_round(meta.get("fiftyTwoWeekLow"))

    as_of_ist = _format_ist_timestamp(meta.get("regularMarketTime"))
    in_nse_hours = is_nse_session_open()
    market_state = str(meta.get("marketState") or ("REGULAR" if in_nse_hours else "CLOSED")).upper()

    company = (
        known_company
        or str(meta.get("shortName") or "").strip()
        or str(meta.get("longName") or "").strip()
        or symbol.replace(".NS", "").replace(".BO", "")
    )

    return {
        "symbol": str(meta.get("symbol") or symbol),
        "filing_id": filing_id,
        "company": company,
        "price_inr": price,
        "prev_close_inr": prev_close,
        "change_inr": change_inr,
        "change_pct": change_pct,
        "day_high_inr": day_high,
        "day_low_inr": day_low,
        "week52_high_inr": w52_high,
        "week52_low_inr": w52_low,
        "market_state": market_state,
        "as_of_ist": as_of_ist,
        "source": SOURCE_YAHOO,
        "live": True,
        "is_realtime": False,
        "freshness_label": _yahoo_freshness_label(),
    }


# ---------------------------------------------------------------------------
# Broker credentials (read from environment only; never logged)
# ---------------------------------------------------------------------------


def _env_first(*names: str) -> str:
    for name in names:
        val = (os.environ.get(name) or "").strip()
        if val:
            return val
    return ""


def _kite_credentials() -> tuple[str, str] | None:
    api_key = _env_first("KITE_API_KEY", "ZERODHA_API_KEY")
    access_token = _env_first("KITE_ACCESS_TOKEN", "ZERODHA_ACCESS_TOKEN")
    if api_key and access_token:
        return api_key, access_token
    return None


def _upstox_token() -> str:
    return _env_first("UPSTOX_ACCESS_TOKEN", "UPSTOX_EXTENDED_TOKEN")


def _broker_available(name: str) -> bool:
    until = _BROKER_COOLDOWN_UNTIL.get(name)
    return until is None or time.monotonic() >= until


def _broker_cooldown(name: str, seconds: float, reason: str) -> None:
    _BROKER_COOLDOWN_UNTIL[name] = time.monotonic() + seconds
    logger.info("Market quote: %s unavailable (%s); falling back for %.0fs", name, reason, seconds)


def _is_auth_failure(status_code: int, body: Any) -> bool:
    if status_code in (401, 403):
        return True
    if isinstance(body, dict) and str(body.get("error_type") or "") in ("TokenException", "PermissionException"):
        return True
    return False


def _broker_payload(
    *,
    symbol: str,
    filing_id: str | None,
    known_company: str | None,
    price: float,
    prev_close: float | None,
    change_inr: float | None,
    day_high: float | None,
    day_low: float | None,
    as_of_ist: str | None,
    source: str,
    label: str,
) -> dict[str, Any]:
    if change_inr is None and prev_close is not None:
        change_inr = round(price - prev_close, 2)
    change_pct = None
    if change_inr is not None and prev_close and prev_close > 0:
        change_pct = round((change_inr / prev_close) * 100.0, 2)
    return {
        "symbol": symbol,
        "filing_id": filing_id,
        "company": known_company or _split_symbol(symbol)[0],
        "price_inr": price,
        "prev_close_inr": prev_close,
        "change_inr": change_inr,
        "change_pct": change_pct,
        "day_high_inr": day_high,
        "day_low_inr": day_low,
        "week52_high_inr": None,
        "week52_low_inr": None,
        "market_state": "REGULAR" if is_nse_session_open() else "CLOSED",
        "as_of_ist": as_of_ist,
        "source": source,
        "live": True,
        "is_realtime": True,
        "freshness_label": label,
    }


# ---------------------------------------------------------------------------
# Zerodha Kite
# ---------------------------------------------------------------------------


async def _fetch_kite_quote(
    client: httpx.AsyncClient,
    *,
    symbol: str,
    filing_id: str | None,
    known_company: str | None,
) -> dict[str, Any] | None:
    creds = _kite_credentials()
    if creds is None or not _broker_available("kite"):
        return None
    api_key, access_token = creds
    bare, exchange = _split_symbol(symbol)
    kite_key = f"{exchange}:{bare}"
    headers = {
        "X-Kite-Version": "3",
        "Authorization": f"token {api_key}:{access_token}",
    }
    try:
        resp = await client.get(
            KITE_QUOTE_URL,
            params={"i": kite_key},
            headers=headers,
            timeout=BROKER_TIMEOUT_SECONDS,
        )
        try:
            body = resp.json()
        except Exception:
            body = None
        if resp.status_code != 200:
            if _is_auth_failure(resp.status_code, body):
                _broker_cooldown("kite", BROKER_AUTH_COOLDOWN_SECONDS, f"auth HTTP {resp.status_code}")
            elif resp.status_code == 429 or resp.status_code >= 500:
                _broker_cooldown("kite", BROKER_ERROR_COOLDOWN_SECONDS, f"HTTP {resp.status_code}")
            return None
        if not isinstance(body, dict) or body.get("status") not in (None, "success"):
            return None
        data = body.get("data") or {}
        row = data.get(kite_key) if isinstance(data, dict) else None
        if not isinstance(row, dict):
            return None
        price = _safe_round(row.get("last_price"))
        if price is None or price <= 0:
            return None
        ohlc = row.get("ohlc") if isinstance(row.get("ohlc"), dict) else {}
        # Kite's ohlc.close is the previous trading day's close.
        prev_close = _safe_round(ohlc.get("close"))
        if prev_close is not None and prev_close <= 0:
            prev_close = None
        return _broker_payload(
            symbol=symbol,
            filing_id=filing_id,
            known_company=known_company,
            price=price,
            prev_close=prev_close,
            change_inr=None,
            day_high=_safe_round(ohlc.get("high")),
            day_low=_safe_round(ohlc.get("low")),
            as_of_ist=_parse_broker_timestamp(row.get("timestamp") or row.get("last_trade_time")),
            source=SOURCE_KITE,
            label=LABEL_KITE,
        )
    except Exception as exc:  # network errors, timeouts
        _broker_cooldown("kite", BROKER_ERROR_COOLDOWN_SECONDS, type(exc).__name__)
        return None


# ---------------------------------------------------------------------------
# Upstox
# ---------------------------------------------------------------------------


def _parse_upstox_master(content: bytes) -> dict[str, str]:
    raw = gzip.decompress(content) if content[:2] == b"\x1f\x8b" else content
    rows = json.loads(raw.decode("utf-8"))
    mapping: dict[str, str] = {}
    if not isinstance(rows, list):
        return mapping
    for row in rows:
        if not isinstance(row, dict):
            continue
        if str(row.get("segment") or "") != "NSE_EQ" or str(row.get("instrument_type") or "") != "EQ":
            continue
        sym = str(row.get("trading_symbol") or "").upper().strip()
        isin = str(row.get("isin") or "").strip()
        if sym and isin:
            mapping.setdefault(sym, isin)
    return mapping


def _upstox_master_fresh(now: float) -> bool:
    return (
        _UPSTOX_ISIN_MAP_LOADED_AT is not None
        and now - _UPSTOX_ISIN_MAP_LOADED_AT < UPSTOX_MASTER_TTL_SECONDS
    )


async def _upstox_isin_for(client: httpx.AsyncClient, bare_symbol: str) -> str | None:
    global _UPSTOX_ISIN_MAP_LOADED_AT, _UPSTOX_ISIN_MAP_FAILED_AT, _UPSTOX_ISIN_LOCK
    if not _upstox_master_fresh(time.monotonic()):
        recently_failed = (
            _UPSTOX_ISIN_MAP_FAILED_AT is not None
            and time.monotonic() - _UPSTOX_ISIN_MAP_FAILED_AT < UPSTOX_MASTER_RETRY_SECONDS
        )
        if not (recently_failed and _UPSTOX_ISIN_MAP):
            if _UPSTOX_ISIN_LOCK is None:
                _UPSTOX_ISIN_LOCK = asyncio.Lock()
            async with _UPSTOX_ISIN_LOCK:
                if not _upstox_master_fresh(time.monotonic()):
                    try:
                        resp = await client.get(UPSTOX_NSE_MASTER_URL, timeout=10.0)
                        mapping = _parse_upstox_master(resp.content) if resp.status_code == 200 else {}
                        if mapping:
                            _UPSTOX_ISIN_MAP.clear()
                            _UPSTOX_ISIN_MAP.update(mapping)
                            _UPSTOX_ISIN_MAP_LOADED_AT = time.monotonic()
                            _UPSTOX_ISIN_MAP_FAILED_AT = None
                        else:
                            _UPSTOX_ISIN_MAP_FAILED_AT = time.monotonic()
                    except Exception as exc:
                        _UPSTOX_ISIN_MAP_FAILED_AT = time.monotonic()
                        logger.info(
                            "Market quote: Upstox instrument master unavailable (%s)", type(exc).__name__
                        )
    return _UPSTOX_ISIN_MAP.get(bare_symbol.upper())


async def _fetch_upstox_quote(
    client: httpx.AsyncClient,
    *,
    symbol: str,
    filing_id: str | None,
    known_company: str | None,
) -> dict[str, Any] | None:
    token = _upstox_token()
    if not token or not _broker_available("upstox"):
        return None
    bare, exchange = _split_symbol(symbol)
    if exchange != "NSE":
        return None
    isin = await _upstox_isin_for(client, bare)
    if not isin:
        return None
    instrument_key = f"NSE_EQ|{isin}"
    headers = {
        "Accept": "application/json",
        "Authorization": f"Bearer {token}",
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    }
    try:
        resp = await client.get(
            UPSTOX_QUOTES_URL,
            params={"instrument_key": instrument_key},
            headers=headers,
            timeout=BROKER_TIMEOUT_SECONDS,
        )
        try:
            body = resp.json()
        except Exception:
            body = None
        if resp.status_code != 200:
            if _is_auth_failure(resp.status_code, body):
                _broker_cooldown("upstox", BROKER_AUTH_COOLDOWN_SECONDS, f"auth HTTP {resp.status_code}")
            elif resp.status_code == 429 or resp.status_code >= 500:
                _broker_cooldown("upstox", BROKER_ERROR_COOLDOWN_SECONDS, f"HTTP {resp.status_code}")
            return None
        if not isinstance(body, dict):
            return None
        data = body.get("data") or {}
        if not isinstance(data, dict) or not data:
            return None
        row = data.get(f"NSE_EQ:{bare}")
        if not isinstance(row, dict):
            # Response keys are 'NSE_EQ:SYMBOL'; fall back to matching instrument_token / symbol.
            for candidate in data.values():
                if isinstance(candidate, dict) and (
                    candidate.get("instrument_token") == instrument_key
                    or str(candidate.get("symbol") or "").upper() == bare.upper()
                ):
                    row = candidate
                    break
        if not isinstance(row, dict):
            return None
        price = _safe_round(row.get("last_price"))
        if price is None or price <= 0:
            return None
        ohlc = row.get("ohlc") if isinstance(row.get("ohlc"), dict) else {}
        net_change = _safe_round(row.get("net_change"))
        prev_close: float | None
        if net_change is not None:
            prev_close = round(price - net_change, 2)
        else:
            prev_close = _safe_round(ohlc.get("close"))
        if prev_close is not None and prev_close <= 0:
            prev_close = None
            net_change = None
        return _broker_payload(
            symbol=symbol,
            filing_id=filing_id,
            known_company=known_company,
            price=price,
            prev_close=prev_close,
            change_inr=net_change,
            day_high=_safe_round(ohlc.get("high")),
            day_low=_safe_round(ohlc.get("low")),
            as_of_ist=_parse_broker_timestamp(row.get("timestamp") or row.get("last_trade_time")),
            source=SOURCE_UPSTOX,
            label=LABEL_UPSTOX,
        )
    except Exception as exc:
        _broker_cooldown("upstox", BROKER_ERROR_COOLDOWN_SECONDS, type(exc).__name__)
        return None


# ---------------------------------------------------------------------------
# Yahoo Finance (fallback)
# ---------------------------------------------------------------------------


async def _fetch_yahoo_quote(
    client: httpx.AsyncClient,
    *,
    symbol: str,
    filing_id: str | None,
    known_company: str | None,
) -> dict[str, Any] | None:
    encoded = quote(symbol, safe=".")
    urls = [
        f"https://query1.finance.yahoo.com/v8/finance/chart/{encoded}?interval=1d&range=5d",
        f"https://query2.finance.yahoo.com/v8/finance/chart/{encoded}?interval=1d&range=5d",
    ]
    headers = {"User-Agent": "Mozilla/5.0 (compatible; Bhav/1.0)"}
    data: dict[str, Any] | None = None
    try:
        for url in urls:
            resp = await client.get(url, headers=headers, timeout=REQUEST_TIMEOUT_SECONDS)
            if resp.status_code == 200:
                data = resp.json()
                break
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    try:
        return _parse_yahoo_chart_payload(data, symbol=symbol, filing_id=filing_id, known_company=known_company)
    except Exception:
        return None


def _cache_ttl_for(payload: dict[str, Any]) -> float:
    return REALTIME_CACHE_TTL_SECONDS if payload.get("is_realtime") else CACHE_TTL_SECONDS


async def _fetch_with_client(
    client: httpx.AsyncClient,
    *,
    symbol: str,
    filing_id: str | None,
    known_company: str | None,
) -> dict[str, Any] | None:
    for fetcher in (_fetch_kite_quote, _fetch_upstox_quote):
        try:
            result = await fetcher(client, symbol=symbol, filing_id=filing_id, known_company=known_company)
        except Exception:  # defensive: a broker bug must never break the quote
            result = None
        if result is not None:
            return result
    return await _fetch_yahoo_quote(client, symbol=symbol, filing_id=filing_id, known_company=known_company)


async def fetch_nse_quote(
    symbol_or_filing_id: str,
    *,
    http_client: httpx.AsyncClient | None = None,
    refresh: bool = False,
) -> dict[str, Any]:
    """Fetch an NSE quote: Zerodha Kite -> Upstox -> Yahoo Finance, with TTL cache.

    Real-time broker quotes are cached for 15s, Yahoo quotes for 5 minutes.
    refresh=True bypasses the TTL, but never re-fetches a symbol whose cached quote is
    younger than REFRESH_FLOOR_SECONDS (15s anti-abuse floor).
    """
    symbol, filing_id, known_company = resolve_market_symbol(symbol_or_filing_id)

    now = time.monotonic()
    cached = _QUOTE_CACHE.get(symbol)
    if cached is not None:
        age = now - cached[0]
        if refresh:
            if age < REFRESH_FLOOR_SECONDS:
                return dict(cached[1])
        elif age < _cache_ttl_for(cached[1]):
            return dict(cached[1])

    kwargs: dict[str, Any] = dict(symbol=symbol, filing_id=filing_id, known_company=known_company)
    try:
        if http_client is not None:
            parsed = await _fetch_with_client(http_client, **kwargs)
        else:
            async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT_SECONDS, follow_redirects=True) as client:
                parsed = await _fetch_with_client(client, **kwargs)
    except Exception:
        parsed = None

    if parsed is None:
        # Serve the last good cached quote (if any) rather than an error.
        if cached is not None and cached[1].get("live"):
            return dict(cached[1])
        return _unavailable_payload(symbol, filing_id, known_company)

    _QUOTE_CACHE[symbol] = (time.monotonic(), parsed)
    return dict(parsed)
