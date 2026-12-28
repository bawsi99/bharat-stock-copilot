"""Bhav v12.5 Batch 1: P0 fixes grounded in the live v12.4 five-persona audit payloads."""

from __future__ import annotations

import asyncio
import copy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend import demo_cache as dc
from backend.ingest import DocumentChunk, ParsedFiling
from backend.rag import (
    FilingIndex,
    check_numerical_direction,
    cleanup_money_unit_echoes,
    filing_source_text,
    generate_money_check_scorecard,
    ground_claim_parent_growth,
    normalize_hindi_billion_units,
    normalize_indic_billion_units,
    normalize_inr_to_crore,
    restore_bn_precision,
    restore_rounded_crore_precision,
    refine_ask_payload,
    translate_scorecard_from_canonical,
    translation_preserves_numbers,
    ascii_digits,
    _tidy_page_tag_spacing,
    verify_qualitative_source_direction,
    verify_scorecard_direction,
)

ROOT = Path(__file__).resolve().parent.parent
AUDIT = Path("/workspace/audit-v124")


def _index(filing_id: str) -> FilingIndex:
    raw = json.loads((ROOT / "data" / "index_cache" / f"{filing_id}_vision.json").read_text(encoding="utf-8"))
    chunks = [DocumentChunk(**c) for c in raw["chunks"]]
    return FilingIndex(ParsedFiling(
        filing_id=raw["filing_id"], title=raw["title"], source_path=raw.get("source_path", ""),
        num_pages=raw["num_pages"], parser=raw.get("parser", "sarvam-vision"), chunks=chunks,
    ))


def _src(fid: str) -> str:
    return filing_source_text(_index(fid))


def _audit(name: str) -> dict | None:
    p = AUDIT / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


# --- 1. No false direction rewrites ---------------------------------------------

@pytest.mark.parametrize("text", [
    "Reported PAT grew only 4.7% YoY vs 12.6% ex-treasury gains, and NIM has drifted down to 3.16%.",
    "India revenue grew 9.4% YoY vs 16.7% consolidated, so sustained ARPU gains remain key.",
    "Revenue grew 9% versus 12% last year.",
])
def test_growth_rate_vs_growth_rate_is_not_a_direction_flip(text: str) -> None:
    res = check_numerical_direction(text)
    assert res["text"] == text
    assert res["inconsistent"] is False


def test_level_comparison_with_to_vs_is_still_checked() -> None:
    res = check_numerical_direction("NIM rose to 3.1% vs 3.3% last year.")
    assert res["inconsistent"] is True and "fell to 3.1%" in res["text"]


def test_net_debt_ebitda_improvement_is_not_flipped() -> None:
    text = "Consolidated annualised Net debt-to-EBITDA improved sharply to 1.18 from 1.63 a year ago."
    assert check_numerical_direction(text)["text"] == text


def test_true_reversed_claims_are_still_corrected() -> None:
    assert "increased to" in check_numerical_direction("Profit decreased to ₹36,582 Cr from ₹33,047 Cr.")["text"]
    assert "deteriorated" in check_numerical_direction("GNPA improved to 1.50% from 1.38%.")["text"]


def _english_hdfc_before_flip() -> dict:
    live = _audit("mc_hdfc_en-IN.json")
    if live:
        live = copy.deepcopy(live)
        for it in live["items"]:
            it["detail"] = it["detail"].replace("Reported PAT declined only 4.7%", "Reported PAT grew only 4.7%")
        live["grounding"].pop("direction_corrections", None)
        live["grounding"].pop("direction_corrected", None)
        return live
    raise AssertionError("audit payload missing")


def test_live_english_hdfc_pat_growth_is_never_declined() -> None:
    out = verify_scorecard_direction(_english_hdfc_before_flip(), _src("hdfc_bank_q2_fy27"))
    watch = next(i for i in out["items"] if i["key"] == "watch_out")
    assert "Reported PAT grew only 4.7% YoY" in watch["detail"]
    assert "declined only" not in watch["detail"]


def test_live_english_bharti_india_revenue_growth_is_never_declined() -> None:
    live = _audit("mc_bharti_airtel_q2_fy27_en-IN.json")
    assert live
    live = copy.deepcopy(live)
    for it in live["items"]:
        it["detail"] = it["detail"].replace("India revenue declined 9.4%", "India revenue grew 9.4%")
        it["metric"] = it["metric"].replace("declined to 1.18", "improved to 1.18")
        it["detail"] = it["detail"].replace("declined sharply to 1.18", "improved sharply to 1.18")
    out = verify_scorecard_direction(live, _src("bharti_airtel_q2_fy27"))
    blob = json.dumps(out["items"], ensure_ascii=False)
    assert "India revenue grew 9.4% YoY" in blob
    assert "India revenue declined" not in blob
    assert "improved" in blob and "Net debt-to-EBITDA declined" not in blob


def test_live_odia_verdict_growth_is_not_flipped_by_stage3_fact() -> None:
    src = _src("hdfc_bank_q2_fy27")
    verdict = (
        "ଏହି ଫାଇଲିଂ ଅନୁଯାୟୀ HDFC Bank ର Q2FY27 ରେ ରାଜସ୍ୱ ଏବଂ ଲାଭ ବୃଦ୍ଧି ପାଇଥିବା ବେଳେ "
        "HDB Financial Services ରେ Stage 3 ସମ୍ପତ୍ତି 2.43% ରେ ରହିଛି, ଯାହା କିଣିବା ପୂର୍ବରୁ ଧ୍ୟାନ ଦେବା ଆବଶ୍ୟକ।"
    )
    res = verify_qualitative_source_direction(verdict, src, "od-IN")
    assert res["text"] == verdict
    assert "ଲାଭ ବୃଦ୍ଧି" in res["text"]


@pytest.mark.parametrize("lang,text,lower,wrong", [
    ("hi-IN", "HDB Financial Services के ग्रॉस स्टेज 3 एसेट्स 2.43% पर हैं जो पूर्व वर्ष की तुलना में महत्वपूर्ण है [Page 23]", "कम", "महत्वपूर्ण"),
    ("ta-IN", "HDB Financial Services நிறுவனத்தின் மொத்த Stage 3 சொத்துக்கள் 2.43% ஆக உள்ளது, இது முந்தைய ஆண்டை விட குறிப்பிடத்தக்க அளவு அதிகமாகும் [Page 23].", "குறைவு", "அதிகமாகும்"),
    ("en-IN", "HDB Financial gross Stage 3 assets of 2.43% were higher than the prior year [Page 23].", "lower", "higher"),
    ("mr-IN", "HDB Financial Services चे ग्रॉस स्टेज 3 अ‍ॅसेट्स 2.43% आहेत, जे मागील वर्षाच्या तुलनेत जास्त आहे [Page 23].", "कमी", "जास्त"),
])
def test_hdb_stage3_is_stated_as_lower(lang: str, text: str, lower: str, wrong: str) -> None:
    res = verify_qualitative_source_direction(text, _src("hdfc_bank_q2_fy27"), lang)
    assert lower in res["text"], res["text"]
    assert wrong not in res["text"], res["text"]


# --- 2. Canonical scorecard, translated ------------------------------------------

class _Translator:
    is_configured = True

    def __init__(self) -> None:
        self.calls = 0

    async def translate_text(self, text, *, source_language_code="en-IN", target_language_code="hi-IN", model=None, mode="formal"):
        self.calls += 1
        prefix = {"hi-IN": "हिंदी: ", "ta-IN": "தமிழ்: ", "te-IN": "తెలుగు: ", "od-IN": "ଓଡ଼ିଆ: "}.get(target_language_code, "अनुवाद: ")
        return SimpleNamespace(translated_text=prefix + text)

    async def chat_completion(self, *a, **k):  # must not be needed for bundled canonical preset
        raise AssertionError("non-English scorecard must translate the canonical English scorecard")

    async def prism_classify(self, *a, **k):
        return SimpleNamespace(decisions={"grounded": "yes"}, latency_ms=1.0, model="sarvam-prism")


def test_indic_scorecards_share_canonical_metrics_pages_badges_and_numbers() -> None:
    idx = _index("hdfc_bank_q2_fy27")
    en = asyncio.run(generate_money_check_scorecard(idx, language_code="en-IN", client=_Translator()))
    base = [(it["key"], it["badge"], it["page"]) for it in en["items"]]
    for lang in ("hi-IN", "ta-IN", "te-IN", "od-IN"):
        out = asyncio.run(generate_money_check_scorecard(idx, language_code=lang, client=_Translator()))
        assert out["language_code"] == lang
        assert [(it["key"], it["badge"], it["page"]) for it in out["items"]] == base
        assert out["cited_pages"] == en["cited_pages"]
        blob = json.dumps(out["items"], ensure_ascii=False)
        # Same growth metric as English (PAT), not subsidiary revenue or deposits.
        assert "19,510" in blob and "4.7" in blob
        assert "71.1" not in blob
        assert "declined only" not in blob


def test_money_check_cache_key_is_versioned() -> None:
    assert dc.make_key("money-check", "hdfc_bank_q2_fy27", "", "hi-IN").endswith("v12 5 1")
    assert dc.make_key("claim-check", "hdfc_bank_q2_fy27", "x", "hi-IN").endswith("v12 5 1")
    assert not dc.make_key("ask", "hdfc_bank_q2_fy27", "x", "hi-IN").endswith("v12 5 1")


# --- 3. Indic Check a Tip grounding ----------------------------------------------

@pytest.mark.parametrize("name,bad", [
    ("claim_hi.json", "16.1%"),
    ("claim2_hi-IN.json", "26.1%"),
    ("claim_ta-IN.json", "26.1%"),
])
def test_indic_claim_check_uses_standalone_pat_growth(name: str, bad: str) -> None:
    live = _audit(name)
    assert live
    fields = {k: live[k] for k in ("headline", "explanation", "actual_filing_fact")}
    out = ground_claim_parent_growth(fields, live["claim"], _src("hdfc_bank_q2_fy27"), live["company"])
    assert out["_fixes"], name
    joined = " ".join(out[k] for k in fields)
    assert "4.7%" in joined
    if name != "claim_ta-IN.json":
        assert bad not in out["headline"]
    else:
        assert "Standalone Net profit-இல் YoY வளர்ச்சி 4.7%" in out["explanation"]
        assert "HDFC Securities-இல் 26.1%" in out["explanation"]


def test_english_claim_ex_treasury_growth_is_kept() -> None:
    live = _audit("claim_en-IN.json")
    fields = {k: live[k] for k in ("headline", "explanation", "actual_filing_fact")}
    out = ground_claim_parent_growth(fields, live["claim"], _src("hdfc_bank_q2_fy27"), live["company"])
    assert out["actual_filing_fact"] == live["actual_filing_fact"]
    assert "12.6%" in out["explanation"]


# --- 4. Units ---------------------------------------------------------------------

@pytest.mark.parametrize("fn", [
    normalize_hindi_billion_units,
    normalize_inr_to_crore,
    lambda t: normalize_indic_billion_units(t, "ta-IN"),
])
def test_usd_billion_is_never_converted_to_inr_crore(fn) -> None:
    for text in ("(US$ 2.1 billion)", "Profit ₹ 19,954 crore (US$ 2.1 billion)", "$ 2.1 bn", "USD 2.1 billion"):
        out = fn(text)
        assert "₹210" not in out and "₹ 210" not in out, out
        assert "2.1" in out


def test_mangled_usd_is_restored() -> None:
    assert cleanup_money_unit_echoes("लाभ ₹ 19,954 करोड़ (US ₹210 करोड़ (2.1))") == "लाभ ₹ 19,954 करोड़ (US$ 2.1 billion)"
    assert cleanup_money_unit_echoes("₹ 18,31,580 करोड़ (US$ ₹19,110 करोड़ (191.1))") == "₹ 18,31,580 करोड़ (US$ 191.1 billion)"


def test_raw_bn_echoes_are_stripped() -> None:
    assert cleanup_money_unit_echoes("शुद्ध लाभ ₹19,500 करोड़ (195)") == "शुद्ध लाभ ₹19,500 करोड़"
    assert cleanup_money_unit_echoes("औसत जमा ₹31,66,400 करोड़ (31,664)") == "औसत जमा ₹31,66,400 करोड़"
    assert cleanup_money_unit_echoes("₹960 करोड़ (9.6)") == "₹960 करोड़"
    assert cleanup_money_unit_echoes("EPS ₹ 12.7 (12.7)") == "EPS ₹ 12.7 (12.7)"


def test_duplicate_crore_parenthetical_is_collapsed() -> None:
    assert cleanup_money_unit_echoes("Wipro ₹ 24,750 crore (₹ 24,750 crore)") == "Wipro ₹ 24,750 crore"
    assert cleanup_money_unit_echoes("₹ 3,200 crore (₹ 3,200 crore)") == "₹ 3,200 crore"


def test_rounded_195_bn_restores_195_1_precision() -> None:
    src = _src("hdfc_bank_q2_fy27")
    assert restore_bn_precision("Profit after tax ₹ 195 bn", src) == "Profit after tax ₹ 195.1 bn"
    assert restore_bn_precision("₹ 195 bn", src) == "₹ 195 bn"
    assert normalize_hindi_billion_units(restore_bn_precision("Profit after tax ₹ 195 bn", src)) == "Profit after tax ₹19,510 करोड़"
    live = _audit("mc_hdfc_hi-IN.json")
    out = verify_scorecard_direction(copy.deepcopy(live), src)
    blob = json.dumps(out["items"], ensure_ascii=False)
    assert "19,500" not in blob
    assert "19,510" in blob
    assert "(195)" not in blob


def test_marathi_abja_and_hindi_arab_convert_to_crore() -> None:
    assert "करोड़" in normalize_hindi_billion_units("नफा ₹ 195 अब्ज")
    assert "अब्ज" not in normalize_hindi_billion_units("नफा ₹ 195 अब्ज")
    assert "अरब" not in normalize_hindi_billion_units("लाभ ₹ 195 अरब")
    assert "அब्ज" not in normalize_indic_billion_units("₹ 9.6 bn", "ta-IN")


def test_live_icici_hindi_scorecard_usd_repaired() -> None:
    live = _audit("mc_icici_bank_q2_fy27_hi-IN.json")
    out = verify_scorecard_direction(copy.deepcopy(live), _src("icici_bank_q2_fy27"))
    blob = json.dumps(out, ensure_ascii=False)
    assert "US ₹" not in blob and "US$ ₹" not in blob
    assert "US$ 2.1 billion" in blob


# ======================================================================
# Review fixes (adversarial review of the uncommitted Batch 1 diff)
# ======================================================================

# --- R1. Direction checker: "vs" skip only for real growth-rate comparisons -----

@pytest.mark.parametrize("text,wrong,right", [
    ("NIM rose 3.16% vs 3.30% a year ago.", "rose", "fell"),
    ("Gross margin was higher at 17.2% vs 19.5%", "higher", "lower"),
    ("GNPA rose 1.24% vs 1.33% last year.", "rose", "fell"),
    ("Operating margin declined 21% vs 19% YoY.", "declined", "increased"),
])
def test_review_level_vs_comparisons_are_still_corrected(text: str, wrong: str, right: str) -> None:
    out = check_numerical_direction(text)
    assert out["inconsistent"], text
    assert right in out["text"] and wrong not in out["text"].replace(right, ""), out["text"]


@pytest.mark.parametrize("text", [
    "PAT grew only 4.7% YoY vs 12.6% ex-treasury",
    "Reported PAT grew only 4.7% YoY vs 12.6% ex-treasury gains.",
    "India revenue grew 9.4% YoY vs 16.7% consolidated",
])
def test_review_growth_rate_vs_other_basis_is_untouched(text: str) -> None:
    out = check_numerical_direction(text)
    assert out["text"] == text
    assert not out["inconsistent"]


# --- R2. Check a Tip parent-growth guard ---------------------------------------

_CLAIM_20 = "HDFC Bank का PAT Q2 FY27 में YoY 20% बढ़ा है"


@pytest.mark.parametrize("text", [
    "Standalone deposits YoY 15.1%",
    "Standalone NII 5.5% YoY",
    "Standalone PAT QoQ 2.4%",
    "Standalone CET1 ratio 19.1%",
    "Standalone basis पर GNPA 1.24%",
    "dividend payout 30%",
    "consolidated PAT 11.5%",
    "HDFC Securities standalone net profit grew 26.1% YoY",
])
def test_review_non_parent_pat_figures_never_become_4_7(text: str) -> None:
    fields = {"headline": text, "explanation": text, "actual_filing_fact": text}
    out = ground_claim_parent_growth(fields, _CLAIM_20, _src("hdfc_bank_q2_fy27"), "HDFC Bank")
    for k in fields:
        assert out[k] == text
    assert not out["_fixes"]


@pytest.mark.parametrize("text,bad", [
    ("HDFC Bank PAT नहीं बढ़ा, बल्कि 16.1% बढ़ा है।", "16.1%"),
    ("HDFC Bank का स्टैंडअलोन PAT 26.1% YoY बढ़ा है", "26.1%"),
    ("Standalone Net profit-இல் YoY வளர்ச்சி 26.1% ஆகவும், HDFC Securities-இல் 26.1% ஆகவும் உள்ளது.", "26.1%"),
])
def test_review_wrong_parent_pat_growth_is_fixed(text: str, bad: str) -> None:
    out = ground_claim_parent_growth(
        {"headline": text, "explanation": "", "actual_filing_fact": ""}, _CLAIM_20, _src("hdfc_bank_q2_fy27"), "HDFC Bank"
    )
    assert "4.7%" in out["headline"], out["headline"]
    if "Securities" in text:
        assert "HDFC Securities-இல் 26.1%" in out["headline"]
    else:
        assert bad not in out["headline"]


def test_review_parent_growth_lookup_is_scoped_to_standalone_pnl() -> None:
    from backend.rag import standalone_pat_yoy
    assert standalone_pat_yoy(_src("hdfc_bank_q2_fy27"))[0] == 4.7
    for fid in ("icici_bank_q2_fy27", "bharti_airtel_q2_fy27", "reliance_industries_q2_fy27", "wipro_q2_fy27"):
        try:
            src = _src(fid)
        except FileNotFoundError:
            continue
        got = standalone_pat_yoy(src)
        assert got is None or isinstance(got[0], float)
    # A PAT row outside a P&L table with QoQ + YoY columns is never used.
    assert standalone_pat_yoy("| Particulars | Q2 |\n| --- | --- |\n| Profit after tax | 195.1 | 26.1% |") is None


# --- R3. Rounded-crore precision restore ---------------------------------------

@pytest.mark.parametrize("text", [
    "Provisions ₹ 3,500 crore",
    "PAT ₹ 3,500 crore",
    "Dividend ₹ 4,700 crore",
    "Profit ₹ 4,700 crore",
    "Operating expenses ₹ 17,900 crore",
    "PAT ₹ 17,900 crore",
    "Gross advances ₹ 19,500 crore",
    "Provisions ₹ 35 bn",
])
def test_review_round_crore_amounts_on_hdfc_stay_untouched(text: str) -> None:
    src = _src("hdfc_bank_q2_fy27")
    assert restore_bn_precision(text, src) == text
    assert restore_rounded_crore_precision(text, src) == text


def test_review_pat_rounded_amount_restores_precision() -> None:
    src = _src("hdfc_bank_q2_fy27")
    assert restore_rounded_crore_precision("स्टैंडअलोन बैंक का शुद्ध लाभ ₹19,500 करोड़", src) == "स्टैंडअलोन बैंक का शुद्ध लाभ ₹ 19,510 करोड़"
    assert restore_bn_precision("Profit after tax ₹ 195 bn", src) == "Profit after tax ₹ 195.1 bn"
    assert restore_bn_precision("deposits ₹ 195 bn", src) == "deposits ₹ 195 bn"


def test_review_hindi_qa_restores_pat_precision() -> None:
    idx = _index("hdfc_bank_q2_fy27")
    ans = "स्टैंडअलोन बैंक का शुद्ध लाभ ₹19,500 करोड़ रहा [Page 3]"
    out = refine_ask_payload({"answer": ans, "spoken_summary": ans, "citations": [{"page": 3}], "language_code": "hi-IN"}, idx)
    assert "19,510" in out["answer"] and "19,500" not in out["answer"], out["answer"]
    other = "प्रावधान ₹ 3,500 crore, deposits ₹ 4,700 crore, operating expenses ₹ 17,900 crore"
    out2 = refine_ask_payload({"answer": other, "spoken_summary": other, "citations": [], "language_code": "hi-IN"}, idx)
    for keep in ("3,500", "4,700", "17,900"):
        assert keep in out2["answer"], out2["answer"]
    for bad in ("3,570", "4,750", "17,980"):
        assert bad not in out2["answer"]


# --- R4. Translated scorecard quality ------------------------------------------

def test_review_indic_digits_compare_as_ascii() -> None:
    assert ascii_digits("३.१६% ௧௨ ৩") == "3.16% 12 3"
    assert translation_preserves_numbers("NIM 3.16% and PAT 4.7%", "NIM ३.१६% और PAT ४.७%")
    assert not translation_preserves_numbers("NIM 3.16% and PAT 4.7%", "NIM ३.१६%")


def test_review_page_tag_spacing_is_tidied() -> None:
    assert _tidy_page_tag_spacing("excl. treasury trading gains . [Page 4]") == "excl. treasury trading gains. [Page 4]"
    assert _tidy_page_tag_spacing("लाभ बढ़ा  ।  [Page 3]") == "लाभ बढ़ा। [Page 3]"


class _FakeTranslator:
    is_configured = True

    def __init__(self, mapping):
        self.mapping = mapping

    async def translate_text(self, text, *, source_language_code="en-IN", target_language_code="hi-IN", model=None, mode="formal"):
        return SimpleNamespace(translated_text=self.mapping(text))


_CANON = {
    "filing_id": "x",
    "language_code": "en-IN",
    "overall_verdict": "Steady growth with PAT up 4.7% YoY.",
    "items": [{
        "key": "growth", "title": "Revenue / Growth Trend", "badge": "green", "page": 4,
        "metric": "NII ₹34,620 cr (+9.7% YoY) · PAT ₹19,510 cr (+4.7% YoY)",
        "detail": "NII rose 9.7% YoY to ₹34,620 crore, while PAT grew 4.7% YoY to ₹19,510 crore [Page 4].",
    }],
}


def test_review_translation_dropping_numbers_falls_back_to_english() -> None:
    fake = _FakeTranslator(lambda t: "हिंदी अनुवाद बिना आंकड़ों के")
    out = asyncio.run(translate_scorecard_from_canonical(copy.deepcopy(_CANON), "hi-IN", fake))
    blob = json.dumps(out, ensure_ascii=False)
    assert "(9.7" not in blob and "9.7, 34,620" not in blob
    assert out["items"][0]["detail"] == _CANON["items"][0]["detail"]
    assert out["items"][0]["metric"] == _CANON["items"][0]["metric"]


def test_review_mostly_english_translation_is_rejected() -> None:
    fake = _FakeTranslator(lambda t: "ह " + t)
    out = asyncio.run(translate_scorecard_from_canonical(copy.deepcopy(_CANON), "hi-IN", fake))
    assert out["overall_verdict"] == _CANON["overall_verdict"]


def test_review_good_translation_with_indic_digits_is_kept() -> None:
    table = {
        "Steady growth with PAT up 4.7% YoY.": "PAT ४.७% YoY के साथ स्थिर वृद्धि।",
        "NII ₹34,620 cr (+9.7% YoY) · PAT ₹19,510 cr (+4.7% YoY)": "एनआईआई ₹३४,६२० करोड़ (+९.७% YoY) · PAT ₹१९,५१० करोड़ (+४.७% YoY)",
        "NII rose 9.7% YoY to ₹34,620 crore, while PAT grew 4.7% YoY to ₹19,510 crore.": "एनआईआई 9.7% YoY बढ़कर ₹34,620 करोड़ हुआ, जबकि PAT 4.7% YoY बढ़कर ₹19,510 करोड़ रहा .",
    }
    fake = _FakeTranslator(lambda t: table.get(t.strip(), t))
    out = asyncio.run(translate_scorecard_from_canonical(copy.deepcopy(_CANON), "hi-IN", fake))
    assert out["items"][0]["metric"].startswith("एनआईआई")
    detail = out["items"][0]["detail"]
    assert detail.startswith("एनआईआई") and "[Page 4]" in detail
    assert " ." not in detail and " . [" not in detail


# --- R5. Vague-word rewrite ----------------------------------------------------

@pytest.mark.parametrize("text", [
    "HDB Financial Services gross Stage 3 assets at 2.43% showed a significant improvement versus the prior year.",
    "Stage 3 assets at 2.43% were significantly better than the prior year.",
])
def test_review_significant_is_not_replaced_when_direction_present(text: str) -> None:
    out = verify_qualitative_source_direction(text, _src("hdfc_bank_q2_fy27"), "en-IN")
    assert "significant" in out["text"].lower(), out["text"]
    assert "lower improvement" not in out["text"] and "lower better" not in out["text"]


def test_review_vague_hindi_stage3_still_becomes_lower() -> None:
    text = "HDB Financial Services के ग्रॉस स्टेज 3 एसेट्स 2.43% पर हैं जो पूर्व वर्ष की तुलना में महत्वपूर्ण है"
    out = verify_qualitative_source_direction(text, _src("hdfc_bank_q2_fy27"), "hi-IN")
    assert "कम" in out["text"] and "महत्वपूर्ण" not in out["text"], out["text"]


# --- R6. Raw echo stripping and USD terms --------------------------------------

def test_review_parenthetical_count_before_noun_is_kept() -> None:
    assert cleanup_money_unit_echoes("₹ 2,000 crore (20) branches") == "₹ 2,000 crore (20) branches"
    assert cleanup_money_unit_echoes("शुद्ध लाभ ₹19,500 करोड़ (195)") == "शुद्ध लाभ ₹19,500 करोड़"
    assert cleanup_money_unit_echoes("PAT ₹19,510 crore (195.1)") == "PAT ₹19,510 crore"


@pytest.mark.parametrize("fn", [
    normalize_hindi_billion_units,
    normalize_inr_to_crore,
    lambda t: normalize_indic_billion_units(t, "ta-IN"),
])
def test_review_us_dollar_terms_billion_is_not_converted(fn) -> None:
    for text in ("revenue in US dollar terms 2.1 billion", "in US dollar terms 2.1 billion", "USD terms 2.1 bn"):
        out = fn(text)
        assert "2.1 billion" in out or "2.1 bn" in out, out
        assert "210" not in out, out
