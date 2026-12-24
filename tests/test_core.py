"""Offline pytest suite verifying ingestion, retrieval, eval scorers, and FastAPI routes."""

from __future__ import annotations

from fastapi.testclient import TestClient

from backend.ingest import SAMPLE_FILINGS_DIR, parse_pdf_local
from backend.main import app
from backend.rag import FilingIndex, extract_numbers, verify_numeric_grounding
from evals.run_evals import score_citation_recall, score_numeric_accuracy

client = TestClient(app)


def test_parse_real_nifty50_pdfs() -> None:
    for stem, min_pages in [
        ("wipro_q2_fy27", 10),
        ("reliance_q2_fy27", 30),
        ("hdfc_bank_q2_fy27", 30),
    ]:
        pdf_path = SAMPLE_FILINGS_DIR / f"{stem}.pdf"
        assert pdf_path.exists(), f"Missing sample PDF: {pdf_path}"
        parsed = parse_pdf_local(pdf_path, filing_id=stem)
        assert parsed.num_pages >= min_pages
        assert len(parsed.chunks) >= min_pages


def test_hybrid_retrieval_finds_expected_pages() -> None:
    wipro = parse_pdf_local(SAMPLE_FILINGS_DIR / "wipro_q2_fy27.pdf", filing_id="wipro_q2_fy27")
    idx = FilingIndex(wipro)
    hits = idx.retrieve("Wipro gross revenue operating margin and attrition Q2 FY27", top_k=3)
    assert hits
    assert 1 in [c.page for c, _ in hits]

    hdfc = parse_pdf_local(SAMPLE_FILINGS_DIR / "hdfc_bank_q2_fy27.pdf", filing_id="hdfc_bank_q2_fy27")
    h_idx = FilingIndex(hdfc)
    h_hits = h_idx.retrieve("HDFC Bank Net Interest Income and Profit After Tax Q2 FY27", top_k=4)
    assert 4 in [c.page for c, _ in h_hits]


def test_numeric_and_citation_scorers() -> None:
    nums = extract_numbers("Revenue was ₹362,268 crore (+27.8% YoY) and PAT was ₹29,550 crore.")
    assert 362268.0 in nums
    assert 27.8 in nums
    assert 29550.0 in nums

    acc = score_numeric_accuracy(
        "Reliance revenue hit ₹362,268 crore, up 27.8% YoY.",
        [362268, 27.8],
    )
    assert acc["score"] == 1.0
    assert acc["missing"] == []

    assert score_citation_recall([1, 2], [1]) == 1.0
    assert score_citation_recall([3], [1]) == 0.0

    ok_ground = verify_numeric_grounding("PAT was ₹195.1 billion (+4.7%).", "Profit after tax 195.1 4.7%")
    assert ok_ground["hallucination_free"] is True

    bad_ground = verify_numeric_grounding("PAT was ₹999.9 billion.", "Profit after tax 195.1 4.7%")
    assert bad_ground["hallucination_free"] is False
    assert 999.9 in bad_ground["ungrounded_numbers"]


def test_fastapi_routes_offline() -> None:
    health = client.get("/health")
    assert health.status_code == 200
    body = health.json()
    assert body["status"] == "ok"
    assert body["filings_count"] >= 3

    filings = client.get("/api/filings")
    assert filings.status_code == 200
    ids = {f["filing_id"] for f in filings.json()["filings"]}
    assert {"wipro_q2_fy27", "reliance_q2_fy27", "hdfc_bank_q2_fy27"}.issubset(ids)

    ask = client.post(
        "/api/ask",
        json={
            "filing_id": "wipro_q2_fy27",
            "question": "What was Wipro's gross revenue and operating margin in Q2 FY27?",
            "language_code": "en-IN",
        },
    )
    assert ask.status_code == 200
    ask_data = ask.json()
    assert ask_data["citations"]
    assert ask_data["grounding"]["hallucination_free"] is True

    ui = client.get("/")
    assert ui.status_code == 200
    assert "Bharat Stock Co-Pilot" in ui.text
