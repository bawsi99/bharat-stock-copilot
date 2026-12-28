"""Tests for the zero-credit demo cache, live-call rate limiter, and /health."""

from __future__ import annotations

from dataclasses import asdict

import pytest
from fastapi.testclient import TestClient

import backend.main as main
from backend.demo_cache import DemoCache, make_key
from backend.rag import AskResponse
from backend.rate_limit import client_ip, live_limiter

client = TestClient(main.app)

HERO_Q = "Q2 FY27 mein HDFC Bank ka standalone Net Interest Income aur PAT kitna tha?"


class _Headers(dict):
    def get(self, key, default=None):  # case-insensitive like Starlette headers
        return super().get(key.lower(), default)


@pytest.fixture(autouse=True)
def _isolate(monkeypatch: pytest.MonkeyPatch, tmp_path):
    """Offline by default, isolated runtime cache file, fresh limiter counters."""
    monkeypatch.setenv("SARVAM_API_KEY", "")
    monkeypatch.setattr(main.demo_cache, "runtime_path", tmp_path / "runtime.json")
    main.demo_cache.reload()
    live_limiter.reset()
    yield
    main.demo_cache.reload()
    live_limiter.reset()


def _fake_live_answer(calls: list[str]):
    async def fake(index, question, language_code="en-IN", top_k=4, client=None, offline_fallback=True):
        calls.append(question)
        return AskResponse(
            filing_id=index.filing.filing_id,
            question=question,
            language_code=language_code,
            answer="Live answer [Page 1]",
            spoken_summary="Live answer",
            citations=[],
            grounding={"checked_count": 0, "ungrounded_numbers": [], "hallucination_free": True},
            latency_ms=1.0,
            model="sarvam-105b",
            abstained=False,
        )

    return fake


def test_health_reports_app_and_cached_companies() -> None:
    res = client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["app"] == "bhav"
    assert {"HDFC Bank", "Reliance Industries", "Wipro"}.issubset(set(body["cached_companies"]))
    assert "flash" not in res.text.lower()


def test_seed_cache_serves_recorded_samples_without_key() -> None:
    ask = client.post(
        "/api/ask", json={"filing_id": "hdfc_bank_q2_fy27", "question": HERO_Q, "language_code": "hi-IN"}
    )
    assert ask.status_code == 200
    data = ask.json()
    assert data["cached"] is True
    assert data["model"] == "sarvam-105b"
    assert "34,620" in data["answer"] and "(346.2)" not in data["answer"]

    # Normalization: casing / punctuation / whitespace differences still hit.
    variant = client.post(
        "/api/ask",
        json={"filing_id": "hdfc_bank_q2_fy27", "question": "  q2 fy27 mein HDFC Bank ka standalone net interest income aur PAT kitna tha  ", "language_code": "hi-IN"},
    )
    assert variant.json().get("cached") is True

    flags = client.post("/api/red-flags", json={"filing_id": "hdfc_bank_q2_fy27", "language_code": "hi-IN"})
    assert flags.json().get("cached") is True and len(flags.json()["flags"]) >= 3

    brief = client.post("/api/audio-brief", json={"filing_id": "hdfc_bank_q2_fy27", "language_code": "hi-IN"})
    assert brief.json().get("cached") is True and len(brief.json()["audio_base64"]) > 1000

    cmp_res = client.post(
        "/api/compare",
        json={
            "filing_ids": ["wipro_q2_fy27", "hdfc_bank_q2_fy27", "reliance_q2_fy27"],
            "question": "Compare Q2 FY27 headline revenue, profit after tax, and YoY growth across these companies in a clean table.",
            "language_code": "hi-IN",
        },
    )
    assert cmp_res.json().get("cached") is True


def test_cached_hits_bypass_rate_limit_even_when_live_key_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SARVAM_API_KEY", "test-key-not-real")
    monkeypatch.setenv("LIVE_IP_HOURLY_LIMIT", "0")
    monkeypatch.setenv("LIVE_GLOBAL_DAILY_LIMIT", "0")
    for _ in range(5):
        res = client.post(
            "/api/ask",
            json={"filing_id": "hdfc_bank_q2_fy27", "question": HERO_Q, "language_code": "hi-IN"},
            headers={"X-Forwarded-For": "203.0.113.9"},
        )
        assert res.status_code == 200
        assert res.json()["cached"] is True
    assert live_limiter.snapshot()["global_daily_used"] == 0


def test_per_ip_hourly_cap_returns_friendly_429(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SARVAM_API_KEY", "test-key-not-real")
    monkeypatch.setenv("LIVE_IP_HOURLY_LIMIT", "2")
    calls: list[str] = []
    monkeypatch.setattr(main, "answer_question", _fake_live_answer(calls))
    hdr = {"X-Forwarded-For": "198.51.100.7, 10.0.0.1"}

    def ask(q: str, headers=hdr):
        return client.post(
            "/api/ask", json={"filing_id": "wipro_q2_fy27", "question": q, "language_code": "en-IN"}, headers=headers
        )

    assert ask("Question one about revenue?").status_code == 200
    assert ask("Question two about margin?").status_code == 200
    blocked = ask("Question three about attrition?")
    assert blocked.status_code == 429
    body = blocked.json()
    assert body["error"] == "rate_limited"
    assert body["reason"] == "ip_hourly"
    assert "sample queries" in body["detail"]
    assert int(blocked.headers["Retry-After"]) > 0
    assert len(calls) == 2

    # Repeating an earlier live question is now cached: instant, free, not limited.
    repeat = ask("question one about revenue")
    assert repeat.status_code == 200 and repeat.json()["cached"] is True
    assert len(calls) == 2

    # A different IP still has its own quota.
    assert ask("Question four about bookings?", headers={"X-Forwarded-For": "198.51.100.8"}).status_code == 200


def test_per_ip_daily_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LIVE_IP_HOURLY_LIMIT", "100")
    monkeypatch.setenv("LIVE_IP_DAILY_LIMIT", "3")
    results = [live_limiter.check_and_consume("192.0.2.1") for _ in range(4)]
    assert [r[0] for r in results] == [True, True, True, False]
    assert results[-1][1] == "ip_daily"


def test_global_daily_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SARVAM_API_KEY", "test-key-not-real")
    monkeypatch.setenv("LIVE_GLOBAL_DAILY_LIMIT", "2")
    calls: list[str] = []
    monkeypatch.setattr(main, "answer_question", _fake_live_answer(calls))
    codes = []
    for i, ip in enumerate(["192.0.2.10", "192.0.2.11", "192.0.2.12"]):
        res = client.post(
            "/api/ask",
            json={"filing_id": "reliance_q2_fy27", "question": f"Unique live question {i}?", "language_code": "en-IN"},
            headers={"Fly-Client-IP": ip},
        )
        codes.append(res.status_code)
    assert codes == [200, 200, 429]
    assert len(calls) == 2
    # Cached sample still works after the global cap is exhausted.
    cached = client.post(
        "/api/ask", json={"filing_id": "hdfc_bank_q2_fy27", "question": HERO_Q, "language_code": "hi-IN"}
    )
    assert cached.status_code == 200 and cached.json()["cached"] is True


def test_live_failure_degrades_gracefully_and_is_not_cached(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SARVAM_API_KEY", "test-key-not-real")

    # Live calls fail upstream; the offline fallback path still uses the real function.
    from backend import rag

    real = rag.answer_question

    async def selective(index, question, **kwargs):
        c = kwargs.get("client")
        if c is not None and c.is_configured:
            raise RuntimeError("upstream 429")
        return await real(index, question, **kwargs)

    monkeypatch.setattr(main, "answer_question", selective)
    q = "What was Wipro's gross revenue in Q2 FY27?"
    res = client.post("/api/ask", json={"filing_id": "wipro_q2_fy27", "question": q, "language_code": "en-IN"})
    assert res.status_code == 200
    assert res.json()["model"] == "offline-extractive"
    assert main.demo_cache.get("ask", "wipro_q2_fy27", q, "en-IN") is None


def test_runtime_cache_persists_to_file(tmp_path) -> None:
    seed = tmp_path / "seed.json"
    runtime = tmp_path / "rt.json"
    c1 = DemoCache(seed_path=seed, runtime_path=runtime)
    c1.put("ask", "wipro_q2_fy27", "Persisted question?", "en-IN", {"answer": "x", "model": "sarvam-105b"})
    assert runtime.exists()
    c2 = DemoCache(seed_path=seed, runtime_path=runtime)
    hit = c2.get("ask", "wipro_q2_fy27", "persisted question", "en-IN")
    assert hit is not None and hit["cached"] is True
    assert make_key("ask", "wipro_q2_fy27", "Persisted question?", "en-IN") == make_key(
        "ask", "WIPRO_Q2_FY27", "persisted   question", "EN-in"
    )


def test_client_ip_prefers_rightmost_xff_and_ignores_spoofable_headers() -> None:
    # Spoofed third-party headers must be ignored; right-most XFF (Lightsail LB) wins.
    assert client_ip(_Headers({"cf-connecting-ip": "203.0.113.1", "x-forwarded-for": "1.1.1.1, 198.51.100.7"}), "9.9.9.9") == "198.51.100.7"
    assert client_ip(_Headers({"fly-client-ip": "203.0.113.2", "true-client-ip": "203.0.113.9"}), "9.9.9.9") == "9.9.9.9"
    assert client_ip(_Headers({"x-forwarded-for": "203.0.113.3, 10.0.0.2"}), "9.9.9.9") == "10.0.0.2"
    assert client_ip(_Headers({"x-forwarded-for": "garbage"}), "9.9.9.9") == "9.9.9.9"
    assert client_ip(_Headers({}), None) == "unknown"
