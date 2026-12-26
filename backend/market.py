"""Clean-room public NSE market quote fetcher via Yahoo Finance v8 chart API."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import re
import time
from typing import Any
from urllib.parse import quote

import httpx

IST = timezone(timedelta(hours=5, minutes=30))
CACHE_TTL_SECONDS = 300.0
REFRESH_FLOOR_SECONDS = 15.0  # anti-abuse floor: ?refresh=1 never re-hits Yahoo within 15s per symbol
REQUEST_TIMEOUT_SECONDS = 4.0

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


def clear_market_cache() -> None:
    """Clear the in-memory quote TTL cache (useful for tests)."""
    _QUOTE_CACHE.clear()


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
        "source": "NSE via Yahoo Finance",
        "live": False,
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
    now_ist = datetime.now(tz=IST)
    in_nse_hours = (
        now_ist.weekday() < 5
        and ((now_ist.hour == 9 and now_ist.minute >= 15) or (10 <= now_ist.hour < 15) or (now_ist.hour == 15 and now_ist.minute <= 30))
    )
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
        "source": "NSE via Yahoo Finance",
        "live": True,
    }


async def fetch_nse_quote(
    symbol_or_filing_id: str,
    *,
    http_client: httpx.AsyncClient | None = None,
    refresh: bool = False,
) -> dict[str, Any]:
    """Fetch a live/latest NSE quote from Yahoo Finance v8 chart API with 5-minute TTL cache.

    refresh=True bypasses the 5-minute TTL, but never re-fetches a symbol whose cached
    quote is younger than REFRESH_FLOOR_SECONDS (15s anti-abuse floor).
    """
    symbol, filing_id, known_company = resolve_market_symbol(symbol_or_filing_id)

    now = time.monotonic()
    cached = _QUOTE_CACHE.get(symbol)
    if cached is not None:
        age = now - cached[0]
        if refresh:
            if age < REFRESH_FLOOR_SECONDS:
                return dict(cached[1])
        elif age < CACHE_TTL_SECONDS:
            return dict(cached[1])

    encoded = quote(symbol, safe=".")
    urls = [
        f"https://query1.finance.yahoo.com/v8/finance/chart/{encoded}?interval=1d&range=5d",
        f"https://query2.finance.yahoo.com/v8/finance/chart/{encoded}?interval=1d&range=5d",
    ]
    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; Bhav/1.0)",
    }

    data: dict[str, Any] | None = None
    try:
        if http_client is not None:
            for url in urls:
                resp = await http_client.get(url, headers=headers, timeout=REQUEST_TIMEOUT_SECONDS)
                if resp.status_code == 200:
                    data = resp.json()
                    break
        else:
            async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT_SECONDS, follow_redirects=True) as client:
                for url in urls:
                    resp = await client.get(url, headers=headers)
                    if resp.status_code == 200:
                        data = resp.json()
                        break
    except Exception:
        return _unavailable_payload(symbol, filing_id, known_company)

    if data is None:
        return _unavailable_payload(symbol, filing_id, known_company)

    parsed = _parse_yahoo_chart_payload(
        data,
        symbol=symbol,
        filing_id=filing_id,
        known_company=known_company,
    )
    if parsed is None:
        return _unavailable_payload(symbol, filing_id, known_company)

    _QUOTE_CACHE[symbol] = (now, parsed)
    return dict(parsed)
