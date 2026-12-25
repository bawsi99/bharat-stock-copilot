"""Async Sarvam AI REST client for Vision (Document AI), Sarvam 105B, Saaras v4, and Bulbul."""

from __future__ import annotations

import asyncio
import base64
import html
import os
import re
import time
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import httpx
from dotenv import load_dotenv

load_dotenv()

SARVAM_BASE_URL = "https://api.sarvam.ai"

SUPPORTED_LANGUAGES: dict[str, dict[str, str]] = {
    "en-IN": {"label": "English (India)", "speaker": "shubh_enhi_ads"},
    "hi-IN": {"label": "Hindi / Hinglish", "speaker": "shubh_enhi_ads"},
    "ta-IN": {"label": "Tamil", "speaker": "shubh_enhi_ads"},
    "te-IN": {"label": "Telugu", "speaker": "shubh_enhi_ads"},
    "kn-IN": {"label": "Kannada", "speaker": "shubh_enhi_ads"},
    "bn-IN": {"label": "Bengali", "speaker": "shubh_enhi_ads"},
    "mr-IN": {"label": "Marathi", "speaker": "shubh_enhi_ads"},
    "gu-IN": {"label": "Gujarati", "speaker": "shubh_enhi_ads"},
    "ml-IN": {"label": "Malayalam", "speaker": "shubh_enhi_ads"},
    "pa-IN": {"label": "Punjabi", "speaker": "shubh_enhi_ads"},
}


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
        self.tts_model = os.getenv("SARVAM_TTS_MODEL", "bulbul:v4-flash")
        self.default_speaker = os.getenv("SARVAM_TTS_SPEAKER", "shubh_enhi_ads")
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

    @staticmethod
    def decode_audio(audio_base64: str) -> bytes:
        return base64.b64decode(audio_base64)
