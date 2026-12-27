"""Bhav v12.2 Batch 2: invest paragraph (#3), English-leak cleanup (#4), language-switch refresh (#6)."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
HTML = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
ALL_LANGS = [
    "en-IN", "hi-IN", "ta-IN", "te-IN", "kn-IN",
    "mr-IN", "bn-IN", "gu-IN", "ml-IN", "pa-IN", "od-IN",
]
NEW_KEYS = [
    "invest.enterAmount", "invest.shares", "invest.before", "invest.margin", "invest.watchFallback",
    "home.openFiling", "home.kbPdf", "sector.telecom", "sector.privateBank", "sector.it", "sector.conglomerate",
    "delta.margin", "delta.yoy", "delta.onIea", "delta.adv", "unit.cr",
    "market.lastClose", "market.delayed", "market.snapshot",
    "inspector.pageWord", "inspector.rendering", "inspector.loadFailed", "inspector.bseLive", "inspector.visionPage",
    "qa.listen", "qa.stop", "qa.translate", "qa.to", "qa.question", "qa.answer", "qa.updating",
    "meta.checkFigures", "badge.grounded",
    "brief.updating", "brief.failed",
    "err.invalidTicker", "err.bseUnavailable", "err.tickerNotFound", "err.generic", "err.couldNotFetch",
    "live.onDemand", "live.upload", "live.results",
    "aria.search", "aria.language", "aria.upload", "aria.zoomIn", "aria.zoomOut", "aria.prevPage", "aria.nextPage",
]

NODE_LOAD = r"""
const fs = require("fs");
const vm = require("vm");
const sandbox = {
  window: { localStorage: { getItem: () => null, setItem: () => {} }, dispatchEvent: () => {} },
  document: { readyState: "complete", documentElement: { dataset: {} }, querySelectorAll: () => [], getElementById: () => null, addEventListener: () => {} },
  CustomEvent: function (n, o) { this.type = n; this.detail = o && o.detail; },
};
vm.runInNewContext(fs.readFileSync("frontend/i18n.js", "utf8"), sandbox);
const i18n = sandbox.window.BhavI18n;
"""


def _node(script: str) -> dict:
    proc = subprocess.run(["node", "-e", NODE_LOAD + script], cwd=ROOT, capture_output=True, text=True, check=True)
    return json.loads(proc.stdout)


def test_all_11_languages_have_every_batch2_key_without_english_fallback() -> None:
    out = _node(
        "const required = " + json.dumps(NEW_KEYS) + ";\n"
        "const langs = " + json.dumps(ALL_LANGS) + ";\n"
        "const missing = [], sameAsEnglish = [];\n"
        "for (const lang of langs) {\n"
        "  const d = i18n.TRANSLATIONS[lang];\n"
        "  if (!d) { missing.push(lang + ':<dict>'); continue; }\n"
        "  for (const k of required) {\n"
        "    if (!(k in d) || !String(d[k]).trim()) missing.push(lang + ':' + k);\n"
        "    else if (lang !== 'en-IN' && d[k] === i18n.TRANSLATIONS['en-IN'][k] && !/^(BSE PDF|NSE|BSE)/.test(d[k]) && /[A-Za-z]{4,}/.test(d[k].replace(/BSE|NSE|PDF|Sarvam|Vision|Gemma|Mayura|Bulbul/g, ''))) sameAsEnglish.push(lang + ':' + k);\n"
        "  }\n"
        "}\n"
        "console.log(JSON.stringify({ missing, sameAsEnglish, langs: Object.keys(i18n.TRANSLATIONS) }));"
    )
    assert sorted(out["langs"]) == sorted(ALL_LANGS)
    assert out["missing"] == []
    assert out["sameAsEnglish"] == []


def test_invest_templates_keep_placeholders_in_every_language() -> None:
    out = _node(
        "const langs = " + json.dumps(ALL_LANGS) + ";\n"
        "const bad = [];\n"
        "for (const lang of langs) {\n"
        "  const d = i18n.TRANSLATIONS[lang];\n"
        "  for (const p of ['{shares}', '{price}', '{symbol}']) if (!d['invest.shares'].includes(p)) bad.push(lang + ':invest.shares:' + p);\n"
        "  for (const p of ['{amount}', '{company}', '{watch}', '{cite}', '{margin}']) if (!d['invest.before'].includes(p)) bad.push(lang + ':invest.before:' + p);\n"
        "  if (!d['invest.margin'].includes('{margin}')) bad.push(lang + ':invest.margin');\n"
        "  if (!d['brief.updating'].includes('{language}')) bad.push(lang + ':brief.updating');\n"
        "  if (!d['qa.updating'].includes('{language}')) bad.push(lang + ':qa.updating');\n"
        "}\n"
        "const rendered = {};\n"
        "for (const lang of langs) rendered[lang] = i18n.t('invest.before', lang, { amount: '₹1,00,000', company: 'HDFC Bank', watch: 'X', cite: 'p.1', margin: '' });\n"
        "console.log(JSON.stringify({ bad, rendered }));"
    )
    assert out["bad"] == []
    for lang, text in out["rendered"].items():
        assert "₹1,00,000" in text and "HDFC Bank" in text
        if lang != "en-IN":
            assert "Before putting" not in text
            assert "Staggering" not in text


def test_invest_paragraph_builder_uses_i18n_templates() -> None:
    fn = APP[APP.index("function buildInvestWatchoutHtml") : APP.index("// Bhav v10: Downloadable PNG Verdict Card")]
    for key in ("invest.enterAmount", "invest.shares", "invest.before", "invest.margin"):
        assert key in fn
    assert 'i18nT(\n        "invest.before"' in fn or '"invest.before"' in fn
    


def test_known_english_leaks_are_routed_through_i18n() -> None:
    for key in (
        "home.openFiling", "qa.listen", "qa.translate", "qa.to", "meta.checkFigures",
        "inspector.pageWord", "err.bseUnavailable", "live.onDemand",
    ):
        assert key in APP or key in HTML, key
    assert 'i18nT("home.openFiling", "OPEN FILING →")' in APP
    for attr in ("aria.search", "aria.language", "aria.zoomIn", "aria.zoomOut", "aria.prevPage", "aria.nextPage"):
        assert attr in HTML, attr
    assert "data-i18n-aria" in HTML
    assert "[data-i18n-aria]" in (ROOT / "frontend" / "i18n.js").read_text(encoding="utf-8")
    assert "localizeErrorMessage" in APP
    assert "function localizeFreshnessLabel" in APP


def test_language_switch_refreshes_qa_and_regenerates_audio_brief() -> None:
    listener = APP[APP.index('window.addEventListener("bhav:languagechange"') :]
    listener = listener[: listener.index("});") + 3]
    assert "syncBriefPanelLanguage()" in listener
    assert "refreshVisibleQaForLanguage(lang)" in listener
    assert "refreshLocalizedDynamicPanels()" in listener

    sync = APP[APP.index("function syncBriefPanelLanguage") : APP.index("async function regenerateBriefForLanguage")]
    assert "briefPanelHasGeneratedBrief" in sync
    assert "regenerateBriefForLanguage" in sync
    regen = APP[APP.index("async function regenerateBriefForLanguage") : APP.index("function visibleQaAnswerCards")]
    assert "brief.updating" in regen
    assert "stopBriefAudio()" in regen
    assert "/api/audio-brief" in regen
    assert "seq !== briefLangSeq" in regen
    assert "wrap._bhavAudio = audio" in APP

    qa = APP[APP.index("async function refreshVisibleQaForLanguage") : APP.index("function refreshLocalizedDynamicPanels")]
    assert "qa.updating" in qa
    assert "/api/ask" in qa
    assert "translateQaText(" in qa and "/api/translate" in APP
    assert "seq !== qaLangSeq" in qa
    assert "dataset.qaQuestion = q" in APP
