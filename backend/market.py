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

from backend import instruments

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
# Company-name lookups ("Infosys", "HDFC Bank", "Tata Motors") are allowed too.
NAME_RE = re.compile(r"^[A-Z0-9&.,'()\- ]{2,60}$")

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
    instruments.clear_instrument_cache()


def resolve_market_symbol(symbol_or_filing_id: str) -> tuple[str, str | None, str | None]:
    """Validate and normalize a filing_id or NSE/BSE ticker.

    Returns (normalized_symbol, filing_id_or_none, known_company_name_or_none).
    Raises ValueError on invalid input.
    """
    raw = (symbol_or_filing_id or "").strip()
    if not raw or len(raw) > 80:
        raise ValueError("Invalid ticker or filing ID.")

    # v11.9: on-demand BSE filing ids look like "live_eternal"; resolve them to the ticker.
    if raw.lower().startswith("live_") and len(raw) > 5:
        raw = raw[5:].strip()
        if not raw:
            raise ValueError("Invalid ticker or filing ID.")

    low = raw.lower()
    if low in FILING_TO_SYMBOL:
        sym, company = FILING_TO_SYMBOL[low]
        return sym, low, company

    upper = re.sub(r"\s+", " ", raw.upper())
    if not TICKER_RE.match(upper):
        if " " in upper and NAME_RE.match(upper):
            return upper, None, None  # company name; resolved against the NSE+BSE master
        raise ValueError(
            "Invalid NSE/BSE ticker format. Use letters, digits, '&', or '-' (e.g., HDFCBANK, RELIANCE.NS, 500180, M&M)."
        )

    if not upper.endswith((".NS", ".BO")):
        # A bare 6-digit number is a BSE scrip code (e.g. 500180 = HDFC Bank on BSE).
        upper = f"{upper}.BO" if (upper.isdigit() and len(upper) == 6) else f"{upper}.NS"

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


_YAHOO_LAST_TRADE: dict[str, Any] = {"dt": None}


def _yahoo_freshness_label(exchange: str = "NSE") -> str:
    if is_nse_session_open():
        label = LABEL_YAHOO_DELAYED
    elif _YAHOO_LAST_TRADE.get("dt") is not None:
        d = _YAHOO_LAST_TRADE["dt"]
        now = _now_ist()
        day = f"{d.day} {d.strftime('%b')}" + (f" {d.year}" if d.year != now.year else "")
        label = f"NSE (Last close · {day})"
    else:
        label = LABEL_YAHOO_CLOSE
    return label if exchange == "NSE" else label.replace("NSE", exchange, 1)


def _split_symbol(symbol: str) -> tuple[str, str]:
    """'HDFCBANK.NS' -> ('HDFCBANK', 'NSE'); 'TCS.BO' -> ('TCS', 'BSE')."""
    if symbol.endswith(".BO"):
        return symbol[:-3], "BSE"
    if symbol.endswith(".NS"):
        return symbol[:-3], "NSE"
    return symbol, "NSE"


def _bare_display(symbol: str) -> str:
    return symbol[:-3] if symbol.endswith((".NS", ".BO")) else symbol


# ---------------------------------------------------------------------------
# Unified NSE + BSE instrument resolution (v11.5)
# ---------------------------------------------------------------------------


def _resolve_instrument(symbol: str) -> dict[str, Any] | None:
    """Look up the normalized symbol in the unified NSE+BSE master (no network if not loaded)."""
    try:
        return instruments.lookup_instrument(symbol, load=False)
    except Exception:
        return None


def _quote_exchange(symbol: str, inst: dict[str, Any] | None) -> str:
    """Exchange whose quote should be served: explicit .BO / BSE code / BSE-only -> BSE."""
    bare, suffix_exchange = _split_symbol(symbol)
    if inst is None:
        return suffix_exchange
    if inst.get("requested_exchange") == "BSE":
        return "BSE" if inst.get("bse_instrument_key") else "NSE"
    if suffix_exchange == "BSE" and symbol.endswith(".BO"):
        return "BSE" if inst.get("bse_instrument_key") else "NSE"
    if not inst.get("nse_instrument_key") and inst.get("bse_instrument_key"):
        return "BSE"
    return "NSE"


def _canonical_quote_symbol(symbol: str, inst: dict[str, Any] | None, exchange: str) -> str:
    """Resolved display symbol with exchange suffix, e.g. ZOMATO -> ETERNAL.NS, 500180 -> HDFCBANK.BO."""
    if inst is None:
        return symbol
    if exchange == "BSE":
        base = inst.get("nse_symbol") or inst.get("bse_symbol") or inst.get("bse_code")
        return f"{base}.BO"
    base = inst.get("nse_symbol") or inst.get("bse_symbol") or inst.get("bse_code")
    return f"{base}.NS"


# ---------------------------------------------------------------------------
# Honest freshness: "Live" only during the session with a trade from today
# ---------------------------------------------------------------------------


def _parse_broker_datetime(value: Any) -> datetime | None:
    """Parse Kite / Upstox trade timestamps into an IST datetime."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)) or str(value).strip().isdigit():
        v = float(value)
        if v > 1e11:
            v /= 1000.0
        try:
            return datetime.fromtimestamp(v, tz=IST)
        except Exception:
            return None
    try:
        dt = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=IST)
    return dt.astimezone(IST)


def broker_freshness(
    exchange: str, broker: str, trade_dt: datetime | None, now_ist: datetime | None = None
) -> tuple[bool, str]:
    """Return (is_realtime, freshness_label) for a broker quote.

    "Live" only when the NSE/BSE cash session is open (Mon-Fri 09:15-15:30 IST) AND the
    quote's own trade timestamp (when present) is from today's session. Otherwise the
    badge says "<EXCH> (Last close · 24 Dec)" using the trade date, or "<EXCH> (Market closed)".
    """
    now_ist = (now_ist or _now_ist()).astimezone(IST)
    session_open = is_nse_session_open(now_ist)
    traded_today = trade_dt is None or trade_dt.astimezone(IST).date() == now_ist.date()
    if session_open and traded_today:
        return True, f"Live {exchange} ({broker})"
    if trade_dt is not None:
        d = trade_dt.astimezone(IST)
        day = f"{d.day} {d.strftime('%b')}" + (f" {d.year}" if d.year != now_ist.year else "")
        return False, f"{exchange} (Last close · {day})"
    return False, f"{exchange} (Market closed)"


def _unavailable_payload(
    symbol: str,
    filing_id: str | None,
    company: str | None,
    note: str = "Live NSE quote temporarily unavailable",
) -> dict[str, Any]:
    return {
        "symbol": symbol,
        "filing_id": filing_id,
        "company": company or _bare_display(symbol),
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
    try:
        _YAHOO_LAST_TRADE["dt"] = (
            datetime.fromtimestamp(float(meta.get("regularMarketTime")), tz=IST)
            if meta.get("regularMarketTime")
            else None
        )
    except Exception:
        _YAHOO_LAST_TRADE["dt"] = None
    in_nse_hours = is_nse_session_open()
    market_state = str(meta.get("marketState") or ("REGULAR" if in_nse_hours else "CLOSED")).upper()
    exchange = _split_symbol(symbol)[1]

    company = (
        known_company
        or str(meta.get("shortName") or "").strip()
        or str(meta.get("longName") or "").strip()
        or _bare_display(symbol)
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
        "source": SOURCE_YAHOO if exchange == "NSE" else "Yahoo Finance (BSE)",
        "exchange": exchange,
        # Yahoo quotes are never real-time (~15m delayed / last close), so live is False.
        "live": False,
        "is_realtime": False,
        "freshness_label": _yahoo_freshness_label(exchange),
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
    exchange: str = "NSE",
    is_realtime: bool = True,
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
        "exchange": exchange,
        # "live" mirrors is_realtime: False when the market is closed / weekend so the JSON
        # agrees with the honest "<EXCH> (Last close · 24 Dec)" badge.
        "live": bool(is_realtime),
        "is_realtime": is_realtime,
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
        trade_dt = _parse_broker_datetime(row.get("timestamp") or row.get("last_trade_time"))
        is_rt, label = broker_freshness(exchange, "Kite", trade_dt)
        return _broker_payload(
            symbol=symbol,
            filing_id=filing_id,
            known_company=known_company,
            price=price,
            prev_close=prev_close,
            change_inr=None,
            day_high=_safe_round(ohlc.get("high")),
            day_low=_safe_round(ohlc.get("low")),
            as_of_ist=_format_ist_datetime(trade_dt) if trade_dt else None,
            source=SOURCE_KITE if exchange == "NSE" else "Zerodha Kite (BSE)",
            label=label,
            exchange=exchange,
            is_realtime=is_rt,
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


async def ensure_instrument_master(client: httpx.AsyncClient | None = None) -> bool:
    """Load/refresh the unified NSE + BSE instrument master (Upstox public BOD files)."""
    try:
        return await instruments.ensure_catalog(client)
    except Exception as exc:  # defensive
        logger.info("Market quote: instrument master unavailable (%s)", type(exc).__name__)
        return instruments.catalog_loaded()


async def _upstox_isin_for(client: httpx.AsyncClient, bare_symbol: str) -> str | None:
    """Backward-compatible NSE symbol -> ISIN lookup via the unified master."""
    await ensure_instrument_master(client)
    inst = _resolve_instrument(bare_symbol)
    return inst.get("isin") if inst else None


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
    bare, _suffix_exchange = _split_symbol(symbol)
    await ensure_instrument_master(client)
    inst = _resolve_instrument(symbol)
    exchange = _quote_exchange(symbol, inst)
    if inst is not None:
        instrument_key = inst.get("bse_instrument_key") if exchange == "BSE" else inst.get("nse_instrument_key")
        if not instrument_key:
            return None
    elif exchange == "NSE":
        return None
    else:
        return None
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
        row = data.get(f"{exchange}_EQ:{bare}")
        if not isinstance(row, dict):
            # Response keys are 'NSE_EQ:SYMBOL' / 'BSE_EQ:SYMBOL'; fall back to instrument_token.
            for candidate in data.values():
                if isinstance(candidate, dict) and candidate.get("instrument_token") == instrument_key:
                    row = candidate
                    break
        if not isinstance(row, dict):
            wanted = {
                str(bare).upper(),
                str((inst or {}).get("nse_symbol") or "").upper(),
                str((inst or {}).get("bse_symbol") or "").upper(),
            } - {""}
            for candidate in data.values():
                if isinstance(candidate, dict) and str(candidate.get("symbol") or "").upper() in wanted:
                    row = candidate
                    break
        if not isinstance(row, dict) and len(data) == 1:
            only = next(iter(data.values()))
            row = only if isinstance(only, dict) else None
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
        trade_dt = _parse_broker_datetime(
            row.get("last_trade_time") or row.get("timestamp")
        )
        is_rt, label = broker_freshness(exchange, "Upstox", trade_dt)
        payload = _broker_payload(
            symbol=symbol,
            filing_id=filing_id,
            known_company=known_company or ((inst or {}).get("name") or None),
            price=price,
            prev_close=prev_close,
            change_inr=net_change,
            day_high=_safe_round(ohlc.get("high")),
            day_low=_safe_round(ohlc.get("low")),
            as_of_ist=_format_ist_datetime(trade_dt) if trade_dt else None,
            source=SOURCE_UPSTOX if exchange == "NSE" else "Upstox (BSE)",
            label=label,
            exchange=exchange,
            is_realtime=is_rt,
        )
        if inst is not None:
            payload["isin"] = inst.get("isin")
            payload["bse_code"] = inst.get("bse_code")
            payload["instrument_key"] = instrument_key
        return payload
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


def _unknown_ticker_payload(symbol: str) -> dict[str, Any]:
    bare = _bare_display(symbol)
    payload = _unavailable_payload(
        symbol,
        None,
        None,
        note=f"Ticker not found in NSE/BSE master: {bare}. Try an NSE symbol (INFY), BSE scrip code (500209) or company name.",
    )
    payload["status"] = "unknown_ticker"
    payload["source"] = "NSE/BSE Master"
    payload["freshness_label"] = "Ticker not found"
    payload["market_state"] = "UNKNOWN"
    return payload


def _annotate_instrument(payload: dict[str, Any], inst: dict[str, Any] | None, requested: str) -> dict[str, Any]:
    if inst is None:
        return payload
    payload.setdefault("isin", inst.get("isin"))
    payload.setdefault("bse_code", inst.get("bse_code"))
    payload["exchanges"] = list(inst.get("exchanges") or [])
    if inst.get("alias_of"):
        payload["alias_of"] = inst["alias_of"]
        payload["alias_note"] = f"{inst['alias_of']} is now {inst.get('symbol')}"
    payload["requested"] = requested
    return payload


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
    requested_symbol = symbol
    inst: dict[str, Any] | None = None
    if filing_id is None:
        if http_client is not None:
            await ensure_instrument_master(http_client)
        elif not instruments.catalog_loaded():
            async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT_SECONDS, follow_redirects=True) as c:
                await ensure_instrument_master(c)
        else:
            await ensure_instrument_master(None)
        if instruments.catalog_loaded():
            inst = _resolve_instrument(symbol)
            if inst is not None:
                exchange = _quote_exchange(symbol, inst)
                symbol = _canonical_quote_symbol(symbol, inst, exchange)
                known_company = known_company or inst.get("name") or None
            elif symbol.endswith(".BO"):
                # Not in the master (or master unavailable): still try the BSE quote path.
                pass
    else:
        inst = None

    now = time.monotonic()
    cached = _QUOTE_CACHE.get(symbol)
    if cached is not None:
        age = now - cached[0]
        if refresh:
            if age < REFRESH_FLOOR_SECONDS:
                return _annotate_instrument(dict(cached[1]), inst, requested_symbol)
        elif age < _cache_ttl_for(cached[1]):
            return _annotate_instrument(dict(cached[1]), inst, requested_symbol)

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
        # Serve the last good quote even when it is a last-close (live=False) quote.
        if cached is not None and cached[1].get("price_inr"):
            return _annotate_instrument(dict(cached[1]), inst, requested_symbol)
        if filing_id is None and inst is None and instruments.catalog_loaded():
            return _unknown_ticker_payload(requested_symbol)
        return _annotate_instrument(
            _unavailable_payload(symbol, filing_id, known_company), inst, requested_symbol
        )

    _QUOTE_CACHE[symbol] = (time.monotonic(), parsed)
    return _annotate_instrument(dict(parsed), inst, requested_symbol)
