"""Bhav v12.2 Batch 4: voice panel Escape + clearance (#11), >=44px mobile/iPad tap
targets (#14), Compare scroll hint (#15), Indic architecture toggle overflow (#16),
mobile Back to Research scroll restore (#18)."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
APP_JS = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
CSS = (ROOT / "frontend" / "styles.css").read_text(encoding="utf-8")
I18N = (ROOT / "frontend" / "i18n.js").read_text(encoding="utf-8")
ALL_LANGS = [
    "en-IN", "hi-IN", "ta-IN", "te-IN", "kn-IN",
    "mr-IN", "bn-IN", "gu-IN", "ml-IN", "pa-IN", "od-IN",
]


def _block(css: str, marker: str) -> str:
    start = css.index(marker)
    return css[start:]


BATCH4 = _block(CSS, "Bhav v12.2 Batch 4")


# --- #11 voice panel ----------------------------------------------------------

def test_voice_panel_escape_closes_panel_and_restores_focus() -> None:
    assert "function closeVoicePanel()" in APP_JS
    assert "function voicePanelCloseButton(root)" in APP_JS
    assert 'document.body.classList.toggle("voice-panel-open", open)' in APP_JS
    assert "launcher.focus({ preventScroll: true })" in APP_JS
    # Escape handler wired for the voice panel, modals keep precedence.
    idx = APP_JS.index("if (closeVoicePanel()) {")
    window = APP_JS[idx - 600: idx]
    assert 'e.key !== "Escape"' in window
    assert "uploadModal" in window and "benchmarksModal" in window


def test_voice_panel_open_reserves_mobile_bottom_clearance() -> None:
    assert "body.view-workspace.voice-panel-open" in BATCH4
    rule = BATCH4[BATCH4.index("body.view-workspace.voice-panel-open"):]
    assert "padding-bottom: 150px" in rule[:200]


# --- #14 tap targets ----------------------------------------------------------

TAP_SELECTORS = [
    ".home-lang-pill",
    ".mobile-pane-btn",
    ".ws-tab",
    ".prompt-chip",
    ".check-pill",
    ".cite-pill",
    ".inline-cite",
    ".mc-invest-chip",
    ".inspector-back-btn",
    ".judge-try-btn",
    ".btn-card-action",
    ".visual-pill-btn",
    "#langSelect",
]


def test_mobile_ipad_tap_targets_are_at_least_44px() -> None:
    assert "@media (max-width: 900px)" in BATCH4  # covers 390x844 phones and 820x1180 iPad
    for sel in TAP_SELECTORS:
        assert sel in BATCH4, sel
    assert BATCH4.count("44px") >= 12


def test_desktop_tab_density_unchanged() -> None:
    # Desktop keeps the original 42px tab height; the 44px bump lives in the <=900px block.
    assert ".ws-tab {\n  position: relative;\n  height: 42px;" in CSS


# --- #15 compare scroll hint --------------------------------------------------

def test_compare_tables_get_scroll_hint_shell() -> None:
    assert "function decorateCompareTables()" in APP_JS
    assert 'shell.className = "cmp-table-shell"' in APP_JS
    assert 'hintEl.className = "cmp-scroll-hint"' in APP_JS
    assert 'i18nT("compare.scrollHint"' in APP_JS
    assert ".cmp-table-shell.is-scrollable .cmp-scroll-hint" in BATCH4
    assert ".cmp-table-shell.is-scrollable:not(.at-end)::after" in BATCH4
    assert "@media (max-width: 640px)" in BATCH4


NODE = shutil.which("node")


def _node_i18n_lookup(keys: list[str]) -> dict:
    script = r'''
const fs = require("fs");
const vm = require("vm");
const src = fs.readFileSync(process.argv[1], "utf8");
const store = {};
const el = () => ({ dataset: {}, setAttribute() {}, getAttribute() { return null; }, addEventListener() {}, classList: { toggle() {} }, querySelectorAll() { return []; }, value: "" });
const document = {
  readyState: "complete",
  documentElement: { lang: "", dataset: {} },
  querySelectorAll() { return []; },
  getElementById() { return null; },
  addEventListener() {},
};
const window = { localStorage: { getItem() { return null; }, setItem() {} }, dispatchEvent() {}, addEventListener() {} };
const ctx = { window, document, CustomEvent: function () {}, console };
window.window = window;
vm.createContext(ctx);
vm.runInContext(src, ctx);
const keys = JSON.parse(process.argv[2]);
const out = {};
for (const lang of ctx.window.BhavI18n.SUPPORTED_LANGUAGES.map((l) => l.code)) {
  out[lang] = {};
  for (const k of keys) out[lang][k] = ctx.window.BhavI18n.t(k, lang);
}
process.stdout.write(JSON.stringify(out));
'''
    res = subprocess.run(
        [NODE, "-e", script, str(ROOT / "frontend" / "i18n.js"), json.dumps(keys)],
        capture_output=True, text=True, timeout=30,
    )
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout)


@pytest.mark.skipif(NODE is None, reason="node not installed")
def test_compare_scroll_hint_localized_in_all_11_languages() -> None:
    table = _node_i18n_lookup(["compare.scrollHint", "compare.scrollRegion"])
    assert set(table) == set(ALL_LANGS)
    english = table["en-IN"]["compare.scrollHint"]
    assert english and english != "compare.scrollHint"
    for lang in ALL_LANGS:
        for key in ("compare.scrollHint", "compare.scrollRegion"):
            val = table[lang][key]
            assert val and val != key, (lang, key)
            if lang != "en-IN":
                assert val != table["en-IN"][key], (lang, key)
                assert any(ord(ch) > 0x900 for ch in val), (lang, key)
    assert '"or-IN"' not in I18N


# --- #16 architecture toggle overflow -----------------------------------------

def test_architecture_toggle_wraps_on_narrow_screens() -> None:
    assert ".built-with-sarvam-summary > div" in BATCH4
    idx = BATCH4.index(".built-with-sarvam-toggle {")
    assert "white-space: normal" in BATCH4[idx: idx + 200]
    assert "flex-wrap: wrap" in BATCH4


# --- #18 back to research scroll restore --------------------------------------

def test_mobile_back_to_research_restores_scroll() -> None:
    assert "let mobileResearchScrollY = null;" in APP_JS
    start = APP_JS.index("function setMobilePane(pane) {")
    body = APP_JS[start: APP_JS.index("function updatePanePageLabel", start)]
    assert "mobileResearchScrollY = window.scrollY" in body
    assert "inspector && !wasInspector && mobile" in body
    assert "wasInspector && mobile && mobileResearchScrollY !== null" in body
    assert "window.scrollTo({ top: y, left: 0, behavior: \"instant\" })" in body
    assert '$("backToResearchBtn").addEventListener("click", () => setMobilePane("research"))' in APP_JS


# --- confidentiality ----------------------------------------------------------

def test_batch4_sources_do_not_name_unreleased_models() -> None:
    # Only public Bulbul naming is allowed for TTS.
    for text in (APP_JS, CSS, I18N):
        assert "preview docs" not in text.lower()
