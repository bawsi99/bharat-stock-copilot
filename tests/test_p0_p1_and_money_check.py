"""Regression tests for P0 confidentiality, P1 product/security/UX fixes, and Pre-Buy Money Check Scorecard."""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import main as main_mod
from backend.main import BUNDLED_FILING_IDS, MAX_UPLOAD_PDF_BYTES, _fix_airtel_ratio_direction, app
from backend.rag import _dedupe_citations, _extract_inline_pages, refine_ask_payload
from backend.rate_limit import client_ip, live_limiter
from backend.sarvam_client import (
    SarvamClient,
    _protect_fiscal_tokens,
    _restore_fiscal_tokens,
    dictate_language_code,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


class _Headers:
    def __init__(self, data: dict[str, str]):
        self._d = {k.lower(): v for k, v in data.items()}

    def get(self, key: str, default: str | None = None) -> str | None:
        return self._d.get(key.lower(), default)


def test_p0_no_unreleased_tts_model_in_tracked_files() -> None:
    """Confidentiality P0: unreleased early-access TTS model identifier must not appear in tracked files."""
    forbidden = ("bulbul:" + "v4-flash", "shubh_" + "enhi_ads")
    check_paths = [
        REPO_ROOT / ".env.example",
        REPO_ROOT / "backend" / "sarvam_client.py",
        REPO_ROOT / "backend" / "main.py",
        REPO_ROOT / "frontend" / "app.js",
        REPO_ROOT / "frontend" / "index.html",
        REPO_ROOT / "README.md",
    ]
    for p in check_paths:
        text = p.read_text(encoding="utf-8")
        for token in forbidden:
            assert token not in text, f"Forbidden token {token!r} found in {p}"

    c = SarvamClient(api_key="")
    # Ensure default fallback when env var is unset is public bulbul:v3
    assert "v4-flash" not in c.tts_model
    assert "enhi_ads" not in c.default_speaker


def test_p1_cowork_button_wired_and_uses_lang_select() -> None:
    js = (REPO_ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    assert 'if ($("coworkMemoBtn")) $("coworkMemoBtn").addEventListener("click", runCoworkMemo);' in js
    assert "state.language" not in js


def test_p1_odia_dictate_maps_to_or_in() -> None:
    assert dictate_language_code("od-IN") == "or-IN"
    assert dictate_language_code("hi-IN") == "hi-IN"
    assert dictate_language_code("ml-IN") == "ml-IN"


def test_p1_bundled_filings_all_five_protected() -> None:
    expected = {
        "hdfc_bank_q2_fy27",
        "reliance_q2_fy27",
        "wipro_q2_fy27",
        "icici_bank_q2_fy27",
        "bharti_airtel_q2_fy27",
    }
    assert expected.issubset(BUNDLED_FILING_IDS)


def test_p1_upload_hardening_magic_bytes_reserved_size_and_rate_limit(monkeypatch) -> None:
    live_limiter.reset()
    client = TestClient(app)

    # 1. Reserved bundled filings (ICICI & Airtel) must return 400
    for reserved in ("icici_bank_q2_fy27.pdf", "bharti_airtel_q2_fy27.pdf"):
        r = client.post(
            "/api/upload",
            files={"file": (reserved, b"%PDF-1.4 fake", "application/pdf")},
            data={"use_vision": "false"},
        )
        assert r.status_code == 400
        assert "reserved" in r.json()["detail"].lower()

    # 2. Missing %PDF- magic bytes must return 400 (never 500)
    r_bad = client.post(
        "/api/upload",
        files={"file": ("not_a_pdf.pdf", b"<html>hello</html>", "application/pdf")},
        data={"use_vision": "false"},
    )
    assert r_bad.status_code == 400
    assert "%PDF-" in r_bad.json()["detail"]

    # 3. Oversized PDF must return 413
    monkeypatch.setattr(main_mod, "MAX_UPLOAD_PDF_BYTES", 1024)
    r_big = client.post(
        "/api/upload",
        files={"file": ("huge.pdf", b"%PDF-1.4 " + b"0" * 2048, "application/pdf")},
        data={"use_vision": "false"},
    )
    assert r_big.status_code == 413

    # 4. use_vision=false must NOT bypass rate limits
    monkeypatch.setenv("LIVE_IP_HOURLY_LIMIT", "1")
    live_limiter.reset()
    # First request consumes the 1 hourly slot (even though it fails validation after reservation)
    client.post(
        "/api/upload",
        files={"file": ("bad1.pdf", b"notpdf", "application/pdf")},
        data={"use_vision": "false"},
    )
    r_limited = client.post(
        "/api/upload",
        files={"file": ("bad2.pdf", b"notpdf", "application/pdf")},
        data={"use_vision": "false"},
    )
    assert r_limited.status_code == 429
    live_limiter.reset()


def test_p1_rightmost_xff_prevents_ip_spoofing() -> None:
    headers = _Headers({
        "cf-connecting-ip": "1.2.3.4",
        "fly-client-ip": "5.6.7.8",
        "true-client-ip": "9.10.11.12",
        "x-forwarded-for": "1.1.1.1, 198.51.100.42",
    })
    assert client_ip(headers, "127.0.0.1") == "198.51.100.42"
    # Without XFF, spoofed headers are ignored in favor of socket fallback
    headers_no_xff = _Headers({"cf-connecting-ip": "1.2.3.4", "fly-client-ip": "5.6.7.8"})
    assert client_ip(headers_no_xff, "10.20.30.40") == "10.20.30.40"


def test_p1_fiscal_token_protection_for_mayura() -> None:
    src = "HDFC Bank reported strong Q2 FY27 NII growth vs Q2'26 and FY26."
    protected, tokens = _protect_fiscal_tokens(src)
    assert "Q2 FY27" not in protected
    assert "27" not in protected  # digits removed so Mayura cannot turn it into '27th quarter'
    restored = _restore_fiscal_tokens(protected, tokens)
    assert "Q2 FY27" in restored
    assert "Q2'26" in restored
    assert "FY26" in restored


def test_p1_localized_citations_and_abstention_cleanup() -> None:
    # Malayalam, Hindi, Tamil, English page citations
    assert _extract_inline_pages("വരുമാനം ₹60,878 കോടി [പേജ് 1] மற்றும் [Page 2] और [पेज 3]") == [1, 2, 3]
    js = (REPO_ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    assert "പേജ്" in js
    assert "SINGLE_PAGE_CITE_RE" in js

    # Deduplication
    deduped = _dedupe_citations([
        {"filing_id": "bharti_airtel_q2_fy27", "page": 1},
        {"filing_id": "bharti_airtel_q2_fy27", "page": 1},
        {"filing_id": "bharti_airtel_q2_fy27", "page": 2},
    ])
    assert [c["page"] for c in deduped] == [1, 2]

    # Abstention clears citations
    cleaned = refine_ask_payload(
        {"abstained": True, "answer": "Not disclosed.", "citations": [{"filing_id": "x", "page": 1}]},
        index=None,  # type: ignore[arg-type]
    )
    assert cleaned["citations"] == []


def test_p1_airtel_ratio_direction_guard() -> None:
    bad_hi = "नेट डेब्ट टू एबिटा अनुपात 1.18 से घटकर 1.63 हो गया।"
    good_hi = _fix_airtel_ratio_direction(bad_hi, "bharti_airtel_q2_fy27")
    assert "1.63 से घटकर 1.18" in good_hi
    bad_en = "Net debt-to-EBITDA improved from 1.18 to 1.63."
    good_en = _fix_airtel_ratio_direction(bad_en, "bharti_airtel_q2_fy27")
    assert "from 1.63 down to 1.18" in good_en


def test_p1_frontend_homepage_compare_and_copy_fixes() -> None:
    html = (REPO_ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    js = (REPO_ROOT / "frontend" / "app.js").read_text(encoding="utf-8")

    assert "108 Pages Indexed" in html
    assert "98 Pages Indexed" not in html
    assert "0% Hallucinations" not in html
    assert "Ask any Nifty 50 annual report" not in html
    assert "2027 Resolution: Pre-Buy Filing Check" in html
    assert 'id="moneyCheckBtn"' in html

    assert "state.filings.slice(0, 3)" not in js
    assert "MAX_COMPARE_FILINGS = 3" in js
    assert 'h.includes("icici")' in js
    assert 'h.includes("airtel")' in js
    assert "resetFilingPanels" in js
    assert "24 kHz WAV" not in js


def test_money_check_endpoint_returns_4_point_scorecard_and_prism(monkeypatch) -> None:
    live_limiter.reset()
    # Force deterministic offline fallback so test doesn't hit live Sarvam API
    monkeypatch.setattr(main_mod, "_get_sarvam_client", lambda: SarvamClient(api_key=""))
    client = TestClient(app)
    r = client.post(
        "/api/money-check",
        json={"filing_id": "hdfc_bank_q2_fy27", "language_code": "en-IN"},
    )
    assert r.status_code == 200
    data = r.json()
    assert data["filing_id"] == "hdfc_bank_q2_fy27"
    assert len(data["items"]) == 4
    keys = [it["key"] for it in data["items"]]
    assert keys == ["growth", "margins", "balance_sheet", "watch_out"]
    for it in data["items"]:
        assert it["badge"] in {"green", "amber", "red"}
        assert isinstance(it["page"], int) and it["page"] >= 1
    assert "prism" in data and "decisions" in data["prism"]
    assert "earnings_tone" in data["prism"]["decisions"]
