"""Regression tests for the 5 Bhav end-to-end audit fixes."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import backend.main as main
from backend.demo_cache import DemoCache, is_valid_cacheable_response
from backend.ingest import DocumentChunk, ParsedFiling
from backend.rag import (
    FilingIndex,
    _build_grounding_messages,
    _build_retrieval_query,
    _parse_red_flags_json,
    answer_question,
    has_expected_script,
    looks_like_raw_json,
    scan_red_flags,
)
from backend.rate_limit import live_limiter

client = TestClient(main.app)
ROOT = Path(__file__).resolve().parents[1]


def _make_sample_index() -> FilingIndex:
    filing = ParsedFiling(
        filing_id="wipro_q2_fy27",
        title="Wipro Q2 FY27",
        source_path="wipro_q2_fy27.pdf",
        num_pages=2,
        parser="sarvam-vision",
        chunks=[
            DocumentChunk(
                chunk_id="p1_c0",
                filing_id="wipro_q2_fy27",
                page=1,
                text="Wipro Q2 FY27 Gross Revenue was ₹247.5 billion (+9.1% YoY). IT Services Operating Margin was 16.5%, an increase of +0.5% QoQ.",
                tables_md=[],
            ),
            DocumentChunk(
                chunk_id="p2_c0",
                filing_id="wipro_q2_fy27",
                page=2,
                text="Prior year Q2 FY26 Gross Revenue was ₹226.9 billion. TTM voluntary attrition stood at 13.8%. Q3 FY27 revenue guidance is $2,570M-$2,630M.",
                tables_md=[],
            ),
        ],
    )
    return FilingIndex(filing)


class _StubSarvam:
    def __init__(self, responses: list[str]) -> None:
        self._responses = list(responses)
        self.calls: list[list[dict[str, str]]] = []
        self.is_configured = True

    async def chat_completion(self, messages, **kwargs):
        self.calls.append(messages)
        content = self._responses.pop(0) if self._responses else "{}"
        return SimpleNamespace(content=content, model="sarvam-105b")


# 1. Multi-turn conversation memory
def test_followup_history_augments_retrieval_and_prompt() -> None:
    history = [
        {"role": "user", "content": "What was Wipro's gross revenue in Q2 FY27?"},
        {"role": "assistant", "content": "Wipro's gross revenue was ₹247.5B (+9.1% YoY) [Page 1]."},
    ]
    rq = _build_retrieval_query("And how does that compare with last year?", history)
    assert "gross revenue" in rq.lower()
    assert "last year" in rq.lower()

    idx = _make_sample_index()
    retrieved = idx.retrieve(rq, top_k=2)
    messages = _build_grounding_messages(
        "And how does that compare with last year?",
        retrieved,
        "en-IN",
        company_name="Wipro",
        history=history,
    )
    # system + 2 history turns + final user message
    assert len(messages) == 4
    assert messages[1]["role"] == "user"
    assert messages[2]["role"] == "assistant"
    assert "FOLLOW-UP CONTEXT" in messages[0]["content"]


def test_ask_endpoint_accepts_history_and_bypasses_standalone_cache(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    monkeypatch.setenv("SARVAM_API_KEY", "")
    monkeypatch.setattr(main.demo_cache, "runtime_path", tmp_path / "rt.json")
    main.demo_cache.reload()

    # Seed standalone cache for the follow-up text
    main.demo_cache.put(
        "ask",
        "wipro_q2_fy27",
        "And how does that compare with last year?",
        "en-IN",
        {"answer": "Cached standalone refusal", "model": "sarvam-105b"},
    )
    # With history, it must NOT return the standalone cached answer
    res = client.post(
        "/api/ask",
        json={
            "filing_id": "wipro_q2_fy27",
            "question": "And how does that compare with last year?",
            "language_code": "en-IN",
            "history": [
                {"role": "user", "content": "What was Wipro's gross revenue in Q2 FY27?"},
                {"role": "assistant", "content": "Gross revenue was ₹247.5B [Page 1]."},
            ],
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body.get("cached") is not True
    assert body["answer"] != "Cached standalone refusal"
    assert body["abstained"] is False


# 2. Red-Flag Scan malformed/truncated JSON handling + cache guard
def test_parse_red_flags_recovers_truncated_and_fenced_json() -> None:
    truncated = (
        '```json\n{"flags": ['
        '{"title": "માર્જિન દબાણ", "severity": "high", "metric": "16.5%", "detail": "વિગત [Page 1]", "page": 1},'
        '{"title": "અપૂર્ણ", "severity": "watch", "metric": "13.8'
    )
    parsed = _parse_red_flags_json(truncated)
    assert len(parsed["flags"]) == 1
    assert parsed["flags"][0]["title"] == "માર્જિન દબાણ"


def test_scan_red_flags_retries_on_malformed_json_and_never_emits_raw_braces() -> None:
    idx = _make_sample_index()
    stub = _StubSarvam([
        '{"flags": [BROKEN JSON',
        '{"flags": [{"title": "વૈકલ્પિક એટ્રિશન", "severity": "watch", "metric": "13.8%", "detail": "એટ્રિશન દર 13.8% રહ્યો છે [Page 2].", "page": 2}], "spoken_summary": "વિપ્રો માટે 1 મુખ્ય જોખમ મળ્યું છે."}',
    ])
    res = asyncio.run(scan_red_flags(idx, language_code="gu-IN", client=stub))
    assert len(stub.calls) == 2
    assert len(res.flags) == 1
    assert not looks_like_raw_json(res.spoken_summary)
    assert has_expected_script(res.flags[0].detail, "gu-IN")


def test_scan_red_flags_double_failure_falls_back_cleanly_and_is_not_cached(tmp_path) -> None:
    idx = _make_sample_index()
    stub = _StubSarvam(['{"flags": []}', '{"broken": true'])
    res = asyncio.run(scan_red_flags(idx, language_code="gu-IN", client=stub))
    assert len(res.flags) >= 1
    assert res.model == "offline-extractive"
    assert not looks_like_raw_json(res.spoken_summary)

    cache = DemoCache(seed_path=tmp_path / "seed.json", runtime_path=tmp_path / "rt.json")
    stored = cache.put("red-flags", "wipro_q2_fy27", "", "gu-IN", {"flags": [], "spoken_summary": '{"flags": []}', "model": "sarvam-105b"})
    assert stored is False
    assert cache.get("red-flags", "wipro_q2_fy27", "", "gu-IN") is None


# 3. Non-English script guard + direction fidelity prompt + cache guard
def test_prompt_enforces_numeric_direction_and_native_script() -> None:
    messages = _build_grounding_messages("Margin?", [], "bn-IN", company_name="Wipro")
    sys_msg = messages[0]["content"]
    assert "NUMERIC & DIRECTION FIDELITY" in sys_msg
    assert "NEVER invert" in sys_msg
    assert "Bengali script" in sys_msg
    assert "NEVER fall back to English prose" in sys_msg


def test_answer_question_retries_when_kannada_falls_back_to_english() -> None:
    idx = _make_sample_index()
    stub = _StubSarvam([
        '{"answer": "Wipro IT operating margin was 16.5% (+0.5% QoQ) [Page 1].", "spoken_summary": "Margin was 16.5%.", "cited_pages": [1], "abstained": false}',
        '{"answer": "Wipro ನ Q2 FY27 IT ಆಪರೇಟಿಂಗ್ ಮಾರ್ಜಿನ್ 16.5% ಆಗಿದ್ದು, QoQ +0.5% ಹೆಚ್ಚಾಗಿದೆ [Page 1].", "spoken_summary": "ಮಾರ್ಜಿನ್ 16.5% ಆಗಿದೆ.", "cited_pages": [1], "abstained": false}',
    ])
    res = asyncio.run(answer_question(idx, "What was Wipro margin?", language_code="kn-IN", client=stub))
    assert len(stub.calls) == 2
    assert has_expected_script(res.answer, "kn-IN")


def test_cache_rejects_english_fallback_for_regional_language() -> None:
    bad = {"answer": "Wipro margin was 16.5% [Page 1].", "model": "sarvam-105b"}
    assert is_valid_cacheable_response("ask", bad, "kn-IN") is False
    assert is_valid_cacheable_response("ask", bad, "en-IN") is True


# 4. Updated judge-friendly rate-limit defaults
def test_rate_limit_defaults_are_judge_friendly(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LIVE_IP_HOURLY_LIMIT", raising=False)
    monkeypatch.delenv("LIVE_IP_DAILY_LIMIT", raising=False)
    monkeypatch.delenv("LIVE_GLOBAL_DAILY_LIMIT", raising=False)
    snap = live_limiter.snapshot()
    assert snap["ip_hourly_limit"] == 20
    assert snap["ip_daily_limit"] == 30
    assert snap["global_daily_limit"] == 250


# 5. 2027 Money Resolution tie-in
def test_2027_money_resolution_present_in_ui_and_readme() -> None:
    js = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    readme_text = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "Before you buy check" in js
    assert "2027 Resolution" not in js
    assert "2027 Money" in readme_text
    assert "Read the filing before you buy" in readme_text
