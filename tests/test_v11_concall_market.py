"""Unit & FastAPI TestClient tests for Bhav v11: Live Concall Translator & Live NSE Market Data."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from backend.concall import ALLOWED_AUDIO_EXTENSIONS, MAX_AUDIO_BYTES, validate_concall_audio
from backend.main import app
from backend.market import clear_market_cache, fetch_nse_quote, resolve_market_symbol
from backend.sarvam_client import SarvamClient

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def client():
    return TestClient(app)


# ---------------------------------------------------------------------------
# Feature 1: Live Concall Translator & Filing Fact-Checker
# ---------------------------------------------------------------------------

def test_concall_samples_endpoint(client):
    resp = client.get("/api/concall/samples")
    assert resp.status_code == 200
    data = resp.json()
    samples = data.get("samples") or []
    assert len(samples) == 3
    ids = {s["sample_id"] for s in samples}
    assert ids == {"hdfc_q2_concall", "reliance_q2_concall", "icici_q2_concall"}
    for s in samples:
        assert s["filing_id"]
        assert s["transcript"]
        assert isinstance(s["cited_pages"], list) and len(s["cited_pages"]) >= 1


@pytest.mark.parametrize("sample_id,expected_fid", [
    ("hdfc_q2_concall", "hdfc_bank_q2_fy27"),
    ("reliance_q2_concall", "reliance_q2_fy27"),
    ("icici_q2_concall", "icici_bank_q2_fy27"),
])
def test_concall_translate_sample_presets_offline(client, sample_id, expected_fid):
    with patch("backend.main._get_sarvam_client", return_value=SarvamClient(api_key="")):
        resp = client.post(
            "/api/concall/translate",
            json={"sample_id": sample_id, "target_language": "hi-IN"},
        )
    assert resp.status_code == 200
    data = resp.json()
    assert data["filing_id"] == expected_fid
    assert data["verdict"] == "VERIFIED"
    assert data["target_language"] == "hi-IN"
    assert data["translated_transcript"]
    assert data["translated_summary"]
    assert len(data["cited_pages"]) >= 1
    assert len(data["guidance_takeaways"]) >= 2
    products = [s["product"] for s in data["pipeline_trace"]]
    assert "Saaras" in products
    assert "Sarvam Translate" in products
    assert "Sarvam 105B" in products
    assert "Filing Verifier" in products
    assert "Bulbul" in products


def test_concall_translate_custom_transcript_and_conflict(client):
    with patch("backend.main._get_sarvam_client", return_value=SarvamClient(api_key="")):
        # Conflicting made-up numbers against HDFC Bank Q2 FY27
        resp_conflict = client.post(
            "/api/concall/translate",
            json={
                "filing_id": "hdfc_bank_q2_fy27",
                "transcript": "Management claimed Profit After Tax jumped 88.4% YoY to ₹99,999 crore with NIM at 9.75%.",
                "target_language": "ta-IN",
            },
        )
    assert resp_conflict.status_code == 200
    d = resp_conflict.json()
    assert d["verdict"] == "CONFLICT"
    assert d["target_language"] == "ta-IN"
    assert d["target_language_name"] == "Tamil"

    with patch("backend.main._get_sarvam_client", return_value=SarvamClient(api_key="")):
        resp_en = client.post(
            "/api/concall/translate",
            json={
                "filing_id": "reliance_q2_fy27",
                "transcript": "Consolidated revenue was ₹362,268 crore and EBITDA reached ₹62,409 crore in Q2 FY27.",
                "target_language": "en-IN",
            },
        )
    assert resp_en.status_code == 200
    d2 = resp_en.json()
    assert d2["verdict"] == "VERIFIED"
    assert d2["translated_transcript"] == d2["original_transcript"]


def test_concall_audio_validation_400_guards(client):
    # Direct unit checks
    assert {".wav", ".mp3", ".webm", ".m4a", ".ogg"} == ALLOWED_AUDIO_EXTENSIONS
    with pytest.raises(ValueError, match="Unsupported audio format"):
        validate_concall_audio("malware.exe", b"1234")
    with pytest.raises(ValueError, match="empty"):
        validate_concall_audio("clip.wav", b"")
    with pytest.raises(ValueError, match="10 MB"):
        validate_concall_audio("huge.mp3", b"a" * (MAX_AUDIO_BYTES + 1))

    # HTTP 400 on invalid extension via multipart upload
    resp_ext = client.post(
        "/api/concall/translate",
        files={"audio": ("notes.txt", b"not audio", "text/plain")},
        data={"filing_id": "hdfc_bank_q2_fy27", "target_language": "hi-IN"},
    )
    assert resp_ext.status_code == 400

    # HTTP 400 on empty audio upload
    resp_empty = client.post(
        "/api/concall/translate",
        files={"audio": ("empty.wav", b"", "audio/wav")},
        data={"filing_id": "hdfc_bank_q2_fy27", "target_language": "hi-IN"},
    )
    assert resp_empty.status_code == 400

    # HTTP 400 on missing transcript/sample/audio
    resp_missing = client.post(
        "/api/concall/translate",
        json={"filing_id": "hdfc_bank_q2_fy27", "target_language": "hi-IN"},
    )
    assert resp_missing.status_code == 400


# ---------------------------------------------------------------------------
# Feature 2: Live NSE Market Data
# ---------------------------------------------------------------------------

def test_market_symbol_validation():
    assert resolve_market_symbol("hdfc_bank_q2_fy27") == ("HDFCBANK.NS", "hdfc_bank_q2_fy27", "HDFC Bank")
    assert resolve_market_symbol("TCS") == ("TCS.NS", None, None)
    assert resolve_market_symbol("M&M.NS") == ("M&M.NS", None, None)
    assert resolve_market_symbol("RELIANCE.BO") == ("RELIANCE.BO", None, None)

    for bad in ["", "BAD TICKER!", "<script>", "../etc/passwd", "TOOLONGSTOCKSYMBOLNAME12345"]:
        with pytest.raises(ValueError):
            resolve_market_symbol(bad)


def test_market_endpoint_mocked_live_and_cache(client):
    clear_market_cache()
    mock_payload = {
        "chart": {
            "result": [
                {
                    "meta": {
                        "symbol": "HDFCBANK.NS",
                        "regularMarketPrice": 859.80,
                        "chartPreviousClose": 865.00,
                        "fulldayChange": -5.20,
                        "fulldayChangePercent": -0.60,
                        "regularMarketDayHigh": 865.00,
                        "regularMarketDayLow": 854.00,
                        "fiftyTwoWeekHigh": 1006.40,
                        "fiftyTwoWeekLow": 669.20,
                        "regularMarketTime": 1798106887,
                        "marketState": "CLOSED",
                        "shortName": "HDFC Bank Ltd",
                    }
                }
            ]
        }
    }
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = mock_payload

    mock_http = AsyncMock()
    mock_http.get = AsyncMock(return_value=mock_resp)
    mock_cm = AsyncMock()
    mock_cm.__aenter__.return_value = mock_http
    mock_cm.__aexit__.return_value = None

    with patch("backend.market.httpx.AsyncClient", return_value=mock_cm):
        resp = client.get("/api/market/hdfc_bank_q2_fy27")
        assert resp.status_code == 200
        d = resp.json()
        assert d["live"] is False  # Yahoo quote: not real-time (v11.8 honesty)
        assert d["symbol"] == "HDFCBANK.NS"
        assert d["filing_id"] == "hdfc_bank_q2_fy27"
        assert d["company"] == "HDFC Bank"
        assert d["price_inr"] == 859.8
        assert d["change_inr"] == -5.2
        assert d["change_pct"] == -0.6
        assert d["week52_high_inr"] == 1006.4
        assert d["week52_low_inr"] == 669.2
        assert d["source"] == "Yahoo Finance (NSE)"
        assert d["is_realtime"] is False
        assert d["freshness_label"] in ("NSE (~15m delayed)", "NSE (Last close)") or d["freshness_label"].startswith("NSE (Last close · ")
        assert d["as_of_ist"] and "IST" in d["as_of_ist"]

        # Second call hits 5-minute TTL cache without calling httpx again
        resp2 = client.get("/api/market/HDFCBANK.NS")
        assert resp2.status_code == 200
        assert mock_http.get.call_count == 1


def test_market_endpoint_400_and_offline_fallback(client):
    clear_market_cache()
    resp_bad = client.get("/api/market/INVALID$TICKER!")
    assert resp_bad.status_code == 400

    mock_http = AsyncMock()
    mock_http.get = AsyncMock(side_effect=RuntimeError("network offline"))
    mock_cm = AsyncMock()
    mock_cm.__aenter__.return_value = mock_http
    mock_cm.__aexit__.return_value = None

    with patch("backend.market.httpx.AsyncClient", return_value=mock_cm):
        resp_off = client.get("/api/market/WIPRO.NS")
    assert resp_off.status_code == 200
    d = resp_off.json()
    assert d["live"] is False
    assert d["price_inr"] is None
    assert "unavailable" in (d.get("note") or "").lower()


# ---------------------------------------------------------------------------
# Frontend integration & hygiene checks
# ---------------------------------------------------------------------------

def test_v11_frontend_wiring_and_security():
    html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    js = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")

    for token in ("tab-concall", "concallSamplesRow", "concallAudioInput", "concallMicBtn", "marketStrip", "marketTickerForm", "judgeConcallBtn"):
        assert token in html, f"Missing {token} in frontend/index.html"

    for token in ("/api/concall/translate", "/api/market/", "Hear translated takeaway", "renderConcallResult", "renderMarketStrip", 'value="1,00,000"'):
        assert token in js, f"Missing {token} in frontend/app.js"
