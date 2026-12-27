"""v11.10: Round 2 UX audit + iPad/desktop visual fixes."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import instruments
from backend import main
from backend.ingest import normalize_pdf_ligatures
from backend.rag import normalize_hindi_billion_units, sanitize_hindi_wording
from backend.sarvam_client import _protect_fiscal_tokens, _restore_fiscal_tokens

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"


@pytest.fixture(scope="module")
def client():
    return TestClient(main.app)


@pytest.fixture(scope="module", autouse=True)
def _catalog():
    instruments.ensure_catalog_sync()


def _js() -> str:
    return (FRONTEND / "app.js").read_text(encoding="utf-8")


def _css() -> str:
    return (FRONTEND / "styles.css").read_text(encoding="utf-8")


# 6. Fuzzy ticker matching + search metadata -------------------------------------------------

def test_fuzzy_search_relaince_suggests_reliance(client):
    body = client.get("/api/instruments/search", params={"q": "relaince"}).json()
    assert body["count"] >= 1
    assert body["fuzzy"] is True
    assert body["exact"] is False
    assert body["did_you_mean"] == "RELIANCE"
    assert body["results"][0]["symbol"] == "RELIANCE"


def test_fuzzy_search_zomatoo_suggests_eternal(client):
    body = client.get("/api/instruments/search", params={"q": "zomatoo"}).json()
    assert body["fuzzy"] is True
    assert body["results"][0]["symbol"] == "ETERNAL"


def test_exact_search_is_not_flagged_fuzzy(client):
    for q in ["RELIANCE", "infy", "hdfc bank", "500180"]:
        body = client.get("/api/instruments/search", params={"q": q}).json()
        assert body["count"] >= 1, q
        assert body["fuzzy"] is False, q
        assert body["exact"] is True, q


def test_unknown_symbol_returns_no_suggestions(client):
    body = client.get("/api/instruments/search", params={"q": "XYZFAKE123"}).json()
    assert body["count"] == 0
    assert body["fuzzy"] is False
    assert body["did_you_mean"] is None


def test_fuzzy_does_not_match_short_or_numeric_queries():
    assert instruments.fuzzy_instrument_matches("abc") == []
    assert instruments.fuzzy_instrument_matches("123456") == []


def test_frontend_did_you_mean_and_single_unknown_state():
    js = _js()
    assert "handleTickerSubmitGuards" in js
    assert "Did you mean " in js
    assert "Ticker not found in NSE/BSE master" in js
    assert "showUnknownTickerState" in js
    assert ".did-you-mean-chip" in _css()


# 1 & 4. Tips panel scroll + stale tips reset -----------------------------------------------

def test_desktop_tips_panel_is_scrollable():
    css = _css()
    block = css[css.index("Desktop Tips panel: scroll inside the panel"):]
    assert "#tab-claim.tab-panel.active" in block
    assert "overflow-y: auto" in block
    assert "revealClaimVerdictOnDesktop" in _js()


def test_switching_company_clears_tip_input_and_verdict():
    js = _js()
    start = js.index("function resetClaimPanel(")
    body = js[start:start + 1200]
    assert '$("claimInput")' in body
    assert 'input.value = ""' in body
    assert '$("claimOutput")' in body
    reset = js[js.index("function resetFilingPanels("):]
    assert "resetClaimPanel(filingId)" in reset[:300]


# 3. Compare follows active filing -----------------------------------------------------------

def test_compare_defaults_follow_active_filing():
    js = _js()
    assert "function defaultCompareSelection()" in js
    assert "COMPARE_PEER_BY_FILING" in js
    assert "reliance_q2_fy27: \"bharti_airtel_q2_fy27\"" in js
    render = js[js.index("function renderCompareCheckboxes()"):]
    render = render[: render.index("function resetClaimPanel")] if "function resetClaimPanel" in render[:3000] else render[:3000]
    assert "defaultCompareSelection()" in render
    # Old hardcoded bank pair is no longer the unconditional default.
    assert "const isChecked = useDefaultPair" not in js
    assert "syncCompareToActiveFiling();" in js


def test_compare_does_not_jump_inspector_to_other_company():
    js = _js()
    assert "pillSources.find((c) => c.filing_id === state.activeFilingId)" in js


# 5. Listen button + Hindi numbering ---------------------------------------------------------

def test_answer_cards_have_listen_button():
    js = _js()
    assert "listen-answer-btn" in js
    assert 'defaultLabel: i18nT("qa.listen", "Listen")' in js
    assert "Loading audio…" in js


def test_hindi_prompt_requests_crore():
    src = (ROOT / "backend" / "rag.py").read_text(encoding="utf-8")
    assert "HINDI NUMBERING" in src
    assert "करोड़" in src


def test_hindi_bn_normalized_to_crore():
    text = "कंसेलिडेटेड नेट प्रॉफिट ₹ 207.0 bn (₹ 2,070 करोड़) था। स्टैंडअलोन PAT ₹ 195.1 bn था।"
    out = sanitize_hindi_wording(text, "hi-IN")
    assert "bn" not in out
    assert "₹ 2,070 करोड़" in out
    assert "₹19,510 करोड़" in out
    assert sanitize_hindi_wording("PAT ₹195.1 bn", "en-IN") == "PAT ₹195.1 bn"
    assert normalize_hindi_billion_units("revenue ₹5,145 million") == "revenue ₹5,145 million"


# 7. Ligatures + glossary guard --------------------------------------------------------------

def test_pdf_ligatures_normalized():
    assert normalize_pdf_ligatures("O\ufb03cer") == "Officer"
    assert normalize_pdf_ligatures("O\u01aficer") == "Officer"
    assert normalize_pdf_ligatures("\ufb01le \ufb02ow \ufb00") == "file flow ff"
    assert normalize_pdf_ligatures("") == ""


def test_page_endpoint_text_has_no_ligatures(client):
    res = client.get("/api/filings/wipro_q2_fy27/page/1")
    assert res.status_code == 200
    text = res.json().get("text", "")
    assert not any(ch in text for ch in "\ufb00\ufb01\ufb02\ufb03\ufb04")


def test_period_terms_protected_during_translation():
    protected, tokens = _protect_fiscal_tokens("Revenue grew 4% sequentially and 16% year-on-year in Q2 FY27 (QoQ vs YoY).")
    originals = [o for _, o in tokens]
    assert "sequentially" in originals
    assert "year-on-year" in originals
    assert "QoQ" in originals and "YoY" in originals
    assert "Q2 FY27" in originals
    assert "sequentially" not in protected
    assert _restore_fiscal_tokens(protected, tokens) == "Revenue grew 4% sequentially and 16% year-on-year in Q2 FY27 (QoQ vs YoY)."


def test_frontend_pdf_loading_spinner_and_markdown_bullets():
    js = _js()
    assert "pdf-page-loading" in js
    assert "md-bullets" in js
    css = _css()
    assert ".pdf-page-loading" in css
    assert ".md-bullets" in css


# 2. Mobile citation -------------------------------------------------------------------------

def test_mobile_citation_switches_to_pdf_pane_and_scrolls():
    js = _js()
    assert "function revealInspectorOnMobile()" in js
    assert "revealInspectorOnMobile();" in js
    css = _css()
    assert "body.view-workspace.pane-inspector .ws-left" in css
    assert "← Back to Research" in (FRONTEND / "index.html").read_text(encoding="utf-8")


# 8. Visual fixes ----------------------------------------------------------------------------

def test_audio_timestamp_cannot_overflow_player():
    css = _css()
    block = css[css.index("60s Audio Brief player: let the waveform shrink"):]
    assert "min-width: 0" in block
    assert ".audio-time" in block
    assert "flex-shrink: 0" in block


def test_split_view_vision_panel_not_squashed():
    css = _css()
    assert "grid-auto-rows: max-content" in css
    assert "vision-text-pill" in _js()


def test_desktop_voice_fab_clear_of_pdf():
    css = _css()
    assert "Desktop floating voice button: keep it off the right edge" in css
    assert "padding-right: 76px" in css


# 9. Escape ----------------------------------------------------------------------------------

def test_escape_closes_modals():
    js = _js()
    assert 'e.key !== "Escape"' in js
    assert "setUploadModal(false)" in js
    assert "setBenchmarksModal(false)" in js
