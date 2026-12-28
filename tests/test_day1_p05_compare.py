"""Bhav Day-1 Phase 1 P0.5: Compare NPA alignment, disclosed table cells, takeaway, UX."""

from __future__ import annotations

import json
from pathlib import Path

from backend.rag import (
    align_compare_npa_text,
    build_compare_takeaway,
    refine_compare_payload,
)
from backend.sarvam_client import SUPPORTED_LANGUAGES

ROOT = Path(__file__).resolve().parent.parent
IDS = ["hdfc_bank_q2_fy27", "icici_bank_q2_fy27"]


def _pages(fid: str) -> dict[int, str]:
    raw = json.loads((ROOT / "data" / "index_cache" / f"{fid}_vision.json").read_text(encoding="utf-8"))
    out: dict[int, str] = {}
    for chunk in raw["chunks"]:
        page = int(chunk["page"])
        out[page] = out.get(page, "") + "\n" + (chunk.get("text") or "") + "\n" + "\n".join(chunk.get("tables_md") or [])
    return out


SOURCES = {fid: _pages(fid) for fid in IDS}


def test_hindi_spoken_summary_compares_gross_with_gross():
    spoken = "HDFC Bank का सकल NPA 1.11% है, जबकि ICICI Bank का शुद्ध NPA 0.30% है।"
    fixed = align_compare_npa_text(spoken, IDS, SOURCES)
    assert "1.20%" in fixed
    assert "0.30%" not in fixed
    assert "सकल NPA" in fixed
    assert "शुद्ध NPA" not in fixed


def test_tamil_spoken_summary_compares_gross_with_gross():
    spoken = "HDFC Bank மொத்த NPA 1.11% ஆக உள்ளது, ஆனால் ICICI Bank நிகர NPA 0.30% ஆக உள்ளது."
    fixed = align_compare_npa_text(spoken, IDS, SOURCES)
    assert "1.20%" in fixed
    assert "0.30%" not in fixed
    assert "மொத்த NPA" in fixed
    assert "நிகர NPA" not in fixed


def test_already_aligned_npa_summary_is_unchanged():
    spoken = (
        "HDFC Bank Gross NPA 1.11% and Net NPA 0.37%. "
        "ICICI Bank Gross NPA 1.20% and Net NPA 0.30%."
    )
    assert align_compare_npa_text(spoken, IDS, SOURCES) == spoken


def test_compare_table_fills_disclosed_pat_growth_and_gnpa():
    answer = (
        "HDFC Bank profit ₹ 19,510 crore. ICICI Bank profit growth 20.1%.\n\n"
        "| Metric | HDFC Bank | ICICI Bank |\n"
        "| --- | --- | --- |\n"
        "| Profit after tax | ₹ 19,510 crore [HDFC Bank, Page 4] | Not disclosed in excerpt |\n"
        "| Profit after tax YoY growth | Not disclosed in excerpt | 20.1% [ICICI Bank, Page 1] |\n"
        "| Gross NPA (GNPA) ratio | 1.11% [HDFC Bank, Page 2] | Not disclosed in excerpt |\n"
    )
    out = refine_compare_payload(
        {
            "filing_ids": IDS,
            "question": "Compare profit after tax and growth",
            "language_code": "en-IN",
            "answer": answer,
            "spoken_summary": "ICICI profit growth 20.1%. HDFC Bank Gross NPA 1.11% while ICICI Bank Net NPA 0.30%.",
        },
        "",
        SOURCES,
    )
    table = out["answer"]
    assert "Not disclosed in excerpt" not in table
    assert "₹ 14,843 crore" in table
    assert "+4.7%" in table
    assert "₹ 19,510 crore" in table
    assert "1.20%" in table
    assert "1.20%" in out["spoken_summary"]
    assert "Net NPA 0.30%" not in out["spoken_summary"]


def test_golden_english_compare_keeps_hdfc_pat_yoy_beside_amount():
    out = refine_compare_payload(
        {
            "filing_ids": IDS,
            "question": "Compare Q2 FY27 headline revenue, profit after tax, and YoY growth across these companies in a clean table.",
            "language_code": "en-IN",
            "answer": "placeholder",
            "spoken_summary": "placeholder",
        },
        "",
        SOURCES,
    )
    assert "₹ 19,510 crore" in out["answer"]
    assert "+4.7%" in out["answer"]
    assert "Not disclosed in excerpt" not in out["answer"]


def test_cached_golden_compare_entries_do_not_hide_disclosed_figures():
    cache = json.loads((ROOT / "data" / "demo_cache.json").read_text(encoding="utf-8"))
    seen = 0
    for entry in cache["entries"]:
        if entry.get("endpoint") != "compare":
            continue
        if sorted(entry.get("filing_ids") or []) != sorted(IDS):
            continue
        resp = dict(entry.get("response") or {})
        resp.setdefault("filing_ids", entry.get("filing_ids"))
        resp.setdefault("question", entry.get("question"))
        resp.setdefault("language_code", entry.get("language_code"))
        out = refine_compare_payload(resp, "", SOURCES)
        answer = out.get("answer") or ""
        if "Profit after tax" in answer or "PAT" in answer:
            assert "Not disclosed in excerpt" not in answer
        if "₹ 19,510" in answer or "19,510" in answer:
            assert "4.7%" in answer
        seen += 1
    assert seen >= 1


def test_takeaway_is_localized_for_all_eleven_languages():
    assert len(SUPPORTED_LANGUAGES) == 11
    for lang in SUPPORTED_LANGUAGES:
        text = build_compare_takeaway(IDS, SOURCES, lang)
        assert text.strip()
        assert text.count("\n") <= 1
        assert "19,510" in text
        assert "4.7%" in text
        assert "1.11%" in text and "1.20%" in text
        assert "0.37%" in text and "0.30%" in text
        lowered = text.lower()
        assert "buy" not in lowered and "sell" not in lowered
        out = refine_compare_payload(
            {
                "filing_ids": IDS,
                "question": "Compare profit after tax",
                "language_code": lang,
                "answer": "| Metric | HDFC Bank | ICICI Bank |\n| --- | --- | --- |\n| Profit after tax | ₹ 19,510 crore | ₹ 14,843 crore |\n",
                "spoken_summary": "summary",
            },
            "",
            SOURCES,
        )
        assert out.get("takeaway") == text or "19,510" in str(out.get("takeaway"))
        assert out.get("takeaway_label")


def test_frontend_compare_takeaway_image_and_citation_jump():
    app = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    css = (ROOT / "frontend" / "styles.css").read_text(encoding="utf-8")
    assert "compare-takeaway" in app
    assert "data.takeaway" in app
    assert "preferredCompareCitation" in app
    assert "img.src = data.image_url" not in app
    assert "imageUrl" in app
    assert ".compare-takeaway" in css
    assert 'img[src="undefined"]' in css


def test_localized_generic_yoy_row_is_filled_for_hdfc():
    answer = (
        "| मेट्रिक | HDFC Bank | ICICI Bank |\n"
        "| --- | --- | --- |\n"
        "| कर पश्चात लाभ (PAT) | ₹ 19,510 करोड़ [HDFC Bank, Page 4] | ₹ 14,843 करोड़ [ICICI Bank, Page 1] |\n"
        "| साल-दर-साल वृद्धि | अंश में खुलासा नहीं | 20.1% |\n"
    )
    out = refine_compare_payload(
        {
            "filing_ids": IDS,
            "question": "Compare Q2 FY27 headline revenue, profit after tax, and YoY growth across these companies in a clean table.",
            "language_code": "hi-IN",
            "answer": answer,
            "spoken_summary": "Side-by-side comparison across HDFC Bank, ICICI Bank.",
            "model": "offline-extractive",
        },
        "",
        SOURCES,
    )
    assert "अंश में खुलासा नहीं" not in out["answer"]
    assert "+4.7%" in out["answer"]
    assert "19,510" in out["answer"]
    assert not str(out["spoken_summary"]).startswith("Side-by-side comparison across")
    assert "4.7%" in out["spoken_summary"]


def test_wrong_indic_pat_amounts_are_restored_and_gnpa_row_added():
    answer = (
        "| அளவீடு | HDFC Bank | ICICI Bank |\n"
        "| --- | --- | --- |\n"
        "| வரிக்குப் பின் லாபம் (PAT) | ₹ 195; +4.7% YoY [HDFC Bank, Page 4] | ₹ 946 கோடி; +20.1% YoY [ICICI Bank, Page 1] |\n"
    )
    out = refine_compare_payload(
        {
            "filing_ids": IDS,
            "question": "Compare HDFC Bank and ICICI Bank Gross NPA and NII in Q2 FY27",
            "language_code": "ta-IN",
            "answer": answer,
            "spoken_summary": "Side-by-side comparison across HDFC Bank, ICICI Bank.",
            "model": "offline-extractive",
        },
        "",
        SOURCES,
    )
    assert "19,510" in out["answer"]
    assert "14,843" in out["answer"]
    assert "₹ 946" not in out["answer"]
    assert "1.11%" in out["answer"] and "1.20%" in out["answer"]
