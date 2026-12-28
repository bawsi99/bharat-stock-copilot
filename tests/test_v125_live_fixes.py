"""Bhav v12.5.1: fixes for the 4 live bugs caught by the independent v12.5 live re-audit.

Raw live responses: /tmp/audit-v125/ (falls back to inline copies of the live text).
"""

from __future__ import annotations

import asyncio
import copy
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend import demo_cache as dc
from backend.ingest import DocumentChunk, ParsedFiling
from backend.rag import (
    FilingIndex,
    filing_source_text,
    standalone_pat_yoy_page,
    state_standalone_pat_yoy_in_claim,
    translate_scorecard_from_canonical,
    translation_invents_numbers,
    verify_qualitative_source_direction,
    verify_scorecard_direction,
)
from backend.sarvam_client import (
    _protect_fiscal_tokens,
    _restore_fiscal_tokens,
    has_placeholder_leak,
)

ROOT = Path(__file__).resolve().parent.parent
AUDIT = Path("/tmp/audit-v125")


def _index(filing_id: str) -> FilingIndex:
    raw = json.loads((ROOT / "data" / "index_cache" / f"{filing_id}_vision.json").read_text(encoding="utf-8"))
    chunks = [DocumentChunk(**c) for c in raw["chunks"]]
    return FilingIndex(ParsedFiling(
        filing_id=raw["filing_id"], title=raw["title"], source_path=raw.get("source_path", ""),
        num_pages=raw["num_pages"], parser=raw.get("parser", "sarvam-vision"), chunks=chunks,
    ))


def _live(name: str) -> dict | None:
    p = AUDIT / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


# --- 1. Translation placeholder leak ---------------------------------------------

LIVE_LEAKS = {
    "hi-IN": [
        "स्टैंडअलोन नेट ब्याज आय 9.7% बढ़कर ₹34,620 करोड़ हो गई, जबकि पी.ए.टी. 4.7% बढ़कर ₹19,510 करोड़ या +12.6% ज़ेड.एक्स.एफ.आई.एस.सी.ए.एल.ए.सी.एक्स. से ज़्यादा बढ़कर ₹19,510 करोड़ हो गया। कोष व्यापार लाभ।",
        "आईटी सेवाएँ +0.6% ज़ेडएक्सएफआईएसकैलाएक्सज़ सी.सी. (ज़ेडएक्सएफआईएसकैलाएएक्सज़) · ईपीएस +4.2% ज़ेडएक्सएफआईएसकैलाएएक्सज़",
    ],
    "ta-IN": ["என்ஐஎம் 3.16% (3.3% ஜெட்ஃபஸ்கால்அக்ஸ்ஜெட்-இலிருந்து குறைவு)"],
    "od-IN": [
        "ଏନ୍‌.ଆଇ.ଆଇ. ₹34,620 କୋଟି (+9.7% ଜେଡ୍.ଏକ୍ସ.ଏଫ୍‌.ଆଇ.ଏସ୍‌.ସି.ଏ.ଏଲ୍‌.ଏ.ଏକ୍ସ.ଜେଡ୍‌) · ପି.ଏ.ଟି. ₹19,510 କୋଟି (+4.7% ଜେଡ୍.ଏକ୍ସ.ଏଫ୍‌.ଆଇ.ଏସ୍‌.ସି.ଏ.ଏଲ୍‌.ଏ.ବି.ଏକ୍ସ.ଜେଡ୍‌)",
    ],
    "te-IN": ["లాభం ZXFISCALAAXZ పెరిగింది"],
}
LEAK_MARKERS = ("ZX", "ज़ेड.एक्स", "जेड.एक्स", "जेडएक्स", "ज़ेडएक्स", "ஜெட்ஃபஸ்கால்", "ଜେଡ୍.ଏକ୍ସ", "ଜେଡ୍‌.ଏକ୍ସ")


def test_placeholders_sent_to_mayura_are_numeric_only() -> None:
    protected, tokens = _protect_fiscal_tokens(
        "Revenue grew 4% sequentially and 16% year-on-year in Q2 FY27 (QoQ vs YoY)."
    )
    assert "ZX" not in protected
    assert not any(ch.isalpha() for tok, _ in tokens for ch in tok)
    assert [t for t, _ in tokens] == ["[[9901]]", "[[9902]]", "[[9903]]", "[[9904]]", "[[9905]]"]
    assert "27" not in protected
    assert _restore_fiscal_tokens(protected, tokens) == "Revenue grew 4% sequentially and 16% year-on-year in Q2 FY27 (QoQ vs YoY)."


@pytest.mark.parametrize("variant", ["[[9901]]", "[9901]", "[ [ 9901 ] ]", "⟪9901⟫", "[[௯௯௦௧]]"])
def test_numeric_marker_variants_restore(variant: str) -> None:
    _, tokens = _protect_fiscal_tokens("PAT grew 4.7% YoY")
    out = _restore_fiscal_tokens(f"PAT 4.7% {variant} வளர்ந்தது", tokens)
    assert "YoY" in out and "9901" not in out


@pytest.mark.parametrize("lang", sorted(LIVE_LEAKS))
def test_live_transliterated_placeholders_are_restored(lang: str) -> None:
    for text in LIVE_LEAKS[lang]:
        assert has_placeholder_leak(text), text
        _, tokens = _protect_fiscal_tokens("x YoY y QoQ z YoY")
        out = _restore_fiscal_tokens(text, tokens)
        assert not has_placeholder_leak(out), out
        for marker in LEAK_MARKERS:
            assert marker not in out, out
        assert "YoY" in out or "QoQ" in out


def test_live_audit_scorecards_leak_detection_matches_raw_payloads() -> None:
    for lang in ("hi-IN", "ta-IN", "od-IN"):
        live = _live(f"mc_hdfc_{lang}.json")
        if not live:
            continue
        blob = json.dumps(live["items"], ensure_ascii=False)
        assert has_placeholder_leak(blob), lang
    wipro = _live("mc_wipro_hi-IN.json")
    if wipro:
        assert has_placeholder_leak(json.dumps(wipro["items"], ensure_ascii=False))


def test_ordinary_text_is_not_flagged_as_placeholder_leak() -> None:
    for text in ("जेब में 5 रुपये", "the jet flew", "NIM 3.16% (down from 3.3% YoY)", "[Page 4]", "₹1,00,000 கோடி"):
        assert not has_placeholder_leak(text), text


class _LeakyTranslator:
    is_configured = True

    def __init__(self, leak: str) -> None:
        self.leak = leak

    async def translate_text(self, text, *, source_language_code="en-IN", target_language_code="hi-IN", model=None, mode="formal"):
        if "YoY" in text and "NII" in text:
            return SimpleNamespace(translated_text=self.leak)
        prefix = {"ta-IN": "தமிழ்: ", "od-IN": "ଓଡ଼ିଆ: "}.get(target_language_code, "हिंदी: ")
        return SimpleNamespace(translated_text=prefix + text)


def test_scorecard_never_serves_placeholder_leak() -> None:
    canonical = _live("mc_hdfc_en-IN.json") or {
        "overall_verdict": "Steady growth.",
        "items": [{"key": "growth", "title": "Revenue / Growth Trend", "badge": "green", "page": 4,
                   "metric": "NII ₹34,620 cr (+9.7% YoY) · PAT ₹19,510 cr (+4.7% YoY)",
                   "detail": "Standalone NII rose 9.7% YoY to ₹34,620 crore [Page 4]."}],
    }
    leak = "என்ஐஐ ₹34,620 கோடி (+9.7% ஜெட்ஃபஸ்கால்அக்ஸ்ஜெட்) · பிஏடி ₹19,510 கோடி (+4.7% ஜெட்ஃபஸ்கால்அக்ஸ்ஜெட்)"
    out = asyncio.run(translate_scorecard_from_canonical(copy.deepcopy(canonical), "ta-IN", _LeakyTranslator(leak)))
    blob = json.dumps(out, ensure_ascii=False)
    assert not has_placeholder_leak(blob)
    assert "ஜெட்ஃபஸ்கால்" not in blob


# --- 2. Tamil HDFC invented ₹1,00,000 crore ---------------------------------------

EN_GROWTH_DETAIL = (
    "Standalone Net Interest Income rose 9.7% YoY to ₹34,620 crore, while PAT grew 4.7% YoY to "
    "₹19,510 crore, or +12.6% YoY excl. treasury trading gains [Page 4]."
)
TA_INVENTED_DETAIL = (
    "தனித்து செயல்படும் இணையவழி வட்டி வருமானம் 9.7% உயர்ந்து ₹34,620 கோடியாகவும், பிஏடி 4.7% உயர்ந்து "
    "₹19,510 கோடியாகவும் அல்லது +12.6% உயர்ந்து ₹1,00,000 கோடியாகவும் உயர்ந்தது. கருவூல வர்த்தக லாபங்கள். [Page 4]"
)


def test_invented_number_detected_in_live_tamil_growth_detail() -> None:
    live_ta = _live("mc_hdfc_ta-IN.json")
    live_en = _live("mc_hdfc_en-IN.json")
    src = live_en["items"][0]["detail"] if live_en else EN_GROWTH_DETAIL
    ta = live_ta["items"][0]["detail"] if live_ta else TA_INVENTED_DETAIL
    assert "1,00,000" in ta
    assert translation_invents_numbers(src, ta)
    assert translation_invents_numbers(EN_GROWTH_DETAIL, "பிஏடி 4.7% ௧,௦௦,௦௦௦ கோடி")


def test_valid_bn_to_crore_and_same_numbers_are_not_invented() -> None:
    assert not translation_invents_numbers("PAT ₹195.1 bn (+4.7% YoY)", "பிஏடி ₹19,510 கோடி (+4.7% YoY)")
    assert not translation_invents_numbers(EN_GROWTH_DETAIL, "பிஏடி 4.7% உயர்ந்து ₹19,510 கோடி, 9.7% ₹34,620 கோடி +12.6%")
    assert not translation_invents_numbers("NIM 3.16%", "நிம் ௩.௧௬%")


class _InventingTranslator:
    is_configured = True

    async def translate_text(self, text, *, source_language_code="en-IN", target_language_code="ta-IN", model=None, mode="formal"):
        # P0.2 sends the plain-English "Standalone core net interest income ..." to Mayura.
        if text.startswith(("Standalone Net Interest Income", "Standalone core net interest income")):
            return SimpleNamespace(translated_text=TA_INVENTED_DETAIL.replace(" [Page 4]", ""))
        return SimpleNamespace(translated_text="தமிழ்: " + text)


def test_scorecard_rejects_invented_tamil_amount_and_falls_back() -> None:
    live_en = _live("mc_hdfc_en-IN.json")
    canonical = live_en or {"overall_verdict": "Steady.", "items": [
        {"key": "growth", "title": "Revenue / Growth Trend", "badge": "green", "page": 4,
         "metric": "NII ₹34,620 cr (+9.7% YoY) · PAT ₹19,510 cr (+4.7% YoY)", "detail": EN_GROWTH_DETAIL}]}
    out = asyncio.run(translate_scorecard_from_canonical(copy.deepcopy(canonical), "ta-IN", _InventingTranslator()))
    blob = json.dumps(out["items"], ensure_ascii=False)
    assert "1,00,000" not in blob
    assert out["items"][0]["detail"] == canonical["items"][0]["detail"]
    assert out.get("translation_number_mismatch", 0) >= 1


# --- 3. Wipro Hindi sequential margin expansion flipped -----------------------------

WIPRO_HI_MARGIN = (
    "आई.टी. सेवाओं का परिचालन मार्जिन 0.5% बढ़कर 16.5% हो गया, जो शीर्ष पंक्ति में मामूली वृद्धि के "
    "बावजूद अनुशासित लागत निष्पादन को दर्शाता है। [Page 1]"
)


def test_wipro_hindi_sequential_margin_expansion_not_flipped_by_yoy_decline() -> None:
    src = filing_source_text(_index("wipro_q2_fy27"))
    assert "up by 0.5% QoQ and down by 0.2% YoY" in src
    live = _live("mc_wipro_hi-IN.json")
    text = live["items"][1]["detail"] if live else WIPRO_HI_MARGIN
    # Feed the pre-flip sentence (live payload stores the already flipped text).
    text = text.replace("0.5% कम 16.5%", "0.5% बढ़कर 16.5%").replace("मामूली कमी", "मामूली वृद्धि")
    res = verify_qualitative_source_direction(text, src, "hi-IN")
    assert not res["corrected"], res["corrections"]
    assert "0.5% बढ़कर 16.5% हो गया" in res["text"]
    assert "कम" not in res["text"]


def test_wipro_hindi_scorecard_direction_verifier_keeps_expansion() -> None:
    src = filing_source_text(_index("wipro_q2_fy27"))
    payload = {"language_code": "hi-IN", "overall_verdict": "मजबूत नकद रूपांतरण।", "items": [
        {"key": "margins", "title": "मार्जिन", "badge": "green", "page": 1,
         "metric": "संचालन मार्जिन 16.5% (+0.5% QoQ)", "detail": WIPRO_HI_MARGIN}]}
    out = verify_scorecard_direction(copy.deepcopy(payload), src)
    assert "बढ़कर" in out["items"][0]["detail"]
    assert "कम" not in out["items"][0]["detail"]


def test_explicit_yoy_margin_decline_is_still_corrected() -> None:
    src = filing_source_text(_index("wipro_q2_fy27"))
    text = "आई.टी. सेवाओं का परिचालन मार्जिन 16.5% रहा, जो YoY आधार पर अधिक है।"
    res = verify_qualitative_source_direction(text, src, "hi-IN")
    assert res["corrected"]
    assert "कम" in res["text"]


# --- 4. Indic Check a Tip states standalone PAT 4.7% YoY (Page 4) ------------------

LIVE_HI_CLAIM = {
    "claim": "WhatsApp forward: HDFC Bank PAT jumped 20% YoY in Q2 FY27",
    "company": "HDFC Bank",
    "explanation": "WhatsApp forward में HDFC Bank (स्टैंडअलोन) के PAT की YoY वृद्धि दर 20% बताई गई है। लेकिन दिए गए Filing Excerpts के [Page 3] पर स्टैंडअलोन P&L के अनुसार, HDFC Bank का PAT (Profit after tax) Q2 FY27 के लिए ₹ 19,510 करोड़ है, और इसमें YoY वृद्धि दर का कोई स्पष्ट प्रतिशत नहीं दिया गया है। इसलिए 20% YoY की वृद्धि का दावा Filing के डेटा से मेल नहीं खाता।",
    "actual_filing_fact": "[Page 3] के अनुसार, HDFC Bank (स्टैंडअलोन) का Q2 FY27 में Profit after tax (PAT) ₹ 19,510 करोड़ है। इसमें YoY वृद्धि दर का कोई प्रतिशत नहीं दिया गया है।",
    "cited_pages": [3],
}
LIVE_TA_CLAIM = {
    "claim": "WhatsApp forward: HDFC Bank PAT jumped 20% YoY in Q2 FY27",
    "company": "HDFC Bank",
    "explanation": "வாட்ஸ்அப் ஃபார்வர்டில் கூறப்பட்டுள்ளபடி HDFC Bank-இன் PAT 20% YoY அதிகரித்துள்ளது என்பது தவறான தகவலாகும். வழங்கப்பட்ட ஃபைலிங் எக்ஸ்செர்ப்ட்ஸ் Standalone HDFC Bank-இன் Q2 FY27 PAT ₹ 19,510 கோடி ஆக உள்ளது என்பதை மட்டுமே காட்டுகிறது. இந்த Standalone PAT-க்கான YoY வளர்ச்சி விகிதம் ஃபைலிங்கில் வெளிப்படையாகக் குறிப்பிடப்படவில்லை. எனவே, 20% YoY என்ற குறிப்பிட்ட வளர்ச்சி விகிதம் ஃபைலிங்கில் முரண்படுகிறது அல்லது ஆதரிக்கப்படவில்லை.",
    "actual_filing_fact": "Standalane HDFC Bank-இன் Q2 FY27 PAT ₹ 19,510 கோடி ஆக உள்ளது (EPS ₹ 12.7). HDFC Securities Limited-இன் Net profit ₹ 270 கோடி; 26.1% YoY வளர்ந்தது.",
    "cited_pages": [3, 25, 26, 27],
}


def test_standalone_pat_yoy_page_is_hdfc_page_4() -> None:
    assert standalone_pat_yoy_page(_index("hdfc_bank_q2_fy27")) == (4.7, 4)


@pytest.mark.parametrize("name,lang,fallback", [
    ("claim_hdfc_hi-IN.json", "hi-IN", LIVE_HI_CLAIM),
    ("claim_hdfc_ta-IN.json", "ta-IN", LIVE_TA_CLAIM),
])
def test_indic_claim_check_states_standalone_pat_yoy(name: str, lang: str, fallback: dict) -> None:
    live = _live(name) or fallback
    pp = standalone_pat_yoy_page(_index("hdfc_bank_q2_fy27"))
    fields = {k: live[k] for k in ("explanation", "actual_filing_fact", "cited_pages")}
    out = state_standalone_pat_yoy_in_claim(fields, live["claim"], pp, lang, live["company"])
    assert out["_stated"]
    joined = out["explanation"] + " " + out["actual_filing_fact"]
    assert "4.7% YoY" in joined
    assert "[Page 4]" in joined
    assert 4 in out["cited_pages"]
    assert "नहीं दिया" not in joined
    assert "குறிப்பிடப்படவில்லை" not in joined
    # Subsidiary figures stay attributed to the subsidiary.
    if "HDFC Securities" in live["actual_filing_fact"]:
        assert "26.1%" in out["actual_filing_fact"]


def test_claim_guard_ignores_subsidiary_claims() -> None:
    pp = standalone_pat_yoy_page(_index("hdfc_bank_q2_fy27"))
    fields = {"explanation": "HDFC Securities PAT YoY growth is not stated.", "actual_filing_fact": "", "cited_pages": [27]}
    out = state_standalone_pat_yoy_in_claim(fields, "HDFC Securities PAT grew 30% YoY", pp, "en-IN", "HDFC Bank")
    assert not out["_stated"]
    assert out["explanation"] == fields["explanation"]


# --- cache version -----------------------------------------------------------------

def test_scorecard_and_claim_cache_keys_bumped_to_v12_5_1() -> None:
    assert dc.make_key("money-check", "hdfc_bank_q2_fy27", "", "ta-IN").endswith("v12 7")
    assert dc.make_key("claim-check", "hdfc_bank_q2_fy27", "pat", "hi-IN").endswith("v12 7")
    assert not dc.make_key("money-check", "hdfc_bank_q2_fy27", "", "ta-IN").endswith("v12 5")


# --- Independent review fixes (v12.5.1) ---------------------------------------------
WIPRO_HI_SEQUENTIAL = (
    "आई.टी. सेवाओं का परिचालन मार्जिन 0.5% बढ़कर 16.5% हो गया, जो शीर्ष पंक्ति में मामूली वृद्धि के "
    "बावजूद अनुशासित लागत निष्पादन को दर्शाता है। [Page 1]"
)


@pytest.fixture(scope="module")
def wipro_src() -> str:
    return filing_source_text(_index("wipro_q2_fy27"))


# --- 1. Prior-year margin comparisons are still corrected -------------------------------

@pytest.mark.parametrize("lang,text,wrong,right", [
    ("hi-IN", "इस तिमाही में परिचालन मार्जिन 16.5% रहा, जो पिछले साल की तुलना में अधिक है।", "अधिक", "कम"),
    ("hi-IN", "परिचालन मार्जिन 16.5% रहा, जो पिछले साल की तुलना में 0.5 प्रतिशत अधिक है।", "अधिक", "कम"),
    ("mr-IN", "ऑपरेटिंग मार्जिन 16.5% होता, जो मागील वर्षाच्या तुलनेत जास्त आहे.", "जास्त", "कमी"),
    ("ta-IN", "இயக்க மார்ஜின் 16.5% ஆக இருந்தது, இது முந்தைய ஆண்டை விட அதிகம்.", "அதிகம்", "குறைவு"),
    ("te-IN", "ఆపరేటింగ్ మార్జిన్ 16.5% ఉంది, గత సంవత్సరంతో పోలిస్తే ఎక్కువ.", "ఎక్కువ", "తక్కువ"),
])
def test_prior_year_margin_comparison_is_corrected(wipro_src: str, lang: str, text: str, wrong: str, right: str) -> None:
    res = verify_qualitative_source_direction(text, wipro_src, lang)
    assert res["corrected"], (lang, text)
    assert right in res["text"]
    assert wrong not in res["text"]


def test_wipro_true_sequential_expansion_stays_untouched(wipro_src: str) -> None:
    res = verify_qualitative_source_direction(WIPRO_HI_SEQUENTIAL, wipro_src, "hi-IN")
    assert not res["corrected"]
    assert res["text"] == WIPRO_HI_SEQUENTIAL


# --- 2. Check a Tip 4.7% injection guards ----------------------------------------------

def _fields(explanation: str, fact: str = "") -> dict:
    return {"headline": "", "explanation": explanation, "actual_filing_fact": fact, "cited_pages": [3]}


def test_append_fallback_skips_subsidiary_answers() -> None:
    pp = standalone_pat_yoy_page(_index("hdfc_bank_q2_fy27"))
    fields = _fields(
        "HDFC Securities Limited के बारे में दावा।",
        "HDFC Securities Limited का YoY विकास दर फाइलिंग में नहीं दिया गया है।",
    )
    out = state_standalone_pat_yoy_in_claim(fields, "HDFC Bank PAT jumped 20% YoY", pp, "hi-IN", "HDFC Bank")
    assert not out["_stated"]
    assert "4.7%" not in out["actual_filing_fact"]


@pytest.mark.parametrize("claim", [
    "HDFC Bank profit before tax jumped 20% YoY",
    "HDFC Bank PBT grew 20% YoY",
    "HDFC Bank operating profit rose 20% YoY",
    "HDFC Bank EBITDA grew 20% YoY",
    "HDFC Bank net profit margin expanded 20% YoY",
])
def test_non_pat_profit_claims_do_not_get_pat_yoy(claim: str) -> None:
    pp = standalone_pat_yoy_page(_index("hdfc_bank_q2_fy27"))
    fields = _fields("The YoY growth rate is not stated in the filing.")
    out = state_standalone_pat_yoy_in_claim(fields, claim, pp, "en-IN", "HDFC Bank")
    assert not out["_stated"], claim
    assert "4.7%" not in out["explanation"]


def test_parent_pat_claim_still_gets_standalone_pat_yoy() -> None:
    pp = standalone_pat_yoy_page(_index("hdfc_bank_q2_fy27"))
    live = Path("/tmp/audit-v125/claim_hdfc_hi-IN.json")
    if live.exists():
        d = json.loads(live.read_text(encoding="utf-8"))
        fields = {k: d[k] for k in ("headline", "explanation", "actual_filing_fact", "cited_pages")}
        claim = d["claim"]
    else:
        fields = _fields("इसमें YoY वृद्धि दर का कोई स्पष्ट प्रतिशत नहीं दिया गया है।")
        claim = "WhatsApp forward: HDFC Bank PAT jumped 20% YoY in Q2 FY27"
    out = state_standalone_pat_yoy_in_claim(fields, claim, pp, "hi-IN", "HDFC Bank")
    assert out["_stated"]
    assert "4.7% YoY" in out["explanation"] + out["actual_filing_fact"]
    assert 4 in out["cited_pages"]


# --- 3. Asymmetric marker brackets ------------------------------------------------------

@pytest.mark.parametrize("marker", ["[[9901]]", "[[9901]", "[9901]]", "[9901]", "[ [ 9901 ]", "[ [ 9901 ] ]"])
def test_asymmetric_marker_brackets_restore_cleanly(marker: str) -> None:
    _, tokens = _protect_fiscal_tokens("PAT grew 4.7% YoY")
    out = _restore_fiscal_tokens(f"लाभ 4.7% {marker} बढ़ा", tokens)
    assert out == "लाभ 4.7% YoY बढ़ा", out
    assert "[" not in out and "]" not in out
