"""Regression tests for Before You Buy scorecard verify-page links (Hindi/Indic + cached repair)."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

from fastapi.testclient import TestClient

from backend.main import app, demo_cache
from backend.ingest import DocumentChunk, ParsedFiling
from backend.rag import (
    FilingIndex,
    _extract_cited_pages,
    generate_money_check_scorecard,
    repair_money_check_pages,
)


def test_extract_cited_pages_english_hindi_and_indic_digits() -> None:
    assert _extract_cited_pages("शुद्ध ब्याज आय ₹34,620 करोड़ रही [Page 3].") == [3]
    assert _extract_cited_pages("शुद्ध ब्याज आय ₹34,620 करोड़ रही (पृष्ठ 3)।") == [3]
    assert _extract_cited_pages("प्रावधान और जोखिम का विवरण पेज 23 पर है।") == [23]
    assert _extract_cited_pages("विवरण [पृष्ठ ३] और [पेज २३] में दिया गया है।") == [3, 23]
    assert _extract_cited_pages("Margins held steady at 24.1% (p.23) and p. 4.") == [23, 4]
    assert _extract_cited_pages("See Page 7 and [HDFC Bank, Page 4] for PAT.") == [4, 7]
    assert _extract_cited_pages("விவரம் [பக்கம் 5] மற்றும் பேஜ் இல்லை") == [5]
    assert _extract_cited_pages("Revenue was up 5% YoY with cap 100 cr and EPS 20.") == []


def test_repair_money_check_pages_fixes_cached_page_1_clobber() -> None:
    cached_payload = {
        "filing_id": "hdfc_bank_q2_fy27",
        "company": "HDFC Bank",
        "language_code": "hi-IN",
        "overall_verdict": "मजबूत परिसंपत्ति गुणवत्ता, लेकिन मार्जिन पर नज़र रखें।",
        "cited_pages": [1],
        "items": [
            {
                "key": "growth",
                "title": "राजस्व और वृद्धि रुझान",
                "badge": "green",
                "metric": "NII ₹34,620 करोड़ (+9.7% YoY)",
                "detail": "शुद्ध ब्याज आय 9.7% बढ़ी (पृष्ठ 3)।",
                "page": 1,
            },
            {
                "key": "margins",
                "title": "मार्जिन और लाभप्रदता दिशा",
                "badge": "amber",
                "metric": "NIM 3.16%",
                "detail": "नेट इंटरेस्ट मार्जिन 3.16% पर स्थिर रहा [पेज 23]।",
                "page": 1,
            },
            {
                "key": "balance_sheet",
                "title": "बैलेंस शीट और एसेट क्वालिटी",
                "badge": "green",
                "metric": "GNPA 1.11%",
                "detail": "सकल एनपीए 1.11% पर मजबूत बना रहा [Page 4]।",
                "page": 1,
            },
            {
                "key": "watch_out",
                "title": "सबसे बड़ा जोखिम / ध्यान देने योग्य बात",
                "badge": "amber",
                "metric": "PAT +4.7% YoY",
                "detail": "स्टैंडअलोन PAT वृद्धि धीमी होकर 4.7% रही (p.19) और पृष्ठ ५ पर नोट देखें।",
                "page": 1,
            },
        ],
    }

    repaired = repair_money_check_pages(cached_payload)
    assert repaired is not None
    # Original input should not be mutated in place
    assert [it["page"] for it in cached_payload["items"]] == [1, 1, 1, 1]
    assert [it["page"] for it in repaired["items"]] == [3, 23, 4, 19]
    assert repaired["cited_pages"] == [3, 4, 19, 23]


def test_repair_money_check_pages_preserves_valid_page_without_inline_citation() -> None:
    payload = {
        "language_code": "hi-IN",
        "items": [
            {"key": "growth", "detail": "राजस्व में 10% की बढ़ोतरी।", "page": "७"},
            {"key": "margins", "detail": "ऑपरेटिंग मार्जिन 24% रहा।", "page": 6},
        ],
    }
    repaired = repair_money_check_pages(payload)
    assert repaired is not None
    assert [it["page"] for it in repaired["items"]] == [7, 6]
    assert repaired["cited_pages"] == [6, 7]


def test_generate_money_check_repairs_llm_hardcoded_page_1_in_hindi() -> None:
    chunks = [
        DocumentChunk(chunk_id="p1", filing_id="tcs_q3_fy26", page=1, text="TCS Q3 FY26 Press Release highlights.", tables_md=[]),
        DocumentChunk(chunk_id="p3", filing_id="tcs_q3_fy26", page=3, text="Revenue was ₹65,000 cr (+5.1% YoY). Operating margin 24.5%.", tables_md=[]),
        DocumentChunk(chunk_id="p4", filing_id="tcs_q3_fy26", page=4, text="Net profit PAT stood at ₹12,500 cr. Cash & investments ₹52,000 cr.", tables_md=[]),
        DocumentChunk(chunk_id="p23", filing_id="tcs_q3_fy26", page=23, text="Attrition rose to 13.0% and BFSI growth slowed in North America.", tables_md=[]),
    ]
    filing = ParsedFiling(
        filing_id="tcs_q3_fy26",
        title="TCS Q3 FY26",
        source_path="tcs_q3_fy26.pdf",
        num_pages=25,
        parser="pymupdf",
        chunks=chunks,
    )
    idx = FilingIndex(filing=filing)

    class FakeSarvamHindiPage1Bug:
        is_configured = True

        async def chat_completion(self, messages, temperature=0.0, max_tokens=1100):
            # Simulates Sarvam 105B citing real pages in Hindi detail but copying "page": 1
            payload = {
                "overall_verdict": "राजस्व वृद्धि स्थिर है, लेकिन एट्रिशन पर ध्यान दें।",
                "items": [
                    {"key": "growth", "title": "राजस्व और वृद्धि रुझान", "badge": "green", "metric": "₹65,000 करोड़ (+5.1% YoY)", "detail": "कुल राजस्व 5.1% बढ़कर ₹65,000 करोड़ रहा [Page 3]।", "page": 1},
                    {"key": "margins", "title": "मार्जिन और लाभप्रदता दिशा", "badge": "green", "metric": "24.5% ऑपरेटिंग मार्जिन", "detail": "ऑपरेटिंग मार्जिन 24.5% पर मजबूत रहा (पृष्ठ 3)।", "page": 1},
                    {"key": "balance_sheet", "title": "बैलेंस शीट और एसेट क्वालिटी", "badge": "green", "metric": "₹52,000 करोड़ नकद", "detail": "नकद और निवेश ₹52,000 करोड़ रहा [पृष्ठ 4]।", "page": 1},
                    {"key": "watch_out", "title": "सबसे बड़ा जोखिम / ध्यान देने योग्य बात", "badge": "amber", "metric": "एट्रिशन 13.0%", "detail": "एट्रिशन बढ़कर 13.0% हुआ (पेज 23)।", "page": 1},
                ],
            }
            return SimpleNamespace(content=json.dumps(payload, ensure_ascii=False), model="sarvam-105b")

    res = asyncio.run(generate_money_check_scorecard(idx, language_code="hi-IN", client=FakeSarvamHindiPage1Bug()))
    assert [it["page"] for it in res["items"]] == [3, 3, 4, 23]
    assert res["cited_pages"] == [3, 4, 23]


def test_generate_money_check_preserves_pages_across_hindi_translation() -> None:
    chunks = [
        DocumentChunk(chunk_id="p1", filing_id="hdfc_bank_q2_fy27", page=1, text="HDFC Bank Q2 FY27 Press Release.", tables_md=[]),
        DocumentChunk(chunk_id="p4", filing_id="hdfc_bank_q2_fy27", page=4, text="Net Interest Income rose 9.7% YoY to ₹34,620 cr. PAT ₹19,510 cr.", tables_md=[]),
        DocumentChunk(chunk_id="p7", filing_id="hdfc_bank_q2_fy27", page=7, text="NIM stood at 3.16%.", tables_md=[]),
        DocumentChunk(chunk_id="p12", filing_id="hdfc_bank_q2_fy27", page=12, text="GNPA was 1.11%.", tables_md=[]),
        DocumentChunk(chunk_id="p23", filing_id="hdfc_bank_q2_fy27", page=23, text="Provisions increased to ₹3,200 cr.", tables_md=[]),
    ]
    filing = ParsedFiling(
        filing_id="hdfc_bank_q2_fy27",
        title="HDFC Bank Q2 FY27",
        source_path="hdfc_bank_q2_fy27.pdf",
        num_pages=25,
        parser="pymupdf",
        chunks=chunks,
    )
    idx = FilingIndex(filing=filing)

    class FakeSarvamEnglishDrift:
        is_configured = True

        async def chat_completion(self, messages, temperature=0.0, max_tokens=1100):
            payload = {
                "overall_verdict": "Solid asset quality but watch provisions.",
                "items": [
                    {"key": "growth", "title": "Revenue / Growth Trend", "badge": "green", "metric": "NII ₹34,620 cr", "detail": "Net Interest Income grew 9.7% YoY [Page 4].", "page": 4},
                    {"key": "margins", "title": "Margin & Profitability Direction", "badge": "amber", "metric": "NIM 3.16%", "detail": "Net Interest Margin stayed at 3.16% [Page 7].", "page": 7},
                    {"key": "balance_sheet", "title": "Balance Sheet / Asset Quality", "badge": "green", "metric": "GNPA 1.11%", "detail": "Gross NPA remained healthy at 1.11% [Page 12].", "page": 12},
                    {"key": "watch_out", "title": "Biggest Red Flag / Watch-Out", "badge": "amber", "metric": "Provisions ₹3,200 cr", "detail": "Provisions rose to ₹3,200 cr [Page 23].", "page": 23},
                ],
            }
            return SimpleNamespace(content=json.dumps(payload), model="sarvam-105b")

        async def translate_text(self, text, source_language_code="en-IN", target_language_code="hi-IN", mode="formal"):
            return SimpleNamespace(translated_text=f"हिंदी अनुवाद: {text}")

    res = asyncio.run(generate_money_check_scorecard(idx, language_code="hi-IN", client=FakeSarvamEnglishDrift()))
    assert [it["page"] for it in res["items"]] == [4, 7, 12, 23]
    assert res["cited_pages"] == [4, 7, 12, 23]
    assert "[Page 4]" in res["items"][0]["detail"]
    assert "[Page 23]" in res["items"][3]["detail"]


def test_money_check_endpoint_repairs_cached_hindi_pages(monkeypatch) -> None:
    stale_cached_hi = {
        "filing_id": "hdfc_bank_q2_fy27",
        "company": "HDFC Bank",
        "language_code": "hi-IN",
        "overall_verdict": "निवेश से पहले मार्जिन और प्रावधान की जांच करें।",
        "cited_pages": [1],
        "items": [
            {"key": "growth", "title": "राजस्व और वृद्धि रुझान", "badge": "green", "metric": "NII ₹34,620 करोड़", "detail": "शुद्ध ब्याज आय 9.7% बढ़ी [पृष्ठ 3]।", "page": 1},
            {"key": "margins", "title": "मार्जिन और लाभप्रदता दिशा", "badge": "amber", "metric": "NIM 3.16%", "detail": "मार्जिन 3.16% रहा (पेज 23)।", "page": 1},
            {"key": "balance_sheet", "title": "बैलेंस शीट और एसेट क्वालिटी", "badge": "green", "metric": "GNPA 1.11%", "detail": "सकल एनपीए 1.11% पर रहा [Page 4]।", "page": 1},
            {"key": "watch_out", "title": "सबसे बड़ा जोखिम / ध्यान देने योग्य बात", "badge": "amber", "metric": "PAT +4.7%", "detail": "लाभ वृद्धि धीमी रही (p.19)।", "page": 1},
        ],
        "grounding": {"checked_count": 4, "ungrounded_numbers": [], "hallucination_free": True},
        "latency_ms": 12.0,
        "model": "sarvam-105b",
        "cached": True,
    }

    monkeypatch.setattr(demo_cache, "get", lambda ep, fid, q, lang: dict(stale_cached_hi) if ep == "money-check" and lang == "hi-IN" else None)

    client = TestClient(app)
    resp = client.post("/api/money-check", json={"filing_id": "hdfc_bank_q2_fy27", "language_code": "hi-IN"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["cached"] is True
    assert [it["page"] for it in body["items"]] == [3, 23, 4, 19]
    assert body["cited_pages"] == [3, 4, 19, 23]
