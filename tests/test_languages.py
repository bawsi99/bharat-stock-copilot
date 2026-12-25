"""Verify Bhav exposes and accepts all 10 supported Indian languages."""

from __future__ import annotations

import asyncio
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.rag import FilingIndex, _build_grounding_messages
from backend.sarvam_client import SUPPORTED_LANGUAGES, SarvamClient

client = TestClient(app)
ROOT = Path(__file__).resolve().parents[1]

EXPECTED_LANGUAGES = {
    "en-IN": "English (India)",
    "hi-IN": "Hindi / Hinglish",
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


@pytest.fixture(autouse=True)
def _offline_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SARVAM_API_KEY", "")


def test_supported_languages_lists_all_ten_with_speakers() -> None:
    assert list(SUPPORTED_LANGUAGES) == list(EXPECTED_LANGUAGES)
    for code, label in EXPECTED_LANGUAGES.items():
        assert SUPPORTED_LANGUAGES[code]["label"] == label
        assert SUPPORTED_LANGUAGES[code]["speaker"]


def test_health_exposes_all_ten_languages() -> None:
    res = client.get("/health")
    assert res.status_code == 200
    langs = res.json()["languages"]
    assert set(langs) == set(EXPECTED_LANGUAGES)
    assert len(langs) == 11


def test_frontend_language_selector_lists_all_ten() -> None:
    html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    select = re.search(r'<select id="langSelect".*?</select>', html, re.S)
    assert select, "language selector missing"
    options = re.findall(r'<option value="([^"]+)"', select.group(0))
    assert options == list(EXPECTED_LANGUAGES)

    js = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    short = re.search(r"const LANG_SHORT = \{(.*?)\};", js, re.S)
    assert short
    for code in EXPECTED_LANGUAGES:
        assert f'"{code}"' in short.group(1)


@pytest.mark.parametrize("language_code", list(EXPECTED_LANGUAGES))
def test_ask_accepts_every_language(language_code: str) -> None:
    res = client.post(
        "/api/ask",
        json={
            "filing_id": "wipro_q2_fy27",
            "question": "What was Wipro's gross revenue and operating margin in Q2 FY27?",
            "language_code": language_code,
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert data["language_code"] == language_code
    assert data["grounding"]["hallucination_free"] is True


@pytest.mark.parametrize("language_code", list(EXPECTED_LANGUAGES))
def test_grounding_prompt_uses_target_language_label(language_code: str) -> None:
    messages = _build_grounding_messages("What was PAT?", [], language_code, company_name="Wipro")
    assert f"Respond in {EXPECTED_LANGUAGES[language_code]}" in messages[0]["content"]


class _FakeResponse:
    def __init__(self, payload: dict) -> None:
        self._payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return self._payload


class _RecordingHttp:
    def __init__(self, payload: dict) -> None:
        self.payload = payload
        self.calls: list[dict] = []

    async def post(self, url: str, **kwargs):
        self.calls.append({"url": url, **kwargs})
        return _FakeResponse(self.payload)


@pytest.mark.parametrize("language_code", list(EXPECTED_LANGUAGES))
def test_tts_helper_sends_language_and_speaker(monkeypatch: pytest.MonkeyPatch, language_code: str) -> None:
    sarvam = SarvamClient(api_key="test-key")
    http = _RecordingHttp({"audios": ["UklGRg=="]})
    monkeypatch.setattr(sarvam, "_get_http_client", lambda: http)

    result = asyncio.run(sarvam.text_to_speech("Net profit was 100 crore.", language_code=language_code))

    assert result.audio_base64 == "UklGRg=="
    call = http.calls[0]
    assert call["url"].endswith("/text-to-speech")
    assert call["json"]["target_language_code"] == language_code
    assert call["json"]["speaker"] == SUPPORTED_LANGUAGES[language_code]["speaker"]


@pytest.mark.parametrize("language_code", list(EXPECTED_LANGUAGES))
def test_stt_helper_forwards_language(monkeypatch: pytest.MonkeyPatch, language_code: str) -> None:
    sarvam = SarvamClient(api_key="test-key")
    http = _RecordingHttp({"transcript": "sample", "language_code": language_code})
    monkeypatch.setattr(sarvam, "_get_http_client", lambda: http)

    result = asyncio.run(sarvam.speech_to_text(b"RIFF", language_code=language_code))

    assert result.language_code == language_code
    call = http.calls[0]
    assert call["url"].endswith("/speech-to-text")
    assert call["data"]["language_code"] == language_code
