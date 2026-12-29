"""Bhav Day-1 Phase 1 P0.2: Indic scorecard semantic mistranslations and English paragraph leaks.

Live references: /workspace/p02/mc_*_<lang>.json (live v12.5 scorecards, fetched 28 Dec 2026).
"""

from __future__ import annotations

import asyncio
import copy
import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend import demo_cache as dc
from backend.rag import (
    PRESET_MONEY_CHECKS,
    check_scorecard_no_english_paragraphs,
    collapse_doubled_closing_parens,
    repair_indic_financial_semantics,
    simplify_financial_english_for_translation,
    split_scorecard_sentences,
    strip_identifier_digits,
    translate_scorecard_from_canonical,
    translation_preserves_numbers,
)

LIVE = Path("/workspace/p02")
LANGS = ["hi-IN", "ta-IN", "gu-IN", "od-IN"]
COMPANIES = ["hdfc_bank_q2_fy27", "icici_bank_q2_fy27", "bharti_airtel_q2_fy27", "reliance_q2_fy27", "wipro_q2_fy27"]


def _live(name: str) -> dict | None:
    p = LIVE / name
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except ValueError:
        return None


def _fields(payload: dict) -> list[str]:
    out = [str(payload.get("overall_verdict") or "")]
    for it in payload.get("items") or []:
        out += [str(it.get(k) or "") for k in ("metric", "detail", "watch_out")]
    return out


# --- 1. Pre-translation simplification ------------------------------------------------

@pytest.mark.parametrize("src,want", [
    ("or +12.6% YoY excl. treasury trading gains", "or +12.6% YoY excluding one-time treasury trading gains"),
    ("or +12.6% YoY excluding treasury trading gains", "or +12.6% YoY excluding one-time treasury trading gains"),
    ("vs 12.6% ex-treasury gains", "vs 12.6% excluding one-time treasury gains"),
    ("Gross NPA 1.11% · Ex-Agri 0.87%", "Gross NPA 1.11% · excluding agriculture loans 0.87%"),
    ("Gross NPA at 1.11% (0.87% ex-agri)", "Gross NPA at 1.11% (0.87% excluding agriculture loans)"),
    ("Standalone Net Interest Income rose 9.7% YoY", "Standalone core net interest income rose 9.7% YoY"),
    ("NIM drift & 4.7% headline PAT pace", "Net Interest Margin pressure & 4.7% reported PAT pace"),
    ("Steady core deposit growth and low 1.11% GNPA, but watch NIM",
     "Steady core deposit growth and bad loans (Gross NPA) stayed low at 1.11%, but watch NIM"),
])
def test_pre_translation_simplification_of_idioms(src: str, want: str) -> None:
    out = simplify_financial_english_for_translation(src)
    assert out == want
    assert simplify_financial_english_for_translation(out) == out  # idempotent
    # Numbers are never changed by the simplification.
    assert re.findall(r"\d+(?:\.\d+)?", out) == re.findall(r"\d+(?:\.\d+)?", src)


def test_simplification_leaves_non_financial_headline_alone() -> None:
    assert simplify_financial_english_for_translation("Read the headline of the filing") == "Read the headline of the filing"


class _Recorder:
    is_configured = True

    def __init__(self, prefix: str) -> None:
        self.prefix = prefix
        self.seen: list[str] = []

    async def translate_text(self, text, *, source_language_code="en-IN", target_language_code="hi-IN", model=None, mode="formal"):
        self.seen.append(text)
        return SimpleNamespace(translated_text=self.prefix + text)


def test_mayura_receives_plain_english_for_hdfc_canonical() -> None:
    tr = _Recorder("हिंदी ")
    asyncio.run(translate_scorecard_from_canonical(copy.deepcopy(PRESET_MONEY_CHECKS["hdfc_bank_q2_fy27"]), "hi-IN", tr))
    blob = " | ".join(tr.seen)
    assert tr.seen
    for idiom in ("excl.", "Ex-Agri", "ex-agri", "headline", "Standalone Net Interest", "low 1.11% GNPA"):
        assert idiom not in blob, idiom
    assert "excluding one-time treasury trading gains" in blob
    assert "excluding agriculture loans" in blob
    assert "standalone core net interest income" in blob.lower()
    assert "bad loans (Gross NPA) stayed low at 1.11%" in blob


# --- 2. Post-translation semantic repairs ---------------------------------------------

def test_hindi_bina_shart_repaired_only_for_excluding() -> None:
    live = _live("mc_hdfc_bank_hi-IN.json")
    bad = live["items"][0]["detail"] if live else (
        "स्वतंत्र नेट ब्याज आय 9.7% YoY बढ़कर 34,620 करोड़ रुपये हो गई, जबकि पी.ए.टी. 4.7% YoY बढ़कर "
        "19,510 करोड़ रुपये या +12.6% YoY बिना शर्त बढ़ गया। कोष व्यापार लाभ। [Page 4]"
    )
    assert "बिना शर्त" in bad
    src = "Standalone Net Interest Income rose 9.7% YoY to ₹34,620 crore, while PAT grew 4.7% YoY to ₹19,510 crore, or +12.6% YoY excl. treasury trading gains [Page 4]."
    fixed = repair_indic_financial_semantics(bad, "hi-IN", src)
    assert "बिना शर्त" not in fixed and "को छोड़कर" in fixed
    assert "कोष व्यापार लाभ।" not in fixed.replace("ट्रेडिंग लाभ", "")
    for n in ("9.7%", "34,620", "4.7%", "19,510", "12.6%", "[Page 4]"):
        assert n in fixed
    # Not an "excluding" source: leave a genuine "unconditionally" alone.
    assert repair_indic_financial_semantics("यह बिना शर्त लागू है", "hi-IN", "This applies unconditionally") == "यह बिना शर्त लागू है"
    assert repair_indic_financial_semantics("+12.6% बिना शर्त", "hi-IN", "+12.6% excluding treasury") == "+12.6% को छोड़कर"


def test_tamil_semantic_repairs() -> None:
    live = _live("mc_hdfc_bank_ta-IN.json")
    if live:
        growth = live["items"][0]["detail"]
        balance = live["items"][2]["metric"]
        watch = live["items"][3]["metric"]
    else:
        growth, balance, watch = "தனித்து செயல்படும் இணையவழி வட்டி வருமானம் 9.7%", "மொத்த என்பிஏ 1.11% · முன்னாள் வேளாண்மை 0.87%", "NIM இடப்பெயர்ச்சி மற்றும் 4.7% தலைப்பற்ற PAT வேகம்"
    g = repair_indic_financial_semantics(growth, "ta-IN", "Standalone Net Interest Income rose 9.7% YoY")
    assert "இணையவழி வட்டி" not in g and "இணைய வட்டி" not in g
    assert "நிகர வட்டி" in g
    assert repair_indic_financial_semantics("தனி இணைய வட்டி வருமானம்", "ta-IN", "Standalone net interest income") == "தனி நிகர வட்டி வருமானம்"
    b = repair_indic_financial_semantics(balance, "ta-IN", "Gross NPA 1.11% · Ex-Agri 0.87%")
    assert "முன்னாள் வேளாண்" not in b and "விவசாயக் கடன்கள் தவிர" in b
    assert "1.11%" in b and "0.87%" in b
    w = repair_indic_financial_semantics(watch, "ta-IN", "NIM drift & 4.7% headline PAT pace")
    assert "தலைப்பற்ற" not in w and "அறிக்கை செய்யப்பட்ட" in w


def test_gujarati_low_gnpa_repair() -> None:
    live = _live("mc_hdfc_bank_gu-IN.json")
    bad = live["overall_verdict"] if live else "સતત કોર ડિપોઝિટ વૃદ્ધિ અને 1.11% જી.એન.પી.એ. ની ઓછી વૃદ્ધિ, પરંતુ"
    assert "ઓછી વૃદ્ધિ" in bad
    fixed = repair_indic_financial_semantics(bad, "gu-IN", "Steady core deposit growth and low 1.11% GNPA, but watch NIM")
    assert "ની ઓછી વૃદ્ધિ" not in fixed
    assert "ઓછું Gross NPA (ખરાબ લોન)" in fixed
    assert "1.11%" in fixed
    assert "ઓછું Gross NPA" in repair_indic_financial_semantics("GNPA ની ઓછી વૃદ્ધિ", "gu-IN", "low GNPA")


def test_odia_headline_repair_not_per_capita() -> None:
    live = _live("mc_hdfc_bank_od-IN.json")
    bad = live["items"][3]["metric"] if live else "NIM ପ୍ରବାହ ଓ ମୁଣ୍ଡ ପିଛା 4.7% ମୁଣ୍ଡ ପିଛା ପି.ଏ.ଟି. ଗତି"
    assert "ମୁଣ୍ଡ ପିଛା" in bad
    fixed = repair_indic_financial_semantics(bad, "od-IN", "NIM drift & 4.7% headline PAT pace")
    assert "ମୁଣ୍ଡ ପିଛା" not in fixed
    assert "ରିପୋର୍ଟ ହୋଇଥିବା" in fixed
    assert fixed.count("ରିପୋର୍ଟ ହୋଇଥିବା") == 1
    assert "4.7%" in fixed
    # Genuine "per capita" keeps "ମୁଣ୍ଡ ପିଛା".
    assert repair_indic_financial_semantics("ମୁଣ୍ଡ ପିଛା ଆୟ", "od-IN", "per capita income") == "ମୁଣ୍ଡ ପିଛା ଆୟ"
    assert repair_indic_financial_semantics("ମୁଣ୍ଡ ପିଛା ଆୟ", "od-IN", "income per head") == "ମୁଣ୍ଡ ପିଛା ଆୟ"


class _MistranslatingTamil:
    """Simulates Mayura returning the observed Tamil mistranslations."""
    is_configured = True

    async def translate_text(self, text, *, source_language_code="en-IN", target_language_code="ta-IN", model=None, mode="formal"):
        out = "தமிழ் " + text
        out = out.replace("Ex-Agri", "முன்னாள் வேளாண்").replace("headline", "தலைப்பற்ற")
        out = out.replace("Net Interest", "இணைய வட்டி")
        return SimpleNamespace(translated_text=out)


def test_end_to_end_scorecard_repairs_tamil_mistranslations_from_old_canonical() -> None:
    canonical = {
        "filing_id": "hdfc_bank_q2_fy27", "company": "HDFC Bank", "language_code": "en-IN",
        "overall_verdict": "Steady core deposit growth and low 1.11% GNPA.",
        "items": [
            {"key": "growth", "metric": "NII", "detail": "Standalone Net Interest Income rose 9.7% YoY [Page 4]."},
            {"key": "balance_sheet", "metric": "Gross NPA 1.11% · Ex-Agri 0.87%", "detail": "Gross NPA at 1.11% (0.87% ex-agri) [Page 3]."},
            {"key": "watch_out", "metric": "NIM drift & 4.7% headline PAT pace", "detail": "Reported PAT grew 4.7% YoY [Page 4]."},
        ],
    }
    out = asyncio.run(translate_scorecard_from_canonical(canonical, "ta-IN", _MistranslatingTamil()))
    blob = json.dumps(out, ensure_ascii=False)
    for bad in ("முன்னாள் வேளாண்", "தலைப்பற்ற", "இணைய வட்டி", "இணையவழி வட்டி"):
        assert bad not in blob, bad


# --- 3. Canonical presets are plain English --------------------------------------------

@pytest.mark.parametrize("fid", COMPANIES)
def test_canonical_presets_have_no_mayura_trap_idioms(fid: str) -> None:
    preset = PRESET_MONEY_CHECKS[fid]
    for text in _fields(preset):
        assert not re.search(r"\bexcl\.", text, re.IGNORECASE), text
        assert not re.search(r"\bex[-\s]agri\b", text, re.IGNORECASE), text
        assert not re.search(r"\bheadline\b", text, re.IGNORECASE), text
        assert not re.search(r"\bex[-\s]treasury\b", text, re.IGNORECASE), text
        assert not re.search(r"\bstandalone\s+net\s+interest\b", text, re.IGNORECASE), text
        assert not re.search(r"\blow\s+\d+(?:\.\d+)?%\s+GNPA\b", text, re.IGNORECASE), text
        # Already plain: the simplifier is a no-op on canonical presets.
        assert simplify_financial_english_for_translation(text) == text, text


def test_hdfc_preset_numbers_unchanged() -> None:
    blob = " ".join(_fields(PRESET_MONEY_CHECKS["hdfc_bank_q2_fy27"]))
    for n in ("1.11%", "0.87%", "9.7%", "4.7%", "12.6%", "3.16%", "3.3%", "16.8%", "₹34,620", "₹19,510", "[Page 4]", "[Page 3]"):
        assert n in blob, n


# --- 4. English paragraph leaks ---------------------------------------------------------

REL_WATCH = "A large share of the quarterly jump came from cyclical O2C EBITDA (+67.9% YoY); verify refining-margin sustainability before extrapolating [Page 1]."


def test_identifier_digit_in_o2c_is_not_a_required_figure() -> None:
    assert strip_identifier_digits("O2C 67.9% ஓ2சி") == "OC 67.9% ஓசி"
    assert strip_identifier_digits("Q2 FY27 1.18x") == "Q2 FY27 1.18x"
    spelled = "காலாண்டு உயர்வில் பெரும் பங்கு சுழற்சி சார்ந்த எண்ணெய் முதல் இரசாயன EBITDA (+67.9% YoY) இலிருந்து வந்தது; கூடுதலாக கணிப்பதற்கு முன் சுத்திகரிப்பு மார்ஜின் நிலைத்தன்மையை சரிபார்க்கவும்."
    # Old strict behaviour counted the "2" of O2C as a dropped figure.
    assert not translation_preserves_numbers(REL_WATCH, spelled)
    assert translation_preserves_numbers(REL_WATCH, spelled, ignore_identifier_digits=True)
    # A genuinely dropped figure is still caught.
    assert not translation_preserves_numbers(REL_WATCH, spelled.replace("67.9", ""), ignore_identifier_digits=True)


class _TamilO2CSpelledOut:
    """Mayura renders O2C in words (dropping the label digit) and echoes English when the
    whole multi-clause paragraph is sent, but translates each sentence."""
    is_configured = True

    def __init__(self) -> None:
        self.calls: list[str] = []

    async def translate_text(self, text, *, source_language_code="en-IN", target_language_code="ta-IN", model=None, mode="formal"):
        self.calls.append(text)
        table = {
            "A large share of the quarterly jump came from cyclical O2C EBITDA (+67.9% YoY)":
                "காலாண்டு உயர்வில் பெரும் பங்கு சுழற்சி சார்ந்த எண்ணெய் முதல் இரசாயன EBITDA (+67.9% YoY) இலிருந்து வந்தது",
            "verify refining-margin sustainability before extrapolating":
                "கூடுதலாக கணிப்பதற்கு முன் சுத்திகரிப்பு மார்ஜின் நிலைத்தன்மையை சரிபார்க்கவும்",
        }
        key = text.strip().rstrip(";.").strip()
        if key in table:
            return SimpleNamespace(translated_text=table[key])
        if ";" in text and "O2C" in text:
            # Whole paragraph: echo English (live failure mode) ...
            return SimpleNamespace(translated_text=text)
        return SimpleNamespace(translated_text="தமிழ் மொழிபெயர்ப்பு வாக்கியம் இங்கே உள்ளது " + text.replace("O2C", "எண்ணெய் முதல் இரசாயன"))


def test_reliance_tamil_watch_out_no_longer_falls_back_to_english() -> None:
    live = _live("mc_reliance_ta-IN.json")
    if live:
        assert live["items"][3]["detail"].startswith("A large share of the quarterly jump")
        assert "items[3].detail" in check_scorecard_no_english_paragraphs(live, "ta-IN")
    canonical = copy.deepcopy(PRESET_MONEY_CHECKS["reliance_q2_fy27"])
    tr = _TamilO2CSpelledOut()
    out = asyncio.run(translate_scorecard_from_canonical(canonical, "ta-IN", tr))
    detail = out["items"][3]["detail"]
    assert re.search(r"[\u0b80-\u0bff]", detail), detail
    assert "A large share of the quarterly jump" not in detail
    assert "67.9%" in detail and "[Page 1]" in detail
    assert check_scorecard_no_english_paragraphs(out, "ta-IN") == []


class _SentenceOnlyTranslator:
    """Returns English for any multi-sentence input, translates single sentences."""
    is_configured = True

    async def translate_text(self, text, *, source_language_code="en-IN", target_language_code="od-IN", model=None, mode="formal"):
        if len(split_scorecard_sentences(text)) > 1:
            return SimpleNamespace(translated_text=text)
        return SimpleNamespace(translated_text="ଓଡ଼ିଆ ଅନୁବାଦ " + text)


@pytest.mark.parametrize("lang,prefix", [("od-IN", "ଓଡ଼ିଆ"), ("gu-IN", "ગુજરાતી"), ("hi-IN", "हिंदी"), ("ta-IN", "தமிழ்")])
def test_multi_sentence_english_echo_is_retried_sentence_by_sentence(lang: str, prefix: str) -> None:
    class _T(_SentenceOnlyTranslator):
        async def translate_text(self, text, *, source_language_code="en-IN", target_language_code=lang, model=None, mode="formal"):
            if len(split_scorecard_sentences(text)) > 1:
                return SimpleNamespace(translated_text=text)
            return SimpleNamespace(translated_text=(prefix + " ") * 12 + text)

    canonical = copy.deepcopy(PRESET_MONEY_CHECKS["hdfc_bank_q2_fy27"])
    out = asyncio.run(translate_scorecard_from_canonical(canonical, lang, _T()))
    assert check_scorecard_no_english_paragraphs(out, lang) == []
    for text in _fields(out):
        if text:
            assert prefix in text, text


def test_sentence_split_keeps_decimals_together() -> None:
    parts = split_scorecard_sentences("PAT grew 4.7% YoY. NIM was 3.16%; check next quarter [Page 4].")
    assert parts == ["PAT grew 4.7% YoY.", "NIM was 3.16%;", "check next quarter [Page 4]."]


def test_english_paragraph_check_ignores_short_latin_metrics_and_english_mode() -> None:
    payload = {"language_code": "ta-IN", "overall_verdict": "வருவாய் உயர்ந்தது",
               "items": [{"metric": "EBITDA ₹62,409 cr (+23.9% YoY)", "detail": "EBITDA ₹62,409 கோடியை எட்டியது [Page 1]."}]}
    assert check_scorecard_no_english_paragraphs(payload) == []
    en = copy.deepcopy(PRESET_MONEY_CHECKS["reliance_q2_fy27"])
    assert check_scorecard_no_english_paragraphs(en, "en-IN") == []
    leak = {"language_code": "gu-IN", "overall_verdict": "ઠીક છે", "items": [
        {"metric": "ઠીક", "detail": "India revenue grew 9.4% YoY vs 16.7% consolidated, so sustained ARPU gains remain key to watch [Page 2]."}]}
    assert check_scorecard_no_english_paragraphs(leak) == ["items[0].detail"]


def test_invented_number_still_rejected_after_sentence_retry() -> None:
    class _Invent:
        is_configured = True

        async def translate_text(self, text, *, source_language_code="en-IN", target_language_code="ta-IN", model=None, mode="formal"):
            return SimpleNamespace(translated_text="தமிழ் " + text + " ₹1,00,000")

    canonical = copy.deepcopy(PRESET_MONEY_CHECKS["reliance_q2_fy27"])
    out = asyncio.run(translate_scorecard_from_canonical(canonical, "ta-IN", _Invent()))
    assert "1,00,000" not in json.dumps(out, ensure_ascii=False)
    assert out["items"][3]["detail"] == canonical["items"][3]["detail"]


# --- 5. Doubled "))" --------------------------------------------------------------------

@pytest.mark.parametrize("lang", LANGS)
def test_no_stray_doubled_closing_parens_in_translated_scorecards(lang: str) -> None:
    prefix = {"hi-IN": "हिंदी", "ta-IN": "தமிழ்", "gu-IN": "ગુજરાતી", "od-IN": "ଓଡ଼ିଆ"}[lang]

    class _Doubler:
        is_configured = True

        async def translate_text(self, text, *, source_language_code="en-IN", target_language_code=lang, model=None, mode="formal"):
            return SimpleNamespace(translated_text=prefix + " " + text.replace(")", "))"))

    for fid in COMPANIES:
        out = asyncio.run(translate_scorecard_from_canonical(copy.deepcopy(PRESET_MONEY_CHECKS[fid]), lang, _Doubler()))
        for text in _fields(out):
            assert "))" not in text, (fid, lang, text)
    for company in ("hdfc_bank", "reliance", "bharti_airtel", "icici_bank", "wipro"):
        live = _live(f"mc_{company}_{lang}.json")
        if live and "items" in live:
            for text in _fields(live):
                assert "))" not in collapse_doubled_closing_parens(text)


def test_scorecard_cache_schema_bumped_for_p02() -> None:
    assert dc.make_key("money-check", "hdfc_bank_q2_fy27", "", "ta-IN").endswith("v12 7")
