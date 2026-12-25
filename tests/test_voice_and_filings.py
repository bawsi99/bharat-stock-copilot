"""Regression tests for /api/transcribe, spoken /api/ask, and the 5 bundled Nifty 50 filings."""

from __future__ import annotations

import io
import math
import shutil
import struct
import subprocess
import tempfile
import wave
from pathlib import Path

from fastapi.testclient import TestClient

from backend import main as main_mod
from backend.demo_cache import DemoCache
from backend.ingest import CACHE_DIR, SAMPLE_FILINGS_DIR
from backend.rate_limit import LiveCallLimiter
from backend.sarvam_client import STTResult, TTSResult

EXPECTED_FILINGS = {
    "reliance_q2_fy27",
    "hdfc_bank_q2_fy27",
    "icici_bank_q2_fy27",
    "bharti_airtel_q2_fy27",
    "wipro_q2_fy27",
}


def _make_wav_bytes(duration_s: float = 0.25, rate: int = 16000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        n = int(rate * duration_s)
        frames = b"".join(
            struct.pack("<h", int(6000 * math.sin(2 * math.pi * 440.0 * i / rate)))
            for i in range(n)
        )
        wf.writeframes(frames)
    return buf.getvalue()


class _FakeVoiceClient:
    is_configured = True
    stt_model = "saaras:v4"
    chat_model = "sarvam-105b"
    tts_model = "bulbul"

    def __init__(self) -> None:
        self.last_stt_kwargs: dict = {}

    async def speech_to_text(
        self,
        audio_bytes: bytes,
        *,
        filename: str = "query.wav",
        content_type: str = "audio/wav",
        language_code: str = "unknown",
        mode: str = "codemix",
    ) -> STTResult:
        self.last_stt_kwargs = {
            "is_wav": audio_bytes[:4] == b"RIFF" and audio_bytes[8:12] == b"WAVE",
            "filename": filename,
            "content_type": content_type,
            "language_code": language_code,
            "mode": mode,
            "size": len(audio_bytes),
        }
        return STTResult(
            transcript="ICICI Bank ka Q2 FY27 PAT kitna tha?",
            language_code="hi-IN",
            latency_ms=312.5,
            raw={"transcript": "ICICI Bank ka Q2 FY27 PAT kitna tha?", "language_code": "hi-IN"},
        )

    async def text_to_speech(
        self,
        text: str,
        *,
        language_code: str = "hi-IN",
        speaker: str | None = None,
        pace: float = 1.0,
    ) -> TTSResult:
        return TTSResult(
            audio_base64="UklGRiQAAABXQVZFZm10IBAAAAABAAEARKwAAIhYAQACABAAZGF0YQAAAAA=",
            mime_type="audio/wav",
            model="bulbul",
            latency_ms=420.0,
        )


def test_five_bundled_filings_listed_with_kpis_and_vision_cache() -> None:
    client = TestClient(main_mod.app)
    resp = client.get("/api/filings")
    assert resp.status_code == 200
    filings = resp.json()["filings"]
    by_id = {f["filing_id"]: f for f in filings}

    for fid in EXPECTED_FILINGS:
        assert fid in by_id, f"Missing bundled filing: {fid}"
        entry = by_id[fid]
        assert entry["indexed"] is True
        assert entry["company"]
        assert entry["ticker"]
        assert len(entry["kpis"]) >= 4
        assert (SAMPLE_FILINGS_DIR / f"{fid}.pdf").exists()
        assert (CACHE_DIR / f"{fid}_vision.json").exists()


def test_new_filings_page_endpoints_and_demo_cache() -> None:
    client = TestClient(main_mod.app)
    for fid in ["icici_bank_q2_fy27", "bharti_airtel_q2_fy27"]:
        page_resp = client.get(f"/api/filings/{fid}/page/1")
        assert page_resp.status_code == 200
        body = page_resp.json()
        assert body["page"] == 1
        assert len(body["text"]) > 100

        img_resp = client.get(f"/api/filings/{fid}/page/1/image")
        assert img_resp.status_code == 200
        assert img_resp.headers["content-type"] == "image/png"

    dc = DemoCache()
    assert (
        dc.get(
            "ask",
            "icici_bank_q2_fy27",
            "What were ICICI Bank's Net Interest Income, Profit After Tax, and Core Operating Profit in Q2 FY27?",
            "en-IN",
        )
        is not None
    )
    assert (
        dc.get(
            "ask",
            "bharti_airtel_q2_fy27",
            "What were Bharti Airtel's consolidated revenue, EBITDA, and EBITDA margin in Q2 FY27?",
            "en-IN",
        )
        is not None
    )


def test_transcribe_wav_and_webm_conversion(monkeypatch) -> None:
    fake = _FakeVoiceClient()
    monkeypatch.setattr(main_mod, "_get_sarvam_client", lambda: fake)
    monkeypatch.setattr(main_mod, "live_limiter", LiveCallLimiter())
    client = TestClient(main_mod.app)

    wav = _make_wav_bytes()
    resp = client.post(
        "/api/transcribe",
        files={"audio": ("query.wav", wav, "audio/wav")},
        data={"language_code": "unknown", "mode": "codemix"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["transcript"] == "ICICI Bank ka Q2 FY27 PAT kitna tha?"
    assert data["detected_language"] == "hi-IN"
    assert data["language_code"] == "hi-IN"
    assert fake.last_stt_kwargs["is_wav"] is True

    # If ffmpeg is installed, verify WebM upload is converted to WAV before STT
    ffmpeg_bin = shutil.which("ffmpeg")
    if ffmpeg_bin:
        with tempfile.TemporaryDirectory() as td:
            in_wav = Path(td) / "in.wav"
            out_webm = Path(td) / "in.webm"
            in_wav.write_bytes(wav)
            subprocess.run(
                [ffmpeg_bin, "-y", "-i", str(in_wav), "-c:a", "libopus", str(out_webm)],
                check=True,
                capture_output=True,
            )
            webm_bytes = out_webm.read_bytes()
            resp2 = client.post(
                "/api/transcribe",
                files={"audio": ("query.webm", webm_bytes, "audio/webm")},
                data={"language_code": "hi-IN"},
            )
            assert resp2.status_code == 200
            assert fake.last_stt_kwargs["is_wav"] is True
            assert fake.last_stt_kwargs["content_type"] == "audio/wav"


def test_transcribe_validation_and_rate_limit(monkeypatch) -> None:
    fake = _FakeVoiceClient()
    monkeypatch.setattr(main_mod, "_get_sarvam_client", lambda: fake)
    monkeypatch.setenv("LIVE_IP_HOURLY_LIMIT", "1")
    monkeypatch.setenv("LIVE_IP_DAILY_LIMIT", "1")
    monkeypatch.setattr(main_mod, "live_limiter", LiveCallLimiter())
    client = TestClient(main_mod.app)

    # Empty audio -> 400
    empty_resp = client.post(
        "/api/transcribe",
        files={"audio": ("empty.wav", b"", "audio/wav")},
    )
    assert empty_resp.status_code == 400

    # First valid call succeeds, second hits rate limit -> 429
    wav = _make_wav_bytes()
    r1 = client.post("/api/transcribe", files={"audio": ("q.wav", wav, "audio/wav")})
    assert r1.status_code == 200
    r2 = client.post("/api/transcribe", files={"audio": ("q.wav", wav, "audio/wav")})
    assert r2.status_code == 429


def test_ask_with_speak_true_attaches_bulbul_audio(monkeypatch) -> None:
    fake = _FakeVoiceClient()
    monkeypatch.setattr(main_mod, "_get_sarvam_client", lambda: fake)
    monkeypatch.setattr(main_mod, "live_limiter", LiveCallLimiter())
    client = TestClient(main_mod.app)

    resp = client.post(
        "/api/ask",
        json={
            "filing_id": "icici_bank_q2_fy27",
            "question": "What were ICICI Bank's Net Interest Income, Profit After Tax, and Core Operating Profit in Q2 FY27?",
            "language_code": "en-IN",
            "speak": True,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["audio_base64"]
    assert body["audio_mime_type"] == "audio/wav"
    assert body["tts_latency_ms"] > 0
