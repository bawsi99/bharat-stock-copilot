"""Bhav v12.2 Batch 1: company-name Enter (#1), typo Enter (#10), fast stock-switch race (#2)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from backend import instruments, live_concall_feed as lcf, main

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"


def _js() -> str:
    return (FRONTEND / "app.js").read_text(encoding="utf-8")


def _fn(js: str, header: str) -> str:
    start = js.index(header)
    # crude body slice: until the next top-level "\n  function " / "\n  async function "
    nxt = [i for i in (js.find("\n  function ", start + 5), js.find("\n  async function ", start + 5)) if i != -1]
    return js[start : min(nxt)] if nxt else js[start:]


@pytest.fixture()
def client():
    instruments.ensure_catalog_sync()
    return TestClient(main.app)


# ---------------------------------------------------------------------------
# Backend: company names passed directly to the live endpoints resolve (#1)
# ---------------------------------------------------------------------------

COMPANY_NAMES = [
    ("HDFC Bank", "HDFCBANK", "hdfc_bank_q2_fy27"),
    ("Bharti Airtel", "BHARTIARTL", "bharti_airtel_q2_fy27"),
    ("Reliance Industries", "RELIANCE", "reliance_q2_fy27"),
    ("ICICI Bank", "ICICIBANK", "icici_bank_q2_fy27"),
]


@pytest.mark.parametrize("name,sym,fid", COMPANY_NAMES)
def test_index_live_resolves_curated_company_names(client, name, sym, fid):
    res = client.post("/api/filings/index-live/" + name)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["is_curated"] is True
    assert body["filing_id"] == fid
    assert body["resolved_symbol"] == sym


def test_index_live_resolves_tata_consultancy_to_tcs(client):
    fake = AsyncMock(return_value={
        "found": False,
        "status": "no_filing_found",
        "input_symbol": "TCS",
        "resolved_symbol": "TCS",
        "company": "Tata Consultancy Services Ltd",
        "message": "none",
    })
    with patch.object(main, "fetch_latest_bse_filing_pdf_async", fake):
        res = client.post("/api/filings/index-live/Tata Consultancy")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["resolved_symbol"] == "TCS"
    assert body.get("detail") is None


def test_index_live_unknown_company_name_still_400(client):
    res = client.post("/api/filings/index-live/Not A Real Company Xyzzy")
    assert res.status_code == 400


@pytest.mark.parametrize(
    "name,sym",
    [("HDFC Bank", "HDFCBANK"), ("Bharti Airtel", "BHARTIARTL"), ("Reliance Industries", "RELIANCE"),
     ("ICICI Bank", "ICICIBANK"), ("Tata Consultancy", "TCS")],
)
def test_announcements_resolve_company_names(client, name, sym):
    lcf.clear_live_announcements_cache()
    with patch.object(lcf, "_fetch_live_announcements_sync", side_effect=lambda s, limit=5: {
        "live": False, "symbol": s, "items": [], "note": "stub"
    }) as stub:
        res = client.get("/api/announcements/live/" + name)
    assert res.status_code == 200, res.text
    called_with = stub.call_args[0][0]
    assert lcf.normalize_symbol_or_company_name(called_with)[1] == sym


def test_announcements_invalid_text_with_spaces_still_400(client):
    assert client.get("/api/announcements/live/Not A Real Company Xyzzy").status_code == 400
    assert client.get("/api/announcements/live/BAD$TICKER").status_code == 400


def test_normalize_symbol_or_company_name_helper():
    instruments.ensure_catalog_sync()
    assert lcf.normalize_symbol_or_company_name("HDFC Bank")[1] == "HDFCBANK"
    assert lcf.normalize_symbol_or_company_name("INFY")[1] == "INFY"
    with pytest.raises(ValueError):
        lcf.normalize_symbol_or_company_name("Not A Real Company Xyzzy")


# ---------------------------------------------------------------------------
# Search API contract the Enter resolver relies on
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "name,sym",
    [("HDFC Bank", "HDFCBANK"), ("Bharti Airtel", "BHARTIARTL"), ("Reliance Industries", "RELIANCE"),
     ("ICICI Bank", "ICICIBANK"), ("Tata Consultancy", "TCS")],
)
def test_search_company_names_top_match(client, name, sym):
    body = client.get("/api/instruments/search", params={"q": name, "limit": 5}).json()
    assert body["results"], name
    assert body["results"][0]["symbol"] == sym
    assert body["fuzzy"] is False


@pytest.mark.parametrize(
    "typo,sym",
    [("relaince", "RELIANCE"), ("airtle", "BHARTIARTL"), ("hdfcbnk", "HDFCBANK"), ("infossys", "INFY")],
)
def test_search_typos_are_fuzzy_with_expected_top(client, typo, sym):
    body = client.get("/api/instruments/search", params={"q": typo, "limit": 5}).json()
    assert body["fuzzy"] is True
    assert body["results"][0]["symbol"] == sym


# ---------------------------------------------------------------------------
# Frontend wiring
# ---------------------------------------------------------------------------


def test_submit_assigns_switch_seq_synchronously_before_any_await():
    js = _js()
    body = _fn(js, "async function submitUnifiedStockSearch(")
    assert body.index("beginStockSwitch()") < body.index("await ")
    handler = js[js.index('$("marketTickerForm").addEventListener("submit"'):]
    handler = handler[: handler.index("});") + 3]
    assert "submitUnifiedStockSearch(val)" in handler
    assert "await handleTickerSubmitGuards" not in handler


def test_switch_generation_checked_across_async_paths():
    js = _js()
    assert "let stockSwitchSeq = 0;" in js
    for header in (
        "async function selectLiveStock(",
        "function selectActiveFiling(",
        "async function loadActiveFilingMarketQuote(",
        "async function loadLiveBseUpdates(",
        "async function runMoneyCheckScorecard(",
        "async function resolveTickerSubmit(",
    ):
        assert "isStaleStockSwitch(" in _fn(js, header), header
    # Old independent counter no longer bumped on its own.
    assert "++liveStockSeq" not in js
    assert "liveStockSeq++" not in js
    assert "AbortController" in js


def test_typo_enter_loads_top_suggestion_with_hint():
    js = _js()
    body = _fn(js, "async function resolveTickerSubmit(")
    assert "data.fuzzy" in body
    assert "correctedFrom" in body
    assert "showDidYouMean(" not in body
    assert "Showing <strong>" in js


# Behavioural check of the resolver in Node with a stubbed fetch.
NODE_SCRIPT = r"""
const fs = require("fs");
const src = fs.readFileSync("frontend/app.js", "utf8");
function slice(header) {
  const s = src.indexOf(header);
  const ends = [src.indexOf("\n  function ", s + 5), src.indexOf("\n  async function ", s + 5)].filter((i) => i !== -1);
  return src.slice(s, Math.min(...ends));
}
const parts = [
  slice("function _matchCuratedFiling("),
  "const CURATED_SYMBOL_TO_FILING = " + src.split("const CURATED_SYMBOL_TO_FILING = ")[1].split("};")[0] + "};",
  slice("function _instrumentSymbol("),
  slice("function _normCompanyText("),
  slice("function _queryIsSymbolOf("),
  slice("async function resolveTickerSubmit("),
].join("\n");
const RESP = {
  "HDFC Bank": {fuzzy:false, exact:true, results:[{symbol:"HDFCBANK", nse_symbol:"HDFCBANK", bse_code:"500180", name:"HDFC BANK LTD."}]},
  "Bharti Airtel": {fuzzy:false, exact:true, results:[{symbol:"BHARTIARTL", nse_symbol:"BHARTIARTL", name:"BHARTI AIRTEL LIMITED"}]},
  "Reliance Industries": {fuzzy:false, exact:true, results:[{symbol:"RELIANCE", nse_symbol:"RELIANCE", name:"RELIANCE INDUSTRIES LTD."}]},
  "ICICI Bank": {fuzzy:false, exact:true, results:[{symbol:"ICICIBANK", nse_symbol:"ICICIBANK", name:"ICICI BANK LTD."}]},
  "Tata Consultancy": {fuzzy:false, exact:true, results:[{symbol:"TCS", nse_symbol:"TCS", name:"TATA CONSULTANCY SERVICES LTD."}]},
  "Infosys": {fuzzy:false, exact:true, results:[{symbol:"INFY", nse_symbol:"INFY", name:"INFOSYS LIMITED"}]},
  "relaince": {fuzzy:true, exact:false, results:[{symbol:"RELIANCE", nse_symbol:"RELIANCE", name:"RELIANCE INDUSTRIES LTD.", fuzzy:true}]},
  "airtle": {fuzzy:true, exact:false, results:[{symbol:"BHARTIARTL", nse_symbol:"BHARTIARTL", name:"BHARTI AIRTEL LIMITED", fuzzy:true}]},
  "hdfcbnk": {fuzzy:true, exact:false, results:[{symbol:"HDFCBANK", nse_symbol:"HDFCBANK", name:"HDFC BANK LTD.", fuzzy:true}]},
  "infossys": {fuzzy:true, exact:false, results:[{symbol:"INFY", nse_symbol:"INFY", name:"INFOSYS LIMITED", fuzzy:true}]},
  "PAYTM": {fuzzy:false, exact:true, results:[{symbol:"PAYTM", nse_symbol:"PAYTM", name:"One 97 Communications Limited"}]},
  "500209": {fuzzy:false, exact:true, results:[{symbol:"INFY", nse_symbol:"INFY", bse_code:"500209", name:"INFOSYS LIMITED"}]},
  "Tata": {fuzzy:false, exact:false, results:[{symbol:"TATACAP", nse_symbol:"TATACAP", name:"TATA CAPITAL LIMITED"}]},
  "XYZFAKE123": {fuzzy:false, exact:false, results:[]},
};
let stockSwitchSeq = 1;
const isStaleStockSwitch = (s) => s !== stockSwitchSeq;
const stockSwitchSignal = () => undefined;
const _isAbortError = () => false;
const clearTickerNotice = () => {};
const fetch = async (url) => {
  const q = decodeURIComponent(url.split("q=")[1]);
  return { ok: true, json: async () => RESP[q] };
};
eval(parts + "\nglobal.__resolve = resolveTickerSubmit;");
(async () => {
  const out = {};
  for (const q of Object.keys(RESP)) out[q] = await global.__resolve(q, 1);
  out["HDFCBANK"] = await global.__resolve("HDFCBANK", 1);
  console.log(JSON.stringify(out));
})();
"""


def test_resolver_behaviour_in_node():
    res = subprocess.run(["node", "-e", NODE_SCRIPT], cwd=str(ROOT), capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout.strip().splitlines()[-1])
    for name, sym in [("HDFC Bank", "HDFCBANK"), ("Bharti Airtel", "BHARTIARTL"), ("Reliance Industries", "RELIANCE"),
                      ("ICICI Bank", "ICICIBANK"), ("Tata Consultancy", "TCS"), ("Infosys", "INFY")]:
        assert out[name] == {"action": "load", "symbol": sym}, (name, out[name])
    for typo, sym in [("relaince", "RELIANCE"), ("airtle", "BHARTIARTL"), ("hdfcbnk", "HDFCBANK"), ("infossys", "INFY")]:
        assert out[typo]["action"] == "load" and out[typo]["symbol"] == sym, (typo, out[typo])
        assert out[typo]["correctedFrom"] == typo
    assert out["PAYTM"]["symbol"] == "PAYTM"
    assert out["500209"]["symbol"] == "500209"  # BSE codes pass through unchanged
    assert out["HDFCBANK"]["symbol"] == "HDFCBANK"  # curated short-circuit
    assert out["Tata"]["symbol"] == "Tata"  # ambiguous single word keeps previous behaviour
    assert out["XYZFAKE123"] == {"action": "unknown"}
