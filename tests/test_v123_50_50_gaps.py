"""Bhav v12.3 regression tests for the 50/50 gap-closure pass.

Gap 1 Compare unit/scale + Hindi/Telugu/Marathi/English fixes, Gap 2 direction checker,
Gap 3 Hindi/Indic KPI pinning + crore dedupe + bn-to-crore grounding, Gap 4 live cache
TTL/version + long PDF extra pages, and the localized directionCorrected badge.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import time
from pathlib import Path

import pytest

from backend import demo_cache as dc
from backend import main
from backend.ingest import parse_pdf_local
from backend.rag import (
    COMPARE_CACHE_SCHEMA_VERSION,
    FilingIndex,
    apply_direction_to_text_fields,
    check_numerical_direction,
    dedupe_crore_formatting,
    ensure_compare_markdown_table,
    ensure_kpi_summary_context,
    find_kpi_summary_chunks,
    get_golden_compare,
    is_kpi_context_query,
    localize_compare_table,
    normalize_hindi_billion_units,
    refine_compare_payload,
    verify_compare_unit_scale,
    verify_numeric_grounding,
    verify_red_flags_direction,
    verify_scorecard_direction,
)

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")
ALL_LANGS = [
    "en-IN", "hi-IN", "ta-IN", "te-IN", "kn-IN",
    "mr-IN", "bn-IN", "gu-IN", "ml-IN", "pa-IN", "od-IN",
]

HDFC_CONTEXT = "\n".join(
    (c["text"] + "\n" + "\n".join(c.get("tables_md") or []))
    for c in json.loads((ROOT / "data" / "index_cache" / "hdfc_bank_q2_fy27_vision.json").read_text(encoding="utf-8"))["chunks"]
    if c["page"] in (2, 3, 4)
)


# --- Gap 1: Compare -------------------------------------------------------------

def test_compare_cache_keys_are_versioned() -> None:
    key = dc.make_key("compare", ["hdfc_bank_q2_fy27", "icici_bank_q2_fy27"], "Compare PAT", "hi-IN")
    assert key.endswith("|v12 4")  # normalized schema version suffix (v12.4)
    ask_key = dc.make_key("ask", ["hdfc_bank_q2_fy27"], "PAT?", "hi-IN")
    assert COMPARE_CACHE_SCHEMA_VERSION not in ask_key.split("|")


def test_compare_failed_grounding_is_not_cacheable() -> None:
    base = {
        "answer": "| Metric | HDFC Bank | ICICI Bank |\n| --- | --- | --- |\n| PAT | ₹ 1,951 crore | ₹ 14,843 crore |",
        "model": "sarvam-105b",
        "language_code": "hi-IN",
    }
    bad = {**base, "grounding": {"hallucination_free": False}}
    good = {**base, "grounding": {"hallucination_free": True}}
    assert dc.is_valid_cacheable_response("compare", bad, "hi-IN") is False
    assert dc.is_valid_cacheable_response("compare", good, "hi-IN") is True


def test_hdfc_pat_10x_slip_corrected_from_bn_table() -> None:
    res = verify_compare_unit_scale("| PAT | ₹ 1,951 crore | ₹ 14,843 crore |", HDFC_CONTEXT)
    assert res["corrected"] is True
    assert "₹ 19,510 crore" in res["text"]
    assert "1,951" not in res["text"]


def test_hdfc_hindi_pat_10x_slip_keeps_crore_in_hindi() -> None:
    res = verify_compare_unit_scale("HDFC Bank का PAT ₹ 1,951 करोड़ रहा।", HDFC_CONTEXT)
    assert "₹ 19,510 करोड़" in res["text"]
    assert "crore" not in res["text"]


def test_hdfc_pat_correct_value_untouched_and_paren_bn_detected() -> None:
    ok = verify_compare_unit_scale("| PAT | ₹ 19,510 crore | ₹ 14,843 crore |", HDFC_CONTEXT)
    assert ok["corrected"] is False and "19,510" in ok["text"]
    paren = verify_compare_unit_scale("Profit after tax ₹ 1,951 crore", "Profit after tax 195.1 (₹ bn)")
    assert "₹ 19,510 crore" in paren["text"]


def test_telugu_compare_without_table_gets_localized_table_with_prose_figures() -> None:
    prose = "HDFC Bank PAT ₹ 19,510 crore (+4.7%). ICICI Bank PAT ₹ 14,843 crore (+20.1%)."
    out = ensure_compare_markdown_table(prose, companies=["HDFC Bank", "ICICI Bank"], language_code="te-IN")
    rows = [ln for ln in out.split("\n") if ln.strip().startswith("|")]
    assert len(rows) >= 3
    assert "మెట్రిక్" in out
    assert "₹ 19,510 crore" in rows[-2] or "₹ 19,510 crore" in out.split("\n\n", 1)[1]
    table = out.split("\n\n", 1)[1]
    assert "₹ 14,843 crore" in table


def test_compare_table_labels_localized_for_hindi_and_marathi() -> None:
    table = (
        "| Metric | HDFC Bank | ICICI Bank |\n| --- | --- | --- |\n"
        "| Revenue | Not disclosed in excerpt | ₹ 25,339 crore |\n"
        "| Profit after tax (PAT) | ₹ 19,510 crore | ₹ 14,843 crore |"
    )
    hi = localize_compare_table(table, "hi-IN")
    assert "Metric" not in hi and "Not disclosed in excerpt" not in hi
    assert "मेट्रिक" in hi and "अंश में खुलासा नहीं" in hi
    mr = localize_compare_table(table, "mr-IN")
    assert "Not disclosed in excerpt" not in mr and "उताऱ्यात उघड केलेले नाही" in mr
    assert localize_compare_table(table, "en-IN") == table


def test_marathi_refine_localizes_table_and_does_not_invent_totals() -> None:
    payload = {
        "filing_ids": ["reliance_q2_fy27", "wipro_q2_fy27"],
        "question": "महसूल आणि PAT ची तुलना करा",
        "language_code": "mr-IN",
        "answer": (
            "| Metric | Reliance | Wipro |\n| --- | --- | --- |\n"
            "| Revenue | ₹ 2,50,000 crore | Not disclosed in excerpt |\n"
            "| PAT YoY Growth | +5.0% | +3.0% |"
        ),
        "spoken_summary": "तुलना",
        "grounding": {"hallucination_free": True},
    }
    out = refine_compare_payload(payload)
    assert "Not disclosed in excerpt" not in out["answer"]
    assert "Metric" not in out["answer"]
    # No summed / invented total appears.
    assert "एकूण" not in out["answer"]


def test_english_default_hdfc_icici_compare_matches_revenue_pat_question() -> None:
    q = "Compare headline revenue, profit after tax and YoY growth for HDFC Bank and ICICI Bank"
    golden = get_golden_compare(["hdfc_bank_q2_fy27", "icici_bank_q2_fy27"], q, "en-IN")
    assert golden is not None
    ans = golden["answer"]
    assert "Revenue / Net Interest Income" in ans
    assert "Profit after tax (PAT)" in ans
    assert "₹ 19,510 crore" in ans and "₹ 14,843 crore" in ans
    assert "₹ 1,951 crore" not in ans


def test_reliance_vs_wipro_yoy_row_direction_consistent() -> None:
    out = apply_direction_to_text_fields(
        {"answer": "Reliance PAT decreased to ₹ 20,000 crore from ₹ 18,000 crore.", "grounding": {}},
        ["answer"],
    )
    assert "increased to ₹ 20,000 crore" in out["answer"]
    assert out["grounding"]["direction_corrected"] is True


# --- Gap 2: direction checker ---------------------------------------------------

@pytest.mark.parametrize(
    "text,wrong,right",
    [
        ("Revenue fell by 5% to ₹ 110 crore from ₹ 100 crore.", "fell", "rose"),
        ("Revenue was down to ₹ 120 crore versus ₹ 100 crore last year.", "down", "up"),
        ("Sales were down to ₹ 80 crore vs ₹ 100 crore.", None, None),
        ("राजस्व घटकर ₹ 110 करोड़ रहा जबकि पिछले साल ₹ 100 करोड़ था।", "घटकर", "बढ़कर"),
        ("வருவாய் குறைந்து ₹ 110 கோடி ஆனது, கடந்த ஆண்டு ₹ 100 கோடி.", "குறைந்து", "அதிகரித்து"),
        ("கடந்த ஆண்டு ₹ 100 கோடியில் இருந்து ₹ 110 கோடியாக குறைந்தது.", "குறைந்தது", "அதிகரித்தது"),
    ],
)
def test_direction_new_phrasings(text: str, wrong: str | None, right: str | None) -> None:
    res = check_numerical_direction(text)
    if wrong is None:
        assert res["inconsistent"] is False and res["text"] == text
    else:
        assert res["inconsistent"] is True
        assert right in res["text"]


@pytest.mark.parametrize(
    "text",
    [
        "GNPA improved to 1.11% from 1.38%.",
        "Net NPA improved to 0.30% from 0.35%.",
        "Cost-to-income ratio improved to 39.1% from 40.2%.",
        "Attrition improved to 12.0% from 14.5%.",
        "Slippages improved to ₹ 5,000 crore from ₹ 6,000 crore.",
    ],
)
def test_lower_is_better_improvements_never_flipped(text: str) -> None:
    res = check_numerical_direction(text)
    assert res["text"] == text
    assert res["inconsistent"] is False


def test_lower_is_better_false_improvement_is_corrected() -> None:
    res = check_numerical_direction("GNPA improved to 1.50% from 1.38%.")
    assert "deteriorated" in res["text"]


def test_tcs_tone_words_follow_corrected_direction_without_touching_other_flags() -> None:
    payload = {
        "flags": [
            {"title": "Revenue Deceleration", "metric": "Revenue",
             "detail": "Revenue decreased to ₹ 60,000 crore from ₹ 55,000 crore."},
            {"title": "Margin decline", "metric": "Margin",
             "detail": "Operating margin declined to 20% from 22% due to a slowdown in demand."},
        ],
        "spoken_summary": "Revenue slowdown and margin decline.",
        "grounding": {"hallucination_free": True},
    }
    out = verify_red_flags_direction(payload)
    assert out["flags"][0]["title"] == "Revenue Acceleration"
    assert "increased to ₹ 60,000 crore" in out["flags"][0]["detail"]
    assert out["flags"][1]["title"] == "Margin decline"
    assert "slowdown in demand" in out["flags"][1]["detail"]
    assert "margin decline" in out["spoken_summary"]
    assert "slowdown" not in out["spoken_summary"].lower()
    assert out["grounding"]["direction_corrected"] is True


def test_scorecard_direction_marks_correction() -> None:
    payload = {
        "overall_verdict": "Profit decreased to ₹ 120 crore from ₹ 100 crore.",
        "spoken_summary": "Profit deceleration.",
        "items": [{"detail": "GNPA improved to 1.11% from 1.38%."}],
        "grounding": {},
    }
    out = verify_scorecard_direction(payload)
    assert "increased to ₹ 120 crore" in out["overall_verdict"]
    assert "acceleration" in out["spoken_summary"].lower()
    assert out["items"][0]["detail"] == "GNPA improved to 1.11% from 1.38%."
    assert out["grounding"]["direction_corrected"] is True


# --- Gap 3: Indic KPI pinning + crore dedupe + grounding -------------------------

@pytest.mark.parametrize(
    "question",
    [
        "HDFC बैंक का नेट इंटरेस्ट इनकम और PAT क्या रहा?",
        "HDFC வங்கியின் நிகர வட்டி வருமானம் மற்றும் நிகர லாபம் என்ன?",
        "HDFC బ్యాంక్ నికర వడ్డీ ఆదాయం మరియు నికర లాభం ఎంత?",
        "HDFC ব্যাংকের নিট সুদ আয় এবং লাভ কত?",
        "HDFC Bank net interest income and PAT?",
    ],
)
def test_indic_nii_questions_pin_hdfc_page_4(question: str) -> None:
    import asyncio

    idx = asyncio.run(main._get_index("hdfc_bank_q2_fy27"))
    assert is_kpi_context_query(question)
    assert [c.page for c in find_kpi_summary_chunks(idx, question)] == [4]
    base = idx.retrieve(question, top_k=4)
    pinned = ensure_kpi_summary_context(question, base, idx)
    assert 4 in [c.page for c, _ in pinned]


def test_dedupe_crore_formatting() -> None:
    assert dedupe_crore_formatting("₹ 19,500 करोड़ (₹19,500 करोड़ (195.1))") == "₹ 19,500 करोड़ (195.1)"
    assert dedupe_crore_formatting("₹ 19,500 करोड़ (₹19,500 करोड़)") == "₹ 19,500 करोड़"
    assert normalize_hindi_billion_units("₹ 195.1 bn") == "₹19,510 करोड़ (195.1)"


def test_grounding_accepts_bn_to_crore_but_rejects_10x_and_crore_only_100x() -> None:
    assert verify_numeric_grounding("₹ 19,510 करोड़", "Profit after tax 195.1 (₹ bn)")["hallucination_free"] is True
    assert verify_numeric_grounding(
        "HDFC PAT ₹ 19,510 crore", "| P&L (₹ bn) | Q2 FY26 |\n| Profit after tax | 186.4 | 190.6 | 195.1 |"
    )["hallucination_free"] is True
    assert verify_numeric_grounding("HDFC PAT ₹ 1,951 करोड़", "Profit after tax 195.1 (₹ bn)")["hallucination_free"] is False
    assert verify_numeric_grounding(
        "PAT ₹ 7,777 crore", "Profit after tax 195.1 crore; revenue 77.77 crore"
    )["hallucination_free"] is False


# --- Gap 4: live cache TTL + long PDFs ------------------------------------------

def test_live_cache_freshness_schema_and_ttl() -> None:
    assert main.LIVE_CACHE_TTL_SECONDS == 6 * 3600
    fresh = {"cache_schema_version": main.LIVE_CACHE_SCHEMA_VERSION, "cached_at": time.time() - 60}
    assert main._live_cache_entry_fresh(fresh) is True
    assert main._live_cache_entry_fresh({"cached_at": time.time()}) is False  # pre-v12.3 entry
    assert main._live_cache_entry_fresh(
        {"cache_schema_version": main.LIVE_CACHE_SCHEMA_VERSION, "cached_at": time.time() - 7 * 3600}
    ) is False
    assert main._live_cache_entry_fresh(None) is False


def _make_pdf(path: Path, pages: int, later: dict[int, str]) -> None:
    import pymupdf

    doc = pymupdf.open()
    for i in range(1, pages + 1):
        page = doc.new_page()
        page.insert_text((72, 72), later.get(i, f"Narrative discussion page {i}"))
    doc.save(path)
    doc.close()


def test_long_pdf_keeps_first_60_plus_key_later_pages_with_original_numbers(tmp_path: Path) -> None:
    import pymupdf

    src = tmp_path / "long.pdf"
    _make_pdf(src, 120, {
        75: "Standalone Financial Results for the quarter",
        90: "Consolidated Statement of Profit and Loss",
        101: "Segment reporting information",
        110: "Notes to the standalone financial statements",
    })
    trimmed, total, indexed, originals = main._cap_live_pdf_pages(src.read_bytes(), 60, 8)
    assert total == 120
    assert originals[:60] == list(range(1, 61))
    assert originals[60:] == [75, 90, 101, 110]
    assert indexed == 64
    stored = tmp_path / "stored.pdf"
    stored.write_bytes(trimmed)
    assert pymupdf.open(stored).page_count == 64
    parsed = parse_pdf_local(stored, "live_test", extract_tables=False, original_page_numbers=originals)
    pages = sorted({c.page for c in parsed.chunks})
    assert 75 in pages and 110 in pages and 61 not in pages
    assert parsed.num_pages == 110


def test_long_pdf_extra_pages_capped_at_eight(tmp_path: Path) -> None:
    src = tmp_path / "long.pdf"
    _make_pdf(src, 100, {i: "Segment results" for i in range(61, 101)})
    _, _, indexed, originals = main._cap_live_pdf_pages(src.read_bytes(), 60, 8)
    assert indexed == 68 and originals[60:] == list(range(61, 69))


def test_live_page_map_roundtrip_and_reload_restores_original_pages(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import asyncio

    monkeypatch.setattr(main, "LIVE_FILINGS_DIR", tmp_path)
    main._LIVE_PAGE_MAPS.pop("live_v123test", None)
    originals = list(range(1, 61)) + [75, 90]
    src = tmp_path / "src.pdf"
    _make_pdf(src, 95, {75: "Standalone Financial Results", 90: "Segment reporting"})
    trimmed, _, _, sel = main._cap_live_pdf_pages(src.read_bytes(), 60, 8)
    assert sel == originals
    (tmp_path / "live_v123test.pdf").write_bytes(trimmed)
    main._store_live_page_map("live_v123test", originals)
    main._LIVE_PAGE_MAPS.pop("live_v123test", None)  # simulate restart
    assert main._resolve_stored_page("live_v123test", 75) == 61
    assert main._resolve_stored_page("live_v123test", 90) == 62
    assert main._resolve_stored_page("live_v123test", 70) is None
    main._INDEX_CACHE.pop("live_v123test", None)
    idx = asyncio.run(main._get_index("live_v123test"))
    assert 75 in {c.page for c in idx.chunks}
    main._INDEX_CACHE.pop("live_v123test", None)
    main._LIVE_PAGE_MAPS.pop("live_v123test", None)


# --- directionCorrected badge localized in all 11 languages ---------------------

@pytest.mark.skipif(NODE is None, reason="node not installed")
def test_direction_corrected_badge_localized_in_all_11_languages() -> None:
    script = r'''
const fs = require("fs");
const vm = require("vm");
const src = fs.readFileSync(process.argv[1], "utf8");
const document = { readyState: "complete", documentElement: { lang: "", dataset: {} },
  querySelectorAll() { return []; }, getElementById() { return null; }, addEventListener() {} };
const window = { localStorage: { getItem() { return null; }, setItem() {} }, dispatchEvent() {}, addEventListener() {} };
const ctx = { window, document, CustomEvent: function () {}, console };
window.window = window;
vm.createContext(ctx);
vm.runInContext(src, ctx);
const out = {};
for (const lang of ctx.window.BhavI18n.SUPPORTED_LANGUAGES.map((l) => l.code)) {
  out[lang] = ctx.window.BhavI18n.t("meta.directionCorrected", lang);
}
process.stdout.write(JSON.stringify(out));
'''
    res = subprocess.run([NODE, "-e", script, str(ROOT / "frontend" / "i18n.js")], capture_output=True, text=True, timeout=30)
    assert res.returncode == 0, res.stderr
    table = json.loads(res.stdout)
    assert set(table) == set(ALL_LANGS)
    english = table["en-IN"]
    assert english == "Direction corrected · figures verified"
    for lang in ALL_LANGS:
        val = table[lang]
        assert val and val != "meta.directionCorrected"
        if lang != "en-IN":
            assert val != english, lang
    app_js = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    assert 'i18nT("meta.directionCorrected"' in app_js
    assert "meta-direction-corrected" in app_js
