"""FastAPI server for Bhav."""

from __future__ import annotations

import json

import asyncio
import re
import struct
import zlib
import os
import shutil
import subprocess
import tempfile
import io
import time
import uuid

import httpx
from collections import OrderedDict
from dataclasses import asdict
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.ingest import (
    ROOT_DIR,
    SAMPLE_FILINGS_DIR,
    ingest_pdf,
    list_available_filings,
    parse_pdf_local,
)
from backend.rag import (
    FilingIndex,
    answer_question,
    compare_filings,
    display_company_name,
    ensure_pipeline_trace,
    filing_source_text,
    generate_cowork_research_memo,
    generate_money_check_scorecard,
    is_money_check_localized,
    repair_money_check_language,
    repair_money_check_pages,
    get_preset_claim_check,
    get_preset_money_check,
    polish_claim_verdict_clarity,
    list_claim_check_presets,
    refine_ask_payload,
    refine_compare_payload,
    scan_red_flags,
    is_latin_heavy_red_flags_payload,
    detect_question_language,
    verify_red_flags_direction,
    refine_red_flags_payload,
    red_flags_payload_has_marker_leak,
    repair_red_flags_marker_leaks,
    label_trace_for_parser,
    verify_scorecard_direction,
    score_filing_prism,
    verify_claim_against_filing,
)
from backend.concall import (
    get_concall_sample,
    list_concall_samples,
    translate_and_factcheck_concall,
    validate_concall_audio,
)
from backend.market import FILING_TO_SYMBOL, SYMBOL_TO_FILING, fetch_nse_quote, resolve_market_symbol
from backend import instruments, live_concall_feed
from backend.live_concall_feed import (
    _resolve_live_filing_identity,
    fetch_latest_bse_filing_pdf_async,
    fetch_live_announcements,
    fetch_live_concall,
    normalize_concall_symbol,
    translate_live_concall,
)
from backend.demo_cache import demo_cache
from backend.refusals import build_scope_refusal, sanitize_payload_texts, sanitize_user_facing_answer
from backend.rate_limit import client_ip, live_limiter, voice_agent_limiter
from backend.sarvam_client import DUBBING_LANGUAGE_NAMES, SUPPORTED_LANGUAGES, SarvamClient
from backend.speech_localize import (
    SPEECH_SCRIPT_VERSION,
    has_latin_words,
    is_native_language,
    localize_speech_text,
)

app = FastAPI(
    title="Bhav",
    description="Vernacular Indian Equities & Concall AI powered by Sarvam Vision, Sarvam 105B, Saaras v4, and Bulbul.",
    version="0.2.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Compress HTML/CSS/JS/JSON responses (three.min.js is ~608 KB uncompressed).
app.add_middleware(GZipMiddleware, minimum_size=500)

_STATIC_CACHEABLE_SUFFIXES = (
    ".js", ".css", ".png", ".jpg", ".jpeg", ".webp", ".svg", ".ico", ".gif", ".woff", ".woff2",
)


@app.middleware("http")
async def _cache_control_headers(request: Request, call_next):
    """Let browsers reuse static assets; always revalidate the HTML shell and favicon."""
    response = await call_next(request)
    path = request.url.path
    if "cache-control" not in response.headers:
        if path.startswith("/static/") and path.endswith(_STATIC_CACHEABLE_SUFFIXES):
            # Filenames are not content-hashed, so cache briefly and revalidate via ETag.
            response.headers["Cache-Control"] = "public, max-age=3600, must-revalidate"
        elif path.startswith("/static/") or path in {"/", "/favicon.ico"}:
            response.headers["Cache-Control"] = "no-cache"
        elif "/page/" in path and path.endswith("/image"):
            response.headers["Cache-Control"] = "public, max-age=86400"
    return response

_INDEX_CACHE: dict[str, FilingIndex] = {}
_SARVAM_CLIENTS: dict[str, SarvamClient] = {}
FRONTEND_DIR = ROOT_DIR / "frontend"
FRONTEND_INDEX = FRONTEND_DIR / "index.html"



class TranslateRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=2000)
    source_language_code: str = Field(default="en-IN")
    target_language_code: str = Field(default="hi-IN")
    mode: str = Field(default="formal")


class CoworkMemoRequest(BaseModel):
    filing_id: str = Field(..., min_length=1)
    language_code: str = Field(default="en-IN")
    focus: str | None = Field(default=None, max_length=400)


class PrismTriageRequest(BaseModel):
    filing_id: str = Field(..., min_length=1)
    excerpt: str | None = Field(default=None, max_length=6000)


class DubRequest(BaseModel):
    filing_id: str = Field(..., min_length=1)
    source_language_code: str = Field(default="en-IN")
    target_language_codes: list[str] = Field(default_factory=lambda: ["hi-IN", "od-IN"])
    text: str | None = Field(default=None, max_length=1500)
    start_job: bool = Field(default=True)


@app.post("/api/translate")
async def translate_text_endpoint(request: Request, req: TranslateRequest) -> dict[str, Any]:
    """Translate a Bhav answer, KPI summary, or briefing via Sarvam Mayura (POST /translate)."""
    client = _get_sarvam_client()
    if not client.is_configured:
        raise HTTPException(
            status_code=503,
            detail="SARVAM_API_KEY is not configured; set it in .env for live Mayura translation.",
        )
    if req.target_language_code not in SUPPORTED_LANGUAGES:
        raise HTTPException(status_code=400, detail=f"Unsupported target_language_code: {req.target_language_code}")
    src = req.source_language_code if req.source_language_code in SUPPORTED_LANGUAGES else "en-IN"
    if src == req.target_language_code:
        return {
            "translated_text": req.text.strip(),
            "source_language_code": src,
            "target_language_code": req.target_language_code,
            "model": client.translate_model,
            "latency_ms": 0.0,
        }
    _reserve_live_call(request)
    try:
        res = await client.translate_text(
            req.text,
            source_language_code=src,
            target_language_code=req.target_language_code,
            mode=req.mode or "formal",
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Live translation is temporarily unavailable.") from exc
    return {
        "translated_text": res.translated_text,
        "source_language_code": res.source_language_code,
        "target_language_code": res.target_language_code,
        "model": res.model,
        "latency_ms": res.latency_ms,
    }


@app.post("/api/dictate")
async def dictate_audio_endpoint(
    request: Request,
    audio: UploadFile = File(...),
    language_code: str = Form(default="unknown"),
    mode: str = Form(default="codemix"),
) -> dict[str, Any]:
    """Dictate a spoken financial query with domain vocabulary polish via Sarvam Dictate (POST /v2/dictate)."""
    client = _get_sarvam_client()
    if not client.is_configured:
        raise HTTPException(
            status_code=503,
            detail="SARVAM_API_KEY is not configured; set it in .env for live Sarvam Dictate.",
        )
    audio_bytes = await audio.read()
    norm_bytes, norm_name, norm_ct = _normalize_audio_to_wav(
        audio_bytes,
        filename=audio.filename or "query.webm",
        content_type=audio.content_type or "audio/webm",
    )
    _reserve_live_call(request)
    lang_hint = (language_code or "unknown").strip()
    if lang_hint not in SUPPORTED_LANGUAGES and lang_hint != "unknown":
        lang_hint = "unknown"
    try:
        res = await client.dictate_audio(
            norm_bytes,
            filename=norm_name,
            content_type=norm_ct,
            language_code=lang_hint,
            mode=mode or "codemix",
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Live dictation is temporarily unavailable.") from exc
    return {
        "text": res.text,
        "transcript": res.transcript,
        "language_code": res.language_code,
        "corrections": res.corrections,
        "degraded": res.degraded,
        "latency_ms": res.latency_ms,
        "model": res.model,
    }


@app.post("/api/cowork-memo")
async def cowork_memo_endpoint(request: Request, req: CoworkMemoRequest) -> dict[str, Any]:
    """Generate a structured multi-angle pre-buy Deep Research Memo via Sarvam Cowork Managed Agents."""
    idx = await _get_index(req.filing_id)
    client = _get_sarvam_client()
    lang = req.language_code if req.language_code in SUPPORTED_LANGUAGES else "en-IN"
    if client.is_configured:
        _reserve_live_call(request)
    try:
        return await generate_cowork_research_memo(
            idx,
            client=client,
            language_code=lang,
            focus=req.focus,
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Deep Research Memo is temporarily unavailable.") from exc

@app.post("/api/prism-triage")
async def prism_triage_endpoint(request: Request, req: PrismTriageRequest) -> dict[str, Any]:
    """Run Sarvam Prism (POST /v2/systemone) calibrated System-1 pre-buy risk & tone scoring."""
    idx = await _get_index(req.filing_id)
    client = _get_sarvam_client()
    if client.is_configured:
        _reserve_live_call(request)
    try:
        return await score_filing_prism(idx, client=client, excerpt=req.excerpt)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Live Prism triage is temporarily unavailable.") from exc


async def _scorecard_source_text(filing_id: str) -> str:
    """v12.4: full filing text for source-backed scorecard direction checks ("" if unavailable)."""
    try:
        return filing_source_text(await _get_index(filing_id))
    except Exception:
        return ""


async def _parser_for(filing_id: str) -> str:
    """v12.5 P1: parser that indexed this filing ("sarvam-vision" or "pymupdf")."""
    try:
        idx = await _get_index(filing_id)
        return str(getattr(idx.filing, "parser", "") or "")
    except Exception:
        return ""


async def _filing_pages_or_none(filing_id: str) -> dict[int, str] | None:
    """v12.5 P1: per-page filing text for red-flag citation checks (None if unavailable)."""
    try:
        idx = await _get_index(filing_id)
    except Exception:
        return None
    pages: dict[int, str] = {}
    for chunk in idx.chunks:
        pages[chunk.page] = pages.get(chunk.page, "") + "\n" + (chunk.text or "") + "\n" + "\n".join(chunk.tables_md or [])
    return pages or None


async def _compare_sources_by_filing(filing_ids: list[str]) -> dict[str, dict[int, str]]:
    """v12.5 P1: per-filing, per-page text so Compare can fill a GNPA cell from the right company."""
    out: dict[str, dict[int, str]] = {}
    for fid in filing_ids:
        try:
            idx = await _get_index(fid)
        except Exception:
            continue
        pages: dict[int, str] = {}
        for chunk in idx.chunks:
            pages[chunk.page] = pages.get(chunk.page, "") + "\n" + (chunk.text or "") + "\n" + "\n".join(chunk.tables_md or [])
        out[fid] = pages
    return out


async def _compare_source_text(filing_ids: list[str]) -> str:
    """v12.4: combined filing text for Compare derived-total grounding ("" if unavailable)."""
    parts: list[str] = []
    for fid in filing_ids:
        try:
            parts.append(filing_source_text(await _get_index(fid)))
        except Exception:
            continue
    return "\n".join(parts)


class MoneyCheckRequest(BaseModel):
    filing_id: str = Field(..., min_length=1, max_length=120)
    language_code: str = Field(default="en-IN", max_length=16)


class ClaimCheckRequest(BaseModel):
    filing_id: str = Field(..., min_length=1, max_length=120)
    claim: str = Field(..., min_length=3, max_length=600)
    language_code: str = Field(default="en-IN")


@app.post("/api/money-check")
async def money_check_endpoint(request: Request, req: MoneyCheckRequest) -> dict[str, Any]:
    """1-Click Pre-Buy Money Check Scorecard: 4-point grounded verdict + Sarvam Prism badge."""
    lang = req.language_code if req.language_code in SUPPORTED_LANGUAGES else "en-IN"
    hit = demo_cache.get("money-check", req.filing_id, "", lang)
    if hit is not None and is_money_check_localized(hit, lang):
        hit = repair_money_check_language(
            verify_scorecard_direction(
                repair_money_check_pages(hit), await _scorecard_source_text(req.filing_id)
            ),
            lang,
        )
        return label_trace_for_parser(ensure_pipeline_trace(hit, "money-check", cached=True), await _parser_for(req.filing_id))
    preset = get_preset_money_check(req.filing_id, lang)
    if preset is not None:
        return repair_money_check_language(verify_scorecard_direction(preset), lang)
    idx = await _get_index(req.filing_id)
    client = _get_sarvam_client()
    if client.is_configured:
        _reserve_live_call(request)
    try:
        payload = await generate_money_check_scorecard(idx, language_code=lang, client=client)
    except HTTPException:
        raise
    except Exception:
        if not client.is_configured:
            raise
        payload = await generate_money_check_scorecard(
            idx, language_code=lang, client=SarvamClient(api_key="")
        )
    payload = repair_money_check_language(
        verify_scorecard_direction(payload, await _scorecard_source_text(req.filing_id)),
        lang,
    )
    payload = label_trace_for_parser(ensure_pipeline_trace(payload, "money-check", cached=False), await _parser_for(req.filing_id))
    if _is_live_response(payload) and is_money_check_localized(payload, lang):
        demo_cache.put("money-check", req.filing_id, "", lang, payload)
    return payload


@app.get("/api/claim-check/presets")
async def claim_check_presets_endpoint() -> dict[str, Any]:
    """Return 1-click cached preset stock tips / WhatsApp forwards for instant testing."""
    return {"presets": list_claim_check_presets()}


@app.post("/api/claim-check")
async def claim_check_endpoint(request: Request, req: ClaimCheckRequest) -> dict[str, Any]:
    """Verify any stock tip, WhatsApp forward, or headline strictly against the filing."""
    lang = req.language_code if req.language_code in SUPPORTED_LANGUAGES else "en-IN"
    claim_text = req.claim.strip()
    if len(claim_text) < 3:
        raise HTTPException(status_code=400, detail="Please enter a stock tip or claim to verify.")
    preset = get_preset_claim_check(req.filing_id, claim_text, lang)
    if preset is not None:
        return polish_claim_verdict_clarity(sanitize_payload_texts(dict(preset)), lang)
    hit = demo_cache.get("claim-check", req.filing_id, claim_text, lang)
    if hit is not None:
        return polish_claim_verdict_clarity(
            sanitize_payload_texts(
                label_trace_for_parser(ensure_pipeline_trace(hit, "claim-check", cached=True), await _parser_for(req.filing_id))
            ),
            lang,
        )
    idx = await _get_index(req.filing_id)
    client = _get_sarvam_client()
    if client.is_configured:
        _reserve_live_call(request)
    try:
        payload = await verify_claim_against_filing(idx, claim_text, language_code=lang, client=client)
    except HTTPException:
        raise
    except Exception:
        if not client.is_configured:
            raise
        payload = await verify_claim_against_filing(
            idx, claim_text, language_code=lang, client=SarvamClient(api_key="")
        )
    payload = polish_claim_verdict_clarity(
        sanitize_payload_texts(
            label_trace_for_parser(ensure_pipeline_trace(payload, "claim-check", cached=False), await _parser_for(req.filing_id))
        ),
        lang,
    )
    if _is_live_response(payload):
        demo_cache.put("claim-check", req.filing_id, claim_text, lang, payload)
    return payload


@app.post("/api/dub")
async def create_dub_endpoint(request: Request, req: DubRequest) -> dict[str, Any]:
    """Dub an English executive filing briefing into multiple Indian languages via Sarvam Content Studio."""
    idx = await _get_index(req.filing_id)
    client = _get_sarvam_client()
    if not client.is_configured:
        raise HTTPException(
            status_code=503,
            detail="SARVAM_API_KEY is not configured; set it in .env for live Content Studio dubbing.",
        )
    valid_targets = [c for c in req.target_language_codes if c in DUBBING_LANGUAGE_NAMES]
    if not valid_targets:
        raise HTTPException(status_code=400, detail="Provide at least one supported target language code.")
    _reserve_live_call(request)

    brief_text = re.sub(r"\s*\[(?:Page|Pg|p\.)\s*\d+[^\]]*\]", "", (req.text or ""), flags=re.IGNORECASE)
    brief_text = re.sub(r"\s+", " ", brief_text).strip()
    if not brief_text:
        company = display_company_name(idx.filing.filing_id, idx.filing.title)
        snap = FILING_KPI_SNAPSHOTS.get(idx.filing.filing_id)
        if snap and snap.get("kpis"):
            kpi_bits = ", ".join(f"{k['label']} {k['value']} ({k['delta']})" for k in snap["kpis"][:4])
            brief_text = f"{company} {snap.get('period', 'quarterly')} highlights: {kpi_bits}."
        else:
            top = idx.retrieve("revenue profit highlights", top_k=1)
            brief_text = f"{company} filing brief: " + (top[0][0].text[:350] if top else "Executive summary.")

    try:
        tts = await client.text_to_speech(brief_text, language_code=req.source_language_code)
        wav_bytes = client.decode_audio(tts.audio_base64)
        job = await client.create_dubbing_job(
            src_lang=req.source_language_code,
            target_langs=valid_targets,
            export_options=["audio", "srt"],
            voice_cloning=True,
            num_speakers=1,
            job_name=f"bhav-{req.filing_id[:24]}",
        )
        status = job.status
        if req.start_job and job.upload_url and wav_bytes:
            await client.upload_dubbing_media(job.upload_url, wav_bytes, content_type="audio/wav")
            await client.start_dubbing_job(job.job_id)
            status = "queued"
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Live Content Studio dubbing is temporarily unavailable.") from exc

    return {
        "job_id": job.job_id,
        "status": status,
        "src_lang": job.src_lang,
        "target_langs": job.target_langs,
        "source_text": brief_text,
        "latency_ms": job.latency_ms,
        "product": "Content Studio Dubbing",
    }


@app.get("/api/dub/{job_id}")
async def get_dub_status_endpoint(job_id: str) -> dict[str, Any]:
    """Poll Content Studio Dubbing live status and export download URLs."""
    client = _get_sarvam_client()
    if not client.is_configured:
        raise HTTPException(status_code=503, detail="SARVAM_API_KEY is not configured.")
    try:
        return await client.get_dubbing_status(job_id)
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Unable to fetch dubbing status right now.") from exc


_DUB_JOB_ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,80}$")


@app.get("/api/dub/{job_id}/media")
async def get_dub_media_endpoint(job_id: str, kind: str = "audio", lang: str | None = None) -> Response:
    """Serve a finished Content Studio dub (audio or SRT) from Bhav's own origin so it plays inline."""
    if not _DUB_JOB_ID_RE.match(job_id):
        raise HTTPException(status_code=400, detail="Invalid dubbing job id.")
    if kind not in {"audio", "srt"}:
        raise HTTPException(status_code=400, detail="kind must be audio or srt.")
    client = _get_sarvam_client()
    if not client.is_configured:
        raise HTTPException(status_code=503, detail="SARVAM_API_KEY is not configured.")
    try:
        status = await client.get_dubbing_status(job_id)
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Unable to fetch dubbing status right now.") from exc
    exports = (((status.get("exports") or {}).get("data") or {}).get("exports")) or []
    match = None
    for item in exports:
        if item.get("export_type") != kind or item.get("status") != "completed" or not item.get("download_url"):
            continue
        if lang and item.get("target_language") != lang:
            continue
        match = item
        break
    if match is None:
        raise HTTPException(status_code=404, detail="This dub is not ready yet.")
    url = str(match["download_url"])
    host = url.split("/")[2] if url.startswith("https://") else ""
    if not (host.endswith(".amazonaws.com") or host.endswith(".sarvam.ai")):
        raise HTTPException(status_code=502, detail="Unexpected dubbing export host.")
    try:
        async with httpx.AsyncClient(timeout=60.0, follow_redirects=True) as http:
            media = await http.get(url)
            media.raise_for_status()
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Unable to download the dubbed file right now.") from exc
    media_type = "audio/wav" if kind == "audio" else "application/x-subrip; charset=utf-8"
    return Response(content=media.content, media_type=media_type)


if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")
PAGE_IMAGES_DIR = ROOT_DIR / "data" / "page_images"
LIVE_FILINGS_DIR = Path(os.environ.get("BHAV_LIVE_FILINGS_DIR", str(ROOT_DIR / "data" / "live_filings_cache")))
LIVE_FILINGS_MAX_ITEMS = 20
# v12.3: schema + TTL so stale pre-v12.2 transcript cache entries refresh to results PDFs.
LIVE_CACHE_SCHEMA_VERSION = "v12.3"
LIVE_CACHE_TTL_SECONDS = int(os.environ.get("BHAV_LIVE_CACHE_TTL_SECONDS", str(6 * 3600)))
LIVE_PDF_EXTRA_PAGES_MAX = int(os.environ.get("BHAV_LIVE_PDF_EXTRA_PAGES_MAX", "8"))
_LIVE_FILINGS_META: OrderedDict[str, dict[str, Any]] = OrderedDict()
_LIVE_ENRICH_TASKS: set[asyncio.Task[Any]] = set()
# original page (1-indexed) -> stored PDF page (1-indexed) for selectively indexed live filings
_LIVE_PAGE_MAPS: dict[str, dict[int, int]] = {}

# Grounded Q2 FY27 headline KPI cards for instant terminal snapshot (every figure verified with exact page)
FILING_KPI_SNAPSHOTS: dict[str, dict[str, Any]] = {
    "wipro_q2_fy27": {
        "company": "Wipro",
        "ticker": "NSE: WIPRO",
        "period": "Q2 FY27",
        "sector": "IT Services",
        "kpis": [
            {"label": "Gross Revenue", "value": "₹247.5B", "delta": "+9.1% YoY", "tone": "positive", "page": 1},
            {"label": "Net Income", "value": "₹32.0B", "delta": "EPS ₹3.23", "tone": "positive", "page": 1},
            {"label": "IT Operating Margin", "value": "16.5%", "delta": "+0.5% QoQ", "tone": "positive", "page": 1},
            {"label": "Total Bookings", "value": "$2,595M", "delta": "Large Deals $674M", "tone": "neutral", "page": 1},
            {"label": "TTM Attrition", "value": "13.8%", "delta": "Q3 Guide $2.57-2.63B", "tone": "watch", "page": 1},
        ],
    },
    "reliance_q2_fy27": {
        "company": "Reliance Industries",
        "ticker": "NSE: RELIANCE",
        "period": "Q2 FY27",
        "sector": "Conglomerate · O2C · Retail · Digital",
        "kpis": [
            {"label": "Gross Revenue", "value": "₹362,268 Cr", "delta": "+27.8% YoY", "tone": "positive", "page": 1},
            {"label": "Consolidated EBITDA", "value": "₹62,409 Cr", "delta": "17.2% Margin", "tone": "positive", "page": 1},
            {"label": "Profit After Tax", "value": "₹29,550 Cr", "delta": "+33.8% YoY", "tone": "positive", "page": 1},
            {"label": "Reliance Retail (RRVL)", "value": "₹91,716 Cr", "delta": "EBITDA ₹6,228 Cr", "tone": "positive", "page": 2},
            {"label": "Net Debt", "value": "₹117,140 Cr", "delta": "Cash ₹267,812 Cr", "tone": "watch", "page": 1},
        ],
    },
    "hdfc_bank_q2_fy27": {
        "company": "HDFC Bank",
        "ticker": "NSE: HDFCBANK",
        "period": "Q2 FY27",
        "sector": "Private Sector Banking",
        "kpis": [
            {"label": "Net Interest Income", "value": "₹34,620 cr", "delta": "+9.7% YoY", "tone": "positive", "page": 4},
            {"label": "Standalone PAT", "value": "₹19,510 cr", "delta": "+4.7% YoY", "tone": "positive", "page": 4},
            {"label": "Net Interest Margin", "value": "3.16%", "delta": "3.32% on IEA", "tone": "neutral", "page": 3},
            {"label": "Gross NPA / CAR", "value": "1.11%", "delta": "CAR 18.9%", "tone": "positive", "page": 3},
            {"label": "Deposits / Advances", "value": "₹33,27,400 cr", "delta": "Adv ₹31,95,600 cr", "tone": "neutral", "page": 5},
        ],
    },
    "icici_bank_q2_fy27": {
        "company": "ICICI Bank",
        "ticker": "NSE: ICICIBANK",
        "period": "Q2 FY27",
        "sector": "Private Sector Banking",
        "kpis": [
            {"label": "Net Interest Income", "value": "₹25,339 Cr", "delta": "+17.7% YoY", "tone": "positive", "page": 2},
            {"label": "Profit After Tax", "value": "₹14,843 Cr", "delta": "+20.1% YoY", "tone": "positive", "page": 1},
            {"label": "Net Interest Margin", "value": "4.18%", "delta": "vs 4.30% YoY", "tone": "neutral", "page": 2},
            {"label": "Capital Adequacy", "value": "16.68%", "delta": "CET-1 16.01%", "tone": "positive", "page": 4},
            {"label": "Deposits / Advances", "value": "₹20.50L Cr", "delta": "Adv ₹18.32L Cr", "tone": "positive", "page": 1},
        ],
    },
    "bharti_airtel_q2_fy27": {
        "company": "Bharti Airtel",
        "ticker": "NSE: BHARTIARTL",
        "period": "Q2 FY27",
        "sector": "Telecom · Digital · Africa",
        "kpis": [
            {"label": "Consolidated Revenue", "value": "₹60,878 Cr", "delta": "+16.7% YoY", "tone": "positive", "page": 1},
            {"label": "Consolidated EBITDA", "value": "₹35,240 Cr", "delta": "57.9% Margin", "tone": "positive", "page": 2},
            {"label": "Net Income (Pre-Ex)", "value": "₹9,015 Cr", "delta": "+32.7% YoY", "tone": "positive", "page": 3},
            {"label": "India Mobile ARPU", "value": "₹271", "delta": "vs ₹256 YoY", "tone": "positive", "page": 1},
            {"label": "Customer Base", "value": "693 Mn", "delta": "India 499M · Africa 194M", "tone": "neutral", "page": 2},
        ],
    },
}


class HistoryTurn(BaseModel):
    role: str = Field(..., pattern="^(user|assistant)$")
    content: str = Field(..., min_length=1)


class AskRequest(BaseModel):
    filing_id: str = Field(
        ..., min_length=1, max_length=120, description="Filing identifier (stem of PDF in data/sample_filings/)"
    )
    question: str = Field(..., min_length=2)
    language_code: str = Field(default="en-IN")
    top_k: int = Field(default=4, ge=1, le=8)
    history: list[HistoryTurn] = Field(default_factory=list, description="Optional prior turns for multi-turn follow-ups (last 6 kept)")
    speak: bool = Field(default=False, description="When true, synthesize a Bulbul TTS voice reply for spoken_summary")


class AudioBriefRequest(BaseModel):
    filing_id: str
    language_code: str = Field(default="hi-IN")


class CompareRequest(BaseModel):
    filing_ids: list[str] = Field(..., min_length=2, max_length=3)
    question: str = Field(..., min_length=2)
    language_code: str = Field(default="en-IN")


class RedFlagsRequest(BaseModel):
    filing_id: str
    language_code: str = Field(default="en-IN")


def _get_sarvam_client() -> SarvamClient:
    key = os.getenv("SARVAM_API_KEY", "").strip()
    if key not in _SARVAM_CLIENTS:
        _SARVAM_CLIENTS[key] = SarvamClient(api_key=key)
    return _SARVAM_CLIENTS[key]


BUNDLED_FILING_IDS = {
    "hdfc_bank_q2_fy27",
    "reliance_q2_fy27",
    "wipro_q2_fy27",
    "icici_bank_q2_fy27",
    "bharti_airtel_q2_fy27",
}
MAX_UPLOAD_PDF_BYTES = 15 * 1024 * 1024  # 15 MB strict cap
MAX_UPLOAD_PDF_PAGES = 60  # 60-page strict cap before Vision/PyMuPDF


def _vision_on_load_allowed() -> bool:
    """Allow paid Sarvam Vision parsing for bundled filings only when explicitly enabled."""
    return os.getenv("ALLOW_VISION_ON_LOAD", "0").strip() == "1"


def _has_bundled_vision_cache(filing_id: str) -> bool:
    from backend.ingest import CACHE_DIR, VISION_CACHE_DIR

    return (CACHE_DIR / f"{filing_id}_vision.json").exists() or (VISION_CACHE_DIR / f"vision_raw_{filing_id}.json").exists()


def _resolve_filing_pdf_path(filing_id: str) -> Path | None:
    sample_path = SAMPLE_FILINGS_DIR / f"{filing_id}.pdf"
    if sample_path.exists():
        return sample_path
    live_path = LIVE_FILINGS_DIR / f"{filing_id}.pdf"
    if live_path.exists():
        return live_path
    return None


def _evict_live_filings_lru(max_items: int | None = None) -> None:
    cap = LIVE_FILINGS_MAX_ITEMS if max_items is None else max(0, int(max_items))
    from backend.ingest import CACHE_DIR

    while len(_LIVE_FILINGS_META) > cap:
        evicted_id, _ = _LIVE_FILINGS_META.popitem(last=False)
        _INDEX_CACHE.pop(evicted_id, None)
        _LIVE_PAGE_MAPS.pop(evicted_id, None)
        (LIVE_FILINGS_DIR / f"{evicted_id}.pdf").unlink(missing_ok=True)
        (LIVE_FILINGS_DIR / f"{evicted_id}.page_map.json").unlink(missing_ok=True)
        for suffix in ("_local.json", "_vision.json", ".json"):
            (CACHE_DIR / f"{evicted_id}{suffix}").unlink(missing_ok=True)
        if PAGE_IMAGES_DIR.exists():
            for png in PAGE_IMAGES_DIR.glob(f"{evicted_id}_p*.png"):
                png.unlink(missing_ok=True)


def clear_live_filings_cache() -> None:
    _evict_live_filings_lru(max_items=0)
    for fid in list(_LIVE_FILINGS_META.keys()):
        _LIVE_FILINGS_META.pop(fid, None)
        _INDEX_CACHE.pop(fid, None)
        _LIVE_PAGE_MAPS.pop(fid, None)
    if LIVE_FILINGS_DIR.exists():
        for pdf in LIVE_FILINGS_DIR.glob("live_*.pdf"):
            pdf.unlink(missing_ok=True)
        for side in LIVE_FILINGS_DIR.glob("live_*.page_map.json"):
            side.unlink(missing_ok=True)


async def _get_index(filing_id: str, use_vision: bool = True) -> FilingIndex:
    if filing_id in _INDEX_CACHE:
        if filing_id in _LIVE_FILINGS_META:
            _LIVE_FILINGS_META.move_to_end(filing_id)
        return _INDEX_CACHE[filing_id]
    pdf_path = _resolve_filing_pdf_path(filing_id)
    if pdf_path is None:
        raise HTTPException(status_code=404, detail=f"Filing '{filing_id}' not found.")
    # Credit guard: if the pre-parsed Vision cache is missing on the host, fall back to the
    # local PyMuPDF parser instead of silently paying for a fresh Sarvam Vision job.
    if use_vision and not _vision_on_load_allowed() and not _has_bundled_vision_cache(filing_id):
        use_vision = False
    live_original_pages = _original_pages_from_page_map(filing_id) if filing_id.startswith("live_") else None
    if live_original_pages:
        # v12.3: a selectively indexed live PDF (first 60 pages + key later pages) keeps
        # ORIGINAL page numbers in its chunks; restore them after a restart / cache miss.
        parsed = await asyncio.to_thread(
            parse_pdf_local, pdf_path, filing_id, original_page_numbers=live_original_pages
        )
    else:
        parsed = await ingest_pdf(
            pdf_path,
            filing_id=filing_id,
            use_vision=use_vision,
            client=_get_sarvam_client(),
        )
    idx = FilingIndex(parsed)
    _INDEX_CACHE[filing_id] = idx
    return idx


def _render_pdf_page_png(pdf_path: Path, page_num: int, out_png: Path) -> Path:
    PAGE_IMAGES_DIR.mkdir(parents=True, exist_ok=True)
    if out_png.exists() and out_png.stat().st_size > 0:
        return out_png
    if shutil.which("pdftoppm") is None:
        import pymupdf

        doc = pymupdf.open(pdf_path)
        try:
            doc[page_num - 1].get_pixmap(dpi=150).save(out_png)
        finally:
            doc.close()
        return out_png
    out_prefix = out_png.with_suffix("")
    subprocess.run(
        [
            "pdftoppm",
            "-png",
            "-r",
            "150",
            "-f",
            str(page_num),
            "-l",
            str(page_num),
            "-singlefile",
            str(pdf_path),
            str(out_prefix),
        ],
        check=True,
        capture_output=True,
    )
    if not out_png.exists():
        raise RuntimeError(f"pdftoppm did not create {out_png}")
    return out_png


# ---------------------------------------------------------------------------
# Sarvam Voice Agents (Samvaad) — 11th Sarvam product.
# The browser widget (@sarvam/voice-agents-embed) fetches a signed call URL from
#   GET {base-url}orgs/{org}/workspaces/{ws}/apps/{app}/url?interaction_type=call
# with an X-API-Key header. We point its base-url at this same-origin proxy so the
# real key is injected strictly server-side and never reaches the browser.
# ---------------------------------------------------------------------------
VOICE_AGENT_UPSTREAM = "https://apps.sarvam.ai/api/app-runtime/"
VOICE_AGENT_DEFAULTS = {
    "app_id": "Bhav-Earnin-7cac12e4-7a5d",
    "org_id": "01a2a70e-5910-77ff-b04e-187d15376185",
    "workspace_id": "01a2a70e-5915-747b-98e8-12dacb2184e0",
}
_VOICE_AGENT_PATH_RE = re.compile(r"^[A-Za-z0-9._\-/]*$")
_VOICE_AGENT_ID_RE = re.compile(r"^[A-Za-z0-9._\-]+$")


def _voice_agent_key() -> str:
    return (os.getenv("SARVAM_VOICE_AGENT_API_KEY") or "").strip()


def _voice_agent_ids() -> dict[str, str]:
    return {
        "app_id": (os.getenv("SARVAM_VOICE_AGENT_APP_ID") or VOICE_AGENT_DEFAULTS["app_id"]).strip(),
        "org_id": (os.getenv("SARVAM_VOICE_AGENT_ORG_ID") or VOICE_AGENT_DEFAULTS["org_id"]).strip(),
        "workspace_id": (os.getenv("SARVAM_VOICE_AGENT_WORKSPACE_ID") or VOICE_AGENT_DEFAULTS["workspace_id"]).strip(),
    }


def _voice_agent_enabled() -> bool:
    ids = _voice_agent_ids()
    return bool(_voice_agent_key()) and all(_VOICE_AGENT_ID_RE.match(v or "") for v in ids.values())


@app.get("/api/voice-agent/config")
async def voice_agent_config() -> JSONResponse:
    """Public, non-secret widget config for the Talk to Bhav voice analyst."""
    ids = _voice_agent_ids()
    return JSONResponse(
        content={
            "enabled": _voice_agent_enabled(),
            **ids,
            "session_endpoint": "/api/sarvam/",
            "agent_name": "Bhav Earnings Analyst",
            "knowledge_base": "5 Q2 FY27 Nifty 50 PDFs",
            "languages_count": 11,
            "max_call_minutes": 3,
            "limits": voice_agent_limiter.snapshot(),
        },
        headers={"Cache-Control": "no-store"},
    )


def _voice_agent_path_allowed(path: str) -> bool:
    """Only let the widget reach this agent's own signed-URL endpoint (no open proxy)."""
    if not _VOICE_AGENT_PATH_RE.match(path) or ".." in path:
        return False
    ids = _voice_agent_ids()
    expected = f"orgs/{ids['org_id']}/workspaces/{ids['workspace_id']}/apps/{ids['app_id']}/url"
    return path.strip("/") == expected


@app.api_route("/api/sarvam/{path:path}", methods=["GET", "POST", "OPTIONS"])
async def sarvam_voice_agent_proxy(path: str, request: Request) -> Response:
    origin_headers = {
        "Access-Control-Allow-Origin": request.headers.get("origin", "*"),
        "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
        "Access-Control-Allow-Headers": "Content-Type, X-API-Key, Authorization",
        "Vary": "Origin",
    }
    if request.method == "OPTIONS":
        return Response(status_code=204, headers=origin_headers)
    if not _voice_agent_key():
        return JSONResponse(
            status_code=503,
            content={"detail": "Sarvam Voice Agents is not configured on this server.", "error": "voice_agent_unconfigured"},
            headers=origin_headers,
        )
    if not _voice_agent_path_allowed(path):
        return JSONResponse(
            status_code=404,
            content={"detail": "Unknown Sarvam Voice Agents route.", "error": "not_found"},
            headers=origin_headers,
        )
    ip = client_ip(request.headers, request.client.host if request.client else None)
    allowed, reason, retry_after = voice_agent_limiter.check_and_consume(ip)
    if not allowed:
        va_lang = await _resolve_request_language(request)
        return JSONResponse(
            status_code=429,
            content={
                "detail": rate_limit_message_for_language(va_lang, voice_agent=True),
                "language_code": va_lang,
                "error": "rate_limited",
                "reason": reason,
                "retry_after_seconds": retry_after,
                "cached_samples_available": True,
            },
            headers={**origin_headers, "Retry-After": str(retry_after)},
        )

    upstream = VOICE_AGENT_UPSTREAM + path.strip("/")
    if request.url.query:
        upstream += "?" + request.url.query
    body = await request.body()
    headers = {"X-API-Key": _voice_agent_key(), "Accept": request.headers.get("accept", "application/json")}
    if request.headers.get("content-type"):
        headers["Content-Type"] = request.headers["content-type"]
    try:
        async with httpx.AsyncClient(timeout=20.0) as http:
            resp = await http.request(request.method, upstream, content=body or None, headers=headers)
    except Exception:
        return JSONResponse(
            status_code=502,
            content={"detail": "Sarvam Voice Agents is temporarily unreachable.", "error": "upstream_unavailable"},
            headers=origin_headers,
        )
    content = resp.content
    # Never relay the server-side key, even if an upstream error echoed it.
    key = _voice_agent_key().encode()
    if key and key in content:
        content = content.replace(key, b"[redacted]")
    return Response(
        content=content,
        status_code=resp.status_code,
        media_type=resp.headers.get("content-type", "application/json"),
        headers={**origin_headers, "Cache-Control": "no-store"},
    )



@app.api_route("/", methods=["GET", "HEAD"])
async def serve_ui() -> FileResponse:
    if not FRONTEND_INDEX.exists():
        raise HTTPException(status_code=404, detail="Frontend UI not found.")
    return FileResponse(FRONTEND_INDEX)


_COMPANY_LABELS = {
    "hdfc_bank_q2_fy27": "HDFC Bank",
    "reliance_q2_fy27": "Reliance Industries",
    "wipro_q2_fy27": "Wipro",
}


def _favicon_png() -> bytes:
    """32x32 PNG favicon: three rising bars on a dark rounded tile (matches the inline SVG icon)."""
    size = 32
    bg = (6, 6, 8, 255)
    bars = [  # (x0, x1, y0, y1, rgba)
        (6, 9, 6, 26, (236, 231, 220, 255)),
        (14, 17, 12, 26, (216, 179, 106, 255)),
        (23, 26, 18, 26, (140, 137, 130, 255)),
    ]
    rows = []
    for y in range(size):
        row = bytearray([0])
        for x in range(size):
            # rounded corners (radius 7)
            cx = 7 if x < 7 else (size - 8 if x > size - 8 else x)
            cy = 7 if y < 7 else (size - 8 if y > size - 8 else y)
            if (x - cx) ** 2 + (y - cy) ** 2 > 49:
                row += bytes((0, 0, 0, 0))
                continue
            color = bg
            for x0, x1, y0, y1, rgba in bars:
                if x0 <= x <= x1 and y0 <= y <= y1:
                    color = rgba
            row += bytes(color)
        rows.append(bytes(row))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return (
        bytes([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A])
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(b"".join(rows), 9))
        + chunk(b"IEND", b"")
    )


_FAVICON_PNG = _favicon_png()


@app.api_route("/favicon.ico", methods=["GET", "HEAD"], include_in_schema=False)
async def favicon() -> Response:
    return Response(content=_FAVICON_PNG, media_type="image/png")


@app.get("/health")
async def health() -> dict[str, Any]:
    client = _get_sarvam_client()
    cached_ids = demo_cache.cached_filing_ids()
    return {
        "status": "ok",
        "app": "bhav",
        "cached_companies": [_COMPANY_LABELS.get(fid, fid.replace("_", " ").title()) for fid in cached_ids],
        "cached_responses": demo_cache.size(),
        "live_limits": live_limiter.snapshot(),
        "sarvam_api_configured": client.is_configured,
        "models": {
            "vision": "sarvam-vision (/doc-ai/v1/job/parse)",
            "llm": client.chat_model,
            "stt": client.stt_model,
            "tts": "bulbul",
            "translate": client.translate_model,
            "dictate": "dictate (/v2/dictate)",
            "embeddings": client.embeddings_model,
            "token_factory": client.token_factory_model,
            "prism": client.prism_model,
            "dubbing": "content-studio (/dubbing/jobs)",
            "cowork": "sarvam-cowork (/v2/agents, /v1/responses)",
            "voice_agents": "sarvam-voice-agents / samvaad (/api/sarvam/ -> apps.sarvam.ai/api/app-runtime)",
        },
        "sarvam_products": [
            "Sarvam Vision",
            "Sarvam 105B",
            "Saaras",
            "Dictate",
            "Bulbul",
            "Mayura / Sarvam Translate",
            "Token Factory Embeddings",
            "Sarvam Prism",
            "Content Studio",
            "Sarvam Cowork (Managed Agents)",
            "Sarvam Voice Agents (Samvaad)",
        ],
        "sarvam_products_count": 11,
        "voice_agent_configured": _voice_agent_enabled(),
        "languages": SUPPORTED_LANGUAGES,
        "filings_count": len(list_available_filings()),
    }


@app.get("/api/filings")
async def get_filings() -> dict[str, Any]:
    filings = list_available_filings()
    enriched = []
    for f in filings:
        fid = f["filing_id"]
        snap = FILING_KPI_SNAPSHOTS.get(fid)
        item = dict(f)
        item["company"] = snap["company"] if snap else display_company_name(fid, f["title"])
        item["ticker"] = snap["ticker"] if snap else "CUSTOM PDF"
        item["period"] = snap["period"] if snap else "Uploaded Filing"
        item["sector"] = snap["sector"] if snap else "Corporate Filing"
        item["kpis"] = snap["kpis"] if snap else []
        enriched.append(item)
    return {"filings": enriched}

def _curated_filing_for_symbol(resolved_symbol: str | None) -> str | None:
    if not resolved_symbol:
        return None
    base = re.sub(r"\.(NS|BO)$", "", str(resolved_symbol).strip().upper())
    entry = SYMBOL_TO_FILING.get(f"{base}.NS")
    return entry[0] if entry else None


_LIVE_KEY_PAGE_RE = re.compile(
    r"("
    r"standalone\s+(?:financial\s+)?(?:results|statements?|profit\s+and\s+loss|balance\s+sheet)|"
    r"consolidated\s+(?:financial\s+)?(?:results|statements?|profit\s+and\s+loss|balance\s+sheet)|"
    r"segment\s+(?:reporting|revenue|results|information)|"
    r"audited\s+standalone|audited\s+consolidated|"
    r"statement\s+of\s+profit\s+and\s+loss|"
    r"notes\s+to\s+(?:the\s+)?(?:standalone|consolidated)\s+financial"
    r")",
    re.IGNORECASE,
)


def _live_cache_entry_fresh(meta: dict[str, Any] | None) -> bool:
    """True when a live filing cache entry has the current schema version and is within TTL.

    Entries lacking schema version or timestamp are treated as stale (pre-v12.2).
    """
    if not isinstance(meta, dict):
        return False
    if str(meta.get("cache_schema_version") or "") != LIVE_CACHE_SCHEMA_VERSION:
        return False
    cached_at = meta.get("cached_at")
    if cached_at is None:
        return False
    try:
        age = time.time() - float(cached_at)
    except (TypeError, ValueError):
        return False
    return 0 <= age <= max(0, LIVE_CACHE_TTL_SECONDS)


def _select_live_pdf_pages(
    doc: Any,
    max_pages: int = MAX_UPLOAD_PDF_PAGES,
    extra_max: int | None = None,
) -> list[int]:
    """Return 0-indexed page indices: first max_pages plus capped key later pages."""
    total = int(doc.page_count)
    keep = list(range(min(total, max_pages)))
    if total <= max_pages:
        return keep
    cap_extra = LIVE_PDF_EXTRA_PAGES_MAX if extra_max is None else max(0, int(extra_max))
    extras: list[int] = []
    for i in range(max_pages, total):
        if len(extras) >= cap_extra:
            break
        try:
            text = doc[i].get_text("text") or ""
        except Exception:
            text = ""
        # Prefer pages whose early text looks like a statement / segment header.
        head = text[:1200]
        if _LIVE_KEY_PAGE_RE.search(head):
            extras.append(i)
    return keep + extras


def _cap_live_pdf_pages(
    pdf_bytes: bytes,
    max_pages: int = MAX_UPLOAD_PDF_PAGES,
    extra_max: int | None = None,
) -> tuple[bytes, int, int, list[int]]:
    """Trim a live BSE PDF to first `max_pages` plus a few key later statement pages.

    Returns (pdf_bytes_to_index, total_pages, indexed_pages, original_page_numbers_1indexed).
    Original page numbers are preserved for citations even though the stored PDF is compacted.
    """
    import pymupdf

    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        total = int(doc.page_count)
        selected = _select_live_pdf_pages(doc, max_pages=max_pages, extra_max=extra_max)
        original_pages = [i + 1 for i in selected]
        if total <= max_pages and len(selected) == total:
            return pdf_bytes, total, total, original_pages
        doc.select(selected)
        trimmed = doc.tobytes(garbage=1, deflate=True)
    finally:
        doc.close()
    return trimmed, total, len(original_pages), original_pages


def _store_live_page_map(filing_id: str, original_pages: list[int]) -> dict[int, int]:
    """Map original 1-indexed page -> stored 1-indexed page for rendering."""
    mapping = {int(orig): i + 1 for i, orig in enumerate(original_pages)}
    _LIVE_PAGE_MAPS[filing_id] = mapping
    try:
        LIVE_FILINGS_DIR.mkdir(parents=True, exist_ok=True)
        (LIVE_FILINGS_DIR / f"{filing_id}.page_map.json").write_text(
            json.dumps({str(k): v for k, v in mapping.items()}),
            encoding="utf-8",
        )
    except Exception:
        pass
    return mapping


def _load_live_page_map(filing_id: str) -> dict[int, int]:
    cached = _LIVE_PAGE_MAPS.get(filing_id)
    if cached:
        return cached
    path = LIVE_FILINGS_DIR / f"{filing_id}.page_map.json"
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        mapping = {int(k): int(v) for k, v in raw.items()}
        _LIVE_PAGE_MAPS[filing_id] = mapping
        return mapping
    except Exception:
        return {}


def _original_pages_from_page_map(filing_id: str) -> list[int] | None:
    """Original page numbers ordered by stored page, or None when the PDF was not compacted."""
    mapping = _load_live_page_map(filing_id)
    if not mapping:
        return None
    ordered = [orig for orig, _stored in sorted(mapping.items(), key=lambda kv: kv[1])]
    if ordered == list(range(1, len(ordered) + 1)):
        return None
    return ordered


def _resolve_stored_page(filing_id: str, page_num: int) -> int | None:
    """Translate an original citation page number to the stored PDF page index."""
    mapping = _load_live_page_map(filing_id)
    if not mapping:
        return page_num
    return mapping.get(int(page_num))


@app.post("/api/filings/index-live/{symbol:path}")
async def index_live_bse_filing(symbol: str, refresh: bool = False) -> dict[str, Any]:
    """Resolve any NSE/BSE company and index its latest substantive BSE filing PDF on demand.

    Reuses the exact same PyMuPDF chunking, page-number tracking, /api/filings/{id}/page/{p}
    rendering, and /api/ask cited Q&A pipeline as curated filings, with a bounded LRU cache.
    """
    raw = (symbol or "").strip()
    if not raw:
        raise HTTPException(status_code=400, detail="Symbol is required.")
    # Load the NSE+BSE master asynchronously first, then resolve the identity off the event
    # loop, so lookup_instrument() never runs the blocking ensure_catalog_sync() download
    # (up to ~40s) on the loop and stall /health and every other request.
    if not instruments.catalog_loaded():
        await instruments.ensure_catalog()
    try:
        ident = await asyncio.to_thread(_resolve_live_filing_identity, raw)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    resolved_sym = ident["resolved_symbol"]
    curated_fid = _curated_filing_for_symbol(ident.get("nse_symbol") or resolved_sym)
    if curated_fid:
        idx = await _get_index(curated_fid)
        snap = FILING_KPI_SNAPSHOTS.get(curated_fid, {})
        return {
            "status": "indexed",
            "indexed": True,
            "is_curated": True,
            "cached": True,
            "filing_id": curated_fid,
            "symbol": ident["input_symbol"],
            "resolved_symbol": resolved_sym,
            "nse_symbol": ident.get("nse_symbol"),
            "bse_code": ident.get("bse_code"),
            "exchange": ident.get("exchange"),
            "alias_from": ident.get("alias_from"),
            "company": snap.get("company") or ident["company"],
            "ticker": snap.get("ticker") or f"NSE: {resolved_sym}",
            "period": snap.get("period") or "Q2 FY27",
            "headline": f"{snap.get('company') or ident['company']} · {snap.get('period') or 'Q2 FY27'} Earnings Filing",
            "num_pages": idx.filing.num_pages,
            "num_chunks": len(idx.filing.chunks),
            "parser": idx.filing.parser,
        }

    slug = re.sub(r"[^a-z0-9]+", "_", (resolved_sym or ident.get("bse_code") or "stock").lower()).strip("_")
    live_filing_id = f"live_{slug}"
    pdf_dest = LIVE_FILINGS_DIR / f"{live_filing_id}.pdf"

    # Fast path: reuse bounded LRU cache when fresh (schema version + TTL).
    if not refresh and live_filing_id in _LIVE_FILINGS_META and pdf_dest.exists():
        cached_meta = _LIVE_FILINGS_META[live_filing_id]
        if _live_cache_entry_fresh(cached_meta):
            _LIVE_FILINGS_META.move_to_end(live_filing_id)
            meta = dict(cached_meta)
            meta["cached"] = True
            meta["symbol"] = ident["input_symbol"]
            meta["alias_from"] = ident.get("alias_from")
            return meta
        # Stale pre-v12.2 / expired entry — drop and re-index.
        _LIVE_FILINGS_META.pop(live_filing_id, None)
        _INDEX_CACHE.pop(live_filing_id, None)
        _LIVE_PAGE_MAPS.pop(live_filing_id, None)

    bse_res = await fetch_latest_bse_filing_pdf_async(raw)
    if not bse_res.get("found"):
        return {
            "status": "no_filing_found",
            "indexed": False,
            "is_curated": False,
            "cached": False,
            "filing_id": None,
            "symbol": bse_res.get("input_symbol") or ident["input_symbol"],
            "resolved_symbol": bse_res.get("resolved_symbol") or resolved_sym,
            "nse_symbol": bse_res.get("nse_symbol"),
            "bse_code": bse_res.get("bse_code"),
            "exchange": bse_res.get("exchange") or ident.get("exchange"),
            "alias_from": bse_res.get("alias_from"),
            "company": bse_res.get("company") or ident["company"],
            "message": bse_res.get("message")
            or f"No recent BSE results or transcript PDF found for {ident['company']} — you can still upload any PDF below or check live BSE announcements.",
        }

    pdf_bytes = bse_res["pdf_bytes"]
    if len(pdf_bytes) > live_concall_feed.MAX_PDF_BYTES:
        pdf_bytes = b""  # defence in depth: never index an oversized download
    total_pages = 0
    indexed_pages = 0
    original_pages: list[int] = []
    try:
        if pdf_bytes:
            pdf_bytes, total_pages, indexed_pages, original_pages = await asyncio.to_thread(
                _cap_live_pdf_pages, pdf_bytes, MAX_UPLOAD_PDF_PAGES, LIVE_PDF_EXTRA_PAGES_MAX
            )
    except Exception:
        pdf_bytes = b""
        original_pages = []
    if not pdf_bytes:
        return {
            "status": "no_filing_found",
            "indexed": False,
            "is_curated": False,
            "cached": False,
            "filing_id": None,
            "symbol": bse_res.get("input_symbol") or ident["input_symbol"],
            "resolved_symbol": bse_res.get("resolved_symbol") or resolved_sym,
            "nse_symbol": bse_res.get("nse_symbol"),
            "bse_code": bse_res.get("bse_code"),
            "exchange": bse_res.get("exchange") or ident.get("exchange"),
            "alias_from": bse_res.get("alias_from"),
            "company": bse_res.get("company") or ident["company"],
            "message": (
                f"Downloaded BSE PDF for {bse_res.get('company') or ident['company']} could not be parsed "
                "— you can still upload a PDF below or check live BSE announcements."
            ),
        }
    LIVE_FILINGS_DIR.mkdir(parents=True, exist_ok=True)
    await asyncio.to_thread(pdf_dest.write_bytes, pdf_bytes)

    try:
        # Fast path (v11.8): page text + BM25 only. PyMuPDF's table finder costs ~0.2-0.5s per
        # page locally and several times that on a 0.25 vCPU Lightsail micro, which pushed a
        # 48-page INFY transcript past the ALB's 60s timeout. Tables and dense embeddings are
        # filled in by a background task after this response is sent.
        t_parse = time.perf_counter()
        parsed = await asyncio.to_thread(
            parse_pdf_local,
            pdf_dest,
            live_filing_id,
            extract_tables=False,
            original_page_numbers=original_pages or None,
        )
        parse_ms = round((time.perf_counter() - t_parse) * 1000, 1)
    except Exception:
        pdf_dest.unlink(missing_ok=True)
        return {
            "status": "no_filing_found",
            "indexed": False,
            "is_curated": False,
            "cached": False,
            "filing_id": None,
            "symbol": bse_res.get("input_symbol") or ident["input_symbol"],
            "resolved_symbol": bse_res.get("resolved_symbol") or resolved_sym,
            "nse_symbol": bse_res.get("nse_symbol"),
            "bse_code": bse_res.get("bse_code"),
            "exchange": bse_res.get("exchange") or ident.get("exchange"),
            "alias_from": bse_res.get("alias_from"),
            "company": bse_res.get("company") or ident["company"],
            "message": (
                f"Downloaded BSE PDF for {bse_res.get('company') or ident['company']} could not be parsed "
                "— you can still upload a PDF below or check live BSE announcements."
            ),
        }

    company_name = bse_res.get("company") or ident["company"]
    if ident.get("isin") and ident.get("company"):
        # Batch 3 (#12): canonical company name from the 5,738-row NSE/BSE master.
        company_name = live_concall_feed.canonical_company_display_name(ident["company"]) or company_name
    headline = bse_res.get("headline") or "BSE Filing"
    # The PDF pane title names the company; the raw BSE subject stays in `headline`.
    parsed.title = company_name
    if original_pages:
        _store_live_page_map(live_filing_id, original_pages)
    _INDEX_CACHE[live_filing_id] = FilingIndex(parsed)

    indexed_count = len(original_pages) if original_pages else parsed.num_pages
    pages_capped = bool(total_pages and total_pages > indexed_count)
    meta = {
        "status": "indexed",
        "indexed": True,
        "is_curated": False,
        "cached": False,
        "filing_id": live_filing_id,
        "symbol": bse_res.get("input_symbol") or ident["input_symbol"],
        "resolved_symbol": bse_res.get("resolved_symbol") or resolved_sym,
        "nse_symbol": bse_res.get("nse_symbol"),
        "bse_code": bse_res.get("bse_code"),
        "exchange": bse_res.get("exchange") or ident.get("exchange"),
        "alias_from": bse_res.get("alias_from"),
        "company": company_name,
        "filing_kind": bse_res.get("filing_kind") or "financial_results",
        "headline": headline,
        "announced_date": bse_res.get("announced_date") or "",
        "pdf_url": bse_res.get("pdf_url") or "",
        "num_pages": parsed.num_pages,
        "num_chunks": len(parsed.chunks),
        "parser": parsed.parser,
        "total_pages": total_pages or parsed.num_pages,
        "indexed_pages": indexed_count,
        "indexed_original_pages": list(original_pages) if original_pages else list(range(1, parsed.num_pages + 1)),
        "pages_capped": pages_capped,
        "cache_schema_version": LIVE_CACHE_SCHEMA_VERSION,
        "cached_at": time.time(),
    }
    if meta["pages_capped"]:
        extra = max(0, indexed_count - MAX_UPLOAD_PDF_PAGES)
        if extra:
            meta["page_cap_note"] = (
                f"Indexed the first {MAX_UPLOAD_PDF_PAGES} pages plus {extra} key later "
                f"statement/segment page(s) of {total_pages} "
                f"(live filings keep original page numbers for citations)."
            )
        else:
            meta["page_cap_note"] = (
                f"Indexed the first {indexed_count} of {total_pages} pages "
                f"(live filings are capped at {MAX_UPLOAD_PDF_PAGES} pages)."
            )
    meta["parse_ms"] = parse_ms
    meta["enrichment"] = "background"
    _LIVE_FILINGS_META[live_filing_id] = meta
    _LIVE_FILINGS_META.move_to_end(live_filing_id)
    _evict_live_filings_lru()
    _schedule_live_filing_enrichment(
        live_filing_id, pdf_dest, parsed.title, original_pages=original_pages or None
    )
    return meta


def _schedule_live_filing_enrichment(
    filing_id: str,
    pdf_path: Path,
    title: str,
    *,
    original_pages: list[int] | None = None,
) -> None:
    """Fire-and-forget: add PDF tables and warm dense embeddings AFTER the 200 response."""
    if os.getenv("BHAV_DISABLE_LIVE_ENRICHMENT", "").strip() == "1":
        return
    try:
        task = asyncio.get_running_loop().create_task(
            _enrich_live_filing(filing_id, pdf_path, title, original_pages=original_pages)
        )
    except RuntimeError:
        return
    _LIVE_ENRICH_TASKS.add(task)
    task.add_done_callback(_LIVE_ENRICH_TASKS.discard)


async def _enrich_live_filing(
    filing_id: str,
    pdf_path: Path,
    title: str,
    *,
    original_pages: list[int] | None = None,
) -> None:
    """Background upgrade of a freshly indexed live filing. Never raises.

    1. Re-parse with PyMuPDF tables (same chunk ids / pages) and swap the index in place.
    2. Warm Token Factory embeddings for every chunk so the first semantic /api/ask is fast.
    Requests served before this finishes use the fast BM25 index (and embed lazily as before).
    """
    try:
        fast_idx = _INDEX_CACHE.get(filing_id)
        if fast_idx is None or not pdf_path.exists():
            return
        pages = original_pages
        if not pages:
            pages = (_LIVE_FILINGS_META.get(filing_id) or {}).get("indexed_original_pages")
        full = await asyncio.to_thread(
            parse_pdf_local,
            pdf_path,
            filing_id,
            original_page_numbers=pages,
        )
        full.title = title
        current = _INDEX_CACHE.get(filing_id)
        if current is not fast_idx or filing_id not in _LIVE_FILINGS_META:
            return  # evicted or re-indexed meanwhile
        idx = FilingIndex(full)
        idx._chunk_embeddings = fast_idx._chunk_embeddings
        _INDEX_CACHE[filing_id] = idx
        meta = _LIVE_FILINGS_META.get(filing_id)
        if meta is not None:
            meta["num_chunks"] = len(full.chunks)
            meta["enrichment"] = "tables_ready"

        sarvam = _get_sarvam_client()
        if not sarvam.is_configured or not hasattr(sarvam, "embed_documents"):
            return
        if idx._chunk_embeddings is None:
            idx._chunk_embeddings = {}
        missing = [c for c in idx.chunks if c.chunk_id not in idx._chunk_embeddings]
        for start in range(0, len(missing), 32):
            batch = missing[start : start + 32]
            texts = [
                (c.text + ("\n" + "\n".join(c.tables_md) if c.tables_md else ""))[:2400]
                for c in batch
            ]
            res = await sarvam.embed_documents(texts)
            if len(res.embeddings) != len(batch):
                return
            for c, vec in zip(batch, res.embeddings):
                idx._chunk_embeddings[c.chunk_id] = vec
        meta = _LIVE_FILINGS_META.get(filing_id)
        if meta is not None and _INDEX_CACHE.get(filing_id) is idx:
            meta["enrichment"] = "embeddings_ready"
    except Exception:
        return



def _page_available(filing_id: str, page_num: int, idx: FilingIndex) -> bool:
    """True when the requested original page exists in the index (and live page map, if any)."""
    if page_num < 1:
        return False
    mapping = _load_live_page_map(filing_id) if filing_id.startswith("live_") else {}
    if mapping:
        return page_num in mapping
    return page_num <= idx.filing.num_pages


@app.get("/api/filings/{filing_id}/page/{page_num}")
async def get_filing_page(filing_id: str, page_num: int) -> dict[str, Any]:
    idx = await _get_index(filing_id)
    if not _page_available(filing_id, page_num, idx):
        raise HTTPException(
            status_code=404,
            detail=f"Page {page_num} out of range (1..{idx.filing.num_pages}) for '{filing_id}'.",
        )
    data = idx.get_page_content(page_num)
    data["image_url"] = f"/api/filings/{filing_id}/page/{page_num}/image"
    return data


@app.get("/api/filings/{filing_id}/page/{page_num}/image")
async def get_filing_page_image(filing_id: str, page_num: int) -> FileResponse:
    idx = await _get_index(filing_id)
    if not _page_available(filing_id, page_num, idx):
        raise HTTPException(
            status_code=404,
            detail=f"Page {page_num} out of range (1..{idx.filing.num_pages}) for '{filing_id}'.",
        )
    pdf_path = _resolve_filing_pdf_path(filing_id)
    if pdf_path is None:
        raise HTTPException(status_code=404, detail=f"PDF source for '{filing_id}' not found.")
    stored_page = _resolve_stored_page(filing_id, page_num)
    if stored_page is None:
        raise HTTPException(
            status_code=404,
            detail=f"Page {page_num} was not indexed for '{filing_id}'.",
        )
    out_png = PAGE_IMAGES_DIR / f"{filing_id}_p{page_num}.png"
    try:
        rendered = await asyncio.to_thread(_render_pdf_page_png, pdf_path, stored_page, out_png)
    except Exception as exc:
        raise HTTPException(status_code=500, detail="Failed to render page image.") from exc
    return FileResponse(rendered, media_type="image/png")


class PageVisualRequest(BaseModel):
    company: str = Field(..., min_length=1, max_length=120)
    page_number: int = Field(default=1, ge=1)
    language_code: str = Field(default="en-IN")
    question: str | None = Field(default=None, max_length=400)


def _resolve_filing_id_for_company(company: str) -> str:
    """Map a filing_id ('hdfc_bank_q2_fy27') or company name ('HDFC Bank') to a filing_id."""
    raw = (company or "").strip()
    if raw in _LIVE_FILINGS_META or raw in _INDEX_CACHE:
        return raw
    available = [f["filing_id"] for f in list_available_filings()]
    if raw in available:
        return raw
    lowered = raw.lower()
    slug = re.sub(r"[^a-z0-9]+", "_", lowered).strip("_")
    for fid in available:
        if fid.lower() == slug:
            return fid
    for fid in available:
        name = display_company_name(fid).lower()
        if lowered == name:
            return fid
    for fid in available:
        name = display_company_name(fid).lower()
        first = fid.split("_")[0]
        if (name and (name in lowered or lowered in name)) or (len(first) >= 3 and first in lowered) or slug.startswith(fid.lower()):
            return fid
    raise HTTPException(status_code=404, detail=f"No filing found for company '{raw}'.")


@app.post("/api/page-visual")
async def page_visual_endpoint(request: Request, req: PageVisualRequest) -> dict[str, Any]:
    """Token Factory Visual Page Analyzer: Gemma 4 (gemma4) reads the rendered PDF page image
    and explains its charts, tables, and headline figures in the selected language."""
    filing_id = _resolve_filing_id_for_company(req.company)
    idx = await _get_index(filing_id)
    page_num = req.page_number
    if page_num < 1 or page_num > idx.filing.num_pages:
        raise HTTPException(
            status_code=404,
            detail=f"Page {page_num} out of range (1..{idx.filing.num_pages}) for '{filing_id}'.",
        )
    pdf_path = _resolve_filing_pdf_path(filing_id)
    if pdf_path is None:
        raise HTTPException(status_code=404, detail=f"PDF source for '{filing_id}' not found.")
    client = _get_sarvam_client()
    if not client.is_configured:
        raise HTTPException(
            status_code=503,
            detail="SARVAM_API_KEY is not configured; set it in .env for live Token Factory visual analysis.",
        )
    out_png = PAGE_IMAGES_DIR / f"{filing_id}_p{page_num}.png"
    try:
        rendered = await asyncio.to_thread(_render_pdf_page_png, pdf_path, page_num, out_png)
        image_bytes = await asyncio.to_thread(rendered.read_bytes)
    except Exception as exc:
        raise HTTPException(status_code=500, detail="Failed to render page image.") from exc
    lang = req.language_code if req.language_code in SUPPORTED_LANGUAGES else "en-IN"
    company_label = display_company_name(filing_id, idx.filing.title)
    _reserve_live_call(request)
    try:
        res = await client.token_factory_analyze_page_image(
            image_bytes,
            company=company_label,
            page_number=page_num,
            language_code=lang,
            question=req.question,
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Visual page analysis is temporarily unavailable.") from exc
    if not res.content:
        raise HTTPException(status_code=502, detail="Token Factory returned an empty visual analysis.")
    return {
        "company": company_label,
        "filing_id": filing_id,
        "page_number": page_num,
        "language_code": lang,
        "analysis": res.content,
        "model": res.model,
        "latency_ms": res.latency_ms,
    }


RATE_LIMIT_MESSAGE = (
    "You've reached the live demo limit for new questions. "
    "Try the instant sample queries (they always work), or come back later."
)

RATE_LIMIT_MESSAGES: dict[str, str] = {
    "en-IN": RATE_LIMIT_MESSAGE,
    "hi-IN": (
        "नए सवालों की लाइव डेमो सीमा पूरी हो गई है। "
        "तुरंत चलने वाले सैंपल सवाल आज़माएं (वे हमेशा काम करते हैं), या थोड़ी देर बाद फिर आएं।"
    ),
    "ta-IN": (
        "புதிய கேள்விகளுக்கான நேரடி டெமோ வரம்பு முடிந்துவிட்டது. "
        "உடனடி மாதிரி கேள்விகளை முயற்சிக்கவும் (அவை எப்போதும் வேலை செய்யும்), அல்லது சிறிது நேரம் கழித்து வாருங்கள்."
    ),
    "te-IN": (
        "కొత్త ప్రశ్నలకు లైవ్ డెమో పరిమితి పూర్తయింది. "
        "తక్షణ శాంపిల్ ప్రశ్నలను ప్రయత్నించండి (అవి ఎప్పుడూ పనిచేస్తాయి), లేదా కాసేపటి తర్వాత మళ్లీ రండి."
    ),
    "kn-IN": (
        "ಹೊಸ ಪ್ರಶ್ನೆಗಳ ಲೈವ್ ಡೆಮೊ ಮಿತಿ ಮುಗಿದಿದೆ. "
        "ತಕ್ಷಣದ ಮಾದರಿ ಪ್ರಶ್ನೆಗಳನ್ನು ಪ್ರಯತ್ನಿಸಿ (ಅವು ಯಾವಾಗಲೂ ಕೆಲಸ ಮಾಡುತ್ತವೆ), ಅಥವಾ ಸ್ವಲ್ಪ ಸಮಯದ ನಂತರ ಮತ್ತೆ ಬನ್ನಿ."
    ),
    "mr-IN": (
        "नवीन प्रश्नांसाठी लाइव्ह डेमो मर्यादा पूर्ण झाली आहे. "
        "झटपट नमुना प्रश्न वापरून पहा (ते नेहमी चालतात), किंवा थोड्या वेळाने परत या."
    ),
    "bn-IN": (
        "নতুন প্রশ্নের লাইভ ডেমো সীমা শেষ হয়ে গেছে। "
        "তাৎক্ষণিক নমুনা প্রশ্নগুলো চেষ্টা করুন (এগুলো সবসময় কাজ করে), অথবা কিছুক্ষণ পর আবার আসুন।"
    ),
    "gu-IN": (
        "નવા પ્રશ્નોની લાઇવ ડેમો મર્યાદા પૂરી થઈ ગઈ છે. "
        "તરત ચાલતા નમૂના પ્રશ્નો અજમાવો (તે હંમેશા કામ કરે છે), અથવા થોડી વાર પછી ફરી આવો."
    ),
    "ml-IN": (
        "പുതിയ ചോദ്യങ്ങൾക്കുള്ള ലൈവ് ഡെമോ പരിധി പൂർത്തിയായി. "
        "ഉടനടി പ്രവർത്തിക്കുന്ന സാമ്പിൾ ചോദ്യങ്ങൾ പരീക്ഷിക്കുക (അവ എപ്പോഴും പ്രവർത്തിക്കും), അല്ലെങ്കിൽ അല്പസമയത്തിന് ശേഷം വരൂ."
    ),
    "pa-IN": (
        "ਨਵੇਂ ਸਵਾਲਾਂ ਦੀ ਲਾਈਵ ਡੈਮੋ ਸੀਮਾ ਪੂਰੀ ਹੋ ਗਈ ਹੈ। "
        "ਤੁਰੰਤ ਚੱਲਣ ਵਾਲੇ ਸੈਂਪਲ ਸਵਾਲ ਅਜ਼ਮਾਓ (ਉਹ ਹਮੇਸ਼ਾ ਕੰਮ ਕਰਦੇ ਹਨ), ਜਾਂ ਕੁਝ ਦੇਰ ਬਾਅਦ ਮੁੜ ਆਓ।"
    ),
    "od-IN": (
        "ନୂଆ ପ୍ରଶ୍ନ ପାଇଁ ଲାଇଭ୍ ଡେମୋ ସୀମା ଶେଷ ହୋଇଯାଇଛି। "
        "ତୁରନ୍ତ ଚାଲୁଥିବା ନମୁନା ପ୍ରଶ୍ନଗୁଡ଼ିକୁ ଚେଷ୍ଟା କରନ୍ତୁ (ସେଗୁଡ଼ିକ ସବୁବେଳେ କାମ କରେ), କିମ୍ବା କିଛି ସମୟ ପରେ ଆସନ୍ତୁ।"
    ),
}

VOICE_AGENT_RATE_LIMIT_MESSAGES: dict[str, str] = {
    "en-IN": (
        "The live voice analyst has reached its demo call limit for now. "
        "You can still ask Bhav by voice with the microphone in the composer, or try the instant samples."
    ),
    "hi-IN": (
        "लाइव वॉइस एनालिस्ट की डेमो कॉल सीमा अभी पूरी हो गई है। "
        "आप कंपोज़र के माइक्रोफ़ोन से आवाज़ में सवाल पूछ सकते हैं या तुरंत चलने वाले सैंपल आज़मा सकते हैं।"
    ),
    "ta-IN": (
        "நேரடி குரல் ஆய்வாளரின் டெமோ அழைப்பு வரம்பு தற்போது முடிந்துவிட்டது. "
        "மைக்ரோஃபோன் மூலம் கேள்வி கேட்கலாம் அல்லது உடனடி மாதிரிகளை முயற்சிக்கலாம்."
    ),
    "te-IN": (
        "లైవ్ వాయిస్ అనలిస్ట్ డెమో కాల్ పరిమితి ప్రస్తుతానికి పూర్తయింది. "
        "మీరు మైక్రోఫోన్‌తో ప్రశ్నలు అడగవచ్చు లేదా తక్షణ శాంపిల్స్ ప్రయత్నించవచ్చు."
    ),
    "kn-IN": (
        "ಲೈವ್ ವಾಯ್ಸ್ ಅನಲಿಸ್ಟ್ ಡೆಮೊ ಕರೆ ಮಿತಿ ಸದ್ಯಕ್ಕೆ ಮುಗಿದಿದೆ. "
        "ನೀವು ಮೈಕ್ರೊಫೋನ್ ಮೂಲಕ ಪ್ರಶ್ನೆ ಕೇಳಬಹುದು ಅಥವಾ ತಕ್ಷಣದ ಮಾದರಿಗಳನ್ನು ಪ್ರಯತ್ನಿಸಬಹುದು."
    ),
    "mr-IN": (
        "लाइव्ह व्हॉइस अॅनालिस्टची डेमो कॉल मर्यादा सध्या पूर्ण झाली आहे. "
        "तुम्ही मायक्रोफोनने प्रश्न विचारू शकता किंवा झटपट नमुने वापरून पाहू शकता."
    ),
    "bn-IN": (
        "লাইভ ভয়েস অ্যানালিস্টের ডেমো কল সীমা আপাতত শেষ হয়েছে। "
        "আপনি মাইক্রোফোনে প্রশ্ন করতে পারেন অথবা তাৎক্ষণিক নমুনাগুলো চেষ্টা করতে পারেন।"
    ),
    "gu-IN": (
        "લાઇવ વૉઇસ એનાલિસ્ટની ડેમો કૉલ મર્યાદા હાલ પૂરી થઈ ગઈ છે. "
        "તમે માઇક્રોફોનથી પ્રશ્ન પૂછી શકો છો અથવા તરત ચાલતા નમૂનાઓ અજમાવી શકો છો."
    ),
    "ml-IN": (
        "ലൈവ് വോയ്സ് അനലിസ്റ്റിന്റെ ഡെമോ കോൾ പരിധി ഇപ്പോൾ പൂർത്തിയായി. "
        "മൈക്രോഫോൺ വഴി ചോദിക്കാം അല്ലെങ്കിൽ സാമ്പിൾ ചോദ്യങ്ങൾ പരീക്ഷിക്കാം."
    ),
    "pa-IN": (
        "ਲਾਈਵ ਵਾਇਸ ਐਨਾਲਿਸਟ ਦੀ ਡੈਮੋ ਕਾਲ ਸੀਮਾ ਹੁਣ ਲਈ ਪੂਰੀ ਹੋ ਗਈ ਹੈ। "
        "ਤੁਸੀਂ ਮਾਈਕ੍ਰੋਫ਼ੋਨ ਨਾਲ ਸਵਾਲ ਪੁੱਛ ਸਕਦੇ ਹੋ ਜਾਂ ਤੁਰੰਤ ਸੈਂਪਲ ਅਜ਼ਮਾ ਸਕਦੇ ਹੋ।"
    ),
    "od-IN": (
        "ଲାଇଭ୍ ଭଏସ୍ ଆନାଲିଷ୍ଟର ଡେମୋ କଲ୍ ସୀମା ଏବେ ପାଇଁ ଶେଷ ହୋଇଛି। "
        "ଆପଣ ମାଇକ୍ରୋଫୋନ୍ ମାଧ୍ୟମରେ ପ୍ରଶ୍ନ ପଚାରିପାରିବେ କିମ୍ବା ତୁରନ୍ତ ନମୁନା ଚେଷ୍ଟା କରିପାରିବେ।"
    ),
}

_LANG_PREFIX_TO_CODE: dict[str, str] = {
    code.split("-")[0].lower(): code for code in RATE_LIMIT_MESSAGES
}


def normalize_rate_limit_language(lang: str | None) -> str:
    raw = str(lang or "").strip()
    if raw in RATE_LIMIT_MESSAGES:
        return raw
    prefix = raw.split(",")[0].split(";")[0].split("-")[0].strip().lower()
    return _LANG_PREFIX_TO_CODE.get(prefix, "en-IN")


def rate_limit_message_for_language(language_code: str | None = None, *, voice_agent: bool = False) -> str:
    lang = normalize_rate_limit_language(language_code)
    table = VOICE_AGENT_RATE_LIMIT_MESSAGES if voice_agent else RATE_LIMIT_MESSAGES
    return table.get(lang, table["en-IN"])


async def _resolve_request_language(request: Request, explicit: str | None = None) -> str:
    if explicit:
        return normalize_rate_limit_language(explicit)
    qp = request.query_params
    for key in ("language_code", "lang"):
        if qp.get(key):
            return normalize_rate_limit_language(qp.get(key))
    hdr = request.headers.get("x-bhav-language") or request.headers.get("accept-language")
    try:
        ctype = (request.headers.get("content-type") or "").lower()
        if "application/json" in ctype:
            body = await request.json()
            if isinstance(body, dict):
                body_lang = body.get("language_code") or body.get("target_language_code") or body.get("lang")
                if body_lang:
                    return normalize_rate_limit_language(str(body_lang))
    except Exception:
        pass
    if hdr:
        return normalize_rate_limit_language(hdr)
    return "en-IN"


class LiveLimitExceeded(HTTPException):
    def __init__(self, reason: str, retry_after: int, language_code: str | None = None) -> None:
        self.language_code = normalize_rate_limit_language(language_code) if language_code else None
        super().__init__(status_code=429, detail=rate_limit_message_for_language(self.language_code))
        self.reason = reason
        self.retry_after = retry_after


@app.exception_handler(LiveLimitExceeded)
async def _live_limit_handler(request: Request, exc: LiveLimitExceeded) -> JSONResponse:
    lang = await _resolve_request_language(request, exc.language_code)
    msg = rate_limit_message_for_language(lang)
    return JSONResponse(
        status_code=429,
        content={
            "detail": msg,
            "language_code": lang,
            "error": "rate_limited",
            "reason": exc.reason,
            "retry_after_seconds": exc.retry_after,
            "cached_samples_available": True,
        },
        headers={"Retry-After": str(exc.retry_after)},
    )


def _reserve_live_call(request: Request, cost: int = 1, language_code: str | None = None) -> None:
    """Consume live-call quota for this client, or raise HTTP 429."""
    ip = client_ip(request.headers, request.client.host if request.client else None)
    allowed, reason, retry_after = live_limiter.check_and_consume(ip, cost=cost)
    if not allowed:
        raise LiveLimitExceeded(reason, retry_after, language_code=language_code)


def _is_live_response(payload: dict[str, Any]) -> bool:
    """Only cache genuine live Sarvam answers, never offline-extractive fallbacks."""
    model = payload.get("model")
    if model is None and isinstance(payload.get("brief"), dict):
        model = payload["brief"].get("model")
    return bool(model) and model != "offline-extractive"


def _validate_pdf_bytes(raw_bytes: bytes) -> int:
    """Validate PDF magic bytes, non-empty size, and page cap BEFORE running Vision or saving."""
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Uploaded PDF file is empty.")
    if len(raw_bytes) > MAX_UPLOAD_PDF_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"PDF exceeds the {MAX_UPLOAD_PDF_BYTES // (1024 * 1024)} MB upload limit.",
        )
    if not raw_bytes.startswith(b"%PDF-"):
        raise HTTPException(
            status_code=400,
            detail="Uploaded file is not a valid PDF document (missing %PDF- header).",
        )
    try:
        import pymupdf

        with pymupdf.open(stream=raw_bytes, filetype="pdf") as doc:
            page_count = doc.page_count
    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail="Could not read PDF structure. Please upload a valid, unencrypted PDF.",
        ) from exc
    if page_count < 1:
        raise HTTPException(status_code=400, detail="Uploaded PDF has no readable pages.")
    if page_count > MAX_UPLOAD_PDF_PAGES:
        raise HTTPException(
            status_code=413,
            detail=f"PDF has {page_count} pages, exceeding the {MAX_UPLOAD_PDF_PAGES}-page upload limit.",
        )
    return page_count


async def _handle_pdf_upload(file: UploadFile, use_vision: bool = True) -> dict[str, Any]:
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are supported.")
    safe_stem = "".join(c if c.isalnum() or c in "_-" else "_" for c in Path(file.filename).stem).lower().strip("_-")
    if not safe_stem:
        safe_stem = f"filing_{int(time.time())}"
    if safe_stem in BUNDLED_FILING_IDS:
        raise HTTPException(
            status_code=400,
            detail="That filename is reserved for a bundled sample filing. Please rename your PDF and upload again.",
        )

    # Read up to MAX_UPLOAD_PDF_BYTES + 1 bytes to enforce cap before touching disk or Vision.
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > MAX_UPLOAD_PDF_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"PDF exceeds the {MAX_UPLOAD_PDF_BYTES // (1024 * 1024)} MB upload limit.",
            )
        chunks.append(chunk)
    raw_bytes = b"".join(chunks)
    _validate_pdf_bytes(raw_bytes)

    SAMPLE_FILINGS_DIR.mkdir(parents=True, exist_ok=True)
    # Unique suffix prevents concurrent upload collisions on identical filenames.
    unique_id = f"{safe_stem}_{uuid.uuid4().hex[:8]}"
    dest = SAMPLE_FILINGS_DIR / f"{unique_id}.pdf"
    dest.write_bytes(raw_bytes)
    try:
        parsed = await ingest_pdf(
            dest,
            filing_id=unique_id,
            use_vision=use_vision,
            client=_get_sarvam_client(),
            force_refresh=True,
        )
    except HTTPException:
        dest.unlink(missing_ok=True)
        raise
    except Exception as exc:
        dest.unlink(missing_ok=True)
        raise HTTPException(
            status_code=400,
            detail="Could not parse the uploaded PDF. Please verify it is a readable earnings PDF.",
        ) from exc
    _INDEX_CACHE[unique_id] = FilingIndex(parsed)
    return {
        "filing_id": parsed.filing_id,
        "title": parsed.title,
        "company": display_company_name(parsed.filing_id, parsed.title),
        "filename": dest.name,
        "size_kb": round(dest.stat().st_size / 1024, 1),
        "num_pages": parsed.num_pages,
        "num_chunks": len(parsed.chunks),
        "parser": parsed.parser,
        "indexed": True,
    }


@app.post("/api/upload")
async def upload_filing(
    request: Request,
    file: UploadFile = File(...),
    use_vision: bool = Form(default=True),
) -> dict[str, Any]:
    # Enforce rate limits regardless of use_vision so use_vision=false cannot bypass caps.
    _reserve_live_call(request)
    return await _handle_pdf_upload(file, use_vision=use_vision)


@app.post("/api/ingest")
async def upload_and_ingest(
    request: Request,
    file: UploadFile = File(...),
    use_vision: bool = Form(default=True),
) -> dict[str, Any]:
    # Enforce rate limits regardless of use_vision so use_vision=false cannot bypass caps.
    _reserve_live_call(request)
    return await _handle_pdf_upload(file, use_vision=use_vision)



async def _finish_scope_refusal(
    refusal: dict[str, Any], req: AskRequest, request: Request, answer_language: str
) -> dict[str, Any]:
    """Attach an honest trace (no retrieval / generation happened) and optional TTS."""
    payload = dict(refusal)
    payload["language_code"] = answer_language
    payload["pipeline_trace"] = [
        {
            "step": "Scope Check",
            "product": "Bhav Scope Guard",
            "status": "ok",
            "detail": (
                "Question asks about a different company than the open filing"
                if payload.get("refusal_kind") == "wrong_company"
                else "Question is outside the scope of the open filing"
            ),
            "latency_ms": 1,
        }
    ]
    if req.speak:
        client = _get_sarvam_client()
        if client.is_configured:
            try:
                _reserve_live_call(request)
                tts = await client.text_to_speech(payload["spoken_summary"], language_code=answer_language)
                payload.update({
                    "audio_base64": tts.audio_base64,
                    "audio_mime_type": tts.mime_type,
                    "tts_latency_ms": tts.latency_ms,
                })
            except Exception:
                pass
    return payload


@app.post("/api/ask")
async def ask(req: AskRequest, request: Request) -> dict[str, Any]:
    history = [{"role": t.role, "content": t.content[:700]} for t in req.history[-6:]]
    # Batch 3 (#9): a question typed in an Indic script is answered in that script's language,
    # even when the UI language differs; Latin-script questions keep the UI language.
    answer_language = detect_question_language(req.question, req.language_code)
    # Day-1 P0.1: wrong-company / out-of-scope questions get a clean localized refusal
    # (never cached answers, never figures from the open filing).
    scope_refusal = build_scope_refusal(req.filing_id, req.question, answer_language)
    if scope_refusal is not None:
        return await _finish_scope_refusal(scope_refusal, req, request, answer_language)
    # Only read/write standalone first-turn answers in demo_cache so follow-ups never collide.
    if not history:
        hit = demo_cache.get("ask", req.filing_id, req.question, answer_language)
        if hit is not None:
            hit = sanitize_payload_texts(refine_ask_payload(hit, await _get_index(req.filing_id)))
            if req.speak and not hit.get("audio_base64"):
                client = _get_sarvam_client()
                if client.is_configured:
                    try:
                        _reserve_live_call(request)
                        tts = await client.text_to_speech(
                            hit.get("spoken_summary") or _brief_speech_text(hit.get("answer", ""))[:500],
                            language_code=answer_language,
                        )
                        hit = {**hit, "audio_base64": tts.audio_base64, "audio_mime_type": tts.mime_type, "tts_latency_ms": tts.latency_ms}
                    except Exception:
                        pass
            return label_trace_for_parser(ensure_pipeline_trace(hit, "ask", cached=True), await _parser_for(req.filing_id))
    idx = await _get_index(req.filing_id)
    client = _get_sarvam_client()
    if client.is_configured:
        _reserve_live_call(request)
    extra_kwargs: dict[str, Any] = {"history": history} if history else {}
    try:
        res = await answer_question(
            idx,
            req.question,
            language_code=answer_language,
            top_k=req.top_k,
            client=client,
            **extra_kwargs,
        )
    except Exception:
        if not client.is_configured:
            raise
        # Sarvam unavailable / rate-limited upstream: degrade to the grounded offline answer.
        res = await answer_question(
            idx,
            req.question,
            language_code=answer_language,
            top_k=req.top_k,
            client=SarvamClient(api_key=""),
            **extra_kwargs,
        )
    payload = label_trace_for_parser(
        ensure_pipeline_trace(refine_ask_payload(asdict(res), idx), "ask", cached=False),
        str(getattr(idx.filing, "parser", "") or ""),
    )
    payload = sanitize_payload_texts(payload)
    if not history and _is_live_response(payload):
        demo_cache.put("ask", req.filing_id, req.question, answer_language, payload)
    if req.speak and client.is_configured:
        try:
            tts = await client.text_to_speech(
                payload.get("spoken_summary") or _brief_speech_text(payload.get("answer", ""))[:500],
                language_code=answer_language,
            )
            payload = {
                **payload,
                "audio_base64": tts.audio_base64,
                "audio_mime_type": tts.mime_type,
                "tts_latency_ms": tts.latency_ms,
            }
        except Exception:
            pass
    return payload


@app.post("/api/compare")
async def compare(req: CompareRequest, request: Request) -> dict[str, Any]:
    unique_ids = list(dict.fromkeys(req.filing_ids))
    if len(unique_ids) < 2:
        raise HTTPException(status_code=400, detail="Please select at least 2 distinct filings to compare.")
    hit = demo_cache.get("compare", unique_ids, req.question, req.language_code)
    if hit is not None:
        refined = sanitize_payload_texts(refine_compare_payload(
            label_trace_for_parser(
                ensure_pipeline_trace(hit, "compare", cached=True),
                [await _parser_for(f) for f in unique_ids],
            ),
            await _compare_source_text(unique_ids),
            await _compare_sources_by_filing(unique_ids),
        ))
        # v12.3: never serve Compare answers that failed grounding / unit-scale checks.
        if (refined.get("grounding") or {}).get("hallucination_free") is not False:
            return refined
    indices: dict[str, FilingIndex] = {}
    for fid in unique_ids:
        indices[fid] = await _get_index(fid)
    client = _get_sarvam_client()
    if client.is_configured:
        _reserve_live_call(request)
    try:
        res = await compare_filings(indices, unique_ids, req.question, language_code=req.language_code, client=client)
    except Exception:
        if not client.is_configured:
            raise
        res = await compare_filings(
            indices, unique_ids, req.question, language_code=req.language_code, client=SarvamClient(api_key="")
        )
    payload = refine_compare_payload(
        label_trace_for_parser(
            ensure_pipeline_trace(asdict(res), "compare", cached=False),
            [await _parser_for(f) for f in unique_ids],
        ),
        await _compare_source_text(unique_ids),
        await _compare_sources_by_filing(unique_ids),
    )
    # is_valid_cacheable_response also rejects hallucination_free=false Compare payloads.
    if _is_live_response(payload) and (payload.get("grounding") or {}).get("hallucination_free") is not False:
        demo_cache.put("compare", unique_ids, req.question, req.language_code, payload)
    return sanitize_payload_texts(payload)


@app.post("/api/red-flags")
async def red_flags(req: RedFlagsRequest, request: Request) -> dict[str, Any]:
    hit = demo_cache.get("red-flags", req.filing_id, "", req.language_code)
    if hit is not None:
        # Batch 3 (#7): cached red flags get the same numerical-direction check as fresh scans.
        # v12.5 P1: also fix citation pages and contradictory titles.
        # P0.3: a cached non-English scan that is still Latin-heavy (Roman Hinglish) is not served.
        refined = refine_red_flags_payload(hit, await _filing_pages_or_none(req.filing_id))
        if not is_latin_heavy_red_flags_payload(refined, req.language_code) and not red_flags_payload_has_marker_leak(refined):
            return refined
    idx = await _get_index(req.filing_id)
    client = _get_sarvam_client()
    if client.is_configured:
        _reserve_live_call(request)
    try:
        res = await scan_red_flags(idx, language_code=req.language_code, client=client)
    except Exception:
        if not client.is_configured:
            raise
        res = await scan_red_flags(idx, language_code=req.language_code, client=SarvamClient(api_key=""))
    payload = refine_red_flags_payload(asdict(res), await _filing_pages_or_none(req.filing_id))
    if red_flags_payload_has_marker_leak(payload):
        # v13.5: never serve a scan that still leaks a translation marker; use the grounded
        # extractive scan instead, which is not cached.
        res = await scan_red_flags(idx, language_code=req.language_code, client=SarvamClient(api_key=""))
        payload = refine_red_flags_payload(asdict(res), await _filing_pages_or_none(req.filing_id))
        payload = repair_red_flags_marker_leaks(payload)
    if _is_live_response(payload) and not red_flags_payload_has_marker_leak(payload):
        demo_cache.put("red-flags", req.filing_id, "", req.language_code, payload)
    return payload


_MAX_AUDIO_BYTES = 10 * 1024 * 1024  # 10 MB upload cap for voice queries


def _normalize_audio_to_wav(
    audio_bytes: bytes,
    filename: str = "query.webm",
    content_type: str = "audio/webm",
) -> tuple[bytes, str, str]:
    """Validate uploaded audio and convert WebM/OGG/MP4/M4A to 16kHz mono WAV via ffmpeg."""
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="Audio file is empty. Please record a short voice question.")
    if len(audio_bytes) > _MAX_AUDIO_BYTES:
        raise HTTPException(status_code=413, detail="Audio file exceeds the 10 MB limit. Keep voice queries under 60 seconds.")

    is_wav = audio_bytes[:4] == b"RIFF" and audio_bytes[8:12] == b"WAVE"
    if is_wav:
        return audio_bytes, "query.wav", "audio/wav"

    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        return audio_bytes, filename or "query.webm", content_type or "audio/webm"

    ext = Path(filename or "query.webm").suffix or ".webm"
    with tempfile.TemporaryDirectory() as td:
        in_path = Path(td) / f"input{ext}"
        out_path = Path(td) / "output.wav"
        in_path.write_bytes(audio_bytes)
        proc = subprocess.run(
            [ffmpeg_bin, "-y", "-i", str(in_path), "-ar", "16000", "-ac", "1", "-f", "wav", str(out_path)],
            capture_output=True,
            timeout=25,
        )
        if proc.returncode == 0 and out_path.exists() and out_path.stat().st_size > 44:
            return out_path.read_bytes(), "query.wav", "audio/wav"
    return audio_bytes, filename or "query.webm", content_type or "audio/webm"


@app.post("/api/transcribe")
async def transcribe_audio(
    request: Request,
    audio: UploadFile = File(...),
    language_code: str = Form(default="unknown"),
    mode: str = Form(default="codemix"),
) -> dict[str, Any]:
    """Transcribe browser/mobile voice audio (WebM/OGG/WAV) via Sarvam Saaras STT."""
    client = _get_sarvam_client()
    if not client.is_configured:
        raise HTTPException(
            status_code=503,
            detail="SARVAM_API_KEY is not configured; set it in .env for live Saaras speech-to-text.",
        )

    audio_bytes = await audio.read()
    norm_bytes, norm_name, norm_ct = _normalize_audio_to_wav(
        audio_bytes,
        filename=audio.filename or "query.webm",
        content_type=audio.content_type or "audio/webm",
    )
    _reserve_live_call(request)

    lang_hint = (language_code or "unknown").strip()
    if lang_hint not in SUPPORTED_LANGUAGES and lang_hint != "unknown":
        lang_hint = "unknown"

    try:
        stt = await client.speech_to_text(
            norm_bytes,
            filename=norm_name,
            content_type=norm_ct,
            language_code=lang_hint,
            mode=mode or "codemix",
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail="Live transcription is temporarily unavailable. Type your question or try an instant sample query.",
        ) from exc

    return {
        "transcript": stt.transcript,
        "language_code": stt.language_code,
        "detected_language": stt.language_code,
        "latency_ms": stt.latency_ms,
        "model": client.stt_model,
    }


@app.post("/api/voice-ask")
async def voice_ask(
    request: Request,
    audio: UploadFile = File(...),
    filing_id: str = Form(...),
    language_code: str = Form(default="hi-IN"),
) -> dict[str, Any]:
    t0 = time.perf_counter()
    client = _get_sarvam_client()
    if not client.is_configured:
        raise HTTPException(
            status_code=503,
            detail="SARVAM_API_KEY is not configured; set it in .env for live Saaras v4 + Bulbul voice Q&A.",
        )

    audio_bytes = await audio.read()
    _reserve_live_call(request)
    try:
        return await _voice_ask_live(client, audio, audio_bytes, filing_id, language_code, t0)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail="Live voice is temporarily unavailable. Try the instant sample queries instead.",
        ) from exc


async def _voice_ask_live(
    client: SarvamClient,
    audio: UploadFile,
    audio_bytes: bytes,
    filing_id: str,
    language_code: str,
    t0: float,
) -> dict[str, Any]:
    norm_bytes, norm_name, norm_ct = _normalize_audio_to_wav(
        audio_bytes,
        filename=audio.filename or "query.wav",
        content_type=audio.content_type or "audio/wav",
    )
    stt = await client.speech_to_text(
        norm_bytes,
        filename=norm_name,
        content_type=norm_ct,
        language_code=language_code,
        mode="codemix",
    )
    idx = await _get_index(filing_id)
    # Day-1 P0.1: spoken wrong-company / out-of-scope questions get the same clean refusal.
    voice_refusal = build_scope_refusal(
        filing_id,
        stt.transcript,
        language_code,
        company_name=display_company_name(filing_id, getattr(idx.filing, "title", None)),
    )
    if voice_refusal is not None:
        qa_payload = sanitize_payload_texts(voice_refusal)
        tts = await client.text_to_speech(qa_payload["spoken_summary"], language_code=language_code)
        return {
            "transcript": stt.transcript,
            "detected_language": stt.language_code,
            "qa": qa_payload,
            "audio_base64": tts.audio_base64,
            "audio_mime_type": tts.mime_type,
            "latency_breakdown_ms": {
                "stt_ms": stt.latency_ms,
                "rag_llm_ms": 0.0,
                "tts_ms": tts.latency_ms,
                "total_ms": round((time.perf_counter() - t0) * 1000, 1),
            },
        }
    qa = await answer_question(
        idx,
        stt.transcript,
        language_code=language_code,
        client=client,
    )
    tts = await client.text_to_speech(
        sanitize_user_facing_answer(qa.spoken_summary), language_code=language_code
    )
    total_ms = round((time.perf_counter() - t0) * 1000, 1)

    return {
        "transcript": stt.transcript,
        "detected_language": stt.language_code,
        "qa": sanitize_payload_texts(asdict(qa)),
        "audio_base64": tts.audio_base64,
        "audio_mime_type": tts.mime_type,
        "latency_breakdown_ms": {
            "stt_ms": stt.latency_ms,
            "rag_llm_ms": qa.latency_ms,
            "tts_ms": tts.latency_ms,
            "total_ms": total_ms,
        },
    }


async def _native_script_speech(text: str, language_code: str, client: SarvamClient) -> str:
    """v11.12: rewrite Latin words in a non-English brief into the target native script before Bulbul."""
    if not text or not is_native_language(language_code):
        return text
    transliterate = None
    if client.is_configured and hasattr(client, "transliterate_text"):
        async def transliterate(span: str, lang: str) -> str:  # noqa: F811
            return await client.transliterate_text(span, lang)
    return await localize_speech_text(text, language_code, transliterate)


def _cached_brief_is_stale(hit: dict[str, Any], language_code: str) -> bool:
    """A cached non-English audio brief is stale if it predates the native-script speech fix
    or its spoken script still contains Latin-script words."""
    if not is_native_language(language_code):
        return False
    if hit.get("speech_script_version") != SPEECH_SCRIPT_VERSION:
        return True
    return has_latin_words(str(hit.get("spoken_text") or ""))


_BRIEF_MAX_CHARS = 820  # ~60 s of Bulbul speech across English and Indian languages
_NO_GUIDANCE_RE = re.compile(
    r"(no|not|n't)\b[^.]{0,80}\b(outlook|guidance)|कोई[^.।]{0,80}(आउटलुक|गाइडेंस|outlook|guidance)",
    re.IGNORECASE,
)


def _fix_airtel_ratio_direction(text: str, filing_id: str) -> str:
    """Guard against flipped '1.18 to 1.63' phrasing for Bharti Airtel net debt-to-EBITDA (improved 1.63 -> 1.18)."""
    if not text or "airtel" not in (filing_id or "").lower():
        return text
    # Hindi: "1.18 से घटकर 1.63" / "1.18 से सुधरकर 1.63" / "1.18 से 1.63" -> "1.63 से घटकर 1.18"
    fixed = re.sub(
        r"1\.18\s*से\s*(?:घटकर|सुधरकर|कम\s*होकर)?\s*1\.63",
        "1.63 से घटकर 1.18",
        text,
    )
    # English: "from 1.18 to 1.63" -> "from 1.63 down to 1.18"
    fixed = re.sub(
        r"from\s+1\.18\s+(?:down\s+)?to\s+1\.63",
        "from 1.63 down to 1.18",
        fixed,
        flags=re.IGNORECASE,
    )
    return fixed


def _trim_brief_answer(answer: str, max_chars: int = _BRIEF_MAX_CHARS) -> str:
    """Keep the brief near 60 seconds: drop 'no guidance disclosed' filler and cut at a sentence end."""
    text = (answer or "").strip()
    sentences = [x for x in re.split(r"(?<=[.!?।])\s+", text) if x.strip()]
    kept = [x for x in sentences if not _NO_GUIDANCE_RE.search(x)]
    if not kept:
        kept = sentences
    out: list[str] = []
    total = 0
    for sent in kept:
        if out and total + len(sent) + 1 > max_chars:
            break
        out.append(sent.strip())
        total += len(sent) + 1
    return " ".join(out).strip() or text


def _brief_speech_text(answer: str) -> str:
    """Turn a cited markdown answer into clean speakable prose for Bulbul TTS."""
    text = re.sub(r"\[[^\]\n]{0,60}?Pages?\s*\d+[^\]\n]{0,30}\]", "", answer or "", flags=re.IGNORECASE)
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    lines = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or set(stripped) <= set("|-: "):
            continue
        if stripped.startswith("|"):
            cells = [c.strip() for c in stripped.strip("|").split("|") if c.strip()]
            stripped = ", ".join(cells)
        stripped = re.sub(r"^[#>*\-\s]+", "", stripped)
        lines.append(stripped)
    text = " ".join(lines)
    text = re.sub(r"\s+([,.।])", r"\1", text)
    return re.sub(r"\s{2,}", " ", text).strip()


@app.post("/api/audio-brief")
async def audio_brief(req: AudioBriefRequest, request: Request) -> dict[str, Any]:
    """Generate a 60-second vernacular Earnings Audio Brief (highlights + red flags)."""
    hit = demo_cache.get("audio-brief", req.filing_id, "", req.language_code)
    if hit is not None and not _cached_brief_is_stale(hit, req.language_code):
        return hit
    idx = await _get_index(req.filing_id)
    if _get_sarvam_client().is_configured:
        _reserve_live_call(request)
    try:
        payload = await _audio_brief_live(req, idx)
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail="Live audio brief is temporarily unavailable. Try the instant sample queries instead.",
        ) from exc
    if _is_live_response(payload):
        demo_cache.put("audio-brief", req.filing_id, "", req.language_code, payload)
    return payload


async def _audio_brief_live(req: AudioBriefRequest, idx: FilingIndex) -> dict[str, Any]:
    prompt = (
        "Give an investor earnings brief of about 110-130 words (about 60 seconds when read aloud) covering: "
        "(1) headline revenue, profit, and margin with YoY changes, "
        "(2) one or two key growth drivers, and (3) one or two key financial risks or watch-outs "
        "(such as margin pressure, asset quality, provisions, debt, or attrition), "
        "plus management outlook or guidance only if it is explicitly disclosed. "
        "Do not list generic macro or geopolitical risk-factor disclosures. "
        "When stating ratio improvements or declines (for example, net debt-to-EBITDA improving from 1.63 down to 1.18), "
        "preserve the exact from-prior-to-current direction and never flip the two numbers. "
        "Cite pages inline right after each figure, e.g. [Page 4]. "
        "Write it as flowing prose for listening, not bullet points."
    )
    client = _get_sarvam_client()
    qa = await answer_question(idx, prompt, language_code=req.language_code, top_k=5, client=client)
    # Voice the full cited brief (minus citation tags / markdown) so the brief is a
    # substantive ~1-minute listen rather than the <=35-word voice summary used for Q&A.
    qa.answer = _fix_airtel_ratio_direction(_trim_brief_answer(qa.answer), req.filing_id)
    spoken_text = _fix_airtel_ratio_direction(_brief_speech_text(qa.answer) or qa.spoken_summary, req.filing_id)
    spoken_text = await _native_script_speech(spoken_text, req.language_code, client)
    audio_b64 = ""
    tts_ms = 0.0
    if client.is_configured:
        tts = await client.text_to_speech(spoken_text, language_code=req.language_code)
        audio_b64 = tts.audio_base64
        tts_ms = tts.latency_ms
    return {
        "filing_id": req.filing_id,
        "language_code": req.language_code,
        "brief": asdict(qa),
        "audio_base64": audio_b64,
        "audio_mime_type": "audio/wav",
        "tts_latency_ms": tts_ms,
        "spoken_text": spoken_text,
        "speech_script_version": SPEECH_SCRIPT_VERSION,
    }
class TTSRequest(BaseModel):
    text: str = Field(..., min_length=2, max_length=1200)
    language_code: str = Field(default="en-IN", max_length=16)


@app.post("/api/tts")
async def synthesize_tts(req: TTSRequest, request: Request) -> dict[str, Any]:
    """Synthesize a concise spoken verdict or summary via Sarvam Bulbul."""
    client = _get_sarvam_client()
    if not client.is_configured:
        raise HTTPException(
            status_code=503,
            detail="Live voice synthesis is offline right now; read the cited summary above.",
        )
    lang = req.language_code if req.language_code in SUPPORTED_LANGUAGES else "en-IN"
    spoken = _brief_speech_text(req.text) or req.text.strip()
    if len(spoken) > 700:
        spoken = spoken[:697].rsplit(" ", 1)[0] + "."
    _reserve_live_call(request)
    try:
        tts = await client.text_to_speech(spoken, language_code=lang)
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail="Voice playback is temporarily unavailable. You can still read or save the cited summary.",
        ) from exc
    return {
        "audio_base64": tts.audio_base64,
        "audio_mime_type": tts.mime_type,
        "language_code": lang,
        # Public Bulbul v3 label only; never echo raw TTS env configuration.
        "model": "bulbul:v3",
        "latency_ms": tts.latency_ms,
    }


@app.get("/api/benchmarks")
async def get_benchmarks() -> dict[str, Any]:
    """Return measured local checks, live Sarvam API evals, and honest known limits."""
    bench_path = Path(__file__).resolve().parent.parent / "data" / "benchmarks_v10.json"
    if not bench_path.exists():
        raise HTTPException(status_code=404, detail="Benchmarks artifact not generated yet.")
    return json.loads(bench_path.read_text(encoding="utf-8"))


@app.get("/api/concall/samples")
async def concall_samples_endpoint() -> dict[str, Any]:
    """Return 1-click Q2 FY27 earnings call excerpts grounded in the indexed filings."""
    return {"samples": list_concall_samples()}


@app.post("/api/concall/translate")
async def concall_translate_endpoint(request: Request) -> dict[str, Any]:
    """Translate and fact-check a concall audio clip, live mic clip, or transcript against the Q2 FY27 filing."""
    content_type = (request.headers.get("content-type") or "").lower()

    filing_id = ""
    target_language = "hi-IN"
    sample_id: str | None = None
    transcript: str | None = None
    audio_bytes: bytes | None = None
    audio_filename: str | None = None
    audio_content_type: str | None = None

    if "multipart/form-data" in content_type:
        form = await request.form()
        filing_id = str(form.get("filing_id") or "").strip()
        target_language = str(form.get("target_language") or "hi-IN").strip() or "hi-IN"
        sample_id = str(form.get("sample_id") or "").strip() or None
        transcript = str(form.get("transcript") or "").strip() or None
        audio_field = form.get("audio") or form.get("file")
        if audio_field is not None and hasattr(audio_field, "read"):
            raw_bytes = await audio_field.read()
            raw_name = getattr(audio_field, "filename", None) or "concall.webm"
            raw_ct = getattr(audio_field, "content_type", None) or "audio/webm"
            try:
                clean_name, _ext = validate_concall_audio(raw_name, raw_bytes)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            norm_bytes, norm_name, norm_ct = _normalize_audio_to_wav(
                raw_bytes,
                filename=clean_name,
                content_type=raw_ct,
            )
            audio_bytes = norm_bytes
            audio_filename = norm_name
            audio_content_type = norm_ct
    else:
        try:
            body = await request.json()
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Invalid JSON request body.") from exc
        if not isinstance(body, dict):
            raise HTTPException(status_code=400, detail="Expected a JSON object.")
        filing_id = str(body.get("filing_id") or "").strip()
        target_language = str(body.get("target_language") or "hi-IN").strip() or "hi-IN"
        sample_id = str(body.get("sample_id") or "").strip() or None
        transcript = str(body.get("transcript") or "").strip() or None

    if sample_id:
        sample_obj = get_concall_sample(sample_id)
        if sample_obj is None:
            raise HTTPException(status_code=404, detail=f"Unknown concall sample: {sample_id}")
        if not filing_id:
            filing_id = sample_obj["filing_id"]

    if not filing_id:
        filing_id = "hdfc_bank_q2_fy27"
    if len(filing_id) > 120:
        raise HTTPException(status_code=400, detail="Invalid filing_id.")
    if transcript and len(transcript) > 6000:
        transcript = transcript[:6000]

    if target_language not in SUPPORTED_LANGUAGES:
        target_language = "hi-IN"

    if audio_bytes is None and not sample_id and not transcript:
        raise HTTPException(
            status_code=400,
            detail="Provide a concall audio file, a sample_id, or a transcript to translate and fact-check.",
        )

    idx = await _get_index(filing_id)
    client = _get_sarvam_client()
    if audio_bytes is not None:
        if not client.is_configured:
            raise HTTPException(
                status_code=503,
                detail="Live concall audio transcription requires SARVAM_API_KEY. Try a 1-click sample concall or paste a transcript.",
            )
        _reserve_live_call(request)
    elif client.is_configured and target_language != "en-IN":
        _reserve_live_call(request)

    try:
        return await translate_and_factcheck_concall(
            idx,
            transcript=transcript,
            sample_id=sample_id,
            audio_bytes=audio_bytes,
            audio_filename=audio_filename,
            audio_content_type=audio_content_type,
            target_language=target_language,
            client=client,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail="Concall translation is temporarily unavailable. Try one of the bundled Q2 FY27 concall excerpts.",
        ) from exc


@app.get("/api/market/{symbol_or_filing_id:path}")
async def market_quote_endpoint(symbol_or_filing_id: str, refresh: bool = False) -> dict[str, Any]:
    """Return the NSE market quote for a pre-indexed filing or sanitized NSE ticker.

    Source priority: Zerodha Kite (real-time) -> Upstox (real-time) -> Yahoo Finance (~15m delayed),
    falling back automatically when broker credentials are absent or a daily token has expired.
    Response includes source, is_realtime and an honest freshness_label.
    ?refresh=1 bypasses the cache (with a 15-second per-symbol anti-abuse floor).
    """
    try:
        resolve_market_symbol(symbol_or_filing_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return await fetch_nse_quote(symbol_or_filing_id, refresh=refresh)


@app.get("/api/instruments/search")
async def instruments_search_endpoint(q: str = "", limit: int = 10) -> dict[str, Any]:
    """Instant typeahead search across every NSE + BSE listed company (~6,000).

    Matches company name, NSE symbol, BSE trading symbol, BSE scrip code, ISIN and
    renamed tickers (e.g. ZOMATO -> ETERNAL). Served from the in-memory unified master.
    """
    query = (q or "").strip()[:60]
    limit = max(1, min(int(limit or 10), 25))
    if not instruments.catalog_loaded():
        await instruments.ensure_catalog()
    started = time.perf_counter()
    results = instruments.search_instruments(query, limit, load=False) if query else []
    took_ms = round((time.perf_counter() - started) * 1000.0, 2)
    fuzzy = bool(results) and all(r.get("fuzzy") for r in results)
    exact = False
    if query:
        qu = query.upper().strip()
        for r in results:
            syms = {str(r.get(k) or "").upper() for k in ("symbol", "nse_symbol", "bse_symbol", "bse_code", "isin")}
            if qu in syms or (r.get("matched_alias") and str(r.get("matched_alias")).upper() == qu):
                exact = True
                break
        if not fuzzy and instruments.lookup_instrument(query, load=False) is not None:
            exact = True
    suggestions = []
    if results and not exact:
        for r in results[:3]:
            suggestions.append({
                "symbol": r.get("symbol"),
                "name": r.get("name"),
                "fuzzy": bool(r.get("fuzzy")),
            })
    return {
        "query": query,
        "count": len(results),
        "results": results,
        "fuzzy": fuzzy,
        "exact": exact,
        "suggestions": suggestions,
        "did_you_mean": (suggestions[0]["symbol"] if fuzzy and suggestions else None),
        "took_ms": took_ms,
        "universe": instruments.catalog_stats(),
    }


@app.get("/api/announcements/live/{symbol}")
async def live_announcements_endpoint(symbol: str, limit: int = 5) -> dict[str, Any]:
    """Return the latest official BSE corporate announcements for any NSE/BSE stock."""
    try:
        live_concall_feed.normalize_symbol_or_company_name(symbol)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return await fetch_live_announcements(symbol, limit=max(1, min(int(limit), 10)))


class LiveConcallTranslateRequest(BaseModel):
    target_language: str = "hi-IN"
    excerpt: str | None = None
    pdf_url: str | None = None


@app.get("/api/concall/live/{symbol}")
async def concall_live_fetch_endpoint(symbol: str) -> dict[str, Any]:
    """Fetch the latest live earnings concall transcript for any NSE/BSE stock via BSE India (or Screener.in fallback)."""
    try:
        normalize_concall_symbol(symbol)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return await fetch_live_concall(symbol)


@app.post("/api/concall/live/{symbol}/translate")
async def concall_live_translate_endpoint(
    symbol: str,
    req: LiveConcallTranslateRequest,
    request: Request,
) -> dict[str, Any]:
    """Fetch & translate the latest live NSE/BSE concall transcript into an Indian language with takeaways."""
    try:
        normalize_concall_symbol(symbol)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if req.target_language not in SUPPORTED_LANGUAGES:
        raise HTTPException(status_code=400, detail=f"Unsupported target_language: {req.target_language}")
    client = _get_sarvam_client()
    if client.is_configured:
        _reserve_live_call(request)
    try:
        return await translate_live_concall(
            symbol,
            target_language=req.target_language,
            client=client,
            provided_excerpt=req.excerpt,
            provided_pdf_url=req.pdf_url,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail="Live concall translation is temporarily unavailable. Please try again in a moment.",
        ) from exc
