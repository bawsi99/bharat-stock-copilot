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
MAX_PDF_BYTES = 25 * 1024 * 1024  # 25 MB safety cap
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
    return base, resolved


def _http_get(
    url: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    impersonate: str | None = "chrome",
    timeout: float = 18.0,
) -> Any:
    """Wrapper around curl_cffi.requests.get (easy to mock in unit tests)."""
    kwargs: dict[str, Any] = {
        "params": params,
        "headers": headers,
        "timeout": timeout,
    }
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
    """Resolve an NSE/BSE symbol to (bse_scrip_code, company_name)."""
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


def _download_bse_pdf(attachment_name: str) -> tuple[bytes, str] | None:
    """Download a BSE corpfiling PDF from AttachLive, falling back to AttachHis on 404."""
    clean_att = attachment_name.strip().lstrip("/")
    for base in (BSE_ATTACH_LIVE, BSE_ATTACH_HIS):
        url = f"{base}{clean_att}"
        try:
            resp = _http_get(url, headers=BSE_HEADERS, impersonate="chrome", timeout=22.0)
            if resp.status_code == 200 and resp.content and resp.content[:4] == b"%PDF":
                if len(resp.content) <= MAX_PDF_BYTES:
                    return resp.content, url
        except Exception:
            continue
    return None


def _download_direct_pdf(url: str) -> tuple[bytes, str] | None:
    """Download a PDF URL directly (or via BSE AttachLive/AttachHis if AnnPdfOpen.aspx)."""
    parsed = urlparse(url)
    if "bseindia.com" in parsed.netloc.lower() and "annpdfopen.aspx" in parsed.path.lower():
        qs = parse_qs(parsed.query)
        pname = (qs.get("Pname") or qs.get("pname") or [""])[0].strip()
        if pname:
            return _download_bse_pdf(pname)
    try:
        resp = _http_get(
            url,
            headers=BSE_HEADERS if "bseindia.com" in parsed.netloc.lower() else SCREENER_HEADERS,
            impersonate="chrome",
            timeout=22.0,
        )
        if resp.status_code == 200 and resp.content and resp.content[:4] == b"%PDF":
            if len(resp.content) <= MAX_PDF_BYTES:
                return resp.content, url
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


def _clean_page_lines(raw_text: str) -> str:
    """Strip headers, footers, cover-letter lines, and normalize whitespace."""
    text = (
        raw_text.replace("\ufb01", "fi")
        .replace("\ufb02", "fl")
        .replace("\u00a0", " ")
        .replace("\r\n", "\n")
        .replace("\r", "\n")
    )
    cleaned_lines: list[str] = []
    for line in text.split("\n"):
        s = re.sub(r"\s+", " ", line).strip()
        if not s:
            continue
        if _BOILERPLATE_LINE_RE.match(s):
            continue
        if re.fullmatch(r"\d{1,3}", s):
            continue
        cleaned_lines.append(s)
    return "\n".join(cleaned_lines)


def extract_concall_excerpt_from_pdf(pdf_bytes: bytes) -> tuple[str, int]:
    """Extract clean management commentary / opening remarks from a concall PDF.

    Returns (excerpt_text, page_count).
    """
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        page_count = len(doc)
        if page_count == 0:
            return "", 0

        collected: list[str] = []
        total_chars = 0
        started = False

        for page_idx in range(min(page_count, 14)):
            raw = doc[page_idx].get_text("text") or ""
            if not started and _is_cover_or_title_page(raw):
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


def _fetch_from_bse(input_symbol: str, resolved_symbol: str) -> dict[str, Any] | None:
    """Query BSE public announcements API (6-month window) and download latest transcript PDF."""
    resolved = _resolve_bse_scrip(resolved_symbol)
    if not resolved:
        return None
    scrip_code, company_name = resolved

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

    resp = _http_get(BSE_ANN_URL, params=params, headers=BSE_HEADERS, impersonate="chrome", timeout=16.0)
    if resp.status_code != 200:
        return None
    payload = resp.json()
    rows = payload.get("Table") or []
    if not isinstance(rows, list) or not rows:
        return None

    transcript_row: dict[str, Any] | None = None
    results_row: dict[str, Any] | None = None

    for row in rows:
        if transcript_row is None and _is_transcript_announcement(row):
            transcript_row = row
        if results_row is None and _is_financial_results_announcement(row):
            results_row = row
        if transcript_row is not None and results_row is not None:
            break

    if transcript_row is None:
        return None

    att_name = str(transcript_row.get("ATTACHMENTNAME") or "").strip()
    downloaded = _download_bse_pdf(att_name)
    if not downloaded:
        return None
    pdf_bytes, pdf_url = downloaded

    excerpt, page_count = extract_concall_excerpt_from_pdf(pdf_bytes)
    if not excerpt:
        return None

    bse_company = str(transcript_row.get("SLONGNAME") or "").strip() or company_name
    headline = str(transcript_row.get("NEWSSUB") or transcript_row.get("HEADLINE") or "Earnings Call Transcript").strip()
    announced_date = _format_bse_date_ist(transcript_row.get("NEWS_DT"))

    latest_results_pdf_url: str | None = None
    latest_results_date: str | None = None
    if results_row:
        res_att = str(results_row.get("ATTACHMENTNAME") or "").strip()
        if res_att:
            latest_results_pdf_url = f"{BSE_ATTACH_LIVE}{res_att.lstrip('/')}"
            latest_results_date = _format_bse_date_ist(results_row.get("NEWS_DT"))

    return {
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
    try:
        bse_res = _fetch_from_bse(input_symbol, resolved_symbol)
        if bse_res and bse_res.get("live"):
            bse_res["cached"] = False
            _LIVE_CONCALL_CACHE[resolved_symbol] = (now, dict(bse_res))
            return bse_res
    except Exception as exc:
        bse_err = str(exc)

    try:
        scr_res = _fetch_from_screener(input_symbol, resolved_symbol)
        if scr_res and scr_res.get("live"):
            scr_res["cached"] = False
            _LIVE_CONCALL_CACHE[resolved_symbol] = (now, dict(scr_res))
            return scr_res
    except Exception:
        pass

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
        "target_language": lang,
        "target_language_name": lang_name,
        "original_excerpt": excerpt,
        "translated_excerpt": translated_excerpt,
        "translated_summary": translated_summary,
        "takeaways": takeaways,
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
    input_symbol, resolved_symbol = normalize_concall_symbol(raw_symbol)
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
    normalize_concall_symbol(symbol)
    return await asyncio.to_thread(_fetch_live_announcements_sync, symbol, limit)
