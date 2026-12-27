"""Async Sarvam AI REST client for Vision, Sarvam 105B, Saaras, Bulbul, Mayura, Dictate, Token Factory, Prism, Content Studio, and Cowork."""

from __future__ import annotations

import asyncio
import base64
import html
import json
import os
import re
import time
import uuid
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import httpx
from dotenv import load_dotenv

load_dotenv()

SARVAM_BASE_URL = "https://api.sarvam.ai"
SARVAM_COWORK_BASE_URL = "https://chat.sarvamclaw.sarvam.ai"

SUPPORTED_LANGUAGES: dict[str, dict[str, str]] = {
    "en-IN": {"label": "English (India)", "speaker": "shubh"},
    "hi-IN": {"label": "Hindi / Hinglish", "speaker": "shubh"},
    "ta-IN": {"label": "Tamil", "speaker": "shubh"},
    "te-IN": {"label": "Telugu", "speaker": "shubh"},
    "kn-IN": {"label": "Kannada", "speaker": "shubh"},
    "bn-IN": {"label": "Bengali", "speaker": "shubh"},
    "mr-IN": {"label": "Marathi", "speaker": "shubh"},
    "gu-IN": {"label": "Gujarati", "speaker": "shubh"},
    "ml-IN": {"label": "Malayalam", "speaker": "shubh"},
    "pa-IN": {"label": "Punjabi", "speaker": "shubh"},
    "od-IN": {"label": "Odia", "speaker": "shubh"},
}

# Sarvam Dictate uses ISO 639-1 'or-IN' for Odia, whereas Ask/Translate/TTS/STT use 'od-IN'.
DICTATE_LANGUAGE_MAP: dict[str, str] = {
    "od-IN": "or-IN",
}

_FISCAL_TOKEN_RE = re.compile(
    r"\b(?:Q[1-4]\s*(?:FY\s*\d{2,4}|['\u2019]\d{2}|-\d{4})|FY\s*\d{2,4})\b",
    re.IGNORECASE,
)


def dictate_language_code(language_code: str) -> str:
    """Map Bhav UI language codes to Sarvam Dictate's expected language_code."""
    return DICTATE_LANGUAGE_MAP.get(language_code, language_code)


# v11.10 glossary guard: keep "sequentially"/"QoQ" distinct from "year-on-year"/"YoY" by
# shielding these comparison-period terms (as letters-only placeholders) from Mayura, which
# can otherwise blur sequential growth into year-on-year growth in regional languages.
_PERIOD_TERM_RE = re.compile(
    r"\b(?:quarter[-\s]on[-\s]quarter|year[-\s]on[-\s]year|year[-\s]over[-\s]year|sequential(?:ly)?|QoQ|YoY|Q-o-Q|Y-o-Y)\b",
    re.IGNORECASE,
)


def _protect_fiscal_tokens(text: str) -> tuple[str, list[tuple[str, str]]]:
    """Replace fiscal period tags (e.g. 'Q2 FY27') with digit-free placeholders before Mayura translation."""
    replacements: list[tuple[str, str]] = []

    def _sub(m: re.Match[str]) -> str:
        idx = len(replacements)
        # Letters-only token so Mayura never misinterprets digits as ordinals ("27th quarter").
        letters = "".join(chr(ord("A") + ((idx >> (4 * shift)) & 0xF)) for shift in (1, 0))
        token = f"ZXFISCAL{letters}XZ"
        replacements.append((token, m.group(0)))
        return token

    protected = _FISCAL_TOKEN_RE.sub(_sub, text)
    protected = _PERIOD_TERM_RE.sub(_sub, protected)
    return protected, replacements


# Mayura sometimes spells an unrestored placeholder out letter by letter, e.g.
# "ZXFISCALABXZ" -> a run of Indic letter names. Map every Latin letter to the
# spellings Mayura uses across Indian scripts, tolerating dots/spaces between them.
_INDIC_LETTER_NAMES: dict[str, tuple[str, ...]] = {
    "A": ("ए", "એ", "এ", "ਏ", "ଏ", "ஏ", "ఏ", "ಏ", "ഏ"),
    "B": ("बी", "બી", "বি", "ਬੀ", "ବି", "பி", "బి", "ಬಿ", "ബി"),
    "C": ("सी", "સી", "সি", "ਸੀ", "ସି", "ஸி", "సి", "ಸಿ", "സി"),
    "D": ("डी", "ડી", "ডি", "ਡੀ", "ଡି", "டி", "డి", "ಡಿ", "ഡി"),
    "E": ("ई", "ઈ", "ই", "ਈ", "ଇ", "ஈ", "ఈ", "ಈ", "ഈ"),
    "F": ("एफ", "એફ", "এফ", "ਐਫ", "ଏଫ", "ଏଫ୍", "எப்", "ఎఫ్", "ఎಫ್", "എഫ്"),
    "G": ("जी", "જી", "জি", "ਜੀ", "ଜି", "ஜி", "జి", "ಜಿ", "ജി"),
    "H": ("एच", "એચ", "এচ", "ਐਚ", "ଏଚ୍", "எச்", "ఎచ్", "ఎಚ್", "എച്"),
    "I": ("आय", "आय्", "आई", "આઈ", "আই", "ਆਈ", "ଆଇ", "ஐ", "ఐ", "ಐ", "ഐ"),
    "J": ("जे", "જે", "জে", "ਜੇ", "ଜେ", "ஜே", "జె", "ಜೆ", "ജെ"),
    "K": ("के", "કે", "কে", "ਕੇ", "କେ", "கே", "కె", "ಕೆ", "കെ"),
    "L": ("एल", "એલ", "এল", "ਐਲ", "ଏଲ୍", "எல்", "ఎల్", "ఎಲ್", "എൽ", "എല്"),
    "M": ("एम", "એમ", "এম", "ਐਮ", "ଏମ୍", "எம்", "ఎమ్", "ఎಮ್", "എം"),
    "N": ("एन", "એન", "এন", "ਐਨ", "ଏନ୍", "என்", "ఎన్", "ఎನ್", "എൻ"),
    "O": ("ओ", "ઓ", "ও", "ਓ", "ଓ", "ஓ", "ఓ", "ಓ", "ഓ"),
    "P": ("पी", "પી", "পি", "ਪੀ", "ପି", "பி", "పి", "ಪಿ", "പി"),
    "S": ("ਐੱਸ", "ਐਸ੍", "एस", "એસ", "এস", "ਐਸ", "ଏସ୍", "எஸ்", "ఎస్", "ఎಸ್", "എസ്"),
    "X": ("ক্ষ", "ক্স", "क्ष", "एक्स", "क्स", "એક્સ", "এক্স", "ਐਕਸ", "ଏକ୍ସ", "ଏକ୍ସ୍", "எக்ஸ்", "ఎక్స్", "ఎಕ್ಸ್", "എക്സ്"),
    "Z": ("ज़ेड", "ಝಡ್", "ಝೆಡ್", "जेड", "झेड", "જેડ", "জেড", "ਜੈਡ", "ਜੈੱਡ", "ଜେଡ୍", "ଜେଡ", "ஸெட்", "இசெட்", "జెడ్", "ಜೆಡ್", "ಸ್ಯಾಡ್", "സെഡ്", "ജെഡ്"),
}
_SPELLED_SEP = r"[\s.\u00b7\u2022\-\u0a71]*"
_NUKTA_RE = re.compile("[़়਼]")
_PRECOMPOSED_NUKTA = {
    "क़": "क", "ख़": "ख", "ग़": "ग", "ज़": "ज", "ड़": "ड",
    "ढ़": "ढ", "फ़": "फ", "य़": "य",
}


def _letter_pattern(ch: str) -> str:
    names = _INDIC_LETTER_NAMES.get(ch.upper(), ())
    return "(?:" + "|".join([re.escape(ch.upper()), re.escape(ch.lower())] + [re.escape(n) for n in names]) + ")"


def _spelled_token_regex(token: str) -> re.Pattern[str]:
    return re.compile(_SPELLED_SEP.join(_letter_pattern(ch) for ch in token))


_Z_NAMES = (
    "जेड", "झेड", "জেড", "ਜੈਡ", "ਜੈੱਡ", "જેડ",
    "ଜେଡ", "ಝಡ", "ಜೆಡ", "జెడ", "ജെഡ", "സെഡ", "ஸெட",
)
_F_NAMES = ("एफ", "এফ", "ਐਫ", "એફ", "ଏଫ", "ಎಫ", "ఎఫ", "എഫ", "எப")


def _restore_leftover_spelled_placeholders(text: str, replacements: list[tuple[str, str]]) -> str:
    """Map leftover spelled-out ZXFISCAL placeholders (possibly missing a letter) back to fiscal tags."""
    if not text or not replacements:
        return text
    z_alt = "|".join(re.escape(z) for z in _Z_NAMES)
    # Z-name, 6-44 chars of the same script / dots / spaces (no sentence punctuation), Z-name.
    run_re = re.compile(
        "(?:" + z_alt + ")[ऀ-ൿ.\s·]{6,44}? (?:" + z_alt + ")[्்్്்]?\.?",
        re.IGNORECASE | re.VERBOSE,
    )
    missing = [orig for _, orig in replacements]
    for orig in [o for _, o in replacements]:
        if orig in text and orig in missing:
            missing.remove(orig)
    spans = []
    for m in run_re.finditer(text):
        seg = m.group(0)
        if any(f in seg for f in _F_NAMES):
            spans.append(m.span())
    if not spans or not missing:
        return text
    out: list[str] = []
    last = 0
    for i, (a, b) in enumerate(spans):
        start = a
        # include a combining nukta directly before the Z-name (e.g. za-nukta)
        while start > last and text[start - 1] in "़়਼":
            start -= 1
        out.append(text[last:start])
        out.append(missing[i] if i < len(missing) else missing[-1])
        last = b
    out.append(text[last:])
    return "".join(out)


def _restore_fiscal_tokens(text: str, replacements: list[tuple[str, str]]) -> str:
    restored = text
    for token, original in replacements:
        restored = re.sub(re.escape(token), original, restored, flags=re.IGNORECASE)
    if not replacements:
        return restored
    try:
        # Drop nuktas (Hindi za-nukta etc.) while remembering original offsets, so
        # spelled letters line up regardless of nukta placement.
        def _strip_nukta(value: str) -> tuple[str, list[int]]:
            chars: list[str] = []
            offsets: list[int] = []
            for i, ch in enumerate(value):
                if ch in "़়਼":
                    continue
                ch = _PRECOMPOSED_NUKTA.get(ch, ch)
                chars.append(ch)
                offsets.append(i)
            offsets.append(len(value))
            return "".join(chars), offsets

        for token, original in replacements:
            stripped, offsets = _strip_nukta(restored)
            pieces: list[str] = []
            last = 0
            for m in _spelled_token_regex(token).finditer(stripped):
                start = offsets[m.start()]
                end = offsets[m.end()]
                # swallow a trailing nukta/dot that belonged to the last spelled letter
                while end < len(restored) and restored[end] in "़়਼":
                    end += 1
                pieces.append(restored[last:start])
                pieces.append(original)
                last = end
            pieces.append(restored[last:])
            restored = "".join(pieces)
    except Exception:
        pass
    # Fallback: Mayura sometimes drops or alters a spelled letter (e.g. "...AL.B.ZED"
    # instead of "...AL.A.B.X.ZED"). Any leftover spelled "Z ... FISCAL ... Z" run is
    # still unmistakably a placeholder, so map leftovers to the tokens that were not
    # restored yet, in order of appearance.
    try:
        restored = _restore_leftover_spelled_placeholders(restored, replacements)
    except Exception:
        pass
    # Never leak an unrestored placeholder into user-facing text.
    if re.search(r"ZXFISCAL[A-P]{2}XZ", restored, re.IGNORECASE):
        fallback = replacements[0][1]
        restored = re.sub(r"ZXFISCAL[A-P]{2}XZ", fallback, restored, flags=re.IGNORECASE)
    return restored


DUBBING_LANGUAGE_NAMES: dict[str, str] = {
    "en-IN": "English",
    "hi-IN": "Hindi",
    "ta-IN": "Tamil",
    "te-IN": "Telugu",
    "kn-IN": "Kannada",
    "bn-IN": "Bengali",
    "mr-IN": "Marathi",
    "gu-IN": "Gujarati",
    "ml-IN": "Malayalam",
    "pa-IN": "Punjabi",
    "od-IN": "Odia",
}

DEFAULT_FINANCIAL_VOCABULARY: list[dict[str, Any]] = [
    {"word": "HDFC Bank", "description": "Indian private sector bank"},
    {"word": "ICICI Bank", "description": "Indian private sector bank"},
    {"word": "Bharti Airtel", "description": "Indian telecom company"},
    {"word": "Reliance Industries", "description": "Indian conglomerate"},
    {"word": "Wipro", "description": "Indian IT services company"},
    {"word": "Nifty 50", "description": "Indian benchmark stock index"},
    {"word": "FY27", "description": "Fiscal year 2027"},
    {"word": "EBITDA", "description": "Earnings before interest, taxes, depreciation, and amortization"},
    {"word": "GNPA", "description": "Gross non-performing assets"},
    {"word": "NNPA", "description": "Net non-performing assets"},
    {"word": "PAT", "description": "Profit after tax"},
    {"word": "NIM", "description": "Net interest margin"},
    {"word": "ARPU", "description": "Average revenue per user"},
    {"word": "QoQ", "description": "Quarter-over-quarter"},
    {"word": "YoY", "description": "Year-over-year"},
]


class _HTMLTableParser(HTMLParser):
    """Minimal stdlib HTML table -> rows parser for Sarvam Vision table blocks."""

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[list[str]] = []
        self._cur_row: list[str] | None = None
        self._cur_cell: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t == "tr":
            self._cur_row = []
        elif t in {"td", "th"} and self._cur_row is not None:
            self._cur_cell = []
        elif t == "br" and self._cur_cell is not None:
            self._cur_cell.append(" ")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in {"td", "th"} and self._cur_cell is not None and self._cur_row is not None:
            cell_text = re.sub(r"\s+", " ", html.unescape("".join(self._cur_cell))).strip()
            self._cur_row.append(cell_text)
            self._cur_cell = None
        elif t == "tr" and self._cur_row is not None:
            if any(c for c in self._cur_row):
                self.rows.append(self._cur_row)
            self._cur_row = None

    def handle_data(self, data: str) -> None:
        if self._cur_cell is not None:
            self._cur_cell.append(data)


def html_table_to_markdown(raw_html: str) -> str:
    """Convert a Sarvam Vision HTML <table> block into a clean Markdown table."""
    parser = _HTMLTableParser()
    parser.feed(raw_html)
    rows = parser.rows
    if not rows:
        # Fallback: strip tags cleanly
        plain = re.sub(r"<[^>]+>", " ", raw_html)
        return re.sub(r"\s+", " ", html.unescape(plain)).strip()
    width = max(len(r) for r in rows)
    if width < 1:
        return ""
    header = rows[0] + [""] * (width - len(rows[0]))
    lines = [
        "| " + " | ".join(header) + " |",
        "| " + " | ".join(["---"] * width) + " |",
    ]
    for row in rows[1:]:
        padded = row + [""] * (width - len(row))
        lines.append("| " + " | ".join(padded) + " |")
    return "\n".join(lines)


def extract_vision_pages(raw_results: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract page-indexed text and Markdown tables from Sarvam Vision results JSON."""
    pages_out: list[dict[str, Any]] = []

    documents = raw_results.get("documents")
    if isinstance(documents, list) and documents:
        for doc in documents:
            if not isinstance(doc, dict):
                continue
            for pg in doc.get("pages") or []:
                if not isinstance(pg, dict):
                    continue
                page_num = int(pg.get("page_num") or pg.get("page_number") or pg.get("page") or 1)
                blocks = pg.get("blocks") or []
                sorted_blocks = sorted(
                    (b for b in blocks if isinstance(b, dict)),
                    key=lambda b: (b.get("reading_order") is None, b.get("reading_order", 0)),
                )
                text_parts: list[str] = []
                tables_md: list[str] = []
                for blk in sorted_blocks:
                    tag = str(blk.get("layout_tag") or "").lower()
                    raw_txt = str(blk.get("text") or blk.get("content") or "").strip()
                    if not raw_txt or tag == "page-number":
                        continue
                    if tag == "table" or "<table" in raw_txt.lower():
                        md = html_table_to_markdown(raw_txt) if "<table" in raw_txt.lower() else raw_txt
                        if md:
                            tables_md.append(md)
                    else:
                        text_parts.append(html.unescape(raw_txt))
                if text_parts or tables_md:
                    pages_out.append(
                        {
                            "page": page_num,
                            "text": "\n".join(text_parts),
                            "tables_md": tables_md,
                        }
                    )
        pages_out.sort(key=lambda p: p["page"])
        return pages_out

    # Fallback for flat blocks/results schema
    pages_map: dict[int, list[str]] = {}
    blocks = raw_results.get("blocks") or raw_results.get("results") or []
    if isinstance(blocks, list):
        for blk in blocks:
            if not isinstance(blk, dict):
                continue
            pg_num = int(blk.get("page_number") or blk.get("page") or 1)
            txt = str(blk.get("text") or blk.get("content") or "").strip()
            if txt:
                pages_map.setdefault(pg_num, []).append(txt)

    return [
        {"page": pg_num, "text": "\n".join(parts), "tables_md": []}
        for pg_num, parts in sorted(pages_map.items())
    ]


@dataclass
class ChatResult:
    content: str
    model: str
    latency_ms: float
    usage: dict[str, Any]


@dataclass
class STTResult:
    transcript: str
    language_code: str
    latency_ms: float
    raw: dict[str, Any]


@dataclass
class TTSResult:
    audio_base64: str
    mime_type: str
    model: str
    latency_ms: float


@dataclass
class VisionParseResult:
    job_id: str
    pages: list[dict[str, Any]]
    latency_ms: float
    raw_results: dict[str, Any] | None = None



@dataclass
class TranslateResult:
    translated_text: str
    source_language_code: str
    target_language_code: str
    model: str
    latency_ms: float


@dataclass
class DictateResult:
    text: str
    transcript: str
    language_code: str
    model: str
    corrections: list[dict[str, Any]]
    degraded: str | None
    latency_ms: float


@dataclass
class EmbeddingsResult:
    embeddings: list[list[float]]
    model: str
    latency_ms: float


@dataclass
class DecisionResult:
    answers: dict[str, Any]
    model: str
    latency_ms: float
    usage: dict[str, Any]


@dataclass
class CoworkMemoResult:
    memo_markdown: str
    agent_id: str
    session_id: str
    response_id: str
    status: str
    latency_ms: float
    usage: dict[str, Any]


@dataclass
class DubJobResult:
    job_id: str
    upload_url: str
    status: str
    src_lang: str
    target_langs: list[str]
    latency_ms: float
    raw: dict[str, Any]


class SarvamClient:
    """Thin, typed async client for Sarvam AI's Dec 2026 REST APIs."""

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str = SARVAM_BASE_URL,
        timeout: float = 60.0,
    ) -> None:
        self.api_key = (os.getenv("SARVAM_API_KEY", "") if api_key is None else api_key).strip()
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.chat_model = os.getenv("SARVAM_CHAT_MODEL", "sarvam-105b")
        self.stt_model = os.getenv("SARVAM_STT_MODEL", "saaras:v4")
        self.tts_model = os.getenv("SARVAM_TTS_MODEL", "bulbul:v3")
        self.default_speaker = os.getenv("SARVAM_TTS_SPEAKER", "shubh")
        self.translate_model = os.getenv("SARVAM_TRANSLATE_MODEL", "mayura:v1")
        self.embeddings_model = os.getenv("SARVAM_EMBEDDINGS_MODEL", "embeddinggemma-2")
        # Token Factory open-weight vision model (gemma4); glm5.3-flash is an alternate Token Factory model.
        self.token_factory_model = os.getenv("SARVAM_TOKEN_FACTORY_MODEL", "gemma4")
        self.prism_model = os.getenv("SARVAM_PRISM_MODEL", "sarvam-prism")
        self.cowork_base_url = os.getenv("SARVAM_COWORK_BASE_URL", SARVAM_COWORK_BASE_URL).rstrip("/")
        self._cowork_agent_id: str | None = os.getenv("SARVAM_COWORK_AGENT_ID", "").strip() or None
        self._http_client: httpx.AsyncClient | None = None
        self._http_loop_id: int | None = None

    def _get_http_client(self) -> httpx.AsyncClient:
        loop_id = id(asyncio.get_running_loop())
        if self._http_client is None or self._http_client.is_closed or self._http_loop_id != loop_id:
            self._http_client = httpx.AsyncClient(timeout=self.timeout)
            self._http_loop_id = loop_id
        return self._http_client

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key)

    def _headers(self, include_bearer: bool = False) -> dict[str, str]:
        if not self.api_key:
            raise RuntimeError("SARVAM_API_KEY is not set in environment.")
        headers = {"api-subscription-key": self.api_key}
        if include_bearer:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    async def chat_completion(
        self,
        messages: list[dict[str, str]],
        *,
        model: str | None = None,
        temperature: float = 0.0,
        max_tokens: int = 800,
        reasoning_effort: str | None = "none",
    ) -> ChatResult:
        """Call Sarvam 105B via OpenAI-compatible POST /v2/chat/completions."""
        t0 = time.perf_counter()
        chosen_model = model or self.chat_model
        payload: dict[str, Any] = {
            "model": chosen_model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if reasoning_effort:
            payload["reasoning_effort"] = reasoning_effort
        client = self._get_http_client()
        resp = await client.post(
                f"{self.base_url}/v2/chat/completions",
                headers={**self._headers(include_bearer=True), "Content-Type": "application/json"},
                json=payload,
            )
        resp.raise_for_status()
        data = resp.json()
        latency_ms = round((time.perf_counter() - t0) * 1000, 1)
        msg = data["choices"][0]["message"]
        content = (msg.get("content") or "").strip()
        return ChatResult(
            content=content,
            model=chosen_model,
            latency_ms=latency_ms,
            usage=data.get("usage", {}),
        )

    async def token_factory_analyze_page_image(
        self,
        image_bytes: bytes,
        *,
        company: str,
        page_number: int,
        language_code: str = "en-IN",
        question: str | None = None,
        model: str | None = None,
    ) -> ChatResult:
        """Analyze a rendered filing page image with a Token Factory open-weight vision model.

        Sends the PNG inline as a base64 data URI (``data:image/png;base64,...``) in an
        OpenAI-compatible multimodal ``messages`` payload to ``POST /v2/chat/completions``.
        Defaults to the Token Factory model ``gemma4`` (Gemma 4 31B, text + image);
        ``glm5.3-flash`` is an alternate Token Factory model that also accepts images.
        """
        if not image_bytes:
            raise ValueError("image_bytes is empty; render the PDF page to PNG first.")
        t0 = time.perf_counter()
        chosen_model = model or self.token_factory_model
        lang = language_code if language_code in SUPPORTED_LANGUAGES else "en-IN"
        lang_name = DUBBING_LANGUAGE_NAMES.get(lang, "English")
        data_uri = "data:image/png;base64," + base64.b64encode(image_bytes).decode("ascii")
        instruction = (
            f"You are Bhav's visual page analyst for Indian company earnings filings. "
            f"The image is page {int(page_number)} of the {company} filing, rendered from the PDF. "
            "Look at the page itself: its tables, charts, graphs, highlighted figures, and layout. "
            "Write a concise visual analysis for a retail investor:\n"
            "- Start with one line naming what the page shows (e.g. results table, segment chart, cover letter).\n"
            "- List the key tables or charts and the 3-6 most important figures exactly as printed, with units.\n"
            "- Note visible trends or comparisons (QoQ / YoY up or down) only when the page shows them.\n"
            "- End with one line on what an investor should check on this page.\n"
            "Use only what is visible on the page; never invent numbers. Keep it under 180 words. "
            "Copy every number, thousands comma, decimal point, and unit verbatim as printed on the page (for example, write ₹31,664 bn or ₹1,24,500 cr — NEVER turn a thousands comma into a decimal point). "
            f"Write the analysis in {lang_name}, keeping company names, numbers, and units as printed."
        )
        if question and question.strip():
            instruction += f"\nFocus especially on this question: {question.strip()[:400]}"
        payload: dict[str, Any] = {
            "model": chosen_model,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": instruction},
                        {"type": "image_url", "image_url": {"url": data_uri}},
                    ],
                }
            ],
            "temperature": 0.2,
            "max_tokens": 700,
        }
        client = self._get_http_client()
        resp = await client.post(
            f"{self.base_url}/v2/chat/completions",
            headers={**self._headers(include_bearer=True), "Content-Type": "application/json"},
            json=payload,
        )
        resp.raise_for_status()
        data = resp.json()
        latency_ms = round((time.perf_counter() - t0) * 1000, 1)
        msg = (data.get("choices") or [{}])[0].get("message") or {}
        raw_content = msg.get("content") or ""
        if isinstance(raw_content, list):
            raw_content = "".join(
                str(part.get("text") or "") for part in raw_content if isinstance(part, dict)
            )
        return ChatResult(
            content=str(raw_content).strip(),
            model=str(data.get("model") or chosen_model),
            latency_ms=latency_ms,
            usage=data.get("usage", {}) or {},
        )

    async def speech_to_text(
        self,
        audio_bytes: bytes,
        *,
        filename: str = "query.wav",
        content_type: str = "audio/wav",
        language_code: str = "unknown",
        mode: str = "codemix",
    ) -> STTResult:
        """Transcribe audio using Saaras v4 via POST /speech-to-text."""
        t0 = time.perf_counter()
        files = {"file": (filename, audio_bytes, content_type)}
        form_data = {
            "model": self.stt_model,
            "mode": mode,
            "language_code": language_code,
        }
        client = self._get_http_client()
        resp = await client.post(
                f"{self.base_url}/speech-to-text",
                headers=self._headers(),
                files=files,
                data=form_data,
            )
        resp.raise_for_status()
        data = resp.json()
        latency_ms = round((time.perf_counter() - t0) * 1000, 1)
        return STTResult(
            transcript=data.get("transcript", "").strip(),
            language_code=data.get("language_code") or language_code,
            latency_ms=latency_ms,
            raw=data,
        )

    async def text_to_speech(
        self,
        text: str,
        *,
        language_code: str = "hi-IN",
        speaker: str | None = None,
        pace: float = 1.0,
    ) -> TTSResult:
        """Synthesize natural Indian speech using Bulbul via POST /text-to-speech."""
        t0 = time.perf_counter()
        clean_text = text.strip()[:2400]
        chosen_speaker = speaker or SUPPORTED_LANGUAGES.get(language_code, {}).get("speaker") or self.default_speaker
        payload = {
            "text": clean_text,
            "target_language_code": language_code,
            "model": self.tts_model,
            "speaker": chosen_speaker,
            "pace": pace,
        }
        client = self._get_http_client()
        resp = await client.post(
                f"{self.base_url}/text-to-speech",
                headers={**self._headers(), "Content-Type": "application/json"},
                json=payload,
            )
        resp.raise_for_status()
        data = resp.json()
        latency_ms = round((time.perf_counter() - t0) * 1000, 1)
        audios = data.get("audios") or []
        audio_b64 = audios[0] if audios else ""
        return TTSResult(
            audio_base64=audio_b64,
            mime_type="audio/wav",
            model=self.tts_model,
            latency_ms=latency_ms,
        )

    async def parse_document_vision(
        self,
        pdf_path: str | Path,
        *,
        language: str = "en-IN",
        output_format: str = "md",
        poll_interval_s: float = 1.5,
        max_wait_s: float = 180.0,
    ) -> VisionParseResult:
        """Parse a financial PDF via Sarvam Vision Document AI (POST /doc-ai/v1/job/parse)."""
        t0 = time.perf_counter()
        path = Path(pdf_path)
        pdf_bytes = path.read_bytes()
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            submit = await client.post(
                f"{self.base_url}/doc-ai/v1/job/parse",
                headers=self._headers(),
                files=[("file", (path.name, pdf_bytes, "application/pdf"))],
                data={"language": language, "output_format": output_format},
            )
            submit.raise_for_status()
            job = submit.json()
            job_id = job["job_id"]

            deadline = time.monotonic() + max_wait_s
            status = job.get("status", "pending")
            while status not in {"completed", "partially_completed", "failed", "rejected"}:
                if time.monotonic() > deadline:
                    raise TimeoutError(f"Sarvam Vision job {job_id} timed out after {max_wait_s}s")
                await asyncio.sleep(poll_interval_s)
                st_resp = await client.get(
                    f"{self.base_url}/doc-ai/v1/job/{job_id}/status",
                    headers=self._headers(),
                )
                st_resp.raise_for_status()
                status = st_resp.json().get("status", "pending")

            if status in {"failed", "rejected"}:
                raise RuntimeError(f"Sarvam Vision job {job_id} ended with status={status}")

            res_resp = await client.get(
                f"{self.base_url}/doc-ai/v1/job/{job_id}/results",
                headers=self._headers(),
            )
            res_resp.raise_for_status()
            raw_results = res_resp.json()

        pages = extract_vision_pages(raw_results)
        latency_ms = round((time.perf_counter() - t0) * 1000, 1)
        return VisionParseResult(
            job_id=job_id,
            pages=pages,
            latency_ms=latency_ms,
            raw_results=raw_results,
        )


    async def translate_text(
        self,
        text: str,
        *,
        source_language_code: str = "en-IN",
        target_language_code: str = "hi-IN",
        model: str | None = None,
        mode: str = "formal",
    ) -> TranslateResult:
        """Translate text across Indian languages using Mayura (POST /translate)."""
        t0 = time.perf_counter()
        chosen_model = model or self.translate_model
        clean_text = text.strip()[:1000]
        protected_text, fiscal_tokens = _protect_fiscal_tokens(clean_text)
        # Fiscal-token placeholders are longer than the tags they replace, so a 1000-char
        # input can exceed Mayura's 1000-char limit after protection (HTTP 400). Trim the
        # input until the protected payload fits.
        while len(protected_text) > 1000 and clean_text:
            clean_text = clean_text[: len(clean_text) - (len(protected_text) - 1000)].rstrip()
            protected_text, fiscal_tokens = _protect_fiscal_tokens(clean_text)
        payload = {
            "input": protected_text,
            "source_language_code": source_language_code,
            "target_language_code": target_language_code,
            "model": chosen_model,
            "mode": mode,
        }
        client = self._get_http_client()
        resp = await client.post(
            f"{self.base_url}/translate",
            headers={**self._headers(), "Content-Type": "application/json"},
            json=payload,
        )
        resp.raise_for_status()
        data = resp.json()
        latency_ms = round((time.perf_counter() - t0) * 1000, 1)
        raw_translated = (data.get("translated_text") or "").strip()
        return TranslateResult(
            translated_text=_restore_fiscal_tokens(raw_translated, fiscal_tokens),
            source_language_code=data.get("source_language_code") or source_language_code,
            target_language_code=target_language_code,
            model=chosen_model,
            latency_ms=latency_ms,
        )

    async def transliterate_text(self, text: str, target_language_code: str) -> str:
        """Rewrite Latin-script words in the target Indian script via POST /transliterate."""
        client = self._get_http_client()
        resp = await client.post(
            f"{self.base_url}/transliterate",
            headers={**self._headers(), "Content-Type": "application/json"},
            json={
                "input": text.strip()[:1000],
                "source_language_code": "en-IN",
                "target_language_code": target_language_code,
            },
        )
        resp.raise_for_status()
        return str(resp.json().get("transliterated_text") or "").strip()

    async def dictate_audio(
        self,
        audio_bytes: bytes,
        *,
        filename: str = "query.wav",
        content_type: str = "audio/wav",
        language_code: str = "unknown",
        mode: str = "codemix",
        vocabulary: list[dict[str, Any]] | None = None,
        style: dict[str, Any] | None = None,
    ) -> DictateResult:
        """Turn spoken financial queries into clean punctuated text via Sarvam Dictate (POST /v2/dictate)."""
        t0 = time.perf_counter()
        files = {"file": (filename, audio_bytes, content_type)}
        form_data: dict[str, str] = {
            "mode": mode,
            "vocabulary": json.dumps(vocabulary if vocabulary is not None else DEFAULT_FINANCIAL_VOCABULARY),
        }
        if language_code and language_code != "unknown":
            form_data["language_code"] = dictate_language_code(language_code)
        if style:
            form_data["style"] = json.dumps(style)
        client = self._get_http_client()
        resp = await client.post(
            f"{self.base_url}/v2/dictate",
            headers=self._headers(),
            files=files,
            data=form_data,
        )
        resp.raise_for_status()
        data = resp.json()
        latency_ms = round((time.perf_counter() - t0) * 1000, 1)
        return DictateResult(
            text=(data.get("text") or data.get("transcript") or "").strip(),
            transcript=(data.get("transcript") or "").strip(),
            language_code=data.get("language_code") or language_code,
            model=data.get("model") or "dictate",
            corrections=data.get("corrections") or [],
            degraded=data.get("degraded"),
            latency_ms=latency_ms,
        )

    async def create_embeddings(
        self,
        texts: list[str],
        *,
        model: str | None = None,
    ) -> EmbeddingsResult:
        """Generate dense text vectors via Token Factory Embeddings (POST /v2/embeddings)."""
        t0 = time.perf_counter()
        chosen_model = model or self.embeddings_model
        client = self._get_http_client()
        resp = await client.post(
            f"{self.base_url}/v2/embeddings",
            headers={**self._headers(include_bearer=True), "Content-Type": "application/json"},
            json={"model": chosen_model, "input": texts},
        )
        resp.raise_for_status()
        data = resp.json()
        items = sorted(data.get("data") or [], key=lambda x: x.get("index", 0))
        vectors = [item["embedding"] for item in items]
        latency_ms = round((time.perf_counter() - t0) * 1000, 1)
        return EmbeddingsResult(embeddings=vectors, model=chosen_model, latency_ms=latency_ms)

    async def embed_documents(self, documents: list[str], *, model: str | None = None) -> EmbeddingsResult:
        """Embed document chunks with EmbeddingGemma 2's required document prefix."""
        prefixed = [f"title: none | text: {doc[:1500]}" for doc in documents]
        return await self.create_embeddings(prefixed, model=model)

    async def embed_query(self, query: str, *, model: str | None = None) -> list[float]:
        """Embed a search query with EmbeddingGemma 2's required query prefix."""
        res = await self.create_embeddings([f"task: search result | query: {query[:500]}"], model=model)
        return res.embeddings[0] if res.embeddings else []

    async def create_decision(
        self,
        state: str | dict[str, Any],
        questions: dict[str, Any],
        *,
        model: str | None = None,
    ) -> DecisionResult:
        """Run calibrated System-1 classification/scoring via Sarvam Prism (POST /v2/systemone)."""
        t0 = time.perf_counter()
        chosen_model = model or self.prism_model
        client = self._get_http_client()
        resp = await client.post(
            f"{self.base_url}/v2/systemone",
            headers={**self._headers(include_bearer=True), "Content-Type": "application/json"},
            json={"model": chosen_model, "state": state, "questions": questions},
        )
        resp.raise_for_status()
        data = resp.json()
        latency_ms = round((time.perf_counter() - t0) * 1000, 1)
        return DecisionResult(
            answers=data.get("answers") or {},
            model=data.get("model") or chosen_model,
            latency_ms=latency_ms,
            usage=data.get("usage") or {},
        )

    async def create_dubbing_job(
        self,
        *,
        src_lang: str = "en-IN",
        target_langs: list[str],
        export_options: list[str] | None = None,
        voice_cloning: bool = True,
        num_speakers: int = 1,
        job_name: str = "bhav-briefing",
    ) -> DubJobResult:
        """Create a Content Studio Dubbing job (POST /dubbing/jobs)."""
        t0 = time.perf_counter()
        src_name = DUBBING_LANGUAGE_NAMES.get(src_lang, src_lang)
        target_names = [DUBBING_LANGUAGE_NAMES.get(c, c) for c in target_langs]
        payload = {
            "src_lang": src_name,
            "target_langs": target_names,
            "export_options": export_options or ["audio", "srt"],
            "voice_cloning": voice_cloning,
            "num_speakers": num_speakers,
            "job_name": job_name,
        }
        client = self._get_http_client()
        resp = await client.post(
            f"{self.base_url}/dubbing/jobs",
            headers={**self._headers(), "Content-Type": "application/json"},
            json=payload,
        )
        resp.raise_for_status()
        data = resp.json()
        job_data = data.get("data") or {}
        latency_ms = round((time.perf_counter() - t0) * 1000, 1)
        return DubJobResult(
            job_id=job_data.get("job_id", ""),
            upload_url=job_data.get("upload_url", ""),
            status="not_started",
            src_lang=src_name,
            target_langs=target_names,
            latency_ms=latency_ms,
            raw=data,
        )

    async def upload_dubbing_media(
        self,
        upload_url: str,
        media_bytes: bytes,
        *,
        content_type: str = "audio/wav",
    ) -> None:
        """Upload raw audio/video bytes to Content Studio's signed upload_url."""
        client = self._get_http_client()
        resp = await client.put(
            upload_url,
            headers={"Content-Type": content_type, "x-ms-blob-type": "BlockBlob"},
            content=media_bytes,
        )
        resp.raise_for_status()

    async def start_dubbing_job(self, job_id: str) -> dict[str, Any]:
        """Start a Content Studio Dubbing job (POST /dubbing/jobs/{job_id}/start)."""
        client = self._get_http_client()
        resp = await client.post(
            f"{self.base_url}/dubbing/jobs/{job_id}/start",
            headers=self._headers(),
        )
        resp.raise_for_status()
        return resp.json()

    async def get_dubbing_status(self, job_id: str) -> dict[str, Any]:
        """Fetch live status and export download URLs for a Content Studio Dubbing job."""
        client = self._get_http_client()
        live_resp = await client.get(
            f"{self.base_url}/dubbing/jobs/{job_id}/live-status",
            headers=self._headers(),
        )
        live_resp.raise_for_status()
        live_data = live_resp.json()
        exports: dict[str, Any] = {}
        try:
            exp_resp = await client.get(
                f"{self.base_url}/dubbing/jobs/{job_id}/export-status",
                headers=self._headers(),
            )
            if exp_resp.status_code == 200:
                exports = exp_resp.json()
        except Exception:
            exports = {}
        return {"job_id": job_id, "live": live_data, "exports": exports}

    def _cowork_headers(self) -> dict[str, str]:
        if not self.api_key:
            raise RuntimeError("SARVAM_API_KEY is not set.")
        return {
            "Authorization": f"Bearer {self.api_key}",
            "X-Panja-Origin": "managed_agents",
            "Content-Type": "application/json",
        }

    async def ensure_cowork_agent(
        self,
        *,
        name: str = "bhav-research-memo",
        instructions: str | None = None,
    ) -> str:
        """Find or create and deploy a Sarvam Cowork Managed Agent (chat.sarvamclaw.sarvam.ai)."""
        if self._cowork_agent_id:
            return self._cowork_agent_id

        headers = self._cowork_headers()
        client = self._get_http_client()
        list_resp = await client.get(f"{self.cowork_base_url}/v2/agents", headers=headers)
        list_resp.raise_for_status()
        agents = (list_resp.json() or {}).get("data") or []
        for agent in agents:
            if isinstance(agent, dict) and agent.get("name") == name and agent.get("id"):
                self._cowork_agent_id = str(agent["id"])
                return self._cowork_agent_id

        default_instructions = (
            "You are Bhav's Deep Research Memo analyst for Indian retail stock investors. "
            "Given excerpts from an official BSE/NSE quarterly filing, write a structured, balanced, "
            "plain-English pre-buy investment research memo with four clear sections: "
            "1) Investment Thesis, 2) Financial Highlights (with exact ₹ crore / % figures and [Page N] citations), "
            "3) Bull Case & Bear Risks (with [Page N] citations), and "
            "4) Questions to Watch Next Quarter. "
            "Use ONLY numbers explicitly present in the provided filing excerpts. Never invent numbers."
        )
        create_resp = await client.post(
            f"{self.cowork_base_url}/v2/agents",
            headers=headers,
            json={"name": name, "instructions": instructions or default_instructions},
        )
        create_resp.raise_for_status()
        agent_id = str(create_resp.json()["id"])

        ver_resp = await client.post(
            f"{self.cowork_base_url}/v2/agents/{agent_id}/versions",
            headers=headers,
            json={"note": "Bhav research memo agent"},
        )
        ver_resp.raise_for_status()
        ver_num = int((ver_resp.json() or {}).get("version") or 1)

        dep_resp = await client.post(
            f"{self.cowork_base_url}/v2/agents/{agent_id}/deploy",
            headers=headers,
            json={"version": ver_num},
        )
        dep_resp.raise_for_status()
        self._cowork_agent_id = agent_id
        return agent_id

    async def run_cowork_memo(
        self,
        prompt: str,
        *,
        agent_name: str = "bhav-research-memo",
        poll_interval: float = 1.0,
        max_wait: float = 45.0,
    ) -> CoworkMemoResult:
        """Run a multi-angle Deep Research Memo turn via Sarvam Cowork Managed Agents."""
        t0 = time.perf_counter()
        headers = self._cowork_headers()
        client = self._get_http_client()
        agent_id = await self.ensure_cowork_agent(name=agent_name)

        conv_resp = await client.post(
            f"{self.cowork_base_url}/v1/conversations",
            headers=headers,
            json={"agentId": agent_id},
        )
        conv_resp.raise_for_status()
        session_id = str(conv_resp.json()["id"])

        turn_resp = await client.post(
            f"{self.cowork_base_url}/v1/responses",
            headers=headers,
            json={
                "id": session_id,
                "agentId": agent_id,
                "stream": False,
                "message": {
                    "id": str(uuid.uuid4()),
                    "role": "user",
                    "parts": [{"type": "text", "text": prompt}],
                },
            },
        )
        turn_resp.raise_for_status()
        turn_data = turn_resp.json() or {}
        response_id = str(turn_data.get("responseId") or turn_data.get("id") or "")
        if not response_id:
            raise RuntimeError("Sarvam Cowork did not return a responseId.")

        status_val = str(turn_data.get("status") or "in_progress")
        usage: dict[str, Any] = {}
        deadline = time.perf_counter() + max_wait
        while status_val == "in_progress" and time.perf_counter() < deadline:
            await asyncio.sleep(poll_interval)
            st_resp = await client.get(
                f"{self.cowork_base_url}/v1/conversations/{session_id}/responses/{response_id}/status",
                headers=headers,
            )
            st_resp.raise_for_status()
            st_data = st_resp.json() or {}
            status_val = str(st_data.get("status") or "")
            usage = st_data.get("usage") or {}
            if status_val in {"failed", "stopped"}:
                err = st_data.get("error") or {}
                raise RuntimeError(f"Sarvam Cowork turn {status_val}: {err}")

        final_resp = await client.get(
            f"{self.cowork_base_url}/v1/conversations/{session_id}/responses/{response_id}",
            headers=headers,
        )
        final_resp.raise_for_status()
        final_data = final_resp.json() or {}
        text_parts: list[str] = []
        for msg in final_data.get("output") or []:
            if not isinstance(msg, dict) or msg.get("role") != "assistant":
                continue
            for part in msg.get("parts") or []:
                if isinstance(part, dict) and part.get("type") == "text" and part.get("text"):
                    text_parts.append(str(part["text"]).strip())

        memo_md = "\n\n".join(p for p in text_parts if p).strip()
        if not memo_md:
            raise RuntimeError("Sarvam Cowork returned an empty memo.")

        latency_ms = round((time.perf_counter() - t0) * 1000, 1)
        return CoworkMemoResult(
            memo_markdown=memo_md,
            agent_id=agent_id,
            session_id=session_id,
            response_id=response_id,
            status=status_val or "completed",
            latency_ms=latency_ms,
            usage=usage,
        )

    @staticmethod
    def decode_audio(audio_base64: str) -> bytes:
        return base64.b64decode(audio_base64)
