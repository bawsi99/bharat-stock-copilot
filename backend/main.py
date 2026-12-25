"""FastAPI server for Bharat Stock Co-Pilot."""

from __future__ import annotations

import asyncio
import re
import os
import shutil
import subprocess
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.ingest import (
    ROOT_DIR,
    SAMPLE_FILINGS_DIR,
    ingest_pdf,
    list_available_filings,
)
from backend.rag import (
    FilingIndex,
    answer_question,
    compare_filings,
    display_company_name,
    scan_red_flags,
)
from backend.sarvam_client import SUPPORTED_LANGUAGES, SarvamClient

app = FastAPI(
    title="Bharat Stock Co-Pilot",
    description="Vernacular Indian Equities & Concall AI powered by Sarvam Vision, Sarvam 105B, Saaras v4, and Bulbul.",
    version="0.2.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

_INDEX_CACHE: dict[str, FilingIndex] = {}
_SARVAM_CLIENTS: dict[str, SarvamClient] = {}
FRONTEND_DIR = ROOT_DIR / "frontend"
FRONTEND_INDEX = FRONTEND_DIR / "index.html"

if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")
PAGE_IMAGES_DIR = ROOT_DIR / "data" / "page_images"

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
            {"label": "Net Interest Income", "value": "₹346.2B", "delta": "+9.7% YoY", "tone": "positive", "page": 4},
            {"label": "Standalone PAT", "value": "₹195.1B", "delta": "+4.7% YoY", "tone": "positive", "page": 4},
            {"label": "Net Interest Margin", "value": "3.16%", "delta": "3.32% on IEA", "tone": "neutral", "page": 3},
            {"label": "Gross NPA / CAR", "value": "1.11%", "delta": "CAR 18.9%", "tone": "positive", "page": 3},
            {"label": "Deposits / Advances", "value": "₹33,274B", "delta": "Adv ₹31,956B", "tone": "neutral", "page": 5},
        ],
    },
}


class AskRequest(BaseModel):
    filing_id: str = Field(..., description="Filing identifier (stem of PDF in data/sample_filings/)")
    question: str = Field(..., min_length=2)
    language_code: str = Field(default="en-IN")
    top_k: int = Field(default=4, ge=1, le=8)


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


async def _get_index(filing_id: str, use_vision: bool = True) -> FilingIndex:
    if filing_id in _INDEX_CACHE:
        return _INDEX_CACHE[filing_id]
    pdf_path = SAMPLE_FILINGS_DIR / f"{filing_id}.pdf"
    if not pdf_path.exists():
        raise HTTPException(status_code=404, detail=f"Filing '{filing_id}' not found.")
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


@app.get("/")
async def serve_ui() -> FileResponse:
    if not FRONTEND_INDEX.exists():
        raise HTTPException(status_code=404, detail="Frontend UI not found.")
    return FileResponse(FRONTEND_INDEX)


@app.get("/health")
async def health() -> dict[str, Any]:
    client = _get_sarvam_client()
    return {
        "status": "ok",
        "sarvam_api_configured": client.is_configured,
        "models": {
            "vision": "sarvam-vision (/doc-ai/v1/job/parse)",
            "llm": client.chat_model,
            "stt": client.stt_model,
            "tts": client.tts_model,
        },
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


@app.get("/api/filings/{filing_id}/page/{page_num}")
async def get_filing_page(filing_id: str, page_num: int) -> dict[str, Any]:
    idx = await _get_index(filing_id)
    if page_num < 1 or page_num > idx.filing.num_pages:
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
    if page_num < 1 or page_num > idx.filing.num_pages:
        raise HTTPException(
            status_code=404,
            detail=f"Page {page_num} out of range (1..{idx.filing.num_pages}) for '{filing_id}'.",
        )
    pdf_path = SAMPLE_FILINGS_DIR / f"{filing_id}.pdf"
    if not pdf_path.exists():
        raise HTTPException(status_code=404, detail=f"PDF source for '{filing_id}' not found.")
    out_png = PAGE_IMAGES_DIR / f"{filing_id}_p{page_num}.png"
    try:
        rendered = await asyncio.to_thread(_render_pdf_page_png, pdf_path, page_num, out_png)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to render page image: {exc}") from exc
    return FileResponse(rendered, media_type="image/png")


async def _handle_pdf_upload(file: UploadFile, use_vision: bool = True) -> dict[str, Any]:
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are supported.")
    SAMPLE_FILINGS_DIR.mkdir(parents=True, exist_ok=True)
    safe_stem = "".join(c if c.isalnum() or c in "_-" else "_" for c in Path(file.filename).stem).lower().strip("_-")
    if not safe_stem:
        safe_stem = f"filing_{int(time.time())}"
    dest = SAMPLE_FILINGS_DIR / f"{safe_stem}.pdf"
    with dest.open("wb") as out:
        shutil.copyfileobj(file.file, out)
    parsed = await ingest_pdf(
        dest,
        filing_id=safe_stem,
        use_vision=use_vision,
        client=_get_sarvam_client(),
        force_refresh=True,
    )
    _INDEX_CACHE[safe_stem] = FilingIndex(parsed)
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
    file: UploadFile = File(...),
    use_vision: bool = Form(default=True),
) -> dict[str, Any]:
    return await _handle_pdf_upload(file, use_vision=use_vision)


@app.post("/api/ingest")
async def upload_and_ingest(
    file: UploadFile = File(...),
    use_vision: bool = Form(default=True),
) -> dict[str, Any]:
    return await _handle_pdf_upload(file, use_vision=use_vision)


@app.post("/api/ask")
async def ask(req: AskRequest) -> dict[str, Any]:
    idx = await _get_index(req.filing_id)
    res = await answer_question(
        idx,
        req.question,
        language_code=req.language_code,
        top_k=req.top_k,
        client=_get_sarvam_client(),
    )
    return asdict(res)


@app.post("/api/compare")
async def compare(req: CompareRequest) -> dict[str, Any]:
    unique_ids = list(dict.fromkeys(req.filing_ids))
    if len(unique_ids) < 2:
        raise HTTPException(status_code=400, detail="Please select at least 2 distinct filings to compare.")
    indices: dict[str, FilingIndex] = {}
    for fid in unique_ids:
        indices[fid] = await _get_index(fid)
    res = await compare_filings(
        indices,
        unique_ids,
        req.question,
        language_code=req.language_code,
        client=_get_sarvam_client(),
    )
    return asdict(res)


@app.post("/api/red-flags")
async def red_flags(req: RedFlagsRequest) -> dict[str, Any]:
    idx = await _get_index(req.filing_id)
    res = await scan_red_flags(
        idx,
        language_code=req.language_code,
        client=_get_sarvam_client(),
    )
    return asdict(res)


@app.post("/api/voice-ask")
async def voice_ask(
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
    stt = await client.speech_to_text(
        audio_bytes,
        filename=audio.filename or "query.wav",
        content_type=audio.content_type or "audio/wav",
        language_code=language_code,
        mode="codemix",
    )
    idx = await _get_index(filing_id)
    qa = await answer_question(
        idx,
        stt.transcript,
        language_code=language_code,
        client=client,
    )
    tts = await client.text_to_speech(qa.spoken_summary, language_code=language_code)
    total_ms = round((time.perf_counter() - t0) * 1000, 1)

    return {
        "transcript": stt.transcript,
        "detected_language": stt.language_code,
        "qa": asdict(qa),
        "audio_base64": tts.audio_base64,
        "audio_mime_type": tts.mime_type,
        "latency_breakdown_ms": {
            "stt_ms": stt.latency_ms,
            "rag_llm_ms": qa.latency_ms,
            "tts_ms": tts.latency_ms,
            "total_ms": total_ms,
        },
    }


_BRIEF_MAX_CHARS = 820  # ~60 s of Bulbul speech across English and Indian languages
_NO_GUIDANCE_RE = re.compile(
    r"(no|not|n't)\b[^.]{0,80}\b(outlook|guidance)|कोई[^.।]{0,80}(आउटलुक|गाइडेंस|outlook|guidance)",
    re.IGNORECASE,
)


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
async def audio_brief(req: AudioBriefRequest) -> dict[str, Any]:
    """Generate a 60-second vernacular Earnings Audio Brief (highlights + red flags)."""
    idx = await _get_index(req.filing_id)
    prompt = (
        "Give an investor earnings brief of about 110-130 words (about 60 seconds when read aloud) covering: "
        "(1) headline revenue, profit, and margin with YoY changes, "
        "(2) one or two key growth drivers, and (3) one or two key financial risks or watch-outs "
        "(such as margin pressure, asset quality, provisions, debt, or attrition), "
        "plus management outlook or guidance only if it is explicitly disclosed. "
        "Do not list generic macro or geopolitical risk-factor disclosures. "
        "Cite pages inline right after each figure, e.g. [Page 4]. "
        "Write it as flowing prose for listening, not bullet points."
    )
    client = _get_sarvam_client()
    qa = await answer_question(idx, prompt, language_code=req.language_code, top_k=5, client=client)
    # Voice the full cited brief (minus citation tags / markdown) so the brief is a
    # substantive ~1-minute listen rather than the <=35-word voice summary used for Q&A.
    qa.answer = _trim_brief_answer(qa.answer)
    spoken_text = _brief_speech_text(qa.answer) or qa.spoken_summary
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
    }
