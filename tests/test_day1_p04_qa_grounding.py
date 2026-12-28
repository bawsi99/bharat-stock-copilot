"""Bhav Day-1 Phase 1 P0.4: standalone PAT growth grounding and Gross vs Net NPA labels.

Parent profit-growth questions must lead with the filing's own standalone PAT YoY
(HDFC Bank: 4.7% on page 4), ahead of subsidiary pages. A Gross NPA percentage must
not be labeled Net NPA, and the reverse. Rates and pages are read from the filing.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

from backend.ingest import DocumentChunk, ParsedFiling
from backend.rag import (
    FilingIndex,
    _build_grounding_messages,
    answer_question,
    filing_source_text,
    fix_gross_vs_net_npa_labels,
    is_parent_profit_growth_query,
    pin_standalone_pnl_for_profit_growth,
    read_gross_and_net_npa,
    refine_ask_payload,
    standalone_pat_yoy_page,
    surface_parent_standalone_pat_yoy,
)
from backend.sarvam_client import SarvamClient

ROOT = Path(__file__).resolve().parent.parent


def _index(filing_id: str) -> FilingIndex:
    raw = json.loads((ROOT / "data" / "index_cache" / f"{filing_id}_vision.json").read_text(encoding="utf-8"))
    chunks = [DocumentChunk(**c) for c in raw["chunks"]]
    return FilingIndex(ParsedFiling(
        filing_id=raw["filing_id"], title=raw["title"], source_path=raw.get("source_path", ""),
        num_pages=raw["num_pages"], parser=raw.get("parser", "sarvam-vision"), chunks=chunks,
    ))


def _pages(retrieved) -> list[int]:
    return [chunk.page for chunk, _ in retrieved]


# --- 1. Parent profit-growth retrieval pins the standalone P&L --------------------

def test_hdfc_profit_growth_pins_standalone_page_ahead_of_subsidiaries() -> None:
    idx = _index("hdfc_bank_q2_fy27")
    assert standalone_pat_yoy_page(idx) == (4.7, 4)
    question = "How much did HDFC Bank profit grow?"
    raw = idx.retrieve(question, top_k=4)
    assert 4 not in _pages(raw)
    assert _pages(raw)[0] in {25, 26, 27}
    pinned = pin_standalone_pnl_for_profit_growth(question, raw, idx)
    pages = _pages(pinned)
    assert pages[0] == 4
    assert pages.index(4) < pages.index(25)
    assert pages.index(4) < pages.index(27)


def test_hindi_profit_growth_pins_standalone_page_ahead_of_subsidiaries() -> None:
    idx = _index("hdfc_bank_q2_fy27")
    question = "HDFC Bank का मुनाफा कितना बढ़ा?"
    raw = idx.retrieve(question, top_k=4)
    assert _pages(raw)[0] != 4
    pinned = pin_standalone_pnl_for_profit_growth(question, raw, idx)
    pages = _pages(pinned)
    assert pages[0] == 4
    assert pages.index(4) < pages.index(25)
    assert pages.index(4) < pages.index(27)


def test_profit_growth_cues_pin_page_4_across_english_hinglish_and_indic() -> None:
    idx = _index("hdfc_bank_q2_fy27")
    questions = (
        "PAT growth",
        "profit grow",
        "शुद्ध लाभ",
        "लाभ कितना बढ़ा",
        "நிகர லாபம்",
        "HDFC Bank ka munafa kitna badha?",
        "NII and PAT growth",
        "How much did revenue and profit grow?",
    )
    for question in questions:
        assert is_parent_profit_growth_query(question), question
        pages = _pages(pin_standalone_pnl_for_profit_growth(question, idx.retrieve(question, top_k=4), idx))
        assert pages[0] == 4, question


def test_subsidiary_and_non_pat_questions_do_not_pin_parent_pnl() -> None:
    idx = _index("hdfc_bank_q2_fy27")
    untouched = (
        "How much did HDFC Securities profit grow?",
        "How much did HDFC Life profit grow?",
        "How much did HDB profit grow?",
        "How much did operating profit grow?",
        "What was the consolidated profit growth?",
        "What was ex-treasury profit growth?",
        "What was HDFC Bank standalone PAT?",
        "What was HDFC Bank's standalone PAT in Q2 FY27?",
    )
    for question in untouched:
        assert is_parent_profit_growth_query(question) is False, question
        raw = idx.retrieve(question, top_k=4)
        pinned = pin_standalone_pnl_for_profit_growth(question, raw, idx)
        assert _pages(pinned) == _pages(raw), question


def test_filing_without_standalone_pat_yoy_is_not_pinned() -> None:
    idx = _index("icici_bank_q2_fy27")
    assert standalone_pat_yoy_page(idx) is None
    question = "How much did ICICI Bank profit grow?"
    assert is_parent_profit_growth_query(question) is True
    raw = idx.retrieve(question, top_k=4)
    assert _pages(pin_standalone_pnl_for_profit_growth(question, raw, idx)) == _pages(raw)


# --- 2. Post-grounding states the parent's standalone PAT YoY --------------------

def test_omitted_parent_pat_growth_is_prepended_once_from_the_filing() -> None:
    idx = _index("hdfc_bank_q2_fy27")
    question = "How much did HDFC Bank profit grow?"
    subsidiary = "HDFC Securities profit grew 26.1% YoY [Page 27] and HDB grew 34% [Page 25]."
    out, changed = surface_parent_standalone_pat_yoy(subsidiary, question, idx, "en-IN")
    assert changed is True
    assert out.startswith("Standalone HDFC Bank PAT grew 4.7% YoY [Page 4].")
    assert out.index("4.7%") < out.index("26.1%")
    again, changed_again = surface_parent_standalone_pat_yoy(out, question, idx, "en-IN")
    assert changed_again is False
    assert again == out


def test_hindi_profit_growth_answer_leads_with_standalone_pat() -> None:
    idx = _index("hdfc_bank_q2_fy27")
    question = "HDFC Bank का मुनाफा कितना बढ़ा?"
    out, changed = surface_parent_standalone_pat_yoy(
        "सहायक कंपनी का मुनाफा 26.1% बढ़ा [Page 27].",
        question,
        idx,
        "hi-IN",
    )
    assert changed is True
    assert out.startswith("स्टैंडअलोन HDFC Bank का PAT 4.7% YoY बढ़ा [Page 4]।")
    assert out.index("4.7%") < out.index("26.1%")
    assert "[Page 4]" in out


def test_pat_growth_fact_is_not_repeated_or_invented() -> None:
    idx = _index("hdfc_bank_q2_fy27")
    question = "How much did HDFC Bank profit grow?"
    already = "Standalone PAT grew 4.7% YoY [Page 4], while a subsidiary grew 26.1%."
    out, changed = surface_parent_standalone_pat_yoy(already, question, idx, "en-IN")
    assert changed is False
    assert out == already
    spelled = "Profit grew 4.7 percent year on year."
    out2, changed2 = surface_parent_standalone_pat_yoy(spelled, question, idx, "en-IN")
    assert changed2 is False
    assert out2 == spelled
    # A subsidiary question must not receive the parent figure.
    sub_q = "How much did HDFC Securities profit grow?"
    sub = "HDFC Securities profit grew 26.1% [Page 27]."
    out3, changed3 = surface_parent_standalone_pat_yoy(sub, sub_q, idx, "en-IN")
    assert changed3 is False
    assert "4.7%" not in out3
    empty = FilingIndex(ParsedFiling(
        filing_id="tiny_co", title="Tiny Co", source_path="", num_pages=0, parser="test", chunks=[],
    ))
    invented, invented_changed = surface_parent_standalone_pat_yoy(sub, question, empty, "en-IN")
    assert invented_changed is False
    assert invented == sub


def test_answer_question_grounds_profit_growth_and_prompts_page_4_first() -> None:
    idx = _index("hdfc_bank_q2_fy27")
    captured: dict[str, list] = {}

    class _Stub:
        is_configured = True

        async def chat_completion(self, messages, **kwargs):
            captured["messages"] = messages
            return SimpleNamespace(
                content=json.dumps({
                    "answer": "HDFC Securities profit grew 26.1% YoY [Page 27].",
                    "spoken_summary": "A subsidiary profit grew 26.1%.",
                    "cited_pages": [27],
                    "abstained": False,
                }),
                model="sarvam-105b",
            )

    question = "How much did HDFC Bank profit grow?"
    res = asyncio.run(answer_question(idx, question, language_code="en-IN", client=_Stub()))
    assert res.answer.startswith("Standalone HDFC Bank PAT grew 4.7% YoY [Page 4].")
    assert res.answer.index("4.7%") < res.answer.index("26.1%")
    assert res.abstained is False
    assert 4 in [c.page for c in res.citations]
    system = captured["messages"][0]["content"]
    user = captured["messages"][-1]["content"]
    assert "4.7%" in system and "Page 4" in system
    assert "Gross NPA" in system and "शुद्ध" in system
    assert "Respond in English (India)" in system
    assert user.index("[Page 4]") < user.index("[Page 25]")
    assert user.index("[Page 4]") < user.index("[Page 27]")


def test_answer_question_repairs_hindi_gross_npa_mislabeled_as_net() -> None:
    idx = _index("hdfc_bank_q2_fy27")

    class _Stub:
        is_configured = True

        async def chat_completion(self, messages, **kwargs):
            return SimpleNamespace(
                content=json.dumps({
                    "answer": "accha hai kya? 1.11% शुद्ध NPA है।",
                    "spoken_summary": "1.11% शुद्ध NPA।",
                    "cited_pages": [2],
                    "abstained": False,
                }, ensure_ascii=False),
                model="sarvam-105b",
            )

    res = asyncio.run(answer_question(idx, "accha hai kya", language_code="hi-IN", client=_Stub()))
    assert "1.11% सकल NPA" in res.answer
    assert "शुद्ध NPA" not in res.answer
    assert "0.37" not in res.answer
    assert "1.11% सकल NPA" in res.spoken_summary


def test_offline_profit_growth_answer_surfaces_standalone_pat() -> None:
    idx = _index("hdfc_bank_q2_fy27")
    res = asyncio.run(answer_question(
        idx,
        "How much did HDFC Bank profit grow?",
        language_code="en-IN",
        client=SarvamClient(api_key=""),
    ))
    assert "4.7%" in res.answer
    assert "[Page 4]" in res.answer
    assert res.abstained is False
    if "26.1%" in res.answer:
        assert res.answer.index("4.7%") < res.answer.index("26.1%")


def test_refine_ask_payload_applies_pat_lead_and_npa_repair() -> None:
    idx = _index("hdfc_bank_q2_fy27")
    payload = {
        "question": "How much did HDFC Bank profit grow?",
        "answer": "HDFC Securities profit grew 26.1% [Page 27].",
        "spoken_summary": "Subsidiary profit grew.",
        "citations": [{"page": 27, "filing_id": "hdfc_bank_q2_fy27"}],
        "language_code": "en-IN",
        "abstained": False,
    }
    out = refine_ask_payload(payload, idx)
    assert out["answer"].startswith("Standalone HDFC Bank PAT grew 4.7% YoY [Page 4].")
    assert 4 in [c["page"] for c in out["citations"]]
    # A second pass must not stack another copy of the fact.
    again = refine_ask_payload(out, idx)
    assert again["answer"] == out["answer"]
    assert again["answer"].count("4.7%") == 1

    npa = {
        "question": "accha hai kya",
        "answer": "1.11% शुद्ध NPA। Net NPA 0.37% ठीक है।",
        "spoken_summary": "1.11% Net NPA.",
        "citations": [{"page": 2}],
        "language_code": "hi-IN",
        "abstained": False,
    }
    fixed = refine_ask_payload(npa, idx)
    assert "1.11% सकल NPA" in fixed["answer"]
    assert "Net NPA 0.37%" in fixed["answer"]
    assert fixed["spoken_summary"] == "1.11% Gross NPA."

    # No profit-growth question: the PAT amount sentence stays exact.
    exact = {
        "answer": "Standalone PAT was 195.1 bn [Page 4].",
        "spoken_summary": "PAT 195.1 bn",
        "citations": [{"page": 4}],
        "abstained": False,
    }
    kept = refine_ask_payload(exact, idx)
    assert kept["answer"] == exact["answer"]
    assert kept["citations"] == [{"page": 4}]


# --- 3. Gross NPA vs Net NPA labels ----------------------------------------------

def test_filings_resolve_headline_gross_and_net_npa() -> None:
    hdfc = filing_source_text(_index("hdfc_bank_q2_fy27"))
    icici = filing_source_text(_index("icici_bank_q2_fy27"))
    assert read_gross_and_net_npa(hdfc) == (1.11, 0.37)
    assert read_gross_and_net_npa(icici) == (1.20, 0.30)
    # A prior-year ratio in the previous sentence must not hide the current ratio.
    stale = "Sep'23 GNPA ratio at 9.9%. GNPA ratio at 2.50%."
    assert read_gross_and_net_npa(stale) == (2.5, None)
    synthetic = "Gross NPA ratio was 2.50%. Net NPA ratio was 0.80%."
    assert read_gross_and_net_npa(synthetic) == (2.5, 0.8)


def test_mislabeled_npa_percentages_are_corrected_from_the_filing() -> None:
    hdfc = filing_source_text(_index("hdfc_bank_q2_fy27"))
    icici = filing_source_text(_index("icici_bank_q2_fy27"))
    synthetic = "Gross NPA ratio was 2.50%. Net NPA ratio was 0.80%."
    repairs = (
        (hdfc, "1.11% शुद्ध NPA", "1.11% सकल NPA"),
        (hdfc, "शुद्ध NPA 1.11%", "सकल NPA 1.11%"),
        (hdfc, "1.11% Net NPA", "1.11% Gross NPA"),
        (hdfc, "Net NPA 1.11%", "Gross NPA 1.11%"),
        (hdfc, "net npa 1.11%", "gross npa 1.11%"),
        (hdfc, "NET NPA 1.11%", "GROSS NPA 1.11%"),
        (hdfc, "NNPA 1.11%", "GNPA 1.11%"),
        (hdfc, "0.37% Gross NPA", "0.37% Net NPA"),
        (hdfc, "0.37% सकल NPA", "0.37% शुद्ध NPA"),
        (hdfc, "1.11% நிகர NPA", "1.11% மொத்த NPA"),
        (hdfc, "1.11% నికర NPA", "1.11% స్థూల NPA"),
        (icici, "1.20% Net NPA", "1.20% Gross NPA"),
        (icici, "0.30% Gross NPA", "0.30% Net NPA"),
        (synthetic, "2.50% Net NPA", "2.50% Gross NPA"),
        (synthetic, "0.80% Gross NPA", "0.80% Net NPA"),
    )
    for source, raw, want in repairs:
        assert fix_gross_vs_net_npa_labels(raw, source) == want, raw


def test_correct_npa_labels_and_unrelated_percentages_stay() -> None:
    hdfc = filing_source_text(_index("hdfc_bank_q2_fy27"))
    synthetic = "Gross NPA ratio was 2.50%. Net NPA ratio was 0.80%."
    unchanged = (
        (hdfc, "0.37% शुद्ध NPA"),
        (hdfc, "Net NPA 0.37%"),
        (hdfc, "Gross NPA 1.11%"),
        (hdfc, "1.11% सकल NPA"),
        (hdfc, "GNPA 1.11% and NNPA 0.37%"),
        (hdfc, "NIM 3.16% and deposits grew 16.8%"),
        (hdfc, "9.7% Net NPA"),
        (hdfc, "1.1% Net NPA"),
        (hdfc, "0.35% Net NPA"),
        (hdfc, "Net NPA is stable and Gross NPA is 1.11%"),
        (filing_source_text(_index("icici_bank_q2_fy27")), "0.30% Net NPA"),
        (filing_source_text(_index("icici_bank_q2_fy27")), "1.38% Net NPA"),
        (synthetic, "9.70% Net NPA"),
    )
    for source, raw in unchanged:
        assert fix_gross_vs_net_npa_labels(raw, source) == raw, raw


def test_profit_growth_prompt_keeps_language_rule_and_orders_standalone_page() -> None:
    idx = _index("hdfc_bank_q2_fy27")
    question = "How much did HDFC Bank profit grow?"
    retrieved = pin_standalone_pnl_for_profit_growth(question, idx.retrieve(question, top_k=4), idx)
    messages = _build_grounding_messages(
        question, retrieved, "en-IN", company_name="HDFC Bank", standalone_pat=(4.7, 4),
    )
    system = messages[0]["content"]
    assert "Respond in English (India)" in system
    assert "4.7%" in system and "[Page 4]" in system or "Page 4" in system
    assert "Gross NPA" in system and "Net NPA" in system
    user = messages[-1]["content"]
    assert user.index("[Page 4]") < user.index("[Page 25]")


def test_npa_ratio_wording_does_not_swap_correct_labels() -> None:
    """Review fix: 'X% and Gross NPA ratio Y%' must not bind Gross NPA back to X%."""
    hdfc = filing_source_text(_index("hdfc_bank_q2_fy27"))
    icici = filing_source_text(_index("icici_bank_q2_fy27"))
    unchanged = (
        (hdfc, "Net NPA ratio 0.37% and Gross NPA ratio 1.11%"),
        (hdfc, "Net NPA ratio was 0.37% and Gross NPA ratio was 1.11%"),
        (hdfc, "शुद्ध NPA अनुपात 0.37% और सकल NPA अनुपात 1.11%"),
        (hdfc, "Gross NPA ratio 1.11% and Net NPA ratio 0.37%"),
        (hdfc, "NNPA ratio 0.37% and GNPA ratio 1.11%"),
        (icici, "Net NPA ratio 0.30% and Gross NPA ratio 1.20%"),
    )
    for source, raw in unchanged:
        assert fix_gross_vs_net_npa_labels(raw, source) == raw, raw
    repairs = (
        (hdfc, "Net NPA ratio 1.11%", "Gross NPA ratio 1.11%"),
        (hdfc, "Net NPA ratio was 1.11%", "Gross NPA ratio was 1.11%"),
        (hdfc, "Gross NPA ratio 0.37%", "Net NPA ratio 0.37%"),
        (hdfc, "Net NPA ratio 1.11% and Gross NPA ratio 0.37%", "Gross NPA ratio 1.11% and Net NPA ratio 0.37%"),
        (hdfc, "1.11% Net NPA and 0.37% Gross NPA", "1.11% Gross NPA and 0.37% Net NPA"),
        (hdfc, "1.11% शुद्ध NPA और 0.37% सकल NPA", "1.11% सकल NPA और 0.37% शुद्ध NPA"),
    )
    for source, raw, want in repairs:
        assert fix_gross_vs_net_npa_labels(raw, source) == want, raw
