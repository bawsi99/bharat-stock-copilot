"""v11.12: audio brief scripts stay in the target language's native script (no Hindi -> English flip)."""

from __future__ import annotations

import asyncio
import base64
import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import backend.main as main_mod
from backend.demo_cache import DemoCache
from backend.rag import AskResponse
from backend.sarvam_client import SUPPORTED_LANGUAGES, SarvamClient, TTSResult
from backend.speech_localize import (
    SPEECH_SCRIPT_VERSION,
    has_latin_words,
    latin_words,
    localize_speech_text,
    prepare_speech_text,
)

ROOT = Path(__file__).resolve().parent.parent
client = TestClient(main_mod.app)

AIRTEL_HI_BEFORE = (
    "Q2 FY27 में भारती एयरटेल की कुल आय 16.7% YoY और 4.0% QoQ बढ़कर Rs 60,878 करोड़ हो गई। "
    "EBITDA Rs 35,240 करोड़ रहा, जो 17.8% YoY बढ़ा, और EBITDA मार्जिन 57.9% पर बना रहा। "
    "Net income (before exceptional items) Rs 9,015 करोड़ रही, जो Q2'26 के Rs 6,792 करोड़ के मुकाबले 32.7% YoY बढ़ी। "
    "मुख्य विकास चालकों में India business के लिए Rs 42,308 करोड़ की आय शामिल है, जो 9.4% YoY और 2.7% QoQ बढ़ी, "
    "और पोस्टपेड खंड में 1.2 Mn का रिकॉर्ड नेट एडिशन। एक प्रमुख वित्तीय जोखिम के रूप में, कंपनी का "
    "Consolidated Net debt-to-EBITDA अनुपात (annualised) 1.63 से सुधरकर 1.18 हो गया, और "
    "Consolidated Net Debt (excluding lease obligations) to EBITDAaL अनुपात (annualised) 0.70 है।"
)


async def _fake_translit(span: str, lang: str) -> str:
    parts = [p.strip() for p in span.split("|")]
    return " | ".join("शब्द" if lang in {"hi-IN", "mr-IN"} else "சொல்" for _ in parts)


def test_airtel_hindi_script_before_fix_had_latin_runs() -> None:
    words = latin_words(AIRTEL_HI_BEFORE)
    assert "YoY" in words and "exceptional" in words and "obligations" in words


def test_airtel_hindi_script_is_fully_devanagari_after_localization() -> None:
    out = asyncio.run(localize_speech_text(AIRTEL_HI_BEFORE, "hi-IN", _fake_translit))
    assert not has_latin_words(out), out
    assert "साल-दर-साल" in out and "तिमाही-दर-तिमाही" in out
    assert "एबिटा" in out
    assert "60,878 करोड़ रुपये" in out
    assert "excluding" not in out.lower() and "annualised" not in out.lower()
    for fig in ["16.7%", "4.0%", "35,240", "57.9%", "9,015", "6,792", "32.7%", "42,308", "1.2", "1.63", "1.18", "0.70"]:
        assert fig in out, fig
    assert out.index("1.63") < out.index("1.18")


@pytest.mark.parametrize("lang", [c for c in SUPPORTED_LANGUAGES if c != "en-IN"])
def test_offline_fallback_removes_all_latin_for_every_indian_language(lang: str) -> None:
    text = "Reliance Q2 FY27 EBITDA ₹62,409 crore, PAT up 33.8% Y-o-Y; O2C and RRVL 1H FY27, 60 bps. Wipro."
    out = asyncio.run(localize_speech_text(text, lang, None))
    assert not has_latin_words(out), (lang, out)
    assert "62,409" in out and "33.8%" in out


def test_transliteration_failure_still_yields_native_script() -> None:
    async def _boom(span: str, lang: str) -> str:
        raise RuntimeError("transliterate unavailable")

    out = asyncio.run(localize_speech_text("Wipro revenue QoQ flat, IT services.", "ta-IN", _boom))
    assert not has_latin_words(out), out


def test_english_briefs_are_left_unchanged() -> None:
    text = "Bharti Airtel reported consolidated revenues of Rs 60,878 crore, up 16.7% YoY."
    assert asyncio.run(localize_speech_text(text, "en-IN", _fake_translit)) == text


def test_native_script_citation_tags_and_backticks_are_stripped() -> None:
    out = prepare_speech_text("ఆదాయం రూ 60,878 కోట్లకు చేరుకుంది [పేజీ 1]. प्रति शेयर `19.32 [Page 2]", "te-IN")
    assert "పేజీ" not in out and "Page" not in out and "`" not in out
    assert "19.32" in out


def test_seed_hindi_audio_brief_is_native_script_and_versioned() -> None:
    data = json.loads((ROOT / "data" / "demo_cache.json").read_text(encoding="utf-8"))
    briefs = [e for e in data["entries"] if e["endpoint"] == "audio-brief" and e["language_code"] != "en-IN"]
    assert briefs
    for e in briefs:
        resp = e["response"]
        assert resp.get("speech_script_version") == SPEECH_SCRIPT_VERSION
        assert not has_latin_words(resp.get("spoken_text") or ""), resp.get("spoken_text")
        assert len(resp.get("audio_base64") or "") > 1000


def test_stale_mixed_runtime_cache_is_not_served(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    runtime = tmp_path / "runtime.json"
    runtime.write_text(json.dumps({"version": 1, "entries": [{
        "endpoint": "audio-brief",
        "filing_ids": ["bharti_airtel_q2_fy27"],
        "question": "",
        "language_code": "hi-IN",
        "source": "runtime",
        "response": {
            "filing_id": "bharti_airtel_q2_fy27",
            "language_code": "hi-IN",
            "brief": {"answer": AIRTEL_HI_BEFORE, "model": "sarvam-105b"},
            "audio_base64": base64.b64encode(b"stale").decode(),
            "spoken_text": AIRTEL_HI_BEFORE,
        },
    }]}, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(main_mod, "demo_cache", DemoCache(runtime_path=runtime))
    monkeypatch.setenv("SARVAM_API_KEY", "")
    res = client.post("/api/audio-brief", json={"filing_id": "bharti_airtel_q2_fy27", "language_code": "hi-IN"})
    assert res.status_code == 200
    body = res.json()
    assert body.get("audio_base64") != base64.b64encode(b"stale").decode()
    assert body.get("cached") is not True


def test_audio_brief_sends_native_script_text_and_language_to_bulbul(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(main_mod, "demo_cache", DemoCache(runtime_path=tmp_path / "rt.json"))
    sarvam = SarvamClient(api_key="test-key")
    seen: list[tuple[str, str]] = []

    async def _fake_answer(*args, **kwargs):
        return AskResponse(
            filing_id="bharti_airtel_q2_fy27",
            question="brief",
            language_code="hi-IN",
            answer=AIRTEL_HI_BEFORE,
            spoken_summary="",
        )

    async def _fake_tts(text: str, *, language_code: str = "hi-IN", speaker=None, pace: float = 1.0):
        seen.append((text, language_code))
        return TTSResult(
            audio_base64=base64.b64encode(b"RIFF").decode(), mime_type="audio/wav", model="bulbul:v3", latency_ms=1.0
        )

    async def _idx(fid):
        return object()

    monkeypatch.setattr(main_mod, "answer_question", _fake_answer)
    monkeypatch.setattr(main_mod, "_reserve_live_call", lambda request: None)
    monkeypatch.setattr(main_mod, "_get_index", _idx)
    monkeypatch.setattr(main_mod, "_get_sarvam_client", lambda: sarvam)
    monkeypatch.setattr(sarvam, "text_to_speech", _fake_tts)
    monkeypatch.setattr(sarvam, "transliterate_text", _fake_translit)

    res = client.post("/api/audio-brief", json={"filing_id": "bharti_airtel_q2_fy27", "language_code": "hi-IN"})
    assert res.status_code == 200, res.text
    assert seen, "TTS was not called"
    text, lang = seen[0]
    assert lang == "hi-IN"
    assert not has_latin_words(text), text
    body = res.json()
    assert body["speech_script_version"] == SPEECH_SCRIPT_VERSION
    assert not has_latin_words(body["spoken_text"])


def test_tts_client_uses_requested_language_for_each_call(monkeypatch: pytest.MonkeyPatch) -> None:
    sarvam = SarvamClient(api_key="test-key")
    calls = []

    class _Resp:
        def raise_for_status(self):
            return None

        def json(self):
            return {"audios": ["UklGRg=="]}

    class _Http:
        async def post(self, url, **kwargs):
            calls.append(kwargs["json"])
            return _Resp()

    monkeypatch.setattr(sarvam, "_get_http_client", lambda: _Http())
    for lang in SUPPORTED_LANGUAGES:
        asyncio.run(sarvam.text_to_speech("एबिटा", language_code=lang))
    assert [c["target_language_code"] for c in calls] == list(SUPPORTED_LANGUAGES)
    assert len({c["speaker"] for c in calls}) == 1
