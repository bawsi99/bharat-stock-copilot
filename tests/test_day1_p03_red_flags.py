"""Bhav Day-1 Phase 1 P0.3: native-script Red Flags, Tamil glossary, HDFC severity.

Red Flags for hi-IN and the other nine Indian languages must come back in native
script. Tamil loan-loss provisions and margins must not be rendered as rules or
limits. HDFC Bank Red Flags stay on the current quarter and agree with Before You Buy.
"""

from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from backend.main import app
from backend.rag import (
    TAMIL_FINANCIAL_GLOSSARY,
    apply_tamil_financial_glossary,
    guard_red_flag_comparison_period,
    is_latin_heavy_red_flag_text,
    is_stale_proforma_stock_flag,
    native_script_letter_counts,
    native_script_ratio,
    repair_indic_financial_semantics,
    scan_red_flags,
)

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "data" / "demo_cache.json"
client = TestClient(app)

ROMAN_HINGLISH = ("mein", "uchhal", "badhkar", "girawat", "ke muqable", "ho gaye", "filing mein")
CLEAN_HI = "प्रावधान Q1 FY27 के ₹ 30.6 bn से Q2 FY27 में 16.8% बढ़कर ₹ 35.7 bn हुए हैं [Page 4]."
CLEAN_TA = "கடன் இழப்பு ஒதுக்கீடு Q2 FY27-ல் 16.8% QoQ உயர்ந்தது [Page 4]."
HINGLISH_SAMPLES = (
    "HDFC Bank ke Q2 FY27 filing mein provisions badhe hain.",
    "Provisions mein sharp QoQ uchhal",
)


def _index(filing_id: str):
    from backend.ingest import DocumentChunk, ParsedFiling
    from backend.rag import FilingIndex

    raw = json.loads((ROOT / "data" / "index_cache" / f"{filing_id}_vision.json").read_text(encoding="utf-8"))
    chunks = [DocumentChunk(**c) for c in raw["chunks"]]
    return FilingIndex(ParsedFiling(
        filing_id=raw["filing_id"], title=raw["title"], source_path=raw.get("source_path", ""),
        num_pages=raw["num_pages"], parser=raw.get("parser", "sarvam-vision"), chunks=chunks,
    ))


def _seed_red_flags() -> list[dict]:
    data = json.loads(CACHE.read_text(encoding="utf-8"))
    return [e for e in data["entries"] if e.get("endpoint") == "red-flags"]


def _hdfc(lang: str) -> dict:
    hits = [
        e for e in _seed_red_flags()
        if e.get("language_code") == lang and "hdfc_bank_q2_fy27" in (e.get("filing_ids") or [])
    ]
    assert hits, lang
    return hits[0]["response"]


# --- 1. Native-script ratio -----------------------------------------------------------

def test_script_ratio_rejects_roman_hinglish_and_accepts_native_script() -> None:
    for sample in HINGLISH_SAMPLES:
        assert is_latin_heavy_red_flag_text(sample, "hi-IN"), sample
        assert native_script_ratio(sample, "hi-IN") < 0.55
    assert is_latin_heavy_red_flag_text(CLEAN_HI, "hi-IN") is False
    assert native_script_letter_counts(CLEAN_HI, "hi-IN")[1] == 0
    assert native_script_ratio(CLEAN_HI, "hi-IN") == 1.0
    assert is_latin_heavy_red_flag_text(CLEAN_TA, "ta-IN") is False
    assert native_script_letter_counts(CLEAN_TA, "ta-IN")[1] == 0
    # English red flags are not judged as Latin-heavy.
    assert is_latin_heavy_red_flag_text("Provisions rose 16.8% QoQ to ₹35.7 bn [Page 4].", "en-IN") is False
    # A Tamil sentence that is actually English prose is rejected.
    assert is_latin_heavy_red_flag_text("Provisions rose sharply quarter on quarter in the filing.", "ta-IN") is True


def test_mayura_translates_when_regeneration_stays_latin_heavy() -> None:
    calls = {"chat": 0, "translate": 0}

    class _Stub:
        is_configured = True

        async def chat_completion(self, messages, **kwargs):
            calls["chat"] += 1
            flags = [{
                "title": "Provisions mein sharp QoQ uchhal",
                "severity": "high",
                "metric": "Provisions +16.8% QoQ",
                "detail": "HDFC Bank ke Q2 FY27 filing mein provisions 16.8% badhkar ₹ 35.7 bn ho gaye [Page 4].",
                "page": 4,
            }]
            summary = "HDFC Bank ke Q2 FY27 filing mein provisions badhe hain."
            return SimpleNamespace(
                content=json.dumps({"flags": flags, "spoken_summary": summary}, ensure_ascii=False),
                model="sarvam-105b",
            )

        async def translate_text(self, text, *, source_language_code="en-IN", target_language_code="hi-IN", model=None, mode="formal"):
            calls["translate"] += 1
            return SimpleNamespace(translated_text="प्रावधान 16.8% QoQ बढ़कर ₹ 35.7 bn हुए [Page 4].")

    res = asyncio.run(scan_red_flags(_index("hdfc_bank_q2_fy27"), language_code="hi-IN", client=_Stub()))
    assert calls["chat"] == 2  # first pass plus one regeneration
    assert calls["translate"] >= 1
    blob = " ".join(f"{f.title} {f.detail}" for f in res.flags) + " " + res.spoken_summary
    assert "प्रावधान" in blob
    assert is_latin_heavy_red_flag_text(res.flags[0].detail, "hi-IN") is False
    # Healthy-bank provision uptick is not left as high.
    assert res.flags[0].severity != "high"


def test_red_flag_prompt_requires_native_script_and_current_quarter() -> None:
    captured: list[list[dict]] = []

    class _Stub:
        is_configured = True

        async def chat_completion(self, messages, **kwargs):
            captured.append(messages)
            return SimpleNamespace(content=json.dumps({
                "flags": [{
                    "title": "கடன் இழப்பு ஒதுக்கீடு உயர்வு",
                    "severity": "medium",
                    "metric": "கடன் இழப்பு ஒதுக்கீடு +16.8% QoQ",
                    "detail": "கடன் இழப்பு ஒதுக்கீடு 16.8% QoQ உயர்ந்தது [Page 4].",
                    "page": 4,
                }],
                "spoken_summary": "கடன் ஒதுக்கீட்டில் மிதமான உயர்வு உள்ளது.",
            }, ensure_ascii=False), model="sarvam-105b")

    asyncio.run(scan_red_flags(_index("hdfc_bank_q2_fy27"), language_code="ta-IN", client=_Stub()))
    system = captured[0][0]["content"]
    assert "Tamil" in system
    assert "கடன் இழப்பு ஒதுக்கீடு" in system and "விதிமுறைகள்" in system
    assert "லாப வரம்பு" in system and "வட்டி விளிம்பு" in system and "வரம்பு" in system
    assert "Sep'20" in system and "proforma" in system.lower()

    captured.clear()
    asyncio.run(scan_red_flags(_index("hdfc_bank_q2_fy27"), language_code="hi-IN", client=_Stub()))
    hindi = captured[0][0]["content"]
    assert "Devanagari" in hindi and "Hinglish" in hindi
    assert "Provisions mein sharp QoQ uchhal" in hindi


# --- 2. Tamil glossary ----------------------------------------------------------------

def test_tamil_provisions_and_margin_glossary() -> None:
    assert TAMIL_FINANCIAL_GLOSSARY["provisions"] == "கடன் இழப்பு ஒதுக்கீடு"
    assert TAMIL_FINANCIAL_GLOSSARY["margin"] == "லாப வரம்பு"
    assert TAMIL_FINANCIAL_GLOSSARY["net interest margin"] == "வட்டி விளிம்பு"

    provisions = repair_indic_financial_semantics("விதிமுறைகள் அதிகரித்தன", "ta-IN", "provisions rose 16.8% QoQ")
    assert "விதிமுறைகள்" not in provisions
    assert "கடன் இழப்பு ஒதுக்கீடு" in provisions

    profit_margin = repair_indic_financial_semantics("வரம்பு குறைந்தது", "ta-IN", "operating margin eased")
    assert profit_margin == "லாப வரம்பு குறைந்தது"
    assert "வரம்பு" not in profit_margin.replace("லாப வரம்பு", "")

    interest = repair_indic_financial_semantics("வரம்பு 3.16%", "ta-IN", "NIM eased from 3.3%")
    assert interest.startswith("வட்டி விளிம்பு")
    assert apply_tamil_financial_glossary("வட்டி வரம்பு குறைந்தது") == "வட்டி விளிம்பு குறைந்தது"
    # Already-correct phrases and the plural "limits" are left alone.
    assert apply_tamil_financial_glossary("லாப வரம்பு நிலையாக உள்ளது") == "லாப வரம்பு நிலையாக உள்ளது"
    assert apply_tamil_financial_glossary("வரம்புகள் மாறவில்லை") == "வரம்புகள் மாறவில்லை"
    # Idempotent.
    assert apply_tamil_financial_glossary(provisions) == provisions


def test_tamil_red_flag_payload_repairs_bad_glossary_words() -> None:
    payload = {
        "filing_id": "hdfc_bank_q2_fy27",
        "language_code": "ta-IN",
        "spoken_summary": "விதிமுறைகள் மற்றும் வரம்பு குறித்து கவனம்.",
        "flags": [{
            "title": "விதிமுறைகள் உயர்வு",
            "severity": "medium",
            "metric": "வரம்பு 3.16%",
            "detail": "NIM வரம்பு 3.16% ஆக உள்ளது [Page 3].",
            "page": 3,
        }],
    }
    from backend.rag import refine_red_flags_payload

    out = refine_red_flags_payload(payload)
    blob = json.dumps(out, ensure_ascii=False)
    assert "விதிமுறைகள்" not in blob
    assert "கடன் இழப்பு ஒதுக்கீடு" in blob
    assert "வட்டி விளிம்பு" in blob


# --- 3. HDFC current-quarter grounding ------------------------------------------------

def test_stale_sep20_proforma_flag_is_not_a_current_quarter_red_flag() -> None:
    stale = {
        "title": "Total provisions stock jumped",
        "severity": "high",
        "metric": "Total provisions stock ₹735 bn",
        "detail": "Provision stock rose from the Sep'20 proforma ₹220 bn to ₹735 bn in Sep'26 [Page 42].",
        "page": 42,
    }
    current = {
        "title": "Provisions rose quarter on quarter",
        "severity": "high",
        "metric": "Provisions +16.8% QoQ",
        "detail": "Provisions increased 16.8% QoQ from ₹30.6 bn to ₹35.7 bn [Page 4].",
        "page": 4,
    }
    assert is_stale_proforma_stock_flag(stale) is True
    assert is_stale_proforma_stock_flag(current) is False
    out = guard_red_flag_comparison_period({
        "filing_id": "hdfc_bank_q2_fy27",
        "language_code": "en-IN",
        "spoken_summary": "Provision stock rose from the Sep'20 proforma. QoQ provisions are a watch item.",
        "flags": [stale, current],
    })
    blob = json.dumps(out, ensure_ascii=False).lower()
    assert "sep'20" not in blob and "proforma" not in blob and "220" not in blob
    assert len(out["flags"]) == 1
    assert out["flags"][0]["severity"] == "medium"
    assert "qoq provisions" in out["spoken_summary"].lower()


def test_cached_hdfc_red_flags_match_before_you_buy() -> None:
    for lang in ("en-IN", "hi-IN"):
        payload = _hdfc(lang)
        blob = json.dumps(payload, ensure_ascii=False)
        low = blob.lower()
        assert "sep'20" not in low and "proforma" not in low and "220" not in blob
        assert "735" not in blob
        assert all(f["severity"] in {"medium", "watch"} for f in payload["flags"])
        assert any(f["severity"] == "medium" for f in payload["flags"])
        assert "3.16%" in blob and "16.8%" in blob and "-3.6%" in blob
        assert re.search(r"3\.3%|3\.30%", blob)
    hindi = _hdfc("hi-IN")
    hi_blob = " ".join(
        f"{f['title']} {f['metric']} {f['detail']}" for f in hindi["flags"]
    ) + " " + hindi["spoken_summary"]
    assert native_script_letter_counts(hi_blob, "hi-IN")[1] == 0
    assert native_script_ratio(hi_blob, "hi-IN") == 1.0
    for marker in ROMAN_HINGLISH:
        assert marker not in hi_blob.lower()
    # Every non-English cached red-flag entry is free of Roman Hinglish.
    for entry in _seed_red_flags():
        lang = entry.get("language_code") or "en-IN"
        if lang == "en-IN":
            continue
        response = entry["response"]
        parts = [str(response.get("spoken_summary") or "")]
        for flag in response.get("flags") or []:
            parts.extend(str(flag.get(k) or "") for k in ("title", "metric", "detail"))
        combined = " ".join(parts)
        assert is_latin_heavy_red_flag_text(combined, lang) is False
        for marker in ROMAN_HINGLISH:
            assert marker not in combined.lower()


def test_served_hdfc_red_flags_have_no_high_severity_and_no_sep20() -> None:
    for lang in ("en-IN", "hi-IN"):
        res = client.post("/api/red-flags", json={"filing_id": "hdfc_bank_q2_fy27", "language_code": lang})
        assert res.status_code == 200
        body = res.json()
        assert body.get("cached") is True
        blob = json.dumps(body["flags"], ensure_ascii=False) + body.get("spoken_summary", "")
        assert "sep'20" not in blob.lower() and "proforma" not in blob.lower()
        assert all(f["severity"] != "high" for f in body["flags"])
        assert body["grounding"]["hallucination_free"] is True
    hindi = client.post("/api/red-flags", json={"filing_id": "hdfc_bank_q2_fy27", "language_code": "hi-IN"}).json()
    text = " ".join(f"{f['title']} {f['detail']}" for f in hindi["flags"]) + " " + hindi["spoken_summary"]
    assert native_script_ratio(text, "hi-IN") == 1.0


def test_frontend_localizes_red_flag_severity_labels() -> None:
    app_js = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    i18n = (ROOT / "frontend" / "i18n.js").read_text(encoding="utf-8")
    assert 'i18nT("flags.sevHigh", "High risk")' in app_js
    assert 'i18nT("flags.sevMedium", "Medium")' in app_js
    assert 'i18nT("flags.sevWatch", "Watch")' in app_js
    assert 'i18nT("flags.summary", "Summary")' in app_js
    assert 'sev === "high" ? "High risk"' not in app_js
    for code, sample in (
        ("en-IN", '"flags.sevHigh": "High risk"'),
        ("hi-IN", '"flags.sevHigh": "उच्च जोखिम"'),
        ("ta-IN", '"flags.sevHigh": "அதிக ஆபத்து"'),
        ("te-IN", '"flags.summary": "సారాంశం"'),
        ("kn-IN", '"flags.sevWatch": "ಗಮನಿಸಿ"'),
        ("mr-IN", '"flags.sevMedium": "मध्यम"'),
        ("bn-IN", '"flags.sevLow": "কম"'),
        ("gu-IN", '"flags.summary": "સારાંશ"'),
        ("ml-IN", '"flags.sevHigh": "ഉയർന്ന അപകടം"'),
        ("pa-IN", '"flags.sevWatch": "ਧਿਆਨ ਦਿਓ"'),
        ("od-IN", '"flags.summary": "ସାରାଂଶ"'),
    ):
        assert sample in i18n, code
