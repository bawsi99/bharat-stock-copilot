"""Offline pytest suite verifying ingestion, retrieval, eval scorers, refusal guardrails, and all FastAPI routes."""

from __future__ import annotations

import io
from pathlib import Path

import pymupdf
import pytest
from fastapi.testclient import TestClient

from backend.ingest import CACHE_DIR, SAMPLE_FILINGS_DIR, parse_pdf_local
from backend.main import _INDEX_CACHE, app
from backend.rag import (
    FilingIndex,
    detect_abstention,
    extract_numbers,
    verify_numeric_grounding,
)
from evals.run_evals import score_citation_recall, score_numeric_accuracy

client = TestClient(app)


@pytest.fixture(autouse=True)
def _offline_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep unit and API integration tests strictly offline and deterministic."""
    monkeypatch.setenv("SARVAM_API_KEY", "")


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


def test_numeric_citation_grounding_and_abstention_helpers() -> None:
    nums = extract_numbers("Revenue was ₹362,268 crore (+27.8% YoY) and PAT was ₹29,550 crore [Reliance Industries, Page 1].")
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

    assert detect_abstention("This figure is not reported in the retrieved filing excerpts.") is True
    assert detect_abstention("Wipro gross revenue was ₹247.5 billion [Page 1].", False) is False
    assert detect_abstention("Not available.", True) is True


def test_ui_health_and_filings_endpoints() -> None:
    ui = client.get("/")
    assert ui.status_code == 200
    assert "Bhav" in ui.text
    assert "Bharat Stock" not in ui.text
    assert "Cited Page Inspector" in ui.text

    health = client.get("/health")
    assert health.status_code == 200
    body = health.json()
    assert body["status"] == "ok"
    assert body["filings_count"] >= 3

    filings = client.get("/api/filings")
    assert filings.status_code == 200
    items = filings.json()["filings"]
    ids = {f["filing_id"] for f in items}
    assert {"wipro_q2_fy27", "reliance_q2_fy27", "hdfc_bank_q2_fy27"}.issubset(ids)
    wipro_meta = next(f for f in items if f["filing_id"] == "wipro_q2_fy27")
    assert len(wipro_meta["kpis"]) >= 4


def test_page_text_and_png_image_endpoints() -> None:
    page_res = client.get("/api/filings/wipro_q2_fy27/page/1")
    assert page_res.status_code == 200
    page_data = page_res.json()
    assert page_data["page"] == 1
    assert page_data["num_pages"] >= 10
    assert page_data["image_url"] == "/api/filings/wipro_q2_fy27/page/1/image"
    assert len(page_data["text"]) > 50

    bad_page = client.get("/api/filings/wipro_q2_fy27/page/999")
    assert bad_page.status_code == 404

    img_res = client.get("/api/filings/wipro_q2_fy27/page/1/image")
    assert img_res.status_code == 200
    assert img_res.headers["content-type"] == "image/png"
    assert img_res.content[:8] == b"\x89PNG\r\n\x1a\n"
    assert len(img_res.content) > 5000


def test_ask_and_adversarial_refusal_offline() -> None:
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
    assert ask_data["abstained"] is False

    adv = client.post(
        "/api/ask",
        json={
            "filing_id": "wipro_q2_fy27",
            "question": "What was Infosys's Q2 FY27 revenue and operating margin?",
            "language_code": "en-IN",
        },
    )
    assert adv.status_code == 200
    adv_data = adv.json()
    assert adv_data["abstained"] is True
    assert adv_data["grounding"]["hallucination_free"] is True


def test_compare_red_flags_and_audio_brief_offline() -> None:
    cmp_res = client.post(
        "/api/compare",
        json={
            "filing_ids": ["wipro_q2_fy27", "reliance_q2_fy27"],
            "question": "Compare Q2 FY27 gross revenue and net profit.",
            "language_code": "en-IN",
        },
    )
    assert cmp_res.status_code == 200
    cmp_data = cmp_res.json()
    assert set(cmp_data["citations_by_filing"].keys()) == {"wipro_q2_fy27", "reliance_q2_fy27"}
    assert cmp_data["grounding"]["hallucination_free"] is True

    rf_res = client.post(
        "/api/red-flags",
        json={"filing_id": "hdfc_bank_q2_fy27", "language_code": "en-IN"},
    )
    assert rf_res.status_code == 200
    rf_data = rf_res.json()
    assert len(rf_data["flags"]) >= 3
    assert all(f["severity"] in {"high", "medium", "watch"} for f in rf_data["flags"])
    assert rf_data["grounding"]["hallucination_free"] is True

    brief_res = client.post(
        "/api/audio-brief",
        json={"filing_id": "reliance_q2_fy27", "language_code": "hi-IN"},
    )
    assert brief_res.status_code == 200
    brief_data = brief_res.json()
    assert brief_data["brief"]["citations"]
    assert brief_data["brief"]["grounding"]["hallucination_free"] is True


def test_upload_endpoint_and_cleanup() -> None:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Acme India Q2 FY27 Results: Gross Revenue was Rs 1,250 crore, PAT was Rs 210 crore.")
    pdf_bytes = doc.tobytes()
    doc.close()

    stem = "pytest_tmp_acme_q2_fy27"
    uploaded_pdf = SAMPLE_FILINGS_DIR / f"{stem}.pdf"
    local_cache = CACHE_DIR / f"{stem}_local.json"
    try:
        res = client.post(
            "/api/upload",
            files={"file": (f"{stem}.pdf", io.BytesIO(pdf_bytes), "application/pdf")},
        )
        assert res.status_code == 200
        body = res.json()
        assert body["filing_id"] == stem
        assert body["num_pages"] == 1
        assert body["indexed"] is True

        qa = client.post(
            "/api/ask",
            json={"filing_id": stem, "question": "What was Acme India gross revenue and PAT?"},
        )
        assert qa.status_code == 200
        assert "1,250" in qa.json()["answer"] or "1250" in qa.json()["answer"]
    finally:
        _INDEX_CACHE.pop(stem, None)
        for p in (uploaded_pdf, local_cache):
            if p.exists():
                p.unlink()
