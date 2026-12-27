"""Unified NSE + BSE instrument master for Bhav (v11.5).

Loads Upstox's public BOD instrument files for both exchanges:
  - https://assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz
  - https://assets.upstox.com/market-quote/instruments/exchange/BSE.json.gz
and merges equity rows by ISIN into one catalog of every NSE + BSE listed company
(including BSE-only smallcaps / microcaps and SME platforms).

Each unified record holds:
  isin, name, nse_symbol, bse_code, bse_symbol, nse_instrument_key,
  bse_instrument_key, exchanges (["NSE", "BSE"] | ["NSE"] | ["BSE"]).

Lookup accepts an NSE symbol, BSE trading symbol, 6-digit BSE scrip code, ".NS"/".BO"
suffix, ISIN, renamed/demerged alias (ZOMATO -> ETERNAL, TATAMOTORS -> TMPV, ...) or a
company name. Search is an in-memory ranked prefix/substring scan (<15 ms).

The public instrument files contain no credentials. Network failures degrade gracefully:
the last good catalog (memory or on-disk cache) keeps serving.
"""

from __future__ import annotations

import difflib

import asyncio
import gzip
import json
import logging
import os
import re
import threading
import time
from pathlib import Path
from typing import Any

import httpx

logger = logging.getLogger(__name__)

UPSTOX_NSE_MASTER_URL = "https://assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz"
UPSTOX_BSE_MASTER_URL = "https://assets.upstox.com/market-quote/instruments/exchange/BSE.json.gz"

MASTER_TTL_SECONDS = 12 * 3600.0
MASTER_RETRY_SECONDS = 600.0
DISK_CACHE_MAX_AGE_SECONDS = 3 * 24 * 3600.0
DOWNLOAD_TIMEOUT_SECONDS = 20.0

# NSE cash-market equity series: rolling (EQ), trade-for-trade (BE), BZ and SME (SM/ST).
NSE_EQUITY_SERIES = {"EQ", "BE", "BZ", "SM", "ST"}
# BSE equity groups: A, B, X, XT, T, Z, P, ZP (main board), M, MT, MS, TS (SME).
# Excluded: F (debt), G (government securities), E (gold/silver ETF units), R (rights entitlements).
BSE_EQUITY_GROUPS = {"A", "B", "X", "XT", "T", "Z", "P", "ZP", "M", "MT", "MS", "TS"}

# Renamed / merged / demerged tickers -> the symbol active in Upstox's current master.
# An alias only applies when the old symbol is no longer an active NSE/BSE symbol itself.
TICKER_ALIASES: dict[str, str] = {
    "ZOMATO": "ETERNAL",
    # Tata Motors demerger: the passenger-vehicle company (TMPV) kept the old ISIN
    # INE155A01022 and BSE scrip 500570; the commercial-vehicle company lists as TMCV.
    "TATAMOTORS": "TMPV",
    "TATAMOTOR": "TMPV",
    "TATAMTRDVR": "TMPV",
    "LTIM": "LTM",  # LTIMindtree renamed to LTM Ltd (same ISIN INE214T01019, BSE 540005)
    "LTI": "LTM",
    "MINDTREE": "LTM",
    "HDFC": "HDFCBANK",
    "HDFCLTD": "HDFCBANK",
    "IDFC": "IDFCFIRSTB",
    "IDFCBANK": "IDFCFIRSTB",
    "INFOSYS": "INFY",
    "AIRTEL": "BHARTIARTL",
    "ICICI": "ICICIBANK",
    "BAJAJFINANCE": "BAJFINANCE",
    "PVR": "PVRINOX",
    "INFRATEL": "INDUSTOWER",
    "CADILAHC": "ZYDUSLIFE",
    "MCDOWELL-N": "UNITDSPR",
    "SRTRANSFIN": "SHRIRAMFIN",
    "MOTHERSUMI": "MOTHERSON",
    "LTINFOTECH": "LTM",
    "NIITTECH": "COFORGE",
    "RNAM": "NAM-INDIA",
    "STRTECH": "STLTECH",
    "TATAGLOBAL": "TATACONSUM",
    "ORIENTBANK": "PNB",
    "SYNDIBANK": "CANBK",
    "ANDHRABANK": "UBI" ,
    "CORPBANK": "UBI",
    "ALLAHABAD": "INDIANB",
    "DENABANK": "BANKBARODA",
    "VIJAYABANK": "BANKBARODA",
    "LAXMIMACH": "LMW",
    "BURGERKING": "RBA",
    "GET&D": "GVT&D",
    "ADANITRANS": "ADANIENSOL",
    "AARTIDRUGS": "AARTIPHARM",
    "WABCOINDIA": "ZFCVINDIA",
    "MAHINDCIE": "CIEINDIA",
    "ESSELPACK": "EPL",
    "JUBILANT": "JUBLPHARMA",
    "CENTURYTEX": "ABREL",
    "GSPL": "GUJGASLTD",
    "TATACOFFEE": "TATACONSUM",
    "EQUITAS": "EQUITASBNK",
    "UJJIVAN": "UJJIVANSFB",
    "SUVENPHAR": "SUVEN",
    "AMARAJABAT": "ARE&M",
    "KALPATPOWR": "KPIL",
    "WELSPUNIND": "WELSPUNLIV",
    "MAGMA": "POONAWALLA",
    "IBVENTURES": "ABCAPITAL",
    "IIFLWAM": "360ONE",
    "IIFLSEC": "IIFLCAPS",
    "PHILIPCARB": "PCBL",
    "MCDOWELL": "UNITDSPR",
    "BAJAJCORP": "BAJAJCON",
    "TATASTLBSL": "TATASTEEL",
    "JSWISPAT": "JSWSTEEL",
    "INOXLEISUR": "PVRINOX",
    "FRL": "RELIANCE",
    "HDFC.NS": "HDFCBANK",
}
TICKER_ALIASES = {k: v.strip() for k, v in TICKER_ALIASES.items()}

_SUFFIX_RE = re.compile(r"\.(NS|BO)$", re.I)
_ISIN_RE = re.compile(r"^IN[A-Z0-9]{9}[0-9]$")

_LOCK = threading.RLock()
_STATE: dict[str, Any] = {
    "records": [],
    "loaded_at": None,  # monotonic
    "failed_at": None,  # monotonic
    "by_isin": {},
    "by_nse": {},
    "by_bse_symbol": {},
    "by_bse_code": {},
    "by_name": {},
    "search_rows": [],
    "source": None,
}
_ASYNC_LOCK: asyncio.Lock | None = None


def _disk_cache_path() -> Path | None:
    if os.environ.get("PYTEST_CURRENT_TEST") and not os.environ.get("BHAV_INSTRUMENT_CACHE_DIR"):
        return None  # keep unit tests hermetic (no stale on-disk catalog)
    base = os.environ.get("BHAV_INSTRUMENT_CACHE_DIR") or str(
        Path(__file__).resolve().parent.parent / "data" / "cache"
    )
    return Path(base) / "upstox_nse_bse_master.json.gz"


def _decode_rows(content: bytes) -> list[dict[str, Any]]:
    raw = gzip.decompress(content) if content[:2] == b"\x1f\x8b" else content
    rows = json.loads(raw.decode("utf-8"))
    return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []


def _clean_name(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def build_unified_catalog(
    nse_rows: list[dict[str, Any]], bse_rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Merge NSE_EQ and BSE_EQ equity rows by ISIN into unified records."""
    by_isin: dict[str, dict[str, Any]] = {}

    def rec_for(isin: str) -> dict[str, Any]:
        rec = by_isin.get(isin)
        if rec is None:
            rec = {
                "isin": isin,
                "name": "",
                "nse_symbol": None,
                "bse_code": None,
                "bse_symbol": None,
                "nse_instrument_key": None,
                "bse_instrument_key": None,
                "exchanges": [],
                "_nse_name": "",
                "_bse_name": "",
            }
            by_isin[isin] = rec
        return rec

    for row in nse_rows:
        if str(row.get("segment") or "") != "NSE_EQ":
            continue
        if str(row.get("instrument_type") or "").upper() not in NSE_EQUITY_SERIES:
            continue
        isin = str(row.get("isin") or "").strip().upper()
        sym = str(row.get("trading_symbol") or "").strip().upper()
        if not isin or not sym or isin.startswith("INF"):  # INF = mutual-fund / ETF units
            continue
        rec = rec_for(isin)
        if rec["nse_symbol"] is None:
            rec["nse_symbol"] = sym
            rec["nse_instrument_key"] = f"NSE_EQ|{isin}"
            rec["_nse_name"] = _clean_name(row.get("name"))
            rec["nse_series"] = str(row.get("instrument_type") or "").upper()

    for row in bse_rows:
        if str(row.get("segment") or "") != "BSE_EQ":
            continue
        if str(row.get("instrument_type") or "").upper() not in BSE_EQUITY_GROUPS:
            continue
        isin = str(row.get("isin") or "").strip().upper()
        code = str(row.get("exchange_token") or "").strip()
        sym = str(row.get("trading_symbol") or "").strip().upper()
        if not isin or not code or isin.startswith("INF"):  # INF = mutual-fund / ETF units
            continue
        rec = rec_for(isin)
        if rec["bse_code"] is None:
            rec["bse_code"] = code
            rec["bse_symbol"] = sym or None
            rec["bse_instrument_key"] = f"BSE_EQ|{isin}"
            rec["_bse_name"] = _clean_name(row.get("name"))
            rec["bse_group"] = str(row.get("instrument_type") or "").upper()

    out: list[dict[str, Any]] = []
    for rec in by_isin.values():
        nse_name, bse_name = rec.pop("_nse_name"), rec.pop("_bse_name")
        # Prefer the fuller exchange name (NSE often truncates to ~25 chars).
        rec["name"] = max([nse_name, bse_name], key=len) if (nse_name or bse_name) else (
            rec["nse_symbol"] or rec["bse_symbol"] or rec["isin"]
        )
        rec["exchanges"] = [ex for ex, key in (("NSE", "nse_symbol"), ("BSE", "bse_code")) if rec[key]]
        out.append(rec)
    out.sort(key=lambda r: (r["nse_symbol"] or r["bse_symbol"] or r["isin"]))
    return out


def _norm_name(value: str) -> str:
    text = str(value or "").upper()
    text = text.replace("&", " AND ")
    text = re.sub(r"[^A-Z0-9 ]+", " ", text)
    text = re.sub(r"\b(LIMITED|LTD|LTD\.)\b", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _install(records: list[dict[str, Any]], source: str) -> None:
    by_isin: dict[str, dict[str, Any]] = {}
    by_nse: dict[str, dict[str, Any]] = {}
    by_bse_symbol: dict[str, dict[str, Any]] = {}
    by_bse_code: dict[str, dict[str, Any]] = {}
    by_name: dict[str, dict[str, Any]] = {}
    search_rows = []
    for rec in records:
        by_isin[rec["isin"]] = rec
        if rec.get("nse_symbol"):
            by_nse.setdefault(rec["nse_symbol"], rec)
        if rec.get("bse_symbol"):
            by_bse_symbol.setdefault(rec["bse_symbol"], rec)
        if rec.get("bse_code"):
            by_bse_code.setdefault(rec["bse_code"], rec)
        nm = _norm_name(rec.get("name") or "")
        if nm:
            by_name.setdefault(nm, rec)
        search_rows.append(
            (
                rec,
                rec.get("nse_symbol") or "",
                rec.get("bse_symbol") or "",
                rec.get("bse_code") or "",
                nm,
                (rec.get("name") or "").upper(),
            )
        )
    with _LOCK:
        _STATE.update(
            records=records,
            by_isin=by_isin,
            by_nse=by_nse,
            by_bse_symbol=by_bse_symbol,
            by_bse_code=by_bse_code,
            by_name=by_name,
            search_rows=search_rows,
            source=source,
        )


def set_catalog_for_tests(
    nse_rows: list[dict[str, Any]], bse_rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    records = build_unified_catalog(nse_rows, bse_rows)
    _install(records, "test")
    _STATE["loaded_at"] = time.monotonic()
    _STATE["failed_at"] = None
    return records


def clear_instrument_cache() -> None:
    with _LOCK:
        _STATE.update(
            records=[],
            loaded_at=None,
            failed_at=None,
            by_isin={},
            by_nse={},
            by_bse_symbol={},
            by_bse_code={},
            by_name={},
            search_rows=[],
            source=None,
        )


def catalog_loaded() -> bool:
    return bool(_STATE["records"])


def catalog_stats() -> dict[str, Any]:
    recs = _STATE["records"]
    nse = sum(1 for r in recs if r.get("nse_symbol"))
    bse = sum(1 for r in recs if r.get("bse_code"))
    return {
        "total": len(recs),
        "nse_listed": nse,
        "bse_listed": bse,
        "both": sum(1 for r in recs if r.get("nse_symbol") and r.get("bse_code")),
        "nse_only": sum(1 for r in recs if r.get("nse_symbol") and not r.get("bse_code")),
        "bse_only": sum(1 for r in recs if r.get("bse_code") and not r.get("nse_symbol")),
        "source": _STATE["source"],
    }


def _fresh() -> bool:
    loaded = _STATE["loaded_at"]
    return loaded is not None and time.monotonic() - loaded < MASTER_TTL_SECONDS


def _recently_failed() -> bool:
    failed = _STATE["failed_at"]
    return failed is not None and time.monotonic() - failed < MASTER_RETRY_SECONDS


def _load_disk_cache() -> bool:
    path = _disk_cache_path()
    if path is None or not path.exists():
        return False
    try:
        if time.time() - path.stat().st_mtime > DISK_CACHE_MAX_AGE_SECONDS:
            return False
        records = json.loads(gzip.decompress(path.read_bytes()).decode("utf-8"))
        if isinstance(records, list) and len(records) > 1000:
            _install(records, "disk")
            return True
    except Exception:
        return False
    return False


def _save_disk_cache(records: list[dict[str, Any]]) -> None:
    path = _disk_cache_path()
    if path is None:
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(gzip.compress(json.dumps(records, separators=(",", ":")).encode("utf-8")))
        tmp.replace(path)
    except Exception:
        pass


def _apply_download(nse_content: bytes | None, bse_content: bytes | None) -> bool:
    nse_rows: list[dict[str, Any]] = []
    bse_rows: list[dict[str, Any]] = []
    try:
        nse_rows = _decode_rows(nse_content) if nse_content else []
    except Exception:
        nse_rows = []
    try:
        bse_rows = _decode_rows(bse_content) if bse_content else []
    except Exception:
        bse_rows = []
    if not nse_rows and not bse_rows:
        _STATE["failed_at"] = time.monotonic()
        return False
    if (not nse_rows or not bse_rows) and _STATE["records"] and _STATE["source"] in ("network", "disk"):
        # Partial download: keep the previous full catalog rather than dropping an exchange.
        prev = _STATE["records"]
        if (not bse_rows and any(r.get("bse_code") for r in prev)) or (
            not nse_rows and any(r.get("nse_symbol") for r in prev)
        ):
            _STATE["failed_at"] = time.monotonic()
            return False
    records = build_unified_catalog(nse_rows, bse_rows)
    if not records:
        _STATE["failed_at"] = time.monotonic()
        return False
    _install(records, "network")
    _STATE["loaded_at"] = time.monotonic()
    _STATE["failed_at"] = None
    if nse_rows and bse_rows:
        _save_disk_cache(records)
    return True


# Short backoff after a failed download when there is NO cached catalog at all, so a
# down/unreachable Upstox CDN is not re-hit (up to ~40s of timeouts) on every request.
EMPTY_CATALOG_FAILURE_BACKOFF_SECONDS = 60.0


def _recently_failed_empty() -> bool:
    failed = _STATE["failed_at"]
    return failed is not None and time.monotonic() - failed < EMPTY_CATALOG_FAILURE_BACKOFF_SECONDS


def _needs_refresh() -> bool:
    if _fresh():
        return False
    if _STATE["records"]:
        return not _recently_failed()
    # No catalog at all: retry, but only after the short empty-catalog failure backoff.
    return not _recently_failed_empty()


def ensure_catalog_sync() -> bool:
    """Load/refresh the unified catalog using synchronous HTTP (for threadpool callers)."""
    with _LOCK:
        if not _STATE["records"]:
            _load_disk_cache()
        if not _needs_refresh():
            return catalog_loaded()
        contents: list[bytes | None] = []
        for url in (UPSTOX_NSE_MASTER_URL, UPSTOX_BSE_MASTER_URL):
            try:
                resp = httpx.get(url, timeout=DOWNLOAD_TIMEOUT_SECONDS, follow_redirects=True)
                contents.append(resp.content if resp.status_code == 200 else None)
            except Exception as exc:
                logger.info("Instrument master download failed (%s)", type(exc).__name__)
                contents.append(None)
        _apply_download(contents[0], contents[1])
        return catalog_loaded()


async def ensure_catalog(client: httpx.AsyncClient | None = None) -> bool:
    """Load/refresh the unified catalog using async HTTP."""
    global _ASYNC_LOCK
    if not _STATE["records"]:
        _load_disk_cache()
    if not _needs_refresh():
        return catalog_loaded()
    if _ASYNC_LOCK is None:
        _ASYNC_LOCK = asyncio.Lock()
    async with _ASYNC_LOCK:
        if not _needs_refresh():
            return catalog_loaded()
        own = client is None
        c = client or httpx.AsyncClient(timeout=DOWNLOAD_TIMEOUT_SECONDS, follow_redirects=True)
        contents: list[bytes | None] = []
        try:
            for url in (UPSTOX_NSE_MASTER_URL, UPSTOX_BSE_MASTER_URL):
                try:
                    resp = await c.get(url, timeout=DOWNLOAD_TIMEOUT_SECONDS)
                    contents.append(resp.content if resp.status_code == 200 else None)
                except Exception as exc:
                    logger.info("Instrument master download failed (%s)", type(exc).__name__)
                    contents.append(None)
        finally:
            if own:
                await c.aclose()
        _apply_download(contents[0], contents[1])
        return catalog_loaded()


def _public(rec: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in rec.items() if not k.startswith("_")}


def _active_symbol_exists(sym: str) -> bool:
    return sym in _STATE["by_nse"] or sym in _STATE["by_bse_symbol"]


def resolve_alias(symbol: str) -> str | None:
    """Return the active symbol for a renamed/demerged ticker, or None."""
    sym = (symbol or "").upper().strip()
    target = TICKER_ALIASES.get(sym)
    if not target or target == sym:
        return None
    if _active_symbol_exists(sym):
        return None  # the old symbol is (still) listed on its own; don't redirect
    return target


def lookup_instrument(query: str, *, load: bool = True) -> dict[str, Any] | None:
    """Resolve a symbol / BSE code / ISIN / alias / company name to a unified record.

    Returns a copy of the record plus: matched_by, requested_exchange ("NSE"/"BSE"/None),
    alias_of (original ticker when an alias was applied) and symbol (display symbol).
    """
    if load and not catalog_loaded():
        ensure_catalog_sync()
    raw = (query or "").strip()
    if not raw or not _STATE["records"]:
        return None
    requested_exchange: str | None = None
    m = _SUFFIX_RE.search(raw)
    if m:
        requested_exchange = "NSE" if m.group(1).upper() == "NS" else "BSE"
        raw = raw[: m.start()]
    key = raw.upper().strip()
    if not key:
        return None

    def done(rec: dict[str, Any], matched_by: str, alias_of: str | None = None) -> dict[str, Any]:
        out = _public(rec)
        out["matched_by"] = matched_by
        out["requested_exchange"] = requested_exchange
        out["alias_of"] = alias_of
        out["symbol"] = rec.get("nse_symbol") or rec.get("bse_symbol") or rec.get("bse_code")
        return out

    if _ISIN_RE.match(key) and key in _STATE["by_isin"]:
        return done(_STATE["by_isin"][key], "isin")
    if key.isdigit() and len(key) == 6 and key in _STATE["by_bse_code"]:
        out = done(_STATE["by_bse_code"][key], "bse_code")
        out["requested_exchange"] = requested_exchange or "BSE"
        return out

    # Direct symbol match (NSE first, then BSE trading symbol).
    if requested_exchange == "BSE" and key in _STATE["by_bse_symbol"]:
        return done(_STATE["by_bse_symbol"][key], "bse_symbol")
    if key in _STATE["by_nse"]:
        return done(_STATE["by_nse"][key], "nse_symbol")
    if key in _STATE["by_bse_symbol"]:
        return done(_STATE["by_bse_symbol"][key], "bse_symbol")

    target = resolve_alias(key)
    if target:
        rec = _STATE["by_nse"].get(target) or _STATE["by_bse_symbol"].get(target)
        if rec is not None:
            return done(rec, "alias", alias_of=key)

    nm = _norm_name(raw)
    if nm and nm in _STATE["by_name"]:
        return done(_STATE["by_name"][nm], "name")
    if nm and len(nm) >= 4:
        # Unique company-name prefix, e.g. "Infosys" -> "INFOSYS".
        hits = [rec for rec, _, _, _, n, _ in _STATE["search_rows"] if n.startswith(nm)]
        if len(hits) == 1:
            return done(hits[0], "name")
    return None


def _popularity_rank(rec: dict[str, Any]) -> int:
    if rec.get("nse_symbol") and rec.get("bse_code"):
        base = 0
    elif rec.get("nse_symbol"):
        base = 1
    else:
        base = 2
    if rec.get("nse_series") in ("SM", "ST") or rec.get("bse_group") in ("M", "MT", "MS", "TS"):
        base += 2
    return base


def fuzzy_instrument_matches(query: str, limit: int = 5, cutoff: float = 0.78) -> list[tuple[dict[str, Any], str | None]]:
    """Close-spelling fallback for typo queries when substring search finds nothing.

    Compares the query against NSE/BSE symbols, renamed-ticker aliases and the first
    word of each company name. Returns [(record, alias_typed_or_None)] best first.
    """
    qu = re.sub(r"[^A-Z0-9&]", "", (query or "").upper())
    if len(qu) < 4 or not _STATE["search_rows"]:
        return []
    keys: dict[str, tuple[dict[str, Any], str | None]] = {}
    by_sym: dict[str, dict[str, Any]] = {}
    rows = list(_STATE["search_rows"])
    for rec, nse_sym, bse_sym, bse_code, nm, _name_upper in rows:
        for sym in (nse_sym, bse_sym):
            if sym:
                by_sym.setdefault(sym, rec)
                keys.setdefault(sym, (rec, None))
    # Company-name first words only fill gaps; prefer the most popular company when
    # several share a first word ("RELIANCE COMMUNICATIONS" must not shadow RELIANCE).
    for rec, nse_sym, bse_sym, bse_code, nm, _name_upper in sorted(rows, key=lambda r: _popularity_rank(r[0])):
        if nm:
            first = nm.split(" ")[0]
            if len(first) >= 4:
                keys.setdefault(first, (rec, None))
    for old, new in TICKER_ALIASES.items():
        if old in by_sym or new not in by_sym:
            continue
        keys.setdefault(old, (by_sym[new], old))
    close = difflib.get_close_matches(qu, list(keys.keys()), n=max(limit * 3, limit), cutoff=cutoff)
    out: list[tuple[dict[str, Any], str | None]] = []
    seen: set[int] = set()
    for key in close:
        rec, alias = keys[key]
        if id(rec) in seen:
            continue
        seen.add(id(rec))
        out.append((rec, alias))
        if len(out) >= limit:
            break
    return out


def search_instruments(query: str, limit: int = 10, *, load: bool = True) -> list[dict[str, Any]]:
    """Ranked in-memory search across NSE symbol, BSE symbol/code, aliases and company name."""
    if load and not catalog_loaded():
        ensure_catalog_sync()
    q = (query or "").strip()
    limit = max(1, min(int(limit or 10), 25))
    if not q or not _STATE["records"]:
        return []
    m = _SUFFIX_RE.search(q)
    if m:
        q = q[: m.start()]
    qu = q.upper().strip()
    qn = _norm_name(q)
    alias_target = TICKER_ALIASES.get(qu)
    alias_note: dict[str, str] = {}
    if alias_target and not _active_symbol_exists(qu):
        alias_note[alias_target] = qu
    # Alias prefix matches, e.g. "zoma" -> ZOMATO -> ETERNAL.
    for old, new in TICKER_ALIASES.items():
        if len(qu) >= 2 and old.startswith(qu) and not _active_symbol_exists(old):
            alias_note.setdefault(new, old)

    scored: list[tuple[float, dict[str, Any], str | None]] = []
    for rec, nse_sym, bse_sym, bse_code, nm, name_upper in _STATE["search_rows"]:
        score: float | None = None
        matched_alias = None
        syms = [s for s in (nse_sym, bse_sym) if s]
        if qu in syms or (bse_code and qu == bse_code) or qu == rec["isin"]:
            score = 0
        elif any(new == s for s in syms for new in [alias_target] if new) and alias_target:
            score = 0.5
            matched_alias = qu
        elif any(s.startswith(qu) for s in syms) or (bse_code and qu.isdigit() and bse_code.startswith(qu)):
            score = 1
        elif any(s in alias_note for s in syms):
            score = 1.5
            matched_alias = next(alias_note[s] for s in syms if s in alias_note)
        elif qn and nm == qn:
            score = 2
        elif qn and nm.startswith(qn):
            score = 3
        elif qn and any(w.startswith(qn) for w in nm.split(" ")):
            score = 4
        elif qn and len(qn) >= 3 and qn in nm:
            score = 5
        elif len(qu) >= 3 and any(qu in s for s in syms):
            score = 6
        if score is None:
            continue
        scored.append((score + _popularity_rank(rec) * 0.1, rec, matched_alias))

    fuzzy = False
    if not scored and len(qu) >= 4 and not qu.isdigit():
        # v11.10: typo tolerance ("relaince" -> RELIANCE, "zomatoo" -> ZOMATO -> ETERNAL).
        fuzzy_hits = fuzzy_instrument_matches(qu, limit)
        if fuzzy_hits:
            fuzzy = True
            scored = [(9.0 + i * 0.01, rec, alias) for i, (rec, alias) in enumerate(fuzzy_hits)]

    scored.sort(key=lambda t: (t[0], len(t[1].get("nse_symbol") or t[1].get("bse_symbol") or ""), t[1].get("name") or ""))
    results = []
    for _, rec, matched_alias in scored[:limit]:
        item = _public(rec)
        item["symbol"] = rec.get("nse_symbol") or rec.get("bse_symbol") or rec.get("bse_code")
        item["matched_alias"] = matched_alias
        item["fuzzy"] = fuzzy
        item["exchange_label"] = " + ".join(rec["exchanges"]) if len(rec["exchanges"]) > 1 else (
            f"{rec['exchanges'][0]} only" if rec["exchanges"] else ""
        )
        results.append(item)
    return results
