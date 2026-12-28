"""Bhav v10 tests: De-AI craft, PNG verdict cards, Hear summary (/api/tts), Benchmarks (/api/benchmarks), and screenshots."""

from __future__ import annotations

import base64
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import main as main_mod
from backend.main import app
from backend.sarvam_client import SarvamClient, TTSResult

ROOT = Path(__file__).resolve().parent.parent
client = TestClient(app)


def test_benchmarks_endpoint_returns_real_measured_v10_artifact():
    res = client.get("/api/benchmarks")
    assert res.status_code == 200
    body = res.json()
    assert body["version"] == "v12.6"
    det = body["deterministic_local_checks"]
    assert det["languages"]["indian_languages_count"] == 10
    assert det["languages"]["passed"] == det["languages"]["total"]
    assert det["before_you_buy_scorecard"]["passed"] == 5
    assert det["check_a_tip"]["passed"] >= 4
    assert det["compare_hdfc_icici"]["passed"] is True
    assert det["upload_pdf_validation"]["passed"] is True
    assert len(body["live_sarvam_api_evals"]["suites"]) >= 4
    assert len(body["known_limits"]) >= 4


def test_tts_endpoint_offline_returns_polite_503(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(main_mod, "_get_sarvam_client", lambda: SarvamClient(api_key=""))
    res = client.post("/api/tts", json={"text": "HDFC Bank Q2 FY27 PAT grew 4.7 percent.", "language_code": "en-IN"})
    assert res.status_code == 503
    assert "offline" in res.json()["detail"].lower()


def test_tts_endpoint_synthesizes_with_public_bulbul_default(monkeypatch: pytest.MonkeyPatch):
    sarvam = SarvamClient(api_key="test-key")
    assert sarvam.tts_model == "bulbul:v3"
    fake_wav = base64.b64encode(b"RIFF\x24\x00\x00\x00WAVEfmt ").decode("ascii")

    async def _fake_tts(text: str, *, language_code: str = "en-IN", speaker=None, pace: float = 1.0):
        return TTSResult(
            audio_base64=fake_wav,
            mime_type="audio/wav",
            model=sarvam.tts_model,
            latency_ms=123.4,
        )

    monkeypatch.setattr(sarvam, "text_to_speech", _fake_tts)
    monkeypatch.setattr(main_mod, "_get_sarvam_client", lambda: sarvam)

    res = client.post("/api/tts", json={"text": "Verdict: FALSE. HDFC Bank PAT grew 4.7% [Page 4].", "language_code": "hi-IN"})
    assert res.status_code == 200
    body = res.json()
    assert body["audio_base64"] == fake_wav
    assert body["language_code"] == "hi-IN"
    assert body["model"] == "bulbul:v3"


def test_v10_de_ai_frontend_copy_and_new_features():
    html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    js = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")

    # De-AI'd copy & calm editorial hierarchy
    assert "Check the filing <em>before you buy.</em>" in html
    assert "Before you buy" in html
    assert "Check a tip" in html
    assert "90s tour" not in html.lower()
    assert "Full Brief" in html
    assert "Built with Sarvam" in html
    assert 'class="built-with-sarvam"' in html
    assert "How we checked this" not in js
    assert "Grounded in BSE filing" in js

    # AI-slop strings removed
    for banned in ["Abstention-Guarded", "Interrogate the filing", "Deep Research Memo", "✨", "🤖"]:
        assert banned not in html, f"Found AI-slop string in index.html: {banned}"
    assert "How Bhav checked this" not in js

    # PNG Verdict Card + Hear summary + Benchmarks modal wired
    assert "function downloadVerdictCardPng" in js
    assert "Save card (PNG)" in js
    assert "bhav-verdict-" in js
    assert "function playSpokenSummary" in js
    assert "Hear summary" in js
    assert '"/api/tts"' in js
    assert 'id="benchmarksModal"' in html
    assert '"/api/benchmarks"' in js


def test_v10_screenshots_exist_and_embedded_in_readme():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "## Product Walkthrough (Desktop & Mobile)" in readme
    expected = [
        "v122-landing-11-languages-desktop.png",
        "v122-hindi-scorecard-pdf-desktop.png",
        "v122-search-unified-desktop.png",
        "v122-mobile-hindi-workspace.png",
        "tip-check-false.png",
        "compare-hdfc-icici.png",
    ]
    for name in expected:
        p = ROOT / "docs" / "screenshots" / name
        assert p.exists() and p.stat().st_size > 20_000, f"Missing or tiny screenshot: {name}"
        assert f"docs/screenshots/{name}" in readme


def test_v10_audit_fixes_scorecard_buttons_units_and_benchmarks():
    js = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    hero_js = (ROOT / "frontend" / "hero3d.js").read_text(encoding="utf-8")
    css = (ROOT / "frontend" / "styles.css").read_text(encoding="utf-8")
    bench = (ROOT / "data" / "benchmarks_v10.json").read_text(encoding="utf-8")

    # 1. Scorecard action buttons live inside runMoneyCheckScorecard, NOT inside runCompare
    cmp_start = js.index("async function runCompare")
    cmp_end = js.index("function setUploadModal", cmp_start)
    compare_fn = js[cmp_start:cmp_end]
    assert 'id="mcHearBtn"' not in compare_fn
    assert 'id="mcSavePngBtn"' not in compare_fn
    assert 'id="mcCopyBtn"' not in compare_fn

    mc_start = js.index("async function runMoneyCheckScorecard")
    mc_end = js.index("async function runClaimCheck", mc_start)
    mc_fn = js[mc_start:mc_end]
    assert 'id="mcHearBtn"' in mc_fn
    assert 'id="mcSavePngBtn"' in mc_fn
    assert 'id="mcCopyBtn"' in mc_fn

    # 2. Hero 3D cards use unified ₹ crore units (no ₹346.2B / ₹247.5B)
    assert "₹346.2B" not in hero_js
    assert "₹247.5B" not in hero_js
    assert "₹195.1B" not in hero_js
    assert "₹32.0B" not in hero_js
    assert "₹34,620 cr" in hero_js

    # 3. De-AI: no colored left-edge stripes on scorecard tiles
    assert ".mc-tile.mc-green { border-left:" not in css
    assert ".mc-tile.mc-amber { border-left:" not in css
    assert ".mc-tile.mc-red   { border-left:" not in css

    # 4. Benchmarks cap says 15 MB (not 25 MB) and Known Limits precedes tables
    assert "15 MB" in bench
    assert "25 MB" not in bench
    bench_fn_start = js.index("async function loadBenchmarksModal")
    bench_fn = js[bench_fn_start : js.index("async function runMoneyCheckScorecard", bench_fn_start)]
    assert bench_fn.index("Known Limits") < bench_fn.index("Deterministic Local Checks")


def _md_table_rows(answer: str) -> list[list[str]]:
    rows = []
    for line in answer.splitlines():
        line = line.strip()
        if line.startswith("|") and line.endswith("|"):
            cells = [c.strip() for c in line.strip("|").split("|")]
            if all(set(c) <= set("-: ") for c in cells):
                continue
            rows.append(cells)
    return rows


DEFAULT_COMPARE_PRESETS = (
    "Compare Q2 FY27 headline revenue, profit after tax, and YoY growth across these companies in a clean table.",
    "Compare operating margins, profitability, and balance sheet strength (cash, debt, or capital adequacy) across these companies.",
)


def test_v101_default_compare_presets_return_aligned_crore_table_offline(monkeypatch: pytest.MonkeyPatch):
    """Default Compare question + Revenue & PAT / Margins presets for HDFC vs ICICI -> aligned golden table."""
    monkeypatch.setattr(main_mod, "_get_sarvam_client", lambda: SarvamClient(api_key=""))
    for question in DEFAULT_COMPARE_PRESETS:
        for ids in (["hdfc_bank_q2_fy27", "icici_bank_q2_fy27"], ["icici_bank_q2_fy27", "hdfc_bank_q2_fy27"]):
            res = client.post(
                "/api/compare",
                json={"filing_ids": ids, "question": question, "language_code": "en-IN"},
            )
            assert res.status_code == 200
            answer = res.json()["answer"]
            rows = _md_table_rows(answer)
            assert rows, answer
            assert rows[0] == ["Metric", "HDFC Bank", "ICICI Bank"]
            assert all(len(r) == 3 for r in rows), rows
            pat = next(r for r in rows if "PAT" in r[0] or "Profit after tax" in r[0])
            assert "19,510" in pat[1]
            assert "crore" in pat[1]
            assert "19,500" not in answer
            assert "₹" in answer and "crore" in answer


def test_v101_default_compare_checkboxes_are_hdfc_and_icici():
    js = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    assert 'const defaultPair = ["hdfc_bank_q2_fy27", "icici_bank_q2_fy27"];' in js
    assert "idx < MAX_COMPARE_FILINGS ? \"checked\"" not in js


def test_v101_tts_response_model_is_hardcoded_public_bulbul(monkeypatch: pytest.MonkeyPatch):
    sarvam = SarvamClient(api_key="test-key")
    fake_wav = base64.b64encode(b"RIFF\x24\x00\x00\x00WAVEfmt ").decode("ascii")

    async def _fake_tts(text: str, *, language_code: str = "en-IN", speaker=None, pace: float = 1.0):
        return TTSResult(audio_base64=fake_wav, mime_type="audio/wav", model="internal-config-value", latency_ms=10.0)

    monkeypatch.setattr(sarvam, "text_to_speech", _fake_tts)
    monkeypatch.setattr(main_mod, "_get_sarvam_client", lambda: sarvam)
    res = client.post("/api/tts", json={"text": "Verdict: FALSE. HDFC Bank PAT grew 4.7% [Page 4].", "language_code": "en-IN"})
    assert res.status_code == 200
    assert res.json()["model"] == "bulbul:v3"
    assert "internal-config-value" not in res.text
