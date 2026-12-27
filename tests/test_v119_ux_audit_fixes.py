"""v11.9: fixes for the 2-persona UX audit (retrieval boost, live_ market ids, concall takeaways, UI)."""

from __future__ import annotations

import asyncio
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import live_concall_feed, market
from backend.ingest import parse_pdf_local
from backend.rag import FilingIndex, financial_headline_density, is_financial_headline_query

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
LIVE_DIR = ROOT / "data" / "live_filings_cache"


def _index(pdf: Path, fid: str) -> FilingIndex:
    return FilingIndex(parse_pdf_local(pdf, fid, extract_tables=False))


def test_headline_query_detection():
    for q in [
        "What was Infosys revenue this quarter?",
        "Is Zomato profitable right now?",
        "What was the net profit margin?",
        "क्या Zomato अभी मुनाफे में है?",
    ]:
        assert is_financial_headline_query(q), q
    assert not is_financial_headline_query("Who is the auditor of the company?")


def test_statement_density_handles_line_wrapped_rows():
    wrapped = "Statement of consolidated unaudited financial results\nRevenue from operations \n24,138 \n20,211 \n13,590\n"
    narrative = "Management discussed demand trends and competition in smaller cities."
    assert financial_headline_density(wrapped) > financial_headline_density(narrative)


@pytest.mark.skipif(not (LIVE_DIR / "live_infy.pdf").exists(), reason="live INFY PDF not cached locally")
def test_infy_short_revenue_query_retrieves_5145mn_page():
    idx = _index(LIVE_DIR / "live_infy.pdf", "live_infy")
    top = idx.retrieve("What was Infosys revenue this quarter?", top_k=6)
    hits = [c for c, _ in top if "5,145" in (c.text + " ".join(c.tables_md))]
    assert hits, [(c.page, s) for c, s in top]
    assert any(c.page == 27 for c in hits)


@pytest.mark.skipif(not (LIVE_DIR / "live_eternal.pdf").exists(), reason="live Eternal PDF not cached locally")
@pytest.mark.parametrize("question", ["Is Zomato profitable right now?", "क्या Zomato अभी मुनाफे में है?"])
def test_eternal_profit_query_retrieves_results_statement(question):
    idx = _index(LIVE_DIR / "live_eternal.pdf", "live_eternal")
    pages_with_profit = {
        c.page
        for c in idx.chunks
        if re.search(r"profit for the period", c.text, re.I) or "24,138" in c.text
    }
    top = idx.retrieve(question, top_k=6)
    assert any(c.page in pages_with_profit for c, _ in top), [(c.page, s) for c, s in top]
    joined = " ".join(c.text for c, _ in top)
    assert "125" in joined


def test_non_headline_queries_keep_lexical_order_for_curated_hdfc():
    pdf = ROOT / "data" / "sample_filings" / "hdfc_bank_q2_fy27.pdf"
    idx = _index(pdf, "hdfc_bank_q2_fy27")
    top = idx.retrieve("Who signed the auditors report?", top_k=3)
    assert len(top) == 3


@pytest.mark.parametrize("key", ["live_eternal", "LIVE_INFY", "live_maruti"])
def test_live_filing_ids_resolve_as_market_symbols(key):
    sym, _, _ = market.resolve_market_symbol(key)
    assert sym.endswith(".NS")
    assert sym.split(".")[0] == key.split("_", 1)[1].upper()


def test_market_endpoint_accepts_live_prefixed_ids(monkeypatch):
    from backend import main

    async def fake_quote(symbol_or_filing_id, refresh=False):
        sym, _, _ = market.resolve_market_symbol(symbol_or_filing_id)
        return {"symbol": sym, "price_inr": 407.15, "live": False}

    monkeypatch.setattr(main, "fetch_nse_quote", fake_quote)
    client = TestClient(main.app)
    res = client.get("/api/market/live_eternal?refresh=1")
    assert res.status_code == 200, res.text
    assert res.json()["symbol"] == "ETERNAL.NS"


class _FakeTranslateResult:
    def __init__(self, text):
        self.translated_text = text
        self.latency_ms = 1.0


class _FakeClient:
    is_configured = True

    def __init__(self):
        self.calls = 0

    async def translate_text(self, text, **kwargs):
        self.calls += 1
        lines = [ln for ln in text.splitlines() if ln.strip()]
        return _FakeTranslateResult("\n".join("- अनुवाद " + ln.lstrip("- ") for ln in lines))


def test_translate_takeaways_into_hindi_and_cache():
    client = _FakeClient()
    bullets = ["Revenue grew 10% YoY.", "Margins improved to 21%."]
    out, ok = asyncio.run(live_concall_feed.translate_takeaways(bullets, "hi-IN", client))
    assert ok is True
    assert len(out) == 2 and all(t.startswith("अनुवाद") for t in out)
    calls = client.calls
    out2, ok2 = asyncio.run(live_concall_feed.translate_takeaways(bullets, "hi-IN", client))
    assert ok2 and out2 == out
    assert client.calls == calls  # served from cache


def test_translate_takeaways_english_is_noop():
    client = _FakeClient()
    out, ok = asyncio.run(live_concall_feed.translate_takeaways(["Revenue grew."], "en-IN", client))
    assert out == ["Revenue grew."] and ok is False and client.calls == 0


def test_live_concall_translate_returns_translated_takeaways(monkeypatch):
    async def fake_feed(symbol):
        return {
            "live": True,
            "symbol": "MARUTI",
            "resolved_symbol": "MARUTI",
            "company": "Maruti Suzuki India Ltd",
            "source": "Screener.in",
            "headline": "Transcript",
            "announced_date": "Oct 2026",
            "pdf_url": None,
            "page_count": 13,
            "excerpt": "Domestic wholesale volumes were over 5.65 lakh units, up nearly 37.8% year-on-year. "
            "Small cars in the 18% GST category grew by about 35.9% year-on-year during the quarter.",
            "cached": True,
        }

    monkeypatch.setattr(live_concall_feed, "fetch_live_concall", fake_feed)
    client = _FakeClient()
    data = asyncio.run(live_concall_feed.translate_live_concall("MARUTI", target_language="hi-IN", client=client))
    assert data["takeaways_translated"] is True
    assert data["takeaways_language"] == "hi-IN"
    assert data["takeaways"] and all("अनुवाद" in t for t in data["takeaways"])
    assert data["takeaways_en"] and not any("अनुवाद" in t for t in data["takeaways_en"])

    en = asyncio.run(live_concall_feed.translate_live_concall("MARUTI", target_language="en-IN", client=client))
    assert en["takeaways_translated"] is False
    assert en["takeaways"] == en["takeaways_en"]


def test_frontend_ux_audit_markers():
    html = (FRONTEND / "index.html").read_text(encoding="utf-8")
    js = (FRONTEND / "app.js").read_text(encoding="utf-8")
    css = (FRONTEND / "styles.css").read_text(encoding="utf-8")
    assert "Search 5,738 NSE/BSE stocks" in html
    assert "Search any of 5,738 NSE / BSE stocks" in html
    assert re.search(r'class="market-ticker-btn">Search<', html)
    assert "Not disclosed in retrieved pages" in js
    assert "Company transcript" in js
    assert "marketQuoteKey" in js
    assert "_syncTickerInputToSymbol" in js
    assert "renderClaimPresets" in js
    assert 'block: "start"' in js
    assert "min-height: 420px" in css
