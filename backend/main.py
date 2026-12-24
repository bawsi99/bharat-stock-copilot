"""FastAPI server for Bharat Stock Co-Pilot."""

from __future__ import annotations

import shutil
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from backend.ingest import (
    ROOT_DIR,
    SAMPLE_FILINGS_DIR,
    ingest_pdf,
    list_available_filings,
)
from backend.rag import FilingIndex, answer_question
from backend.sarvam_client import SUPPORTED_LANGUAGES, SarvamClient

app = FastAPI(
    title="Bharat Stock Co-Pilot",
    description="Vernacular Indian Equities & Concall AI powered by Sarvam Vision, Sarvam 105B, Saaras v4, and Bulbul.",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

_INDEX_CACHE: dict[str, FilingIndex] = {}
FRONTEND_INDEX = ROOT_DIR / "frontend" / "index.html"


class AskRequest(BaseModel):
    filing_id: str = Field(..., description="Filing identifier (stem of PDF in data/sample_filings/)")
    question: str = Field(..., min_length=2)
    language_code: str = Field(default="en-IN")
    top_k: int = Field(default=4, ge=1, le=8)


class AudioBriefRequest(BaseModel):
    filing_id: str
    language_code: str = Field(default="hi-IN")


async def _get_index(filing_id: str, use_vision: bool = True) -> FilingIndex:
    if filing_id in _INDEX_CACHE:
        return _INDEX_CACHE[filing_id]
    pdf_path = SAMPLE_FILINGS_DIR / f"{filing_id}.pdf"
    if not pdf_path.exists():
        raise HTTPException(status_code=404, detail=f"Filing '{filing_id}' not found.")
    parsed = await ingest_pdf(pdf_path, filing_id=filing_id, use_vision=use_vision)
    idx = FilingIndex(parsed)
    _INDEX_CACHE[filing_id] = idx
    return idx


@app.get("/")
async def serve_ui() -> FileResponse:
    if not FRONTEND_INDEX.exists():
        raise HTTPException(status_code=404, detail="Frontend UI not found.")
    return FileResponse(FRONTEND_INDEX)


@app.get("/health")
async def health() -> dict[str, Any]:
    client = SarvamClient()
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
    return {"filings": list_available_filings()}


@app.post("/api/ingest")
async def upload_and_ingest(
    file: UploadFile = File(...),
    use_vision: bool = Form(default=True),
) -> dict[str, Any]:
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are supported.")
    SAMPLE_FILINGS_DIR.mkdir(parents=True, exist_ok=True)
    safe_stem = "".join(c if c.isalnum() or c in "_-" else "_" for c in Path(file.filename).stem).lower()
    dest = SAMPLE_FILINGS_DIR / f"{safe_stem}.pdf"
    with dest.open("wb") as out:
        shutil.copyfileobj(file.file, out)
    parsed = await ingest_pdf(dest, filing_id=safe_stem, use_vision=use_vision, force_refresh=True)
    _INDEX_CACHE[safe_stem] = FilingIndex(parsed)
    return {
        "filing_id": parsed.filing_id,
        "title": parsed.title,
        "num_pages": parsed.num_pages,
        "num_chunks": len(parsed.chunks),
        "parser": parsed.parser,
    }


@app.post("/api/ask")
async def ask(req: AskRequest) -> dict[str, Any]:
    idx = await _get_index(req.filing_id)
    res = await answer_question(
        idx,
        req.question,
        language_code=req.language_code,
        top_k=req.top_k,
    )
    return asdict(res)


@app.post("/api/voice-ask")
async def voice_ask(
    audio: UploadFile = File(...),
    filing_id: str = Form(...),
    language_code: str = Form(default="hi-IN"),
) -> dict[str, Any]:
    t0 = time.perf_counter()
    client = SarvamClient()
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


@app.post("/api/audio-brief")
async def audio_brief(req: AudioBriefRequest) -> dict[str, Any]:
    """Generate a 60-second vernacular Earnings Audio Brief (highlights + red flags)."""
    idx = await _get_index(req.filing_id)
    prompt = (
        "Give a crisp 60-second investor earnings brief covering: "
        "(1) headline revenue, profit, and margin with YoY changes, "
        "(2) one key growth driver, and (3) one key risk or watch-out, with exact page citations."
    )
    qa = await answer_question(idx, prompt, language_code=req.language_code, top_k=5)
    client = SarvamClient()
    audio_b64 = ""
    tts_ms = 0.0
    if client.is_configured:
        tts = await client.text_to_speech(qa.spoken_summary, language_code=req.language_code)
        audio_b64 = tts.audio_base64
        tts_ms = tts.latency_ms
    return {
        "filing_id": req.filing_id,
        "language_code": req.language_code,
        "brief": asdict(qa),
        "audio_base64": audio_b64,
        "audio_mime_type": "audio/wav",
        "tts_latency_ms": tts_ms,
    }
