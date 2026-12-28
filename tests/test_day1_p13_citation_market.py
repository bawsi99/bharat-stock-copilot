"""Phase 2 P1.3: citation callout, page-image recovery, and 52-week polish."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
HTML = (FRONTEND / "index.html").read_text(encoding="utf-8")
CSS = (FRONTEND / "styles.css").read_text(encoding="utf-8")
APP = (FRONTEND / "app.js").read_text(encoding="utf-8")
I18N = (FRONTEND / "i18n.js").read_text(encoding="utf-8")

LANGS = [
    "en-IN",
    "hi-IN",
    "ta-IN",
    "te-IN",
    "kn-IN",
    "mr-IN",
    "bn-IN",
    "gu-IN",
    "ml-IN",
    "pa-IN",
    "od-IN",
]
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
P13_KEYS = (
    "cite.lookFor",
    "cite.dismiss",
    "inspector.pageImageFailed",
    "inspector.retryImage",
    "unit.usdBillion",
)


def _has_script(text: str, lang: str) -> bool:
    lo, hi = SCRIPT[lang]
    return any(lo <= ord(ch) <= hi for ch in text)


def _p13_css() -> str:
    start = CSS.index("/* P1.3 citation callout and page image recovery */")
    end = CSS.index("/* /P1.3 citation and market */")
    return CSS[start:end]


def _run_helpers() -> dict:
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
const start = app.indexOf("function localizeKpiText");
const end = app.indexOf("/* /P1.3 display helpers */");
const helpers = app.slice(start, end);
function matchesList(node, sel) {
  return String(sel || "").split(",").some((part) => {
    const s = part.trim();
    if (!s) return false;
    if (s.charAt(0) === "#") return node.id === s.slice(1);
    if (s.charAt(0) === ".") return node.className.split(/\s+/).indexOf(s.slice(1)) >= 0;
    return node.tag === s;
  });
}
function el(tag, opts) {
  opts = opts || {};
  const node = {
    tag: tag,
    id: opts.id || "",
    className: opts.className || "",
    text: opts.text || "",
    children: opts.children || [],
    parent: null,
    parentElement: null,
  };
  node.children.forEach((ch) => { ch.parent = node; ch.parentElement = node; });
  node.classList = { contains: (c) => node.className.split(/\s+/).indexOf(c) >= 0 };
  node.closest = (sel) => {
    let n = node;
    while (n) {
      if (matchesList(n, sel)) return n;
      n = n.parent;
    }
    return null;
  };
  node.querySelector = (sel) => {
    let found = null;
    const visit = (n) => {
      n.children.forEach((ch) => {
        if (found) return;
        if (matchesList(ch, sel)) found = ch;
        else visit(ch);
      });
    };
    visit(node);
    return found;
  };
  node.querySelectorAll = (sel) => {
    const out = [];
    const visit = (n) => {
      n.children.forEach((ch) => {
        if (matchesList(ch, sel)) out.push(ch);
        visit(ch);
      });
    };
    visit(node);
    return out;
  };
  Object.defineProperty(node, "textContent", {
    get() { return node.text + node.children.map((c) => c.textContent).join(""); },
  });
  return node;
}
const ctx = { TRANSLATIONS, el, cases: {} };
const src = `
let __lang = "en-IN";
function uiLangCode() { return __lang; }
function i18nT(key, fallback, vars) {
  const dict = TRANSLATIONS[__lang] || TRANSLATIONS["en-IN"];
  let out = Object.prototype.hasOwnProperty.call(dict, key) ? dict[key] : (fallback || key);
  if (vars && typeof vars === "object") {
    Object.keys(vars).forEach((k) => { out = String(out).split("{" + k + "}").join(String(vars[k])); });
  }
  return out;
}
function _fmtInrPrice(val) {
  if (val === null || val === undefined || isNaN(Number(val))) return "—";
  return "₹" + Number(val).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}
${helpers}
function setLang(lang) { __lang = lang; }
const cache = {};
const emptyQuotes = [
  { symbol: "HDFCBANK", week52_low_inr: null, week52_high_inr: null },
  { symbol: "HDFCBANK", week52_low_inr: 0, week52_high_inr: 0 },
  { symbol: "HDFCBANK", week52_low_inr: "—", week52_high_inr: "–" },
  { symbol: "HDFCBANK", week52_low_inr: "null", week52_high_inr: "null" },
  { symbol: "WIPRO", week52_low_inr: "", week52_high_inr: "" },
];
cases.weekEmpty = emptyQuotes.map((q) => week52RangeLabel(q, cache, "52W", true));
cases.weekFirst = week52RangeLabel({ symbol: "HDFCBANK.NS", filing_id: "hdfc_bank_q2_fy27", week52_low_inr: 669.2, week52_high_inr: 1006.4 }, cache, "52W", true);
cases.weekReuseSymbol = week52RangeLabel({ symbol: "HDFCBANK", week52_low_inr: null, week52_high_inr: null }, cache, "52W", true);
cases.weekReuseFiling = week52RangeLabel({ filing_id: "hdfc_bank_q2_fy27", week52_low_inr: "—", week52_high_inr: "—" }, cache, "52W", false);
cases.weekOther = week52RangeLabel({ symbol: "WIPRO", week52_low_inr: null, week52_high_inr: "null" }, cache, "52W", true);
cases.weekNoColon = week52RangeLabel({ symbol: "RELIANCE", week52_low_inr: 1152.2, week52_high_inr: 1611.8 }, {}, "52W", false);
setLang("en-IN");
cases.grossPlain = polishDisplayText("Gross NPA stayed low");
cases.grossLine = polishLineText("Gross NPA stayed low");
cases.grossLineAgain = polishLineText(cases.grossLine);
cases.grossMid = polishLineText("Margins held and bad loans (Gross NPA) stayed low");
cases.usdPlain = polishDisplayText("Total Bookings $2,595M and Q3 Guide $2.57-2.63B");
cases.usdKpi = localizeKpiText("Total Bookings $2,595M and Q3 Guide $2.57-2.63B");
cases.usdKpiAgain = localizeKpiText(cases.usdKpi);
setLang("hi-IN");
cases.usdHi = localizeKpiText("Q3 Guide $2.57-2.63B");
cases.usdHiAgain = localizeKpiText(cases.usdHi);
cases.pages = polishDisplayText("देखें पृ. 3 और पेज 4");
const metric = el("div", { className: "mc-metric", text: "PAT ₹19,510 crore (+4.7% from last year)" });
const title = el("div", { className: "mc-tile-title", text: "Profit" });
const pill = el("button", { className: "cite-pill", text: "Verify on p.4" });
el("div", { className: "mc-tile", children: [title, metric, pill] });
cases.tile = citationSnippetFrom(pill);
const kpi = el("button", { className: "kpi-cell", children: [
  el("span", { className: "kpi-cell-label", text: "Standalone PAT" }),
  el("span", { className: "kpi-cell-value", text: "₹19,510 crore" }),
  el("span", { className: "kpi-cell-delta", text: "+4.7% from last year" }),
]});
cases.kpi = citationSnippetFrom(kpi);
const proofBtn = el("button", { className: "cite-pill", text: "Page 4" });
el("section", { id: "livingProofCard", children: [
  el("p", { id: "livingProofFact", text: "4.7% YoY (₹19,510 Cr)" }),
  el("p", { id: "livingProofExplainer", text: "Standalone PAT grew 4.7% YoY to ₹19,510 Cr." }),
  proofBtn,
]});
cases.proof = citationSnippetFrom(proofBtn);
const nav = el("button", { className: "cite-pill", text: "Page 4" });
cases.pageOnly = citationSnippetFrom(nav);
const hiNav = el("button", { className: "inline-cite", text: "पृष्ठ 4" });
cases.hiPageOnly = citationSnippetFrom(hiNav);
const rowBtn = el("button", { className: "inline-cite", text: "Page 4" });
el("tr", { children: [
  el("td", { text: "PAT " }),
  el("td", { text: "₹19,510" }),
  el("td", { children: [rowBtn] }),
]});
cases.row = citationSnippetFrom(rowBtn);
const voiceBtn = el("button", { className: "cite-pill", text: "पृष्ठ 4" });
const ans = el("div", { id: "simpleVoiceAnswer", children: [
  el("div", { className: "sv-fact", text: "Standalone PAT ₹19,510 crore." }),
]});
el("div", { id: "simpleVoiceView", children: [ans, el("div", { id: "simpleVoiceSources", children: [voiceBtn] })] });
cases.voice = citationSnippetFrom(voiceBtn);
`;
    vm.createContext(ctx);
    vm.runInContext(src, ctx);
    console.log(JSON.stringify({ cases: ctx.cases, translations: TRANSLATIONS }));
"""
    proc = subprocess.run(
        ["node", "-e", script, str(FRONTEND / "app.js"), str(FRONTEND / "i18n.js")],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise AssertionError(proc.stderr or proc.stdout)
    return json.loads(proc.stdout)


def test_p13_strings_exist_in_all_eleven_languages() -> None:
    data = _run_helpers()
    translations = data["translations"]
    assert set(translations) == set(LANGS)
    for lang in LANGS:
        bundle = translations[lang]
        for key in P13_KEYS:
            val = bundle[key]
            assert isinstance(val, str) and val.strip(), f"{lang}.{key}"
            if lang != "en-IN":
                assert _has_script(val, lang), f"{lang}.{key} {val!r}"
        assert "{page}" in bundle["cite.lookFor"]
        assert "Could not load the page image." == translations["en-IN"]["inspector.pageImageFailed"] or lang != "en-IN"
    en = translations["en-IN"]
    hi = translations["hi-IN"]
    assert en["cite.lookFor"] == "Look for this on page {page}"
    assert en["inspector.retryImage"] == "Retry"
    assert en["unit.usdBillion"] == "billion"
    assert hi["cite.lookFor"] == "पृष्ठ {page} पर यह देखें"
    assert hi["unit.usdBillion"] == "अरब"
    assert hi["pane.pdf"] == "PDF पृष्ठ"
    assert hi["inspector.pageWord"] == "पृष्ठ"
    assert hi["inspector.viewPdf"] == "PDF पृष्ठ"
    for val in hi.values():
        assert "पेज" not in val
    assert "कर के बाद मुनाफा" in hi["kpi.standalonePat"]
    assert "(PAT)" in hi["kpi.standalonePat"]
    assert en["kpi.standalonePat"] == "Standalone PAT"
    assert translations["mr-IN"]["inspector.pageWord"] == "पान"
    assert translations["mr-IN"]["pane.pdf"] == "PDF पान"
    assert translations["mr-IN"]["cite.pageShort"] == "पान {page}"
    assert translations["bn-IN"]["inspector.pageWord"] == "পাতা"
    assert translations["bn-IN"]["pane.pdf"] == "PDF পাতা"
    assert translations["bn-IN"]["cite.pageShort"] == "পাতা {page}"
    assert '"inspector.pageWord": "पृष्ठ"' in I18N
    assert "पेज" in APP


def test_citation_callout_and_page_image_recovery() -> None:
    data = _run_helpers()["cases"]
    assert data["tile"] == "PAT ₹19,510 crore (+4.7% from last year)"
    assert "Standalone PAT" in data["kpi"] and "₹19,510" in data["kpi"]
    assert "₹19,510" in data["proof"]
    assert data["pageOnly"] == ""
    assert data["hiPageOnly"] == ""
    assert "₹19,510" in data["row"]
    assert "₹19,510" in data["voice"]
    assert "cite-callout" in APP
    assert 'i18nT("cite.lookFor"' in APP
    assert "cite-callout-dismiss" in APP
    assert "citationSnippetFrom" in APP
    assert "keepCallout" in APP
    assert 'loadInspectorPage(state.inspectorFilingId, state.inspectorPage - 1)' in APP
    assert 'loadInspectorPage(state.inspectorFilingId, state.inspectorPage + 1)' in APP
    prev = APP[APP.index('loadInspectorPage(state.inspectorFilingId, state.inspectorPage - 1)'):]
    prev = prev[: prev.index(");") + 2]
    nxt = APP[APP.index('loadInspectorPage(state.inspectorFilingId, state.inspectorPage + 1)'):]
    nxt = nxt[: nxt.index(");") + 2]
    assert "keepCallout" not in prev and "keepCallout" not in nxt
    assert 'i18nT("inspector.pageImageFailed", "Could not load the page image.")' in APP
    assert 'loader.innerHTML = "Could not load the page image."' not in APP
    assert "pdf-page-retry" in APP
    assert "showInspectorMarkdownView" in APP
    assert "retry=" in APP
    assert "maxAttempts = 3" in APP
    assert "imageUrl" in APP
    assert "img.src = data.image_url" not in APP
    assert "cite-pulse" in APP
    css = _p13_css()
    assert ".cite-callout" in css
    assert "border-left" not in css
    assert "prefers-reduced-motion" in css
    assert "citePagePulse" in css
    assert "#f3eee4" in CSS
    assert "rgba(255, 255, 255, 0.02)" not in CSS[CSS.index(".pdf-page-loading"):CSS.index(".pdf-page-loading") + 500]


def test_week52_empty_values_are_omitted_and_cached() -> None:
    cases = _run_helpers()["cases"]
    assert cases["weekEmpty"] == ["", "", "", "", ""]
    assert "669.20" in cases["weekFirst"] and "1,006.40" in cases["weekFirst"]
    assert cases["weekFirst"].startswith("52W: ")
    assert "—" not in cases["weekFirst"]
    assert cases["weekReuseSymbol"] == cases["weekFirst"]
    assert "669.20" in cases["weekReuseFiling"]
    assert not cases["weekReuseFiling"].startswith("52W:")
    assert cases["weekOther"] == ""
    assert cases["weekNoColon"].startswith("52W ")
    assert ": " not in cases["weekNoColon"]
    assert '"52W "' not in APP and '"52W: "' not in APP
    assert 'i18nT("market.week52", "52W")' in APP
    assert "week52RangeLabel" in APP
    assert "resolvedWeek52(state.week52BySymbol, data)" in APP
    assert "week52_low_inr &&" not in APP
    assert ".filter(Boolean)" in APP


def test_plain_language_leftovers() -> None:
    cases = _run_helpers()["cases"]
    assert cases["grossPlain"] == "bad loans (Gross NPA) stayed low"
    assert cases["grossLine"] == "Bad loans (Gross NPA) stayed low"
    assert cases["grossLineAgain"] == cases["grossLine"]
    assert cases["grossMid"] == "Margins held and bad loans (Gross NPA) stayed low"
    assert cases["usdPlain"] == "Total Bookings $2,595M and Q3 Guide $2.57-2.63B"
    assert cases["usdKpi"] == "Total Bookings $2,595M and Q3 Guidance $2.57–2.63 billion"
    assert cases["usdKpiAgain"] == cases["usdKpi"]
    assert "crore" not in cases["usdKpi"].lower()
    assert cases["usdHi"] == "Q3 मार्गदर्शन $2.57–2.63 अरब"
    assert cases["usdHiAgain"] == cases["usdHi"]
    assert "करोड़" not in cases["usdHi"]
    assert "गाइडेंस" not in cases["usdHi"]
    assert "पेज" not in cases["pages"]
    assert "पृष्ठ 3" in cases["pages"] and "पृष्ठ 4" in cases["pages"]


def test_confidentiality_guard() -> None:
    blob = "\n".join((HTML, CSS, APP, I18N)).lower()
    assert "preview docs" not in blob
    assert "early-access" not in blob
    assert "early access" not in blob
