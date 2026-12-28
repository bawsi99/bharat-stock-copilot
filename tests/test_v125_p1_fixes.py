"""Bhav v12.5 Batch 2: P1 fixes from the live v12.4 audit."""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.ingest import DocumentChunk, ParsedFiling
from backend.instruments import NATIVE_COMPANY_ALIASES, search_instruments
from backend.main import app
from backend.rag import (
    COMPARE_MAX_TOKENS,
    FilingIndex,
    clean_scorecard_units,
    complete_truncated_compare_table,
    filing_source_text,
    label_trace_for_parser,
    question_asks_asset_quality,
    refine_compare_payload,
    refine_red_flags_payload,
    restore_usd_million_amounts,
    restore_rounded_crore_precision,
    restore_bn_precision,
    verify_qualitative_source_direction,
)

ROOT = Path(__file__).resolve().parent.parent
AUDIT = Path("/workspace/audit-v124")
client = TestClient(app)


def _index(filing_id: str) -> FilingIndex:
    raw = json.loads((ROOT / "data" / "index_cache" / f"{filing_id}_vision.json").read_text(encoding="utf-8"))
    chunks = [DocumentChunk(**c) for c in raw["chunks"]]
    return FilingIndex(ParsedFiling(
        filing_id=raw["filing_id"], title=raw["title"], source_path=raw.get("source_path", ""),
        num_pages=raw["num_pages"], parser=raw.get("parser", "sarvam-vision"), chunks=chunks,
    ))


def _pages(filing_id: str) -> dict[int, str]:
    pages: dict[int, str] = {}
    for chunk in _index(filing_id).chunks:
        pages[chunk.page] = (
            pages.get(chunk.page, "") + "\n" + (chunk.text or "") + "\n" + "\n".join(chunk.tables_md or [])
        )
    return pages


def _audit(name: str) -> dict:
    path = AUDIT / name
    if not path.exists():
        pytest.skip(f"audit fixture {name} is not on this machine")
    return json.loads(path.read_text(encoding="utf-8"))


# --- 1. Wipro USD million scaling ---------------------------------------------

def test_wipro_hindi_bookings_25_9_crore_dollars_restored_to_usd_millions() -> None:
    src = filing_source_text(_index("wipro_q2_fy27"))
    fixed = restore_usd_million_amounts("कुल बुकिंग 25.9 करोड़ डॉलर (22.9% की गिरावट)", src)
    assert "$2,595 million" in fixed
    assert "25.9" not in fixed
    assert "करोड़" not in fixed


@pytest.mark.parametrize("text, expected", [
    ("कुल बुकिंग 259.5 करोड़ डॉलर", "$2,595 million"),
    ("बुकिंग 25.8 करोड़ डॉलर", "$2,583.0 million"),
    ("बुकिंग 261.2 करोड़ डॉलर", "$2611.5 million"),
    ("लार्ज डील 6.7 करोड़ डॉलर", "$674 million"),
])
def test_usd_crore_dollar_forms_restore_the_printed_million_figure(text: str, expected: str) -> None:
    src = filing_source_text(_index("wipro_q2_fy27"))
    assert expected in restore_usd_million_amounts(text, src)


def test_rupee_crore_amounts_are_not_rewritten_as_usd() -> None:
    src = filing_source_text(_index("wipro_q2_fy27"))
    text = "शुद्ध लाभ ₹3,200.6 करोड़ और राजस्व ₹24,752.7 करोड़"
    assert restore_usd_million_amounts(text, src) == text


def test_wipro_hindi_scorecard_metric_no_longer_says_25_9_crore_dollars() -> None:
    payload = _audit("mc_wipro_q2_fy27_hi-IN.json")
    out = clean_scorecard_units(copy.deepcopy(payload), filing_source_text(_index("wipro_q2_fy27")))
    blob = json.dumps(out, ensure_ascii=False)
    assert "25.9 करोड़ डॉलर" not in blob
    assert "$2,595 million" in blob


# --- 2. Compare and citation accuracy -----------------------------------------

def test_compare_token_budget_is_large_enough_for_indic_tables() -> None:
    assert COMPARE_MAX_TOKENS >= 2000
    src = (ROOT / "backend" / "rag.py").read_text(encoding="utf-8")
    assert "max_tokens=COMPARE_MAX_TOKENS" in src
    compare_fn = src[src.find("async def compare_filings"):src.find("async def compare_filings") + 12000]
    assert "max_tokens=1100" not in compare_fn


def test_hindi_compare_truncated_mid_table_is_closed() -> None:
    payload = _audit("cmp_rel_wipro_hi.json")
    assert payload["answer"].rstrip().endswith("|  |") or "Reliance Industries |  |" in payload["answer"]
    sources = {fid: _pages(fid) for fid in payload["filing_ids"]}
    out = refine_compare_payload(copy.deepcopy(payload), "", sources)
    last = [ln for ln in out["answer"].splitlines() if ln.strip().startswith("|")][-1]
    assert last.strip().endswith("|")
    assert last.count("|") >= 4
    assert "[Reliance Industries, Page 1]" in last
    assert "33.8%" in last


def test_complete_compare_table_is_left_unchanged() -> None:
    table = (
        "| Metric | Reliance Industries | Wipro |\n"
        "|---|---|---|\n"
        "| PAT | ₹ 29,550 करोड़ [Reliance Industries, Page 1] | ₹ 3,200.6 करोड़ [Wipro, Page 8] |"
    )
    assert complete_truncated_compare_table(table, "hi-IN") == table


def test_tamil_compare_question_is_recognised_as_asset_quality() -> None:
    assert question_asks_asset_quality("நிகர லாபம் மற்றும் மொத்த வாராக்கடன் ஒப்பிடுக")
    assert question_asks_asset_quality("Compare net profit and gross NPA")
    assert question_asks_asset_quality("शुद्ध लाभ और सकल एनपीए की तुलना करें")
    assert not question_asks_asset_quality("Compare revenue")


def test_tamil_compare_fills_icici_gnpa_from_the_filing_page() -> None:
    payload = _audit("cmp_hdfc_icici_ta.json")
    assert "வெளியிடப்படவில்லை" in payload["answer"]
    sources = {fid: _pages(fid) for fid in payload["filing_ids"]}
    out = refine_compare_payload(copy.deepcopy(payload), "", sources)
    gnpa_rows = [ln for ln in out["answer"].splitlines() if "GNPA" in ln and ln.strip().startswith("|") and "YoY" not in ln and "வளர்ச்சி" not in ln]
    assert gnpa_rows, out["answer"]
    assert "1.20%" in gnpa_rows[0]
    assert "[ICICI Bank, Page 3]" in gnpa_rows[0]
    assert "1.11%" in gnpa_rows[0]
    assert "ICICI Bank-இன் மொத்த வாராக்கடன் 1.20%" in out["answer"]
    assert any(c.get("filing_id") == "icici_bank_q2_fy27" and c.get("page") == 3 for c in out["citations"])


def test_icici_hindi_red_flags_fix_gnpa_reversal_and_provision_page() -> None:
    payload = _audit("rf_icici_bank_q2_fy27_hi-IN.json")
    out = refine_red_flags_payload(copy.deepcopy(payload), _pages("icici_bank_q2_fy27"))
    by_metric = {f["metric"]: f for f in out["flags"]}
    provision = next(f for f in out["flags"] if "1,283" in (f.get("metric") or "") or "1,283" in (f.get("detail") or ""))
    assert provision["page"] == 2
    assert "[Page 2]" in provision["detail"]
    assert "[Page 1]" not in provision["detail"]
    gnpa = next(f for f in out["flags"] if "1.20%" in (f.get("metric") or ""))
    assert "घटते" in gnpa["title"]
    assert "बढ़ते" not in gnpa["title"]
    assert "से कम" in gnpa["detail"]
    assert "से अधिक" not in gnpa["detail"]
    assert gnpa["page"] == 3
    assert by_metric  # payload still has flags


def test_reliance_hindi_red_flag_titles_match_their_details() -> None:
    payload = _audit("rf_reliance_q2_fy27_hi-IN.json")
    out = refine_red_flags_payload(copy.deepcopy(payload), _pages("reliance_q2_fy27"))
    ebitda = next(f for f in out["flags"] if "EBITDA Margin" in f["title"])
    assert "17.8% से घटकर 17.2%" in ebitda["title"]
    assert "17.2% से घटकर 17.2%" not in ebitda["title"]
    assert "YoY" in ebitda["title"]
    dscr = next(f for f in out["flags"] if "Debt Service Coverage" in f["title"])
    assert "QoQ improvement from 3.12x" in dscr["title"]
    assert "QoQ drop" not in dscr["title"]


# --- 3. Native-script company search ------------------------------------------

@pytest.mark.parametrize("query, symbol", [
    ("स्टेट बैंक", "SBIN"),
    ("टाटा मोटर्स", "TMCV"),
    ("இன்ஃபோசிஸ்", "INFY"),
    ("இன்ஃபோசிஸ்", "INFY"),
    ("ஹெச்டிஎஃப்சி வங்கி", "HDFCBANK"),
    ("రిలయన్స్", "RELIANCE"),
    ("উইপ্রো", "WIPRO"),
    ("એરટેલ", "BHARTIARTL"),
    ("ಟಿಸಿಎಸ್", "TCS"),
    ("ਜ਼ੋਮੈਟੋ", "ETERNAL"),
    ("ପେଟିଏମ", "PAYTM"),
    ("पेटीएम", "PAYTM"),
])
def test_native_script_company_search(query: str, symbol: str) -> None:
    hits = [row.get("symbol") for row in search_instruments(query, limit=8)]
    assert symbol in hits, (query, hits)


def test_tata_motors_native_search_includes_both_listed_entities() -> None:
    hits = [row.get("symbol") for row in search_instruments("टाटा मोटर्स", limit=8)]
    assert hits[:2] == ["TMCV", "TMPV"] or ("TMCV" in hits and "TMPV" in hits)


def test_native_alias_dictionary_covers_major_companies_and_ten_scripts() -> None:
    expected = {
        "SBIN", "TMCV", "INFY", "HDFCBANK", "ICICIBANK", "RELIANCE", "TCS", "WIPRO",
        "BHARTIARTL", "ITC", "LT", "BAJFINANCE", "KOTAKBANK", "AXISBANK", "MARUTI",
        "HINDUNILVR", "SUNPHARMA", "ADANIENT", "NTPC", "POWERGRID", "HCLTECH", "TECHM",
        "TITAN", "ASIANPAINT", "ETERNAL", "PAYTM",
    }
    assert expected <= set(NATIVE_COMPANY_ALIASES)
    ranges = {
        "devanagari": (0x0900, 0x097F),
        "bengali": (0x0980, 0x09FF),
        "gurmukhi": (0x0A00, 0x0A7F),
        "gujarati": (0x0A80, 0x0AFF),
        "odia": (0x0B00, 0x0B7F),
        "tamil": (0x0B80, 0x0BFF),
        "telugu": (0x0C00, 0x0C7F),
        "kannada": (0x0C80, 0x0CFF),
        "malayalam": (0x0D00, 0x0D7F),
    }
    for symbol, names in NATIVE_COMPANY_ALIASES.items():
        have = set()
        for name in names:
            for ch in name:
                code = ord(ch)
                for script, (lo, hi) in ranges.items():
                    if lo <= code <= hi:
                        have.add(script)
        assert set(ranges) <= have, (symbol, sorted(set(ranges) - have))


def test_instruments_search_endpoint_resolves_native_queries() -> None:
    for query, symbol in (("स्टेट बैंक", "SBIN"), ("टाटा मोटर्स", "TMCV"), ("இன்ஃபோசிஸ்", "INFY")):
        body = client.get("/api/instruments/search", params={"q": query}).json()
        symbols = [row.get("symbol") for row in body.get("results", body if isinstance(body, list) else [])]
        assert symbol in symbols, (query, body)


def test_english_ticker_search_still_works() -> None:
    hits = [row.get("symbol") for row in search_instruments("hdfc", limit=5)]
    assert "HDFCBANK" in hits


# --- 4. Mobile and i18n UI polish ---------------------------------------------

def test_mobile_css_wraps_suggestion_chips_and_spaces_language_picker() -> None:
    css = (ROOT / "frontend" / "styles.css").read_text(encoding="utf-8")
    assert "Bhav v12.5 P1" in css
    assert "flex-wrap: wrap" in css
    block = css[css.find("Bhav v12.5 P1"):]
    assert ".prompt-strip" in block
    assert "white-space: normal" in block
    assert ".home-lang-picker" in block


def test_mobile_hero_keeps_3d_cards_above_the_language_picker() -> None:
    js = (ROOT / "frontend" / "hero3d.js").read_text(encoding="utf-8")
    assert ".home-lang-picker" in js
    assert "bhav:languagechange" in js


def test_prism_and_loading_strings_are_localized_in_all_eleven_languages() -> None:
    i18n = (ROOT / "frontend" / "i18n.js").read_text(encoding="utf-8")
    app = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    assert "V125_EXTRA_TRANSLATIONS" in i18n
    langs = ["en-IN", "hi-IN", "ta-IN", "te-IN", "kn-IN", "mr-IN", "bn-IN", "gu-IN", "ml-IN", "pa-IN", "od-IN"]
    start = i18n.find("V125_EXTRA_TRANSLATIONS")
    chunk = i18n[start:i18n.find("Object.keys(V125_EXTRA_TRANSLATIONS)", start)]
    for lang in langs:
        assert f'"{lang}"' in chunk
    for key in ("prism.header", "prism.tone", "prism.risk", "loading.flags", "loading.compare", "loading.pageImage"):
        assert chunk.count(f'"{key}"') == 11, key
    assert 'i18nT("prism.header"' in app
    assert 'i18nT("loading.flags"' in app
    assert 'i18nT("loading.compare"' in app
    hindi = re.search(r'"hi-IN": \{(.*?)\n    \}', chunk, re.S)
    assert hindi and "खरीदने" in hindi.group(1)


# --- 5. Honest live-indexing trace labels -------------------------------------

def test_pymupdf_trace_does_not_claim_sarvam_vision() -> None:
    payload = {
        "pipeline_trace": [
            {"product": "Sarvam Vision", "detail": "Retrieved 7 filing chunk(s) across pages [3, 22]"},
            {"product": "Sarvam 105B", "detail": "Page-cited synthesis"},
        ]
    }
    out = label_trace_for_parser(copy.deepcopy(payload), "pymupdf")
    assert out["pipeline_trace"][0]["product"] == "PyMuPDF"
    assert out["pipeline_trace"][1]["product"] == "Sarvam 105B"
    assert out["parser"] == "pymupdf"
    assert "Sarvam Vision" not in json.dumps(out)


def test_mixed_compare_parsers_are_labelled_pymupdf_fallback() -> None:
    payload = {"pipeline_trace": [{"product": "Sarvam Vision", "detail": "Sarvam Vision extracted pages"}]}
    out = label_trace_for_parser(payload, ["sarvam-vision", "pymupdf"])
    assert out["pipeline_trace"][0]["product"] == "PyMuPDF fallback"
    assert "PyMuPDF fallback" in out["pipeline_trace"][0]["detail"]


def test_sarvam_vision_trace_is_unchanged_for_curated_filings() -> None:
    payload = {"pipeline_trace": [{"product": "Sarvam Vision", "detail": "Scanned pages"}]}
    out = label_trace_for_parser(copy.deepcopy(payload), "sarvam-vision")
    assert out["pipeline_trace"][0]["product"] == "Sarvam Vision"


def test_frontend_inspector_shows_pymupdf_label() -> None:
    app = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    assert "PyMuPDF" in app


# --- 6. README and benchmarks version -----------------------------------------

def test_readme_refreshed_to_v125_and_new_demo_video() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "New in v12.5" in readme
    assert "New in v12.2" not in readme
    assert "https://youtu.be/k-WLKwlmxBU" in readme
    assert "v-Ikyu2-WM8" not in readme
    assert "382+ passing pytest tests" not in readme
    assert re.search(r"\b\d{3}\+? passing pytest tests", readme)


def test_benchmarks_endpoint_reports_v125() -> None:
    body = client.get("/api/benchmarks").json()
    assert body["version"] == "v12.6"


# --- Review fixes after Batch 2 ------------------------------------------------

def test_rounded_crore_restore_requires_explicit_pat_context() -> None:
    src = filing_source_text(_index("hdfc_bank_q2_fy27"))
    for text in (
        "Total income ₹19,500 crore.",
        "The bank reported ₹19,500 crore.",
        "₹ 195 bn",
    ):
        assert restore_rounded_crore_precision(text, src) == text
        assert restore_bn_precision(text, src) == text
    assert restore_bn_precision("Profit after tax ₹ 195 bn", src) == "Profit after tax ₹ 195.1 bn"
    assert "19,510" in restore_rounded_crore_precision("स्टैंडअलोन बैंक का शुद्ध लाभ ₹19,500 करोड़", src)


def test_usd_million_candidates_ignore_subscriber_counts() -> None:
    from backend.rag import _usd_million_candidates

    rel = filing_source_text(_index("reliance_q2_fy27"))
    vals = {v for v, _ in _usd_million_candidates(rel)}
    assert 30.0 not in vals and 300.0 not in vals and 542.0 not in vals
    assert restore_usd_million_amounts("capex of 30 crore dollars", rel) == "capex of 30 crore dollars"
    assert restore_usd_million_amounts("खर्च 3 करोड़ डॉलर", rel) == "खर्च 3 करोड़ डॉलर"
    icici = filing_source_text(_index("icici_bank_q2_fy27"))
    assert restore_usd_million_amounts("खर्च 3 करोड़ डॉलर", icici) == "खर्च 3 करोड़ डॉलर"
    wipro = filing_source_text(_index("wipro_q2_fy27"))
    assert "$2,595 million" in restore_usd_million_amounts("कुल बुकिंग 25.9 करोड़ डॉलर", wipro)


def test_check_a_tip_leaves_pretax_and_operating_profit_growth() -> None:
    from backend.rag import ground_claim_parent_growth

    src = filing_source_text(_index("hdfc_bank_q2_fy27"))
    for text in (
        "Standalone profit before tax YoY growth was 16.1%",
        "Standalone operating profit YoY growth was 16.1%",
        "Standalone EBITDA YoY growth was 16.1%",
        "स्टैंडअलोन कर पूर्व लाभ YoY वृद्धि 16.1%",
    ):
        out = ground_claim_parent_growth(
            {"headline": text, "explanation": text, "actual_filing_fact": text},
            text,
            src,
            "HDFC Bank",
        )
        assert out["headline"] == text, out["headline"]
        assert not out["_fixes"]


def test_vague_important_that_is_not_rewritten_but_prior_year_significant_is() -> None:
    src = filing_source_text(_index("hdfc_bank_q2_fy27"))
    untouched = "बैंक के लिए यह महत्वपूर्ण है कि HDB के स्टेज 3 एसेट्स 2.43% पूर्व वर्ष की तुलना में रहे"
    res = verify_qualitative_source_direction(untouched, src, "hi-IN")
    assert res["text"] == untouched
    real = "HDB Financial Services के ग्रॉस स्टेज 3 एसेट्स 2.43% पर हैं जो पूर्व वर्ष की तुलना में महत्वपूर्ण है"
    fixed = verify_qualitative_source_direction(real, src, "hi-IN")
    assert "कम" in fixed["text"]
    assert "महत्वपूर्ण" not in fixed["text"]


def test_review_cleanup_aliases_and_tamil_gnpa_prose() -> None:
    from backend.instruments import NATIVE_COMPANY_ALIASES
    from backend.rag import _INDIC_BILLION_WORDS

    assert "ஹெச்சிஎல் டெக்" in NATIVE_COMPANY_ALIASES["HCLTECH"]
    assert "ஹெச்டிஎல் டெக்" not in NATIVE_COMPANY_ALIASES["HCLTECH"]
    assert "அब्ज" not in _INDIC_BILLION_WORDS
    payload = _audit("cmp_hdfc_icici_ta.json")
    sources = {fid: _pages(fid) for fid in payload["filing_ids"]}
    out = refine_compare_payload(copy.deepcopy(payload), "", sources)
    assert "ICICI Bank GNPA 1.20%" not in out["answer"]
    assert "ICICI Bank-இன் மொத்த வாராக்கடன் 1.20%" in out["answer"]
