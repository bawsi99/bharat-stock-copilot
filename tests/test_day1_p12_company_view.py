"""Phase 2 P1.2: plain-language, mobile-first company view and senior accessibility."""

from __future__ import annotations

import json
import re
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
CHROME_KEYS = (
    "fold.moreNumbers",
    "fold.moreQuestions",
    "verdict.listen",
    "verdict.listenAria",
    "verdict.pending",
    "verdict.live",
    "verdict.profitUp",
    "verdict.profitDown",
    "verdict.revenueUp",
    "verdict.revenueDown",
    "verdict.npaLow",
    "verdict.npaHigh",
    "verdict.marginDown",
    "verdict.marginUp",
    "verdict.marginSteady",
    "a11y.largeText",
    "a11y.chooseLanguage",
    "voice.assistant",
    "voice.button",
    "concall.sourceBadge",
    "concall.optHi",
    "concall.optTa",
    "concall.optTe",
    "concall.optKn",
    "concall.optBn",
    "concall.optMr",
    "concall.optGu",
    "concall.optMl",
    "concall.optPa",
    "concall.optOd",
    "concall.optEn",
    "compare.selectCount",
    "compare.meta",
    "compare.maxSelected",
    "compare.placeholder",
    "compare.promptHint",
    "compare.netRevenue",
    "compare.takeaway",
    "plain.gnpa",
    "plain.yoy",
    "plain.qoq",
    "plain.treasury",
    "plain.nii",
    "plain.pat",
    "plain.opMargin",
    "claim.hdfcPat",
    "claim.hdfcNii",
    "claim.hdfcGnpa",
    "claim.airtelDebt",
    "claim.airtelRev",
    "claim.airtelProfit",
    "claim.iciciGnpa",
    "claim.iciciPat",
    "claim.iciciNii",
    "claim.reliancePat",
    "claim.relianceRev",
    "claim.relianceDebt",
    "claim.wiproRev",
    "claim.wiproMargin",
    "claim.wiproProfit",
    "chip.tip.liveProfit",
    "chip.tip.liveRevenue",
    "chip.tip.liveMargin",
)
JARGON = ("PAT", "NII", "YoY", "GNPA", "QoQ", "WAV")


def _has_script(text: str, lang: str) -> bool:
    lo, hi = SCRIPT[lang]
    return any(lo <= ord(ch) <= hi for ch in text)


def _p12_css() -> str:
    start = CSS.index("/* P1.2 company view */")
    end = CSS.index("/* /P1.2 company view */")
    return CSS[start:end]


def _load_bundle() -> dict:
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
const start = app.indexOf("/* P1.2 display helpers */");
const end = app.indexOf("/* /P1.2 display helpers */");
const helpers = app.slice(start, end);
const ctx = { TRANSLATIONS, cases: [] };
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
${helpers}
function run(name, lang, input) {
  __lang = lang;
  const once = polishDisplayText(input);
  const twice = polishDisplayText(once);
  cases.push({ name, lang, once, same: once === twice });
}
run("wiproB", "en-IN", "₹247.5B");
run("redFlagBn", "en-IN", "₹35.7 bn");
run("arab", "hi-IN", "₹ 195 अरब");
run("group", "en-IN", "₹362,268");
run("groupCr", "en-IN", "₹362,268 Cr");
run("usd", "en-IN", "Total Bookings $2,595M and Q3 Guide $2.57-2.63B");
run("twin", "en-IN", "Summary ₹19,500 crore vs table ₹19,510 crore");
run("roundedOnly", "en-IN", "Only ₹19,500 crore");
run("indianAlready", "en-IN", "₹1,00,000 and ₹33,27,400 and ₹19,510");
run("dedupe", "en-IN", "₹34,620 crore (₹346.2 bn)");
run("pages", "hi-IN", "देखें पृ. 3 और पेज 4");
run("jargon", "hi-IN", "GNPA 1.11% YoY तथा QoQ. कोष व्यापार लाभ.");
run("gross", "en-IN", "Gross NPA stayed low");
run("metrics", "hi-IN", "Net interest income and Net revenue");
run("tamilBillion", "ta-IN", "₹247.5 பில்லியன்");
run("idempotentGnpa", "hi-IN", "Gross NPA");
`;
    vm.createContext(ctx);
    vm.runInContext(src, ctx);
    const referenced = new Set();
    const html = fs.readFileSync(process.argv[3], "utf8");
    for (const m of html.matchAll(/data-i18n(?:-aria|-placeholder|-title)?="([^"]+)"/g)) {
      m[1].split("|").forEach((k) => referenced.add(k));
    }
    for (const m of app.matchAll(/i18nT\(([\s\S]{0,240}?)\)/g)) {
      for (const k of m[1].matchAll(/["']([a-z][\w]*\.[\w.]+)["']/g)) {
        if (!k[1].endsWith(".")) referenced.add(k[1]);
      }
    }
    const missing = [];
    for (const lang of Object.keys(TRANSLATIONS)) {
      for (const key of referenced) {
        const val = TRANSLATIONS[lang][key];
        if (typeof val !== "string" || !val.trim()) missing.push(lang + ":" + key);
      }
    }
    console.log(JSON.stringify({
      cases: ctx.cases,
      translations: TRANSLATIONS,
      missing,
    }));
"""
    proc = subprocess.run(
        ["node", "-e", script, str(FRONTEND / "app.js"), str(FRONTEND / "i18n.js"), str(FRONTEND / "index.html")],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise AssertionError(proc.stderr or proc.stdout)
    return json.loads(proc.stdout)


def test_verdict_and_listen_lead_the_company_view() -> None:
    ws = HTML[HTML.index('id="workspaceView"') :]
    assert ws.index("</header>") < ws.index('id="plainVerdict"') < ws.index('id="kpiLedger"')
    assert 'id="plainVerdictText"' in ws
    assert 'data-i18n="verdict.pending"' in ws
    assert "Reading this filing…" in ws
    listen = re.search(r'<button[^>]*id="plainVerdictListen"[^>]*>', ws)
    assert listen
    tag = listen.group(0)
    assert 'data-i18n="verdict.listen"' in tag
    assert 'data-i18n-aria="verdict.listenAria"' in tag
    assert ">Listen</button>" in ws[listen.start() : listen.start() + 400]
    wiring = APP[APP.index("function initWorkspaceA11y") : APP.index("function renderKpiLedger")]
    assert "playSpokenSummary" in wiring
    assert 'id="plainVerdictListen"' in wiring or '$("plainVerdictListen")' in wiring
    spoken = APP[APP.index("async function playSpokenSummary") : APP.index("async function playSpokenSummary") + 280]
    assert "polishDisplayText(text)" in spoken
    assert "/api/tts" in APP
    assert "renderPlainVerdict()" in APP[APP.index("state.lastMoneyCheckKey = fid") : APP.index("state.lastMoneyCheckKey = fid") + 400]


def test_secondary_metrics_and_questions_are_expandable() -> None:
    numbers = HTML[HTML.index('<details id="moreNumbers"') : HTML.index('id="voiceAgentBar"')]
    assert numbers.startswith('<details id="moreNumbers"')
    assert 'data-i18n="fold.moreNumbers"' in numbers
    assert "More numbers" in numbers
    for element_id in ("kpiLedger", "marketStrip", "liveBseUpdates", "marketRefreshBtn", "liveBseUpdatesToggle"):
        assert f'id="{element_id}"' in numbers
    assert 'id="judgeTourBanner"' not in numbers
    market = numbers[numbers.index('<section id="marketStrip"') : numbers.index("</section>", numbers.index('<section id="marketStrip"'))]
    assert "marketRefreshBtn" in market
    assert "<input" not in market
    ask = HTML[HTML.index('id="tab-ask"') : HTML.index('id="tab-claim"')]
    questions = ask[ask.index('id="moreQuestions"') : ask.index('id="chatFeed"')]
    assert 'data-i18n="fold.moreQuestions"' in questions
    assert 'id="samplePrompts"' in questions
    assert 'id="judgeTryRow"' in questions
    assert 'id="askForm"' not in questions
    folds = APP[APP.index("function syncWorkspaceFolds") : APP.index("function initWorkspaceA11y")]
    assert 'el.open = true' in folds
    assert '"(min-width: 901px)"' in folds
    block = _p12_css()
    assert ".fold-section > .fold-summary { display: none; }" in block
    assert "@media (max-width: 900px)" in block
    assert "@media (max-width: 700px)" in block
    assert "border-left" not in block
    assert "prefers-reduced-motion" in block


def test_native_script_language_control_and_large_text() -> None:
    assert 'id="langSelect"' in HTML
    assert 'class="ws-select ws-lang-fallback"' in HTML
    select = HTML[HTML.index('id="langSelect"') : HTML.index('id="plainVerdict"')]
    for code in ("en-IN", "hi-IN", "ta-IN", "te-IN", "kn-IN", "bn-IN", "mr-IN", "gu-IN", "ml-IN", "pa-IN", "od-IN"):
        assert f'value="{code}"' in select
    assert "हिन्दी · Hindi" in select
    picker = HTML[HTML.index('id="wsLangPicker"') : HTML.index('id="judgeTourBanner"')]
    assert 'id="wsLangPill"' in HTML[HTML.index('id="plainVerdict"') : HTML.index('id="wsLangPicker"')]
    assert picker.count('class="ws-lang-option"') == 11
    assert "home-lang-pill" not in picker
    for native in ("English", "हिन्दी", "தமிழ்", "తెలుగు", "ಕನ್ನಡ", "বাংলা", "मराठी", "ગુજરાતી", "മലയാളം", "ਪੰਜਾਬੀ", "ଓଡ଼ିଆ"):
        assert f">{native}</button>" in picker
    assert "BhavI18n.applyLanguage" in APP
    large = re.search(r'<button[^>]*id="wsLargeTextBtn"[^>]*>', HTML)
    assert large and 'aria-pressed="false"' in large.group(0)
    assert ">A+</button>" in HTML[large.start() : large.start() + 400]
    assert 'localStorage.getItem("bhav_large_text")' in APP
    assert 'localStorage.setItem("bhav_large_text"' in APP
    assert "ws-large-text" in _p12_css()
    assert "body.ws-large-text #workspaceView" in _p12_css()
    # The first native-script pill on the page stays the homepage control.
    assert HTML.index('class="home-lang-pill') < HTML.index('id="workspaceView"')


def test_display_helpers_standardize_crore_pages_and_jargon() -> None:
    bundle = _load_bundle()
    assert bundle["missing"] == []
    got = {row["name"]: row for row in bundle["cases"]}
    assert got["wiproB"]["once"] == "₹24,750 crore"
    assert got["redFlagBn"]["once"] == "₹3,570 crore"
    assert "bn" not in got["redFlagBn"]["once"]
    assert got["arab"]["once"] == "₹19,500 करोड़"
    assert got["group"]["once"] == "₹3,62,268"
    assert got["groupCr"]["once"] == "₹3,62,268 crore"
    assert got["usd"]["once"] == "Total Bookings $2,595M and Q3 Guide $2.57-2.63B"
    assert got["twin"]["once"] == "Summary ₹19,510 crore vs table ₹19,510 crore"
    assert "19,500" not in got["twin"]["once"]
    assert got["roundedOnly"]["once"] == "Only ₹19,500 crore"
    assert got["indianAlready"]["once"] == "₹1,00,000 and ₹33,27,400 and ₹19,510"
    assert got["dedupe"]["once"] == "₹34,620 crore"
    assert got["pages"]["once"] == "देखें पृष्ठ 3 और पृष्ठ 4"
    assert "पृ." not in got["pages"]["once"]
    assert "पेज" not in got["pages"]["once"]
    jargon = got["jargon"]["once"]
    assert "डूबा कर्ज (Gross NPA)" in jargon
    assert "पिछले साल से" in jargon
    assert "पिछली तिमाही से" in jargon
    assert "सरकारी बॉन्ड की खरीद-बिक्री से मुनाफा" in jargon
    assert "GNPA" not in jargon and "YoY" not in jargon and "QoQ" not in jargon
    assert got["gross"]["once"] == "bad loans (Gross NPA) stayed low"
    assert got["gross"]["once"].count("Gross NPA") == 1
    assert got["metrics"]["once"] == "शुद्ध ब्याज आय and शुद्ध आमदनी"
    assert got["tamilBillion"]["once"] == "₹24,750 கோடி"
    assert got["idempotentGnpa"]["once"].count("Gross NPA") == 1
    for row in bundle["cases"]:
        assert row["same"] is True


def test_chrome_strings_exist_in_all_eleven_languages() -> None:
    translations = _load_bundle()["translations"]
    assert set(translations) == set(LANGS)
    en = translations["en-IN"]
    assert en["voice.button"] == "Talk to Bhav"
    assert en["concall.sourceBadge"] == "BSE India · Screener.in fallback"
    assert en["concall.optHi"] == "Hindi (hi-IN)"
    assert en["compare.selectCount"] == "Select 2–3 filings ({n}/3)"
    assert "\u2013" in en["compare.selectCount"]
    assert en["compare.meta"] == "Comparison · {n} filings"
    assert en["compare.maxSelected"] == "Max 3 filings selected — uncheck one to swap"
    assert "\u2014" in en["compare.maxSelected"]
    assert en["claim.hdfcPat"] == "WhatsApp tip: HDFC PAT +20%?"
    assert en["claim.hdfcNii"] == "HDFC NII grew YoY?"
    assert en["audio.label"] == "Audio · WAV"
    assert en["brief.download"] == "Download WAV"
    hi = translations["hi-IN"]
    line = ", ".join(
        [
            hi["verdict.profitUp"].replace("{pct}", "4.7%"),
            hi["verdict.npaLow"],
            hi["verdict.marginDown"],
        ]
    )
    assert line == "मुनाफा 4.7% बढ़ा, डूबा कर्ज कम है, मार्जिन थोड़ा घटा"
    assert hi["verdict.listen"] == "सुनें"
    assert hi["plain.gnpa"] == "डूबा कर्ज (Gross NPA)"
    assert hi["plain.yoy"] == "पिछले साल से"
    assert hi["plain.qoq"] == "पिछली तिमाही से"
    assert hi["inspector.pageWord"] == "पृष्ठ"
    for lang in LANGS:
        bundle = translations[lang]
        for key in CHROME_KEYS:
            val = bundle[key]
            assert isinstance(val, str) and val.strip(), f"{lang}.{key}"
            if lang != "en-IN":
                assert _has_script(val, lang), f"{lang}.{key} {val!r}"
        if lang != "en-IN":
            for key in CHROME_KEYS:
                if key.startswith("claim.") or key.startswith("chip.tip"):
                    for tok in JARGON:
                        assert not re.search(r"\b" + tok + r"\b", bundle[key]), f"{lang}.{key}"
            for key in ("audio.label", "brief.download", "brief.resetDesc", "brief.emptyDesc"):
                assert "WAV" not in bundle[key]
            for key in ("qa.loading", "qa.loadingVoice", "loading.compare"):
                val = bundle[key]
                assert val.strip()
                assert "105B" not in val
                assert not re.search(r"\d+\s*B\b", val)
                assert "Sarvam" not in val
                assert _has_script(val, lang)
        else:
            for key in ("qa.loading", "qa.loadingVoice", "loading.compare"):
                assert "105B" not in bundle[key]
                assert "Sarvam" not in bundle[key]
    for snippet in (
        'i18nT("qa.loading", "Checking the filing and preparing an answer…")',
        'i18nT("qa.loadingVoice", "Checking the filing and preparing a spoken reply…")',
        'i18nT("loading.compare", "Comparing these filings…")',
    ):
        assert snippet in APP
        assert "105B" not in snippet


def test_preserved_strings_and_confidentiality() -> None:
    assert '<option value="od-IN">Odia (od-IN)</option>' in HTML
    assert "syncConcallOptionLabels" in APP
    assert "Talk to Bhav · <em>Live Earnings Call</em>" in HTML
    assert '"Talk to Bhav"' in APP
    assert "Compare Q2 FY27 headline revenue, profit after tax, and YoY growth across these companies in a clean table." in HTML
    assert "Compare operating margins, profitability, and balance sheet strength (cash, debt, or capital adequacy) across these companies." in APP or (
        "Compare operating margins, profitability, and balance sheet strength (cash, debt, or capital adequacy) across these companies." in HTML
    )
    assert 'data-claim="WhatsApp forward: HDFC Bank PAT jumped 20% YoY in Q2 FY27"' in HTML
    assert 'value="1,00,000"' in APP
    assert "Grounded in BSE filing" in APP
    assert "Sarvam 105B" in HTML
    blob = "\n".join((HTML, CSS, APP, I18N)).lower()
    assert "preview docs" not in blob
    assert "early-access" not in blob
    assert "early access" not in blob
    start = APP.index('window.addEventListener("bhav:languagechange"')
    listener = APP[start : APP.index("refreshLivingProof();\n    });", start) + len("refreshLivingProof();\n    });")]
    assert listener.endswith("refreshLivingProof();\n    });")
    assert listener.index("syncWsLangPill();") < listener.index("renderPlainVerdict();")
    assert listener.index("renderPlainVerdict();") < listener.index("syncSimpleVoiceTalkLabel();")
    assert listener.index("syncSimpleVoiceTalkLabel();") < listener.index("syncSimpleVoiceMicNote();")
    assert listener.index("syncSimpleVoiceMicNote();") < listener.index("refreshLivingProof();")
