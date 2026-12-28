"""Bhav v12.4 regression tests: Indic Compare unit-word localization, source-backed
qualitative direction checks (HDB Stage 3, page 23), derived-total grounding, the Compare
period-alignment guard, and Indic bn -> localized crore normalization.
"""
from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import demo_cache as dc
from backend import main
from backend.ingest import DocumentChunk, ParsedFiling
from backend.rag import (
    COMPARE_CACHE_SCHEMA_VERSION,
    INDIC_CRORE_WORDS,
    FilingIndex,
    apply_compare_period_guard,
    detect_compare_period_mismatch,
    detect_derived_totals,
    extract_source_qualitative_directions,
    localize_indic_unit_words,
    normalize_indic_billion_units,
    refine_ask_payload,
    refine_compare_payload,
    verify_qualitative_source_direction,
    verify_scorecard_direction,
)
from backend.speech_localize import prepare_speech_text

ROOT = Path(__file__).resolve().parents[1]
INDIC_LANGS = ["hi-IN", "ta-IN", "te-IN", "kn-IN", "bn-IN", "mr-IN", "gu-IN", "ml-IN", "pa-IN", "od-IN"]
LATIN_UNIT_RE = re.compile(r"(?<![A-Za-z])(?:crores?|lakhs?|cr)(?![A-Za-z])", re.IGNORECASE)


def _index(filing_id: str) -> FilingIndex:
    raw = json.loads((ROOT / "data" / "index_cache" / f"{filing_id}_vision.json").read_text(encoding="utf-8"))
    chunks = [DocumentChunk(**c) for c in raw["chunks"]]
    return FilingIndex(ParsedFiling(
        filing_id=raw["filing_id"], title=raw["title"], source_path=raw.get("source_path", ""),
        num_pages=raw["num_pages"], parser=raw.get("parser", "sarvam-vision"), chunks=chunks,
    ))


def _source(filing_id: str) -> str:
    raw = json.loads((ROOT / "data" / "index_cache" / f"{filing_id}_vision.json").read_text(encoding="utf-8"))
    return "\n".join(c["text"] for c in raw["chunks"])


# Live v18 Hindi Compare payload captured in the post-deploy re-audit (English "crore" leak).
LIVE_HI_COMPARE = {
    "filing_ids": ["hdfc_bank_q2_fy27", "icici_bank_q2_fy27"],
    "question": "HDFC Bank और ICICI Bank के रेवेन्यू, PAT और YoY ग्रोथ की तुलना करें",
    "language_code": "hi-IN",
    "answer": (
        "[HDFC Bank, Page 4] के अनुसार HDFC Bank की Net revenue Q2 FY27 में ₹ 48,450 crore (484.5) थी, जिसमें YoY growth 5.6% [HDFC Bank, Page 4] है। "
        "[HDFC Bank, Page 4] के अनुसार HDFC Bank का Profit after tax ₹ 19,510 crore (195.1) था, जिसमें YoY growth 4.7% [HDFC Bank, Page 4] है। "
        "[ICICI Bank, Page 1] के अनुसार ICICI Bank का Profit after tax Q2 FY27 में ₹ 14,843 crore था, जिसमें YoY growth 20.1% [ICICI Bank, Page 1] है। "
        "[ICICI Bank, Page 2] के अनुसार ICICI Bank का Net interest income ₹ 25,339 crore था, लेकिन Net revenue का कोई explicit figure इस excerpt में नहीं दिया गया है।\n\n"
        "| मीट्रिक | HDFC Bank | ICICI Bank |\n| --- | --- | --- |\n"
        "| Net revenue | ₹ 48,450 crore | अंश में खुलासा नहीं |\n"
        "| PAT | ₹ 19,510 crore | ₹ 14,843 crore |\n"
        "| PAT साल-दर-साल वृद्धि | 4.7% | 20.1% |"
    ),
    "spoken_summary": (
        "HDFC Bank का PAT ₹ 19,510 crore (4.7% YoY) और Net revenue ₹ 48,450 crore है, जबकि ICICI Bank का PAT "
        "₹ 14,843 crore (20.1% YoY) है। ICICI Bank की PAT growth HDFC Bank से अधिक है।"
    ),
    "grounding": {"checked_count": 14, "ungrounded_numbers": [], "hallucination_free": True},
    "model": "sarvam-105b",
}


# --- 1. Indic Compare unit words -------------------------------------------------

def test_live_hindi_compare_crore_leak_is_localized_in_answer_table_and_spoken() -> None:
    out = refine_compare_payload(json.loads(json.dumps(LIVE_HI_COMPARE)))
    assert not LATIN_UNIT_RE.search(out["answer"]), out["answer"]
    assert not LATIN_UNIT_RE.search(out["spoken_summary"]), out["spoken_summary"]
    assert out["answer"].count("करोड़") == 7
    assert out["spoken_summary"].count("करोड़") == 3
    assert "₹ 19,510 करोड़" in out["answer"] and "₹ 19,510 करोड़" in out["spoken_summary"]
    assert "| PAT | ₹ 19,510 करोड़ | ₹ 14,843 करोड़ |" in out["answer"]


@pytest.mark.parametrize("lang", INDIC_LANGS)
def test_compare_localizes_crore_and_lakh_for_every_indic_language(lang: str) -> None:
    payload = {
        "filing_ids": ["reliance_q2_fy27", "wipro_q2_fy27"],
        "question": "Compare revenue and PAT",
        "language_code": lang,
        "answer": (
            "Revenue ₹ 3,62,268 crores; small book ₹ 5 lakh.\n\n"
            "| Metric | Reliance | Wipro |\n| --- | --- | --- |\n"
            "| PAT | ₹ 29,550 crore | ₹ 3,240 Cr |"
        ),
        "spoken_summary": "Reliance PAT ₹ 29,550 crore, Wipro PAT ₹ 3,240 lakhs.",
        "grounding": {"hallucination_free": True},
    }
    out = refine_compare_payload(payload)
    word = INDIC_CRORE_WORDS[lang]
    assert not LATIN_UNIT_RE.search(out["answer"]), (lang, out["answer"])
    assert not LATIN_UNIT_RE.search(out["spoken_summary"]), (lang, out["spoken_summary"])
    assert word in out["answer"] and word in out["spoken_summary"]
    assert "₹ 3,62,268 " + word in out["answer"]


def test_english_compare_keeps_english_crore() -> None:
    payload = {
        "filing_ids": ["reliance_q2_fy27", "wipro_q2_fy27"],
        "question": "Compare revenue",
        "language_code": "en-IN",
        "answer": "Reliance revenue ₹ 3,62,268 crore.",
        "spoken_summary": "Reliance revenue ₹ 3,62,268 crore.",
        "grounding": {"hallucination_free": True},
    }
    out = refine_compare_payload(payload)
    assert "crore" in out["answer"]
    assert localize_indic_unit_words("₹ 5 lakh crore", "en-IN") == "₹ 5 lakh crore"


def test_compare_cache_schema_bumped_to_v124() -> None:
    assert COMPARE_CACHE_SCHEMA_VERSION == "v12.4"
    key = dc.make_key("compare", ["hdfc_bank_q2_fy27", "icici_bank_q2_fy27"], "Compare PAT", "hi-IN")
    assert key.endswith("|v12 4")


def test_cached_hindi_compare_endpoint_serves_localized_units(monkeypatch: pytest.MonkeyPatch) -> None:
    cached = json.loads(json.dumps(LIVE_HI_COMPARE))
    monkeypatch.setattr(main.demo_cache, "get", lambda *a, **k: {**cached, "cached": True})
    client = TestClient(main.app)
    res = client.post("/api/compare", json={
        "filing_ids": LIVE_HI_COMPARE["filing_ids"],
        "question": LIVE_HI_COMPARE["question"],
        "language_code": "hi-IN",
    })
    assert res.status_code == 200
    body = res.json()
    assert not LATIN_UNIT_RE.search(body["answer"])
    assert not LATIN_UNIT_RE.search(body["spoken_summary"])
    assert "करोड़" in body["answer"]


@pytest.mark.parametrize("lang", INDIC_LANGS)
def test_speech_text_localizes_crore_and_lakh_for_every_indic_language(lang: str) -> None:
    out = prepare_speech_text("PAT ₹ 19,510 crore, revenue 5 lakh and 12 crores.", lang)
    assert not LATIN_UNIT_RE.search(out), (lang, out)
    assert INDIC_CRORE_WORDS[lang] in out


# --- 2. Qualitative source direction (HDB Stage 3, page 23) ------------------------

LIVE_HI_MONEY = {
    "filing_id": "hdfc_bank_q2_fy27",
    "company": "HDFC Bank",
    "language_code": "hi-IN",
    "overall_verdict": (
        "HDFC Bank की स्टैंडअलोन और सहायक कंपनियों की वृद्धि मजबूत है, लेकिन HDB Financial Services के "
        "ग्रॉस स्टेज 3 एसेट्स में वृद्धि और स्टैंडअलोन ग्रॉस NPA 1.11% पर ध्यान देने योग्य जोखिम हैं।"
    ),
    "items": [
        {"key": "growth", "title": "राजस्व और वृद्धि रुझान", "badge": "green",
         "metric": "स्टैंडअलोन औसत जमा ₹3,166,400 करोड़ (31,664), 16.8% YoY वृद्धि",
         "detail": "स्टैंडअलोन औसत जमा ₹3,166,400 करोड़ (31,664) तक पहुंच गया है, जो पिछले वर्ष की तुलना में 16.8% अधिक है [Page 3].",
         "page": 3},
        {"key": "watch_out", "title": "सबसे बड़ा जोखिम / सावधानी बिंदु", "badge": "red",
         "metric": "HDB ग्रॉस स्टेज 3 एसेट्स 2.43%",
         "detail": "HDB Financial Services के ग्रॉस स्टेज 3 एसेट्स 2.43% हैं, जो पिछले वर्ष की तुलना में अधिक है [Page 23].",
         "page": 23},
    ],
    "grounding": {"checked_count": 16, "ungrounded_numbers": [], "hallucination_free": True},
    "model": "sarvam-105b",
}


def test_source_page23_qualitative_direction_extracted() -> None:
    facts = extract_source_qualitative_directions(_source("hdfc_bank_q2_fy27"))
    stage3 = [f for f in facts if f["value"] == 2.43]
    assert stage3 and stage3[0]["sign"] == -1
    assert "lower than prior year" in stage3[0]["phrase"]


def test_live_hindi_scorecard_stage3_reversal_is_corrected() -> None:
    out = verify_scorecard_direction(json.loads(json.dumps(LIVE_HI_MONEY)), _source("hdfc_bank_q2_fy27"))
    watch = next(i for i in out["items"] if i["key"] == "watch_out")
    assert "तुलना में कम है" in watch["detail"]
    assert "अधिक" not in watch["detail"]
    assert "पिछले वर्ष" in watch["detail"]  # no substring corruption of वर्ष
    # Verdict clause about Stage 3 no longer claims an increase; the unrelated growth clause stays.
    assert "एसेट्स में कमी" in out["overall_verdict"]
    assert "कंपनियों की वृद्धि मजबूत है" in out["overall_verdict"]
    # Correct YoY increase on deposits is untouched.
    growth = next(i for i in out["items"] if i["key"] == "growth")
    assert "16.8% अधिक है" in growth["detail"]
    assert out["grounding"]["direction_corrected"] is True
    assert out["grounding"]["source_direction_corrections"]


def test_english_stage3_reversal_is_corrected_and_true_statement_kept() -> None:
    src = _source("hdfc_bank_q2_fy27")
    bad = "HDB Financial gross Stage 3 assets of 2.43% were higher than the prior year [Page 23]."
    res = verify_qualitative_source_direction(bad, src, "en-IN")
    assert res["corrected"] is True
    assert "were lower than the prior year" in res["text"]
    good = "HDB Financial gross Stage 3 assets of 2.43% were significantly lower than the prior year [Page 23]."
    assert verify_qualitative_source_direction(good, src, "en-IN")["corrected"] is False


@pytest.mark.parametrize("lang,text,expect", [
    ("ta-IN", "HDB நிதி சேவையின் மொத்த Stage 3 சொத்துக்கள் 2.43%, இது முந்தைய ஆண்டை விட அதிகம் [Page 23].", "குறைவு"),
    ("te-IN", "HDB యొక్క స్థూల Stage 3 ఆస్తులు 2.43%, ఇది గత సంవత్సరం కంటే ఎక్కువ.", "తక్కువ"),
    ("bn-IN", "স্টেজ 3 সম্পদ 2.43%, যা আগের বছরের তুলনায় বেশি।", "কম"),
    ("mr-IN", "HDB चे स्टेज 3 ॲसेट्स 2.43% आहेत, जे मागील वर्षाच्या तुलनेत जास्त आहे.", "कमी"),
])
def test_indic_stage3_reversal_is_corrected(lang: str, text: str, expect: str) -> None:
    res = verify_qualitative_source_direction(text, _source("hdfc_bank_q2_fy27"), lang)
    assert res["corrected"] is True
    assert expect in res["text"]


def test_qualitative_direction_does_not_flip_unrelated_or_correct_claims() -> None:
    src = _source("hdfc_bank_q2_fy27")
    for text in (
        "Gross NPA 1.11% is lower than prior year.",
        "स्टैंडअलोन औसत जमा पिछले वर्ष की तुलना में 16.8% अधिक है [Page 3].",
        "HDB net interest margin of 8.2% improved year-on-year.",
    ):
        assert verify_qualitative_source_direction(text, src, "hi-IN")["text"] == text


def test_money_check_endpoint_corrects_cached_hindi_stage3_reversal(monkeypatch: pytest.MonkeyPatch) -> None:
    cached = json.loads(json.dumps(LIVE_HI_MONEY))
    monkeypatch.setattr(main.demo_cache, "get", lambda *a, **k: {**cached, "cached": True})
    monkeypatch.setattr(main, "is_money_check_localized", lambda *a, **k: True)
    client = TestClient(main.app)
    res = client.post("/api/money-check", json={"filing_id": "hdfc_bank_q2_fy27", "language_code": "hi-IN"})
    assert res.status_code == 200
    watch = next(i for i in res.json()["items"] if i["key"] == "watch_out")
    assert "कम है" in watch["detail"] and "अधिक" not in watch["detail"]


def test_ask_refine_corrects_stage3_reversal_from_filing_index() -> None:
    payload = {
        "filing_id": "hdfc_bank_q2_fy27",
        "language_code": "en-IN",
        "answer": "HDB Financial Services gross Stage 3 assets at 2.43% were higher than the prior year [Page 23].",
        "spoken_summary": "Stage 3 assets were higher than the prior year.",
        "citations": [{"page": 23, "chunk_id": "x", "score": 1.0, "snippet": "", "filing_id": "hdfc_bank_q2_fy27", "company": "HDFC Bank"}],
        "grounding": {"hallucination_free": True},
        "model": "sarvam-105b",
    }
    out = refine_ask_payload(payload, _index("hdfc_bank_q2_fy27"))
    assert "lower than the prior year" in out["answer"]


# --- 3a. Derived / invented totals ----------------------------------------------

MR_CONTEXT = (
    "Reliance Industries consolidated revenue ₹ 362,268 crore (+27.8% YoY); PAT ₹ 29,550 crore. "
    "Wipro revenue ₹ 22,309 crore; PAT ₹ 3,240 crore."
)


def test_marathi_invented_combined_total_is_detected() -> None:
    hits = detect_derived_totals("रिलायन्स आणि विप्रोचा एकत्रित महसूल ₹ 3,84,577 कोटी आहे.", MR_CONTEXT)
    assert hits and hits[0]["total"] == 384577.0
    assert sorted(hits[0]["components"]) == [22309.0, 362268.0]
    hits = detect_derived_totals("दोन्हींचा एकूण PAT ₹ 32,790 कोटी.", MR_CONTEXT)
    assert hits and hits[0]["total"] == 32790.0


def test_printed_figures_and_non_total_sentences_are_not_flagged_as_derived() -> None:
    assert detect_derived_totals("रिलायन्सचा महसूल ₹ 3,62,268 कोटी आहे.", MR_CONTEXT) == []
    assert detect_derived_totals("एकूण 3 कंपन्या", MR_CONTEXT) == []
    # A printed total that happens to be a sum is grounded and left alone.
    ctx = MR_CONTEXT + " Total income ₹ 3,84,577 crore."
    assert detect_derived_totals("Total income ₹ 3,84,577 crore.", ctx) == []


def test_ask_refine_marks_invented_total_ungrounded() -> None:
    idx = _index("reliance_q2_fy27")
    payload = {
        "filing_id": "reliance_q2_fy27",
        "language_code": "mr-IN",
        "answer": "रिलायन्सचा महसूल ₹ 3,62,268 कोटी आणि PAT ₹ 29,550 कोटी आहे [Page 1].",
        "spoken_summary": "दोन्हींची एकूण बेरीज ₹ 3,91,818 कोटी आहे.",
        "citations": [],
        "grounding": {"hallucination_free": True, "ungrounded_numbers": []},
        "model": "sarvam-105b",
    }
    out = refine_ask_payload(payload, idx)
    assert out["grounding"]["hallucination_free"] is False
    assert out["grounding"]["derived_totals"][0]["total"] == 391818.0


def test_compare_refine_marks_invented_total_ungrounded_with_context() -> None:
    payload = {
        "filing_ids": ["reliance_q2_fy27", "wipro_q2_fy27"],
        "question": "महसूल तुलना",
        "language_code": "mr-IN",
        "answer": "रिलायन्स आणि विप्रोचा एकत्रित महसूल ₹ 3,84,577 कोटी आहे.",
        "spoken_summary": "तुलना",
        "grounding": {"hallucination_free": True},
    }
    out = refine_compare_payload(payload, MR_CONTEXT)
    assert out["grounding"]["hallucination_free"] is False
    assert out["grounding"]["derived_totals"]


# --- 3b. Mixed YoY / QoQ Compare guard ------------------------------------------

def test_compare_row_mixing_yoy_label_with_qoq_cell_is_surfaced() -> None:
    answer = (
        "| Metric | HDFC Bank | ICICI Bank |\n| --- | --- | --- |\n"
        "| PAT YoY Growth | +4.7% | +2.2% QoQ |"
    )
    issues = detect_compare_period_mismatch(answer, ["HDFC Bank", "ICICI Bank"])
    assert issues and issues[0]["where"] == "table"
    out = apply_compare_period_guard({"answer": answer, "language_code": "hi-IN",
                                      "filing_ids": ["hdfc_bank_q2_fy27", "icici_bank_q2_fy27"], "grounding": {}})
    assert out["grounding"]["period_mismatch"] is True
    assert "अवधि बेमेल" in out["answer"]


def test_compare_cells_with_different_bases_and_prose_mix_are_surfaced() -> None:
    table = "| Metric | HDFC Bank | ICICI Bank |\n| --- | --- | --- |\n| PAT Growth | +4.7% YoY | +2.2% QoQ |"
    assert detect_compare_period_mismatch(table, ["HDFC Bank", "ICICI Bank"])
    prose = "HDFC Bank PAT grew 4.7% YoY while ICICI Bank PAT grew 2.0% QoQ."
    assert detect_compare_period_mismatch(prose, ["HDFC Bank", "ICICI Bank"])


def test_aligned_compare_and_single_company_yoy_qoq_are_not_flagged() -> None:
    ok = (
        "HDFC Bank PAT grew 4.7% YoY and 2.0% QoQ.\n\n"
        "| Metric | HDFC Bank | ICICI Bank |\n| --- | --- | --- |\n"
        "| PAT YoY Growth | +4.7% | +20.1% |"
    )
    assert detect_compare_period_mismatch(ok, ["HDFC Bank", "ICICI Bank"]) == []
    out = refine_compare_payload(json.loads(json.dumps(LIVE_HI_COMPARE)))
    assert not (out.get("grounding") or {}).get("period_mismatch")
    assert "अवधि बेमेल" not in out["answer"]


# --- 4. Indic bn -> localized crore ---------------------------------------------

def test_tamil_ask_bn_is_normalized_to_localized_crore() -> None:
    out = normalize_indic_billion_units(
        "நிகர வட்டி வருமானம் ₹ 346.2 bn ஆக இருந்தது, நிகர லாபம் ₹ 195.1 bn.", "ta-IN"
    )
    assert "₹ 34,620 கோடி" in out and "(346.2)" not in out
    assert "₹ 19,510 கோடி" in out and "(195.1)" not in out
    assert "bn" not in out


def test_hindi_billion_grouping_is_indian_style() -> None:
    from backend.rag import normalize_hindi_billion_units
    assert normalize_hindi_billion_units("औसत जमा ₹ 31,664 bn") == "औसत जमा ₹31,66,400 करोड़"


def test_ask_refine_tamil_live_answer_uses_localized_crore() -> None:
    payload = {
        "filing_id": "hdfc_bank_q2_fy27",
        "language_code": "ta-IN",
        "answer": "HDFC வங்கியின் Q2 FY27 நிகர வட்டி வருமானம் ₹ 346.2 bn ஆக இருந்தது [Page 4].",
        "spoken_summary": "நிகர வட்டி வருமானம் ₹ 346.2 bn.",
        "citations": [],
        "grounding": {"hallucination_free": True},
        "model": "sarvam-105b",
    }
    out = refine_ask_payload(payload, _index("hdfc_bank_q2_fy27"))
    assert "கோடி" in out["answer"] and "bn" not in out["answer"]
    assert "கோடி" in out["spoken_summary"]


def test_scorecard_indic_english_crore_words_localized() -> None:
    payload = {
        "language_code": "ta-IN",
        "overall_verdict": "வருவாய் ₹ 60,878 crore.",
        "items": [{"key": "growth", "metric": "₹ 5 lakh", "detail": "லாபம் ₹ 9,015 crores [Page 1]."}],
    }
    out = verify_scorecard_direction(payload)
    blob = json.dumps(out, ensure_ascii=False)
    assert not LATIN_UNIT_RE.search(blob)
    assert "கோடி" in blob and "லட்சம்" in blob


# --- 5. Review fixes: false-positive guards ---------------------------------------

def _full_source(filing_id: str) -> str:
    from backend.rag import filing_source_text
    return filing_source_text(_index(filing_id))


@pytest.mark.parametrize("fid,lang,text", [
    # "Q2"/"2Q"/"FY27" digits must not link to a fact whose value came from "O2C" or "2Q".
    ("reliance_q2_fy27", "en-IN", "Reliance Q2 FY27 PAT declined versus the prior year."),
    ("reliance_q2_fy27", "en-IN", "In Q2 FY27, domestic polymer demand declined by 3.5% Y-o-Y."),
    ("reliance_q2_fy27", "hi-IN", "Q2 FY27 में घरेलू पॉलीमर मांग पिछले वर्ष की तुलना में 3.5% कम रही।"),
    ("reliance_q2_fy27", "en-IN", "KG D6 2Q FY27 revenue is lower by 0.6% Y-o-Y."),
    # Calendar year 2026 must not act as a metric value.
    ("icici_bank_q2_fy27", "en-IN", "As of September 30, 2026, gross NPA ratio was lower than the previous year."),
    # QoQ "up by 0.5%" must not be read as the YoY direction of the 16.5% margin.
    ("wipro_q2_fy27", "en-IN", "IT services operating margin was up by 0.5% QoQ compared with the previous quarter."),
    ("wipro_q2_fy27", "en-IN", "Operating margin rose 0.5% sequentially from the previous quarter to 16.5%."),
    # Stage 3 compared with another stage, not with the prior year.
    ("hdfc_bank_q2_fy27", "en-IN", "HDB Stage 3 assets are higher than Stage 2 assets."),
    # Negation must not be inverted.
    ("hdfc_bank_q2_fy27", "en-IN", "Gross Stage 3 assets at 2.43% were not higher than the prior year."),
    ("hdfc_bank_q2_fy27", "hi-IN", "HDB स्टेज 3 एसेट्स 2.43% पर हैं, पिछले वर्ष से अधिक नहीं।"),
])
def test_review_direction_checker_does_not_flip_correct_or_unrelated_claims(fid: str, lang: str, text: str) -> None:
    res = verify_qualitative_source_direction(text, _full_source(fid), lang)
    assert res["text"] == text
    assert res["corrected"] is False


def test_review_indic_direction_stem_does_not_swallow_longer_words() -> None:
    src = _full_source("hdfc_bank_q2_fy27")
    for text in (
        "HDB का नेट इंटरेस्ट मार्जिन 8.2% रहा, जो पिछले वर्ष की तुलना में कमजोर नहीं, बल्कि स्थिर है।",
        "पिछले वर्ष की तुलना में HDB स्टेज 3 एसेट्स की गुणवत्ता कमजोर हुई।",
    ):
        assert verify_qualitative_source_direction(text, src, "hi-IN")["text"] == text


def test_review_stage3_reversal_still_corrected_after_guards() -> None:
    src = _full_source("hdfc_bank_q2_fy27")
    res = verify_qualitative_source_direction(
        "HDB Financial gross Stage 3 assets of 2.43% were higher than the prior year [Page 23].", src, "en-IN"
    )
    assert res["corrected"] is True and "were lower than the prior year" in res["text"]
    res = verify_qualitative_source_direction(
        "স্টেজ 3 সম্পদ 2.43%, যা আগের বছরের তুলনায় বেশি।", src, "bn-IN"
    )
    assert res["corrected"] is True and "কম" in res["text"]


def test_review_printed_bn_figure_in_crore_is_not_an_invented_total() -> None:
    src = _full_source("hdfc_bank_q2_fy27")
    for text in (
        "HDFC Bank का कुल आय ₹ 34,620 करोड़ रही।",
        "Total income ₹ 34,620.0 crore.",
        "HDFC Bank total income ₹ 34,620 crore (346.2 bn).",
    ):
        assert detect_derived_totals(text, src) == [], text


def test_review_invented_total_still_detected_with_unit_equivalence() -> None:
    hits = detect_derived_totals("दोन्हींची एकूण बेरीज ₹ 3,91,818 कोटी आहे.", _full_source("reliance_q2_fy27"))
    assert hits and hits[0]["total"] == 391818.0


def test_review_same_company_yoy_and_qoq_is_not_a_period_mismatch() -> None:
    names = ["HDFC Bank", "ICICI Bank"]
    for answer in (
        "HDFC Bank PAT grew 4.7% YoY and 1.0% QoQ.",
        "HDFC Bank PAT grew 4.7% YoY and 1.0% QoQ, while ICICI Bank PAT grew 20.1% YoY and 2.2% QoQ.",
        "| Metric | HDFC Bank | ICICI Bank |\n| --- | --- | --- |\n| PAT growth (YoY / QoQ) | +4.7% / +1.0% | +20.1% / +2.2% |",
        "| Metric | HDFC Bank | ICICI Bank |\n| --- | --- | --- |\n| PAT growth | +4.7% YoY, +1.0% QoQ | +20.1% YoY, +2.2% QoQ |",
    ):
        assert detect_compare_period_mismatch(answer, names) == [], answer
        assert detect_compare_period_mismatch(answer, []) == [], answer
    # Real cross-company mix is still surfaced.
    assert detect_compare_period_mismatch("HDFC Bank PAT grew 4.7% YoY while ICICI Bank PAT grew 2.0% QoQ.", names)
    assert detect_compare_period_mismatch(
        "| Metric | HDFC Bank | ICICI Bank |\n| --- | --- | --- |\n| PAT Growth | +4.7% YoY | +2.2% QoQ |", names
    )


def test_review_tamil_crore_with_bn_echo_is_not_duplicated() -> None:
    out = normalize_indic_billion_units("நிகர வட்டி வருமானம் ₹ 34,620 கோடி (346.2 bn) [Page 4].", "ta-IN")
    assert out.count("34,620") == 1, out
    assert "bn" not in out


def test_review_cr_abbreviation_only_localized_after_a_number() -> None:
    assert localize_indic_unit_words("PAT ₹ 3,240 Cr. Next", "hi-IN") == "PAT ₹ 3,240 करोड़. Next"
    assert localize_indic_unit_words("Rated cr. 5 by agency", "hi-IN") == "Rated cr. 5 by agency"
    assert "cr." in prepare_speech_text("Rated cr. 5 by agency", "te-IN")
