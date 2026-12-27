"""Bhav v12.0 tests: 11-language-first landing picker, full client-side i18n, and backend language sync."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from fastapi.testclient import TestClient

from backend.main import app

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"

EXPECTED_LANG_META = {
    "en-IN": ("English", None),
    "hi-IN": ("हिन्दी", (0x0900, 0x097F)),
    "ta-IN": ("தமிழ்", (0x0B80, 0x0BFF)),
    "te-IN": ("తెలుగు", (0x0C00, 0x0C7F)),
    "kn-IN": ("ಕನ್ನಡ", (0x0C80, 0x0CFF)),
    "mr-IN": ("मराठी", (0x0900, 0x097F)),
    "bn-IN": ("বাংলা", (0x0980, 0x09FF)),
    "gu-IN": ("ગુજરાતી", (0x0A80, 0x0AFF)),
    "ml-IN": ("മലയാളം", (0x0D00, 0x0D7F)),
    "pa-IN": ("ਪੰਜਾਬੀ", (0x0A00, 0x0A7F)),
    "od-IN": ("ଓଡ଼ିଆ", (0x0B00, 0x0B7F)),
}


def _load_i18n_data() -> dict:
    """Evaluate frontend/i18n.js in a minimal Node sandbox and export window.BhavI18n data."""
    script = """
    const fs = require("fs");
    const vm = require("vm");
    const src = fs.readFileSync(process.argv[1], "utf8");
    const noop = () => {};
    const sandbox = {
      window: { localStorage: { getItem: () => null, setItem: noop }, dispatchEvent: noop },
      document: {
        readyState: "complete",
        documentElement: { lang: "en", dataset: {} },
        querySelectorAll: () => [],
        getElementById: () => null,
        addEventListener: noop,
      },
      CustomEvent: function(name, init) { this.type = name; this.detail = init && init.detail; },
    };
    vm.runInNewContext(src, sandbox);
    const api = sandbox.window.BhavI18n;
    console.log(JSON.stringify({
      storageKey: api.STORAGE_KEY,
      supported: api.SUPPORTED_LANGUAGES,
      translations: api.TRANSLATIONS,
    }));
    """
    proc = subprocess.run(
        ["node", "-e", script, str(FRONTEND / "i18n.js")],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(proc.stdout)


def test_i18n_js_served_by_fastapi() -> None:
    client = TestClient(app)
    res = client.get("/static/i18n.js")
    assert res.status_code == 200
    assert "BhavI18n" in res.text
    assert "applyLanguage" in res.text


def test_i18n_has_all_11_languages_with_complete_non_empty_keys() -> None:
    data = _load_i18n_data()
    assert data["storageKey"] == "bhav_lang"
    supported_codes = [item["code"] for item in data["supported"]]
    assert supported_codes == list(EXPECTED_LANG_META.keys())

    translations = data["translations"]
    assert set(translations.keys()) == set(EXPECTED_LANG_META.keys())

    en_keys = set(translations["en-IN"].keys())
    assert len(en_keys) >= 75, f"Expected comprehensive UI keys, got {len(en_keys)}"
    # Exact English search placeholder required by v11.11 tests
    assert (
        translations["en-IN"]["header.searchPlaceholder"]
        == "Search any of 5,738 NSE / BSE stocks (e.g. INFY, Zomato, 500180)"
    )

    for code, (native_label, script_range) in EXPECTED_LANG_META.items():
        entry = next(x for x in data["supported"] if x["code"] == code)
        assert entry["native"] == native_label
        lang_dict = translations[code]
        missing = en_keys - set(lang_dict.keys())
        assert not missing, f"{code} missing keys: {sorted(missing)}"
        for key, val in lang_dict.items():
            assert isinstance(val, str) and val.strip(), f"{code}.{key} is empty"
        if script_range is not None:
            lo, hi = script_range
            # Core UI keys must contain native Unicode script characters
            for core_key in (
                "home.langLabel",
                "home.titleLead",
                "home.subcopy",
                "home.ctaPrimary",
                "header.searchBtn",
                "tab.briefFull",
                "brief.genBtn",
                "ask.submit",
            ):
                val = lang_dict[core_key]
                assert any(lo <= ord(ch) <= hi for ch in val), (
                    f"{code}.{core_key} missing native script: {val!r}"
                )


def test_landing_page_has_11_native_script_pills_and_script_order() -> None:
    html = (FRONTEND / "index.html").read_text(encoding="utf-8")
    assert 'id="homeLangPicker"' in html
    for code, (native_label, _) in EXPECTED_LANG_META.items():
        pattern = rf'<button[^>]*class="home-lang-pill[^"]*"[^>]*data-lang="{re.escape(code)}"[^>]*>{re.escape(native_label)}</button>'
        assert re.search(pattern, html), f"Missing landing pill for {code} ({native_label})"

    # i18n.js must load BEFORE app.js
    i18n_pos = html.index('/static/i18n.js')
    app_pos = html.index('/static/app.js')
    assert i18n_pos < app_pos, "i18n.js must load before app.js"

    # Preserve default English strings checked by existing tests
    assert "Check the filing <em>before you buy.</em>" in html
    assert 'placeholder="Search any of 5,738 NSE / BSE stocks (e.g. INFY, Zomato, 500180)"' in html


def test_i18n_persistence_and_backend_language_sync_markers() -> None:
    i18n_src = (FRONTEND / "i18n.js").read_text(encoding="utf-8")
    app_src = (FRONTEND / "app.js").read_text(encoding="utf-8")

    # Persistence + DOM lang + secondary select sync
    assert 'STORAGE_KEY = "bhav_lang"' in i18n_src
    assert "document.documentElement.lang = code" in i18n_src
    assert 'getElementById("langSelect")' in i18n_src
    assert 'getElementById("concallLangSelect")' in i18n_src

    # app.js wires BhavI18n and never hardcodes en-IN in ensureBriefForDub
    assert "window.BhavI18n" in app_src
    assert "bhav:languagechange" in app_src
    assert "syncBriefPanelLanguage" in app_src
    dub_fn = app_src[app_src.index("async function ensureBriefForDub") : app_src.index("async function dubBriefing")]
    assert 'language_code: currentLang' in dub_fn
    assert 'language_code: "en-IN"' not in dub_fn
