"""Focused tests for Gap 6: localized 429 rate-limit messages across all 11 UI languages."""
from __future__ import annotations

from fastapi.testclient import TestClient

from backend.main import (
    RATE_LIMIT_MESSAGES,
    VOICE_AGENT_RATE_LIMIT_MESSAGES,
    app,
    rate_limit_message_for_language,
)
from backend.rate_limit import live_limiter, voice_agent_limiter

ALL_11_LANGS = [
    "en-IN", "hi-IN", "ta-IN", "te-IN", "kn-IN",
    "mr-IN", "bn-IN", "gu-IN", "ml-IN", "pa-IN", "od-IN",
]


def test_rate_limit_messages_cover_all_11_languages_and_keep_limits_unchanged() -> None:
    assert set(ALL_11_LANGS).issubset(set(RATE_LIMIT_MESSAGES.keys()))
    assert set(ALL_11_LANGS).issubset(set(VOICE_AGENT_RATE_LIMIT_MESSAGES.keys()))
    for lang in ALL_11_LANGS:
        msg = rate_limit_message_for_language(lang)
        va_msg = rate_limit_message_for_language(lang, voice_agent=True)
        assert msg.strip()
        assert va_msg.strip()
        if lang != "en-IN":
            assert any(ord(ch) > 127 for ch in msg), f"{lang} live message must be localized"
            assert any(ord(ch) > 127 for ch in va_msg), f"{lang} voice message must be localized"
    # Verify default limits were NOT changed
    assert live_limiter.global_daily_limit == 250
    assert live_limiter.ip_hourly_limit == 20
    assert live_limiter.ip_daily_limit == 30
    assert voice_agent_limiter.global_daily_limit == 25
    assert voice_agent_limiter.ip_hourly_limit == 5


def test_429_handler_returns_localized_message_for_hindi_and_tamil(monkeypatch) -> None:
    monkeypatch.setattr(
        live_limiter,
        "check_and_consume",
        lambda ip, cost=1: (False, "ip_hourly_limit", 120),
    )
    # Force live path on /api/translate (which always calls _reserve_live_call)
    from backend import main as main_mod

    class _ConfiguredClient:
        is_configured = True

    monkeypatch.setattr(main_mod, "_get_sarvam_client", lambda: _ConfiguredClient())
    client = TestClient(app)

    r_hi = client.post(
        "/api/translate",
        json={"text": "Hello", "source_language_code": "en-IN", "target_language_code": "hi-IN"},
    )
    assert r_hi.status_code == 429
    body_hi = r_hi.json()
    assert body_hi["error"] == "rate_limited"
    assert body_hi["language_code"] == "hi-IN"
    assert body_hi["cached_samples_available"] is True
    assert "सैंपल" in body_hi["detail"]

    r_ta = client.post(
        "/api/translate",
        json={"text": "Hello", "source_language_code": "en-IN", "target_language_code": "ta-IN"},
    )
    assert r_ta.status_code == 429
    body_ta = r_ta.json()
    assert body_ta["language_code"] == "ta-IN"
    assert "மாதிரி" in body_ta["detail"]
