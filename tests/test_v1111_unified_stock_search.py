"""v11.11: ONE unified stock search bar in the top header.

The 5-stock <select id="filingSelect"> stays in the DOM (hidden + synced) and the
#marketTickerForm search moves from the price strip into the header.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import instruments
from backend import main

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"


def _html() -> str:
    return (FRONTEND / "index.html").read_text(encoding="utf-8")


def _js() -> str:
    return (FRONTEND / "app.js").read_text(encoding="utf-8")


def _css() -> str:
    return (FRONTEND / "styles.css").read_text(encoding="utf-8")


def _header(html: str) -> str:
    start = html.index('<header class="ws-header">')
    return html[start : html.index("</header>", start)]


def _market_strip(html: str) -> str:
    start = html.index('<section id="marketStrip"')
    return html[start : html.index("</section>", start)]


@pytest.fixture(scope="module")
def client():
    return TestClient(main.app)


@pytest.fixture(scope="module", autouse=True)
def _catalog():
    instruments.ensure_catalog_sync()


def test_search_form_lives_in_top_header():
    header = _header(_html())
    assert 'id="marketTickerForm"' in header
    assert 'id="marketTickerInput"' in header
    assert re.search(r'class="market-ticker-btn">Search<', header)
    assert "unified-stock-search" in header


def test_only_one_stock_search_form_exists():
    html = _html()
    assert html.count('id="marketTickerForm"') == 1
    assert html.count('id="marketTickerInput"') == 1


def test_price_strip_has_no_duplicate_search_input():
    strip = _market_strip(_html())
    assert "marketTickerForm" not in strip
    assert "marketTickerInput" not in strip
    assert "<input" not in strip
    assert 'id="marketRefreshBtn"' in strip


def test_filing_select_kept_hidden_but_present_for_existing_js():
    html = _html()
    m = re.search(r'<select id="filingSelect"[^>]*>', html)
    assert m, "#filingSelect must stay in the DOM so existing JS/tests keep working"
    tag = m.group(0)
    assert "unified-hidden-select" in tag
    assert "hidden" in tag
    assert 'aria-hidden="true"' in tag
    assert 'tabindex="-1"' in tag
    css = _css()
    assert re.search(r"#filingSelect\.unified-hidden-select[^{]*\{[^}]*display:\s*none\s*!important", css)
    js = _js()
    assert '$("filingSelect").addEventListener("change"' in js


def test_hidden_filing_select_ignores_live_placeholder_values():
    js = _js()
    block = js[js.index('$("filingSelect").addEventListener("change"') :]
    block = block[: block.index("});") + 3]
    assert 'v === "__live__"' in block
    assert "state.activeLiveStock.filingId === v" in block


def test_focus_menu_lists_five_instant_filings_and_hint():
    js = _js()
    assert "function showInstantMenu()" in js
    assert "Instant Nifty 50 Filings (Q2 FY27)" in js
    assert (
        "Or type any of 5,738 NSE / BSE stocks, company names, or BSE codes (e.g. Zomato, INFY, 500180)"
        in js
    )
    order = js[js.index("const INSTANT_FILING_ORDER") :]
    order = order[: order.index("];")]
    ids = re.findall(r'"([a-z_]+_q2_fy27)"', order)
    assert ids == [
        "bharti_airtel_q2_fy27",
        "hdfc_bank_q2_fy27",
        "icici_bank_q2_fy27",
        "reliance_q2_fy27",
        "wipro_q2_fy27",
    ]
    assert 'input.addEventListener("focus"' in js
    assert "openUnifiedDefault()" in js
    assert "selectActiveFiling(fid)" in js


def test_typing_uses_live_instrument_search_including_fuzzy():
    js = _js()
    assert "/api/instruments/search?limit=8&q=" in js
    # Empty input falls back to the instant menu instead of closing.
    assert "if (isUnified && (!q || unifiedShowsCurrentOrEmpty())) { showInstantMenu(); return; }" in js


def test_unified_input_syncs_to_active_company():
    js = _js()
    assert "function _syncUnifiedSearchToActive(force)" in js
    assert "function _activeTickerSymbol()" in js
    # Curated switches no longer blank the search box.
    assert 'tickerInp.value = ""' not in js
    # Live stocks sync the resolved symbol (e.g. Zomato -> ETERNAL).
    assert "if (data.resolved_symbol) _syncTickerInputToSymbol(data.resolved_symbol);" in js
    # Concall sync path still updates the (now header) input.
    assert "function _syncTickerInputToSymbol(sym)" in js


def test_escape_closes_unified_menu():
    js = _js()
    assert 'if (isUnified && e.key === "Escape" && !list.hidden)' in js
    assert 'document.querySelectorAll(".instrument-typeahead")' in js


def test_ticker_notice_renders_below_market_strip_not_in_header():
    js = _js()
    assert 'strip.insertAdjacentElement("afterend", box)' in js


def test_header_search_responsive_css():
    css = _css()
    assert ".ws-header .unified-stock-search" in css
    assert "@media (min-width: 901px) and (max-width: 1120px)" in css
    assert ".market-strip .market-refresh-btn {\n  margin-left: auto;" in css


def test_search_api_still_supports_symbol_bse_code_and_typo(client):
    infy = client.get("/api/instruments/search", params={"q": "INFY"}).json()
    assert infy["results"][0]["symbol"] == "INFY"
    bse = client.get("/api/instruments/search", params={"q": "500180"}).json()
    assert bse["results"][0]["symbol"] == "HDFCBANK"
    typo = client.get("/api/instruments/search", params={"q": "relaince"}).json()
    assert typo["fuzzy"] is True
    assert typo["results"][0]["symbol"] == "RELIANCE"
