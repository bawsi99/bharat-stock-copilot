"""Regression tests for:
1. Compare 100x scale bug (HDFC Bank Average Deposits ₹31,664 bn / Advances ₹31,872 bn
   mislabeled as ₹31,664 crore / ₹31,872 crore in English, Hindi, and Indic Compare tables).
2. English Red Flags numeric direction inversion guard ("12.6% is significantly lower than 4.7%",
   plus general X% lower/less than Y% where X > Y and X% higher/greater than Y% where X < Y).
3. Bonus P0.4 NPA guard coverage for Gujarati ("નેટ NPA") and Odia ("ନେଟ୍ NPA").
"""

from __future__ import annotations

import json
from pathlib import Path

from backend.rag import (
    check_numerical_direction,
    fix_gross_vs_net_npa_labels,
    fix_reversed_ratio_comparisons,
    refine_compare_payload,
    refine_red_flags_payload,
    verify_compare_unit_scale,
    verify_red_flags_direction,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def _load_vision_context(filename: str) -> str:
    data = json.loads((REPO_ROOT / "data" / "index_cache" / filename).read_text(encoding="utf-8"))
    parts = []
    for ch in data.get("chunks") or []:
        parts.append(ch.get("text") or "")
        parts.extend(ch.get("tables_md") or [])
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# 1. Compare 100x scale protection (HDFC Bank ₹ bn -> ₹ crore)
# ---------------------------------------------------------------------------


def test_compare_100x_scale_hdfc_deposits_and_loans_english():
    hdfc_ctx = _load_vision_context("hdfc_bank_q2_fy27_vision.json") + "\n\n" + _load_vision_context("icici_bank_q2_fy27_vision.json")
    bad_answer = (
        "| Metric | HDFC Bank | ICICI Bank |\n"
        "| --- | --- | --- |\n"
        "| Average Deposits | ₹31,664 crore [HDFC Bank, Page 3] | ₹18,88,219 crore [ICICI Bank, Page 3] |\n"
        "| Average Advances | ₹31,872 crore [HDFC Bank, Page 3] | ₹18,31,580 crore [ICICI Bank, Page 3] |"
    )
    res = verify_compare_unit_scale(bad_answer, hdfc_ctx)
    assert res["corrected"] is True
    assert "31,66,400 crore" in res["text"]
    assert "31,87,200 crore" in res["text"]
    assert "31,664 crore" not in res["text"]
    assert "31,872 crore" not in res["text"]
    # ICICI Bank figures stay untouched.
    assert "₹18,88,219 crore" in res["text"]
    assert "₹18,31,580 crore" in res["text"]


def test_compare_100x_scale_hdfc_deposits_and_loans_hindi_and_indic():
    hdfc_ctx = _load_vision_context("hdfc_bank_q2_fy27_vision.json") + "\n\n" + _load_vision_context("icici_bank_q2_fy27_vision.json")
    bad_hi = (
        "| मानदंड | HDFC Bank | ICICI Bank |\n"
        "| --- | --- | --- |\n"
        "| औसत जमा (Average Deposits) | ₹31,664 करोड़ | ₹18,88,219 करोड़ |\n"
        "| औसत अग्रिम (Average Advances) | ₹31,872 करोड़ | ₹18,31,580 करोड़ |"
    )
    res_hi = verify_compare_unit_scale(bad_hi, hdfc_ctx)
    assert res_hi["corrected"] is True
    assert "31,66,400 करोड़" in res_hi["text"]
    assert "31,87,200 करोड़" in res_hi["text"]
    assert "31,664 करोड़" not in res_hi["text"]
    assert "31,872 करोड़" not in res_hi["text"]

    bad_ta = "| சராசரி வைப்பு | ₹31,664 கோடி | ₹18,88,219 கோடி |"
    res_ta = verify_compare_unit_scale(bad_ta, hdfc_ctx)
    assert res_ta["corrected"] is True
    assert "31,66,400 கோடி" in res_ta["text"]


def test_compare_100x_scale_preserves_valid_icici_crore_figures():
    hdfc_ctx = _load_vision_context("hdfc_bank_q2_fy27_vision.json") + "\n\n" + _load_vision_context("icici_bank_q2_fy27_vision.json")
    icici_ctx = _load_vision_context("icici_bank_q2_fy27_vision.json")
    combined_ctx = hdfc_ctx + "\n\n" + icici_ctx

    payload = {
        "filing_ids": ["hdfc_bank_q2_fy27", "icici_bank_q2_fy27"],
        "question": "Compare average deposits and loans of HDFC Bank and ICICI Bank",
        "language_code": "en-IN",
        "answer": (
            "| Metric | HDFC Bank | ICICI Bank |\n"
            "| --- | --- | --- |\n"
            "| Average Deposits | ₹31,664 crore [HDFC Bank, Page 3] | ₹16,268 crore [ICICI Bank, Page 3] |\n"
            "| Average Advances | ₹31,872 crore [HDFC Bank, Page 3] | ₹851 crore [ICICI Bank, Page 2] |"
        ),
        "spoken_summary": "HDFC Bank average deposits were ₹31,664 crore and advances were ₹31,872 crore.",
        "grounding": {"hallucination_free": True},
    }
    refined = refine_compare_payload(payload, context_text=combined_ctx)
    assert "31,66,400 crore" in refined["answer"]
    assert "31,87,200 crore" in refined["answer"]
    assert "31,66,400 crore" in refined["spoken_summary"]
    assert "31,87,200 crore" in refined["spoken_summary"]
    # Explicit ICICI crore figures present in ICICI filing must NOT be falsely rescaled by 100x.
    assert "₹16,268 crore" in refined["answer"]
    assert "₹851 crore" in refined["answer"]
    assert refined["grounding"].get("unit_scale_corrected") is True


def test_compare_scale_already_correct_and_10x_100x_pat():
    hdfc_ctx = _load_vision_context("hdfc_bank_q2_fy27_vision.json") + "\n\n" + _load_vision_context("icici_bank_q2_fy27_vision.json")
    good = "| Average Deposits | ₹31,66,400 crore | ₹18,88,219 crore |"
    assert verify_compare_unit_scale(good, hdfc_ctx)["corrected"] is False

    slip_10x = "| PAT | ₹1,951 crore | ₹12,359 crore |"
    r10 = verify_compare_unit_scale(slip_10x, hdfc_ctx)
    assert r10["corrected"] is True and "19,510 crore" in r10["text"]

    slip_100x = "| PAT | ₹195.1 crore | ₹12,359 crore |"
    r100 = verify_compare_unit_scale(slip_100x, hdfc_ctx)
    assert r100["corrected"] is True and "19,510 crore" in r100["text"]


# ---------------------------------------------------------------------------
# 2. English Red Flags numeric direction inversion guard
# ---------------------------------------------------------------------------


def test_red_flags_english_12_6_vs_4_7_logic_flip():
    bad = (
        "Ex-treasury PAT growth of 12.6% is significantly lower than "
        "the overall PAT growth of 4.7% [Page 4]."
    )
    res = check_numerical_direction(bad)
    assert res["inconsistent"] is True
    assert "significantly higher than" in res["text"]
    assert "significantly lower than" not in res["text"]

    payload = {
        "filing_id": "hdfc_bank_q2_fy27",
        "language_code": "en-IN",
        "flags": [
            {
                "title": "Treasury Gain Dependency",
                "severity": "medium",
                "metric": "4.7% PAT YoY vs 12.6% ex-treasury",
                "detail": bad,
                "page": 4,
            }
        ],
        "spoken_summary": bad,
        "grounding": {"hallucination_free": True},
    }
    refined = refine_red_flags_payload(payload)
    assert "significantly higher than" in refined["flags"][0]["detail"]
    assert "significantly higher than" in refined["spoken_summary"]
    assert refined["grounding"]["direction_corrected"] is True
    assert refined["grounding"]["hallucination_free"] is False


def test_red_flags_english_general_comparative_inversions():
    # Comma clause: X > Y with "lower than"
    c1 = "Ex-treasury PAT grew 12.6% YoY, which is significantly lower than the overall PAT growth of 4.7%."
    r1 = check_numerical_direction(c1)
    assert r1["inconsistent"] is True and "significantly higher than" in r1["text"]

    # X < Y with "higher than"
    c2 = "Reported PAT growth of 4.7% is higher than ex-treasury PAT growth of 12.6%."
    r2 = check_numerical_direction(c2)
    assert r2["inconsistent"] is True and "is lower than" in r2["text"]

    # X < Y with "greater than"
    c3 = "NIM of 3.16% is greater than the prior year's 3.30%."
    r3 = check_numerical_direction(c3)
    assert r3["inconsistent"] is True and "is less than" in r3["text"]

    # X > Y with "less than"
    c4 = "Gross NPA of 1.20% is less than HDFC Bank's 1.11%."
    r4 = check_numerical_direction(c4)
    assert r4["inconsistent"] is True and "is greater than" in r4["text"]

    # Currency amounts: larger ₹ crore called "lower than" smaller ₹ crore
    c5 = "HDFC Bank NII of ₹34,620 crore is lower than PAT of ₹19,510 crore."
    r5 = check_numerical_direction(c5)
    assert r5["inconsistent"] is True and "is higher than" in r5["text"]

    # Direct fix_reversed_ratio_comparisons also handles English
    assert "significantly higher than" in fix_reversed_ratio_comparisons(
        "Ex-treasury PAT growth of 12.6% is significantly lower than 4.7%."
    )


def test_red_flags_english_true_comparisons_not_flipped():
    valid_cases = [
        "Overall PAT growth of 4.7% is significantly lower than ex-treasury PAT growth of 12.6% [Page 4].",
        "Ex-treasury PAT growth of 12.6% is significantly higher than overall PAT growth of 4.7% [Page 4].",
        "PAT growth of -2.5% is lower than the prior quarter's 4.7%.",
        "NIM of 3.16% is 14 bps lower than 3.30% a year ago.",
        "HDB Financial gross Stage 3 assets of 2.43% were significantly lower than the prior year [Page 23].",
        "Ex-treasury PAT growth of 12.6% is not lower than 4.7%.",
    ]
    for sentence in valid_cases:
        res = check_numerical_direction(sentence)
        assert res["inconsistent"] is False, f"False positive on: {sentence}"
        assert res["text"] == sentence


# ---------------------------------------------------------------------------
# 3. Bonus P0.4 NPA guard: Gujarati and Odia
# ---------------------------------------------------------------------------


def test_npa_guard_gujarati_and_odia():
    hdfc_src = "Gross NPA ratio at 1.11% and Net NPA ratio at 0.37% as of Sep'26."
    assert fix_gross_vs_net_npa_labels("HDFC Bank નો નેટ NPA 1.11% રહ્યો.", hdfc_src) == (
        "HDFC Bank નો કુલ NPA 1.11% રહ્યો."
    )
    assert fix_gross_vs_net_npa_labels("HDFC Bank નો કુલ NPA 0.37% રહ્યો.", hdfc_src) == (
        "HDFC Bank નો નેટ NPA 0.37% રહ્યો."
    )
    assert fix_gross_vs_net_npa_labels("HDFC Bank ର ନେଟ୍ NPA 1.11% ଥିଲା।", hdfc_src) == (
        "HDFC Bank ର ମୋଟ NPA 1.11% ଥିଲା।"
    )
    assert fix_gross_vs_net_npa_labels("HDFC Bank ର ମୋଟ NPA 0.37% ଥିଲା।", hdfc_src) == (
        "HDFC Bank ର ନେଟ୍ NPA 0.37% ଥିଲା।"
    )
    # Correct labels stay untouched.
    assert fix_gross_vs_net_npa_labels("કુલ NPA 1.11% અને નેટ NPA 0.37%.", hdfc_src) == (
        "કુલ NPA 1.11% અને નેટ NPA 0.37%."
    )
    assert fix_gross_vs_net_npa_labels("ମୋଟ NPA 1.11% ଏବଂ ନେଟ୍ NPA 0.37%।", hdfc_src) == (
        "ମୋଟ NPA 1.11% ଏବଂ ନେଟ୍ NPA 0.37%।"
    )


# ---------------------------------------------------------------------------
# 4. Precomputed demo cache sanity check
# ---------------------------------------------------------------------------


def test_demo_cache_has_no_unscaled_hdfc_crore_or_inverted_12_6_red_flag():
    raw = (REPO_ROOT / "data" / "demo_cache.json").read_text(encoding="utf-8")
    assert "31,664 crore" not in raw
    assert "31,664 करोड़" not in raw
    assert "31,872 crore" not in raw
    assert "31,872 करोड़" not in raw
    assert "significantly lower than the overall PAT growth of 4.7%" not in raw


def test_airtel_level_first_down_from_direction_guard():
    detail = (
        "Consolidated EBITDA for the quarter stood at Rs 35,240 crore with "
        "EBITDA margin of 57.9%, down 0.5% QoQ from 57.4% in Q1'27 [Page 2]."
    )
    res = check_numerical_direction(detail)
    assert res["inconsistent"] is True
    assert "57.9%, up 0.5% QoQ from 57.4%" in res["text"]

    valid = "NIM stood at 3.16%, down 14 bps YoY from 3.30% in Q2 FY26."
    assert check_numerical_direction(valid)["inconsistent"] is False
    year_case = "In 2026, down 5% from 10% a year ago."
    assert check_numerical_direction(year_case)["inconsistent"] is False

    payload = {
        "flags": [
            {
                "title": "Net debt-to-EBITDA ratio remains elevated at 1.18x",
                "detail": "Consolidated Net debt-to-EBITDA ratio improved to 1.18 from 1.63 [Page 1].",
                "severity": "high",
            },
            {
                "title": "EBITDA margin contracted sequentially to 57.9%",
                "detail": detail,
                "severity": "watch",
            },
            {
                "title": "Africa revenue growth slowed to 6.7% QoQ in constant currency",
                "detail": "Africa delivered 6.7% QoQ constant currency revenue growth [Page 2].",
                "severity": "medium",
            },
        ],
        "spoken_summary": "Africa growth slowed to 6.7% QoQ, while EBITDA margin dipped to 57.9%.",
        "grounding": {"hallucination_free": True},
    }
    fixed = verify_red_flags_direction(payload)
    assert "57.9%, up 0.5% QoQ from 57.4%" in fixed["flags"][1]["detail"]
    assert "expanded sequentially to 57.9%" in fixed["flags"][1]["title"]
    assert "improved to 1.18 from 1.63" in fixed["flags"][0]["detail"]
    assert "slowed to 6.7%" in fixed["flags"][2]["title"]
    assert fixed["grounding"]["direction_corrected"] is True
    assert fixed["grounding"]["hallucination_free"] is False
