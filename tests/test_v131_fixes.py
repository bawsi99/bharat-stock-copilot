"""v13.1: Indic scorecard tiles, Compare preset language, Gujarati term leaks, hint CSS."""

from __future__ import annotations

import asyncio
import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

from backend.rag import (
    apply_compare_p05,
    ascii_digits,
    localize_gujarati_financial_terms,
    polish_claim_verdict_clarity,
    translate_scorecard_field,
)

ROOT = Path(__file__).resolve().parent.parent
LANGS = (
    "en-IN", "hi-IN", "ta-IN", "te-IN", "kn-IN", "mr-IN",
    "bn-IN", "gu-IN", "ml-IN", "pa-IN", "od-IN",
)
SCRIPT = {
    "hi-IN": (0x0900, 0x097F),
    "mr-IN": (0x0900, 0x097F),
    "bn-IN": (0x0980, 0x09FF),
    "pa-IN": (0x0A00, 0x0A7F),
    "gu-IN": (0x0A80, 0x0AFF),
    "od-IN": (0x0B00, 0x0B7F),
    "ta-IN": (0x0B80, 0x0BFF),
    "te-IN": (0x0C00, 0x0C7F),
    "kn-IN": (0x0C80, 0x0CFF),
    "ml-IN": (0x0D00, 0x0D7F),
}
Q1 = "Compare Q2 FY27 headline revenue, profit after tax, and YoY growth across these companies in a clean table."
Q2 = "Compare operating margins, profitability, and balance sheet strength (cash, debt, or capital adequacy) across these companies."
Q3 = "Summarize the single biggest growth driver and biggest risk for each company in Q2 FY27."

MARGIN = (
    "Net Interest Margin stood at 3.16% (3.32% on IEA), easing from 3.3% in Q2 FY26 "
    "as deposit costs stayed firm [Page 3]."
)
WATCH = (
    "Reported PAT grew only 4.7% YoY vs 12.6% excluding one-time treasury gains, and NIM has drifted "
    "down to 3.16% — check whether deposit repricing stabilizes margins before buying [Page 3, Page 4]."
)
ODIA_MARGIN = (
    "ନିଟ୍ ସୁଧ ମାର୍ଜିନ୍ ୩.୧୬% (ଆଇଇଏ ଉପରେ ୩.୩୨%) ରହିଥିଲା, "
    "Q2 FY26 ର ୩.୩% ଠାରୁ କମିଛି କାରଣ ଜମା ଖର୍ଚ୍ଚ ସ୍ଥିର ରହିଥିଲା [Page ୩]."
)


def _has_script(text: str, lang: str) -> bool:
    lo, hi = SCRIPT[lang]
    return any(lo <= ord(ch) <= hi for ch in text)


def _odia_digits(text: str) -> str:
    return "".join(ch for ch in text if 0x0B66 <= ord(ch) <= 0x0B6F)


class _OdiaDigitMayura:
    is_configured = True

    async def translate_text(self, text, **kwargs):
        return SimpleNamespace(translated_text=ODIA_MARGIN)


class _ClauseMayura:
    """Whole sentence (formal and colloquial) echoes English. Each clause is Odia."""

    is_configured = True

    def __init__(self) -> None:
        self.modes: list[str] = []

    async def translate_text(self, text, **kwargs):
        self.modes.append(kwargs.get("mode") or "formal")
        if ", and " in text or "—" in text:
            return SimpleNamespace(translated_text=text)
        if "4.7" in text:
            return SimpleNamespace(translated_text="ରିପୋର୍ଟ ହୋଇଥିବା ଲାଭ କେବଳ 4.7% ବଢ଼ିଛି ଏବଂ ଏକକାଳୀନ ଲାଭ ବାଦ ଦେଲେ 12.6% ବଢ଼ିଛି")
        if "3.16" in text:
            return SimpleNamespace(translated_text="ନିଟ୍ ସୁଧ ମାର୍ଜିନ୍ 3.16% କୁ ଖସି ଆସିଛି")
        return SimpleNamespace(translated_text="କିଣିବା ପୂର୍ବରୁ ଜମା ଖର୍ଚ୍ଚ ସ୍ଥିର ହେଲେ ମାର୍ଜିନ୍ ଟିକେ ରହିବ କି ନାହିଁ ଦେଖନ୍ତୁ")


class _SarvamTile:
    """Mayura echoes English. Sarvam 105B returns a quoted Odia tile."""

    is_configured = True

    def __init__(self, content: str) -> None:
        self.content = content
        self.chats: list[list[dict]] = []

    async def translate_text(self, text, **kwargs):
        return SimpleNamespace(translated_text=text)

    async def chat_completion(self, messages, **kwargs):
        self.chats.append(messages)
        return SimpleNamespace(content=self.content)


def test_ascii_digits_cover_all_nine_indic_scripts() -> None:
    for base in (0x0966, 0x09E6, 0x0A66, 0x0AE6, 0x0B66, 0x0BE6, 0x0C66, 0x0CE6, 0x0D66):
        native = "".join(chr(base + d) for d in range(10))
        assert ascii_digits(native) == "0123456789"


def test_odia_scorecard_native_digits_are_normalized_and_accepted() -> None:
    text, lost = asyncio.run(translate_scorecard_field(_OdiaDigitMayura(), MARGIN, "od-IN"))
    assert lost is False
    assert _has_script(text, "od-IN")
    assert _odia_digits(text) == ""
    assert "3.16%" in text and "3.32%" in text and "3.3%" in text
    assert "Q2 FY26" in text
    assert "[Page 3]" in text
    assert text.count("[Page 3]") == 1
    assert "Net Interest Margin stood at" not in text


def test_single_sentence_mayura_failure_uses_clause_split() -> None:
    client = _ClauseMayura()
    text, lost = asyncio.run(translate_scorecard_field(client, WATCH, "od-IN"))
    assert lost is False
    assert "modern-colloquial" in client.modes
    assert _has_script(text, "od-IN")
    assert "4.7%" in text and "12.6%" in text and "3.16%" in text
    assert "[Page 3, Page 4]" in text
    assert "Reported PAT grew only" not in text
    assert "check whether deposit repricing" not in text


def test_single_sentence_mayura_failure_uses_sarvam_chat_and_strips_quotes() -> None:
    body = (
        "ନିଟ୍ ସୁଧ ମାର୍ଜିନ୍ 3.16% (ଆଇଇଏ ଉପରେ 3.32%) ରହିଥିଲା, "
        "Q2 FY26 ର 3.3% ଠାରୁ କମିଛି କାରଣ ଜମା ଖର୍ଚ୍ଚ ସ୍ଥିର ରହିଥିଲା [Page 3]."
    )
    client = _SarvamTile("“" + body + "”")
    text, lost = asyncio.run(translate_scorecard_field(client, MARGIN, "od-IN"))
    assert lost is False
    assert client.chats
    user = client.chats[0][-1]["content"]
    assert "3.16%" in user and "[Page N]" in user
    assert text.startswith("ନିଟ୍")
    assert not text.startswith(("“", '"', "`"))
    assert "3.16%" in text and "3.32%" in text and "3.3%" in text
    assert "Q2 FY26" in text and "[Page 3]" in text
    assert _has_script(text, "od-IN")


def test_sarvam_chat_that_invents_a_number_falls_back_to_english() -> None:
    client = _SarvamTile("ନିଟ୍ ସୁଧ ମାର୍ଜିନ୍ 99.9% [Page 3].")
    text, lost = asyncio.run(translate_scorecard_field(client, MARGIN, "od-IN"))
    assert text == MARGIN
    assert lost is False


def test_gujarati_financial_terms_are_localized_without_touching_numbers_or_other_languages() -> None:
    src = "Filing Excerpts અનુસાર Standalone HDFC Bank નો Net profit ગયા વર્ષથી growth 4.7% છે [HDFC Bank, Page 4]."
    out = localize_gujarati_financial_terms(src, "gu-IN")
    assert "ફાઇલિંગ અંશો" in out
    assert "સ્ટેન્ડઅલોન HDFC" in out
    assert "ચોખ્ખો નફો" in out
    assert "વૃદ્ધિ" in out
    assert "4.7%" in out
    assert "[HDFC Bank, Page 4]" in out
    assert "Filing Excerpts" not in out
    assert "Net profit" not in out
    assert "growth" not in out.lower()
    assert "Standalone" not in out
    assert localize_gujarati_financial_terms(out, "gu-IN") == out
    assert localize_gujarati_financial_terms(src, "hi-IN") == src
    assert localize_gujarati_financial_terms(src, "od-IN") == src
    english = "Standalone PAT 4.7% YoY growth [Page 4]."
    assert localize_gujarati_financial_terms(english, "gu-IN") == english
    pat = "અહેવાલમાં Standalone PAT 4.7% છે [Page 4]."
    assert "Standalone PAT" in localize_gujarati_financial_terms(pat, "gu-IN")
    far = "YoY Growth\n" + ("x" * 80) + " ગુજરાતી લખાણ 4.7%"
    assert "YoY Growth" in localize_gujarati_financial_terms(far, "gu-IN")


def test_gujarati_claim_and_compare_post_process_use_the_term_helper() -> None:
    explanation = "Filing Excerpts અનુસાર Standalone Wipro નો Net profit ગયા વર્ષથી growth 4.7% છે [Wipro, Page 1]."
    payload = polish_claim_verdict_clarity(
        {
            "verdict": "FALSE",
            "headline": "ખોટું — Standalone Wipro",
            "explanation": explanation,
            "actual_filing_fact": "Net profit 4.7% [Page 1] ગુજરાતીમાં.",
        },
        "gu-IN",
    )
    assert "સ્ટેન્ડઅલોન Wipro" in payload["headline"]
    assert "ફાઇલિંગ અંશો" in payload["explanation"]
    assert "ચોખ્ખો નફો" in payload["explanation"] and "વૃદ્ધિ" in payload["explanation"]
    assert "[Wipro, Page 1]" in payload["explanation"] and "4.7%" in payload["explanation"]
    assert "ચોખ્ખો નફો" in payload["actual_filing_fact"]
    assert "[Page 1]" in payload["actual_filing_fact"]

    compared = apply_compare_p05(
        {
            "language_code": "gu-IN",
            "filing_ids": [],
            "question": "custom gujarati compare",
            "answer": explanation,
            "spoken_summary": "ટૂંકમાં growth 4.7% [Wipro, Page 1].",
            "model": "test",
        },
        None,
    )
    assert "ફાઇલિંગ અંશો" in compared["answer"]
    assert "[Wipro, Page 1]" in compared["answer"] and "4.7%" in compared["answer"]
    assert "વૃદ્ધિ" in compared["spoken_summary"]
    assert "[Wipro, Page 1]" in compared["spoken_summary"]
    assert "growth" not in compared["spoken_summary"].lower()


def test_compare_questions_exist_for_every_language_and_ui_keeps_canonical_english() -> None:
    app = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    i18n = (ROOT / "frontend" / "i18n.js").read_text(encoding="utf-8")
    assert 'i18nT("compare.q1"' in app
    assert 'i18nT("compare.q2"' in app
    assert 'i18nT("compare.q3"' in app
    assert "compareQuestionForApi" in app
    assert app.count("syncCompareInputLanguage();") >= 2
    listener = app.index('window.addEventListener("bhav:languagechange"')
    assert app[listener:].count("syncCompareInputLanguage();") >= 2
    for q in (Q1, Q2, Q3):
        assert f'data-canonical-q="{q}"' in html
        assert f'data-q="{q}"' in html
    assert Q1 in i18n and Q2 in i18n and Q3 in i18n

    script = r"""
const fs = require("fs");
const vm = require("vm");
const app = fs.readFileSync(process.argv[1], "utf8");
const i18nSrc = fs.readFileSync(process.argv[2], "utf8");
const sandbox = {
  window: { localStorage: { getItem: () => null, setItem: () => {} }, dispatchEvent: () => {} },
  document: {
    readyState: "complete",
    documentElement: { lang: "en", dataset: {} },
    querySelectorAll: () => [],
    getElementById: () => null,
    addEventListener: () => {},
  },
  CustomEvent: function (name, init) { this.type = name; this.detail = init && init.detail; },
};
vm.runInNewContext(i18nSrc, sandbox);
const TRANSLATIONS = sandbox.window.BhavI18n.TRANSLATIONS;
const start = app.indexOf("const COMPARE_CANONICAL_QS");
const end = app.indexOf("function syncCompareCheckboxCap");
const helpers = app.slice(start, end);
const ctx = { TRANSLATIONS, window: { BhavI18n: { TRANSLATIONS } }, out: null };
vm.createContext(ctx);
vm.runInContext(`
let lang = "en-IN";
function i18nT(key, fallback) {
  const dict = TRANSLATIONS[lang] || TRANSLATIONS["en-IN"];
  return Object.prototype.hasOwnProperty.call(dict, key) ? dict[key] : (fallback || key);
}
const input = { value: "", dataset: {} };
function $(id) { return id === "compareInput" ? input : null; }
${helpers}
input.value = COMPARE_CANONICAL_QS[0];
lang = "ta-IN";
syncCompareInputLanguage();
const shownTa = input.value;
const apiTa = compareQuestionForApi(input);
lang = "gu-IN";
syncCompareInputLanguage();
const shownGu = input.value;
const apiGu = compareQuestionForApi(input);
input.value = "મારો પોતાનો પ્રશ્ન 4.7%";
const apiEdited = compareQuestionForApi(input);
lang = "hi-IN";
syncCompareInputLanguage();
const afterEdit = input.value;
input.value = TRANSLATIONS["od-IN"]["compare.q3"];
input.dataset.canonicalQ = COMPARE_CANONICAL_QS[2];
input.dataset.compareShown = input.value;
const apiOd = compareQuestionForApi(input);
out = {
  langs: Object.keys(TRANSLATIONS),
  bundles: TRANSLATIONS,
  canonical: COMPARE_CANONICAL_QS,
  shownTa, apiTa, shownGu, apiGu, apiEdited, afterEdit, apiOd,
};
`, ctx);
    console.log(JSON.stringify(ctx.out));
"""
    proc = subprocess.run(
        ["node", "-e", script, str(ROOT / "frontend" / "app.js"), str(ROOT / "frontend" / "i18n.js")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout
    data = json.loads(proc.stdout)
    assert data["canonical"] == [Q1, Q2, Q3]
    assert data["apiTa"] == Q1 and data["apiGu"] == Q1 and data["apiOd"] == Q3
    assert data["shownTa"] != Q1 and _has_script(data["shownTa"], "ta-IN")
    assert data["shownGu"] != Q1 and _has_script(data["shownGu"], "gu-IN")
    assert data["apiEdited"] == "મારો પોતાનો પ્રશ્ન 4.7%"
    assert data["afterEdit"] == "મારો પોતાનો પ્રશ્ન 4.7%"
    for code in LANGS:
        bundle = data["bundles"][code]
        for key, english in (("compare.q1", Q1), ("compare.q2", Q2), ("compare.q3", Q3)):
            val = bundle[key]
            assert isinstance(val, str) and val.strip()
            if code == "en-IN":
                assert val == english
            else:
                assert val != english
                assert _has_script(val, code)


def test_claim_preset_chip_label_is_localized_and_data_claim_stays_canonical() -> None:
    src = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    assert "CURATED_CLAIM_PRESETS[fid].map(([key, label, claim]) => [i18nT(key, label), claim])" in src
    assert 'data-claim="' in src and "escapeHtml(claim)" in src and "escapeHtml(label)" in src


def test_compare_cap_hint_does_not_shrink_in_the_nowrap_row() -> None:
    css = (ROOT / "frontend" / "styles.css").read_text(encoding="utf-8")
    assert "flex-wrap: nowrap" in css
    base = css.index(".compare-cap-hint {")
    assert "width: 100%;" in css[base:base + 120]
    override = css.index(".compare-cap-hint {", base + 1)
    block = css[override:override + 180]
    assert "flex-wrap: wrap;" in css[base:override]
    assert "flex: 1 0 100%;" in block
    assert "white-space: normal;" in block
    assert "@media (max-width: 900px)" in css[base:override]
