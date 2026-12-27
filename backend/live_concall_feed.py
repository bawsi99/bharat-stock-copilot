"""Live Indian earnings concall discovery & extraction for any NSE/BSE stock.

Primary source: BSE India public announcements API (via curl_cffi Chrome impersonation)
over a 6-month rolling window, downloading Earnings Call Transcript PDFs from
AttachLive with automatic fallback to AttachHis.

Fallback source: Screener.in public company page (plain HTTP, no login) parsing
only public Transcript links in the Concalls section.

Zero API keys required, zero external DB dependencies, 15-minute in-memory cache.
"""

from __future__ import annotations

import asyncio
import datetime
import html
import re
import time
from typing import Any
from urllib.parse import parse_qs, urlparse

import pymupdf
from curl_cffi import requests as cffi_requests

from backend.sarvam_client import SUPPORTED_LANGUAGES, SarvamClient

CACHE_TTL_SECONDS = 900.0  # 15 minutes
BSE_WINDOW_DAYS = 180  # 6-month rolling window (BSE rejects longer windows with 400)
MAX_PDF_BYTES = 40 * 1024 * 1024  # 40 MB safety cap (INFY quarterly results bundle is ~26.7 MB)
BSE_PDF_TIMEOUT_SECONDS = 12.0  # tight per-request cap so slow BSE PDF probes cannot stall live indexing
EXCERPT_MIN_CHARS = 2500
EXCERPT_MAX_CHARS = 3800

_TICKER_RE = re.compile(r"^[A-Z0-9&-]{1,20}(\.(NS|BO))?$")

SYMBOL_ALIASES: dict[str, str] = {
    "ZOMATO": "ETERNAL",
    "INFOSYS": "INFY",
    "AIRTEL": "BHARTIARTL",
    "HDFC": "HDFCBANK",
    "ICICI": "ICICIBANK",
    "MINDTREE": "LTIM",
    "LTI": "LTIM",
    "BAJAJFINANCE": "BAJFINANCE",
    "TATAMOTOR": "TATAMOTORS",
}

# Fast 0ms scrip-code lookup for popular Nifty 50 / Indian equities.
KNOWN_BSE_SCRIP_CODES: dict[str, tuple[str, str]] = {
    "TCS": ("532540", "Tata Consultancy Services Ltd"),
    "ETERNAL": ("543320", "Eternal Ltd (formerly Zomato)"),
    "HDFCBANK": ("500180", "HDFC Bank Ltd"),
    "RELIANCE": ("500325", "Reliance Industries Ltd"),
    "ICICIBANK": ("532174", "ICICI Bank Ltd"),
    "BHARTIARTL": ("532454", "Bharti Airtel Ltd"),
    "WIPRO": ("507685", "Wipro Ltd"),
    "INFY": ("500209", "Infosys Ltd"),
    "SBIN": ("500112", "State Bank of India"),
    "ITC": ("500875", "ITC Ltd"),
    "LT": ("500510", "Larsen & Toubro Ltd"),
    "AXISBANK": ("532215", "Axis Bank Ltd"),
    "KOTAKBANK": ("500247", "Kotak Mahindra Bank Ltd"),
    "BAJFINANCE": ("500034", "Bajaj Finance Ltd"),
    "BAJAJFINSV": ("532978", "Bajaj Finserv Ltd"),
    "HCLTECH": ("532281", "HCL Technologies Ltd"),
    "TECHM": ("532755", "Tech Mahindra Ltd"),
    "MARUTI": ("532500", "Maruti Suzuki India Ltd"),
    "M&M": ("500520", "Mahindra & Mahindra Ltd"),
    "TATAMOTORS": ("500570", "Tata Motors Ltd"),
    "TATASTEEL": ("500470", "Tata Steel Ltd"),
    "TITAN": ("500114", "Titan Company Ltd"),
    "SUNPHARMA": ("524715", "Sun Pharmaceutical Industries Ltd"),
    "ASIANPAINT": ("500820", "Asian Paints Ltd"),
    "HINDUNILVR": ("500696", "Hindustan Unilever Ltd"),
    "ULTRACEMCO": ("532538", "UltraTech Cement Ltd"),
    "NTPC": ("532555", "NTPC Ltd"),
    "POWERGRID": ("532898", "Power Grid Corporation of India Ltd"),
    "ADANIENT": ("512599", "Adani Enterprises Ltd"),
    "ADANIPORTS": ("532921", "Adani Ports & SEZ Ltd"),
    "COALINDIA": ("533278", "Coal India Ltd"),
    "ONGC": ("500312", "Oil & Natural Gas Corporation Ltd"),
    "INDUSINDBK": ("532187", "IndusInd Bank Ltd"),
    "DRREDDY": ("500124", "Dr. Reddy's Laboratories Ltd"),
    "CIPLA": ("500087", "Cipla Ltd"),
    "DIVISLAB": ("532488", "Divi's Laboratories Ltd"),
    "DMART": ("540376", "Avenue Supermarts Ltd"),
    "TRENT": ("500251", "Trent Ltd"),
    "LTIM": ("540005", "LTIMindtree Ltd"),
    "PAYTM": ("543396", "One 97 Communications Ltd (Paytm)"),
    "NYKAA": ("543384", "FSN E-Commerce Ventures Ltd (Nykaa)"),
    "SWIGGY": ("544285", "Swiggy Ltd"),
    "HAL": ("541154", "Hindustan Aeronautics Ltd"),
    "BEL": ("500049", "Bharat Electronics Ltd"),
    "JIOFIN": ("543940", "Jio Financial Services Ltd"),
}

BSE_HEADERS: dict[str, str] = {
    "Referer": "https://www.bseindia.com/",
    "Origin": "https://www.bseindia.com",
    "Accept": "application/json, text/plain, */*",
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
}

SCREENER_HEADERS: dict[str, str] = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

BSE_ATTACH_LIVE = "https://www.bseindia.com/xml-data/corpfiling/AttachLive/"
BSE_ATTACH_HIS = "https://www.bseindia.com/xml-data/corpfiling/AttachHis/"
BSE_SEARCH_URL = "https://api.bseindia.com/Msource/1D/getQouteSearch.aspx"
BSE_ANN_URL = "https://api.bseindia.com/BseIndiaAPI/api/AnnSubCategoryGetData/w"
SCREENER_COMPANY_URL = "https://www.screener.in/company/{symbol}/"

# In-memory TTL cache: resolved_symbol -> (timestamp, payload)
_LIVE_CONCALL_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}


def clear_live_concall_cache() -> None:
    """Clear the 15-minute in-memory live concall cache."""
    _LIVE_CONCALL_CACHE.clear()


def _master_lookup(query: str) -> dict | None:
    """Unified NSE+BSE master lookup (never raises; None when master unavailable)."""
    try:
        from backend import instruments

        return instruments.lookup_instrument(query)
    except Exception:
        return None


def canonical_company_display_name(raw_name: str | None) -> str:
    """Title-case an ALL-CAPS master/BSE company name for display ("INFOSYS LIMITED" -> "Infosys Limited")."""
    name = re.sub(r"\s+", " ", str(raw_name or "")).strip()
    if not name or name != name.upper():
        return name
    small = {"and", "of", "the"}
    words = []
    for i, word in enumerate(name.split(" ")):
        low = word.lower()
        if i > 0 and low in small:
            words.append(low)
        elif low in {"ltd", "ltd."}:
            words.append("Ltd.")
        else:
            words.append(low[:1].upper() + low[1:])
    return " ".join(words)


def canonical_live_company_name(raw_symbol: str, fallback: str | None = None) -> str:
    """Canonical company name from the NSE+BSE instrument master, falling back cleanly."""
    rec = _master_lookup(raw_symbol)
    name = canonical_company_display_name((rec or {}).get("name"))
    if name:
        return name
    return canonical_company_display_name(fallback) or str(fallback or raw_symbol or "").strip()


def resolve_company_name_to_symbol(raw: str) -> str | None:
    """Map a listed company name (e.g. "HDFC Bank", "Tata Consultancy") to its NSE/BSE symbol.

    Returns None when the NSE+BSE master has no record for the text, so callers keep
    their existing validation error for genuinely invalid input.
    """
    cleaned = str(raw or "").strip()
    if not cleaned:
        return None
    rec = _master_lookup(cleaned)
    if not rec:
        return None
    sym = rec.get("nse_symbol") or rec.get("bse_symbol") or rec.get("bse_code")
    return str(sym).strip().upper() if sym else None


def normalize_symbol_or_company_name(raw_symbol: str) -> tuple[str, str]:
    """normalize_concall_symbol, but company names with spaces resolve via the stock master.

    Raises ValueError (same message as normalize_concall_symbol) when neither a ticker
    nor a known company name is given.
    """
    try:
        return normalize_concall_symbol(raw_symbol)
    except ValueError:
        mapped = resolve_company_name_to_symbol(raw_symbol)
        if not mapped:
            raise
        return normalize_concall_symbol(mapped)


def normalize_concall_symbol(raw_symbol: str) -> tuple[str, str]:
    """Validate and normalize an NSE/BSE ticker symbol.

    Returns (input_symbol_without_suffix, resolved_symbol).
    Raises ValueError for invalid symbols.
    """
    cleaned = (raw_symbol or "").strip().upper()
    if not cleaned or not _TICKER_RE.match(cleaned):
        raise ValueError(
            "Invalid NSE/BSE ticker symbol. Use 1-20 letters/digits (e.g., TCS, INFY, ZOMATO, HDFCBANK, M&M)."
        )
    base = re.sub(r"\.(NS|BO)$", "", cleaned)
    resolved = SYMBOL_ALIASES.get(base, base)
    if resolved == "TATAMOTORS":
        resolved = "TMPV"  # Tata Motors demerger: PV company kept BSE scrip 500570
    elif resolved == "LTIM":
        resolved = "LTM"  # LTIMindtree renamed to LTM
    return base, resolved


def _http_get(
    url: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    impersonate: str | None = "chrome",
    timeout: float = 18.0,
    stream: bool = False,
) -> Any:
    """Wrapper around curl_cffi.requests.get (easy to mock in unit tests)."""
    kwargs: dict[str, Any] = {
        "params": params,
        "headers": headers,
        "timeout": timeout,
    }
    if stream:
        kwargs["stream"] = True
    if impersonate:
        kwargs["impersonate"] = impersonate
    return cffi_requests.get(url, **kwargs)


def _format_bse_date_ist(raw_dt: str | None) -> str:
    """Format a BSE NEWS_DT timestamp (already IST) cleanly, e.g. '14 Oct 2026, 15:55 IST'."""
    if not raw_dt:
        return ""
    text = str(raw_dt).strip()
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})", text)
    if m:
        y, mo, d, hh, mm = map(int, m.groups())
        try:
            dt = datetime.datetime(y, mo, d, hh, mm)
            return dt.strftime("%d %b %Y, %H:%M IST")
        except ValueError:
            pass
    return text


def _parse_bse_search_html(html_text: str, target_symbol: str) -> tuple[str, str] | None:
    """Parse BSE getQouteSearch.aspx HTML and prefer an exact symbol match."""
    if not html_text or "No Match Found" in html_text:
        return None
    target_upper = target_symbol.upper()
    target_lower = target_symbol.lower()
    candidates: list[tuple[int, str, str]] = []
    for m in re.finditer(
        r"<a[^>]+href=['\"](/stock-share-price/[^'\"]+/([^/'\"]+)/(\d{6})/)['\"][^>]*>(.*?)</a>",
        html_text,
        re.I | re.S,
    ):
        url_sym = m.group(2).strip().upper()
        scrip_code = m.group(3).strip()
        inner = m.group(4)
        name_raw = re.split(r"<br\s*/?>", inner, maxsplit=1, flags=re.I)[0]
        name_clean = html.unescape(re.sub(r"<[^>]+>", "", name_raw)).strip()
        span_m = re.search(r"<span[^>]*>(.*?)</span>", inner, re.I | re.S)
        span_text = html.unescape(re.sub(r"<[^>]+>", "", span_m.group(1))) if span_m else ""
        span_tokens = [tok.strip().upper() for tok in re.split(r"[\s\xa0]+", span_text) if tok.strip()]

        if url_sym == target_upper or (span_tokens and span_tokens[0] == target_upper):
            score = 100
        elif target_lower in m.group(1).lower():
            score = 50
        else:
            score = 10
        candidates.append((score, scrip_code, name_clean or target_upper))

    if not candidates:
        return None
    candidates.sort(key=lambda x: x[0], reverse=True)
    _, scrip_code, company_name = candidates[0]
    return scrip_code, company_name


def _resolve_bse_scrip(resolved_symbol: str) -> tuple[str, str] | None:
    """Resolve an NSE/BSE symbol to (bse_scrip_code, company_name).

    Uses the unified NSE+BSE instrument master first (ISIN / BSE code / alias / name),
    then the curated scrip table, then BSE's public search.
    """
    inst = _master_lookup(resolved_symbol)
    if inst and inst.get("bse_code"):
        return str(inst["bse_code"]), str(inst.get("name") or resolved_symbol)
    if resolved_symbol in KNOWN_BSE_SCRIP_CODES:
        return KNOWN_BSE_SCRIP_CODES[resolved_symbol]
    if resolved_symbol.isdigit() and len(resolved_symbol) == 6:
        return resolved_symbol, f"BSE:{resolved_symbol}"
    try:
        resp = _http_get(
            BSE_SEARCH_URL,
            params={"Type": "EQ", "text": resolved_symbol, "flag": "site"},
            headers=BSE_HEADERS,
            impersonate="chrome",
            timeout=12.0,
        )
        if resp.status_code == 200:
            return _parse_bse_search_html(resp.text, resolved_symbol)
    except Exception:
        return None
    return None


def _is_transcript_announcement(row: dict[str, Any]) -> bool:
    """Identify an Earnings Call Transcript PDF row from BSE announcements."""
    att = str(row.get("ATTACHMENTNAME") or "").strip()
    if not att.lower().endswith(".pdf"):
        return False
    subcat = str(row.get("SUBCATNAME") or "").lower()
    newssub = str(row.get("NEWSSUB") or "").lower()
    headline = str(row.get("HEADLINE") or "").lower()
    combined = f"{subcat} {newssub} {headline}"

    if "earnings call transcript" in subcat or "transcript" in subcat:
        return True
    if "transcript" in combined and any(
        k in combined for k in ("earnings", "concall", "conference call", "analyst", "investor", "q1", "q2", "q3", "q4")
    ):
        return True
    return False


def _is_financial_results_announcement(row: dict[str, Any]) -> bool:
    """Identify a Financial Results PDF row from BSE announcements."""
    att = str(row.get("ATTACHMENTNAME") or "").strip()
    if not att.lower().endswith(".pdf"):
        return False
    subcat = str(row.get("SUBCATNAME") or "").lower()
    newssub = str(row.get("NEWSSUB") or "").lower()
    if "financial result" in subcat:
        return True
    if "financial results" in newssub and "intimation" not in newssub and "board meeting intimation" not in newssub:
        return True
    return False


def _http_get_pdf(url: str, *, headers: dict[str, str] | None = None, timeout: float = 22.0) -> Any:
    """GET a PDF in streaming mode (body not buffered up front) via the mockable _http_get."""
    try:
        return _http_get(url, headers=headers, impersonate="chrome", timeout=timeout, stream=True)
    except TypeError:
        # Test doubles / older wrappers that don't accept `stream`.
        return _http_get(url, headers=headers, impersonate="chrome", timeout=timeout)


def _close_quietly(resp: Any) -> None:
    close = getattr(resp, "close", None)
    if callable(close):
        try:
            close()
        except Exception:
            pass


def _declared_content_length(resp: Any) -> int | None:
    headers = getattr(resp, "headers", None)
    if headers is None:
        return None
    try:
        raw = headers.get("Content-Length")
        if raw is None:
            raw = headers.get("content-length")
    except Exception:
        return None
    try:
        return int(str(raw).strip()) if raw is not None else None
    except (TypeError, ValueError):
        return None


def _read_pdf_body_capped(resp: Any, max_bytes: int | None = None) -> bytes | None:
    """Read a PDF response body without ever buffering more than `max_bytes`.

    Rejects up front when the Content-Length header exceeds the cap, and for streamed
    responses aborts (closing the connection) as soon as the received chunks exceed it.
    Returns None when oversized, unreadable, or not a PDF.
    """
    if max_bytes is None:
        max_bytes = MAX_PDF_BYTES
    declared = _declared_content_length(resp)
    if declared is not None and declared > max_bytes:
        _close_quietly(resp)
        return None

    body: bytes | None
    if getattr(resp, "_stream", None) is not None and callable(getattr(resp, "iter_content", None)):
        chunks: list[bytes] = []
        total = 0
        try:
            for chunk in resp.iter_content():
                if not chunk:
                    continue
                total += len(chunk)
                if total > max_bytes:
                    _close_quietly(resp)
                    return None
                chunks.append(chunk)
        except Exception:
            _close_quietly(resp)
            return None
        body = b"".join(chunks)
    else:
        body = getattr(resp, "content", b"") or b""
        _close_quietly(resp)
    if not body or len(body) > max_bytes or body[:4] != b"%PDF":
        return None
    return body


def _download_bse_pdf(attachment_name: str) -> tuple[bytes, str] | None:
    """Download a BSE corpfiling PDF from AttachLive, falling back to AttachHis on 404."""
    clean_att = attachment_name.strip().lstrip("/")
    for base in (BSE_ATTACH_LIVE, BSE_ATTACH_HIS):
        url = f"{base}{clean_att}"
        try:
            resp = _http_get_pdf(url, headers=BSE_HEADERS, timeout=BSE_PDF_TIMEOUT_SECONDS)
            if resp.status_code == 200:
                body = _read_pdf_body_capped(resp)
                if body is not None:
                    return body, url
            else:
                _close_quietly(resp)
        except Exception:
            continue
    return None


def _download_direct_pdf(url: str) -> tuple[bytes, str] | None:
    """Download a PDF URL directly (or via BSE AttachLive/AttachHis if AnnPdfOpen.aspx)."""
    parsed = urlparse(url)
    if "pdf-viewer" in parsed.path.lower():
        # Company IR pages often wrap the real PDF in a viewer, e.g.
        # https://example.com/pdf-viewer?pdf=%2Fcontent%2F...%2FTranscript.pdf
        inner = (parse_qs(parsed.query).get("pdf") or parse_qs(parsed.query).get("file") or [""])[0].strip()
        if inner:
            url = inner if inner.lower().startswith("http") else f"{parsed.scheme}://{parsed.netloc}/{inner.lstrip('/')}"
            parsed = urlparse(url)
    if "bseindia.com" in parsed.netloc.lower() and "annpdfopen.aspx" in parsed.path.lower():
        qs = parse_qs(parsed.query)
        pname = (qs.get("Pname") or qs.get("pname") or [""])[0].strip()
        if pname:
            return _download_bse_pdf(pname)
    try:
        resp = _http_get_pdf(
            url,
            headers=BSE_HEADERS if "bseindia.com" in parsed.netloc.lower() else SCREENER_HEADERS,
            timeout=BSE_PDF_TIMEOUT_SECONDS,
        )
        if resp.status_code == 200:
            body = _read_pdf_body_capped(resp)
            if body is not None:
                return body, url
        else:
            _close_quietly(resp)
    except Exception:
        return None
    return None


_BOILERPLATE_LINE_RE = re.compile(
    r"^(?:"
    r"page\s+\d+\s+of\s+\d+"
    r"|cin\s*[:\-]"
    r"|registered\s+(?:office|address)"
    r"|corporate\s+office"
    r"|telephone\s+number|tel\s*[:\.]|fax\s*[:\.]|website\s*[:\.]|email\s*[:\.]"
    r"|dear\s+sir(?:\s*/\s*madam)?"
    r"|sub(?:ject)?\s*[:\-].*(?:regulation\s*30|transcript|intimation)"
    r"|pursuant\s+to\s+regulation\s*30"
    r"|this\s+is\s+for\s+your\s+information\s+and\s+records"
    r"|yours\s+(?:faithfully|sincerely|truly)"
    r"|for\s+and\s+on\s+behalf\s+of"
    r"|company\s+secretary|compliance\s+officer"
    r"|scrip\s+code|symbol\s*[:\-]|isin\s*[:\-]"
    r"|bse\s+limited|national\s+stock\s+exchange\s+of\s+india"
    r"|phiroze\s+jeejeebhoy\s+towers|exchange\s+plaza|bandra\s+kurla\s+complex"
    r"|encl\.?\s*[:\-]?\s*as\s+above"
    r")",
    re.I,
)

_COVER_PAGE_MARKERS = (
    "department of corporate services",
    "listing department",
    "phiroze jeejeebhoy towers",
    "pursuant to regulation 30",
    "yours faithfully",
    "yours sincerely",
    "company secretary and compliance officer",
)

_SAFE_HARBOR_MARKERS = (
    "forward-looking statements",
    "forward looking statements",
    "safe harbor",
    "safe harbour",
    "actual results may differ materially",
    "as you are aware, we don't provide any specific revenue",
)


def _is_cover_or_title_page(page_text: str) -> bool:
    """Detect boilerplate BSE cover letters and short title/participant pages."""
    lower = page_text.lower()
    marker_hits = sum(1 for m in _COVER_PAGE_MARKERS if m in lower)
    if marker_hits >= 2:
        return True
    has_dialogue = bool(re.search(r"(?:^|\n)[ \t]*[A-Z][A-Za-z. ]{2,35}:[ \t]+\S", page_text))
    if len(page_text.strip()) < 650 and not has_dialogue:
        return True
    if (
        ("management representatives" in lower or "conference call transcript" in lower)
        and not has_dialogue
        and len(page_text.strip()) < 1400
    ):
        return True
    return False


# --- Bhav v11.4: real-world BSE transcript quality -------------------------------
# Exchange intimation letters (e.g. Infosys "TO ALL STOCK EXCHANGES ... Please find
# enclosed the transcripts") and participant rosters precede the actual call. They
# must never reach Sarvam Translate: addresses, signature blocks and broken URLs
# come back as garbled Hindi.

_EXCHANGE_LETTER_MARKERS = (
    "to all stock exchanges",
    "to the stock exchange",
    "bse limited",
    "national stock exchange of india",
    "new york stock exchange",
    "department of corporate services",
    "phiroze jeejeebhoy",
    "bandra kurla complex",
    "bandra – kurla complex",
    "bandra-kurla complex",
    "dalal street",
    "dear sir",
    "please find enclosed",
    "please find attached",
    "for your information and records",
    "pursuant to regulation 30",
    "regulation 30",
    "yours faithfully",
    "yours sincerely",
    "yours truly",
    "digitally signed by",
    "company secretary",
    "compliance officer",
    "membership no",
    "kindly take the same on record",
    "take the same on record",
    "thanking you",
)

_ROSTER_MARKERS = (
    "corporate participants",
    "management participants",
    "conference call participants",
    "participants:",
    "journalists",
    "analysts:",
)

_SPEECH_CUE_RE = re.compile(
    r"\b(?:ladies and gentlemen|good\s+(?:morning|afternoon|evening|day)|thank you for joining|"
    r"welcome (?:you all|everyone|all)|over to you|opening remarks|hand (?:the|this) (?:conference|call) over)\b",
    re.I,
)

_SPEAKER_LABEL_RE = re.compile(
    r"(?:^|\n)[ \t]*(?:moderator|operator|management|analyst|[A-Z][A-Za-z.'\-]+(?:[ \t]+[A-Z][A-Za-z.'\-]+){0,4})[ \t]*:[ \t]*(?:\n[ \t]*)?[A-Z\"“]"
)

_LONG_SENTENCE_RE = re.compile(r"[A-Za-z][^!?\n]{60,}?[.!?](?:\s|$)")


_NON_SPEAKER_LABELS = {
    "sub", "subject", "ref", "date", "cin", "tel", "fax", "email", "e-mail", "website", "phone",
    "isin", "symbol", "encl", "enclosure", "enclosures", "time", "venue", "note", "notes",
    "membership no", "membership no.", "scrip code", "din", "place", "contact",
}


def _has_speaker_label(page_text: str) -> bool:
    for m in _SPEAKER_LABEL_RE.finditer(page_text):
        label = m.group(0).strip().split(":", 1)[0].strip().lower()
        if label in _NON_SPEAKER_LABELS:
            continue
        # Reference codes such as "MSIL: COS: NSE&BSE" are not speaker names.
        if len(label) <= 5 and " " not in label:
            continue
        return True
    return False


def _prose_lines(page_text: str) -> list[str]:
    """Lines that read like spoken prose (>= 9 words), ignoring headers, names and letter boilerplate."""
    out = []
    for ln in page_text.split("\n"):
        s = re.sub(r"\s+", " ", ln).strip()
        if len(s.split()) < 9:
            continue
        low = s.lower()
        if any(m in low for m in _EXCHANGE_LETTER_MARKERS) or _WEBSITE_POINTER_RE.search(s):
            continue
        if re.match(r"^(?:sub|subject|ref)\s*[:\-]", low):
            continue
        out.append(s)
    return out


def _page_has_spoken_commentary(page_text: str) -> bool:
    """True when a page contains actual call speech (moderator / management / Q&A)."""
    prose = _prose_lines(page_text)
    if _SPEECH_CUE_RE.search(page_text) and prose:
        return True
    if _has_speaker_label(page_text) and len(prose) >= 1:
        return True
    return len(prose) >= 4 and len(_LONG_SENTENCE_RE.findall(page_text)) >= 3


def _is_exchange_letter_page(page_text: str) -> bool:
    """Exchange intimation / covering letter page (address block, signatures, enclosures)."""
    lower = page_text.lower()
    hits = sum(1 for m in _EXCHANGE_LETTER_MARKERS if m in lower)
    return hits >= 3 and not _page_has_spoken_commentary(page_text)


def _is_roster_or_title_page(page_text: str) -> bool:
    """Title or participant-roster page with no spoken commentary."""
    if _page_has_spoken_commentary(page_text):
        return False
    lower = page_text.lower()
    lines = [ln.strip() for ln in page_text.split("\n") if ln.strip()]
    if not lines:
        return True
    short_ratio = sum(1 for ln in lines if len(ln.split()) <= 6) / len(lines)
    if any(m in lower for m in _ROSTER_MARKERS) and short_ratio >= 0.6:
        return True
    if len(page_text.strip()) < 900 and short_ratio >= 0.75:
        return True
    return False


_EXTRA_BOILERPLATE_LINE_RE = re.compile(
    r"^(?:"
    r"to\s+(?:all\s+)?(?:the\s+)?stock\s+exchanges?"
    r"|new\s+york\s+stock\s+exchange"
    r"|national\s+stock\s+exchange(?:\s+of\s+india(?:\s+limited|\s+ltd\.?)?)?"
    r"|bse\s+limited"
    r"|department\s+of\s+corporate\s+services"
    r"|listing\s+(?:department|compliance)"
    r"|(?:vice\s+president|general\s+manager|deputy\s+general\s+manager|assistant\s+vice\s+president)"
    r"|dalal\s+street.*|.*bandra\s*[–\-]?\s*kurla\s+complex.*"
    r"|mumbai\s*[–\-]?\s*\d{3}\s*\d{3}.*"
    r"|dear\s+sir.*"
    r"|please\s+find\s+(?:enclosed|attached).*"
    r"|.*(?:hosted|uploaded|available)\s+on\s+the\s+(?:company[’']?s?\s+)?website.*"
    r"|.*for\s+your\s+information\s+and\s+records\.?"
    r"|kindly\s+take\s+.*record\.?|.*take\s+the\s+same\s+on\s+record\.?"
    r"|thanking\s+you,?"
    r"|yours\s+(?:truly|faithfully|sincerely),?"
    r"|digitally\s+signed\s+by.*"
    r"|membership\s+no\.?\s*[:\-]?.*"
    r"|date\s*:\s*\d{4}\.\d{2}\.\d{2}.*"
    r"|\d{1,2}:\d{2}:\d{2}\s*[+\-]\d{2}[’:']?\d{2}"
    r"|.*\b(?:company\s+secretary|compliance\s+officer)\b.*"
    r"|external\s+document\b.*"
    r"|page\s*\|?\s*\d+(?:\s+of\s+\d+)?"
    r"|(?:https?\s*:?\s*/?/?|www\.)\S*.*"
    r"|[a-z0-9\-]+(?:\.[a-z0-9\-]+)*\.(?:com|in|html|pdf)(?:/\S*)?"
    r"|\d{4}/\S*\.html"
    r")$",
    re.I,
)

_SIGNATURE_CONTEXT_RE = re.compile(
    r"digitally\s+signed\s+by|membership\s+no|company\s+secretary|for\s+and\s+on\s+behalf|yours\s+(?:truly|faithfully|sincerely)",
    re.I,
)


def _clean_page_lines(raw_text: str) -> str:
    """Strip headers, footers, cover-letter lines, and normalize whitespace."""
    text = (
        raw_text.replace("\ufb00", "ff")
        .replace("\ufb01", "fi")
        .replace("\ufb02", "fl")
        .replace("\ufb03", "ffi")
        .replace("\ufb04", "ffl")
        .replace("\u00a0", " ")
    )
    text = re.sub(r"(?<=[A-Za-z])[\u01af\u01b0](?=[A-Za-z])", "ff", text)
    text = (
        text
        .replace("\r\n", "\n")
        .replace("\r", "\n")
    )
    raw_lines = [re.sub(r"\s+", " ", ln).strip() for ln in text.split("\n")]
    cleaned_lines: list[str] = []
    for idx, s in enumerate(raw_lines):
        if not s:
            continue
        if _BOILERPLATE_LINE_RE.match(s):
            continue
        if _EXTRA_BOILERPLATE_LINE_RE.match(s):
            continue
        if re.fullmatch(r"\d{1,3}", s):
            continue
        # Signature blocks print the signer's name one word per line
        # ("Anur" / "Gurugopala" / ...). Drop 1-2 word name fragments that sit
        # right next to a digital-signature / company-secretary marker.
        if len(s.split()) <= 2 and len(s) <= 24 and not re.search(r"\d|:|\.$", s):
            window = " ".join(raw_lines[max(0, idx - 4): idx + 5])
            if _SIGNATURE_CONTEXT_RE.search(window) and not _SPEAKER_LABEL_RE.search("\n" + s):
                continue
        cleaned_lines.append(s)
    return "\n".join(cleaned_lines)


def _pdf_page_texts(pdf_bytes: bytes, max_pages: int | None = None) -> list[str]:
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        n = len(doc) if max_pages is None else min(len(doc), max_pages)
        return [doc[i].get_text("text") or "" for i in range(n)]
    finally:
        doc.close()


_WEBSITE_POINTER_RE = re.compile(
    r"(?:uploaded|hosted|available|placed|published|posted)\s+(?:on|at)\s+(?:the\s+)?(?:company[’']?s?\s+)?(?:website|web\s*site)"
    r"|(?:company[’']?s?\s+)?(?:website|web\s*site)\s+(?:at|link)"
    r"|available\s+(?:at|on)\s+(?:the\s+)?(?:below|following)\s+(?:link|url|website)",
    re.I,
)


def is_cover_letter_only_transcript(pdf_bytes: bytes) -> tuple[bool, str | None]:
    """Detect a BSE 'transcript' filing that is only an exchange cover letter.

    Example (Maruti Suzuki, 02 Nov 2026): a 1-page Regulation 30 intimation saying the
    transcript "has been uploaded on the Company's website at the below link", signed by
    the Company Secretary, with no management remarks or Q&A.

    Returns (is_cover_letter_only, company_website_url_mentioned_in_letter).
    """
    try:
        pages = _pdf_page_texts(pdf_bytes)
    except Exception:
        return False, None
    if not pages:
        return False, None
    full = "\n".join(pages)
    urls = re.findall(r"https?\s*:?\s*/?/?\s*[^\s]+", full)
    website = None
    for u in urls:
        cleaned = re.sub(r"\s+", "", u).rstrip(".;,)")
        if "bseindia" in cleaned or "nseindia" in cleaned:
            continue
        website = cleaned
        break
    if len(pages) > 3:
        return False, website
    if any(_page_has_spoken_commentary(p) for p in pages):
        return False, website
    joined = re.sub(r"\s+", " ", full)
    lower = joined.lower()
    letter_hits = sum(1 for m in _EXCHANGE_LETTER_MARKERS if m in lower)
    mentions_transcript = "transcript" in lower
    points_to_website = bool(_WEBSITE_POINTER_RE.search(joined))
    if mentions_transcript and points_to_website and letter_hits >= 2:
        return True, website
    # Short exchange intimation without any speech, dominated by letter boilerplate.
    if letter_hits >= 4 and len(full.strip()) < 3000 and not _prose_lines(full)[2:]:
        return True, website
    return False, website


def extract_concall_excerpt_from_pdf(pdf_bytes: bytes) -> tuple[str, int]:
    """Extract clean management commentary / opening remarks from a concall PDF.

    Skips leading exchange intimation letters, title pages and participant rosters,
    and strips residual letterhead / signature / URL lines before the text is sent
    to Sarvam Translate. Returns (excerpt_text, page_count).
    """
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        page_count = len(doc)
        if page_count == 0:
            return "", 0

        scan = min(page_count, 14)
        raw_pages = [doc[i].get_text("text") or "" for i in range(scan)]

        # Find where the call itself begins: skip leading letter / roster pages.
        start_idx = 0
        while start_idx < scan:
            raw = raw_pages[start_idx]
            leading_noise = (
                _is_exchange_letter_page(raw)
                or _is_roster_or_title_page(raw)
                or (not _page_has_spoken_commentary(raw) and _is_cover_or_title_page(raw))
            )
            if leading_noise and not _page_has_spoken_commentary(raw):
                start_idx += 1
                continue
            break
        if start_idx >= scan:
            start_idx = 0  # nothing looked like speech; fall back to legacy behaviour

        collected: list[str] = []
        total_chars = 0
        started = False

        for page_idx in range(start_idx, scan):
            raw = raw_pages[page_idx]
            if not started and start_idx == 0 and _is_cover_or_title_page(raw) and not _page_has_spoken_commentary(raw):
                continue
            cleaned = _clean_page_lines(raw)
            if len(cleaned) < 120:
                continue

            paragraphs = [p.strip() for p in re.split(r"\n{2,}", cleaned) if p.strip()]
            if not paragraphs:
                paragraphs = [cleaned]

            filtered_paras: list[str] = []
            for p in paragraphs:
                p_low = p.lower()
                if not started and any(m in p_low for m in _SAFE_HARBOR_MARKERS) and len(p) < 900:
                    continue
                filtered_paras.append(p)

            page_body = "\n".join(filtered_paras).strip()
            if not page_body:
                continue

            started = True
            collected.append(page_body)
            total_chars += len(page_body)
            if total_chars >= EXCERPT_MAX_CHARS:
                break

        if not collected:
            for page_idx in range(min(page_count, 4)):
                cleaned = _clean_page_lines(doc[page_idx].get_text("text") or "")
                if cleaned:
                    collected.append(cleaned)
                    if sum(len(c) for c in collected) >= EXCERPT_MAX_CHARS:
                        break

        full_text = "\n\n".join(collected).strip()
        full_text = _drop_leading_letter_remnants(full_text)
        if len(full_text) > EXCERPT_MAX_CHARS:
            window = full_text[:EXCERPT_MAX_CHARS]
            cut = max(window.rfind(". "), window.rfind(".\n"), window.rfind("? "), window.rfind("! "))
            if cut >= EXCERPT_MIN_CHARS:
                full_text = window[: cut + 1].strip()
            else:
                full_text = window.rstrip() + "…"

        return full_text, page_count
    finally:
        doc.close()


_LETTER_REMNANT_RE = re.compile(
    r"please find enclosed|for your information and records|digitally signed|to all stock exchanges|"
    r"department of corporate services|membership no|kindly take the same on record",
    re.I,
)


def _drop_leading_letter_remnants(text: str) -> str:
    """If an excerpt still opens with exchange-letter text, cut to the first spoken line."""
    head = text[:1200]
    if not _LETTER_REMNANT_RE.search(head):
        return text
    lines = text.split("\n")
    for i, ln in enumerate(lines):
        if _SPEECH_CUE_RE.search(ln) or (len(ln.split()) >= 12 and not _LETTER_REMNANT_RE.search(ln)):
            # back up to a speaker label directly above, if present
            j = i - 1 if i > 0 and re.fullmatch(r"[A-Z][A-Za-z.'\- ]{2,40}:?", lines[i - 1].strip()) else i
            candidate = "\n".join(lines[j:]).strip()
            if len(candidate) >= 400:
                return candidate
            break
    return text


def extract_results_excerpt_from_pdf(pdf_bytes: bytes) -> tuple[str, int]:
    """Extract readable text from a quarterly results PDF, skipping its exchange cover letter."""
    try:
        pages = _pdf_page_texts(pdf_bytes, 8)
    except Exception:
        return "", 0
    parts: list[str] = []
    for raw in pages:
        if _is_exchange_letter_page(raw) or (_is_cover_or_title_page(raw) and not _prose_lines(raw)):
            continue
        cleaned = _clean_page_lines(raw)
        if cleaned:
            parts.append(cleaned)
        if sum(len(p) for p in parts) >= EXCERPT_MAX_CHARS:
            break
    text = "\n\n".join(parts).strip()
    if len(text) > EXCERPT_MAX_CHARS:
        text = text[:EXCERPT_MAX_CHARS].rstrip() + "…"
    return text, len(pages)


COVER_LETTER_NOTICE = (
    "This BSE filing is a cover letter pointing to the company’s website — "
    "no full transcript PDF was attached."
)


def _bse_announcement_rows(scrip_code: str) -> list[dict[str, Any]]:
    """Return BSE announcement rows for a scrip over the rolling window (page 1)."""
    today = datetime.date.today()
    prev_date = today - datetime.timedelta(days=BSE_WINDOW_DAYS)
    params = {
        "pageno": 1,
        "strCat": "-1",
        "strPrevDate": prev_date.strftime("%Y%m%d"),
        "strScrip": scrip_code,
        "strSearch": "P",
        "strToDate": today.strftime("%Y%m%d"),
        "strType": "C",
        "subcategory": "-1",
    }
    resp = _http_get(BSE_ANN_URL, params=params, headers=BSE_HEADERS, impersonate="chrome", timeout=BSE_PDF_TIMEOUT_SECONDS)
    if resp.status_code != 200:
        return []
    payload = resp.json()
    rows = payload.get("Table") or []
    return rows if isinstance(rows, list) else []


def _pick_results_row(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Prefer the actual 'Financial Results' filing over later 'reference to results' letters."""
    candidates = [r for r in rows if isinstance(r, dict) and _is_financial_results_announcement(r)]
    if not candidates:
        return None
    for r in candidates:
        if "financial result" in str(r.get("SUBCATNAME") or "").lower():
            return r
    return candidates[0]


def _results_link(results_row: dict[str, Any] | None) -> tuple[str | None, str | None]:
    if not results_row:
        return None, None
    res_att = str(results_row.get("ATTACHMENTNAME") or "").strip()
    if not res_att:
        return None, None
    return f"{BSE_ATTACH_LIVE}{res_att.lstrip('/')}", _format_bse_date_ist(results_row.get("NEWS_DT"))


def _fetch_from_bse(input_symbol: str, resolved_symbol: str) -> dict[str, Any] | None:
    """Query BSE public announcements API (6-month window) and download latest transcript PDF.

    If the latest 'Earnings Call Transcript' filing is only an exchange cover letter
    (transcript hosted on the company's website), look for an older full transcript on
    BSE and report the cover letter honestly instead of returning the letter text.
    """
    resolved = _resolve_bse_scrip(resolved_symbol)
    if not resolved:
        return None
    scrip_code, company_name = resolved

    rows = _bse_announcement_rows(scrip_code)
    if not rows:
        return None

    transcript_rows = [r for r in rows if isinstance(r, dict) and _is_transcript_announcement(r)]
    results_row = _pick_results_row(rows)

    if not transcript_rows:
        return None

    latest_results_pdf_url, latest_results_date = _results_link(results_row)

    cover_letter: dict[str, Any] | None = None
    for idx, transcript_row in enumerate(transcript_rows[:4]):
        att_name = str(transcript_row.get("ATTACHMENTNAME") or "").strip()
        downloaded = _download_bse_pdf(att_name)
        if not downloaded:
            if idx == 0:
                return None
            continue
        pdf_bytes, pdf_url = downloaded

        is_cover, website = is_cover_letter_only_transcript(pdf_bytes)
        if is_cover:
            if cover_letter is None:
                cover_letter = {
                    "row": transcript_row,
                    "pdf_url": pdf_url,
                    "website": website,
                    "page_count": len(_pdf_page_texts(pdf_bytes)),
                }
            continue

        excerpt, page_count = extract_concall_excerpt_from_pdf(pdf_bytes)
        if not excerpt:
            continue

        bse_company = str(transcript_row.get("SLONGNAME") or "").strip() or company_name
        headline = str(transcript_row.get("NEWSSUB") or transcript_row.get("HEADLINE") or "Earnings Call Transcript").strip()
        announced_date = _format_bse_date_ist(transcript_row.get("NEWS_DT"))

        out = {
            "live": True,
            "symbol": input_symbol,
            "resolved_symbol": resolved_symbol,
            "company": bse_company,
            "bse_code": scrip_code,
            "source": "BSE India",
            "headline": headline,
            "announced_date": announced_date,
            "pdf_url": pdf_url,
            "page_count": page_count,
            "excerpt": excerpt,
            "latest_results_pdf_url": latest_results_pdf_url,
            "latest_results_date": latest_results_date,
        }
        if cover_letter is not None:
            cl_date = _format_bse_date_ist(cover_letter["row"].get("NEWS_DT"))
            out.update(
                {
                    "cover_letter_only": True,
                    "cover_letter_pdf_url": cover_letter["pdf_url"],
                    "cover_letter_date": cl_date,
                    "company_website_url": cover_letter.get("website"),
                    "content_kind": "older_transcript",
                    "notice": (
                        f"{COVER_LETTER_NOTICE} Showing the previous full earnings call transcript "
                        f"filed on BSE ({announced_date or 'earlier filing'}) instead."
                    ),
                }
            )
        return out

    if cover_letter is None:
        return None

    # Latest filing (and older ones) are cover letters only. Hand the context back so the
    # caller can try the company-hosted transcript, then the quarterly results PDF.
    cl_row = cover_letter["row"]
    return {
        "live": False,
        "cover_letter_only": True,
        "symbol": input_symbol,
        "resolved_symbol": resolved_symbol,
        "company": str(cl_row.get("SLONGNAME") or "").strip() or company_name,
        "bse_code": scrip_code,
        "source": "BSE India",
        "headline": str(cl_row.get("NEWSSUB") or cl_row.get("HEADLINE") or "Earnings Call Transcript").strip(),
        "announced_date": _format_bse_date_ist(cl_row.get("NEWS_DT")),
        "pdf_url": cover_letter["pdf_url"],
        "cover_letter_pdf_url": cover_letter["pdf_url"],
        "cover_letter_date": _format_bse_date_ist(cl_row.get("NEWS_DT")),
        "company_website_url": cover_letter.get("website"),
        "page_count": cover_letter.get("page_count") or 1,
        "excerpt": "",
        "latest_results_pdf_url": latest_results_pdf_url,
        "latest_results_date": latest_results_date,
        "_results_attachment": str((results_row or {}).get("ATTACHMENTNAME") or "").strip() or None,
    }


def _results_fallback_from_cover_letter(cover: dict[str, Any]) -> dict[str, Any] | None:
    """Use the latest quarterly results PDF from BSE when no full transcript is available."""
    att = cover.get("_results_attachment")
    if not att:
        return None
    downloaded = _download_bse_pdf(att)
    if not downloaded:
        return None
    pdf_bytes, pdf_url = downloaded
    excerpt, page_count = extract_results_excerpt_from_pdf(pdf_bytes)
    if len(excerpt) < 200:
        return None
    out = {k: v for k, v in cover.items() if not k.startswith("_")}
    out.update(
        {
            "live": True,
            "source": "BSE India (Quarterly Results)",
            "content_kind": "quarterly_results",
            "pdf_url": pdf_url,
            "page_count": page_count,
            "excerpt": excerpt,
            "latest_results_pdf_url": pdf_url,
            "notice": (
                f"{COVER_LETTER_NOTICE} No earlier full transcript was found on BSE, so Bhav is showing "
                f"the latest quarterly results PDF filed on BSE ({cover.get('latest_results_date') or 'latest'}) instead."
            ),
        }
    )
    return out


def _parse_screener_concalls(html_text: str) -> tuple[str | None, str | None, str | None]:
    """Parse Screener.in public company HTML for (company_name, date_label, transcript_url).

    Only extracts public <a ...>Transcript</a> links inside the Concalls section.
    Never touches Screener's login-gated Raw PDF quarterly links.
    """
    h1_m = re.search(r"<h1[^>]*>(.*?)</h1>", html_text, re.I | re.S)
    company_name = html.unescape(re.sub(r"<[^>]+>", "", h1_m.group(1))).strip() if h1_m else None

    sec_m = re.search(
        r"Concalls\s*</h3>.*?<ul[^>]*class=['\"][^'\"]*list-links[^'\"]*['\"][^>]*>(.*?)</ul>",
        html_text,
        re.I | re.S,
    )
    if not sec_m:
        return company_name, None, None
    ul_html = sec_m.group(1)

    for li_m in re.finditer(r"<li[^>]*>(.*?)</li>", ul_html, re.I | re.S):
        li = li_m.group(1)
        a_m = re.search(
            r"<a[^>]+href=['\"](https?://[^'\"]+)['\"][^>]*>\s*Transcript\s*</a>",
            li,
            re.I | re.S,
        )
        if not a_m:
            continue
        href = html.unescape(a_m.group(1)).strip()
        date_m = re.search(r"<div[^>]*>([^<]{3,20})</div>", li, re.I | re.S)
        date_label = html.unescape(date_m.group(1)).strip() if date_m else ""
        return company_name, date_label, href

    return company_name, None, None


def _fetch_from_screener(input_symbol: str, resolved_symbol: str) -> dict[str, Any] | None:
    """Fallback: fetch latest public Transcript PDF from Screener.in company page."""
    url = SCREENER_COMPANY_URL.format(symbol=resolved_symbol)
    resp = _http_get(url, headers=SCREENER_HEADERS, impersonate="chrome", timeout=16.0)
    if resp.status_code != 200 or not resp.text:
        return None

    company_name, date_label, transcript_url = _parse_screener_concalls(resp.text)
    if not transcript_url:
        return None

    downloaded = _download_direct_pdf(transcript_url)
    if not downloaded:
        return None
    pdf_bytes, final_pdf_url = downloaded

    if is_cover_letter_only_transcript(pdf_bytes)[0]:
        return None
    excerpt, page_count = extract_concall_excerpt_from_pdf(pdf_bytes)
    if not excerpt:
        return None

    known = KNOWN_BSE_SCRIP_CODES.get(resolved_symbol)
    bse_code = known[0] if known else None
    final_company = company_name or (known[1] if known else resolved_symbol)

    return {
        "live": True,
        "symbol": input_symbol,
        "resolved_symbol": resolved_symbol,
        "company": final_company,
        "bse_code": bse_code,
        "source": "Screener.in",
        "headline": f"{final_company} Earnings Call Transcript ({date_label or 'Latest'})",
        "announced_date": date_label or "Latest",
        "pdf_url": final_pdf_url,
        "page_count": page_count,
        "excerpt": excerpt,
        "latest_results_pdf_url": None,
        "latest_results_date": None,
    }


def _fetch_live_concall_sync(raw_symbol: str) -> dict[str, Any]:
    """Synchronous live concall fetch with 15-minute in-memory cache."""
    input_symbol, resolved_symbol = normalize_concall_symbol(raw_symbol)

    now = time.time()
    cached = _LIVE_CONCALL_CACHE.get(resolved_symbol)
    if cached and (now - cached[0]) < CACHE_TTL_SECONDS:
        out = dict(cached[1])
        out["symbol"] = input_symbol
        out["cached"] = True
        return out

    bse_err: str | None = None
    cover: dict[str, Any] | None = None
    try:
        bse_res = _fetch_from_bse(input_symbol, resolved_symbol)
        if bse_res and bse_res.get("live"):
            bse_res["cached"] = False
            _LIVE_CONCALL_CACHE[resolved_symbol] = (now, dict(bse_res))
            return bse_res
        if bse_res and bse_res.get("cover_letter_only"):
            cover = bse_res
    except Exception as exc:
        bse_err = str(exc)

    try:
        scr_res = _fetch_from_screener(input_symbol, resolved_symbol)
        if scr_res and scr_res.get("live"):
            if cover is not None:
                host = urlparse(str(scr_res.get("pdf_url") or "")).netloc.lower()
                where = (
                    "the full transcript hosted on the company's website"
                    if host and "screener" not in host and "bseindia" not in host
                    else "the full transcript linked from Screener.in"
                )
                scr_res.update(
                    {
                        "cover_letter_only": True,
                        "cover_letter_pdf_url": cover.get("cover_letter_pdf_url"),
                        "cover_letter_date": cover.get("cover_letter_date"),
                        "company_website_url": cover.get("company_website_url"),
                        "content_kind": "company_transcript",
                        "latest_results_pdf_url": cover.get("latest_results_pdf_url"),
                        "latest_results_date": cover.get("latest_results_date"),
                        "notice": (
                            f"{COVER_LETTER_NOTICE} No earlier full transcript was found on BSE, so Bhav is showing "
                            f"{where} ({scr_res.get('announced_date') or 'latest'}) instead."
                        ),
                    }
                )
                if cover.get("company"):
                    scr_res["company"] = cover["company"]
            scr_res["cached"] = False
            _LIVE_CONCALL_CACHE[resolved_symbol] = (now, dict(scr_res))
            return scr_res
    except Exception:
        pass

    if cover is not None:
        try:
            res_fallback = _results_fallback_from_cover_letter(cover)
        except Exception:
            res_fallback = None
        if res_fallback:
            res_fallback["cached"] = False
            _LIVE_CONCALL_CACHE[resolved_symbol] = (now, dict(res_fallback))
            return res_fallback
        out = {k: v for k, v in cover.items() if not k.startswith("_")}
        out["live"] = False
        out["content_kind"] = "cover_letter_only"
        out["note"] = (
            f"{COVER_LETTER_NOTICE} No earlier full transcript or quarterly results PDF could be loaded "
            "for this company right now."
        )
        out["cached"] = False
        return out

    note = (
        f"No live earnings call transcript PDF found for {resolved_symbol} in the last 6 months "
        "on BSE India or Screener.in (or upstream is temporarily unavailable)."
    )
    if bse_err:
        note = f"{note} Please retry in a moment or try TCS, INFY, ZOMATO, HDFCBANK, or RELIANCE."
    return {
        "live": False,
        "symbol": input_symbol,
        "resolved_symbol": resolved_symbol,
        "company": KNOWN_BSE_SCRIP_CODES.get(resolved_symbol, ("", resolved_symbol))[1],
        "bse_code": KNOWN_BSE_SCRIP_CODES.get(resolved_symbol, (None, ""))[0],
        "source": None,
        "headline": None,
        "announced_date": None,
        "pdf_url": None,
        "page_count": 0,
        "excerpt": "",
        "latest_results_pdf_url": None,
        "latest_results_date": None,
        "note": note,
    }


async def fetch_live_concall(raw_symbol: str) -> dict[str, Any]:
    """Fetch the latest live earnings concall transcript for any NSE/BSE stock."""
    normalize_concall_symbol(raw_symbol)
    return await asyncio.to_thread(_fetch_live_concall_sync, raw_symbol)


def _extract_fallback_takeaways(excerpt: str, company: str) -> list[str]:
    """Deterministic fallback takeaway extractor (never fabricates numbers)."""
    sentences = [
        re.sub(r"\s+", " ", s).strip()
        for s in re.split(r"(?<=[.!?])\s+", excerpt)
        if len(s.strip()) >= 40
    ]
    numeric_sents = [
        s
        for s in sentences
        if re.search(r"(?:₹|Rs\.?|INR|\$|%|crore|billion|million|bps|YoY|QoQ|\d+\.\d+)", s, re.I)
    ]
    chosen = numeric_sents[:4] if len(numeric_sents) >= 2 else sentences[:4]
    if not chosen:
        return [f"Management commentary extracted from {company}'s latest earnings call transcript."]
    return [s[:240] + ("…" if len(s) > 240 else "") for s in chosen]



# v11.9: translated takeaways cache — (lang, english bullet) -> translated bullet.
_TAKEAWAY_TRANSLATION_CACHE: dict[tuple[str, str], str] = {}


async def translate_takeaways(
    takeaways: list[str],
    lang: str,
    client: SarvamClient | None,
) -> tuple[list[str], bool]:
    """Translate key management takeaways into the target language (cached).

    Returns (takeaways_in_target_language, translated_ok). English or failures return the
    original bullets with translated_ok=False.
    """
    bullets = [str(t).strip() for t in (takeaways or []) if str(t).strip()]
    if not bullets or lang == "en-IN" or client is None or not client.is_configured:
        return bullets, False
    missing = [b for b in bullets if (lang, b) not in _TAKEAWAY_TRANSLATION_CACHE]
    if missing:
        joined = "\n".join(f"- {b}" for b in missing)
        try:
            res = await client.translate_text(
                joined[:950],
                source_language_code="en-IN",
                target_language_code=lang,
                mode="formal",
            )
            out_lines = [
                ln.strip().lstrip("-•* ").strip()
                for ln in (res.translated_text or "").splitlines()
                if ln.strip().lstrip("-•* ").strip()
            ]
            if len(out_lines) == len(missing):
                for src, dst in zip(missing, out_lines):
                    _TAKEAWAY_TRANSLATION_CACHE[(lang, src)] = dst
            else:
                # Line structure changed: translate each bullet separately.
                for src in missing:
                    one = await client.translate_text(
                        src[:950],
                        source_language_code="en-IN",
                        target_language_code=lang,
                        mode="formal",
                    )
                    if one.translated_text and one.translated_text.strip():
                        _TAKEAWAY_TRANSLATION_CACHE[(lang, src)] = one.translated_text.strip().lstrip("-•* ").strip()
        except Exception:
            return bullets, False
    translated = [_TAKEAWAY_TRANSLATION_CACHE.get((lang, b), b) for b in bullets]
    ok = all((lang, b) in _TAKEAWAY_TRANSLATION_CACHE for b in bullets)
    return translated, ok


async def translate_live_concall(
    raw_symbol: str,
    *,
    target_language: str = "hi-IN",
    client: SarvamClient | None = None,
    provided_excerpt: str | None = None,
    provided_pdf_url: str | None = None,
) -> dict[str, Any]:
    """Fetch (or use provided) live concall excerpt, translate via Sarvam Translate, and extract takeaways."""
    t_total = time.perf_counter()
    input_symbol, resolved_symbol = normalize_concall_symbol(raw_symbol)
    lang = target_language if target_language in SUPPORTED_LANGUAGES else "hi-IN"
    _lang_meta = SUPPORTED_LANGUAGES.get(lang)
    if isinstance(_lang_meta, dict):
        lang_name = str(_lang_meta.get("label") or _lang_meta.get("name") or lang)
    else:
        lang_name = str(_lang_meta or "Hindi")

    pipeline_trace: list[dict[str, Any]] = []

    t_feed = time.perf_counter()
    if provided_excerpt and provided_excerpt.strip():
        known = KNOWN_BSE_SCRIP_CODES.get(resolved_symbol)
        feed_data: dict[str, Any] = {
            "live": True,
            "symbol": input_symbol,
            "resolved_symbol": resolved_symbol,
            "company": known[1] if known else resolved_symbol,
            "bse_code": known[0] if known else None,
            "source": "BSE India" if (provided_pdf_url and "bseindia.com" in provided_pdf_url) else "Provided Excerpt",
            "headline": f"{resolved_symbol} Earnings Call Transcript",
            "announced_date": "Latest",
            "pdf_url": provided_pdf_url,
            "page_count": 0,
            "excerpt": provided_excerpt.strip()[:EXCERPT_MAX_CHARS],
            "latest_results_pdf_url": None,
            "latest_results_date": None,
            "cached": False,
        }
    else:
        feed_data = await fetch_live_concall(raw_symbol)

    feed_ms = round((time.perf_counter() - t_feed) * 1000, 1)
    if not feed_data.get("live") or not feed_data.get("excerpt"):
        return {
            **feed_data,
            "target_language": lang,
            "target_language_name": lang_name,
            "original_excerpt": "",
            "translated_excerpt": "",
            "translated_summary": "",
            "takeaways": [],
            "translation_note": feed_data.get("note") or "Live concall transcript unavailable.",
            "pipeline_trace": [
                {
                    "step": "live_feed",
                    "product": "BSE/Screener Live Feed",
                    "detail": feed_data.get("note") or f"No transcript found for {resolved_symbol}",
                    "latency_ms": feed_ms,
                    "status": "unavailable",
                }
            ],
            "latency_ms": round((time.perf_counter() - t_total) * 1000, 1),
        }

    excerpt = str(feed_data["excerpt"]).strip()
    company = str(feed_data.get("company") or resolved_symbol)
    source = str(feed_data.get("source") or "BSE India")

    pipeline_trace.append(
        {
            "step": "live_feed",
            "product": f"{source} Live Feed",
            "detail": (
                f"Resolved {input_symbol}"
                + (f" → {resolved_symbol}" if resolved_symbol != input_symbol else "")
                + f" ({feed_data.get('announced_date') or 'Latest'})"
                + (" [15m cache]" if feed_data.get("cached") else "")
            ),
            "latency_ms": feed_ms,
            "status": "cached" if feed_data.get("cached") else "live",
        }
    )
    pipeline_trace.append(
        {
            "step": "pdf_extract",
            "product": "PyMuPDF",
            "detail": f"Extracted {len(excerpt):,} chars of management commentary ({feed_data.get('page_count') or 0} PDF pages)",
            "latency_ms": 0.0,
            "status": "live",
        }
    )

    t_llm = time.perf_counter()
    takeaways: list[str] = []
    english_summary = ""
    if client is not None and client.is_configured:
        try:
            prompt = (
                f"You are Bhav, an Indian equity research analyst. Read this live earnings call transcript excerpt "
                f"for {company} ({resolved_symbol}) and return ONLY:\n"
                "1) 4 concise bullet takeaways (starting with '- ') capturing exact management numbers, guidance, "
                "margin/growth commentary, or key risks strictly present in the excerpt.\n"
                "2) A final line starting with 'SPOKEN_SUMMARY: ' (2 crisp sentences, max 55 words) summarizing "
                "the core takeaway for an Indian retail investor.\n"
                "Do NOT invent any number not in the excerpt.\n\n"
                f"EXCERPT:\n{excerpt[:3200]}"
            )
            chat_res = await client.chat_completion(
                [{"role": "user", "content": prompt}],
                temperature=0.0,
                max_tokens=420,
                reasoning_effort="none",
            )
            raw_out = chat_res.content or ""
            for line in raw_out.splitlines():
                s = line.strip()
                if s.upper().startswith("SPOKEN_SUMMARY:"):
                    english_summary = s.split(":", 1)[1].strip()
                elif s.startswith(("-", "•", "*")):
                    bullet = s.lstrip("-•* ").strip()
                    if bullet:
                        takeaways.append(bullet)
            pipeline_trace.append(
                {
                    "step": "takeaways",
                    "product": "Sarvam 105B",
                    "detail": f"Extracted {len(takeaways)} management takeaways grounded in live transcript",
                    "latency_ms": round(chat_res.latency_ms, 1),
                    "status": "live",
                }
            )
        except Exception:
            takeaways = _extract_fallback_takeaways(excerpt, company)
            pipeline_trace.append(
                {
                    "step": "takeaways",
                    "product": "Sarvam 105B",
                    "detail": "Used deterministic transcript highlight extraction (LLM temporarily unavailable)",
                    "latency_ms": round((time.perf_counter() - t_llm) * 1000, 1),
                    "status": "fallback",
                }
            )
    else:
        takeaways = _extract_fallback_takeaways(excerpt, company)
        pipeline_trace.append(
            {
                "step": "takeaways",
                "product": "Sarvam 105B",
                "detail": "Offline highlight extraction (connect SARVAM_API_KEY for live 105B synthesis)",
                "latency_ms": round((time.perf_counter() - t_llm) * 1000, 1),
                "status": "offline",
            }
        )

    if not takeaways:
        takeaways = _extract_fallback_takeaways(excerpt, company)
    if not english_summary:
        english_summary = f"{company} latest concall: " + " ".join(takeaways[:2])
        english_summary = english_summary[:450]

    # v11.9: show the KEY MANAGEMENT TAKEAWAYS in the chosen language first.
    takeaways_en = list(takeaways)
    takeaways_translated = False

    t_tr = time.perf_counter()
    translated_excerpt = excerpt
    translated_summary = english_summary
    translation_note: str | None = None

    if lang == "en-IN":
        pipeline_trace.append(
            {
                "step": "translate",
                "product": "Sarvam Translate",
                "detail": "English selected (no translation needed)",
                "latency_ms": 0.0,
                "status": "skipped",
            }
        )
    elif client is not None and client.is_configured:
        try:
            tr_main = await client.translate_text(
                excerpt[:1800],
                source_language_code="en-IN",
                target_language_code=lang,
                mode="formal",
            )
            translated_excerpt = tr_main.translated_text or excerpt
            tr_sum = await client.translate_text(
                english_summary[:650],
                source_language_code="en-IN",
                target_language_code=lang,
                mode="formal",
            )
            translated_summary = tr_sum.translated_text or english_summary
            pipeline_trace.append(
                {
                    "step": "translate",
                    "product": "Sarvam Translate",
                    "detail": f"Translated live concall & spoken takeaway into {lang_name} ({lang})",
                    "latency_ms": round(tr_main.latency_ms + tr_sum.latency_ms, 1),
                    "status": "live",
                }
            )
        except Exception:
            translation_note = f"Live Sarvam Translate to {lang_name} is temporarily unavailable; showing English excerpt."
            translated_excerpt = excerpt
            translated_summary = english_summary
            pipeline_trace.append(
                {
                    "step": "translate",
                    "product": "Sarvam Translate",
                    "detail": f"Fallback used for {lang_name}",
                    "latency_ms": round((time.perf_counter() - t_tr) * 1000, 1),
                    "status": "fallback",
                }
            )
    else:
        translation_note = f"Offline mode: connect SARVAM_API_KEY for live Sarvam Translate into {lang_name}."
        translated_excerpt = f"[Offline preview — connect SARVAM_API_KEY for live {lang_name} translation] {excerpt}"
        translated_summary = english_summary
        pipeline_trace.append(
            {
                "step": "translate",
                "product": "Sarvam Translate",
                "detail": f"Offline preview ({lang_name})",
                "latency_ms": round((time.perf_counter() - t_tr) * 1000, 1),
                "status": "offline",
            }
        )

    if lang != "en-IN" and not translation_note:
        t_tk = time.perf_counter()
        translated_bullets, takeaways_translated = await translate_takeaways(takeaways_en, lang, client)
        if takeaways_translated:
            takeaways = translated_bullets
        pipeline_trace.append(
            {
                "step": "takeaways_translate",
                "product": "Sarvam Translate",
                "detail": (
                    f"Translated {len(takeaways)} key management takeaways into {lang_name}"
                    if takeaways_translated
                    else f"Takeaway translation into {lang_name} unavailable; showing English takeaways"
                ),
                "latency_ms": round((time.perf_counter() - t_tk) * 1000, 1),
                "status": "live" if takeaways_translated else "fallback",
            }
        )

    pipeline_trace.append(
        {
            "step": "tts",
            "product": "Bulbul",
            "detail": f"bulbul:v3 ready to speak {lang_name} takeaway via /api/tts",
            "latency_ms": 0.0,
            "status": "ready",
        }
    )

    return {
        "live": True,
        "symbol": input_symbol,
        "resolved_symbol": resolved_symbol,
        "company": company,
        "bse_code": feed_data.get("bse_code"),
        "source": source,
        "headline": feed_data.get("headline"),
        "announced_date": feed_data.get("announced_date"),
        "pdf_url": feed_data.get("pdf_url"),
        "page_count": feed_data.get("page_count") or 0,
        "latest_results_pdf_url": feed_data.get("latest_results_pdf_url"),
        "latest_results_date": feed_data.get("latest_results_date"),
        "cover_letter_only": bool(feed_data.get("cover_letter_only")),
        "cover_letter_pdf_url": feed_data.get("cover_letter_pdf_url"),
        "cover_letter_date": feed_data.get("cover_letter_date"),
        "company_website_url": feed_data.get("company_website_url"),
        "content_kind": feed_data.get("content_kind") or "transcript",
        "notice": feed_data.get("notice"),
        "target_language": lang,
        "target_language_name": lang_name,
        "original_excerpt": excerpt,
        "translated_excerpt": translated_excerpt,
        "translated_summary": translated_summary,
        "takeaways": takeaways,
        "takeaways_en": takeaways_en,
        "takeaways_language": lang if takeaways_translated else "en-IN",
        "takeaways_translated": takeaways_translated,
        "translation_note": translation_note,
        "pipeline_trace": pipeline_trace,
        "latency_ms": round((time.perf_counter() - t_total) * 1000, 1),
    }


# ---------------------------------------------------------------------------
# Bhav v11.2: Live BSE Corporate Announcements / Updates feed
# ---------------------------------------------------------------------------

ANNOUNCEMENTS_CACHE_TTL_SECONDS = 600.0  # 10 minutes
ANNOUNCEMENTS_WINDOW_DAYS = 90  # 3-month rolling window
ANNOUNCEMENTS_UNAVAILABLE_NOTE = "Live BSE announcements temporarily unavailable"

# resolved_symbol -> (timestamp, payload)
_LIVE_ANNOUNCEMENTS_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}


def clear_live_announcements_cache() -> None:
    """Clear the 10-minute in-memory live BSE announcements cache."""
    _LIVE_ANNOUNCEMENTS_CACHE.clear()


def _http_head(url: str, *, headers: dict[str, str] | None = None, timeout: float = 8.0) -> Any:
    """Wrapper around curl_cffi.requests.head (easy to mock in unit tests)."""
    return cffi_requests.head(url, headers=headers, impersonate="chrome", timeout=timeout, allow_redirects=True)


def _resolve_bse_attachment_url(attachment_name: str) -> str | None:
    """Return the AttachLive PDF URL, falling back to AttachHis when AttachLive is 404."""
    clean_att = (attachment_name or "").strip().lstrip("/")
    if not clean_att or "/" in clean_att or ".." in clean_att:
        return None
    live_url = f"{BSE_ATTACH_LIVE}{clean_att}"
    try:
        resp = _http_head(live_url, headers=BSE_HEADERS, timeout=8.0)
        if resp.status_code == 404:
            return f"{BSE_ATTACH_HIS}{clean_att}"
    except Exception:
        pass
    return live_url


def _clean_bse_text(value: Any) -> str:
    text = html.unescape(str(value or ""))
    text = text.replace("''", "'")
    return re.sub(r"\s+", " ", text).strip()


def _announcement_headline(row: dict[str, Any]) -> str:
    newssub = _clean_bse_text(row.get("NEWSSUB"))
    headline = _clean_bse_text(row.get("HEADLINE"))
    generic = (not newssub) or newssub.lower().startswith("announcement under regulation 30")
    if generic and headline:
        return headline
    return newssub or headline or "BSE corporate announcement"


def _fetch_live_announcements_sync(raw_symbol: str, limit: int = 5) -> dict[str, Any]:
    input_symbol, resolved_symbol = normalize_symbol_or_company_name(raw_symbol)
    limit = max(1, min(int(limit or 5), 10))

    now = time.time()
    cached = _LIVE_ANNOUNCEMENTS_CACHE.get(resolved_symbol)
    if cached and (now - cached[0]) < ANNOUNCEMENTS_CACHE_TTL_SECONDS:
        out = dict(cached[1])
        out["symbol"] = input_symbol
        out["items"] = list(cached[1].get("items") or [])[:limit]
        out["cached"] = True
        return out

    def _unavailable(company: str | None = None, bse_code: str | None = None) -> dict[str, Any]:
        known = KNOWN_BSE_SCRIP_CODES.get(resolved_symbol)
        return {
            "live": False,
            "symbol": input_symbol,
            "resolved_symbol": resolved_symbol,
            "company": company or (known[1] if known else resolved_symbol),
            "bse_code": bse_code or (known[0] if known else None),
            "source": "BSE India",
            "items": [],
            "note": ANNOUNCEMENTS_UNAVAILABLE_NOTE,
        }

    try:
        resolved = _resolve_bse_scrip(resolved_symbol)
        if not resolved:
            return _unavailable()
        scrip_code, company_name = resolved

        today = datetime.date.today()
        prev_date = today - datetime.timedelta(days=ANNOUNCEMENTS_WINDOW_DAYS)
        params = {
            "pageno": 1,
            "strCat": "-1",
            "strPrevDate": prev_date.strftime("%Y%m%d"),
            "strScrip": scrip_code,
            "strSearch": "P",
            "strToDate": today.strftime("%Y%m%d"),
            "strType": "C",
            "subcategory": "-1",
        }
        resp = _http_get(BSE_ANN_URL, params=params, headers=BSE_HEADERS, impersonate="chrome", timeout=16.0)
        if resp.status_code != 200:
            return _unavailable(company_name, scrip_code)
        payload = resp.json()
        rows = payload.get("Table") if isinstance(payload, dict) else None
        if not isinstance(rows, list):
            return _unavailable(company_name, scrip_code)
    except Exception:
        return _unavailable()

    rows = [r for r in rows if isinstance(r, dict)]
    rows.sort(key=lambda r: str(r.get("NEWS_DT") or r.get("DT_TM") or ""), reverse=True)

    company = company_name
    items: list[dict[str, Any]] = []
    for row in rows[:10]:
        company = _clean_bse_text(row.get("SLONGNAME")) or company
        if len(items) >= limit:
            continue
        category = _clean_bse_text(row.get("SUBCATNAME")) or _clean_bse_text(row.get("CATEGORYNAME")) or "Update"
        items.append(
            {
                "headline": _announcement_headline(row),
                "category": category,
                "announced_date_ist": _format_bse_date_ist(row.get("NEWS_DT") or row.get("DT_TM")),
                "pdf_url": _resolve_bse_attachment_url(str(row.get("ATTACHMENTNAME") or "")),
            }
        )

    result = {
        "live": True,
        "symbol": input_symbol,
        "resolved_symbol": resolved_symbol,
        "company": company,
        "bse_code": scrip_code,
        "source": "BSE India",
        "items": items,
        "window_days": ANNOUNCEMENTS_WINDOW_DAYS,
        "cached": False,
    }
    _LIVE_ANNOUNCEMENTS_CACHE[resolved_symbol] = (now, dict(result))
    return result


async def fetch_live_announcements(symbol: str, limit: int = 5) -> dict[str, Any]:
    """Fetch the latest official BSE corporate announcements for any NSE/BSE stock."""
    normalize_symbol_or_company_name(symbol)
    return await asyncio.to_thread(_fetch_live_announcements_sync, symbol, limit)


def _is_presentation_announcement(row: dict[str, Any]) -> bool:
    blob = " ".join(
        str(row.get(k) or "")
        for k in ("SUBCATNAME", "CATEGORYNAME", "NEWSSUB", "HEADLINE", "MORE")
    ).lower()
    return any(
        kw in blob
        for kw in ("investor presentation", "earnings presentation", "analyst presentation", "presentation")
    )


def _is_substantive_bse_pdf(pdf_bytes: bytes, *, kind: str) -> tuple[bool, int]:
    """Verify a downloaded BSE PDF has readable text and is not a 1-page cover letter."""
    pages = _pdf_page_texts(pdf_bytes, max_pages=5)
    if not pages:
        return False, 0
    is_cover, _ = is_cover_letter_only_transcript(pdf_bytes)
    if is_cover:
        return False, len(pages)
    total_chars = sum(len(p.strip()) for p in pages)
    if total_chars < 180:
        return False, len(pages)
    # Count full pages quickly via pymupdf for metadata
    try:
        import pymupdf
        doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
        full_count = len(doc)
        doc.close()
    except Exception:
        full_count = len(pages)
    if kind == "financial_results" and full_count == 1 and total_chars < 450:
        # 1-page bare intimation / cover note with no actual financial tables
        return False, full_count
    return True, full_count


def _resolve_live_filing_identity(raw_symbol: str) -> dict[str, Any]:
    """Resolve any NSE symbol, BSE code, .BO/.NS ticker, alias, or company name via the unified master."""
    cleaned = str(raw_symbol or "").strip()
    rec = _master_lookup(cleaned)
    try:
        input_sym, resolved_sym = normalize_concall_symbol(cleaned)
    except ValueError:
        # v12.2: company names with spaces ("HDFC Bank") resolve through the master.
        mapped = None
        if rec:
            mapped = rec.get("nse_symbol") or rec.get("bse_symbol") or rec.get("bse_code")
        if not mapped:
            raise
        input_sym, resolved_sym = normalize_concall_symbol(str(mapped))
        input_sym = cleaned.upper()
    alias_from = rec.get("alias_from") if rec else (input_sym if input_sym != resolved_sym else None)

    nse_symbol = (rec or {}).get("nse_symbol") or None
    bse_symbol = (rec or {}).get("bse_symbol") or None
    bse_code = (rec or {}).get("bse_code") or None
    company = (rec or {}).get("name") or resolved_sym
    isin = (rec or {}).get("isin") or None
    exchanges = list((rec or {}).get("exchanges") or [])
    if not exchanges:
        if nse_symbol and bse_code:
            exchanges = ["NSE", "BSE"]
        elif bse_code and not nse_symbol:
            exchanges = ["BSE"]
        else:
            exchanges = ["NSE"]
    exchange = " + ".join(exchanges)

    canonical_sym = nse_symbol or bse_symbol or (f"BSE_{bse_code}" if bse_code else resolved_sym)
    return {
        "input_symbol": input_sym,
        "resolved_symbol": canonical_sym,
        "company": company,
        "nse_symbol": nse_symbol,
        "bse_symbol": bse_symbol,
        "bse_code": bse_code,
        "exchange": exchange,
        "isin": isin,
        "alias_from": alias_from,
    }


def fetch_latest_bse_filing_pdf(raw_symbol: str) -> dict[str, Any]:
    """Fetch the latest substantive BSE quarterly results or concall transcript PDF for any NSE/BSE stock.

    Skips 1-page cover letters and bare intimations. Never raises on BSE network/empty errors;
    returns {"found": False, "status": "no_filing_found", ...} cleanly.
    """
    ident = _resolve_live_filing_identity(raw_symbol)
    scrip_code = ident.get("bse_code")
    company_name = ident.get("company") or ident["resolved_symbol"]

    def _not_found(reason: str | None = None) -> dict[str, Any]:
        return {
            "found": False,
            "status": "no_filing_found",
            **ident,
            "company": company_name,
            "bse_code": scrip_code,
            "message": reason
            or (
                f"No recent BSE results or transcript PDF found for {company_name} "
                "— you can still upload any PDF below or check live BSE announcements."
            ),
        }

    try:
        if not scrip_code:
            resolved = _resolve_bse_scrip(ident["resolved_symbol"])
            if resolved:
                scrip_code, resolved_company = resolved
                if not ident.get("company") or ident["company"] == ident["resolved_symbol"]:
                    company_name = resolved_company
        if not scrip_code:
            return _not_found()

        rows = _bse_announcement_rows(scrip_code)
        if not rows:
            return _not_found()
    except Exception:
        return _not_found()

    rows = [r for r in rows if isinstance(r, dict)]
    rows.sort(key=lambda r: str(r.get("NEWS_DT") or r.get("DT_TM") or ""), reverse=True)

    # Build ordered candidate list:
    # 1) Financial Results (prefer SUBCATNAME containing 'Financial Result')
    results_rows = [r for r in rows if _is_financial_results_announcement(r)]
    primary_results = [r for r in results_rows if "financial result" in str(r.get("SUBCATNAME") or "").lower()]
    other_results = [r for r in results_rows if r not in primary_results]
    ordered_results = (primary_results + other_results)[:3]

    # 2) Earnings Call Transcripts
    transcript_rows = [r for r in rows if _is_transcript_announcement(r)][:3]

    # 3) Investor Presentations (only if neither results nor transcript PDFs are substantive)
    pres_rows = [
        r for r in rows
        if _is_presentation_announcement(r) and r not in ordered_results and r not in transcript_rows
    ][:2]

    candidates: list[tuple[str, dict[str, Any]]] = (
        [("financial_results", r) for r in ordered_results]
        + [("concall_transcript", r) for r in transcript_rows]
        + [("investor_presentation", r) for r in pres_rows]
    )

    for kind, row in candidates:
        att_name = str(row.get("ATTACHMENTNAME") or "").strip()
        if not att_name or not att_name.lower().endswith(".pdf"):
            continue
        try:
            downloaded = _download_bse_pdf(att_name)
        except Exception:
            downloaded = None
        if not downloaded:
            continue
        pdf_bytes, pdf_url = downloaded
        ok, page_count = _is_substantive_bse_pdf(pdf_bytes, kind=kind)
        if not ok:
            continue
        # Batch 3 (#12): display the canonical NSE+BSE master company name, not the BSE
        # short name or the raw filing subject; fall back to BSE's name only if unlisted.
        master_company = canonical_company_display_name((ident or {}).get("company")) if ident.get("isin") else ""
        bse_company = master_company or _clean_bse_text(row.get("SLONGNAME")) or company_name
        headline = _announcement_headline(row)
        if len(headline) < 14 or headline.lower().strip(" .:-") in {"enclosed", "attached", "please find enclosed", "as attached"}:
            subcat = _clean_bse_text(row.get("SUBCATNAME")) or _clean_bse_text(row.get("CATEGORYNAME"))
            headline = subcat or (
                "Financial Results" if kind == "financial_results"
                else ("Earnings Call Transcript" if kind == "concall_transcript" else "Investor Presentation")
            )
        announced_date = _format_bse_date_ist(row.get("NEWS_DT") or row.get("DT_TM"))
        return {
            "found": True,
            "status": "indexed",
            **ident,
            "company": bse_company,
            "bse_code": scrip_code,
            "filing_kind": kind,
            "headline": headline,
            "announced_date": announced_date,
            "pdf_url": pdf_url,
            "page_count": page_count,
            "pdf_bytes": pdf_bytes,
        }

    return _not_found()


async def fetch_latest_bse_filing_pdf_async(symbol: str) -> dict[str, Any]:
    """Async wrapper for fetch_latest_bse_filing_pdf."""
    normalize_symbol_or_company_name(symbol)
    return await asyncio.to_thread(fetch_latest_bse_filing_pdf, symbol)
