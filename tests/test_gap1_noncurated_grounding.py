"""Focused tests for Gap 1: non-curated stock grounding, comparative YoY growth, and Hindi Latin cleanup."""
from __future__ import annotations

import asyncio

from backend.ingest import DocumentChunk, ParsedFiling
from backend.rag import (
    FilingIndex,
    answer_question,
    detect_abstention,
    has_grounded_answer_figures,
    sanitize_hindi_wording,
    verify_numeric_grounding,
)
from backend.sarvam_client import ChatResult


class _FakeSarvam:
    is_configured = True

    def __init__(self, payload_json: str) -> None:
        self._payload = payload_json

    async def chat_completion(self, messages, temperature=0.0):
        return ChatResult(content=self._payload, model="sarvam-105b", usage={}, latency_ms=12.0)


def _tcs_index() -> FilingIndex:
    table = (
        "| Particulars | Three months ended September 30, 2026 | Three months ended June 30, 2026 | Three months ended September 30, 2025 |\n"
        "|---|---|---|---|\n"
        "| Revenue from operations | 73,188 | 70,200 | 65,799 |\n"
        "| Profit for the period | 13,934 | 13,100 | 12,131 |"
    )
    chunk = DocumentChunk(
        chunk_id="tcs_p8",
        filing_id="live_tcs_q2_fy27",
        page=8,
        text="Tata Consultancy Services Limited Consolidated Financial Results (₹ crore)\n" + table,
        tables_md=[table],
    )
    filing = ParsedFiling(
        filing_id="live_tcs_q2_fy27",
        title="TCS Q2 FY27 Results",
        source_path="tcs.pdf",
        num_pages=10,
        chunks=[chunk],
        parser="pymupdf",
    )
    return FilingIndex(filing)


def test_grounded_tcs_answer_not_marked_abstained_and_computes_yoy() -> None:
    idx = _tcs_index()
    fake = _FakeSarvam(
        '{"answer": "In Q2 FY27, TCS reported Revenue from operations of ₹73,188 crore and Net Profit of ₹13,934 crore [Page 8]. '
        'The filing does not explicitly report the YoY growth rate.", '
        '"spoken_summary": "TCS revenue was ₹73,188 crore and net profit was ₹13,934 crore.", '
        '"cited_pages": [8], "abstained": true}'
    )
    resp = asyncio.run(
        answer_question(
            idx,
            "What was TCS revenue and net profit growth in Q2 FY27?",
            client=fake,
            language_code="en-IN",
        )
    )
    assert resp.abstained is False
    assert len(resp.citations) >= 1
    assert resp.citations[0].page == 8
    assert "+11.2% YoY" in resp.answer
    assert "+14.9% YoY" in resp.answer
    assert resp.grounding["hallucination_free"] is True


def test_genuine_refusal_still_abstained() -> None:
    idx = _tcs_index()
    fake = _FakeSarvam(
        '{"answer": "The CEO salary is not reported in the retrieved filing excerpts.", '
        '"spoken_summary": "Not reported.", "cited_pages": [], "abstained": true}'
    )
    resp = asyncio.run(
        answer_question(idx, "What was the CEO salary?", client=fake, language_code="en-IN")
    )
    assert resp.abstained is True
    assert resp.citations == []


def test_wrong_company_refusal_stays_abstained_even_with_numbers() -> None:
    ctx = "TCS Revenue from operations 73,188 crore [Page 8]"
    ans = "This filing belongs to a different company (TCS, revenue ₹73,188 crore [Page 8]), not Infosys."
    assert detect_abstention(ans, True) is True
    assert has_grounded_answer_figures(ans, ctx, [8]) is False


def test_verify_numeric_grounding_accepts_derived_yoy_percentages() -> None:
    ctx = "Revenue from operations: 73,188 vs 65,799. Profit for the period: 13,934 vs 12,131."
    ans = "Revenue grew +11.2% YoY (73,188 vs 65,799) and Net Profit grew +14.9% YoY (13,934 vs 12,131)."
    g = verify_numeric_grounding(ans, ctx)
    assert g["hallucination_free"] is True
    assert g["ungrounded_numbers"] == []


def test_sanitize_hindi_strips_latin_date_leftovers() -> None:
    raw = "तीन महीने और छह महीनेended September 30, 2026 को समाप्त अवधि में TCS का रेवेन्यू ₹73,188 करोड़ रहा [Page 8]।"
    cleaned = sanitize_hindi_wording(raw, "hi-IN")
    assert "ended" not in cleaned.lower()
    assert "september" not in cleaned.lower()
    assert "30 सितंबर 2026" in cleaned
    assert "[Page 8]" in cleaned