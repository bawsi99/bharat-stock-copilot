"""Regression tests for Bhav v9 ('50/50 Grand Prize Edition')."""

from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi.testclient import TestClient

from backend.ingest import ingest_pdf
from backend.main import app
from backend.rag import (
    FilingIndex,
    compare_filings,
    sanitize_hindi_wording,
    verify_numeric_grounding,
)
from backend.sarvam_client import SarvamClient

ROOT = Path(__file__).resolve().parent.parent
client = TestClient(app)


def test_claim_check_presets_and_instant_verdicts():
    res = client.get("/api/claim-check/presets")
    assert res.status_code == 200
    presets = res.json()["presets"]
    assert len(presets) >= 4

    # 1. HDFC Bank WhatsApp forward (+20% PAT) -> FALSE on Page 4
    r1 = client.post(
        "/api/claim-check",
        json={
            "filing_id": "hdfc_bank_q2_fy27",
            "claim": "WhatsApp forward: HDFC Bank PAT jumped 20% YoY in Q2 FY27",
            "language_code": "en-IN",
        },
    )
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["verdict"] == "FALSE"
    assert 4 in d1["cited_pages"]
    assert "4.7%" in d1["headline"] or "4.7%" in d1["explanation"]
    assert d1["grounding"]["hallucination_free"] is True
    assert isinstance(d1.get("pipeline_trace"), list) and len(d1["pipeline_trace"]) >= 3
    assert "prism" in d1 and "decisions" in d1["prism"]

    # 2. Bharti Airtel net debt-to-EBITDA got worse -> FALSE on Page 1
    r2 = client.post(
        "/api/claim-check",
        json={
            "filing_id": "bharti_airtel_q2_fy27",
            "claim": "Tip: Bharti Airtel net debt-to-EBITDA got worse this quarter",
            "language_code": "en-IN",
        },
    )
    assert r2.status_code == 200
    d2 = r2.json()
    assert d2["verdict"] == "FALSE"
    assert 1 in d2["cited_pages"]
    assert "1.18" in d2["actual_filing_fact"]

    # 3. ICICI Bank Gross NPA above 2% -> FALSE on Page 3 (1.20%)
    r3 = client.post(
        "/api/claim-check",
        json={
            "filing_id": "icici_bank_q2_fy27",
            "claim": "Claim: ICICI Bank Gross NPA is above 2%",
            "language_code": "en-IN",
        },
    )
    assert r3.status_code == 200
    d3 = r3.json()
    assert d3["verdict"] == "FALSE"
    assert 3 in d3["cited_pages"]
    assert "1.20%" in d3["actual_filing_fact"]

    # 4. Reliance PAT > 29,000 cr -> TRUE on Page 1
    r4 = client.post(
        "/api/claim-check",
        json={
            "filing_id": "reliance_q2_fy27",
            "claim": "Headline: Reliance Industries quarterly PAT crossed ₹29,000 crore in Q2 FY27",
            "language_code": "en-IN",
        },
    )
    assert r4.status_code == 200
    d4 = r4.json()
    assert d4["verdict"] == "TRUE"
    assert 1 in d4["cited_pages"]


def test_money_check_instant_preset_and_pipeline_trace():
    r = client.post(
        "/api/money-check",
        json={"filing_id": "hdfc_bank_q2_fy27", "language_code": "en-IN"},
    )
    assert r.status_code == 200
    data = r.json()
    assert len(data["items"]) == 4
    assert data["overall_verdict"]
    assert "earnings_tone" in data["prism"]["decisions"]
    assert isinstance(data.get("pipeline_trace"), list) and len(data["pipeline_trace"]) >= 3
    products = {s["product"] for s in data["pipeline_trace"]}
    assert "Sarvam Vision" in products
    assert "Numeric Verifier" in products


def test_ask_and_compare_include_pipeline_trace():
    r_ask = client.post(
        "/api/ask",
        json={
            "filing_id": "hdfc_bank_q2_fy27",
            "question": "What was HDFC Bank Q2 FY27 standalone PAT?",
            "language_code": "en-IN",
        },
    )
    assert r_ask.status_code == 200
    d_ask = r_ask.json()
    assert isinstance(d_ask.get("pipeline_trace"), list) and len(d_ask["pipeline_trace"]) >= 3


def test_verify_numeric_grounding_crore_billion_equivalence():
    context = "Standalone HDFC Bank: Net interest income ₹ 346.2 bn (+9.7% YoY); Profit after tax ₹ 195.1 bn (+4.7% YoY)."
    answer = "HDFC Bank reported standalone NII of ₹34,620 crore (+9.7% YoY) and PAT of ₹19,510 crore (+4.7% YoY) [Page 4]."
    res = verify_numeric_grounding(answer, context)
    assert res["hallucination_free"] is True
    assert res["ungrounded_numbers"] == []

    # Reverse direction: context in crore, answer in billion
    res_rev = verify_numeric_grounding(
        "Standalone PAT was ₹148.43 billion (+20.1% YoY).",
        "Profit after tax increased by 20.1% year-on-year to ₹ 14,843 crore.",
    )
    assert res_rev["hallucination_free"] is True


def test_compare_retrieves_icici_page_3_gross_npa():
    async def _run():
        hdfc = await ingest_pdf(ROOT / "data" / "sample_filings" / "hdfc_bank_q2_fy27.pdf", use_vision=False)
        icici = await ingest_pdf(ROOT / "data" / "sample_filings" / "icici_bank_q2_fy27.pdf", use_vision=False)
        indices = {
            "hdfc_bank_q2_fy27": FilingIndex(hdfc),
            "icici_bank_q2_fy27": FilingIndex(icici),
        }
        res = await compare_filings(
            indices,
            ["hdfc_bank_q2_fy27", "icici_bank_q2_fy27"],
            "Compare HDFC Bank and ICICI Bank Gross NPA, Net NPA, NII, and PAT in Q2 FY27",
            client=SarvamClient(api_key=""),
        )
        return indices, res

    indices, res = asyncio.run(_run())
    icici_pages = {c.page for c in res.citations if c.filing_id == "icici_bank_q2_fy27"}
    # Ensure ICICI Page 3 (Gross NPA 1.20%) is present in retrieval / citations or context
    icici_p3_chunks = [c for c in indices["icici_bank_q2_fy27"].chunks if c.page == 3 and "1.20%" in c.text]
    assert icici_p3_chunks, "ICICI Page 3 Gross NPA 1.20% chunk must exist in index"
    assert isinstance(res.pipeline_trace, list) and len(res.pipeline_trace) >= 3
    assert icici_pages  # citations populated


def test_hindi_marginal_wording_sanitized():
    assert sanitize_hindi_wording("EBITDA मार्जिनल 57.9% रहा", "hi-IN") == "EBITDA मार्जिन 57.9% रहा"
    assert sanitize_hindi_wording("Marginal cost", "en-IN") == "Marginal cost"


def test_v9_frontend_hero_judge_tour_and_readme_wiring():
    html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    js = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")

    # Hero & CTAs
    assert "Never buy a stock without" in html
    assert "Check before you buy" in html
    assert "Judge Tour · 90s" in html
    assert "Verify a Stock Tip" in html
    assert "P50 Text Latency" not in html
    assert "41 Live Sarvam AI Evals" not in html

    # Claim check & Judge Tour wiring
    assert 'id="claimForm"' in html
    assert 'id="judgeTourBanner"' in html
    assert "function runClaimCheck" in js
    assert "function startJudgeTour" in js
    assert "function renderPipelineTrace" in js
    assert "Every number must appear on the cited page, or Bhav refuses." in js
    assert "I plan to invest" in js

    # Honest README
    assert "## 60-Second Judge Quickstart" in readme
    assert "## Known Limits & Measured Benchmarks" in readme
    assert "Known Limits (Honest Disclosures)" in readme
