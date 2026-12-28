"""Phase 2 P1.1: homepage dual-mode entry — Simple Voice Mode and Living Proof."""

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
NATIVE = {
    "en-IN": "English",
    "hi-IN": "हिन्दी",
    "ta-IN": "தமிழ்",
    "te-IN": "తెలుగు",
    "kn-IN": "ಕನ್ನಡ",
    "mr-IN": "मराठी",
    "bn-IN": "বাংলা",
    "gu-IN": "ગુજરાતી",
    "ml-IN": "മലയാളം",
    "pa-IN": "ਪੰਜਾਬੀ",
    "od-IN": "ଓଡ଼ିଆ",
}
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
PROMPT_KEYS = (
    "svm.promptTip",
    "svm.promptExplain",
    "svm.promptCompare",
    "svm.promptRisks",
)
EN_PROMPTS = {
    "svm.promptTip": "Check a WhatsApp tip",
    "svm.promptExplain": "Explain HDFC Bank results",
    "svm.promptCompare": "Compare HDFC & ICICI",
    "svm.promptRisks": "What are the key risks?",
}


def _p11_css() -> str:
    start = CSS.index("/* P1.1 homepage dual-mode */")
    end = CSS.index("/* /P1.1 homepage dual-mode */")
    return CSS[start:end]


def _load_translations() -> dict:
    script = r"""
const fs = require("fs");
const vm = require("vm");
const src = fs.readFileSync(process.argv[1], "utf8");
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
vm.runInNewContext(src, sandbox);
console.log(JSON.stringify(sandbox.window.BhavI18n.TRANSLATIONS));
"""
    proc = subprocess.run(
        ["node", "-e", script, str(FRONTEND / "i18n.js")],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(proc.stdout)


def _has_script(text: str, lang: str) -> bool:
    lo, hi = SCRIPT[lang]
    return any(lo <= ord(ch) <= hi for ch in text)


def test_hero_has_two_mode_entry_and_preserved_strings() -> None:
    assert 'id="homeLangPicker"' in HTML
    assert 'id="heroSimpleVoiceBtn"' in HTML
    assert "Simple Voice Mode" in HTML
    assert "Talk to Bhav" in HTML
    assert 'id="heroEnterTerminalBtn"' in HTML
    assert "Full Research Mode" in HTML
    assert "Explore Filings &amp; Check a Tip" in HTML
    assert 'id="heroVerifyTipBtn"' in HTML
    assert 'data-i18n="home.ctaTip"' in HTML
    assert "Check a tip" in HTML
    assert "Check the filing <em>before you buy.</em>" in HTML
    assert "Before you buy" in HTML
    assert "Search 5,738 NSE/BSE stocks" in HTML
    assert 'placeholder="Search any of 5,738 NSE / BSE stocks (e.g. INFY, Zomato, 500180)"' in HTML
    assert "Built with Sarvam · 11 Products" in HTML
    assert 'id="navOpenTerminalBtn"' in HTML
    assert 'id="langSelect"' in HTML
    assert 'id="voiceAgentBar"' in HTML
    assert 'id="voiceAgentMount"' in HTML
    assert 'id="homeFilingsGrid"' in HTML
    assert 'class="built-with-sarvam"' in HTML
    assert HTML.index("/static/i18n.js") < HTML.index("/static/app.js")
    assert '$("heroEnterTerminalBtn").addEventListener("click", () => switchView("workspace"))' in APP
    assert "runClaimCheck(\"WhatsApp forward: HDFC Bank PAT jumped 20% YoY in Q2 FY27\"" in APP

    hero = HTML.index('class="hero-stage"')
    hero_end = HTML.index("</section>", hero)
    proof = HTML.index('id="livingProofCard"')
    filings = HTML.index('id="homeFilingsGrid"')
    assert hero_end < proof < filings


def test_eleven_native_script_pills_on_hero_and_in_simple_voice() -> None:
    hero = HTML[HTML.index('id="homeLangPicker"') : HTML.index('id="heroSimpleVoiceBtn"')]
    overlay = HTML[HTML.index('id="simpleVoiceLangPicker"') : HTML.index('id="simpleVoiceOrb"')]
    for code, native in NATIVE.items():
        pattern = (
            rf'<button[^>]*class="home-lang-pill[^"]*"[^>]*data-lang="{re.escape(code)}"[^>]*>'
            rf"{re.escape(native)}</button>"
        )
        assert re.search(pattern, hero), code
        assert re.search(pattern, overlay), "overlay " + code
        # Attribute order relied on by the language-first UI test: class before data-lang.
        assert f'class="home-lang-pill' in re.search(pattern, hero).group(0)
        assert re.search(pattern, hero).group(0).index("class=") < re.search(pattern, hero).group(0).index("data-lang=")


def test_simple_voice_overlay_controls() -> None:
    view = HTML[HTML.index('id="simpleVoiceView"') :]
    assert 'role="dialog"' in view
    assert 'aria-modal="true"' in view
    assert "hidden" in view.split(">", 1)[0]
    for element_id in (
        "simpleVoiceCloseBtn",
        "simpleVoiceResearchBtn",
        "simpleVoiceLangPicker",
        "simpleVoiceOrb",
        "simpleVoiceWaveform",
        "simpleVoiceTalkBtn",
        "simpleVoiceLiveBtn",
        "simpleVoiceAgentMount",
        "simpleVoiceMicNote",
        "simpleVoiceTextForm",
        "simpleVoiceTextInput",
        "simpleVoicePrompts",
        "simpleVoiceTranscript",
        "simpleVoiceAnswer",
        "simpleVoiceSources",
        "simpleVoiceListenBtn",
    ):
        assert f'id="{element_id}"' in view
    assert 'class="sv-orb-core"' in view
    assert view.count('class="sv-waveform"') == 1
    assert 'id="simpleVoiceTextForm"' in view
    for kind, key in (
        ("tip", "svm.promptTip"),
        ("explain", "svm.promptExplain"),
        ("compare", "svm.promptCompare"),
        ("risks", "svm.promptRisks"),
    ):
        assert f'data-sv-prompt="{kind}"' in view
        assert f'data-i18n="{key}"' in view
    assert "Full Research Mode" in view
    # Talk label is set from i18n in JS so a recording state is not wiped.
    talk = re.search(r'<button[^>]*id="simpleVoiceTalkBtn"[^>]*>', view)
    assert talk and "data-i18n=" not in talk.group(0)
    assert "data-i18n-aria" in talk.group(0)


def test_starter_prompts_localized_in_all_eleven_languages() -> None:
    translations = _load_translations()
    assert set(translations) == set(LANGS)
    en = translations["en-IN"]
    for key, expected in EN_PROMPTS.items():
        assert en[key] == expected
    for lang in LANGS:
        bundle = translations[lang]
        missing = set(en) - set(bundle)
        assert not missing, f"{lang} missing {sorted(missing)[:8]}"
        for key in PROMPT_KEYS:
            val = bundle[key]
            assert isinstance(val, str) and val.strip()
            if lang != "en-IN":
                assert _has_script(val, lang), f"{lang} {key} {val!r}"
        assert bundle["proof.false"].strip()
        assert "4.7" in bundle["proof.fact"] and "19,510" in bundle["proof.fact"]
        assert "4" in bundle["proof.page"]
        if lang != "en-IN":
            assert _has_script(bundle["proof.false"], lang)
            assert _has_script(bundle["svm.noMic"], lang)
            assert _has_script(bundle["home.modeVoiceTitle"], lang)
            assert _has_script(bundle["svm.talk"], lang)


def test_no_mic_fallback_and_samvaad_wiring() -> None:
    assert "navigator.mediaDevices" in APP
    assert "getUserMedia" in APP
    assert "NotAllowedError" in APP
    assert "PermissionDeniedError" in APP
    assert "MediaRecorder" in APP
    assert "pickRecorderMimeType" in APP
    assert "simpleVoiceTextForm" in APP
    assert "simpleVoiceTextInput" in APP
    assert "svm.noMic" in APP
    assert "svm.micDenied" in APP
    assert "svm.micUnsupported" in APP
    assert "/api/voice-ask" in APP
    assert "/api/transcribe" in APP
    assert "/api/ask" in APP
    assert "/api/claim-check" in APP
    assert "/api/money-check" in APP
    assert "/api/compare" in APP
    assert "/api/red-flags" in APP
    assert "playSpokenSummary" in APP
    assert "/api/tts" in APP
    assert "sanitizeUserFacingText" in APP
    assert "renderRichMarkdown" in APP
    assert 'class="source-link cite-pill"' in APP
    assert "simpleVoiceAgentMount" in APP
    shadow = APP[APP.index("function voiceWidgetShadowRoot()") : APP.index("function voiceFixedContainer")]
    assert "simpleVoiceAgentMount" in shadow
    assert "voiceAgentMount" in shadow
    live = APP[APP.index("function startSimpleVoiceLiveCall()") : APP.index("function trapSimpleVoiceFocus")]
    assert "launcher.click" in live
    assert "restoreSamvaadWidget" in live
    move = APP[APP.index("function moveSamvaadToSimpleVoice()") : APP.index("function restoreSamvaadWidget")]
    assert 'classList.add("simple-voice-live")' in move
    assert "simple-voice-live" in CSS
    assert 'document.body.classList.add("simple-voice-open")' in APP
    assert "closeSimpleVoice" in APP
    assert "Escape" in APP
    cited = APP[APP.index("function openCitedFilingFromSurface") : APP.index("function livingProofTextLooksLocalized")]
    assert 'switchView("workspace"' in cited
    assert "selectActiveFiling" in cited
    assert "loadInspectorPage" in cited
    assert "revealInspectorOnMobile" in cited
    click = APP[APP.index('closest(".inline-cite, .cite-pill, .kpi-cell")') : APP.index("function revealInspectorOnMobile")]
    assert "#simpleVoiceView, #livingProofCard" in click
    assert "openCitedFilingFromSurface" in click
    start = APP.index('window.addEventListener("bhav:languagechange"')
    listener = APP[start : APP.index("refreshLivingProof();\n    });", start) + len("refreshLivingProof();")]
    assert "syncSimpleVoiceTalkLabel" in listener
    assert "syncSimpleVoiceMicNote" in listener
    assert "refreshLivingProof" in listener


def test_living_proof_card_and_market_badge() -> None:
    card = HTML[HTML.index('id="livingProofCard"') : HTML.index('id="homeFilingsGrid"')]
    assert "FALSE" in card
    assert "4.7%" in card
    assert "19,510" in card
    assert "Page 4" in card
    assert "NSE" in card
    assert "HDFCBANK" in card
    assert 'data-fid="hdfc_bank_q2_fy27"' in card
    assert 'data-page="4"' in card
    assert 'id="livingProofPrice"' in card
    assert 'id="livingProofChange"' in card
    assert "fetchMarketQuote" in APP
    assert "renderLivingProofQuote" in APP
    assert "price_inr" in APP
    assert "change_pct" in APP
    quote = APP[APP.index("function renderLivingProofQuote") : APP.index("async function refreshLivingProof")]
    assert "_quoteHasPrice" in quote
    assert "_fmtInrPrice" in quote
    assert "livingProofPrice" in quote
    refresh = APP[APP.index("async function refreshLivingProof") : APP.index("async function init()")]
    assert "/api/claim-check" in refresh
    assert "proof.fact" in refresh
    assert "hdfc_bank_q2_fy27" in refresh


def test_new_css_has_no_left_edge_accent_and_respects_motion() -> None:
    block = _p11_css()
    assert "border-left" not in block
    assert "prefers-reduced-motion" in block
    assert "svOrbPulse" in block
    assert "svWave" in block
    assert ".simple-voice-view" in block
    assert "body.simple-voice-open" in block
    assert "overflow: hidden" in block


def test_p11_sources_have_no_confidentiality_leaks() -> None:
    blob = "\n".join((HTML, CSS, APP, I18N, (FRONTEND / "hero3d.js").read_text(encoding="utf-8")))
    lowered = blob.lower()
    assert "preview docs" not in lowered
    assert "early-access" not in lowered
    assert "early access" not in lowered
