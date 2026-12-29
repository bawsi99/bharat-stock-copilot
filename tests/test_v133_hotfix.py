"""v13.3 hotfix: reasoning leak on live TCS answers, Tamil YoY doubling, Hindi YoY leftover, NIM page citation."""
from __future__ import annotations

import asyncio
import json

from backend.ingest import DocumentChunk, ParsedFiling
from backend.rag import (
    PRESET_MONEY_CHECKS,
    FilingIndex,
    answer_question,
    build_comparative_growth_answer,
    collapse_doubled_postpositions,
    looks_like_model_reasoning,
    repair_money_check_language,
    strip_reasoning_blocks,
)
from backend.sarvam_client import ChatResult

LEAKED = """I need to find the Q2 FY27 revenue and net profit growth. Looking at the filing excerpts, I need to identify what Q2 FY27 corresponds to in the data provided.

The filing shows "Year ended September 30" and "Three months ended September 30, 2026" and "Six months ended September 30, 2026".

For Q2 FY27 (quarter ended September 30, 2026), I need to look at the three months ended September 30, 2026.

From Page 8:

Revenue from operations for three months ended September 30, 2026: 73,188
Revenue from operations for three months ended September 30, 2025: 65,799

Now I need to compute from last year growth:

Revenue growth: (73,188 - 65,799) / 65,799 * 100 = 7,389 / 65,799 * 100 = 11.23%

Let me verify the numbers from Page 8:

Let me double-check: 73,188 - 65,799 = 7,389. 7,389 / 65,799 = 0.112305... = 11.2%

Actually let me be more precise:

Wait"""

Q_EN = "What was TCS revenue and net profit growth in Q2 FY27?"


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


class _SeqSarvam:
    is_configured = True

    def __init__(self, replies: list[str]) -> None:
        self.replies = list(replies)
        self.calls = 0

    async def chat_completion(self, messages, temperature=0.0, **kwargs):
        self.calls += 1
        reply = self.replies.pop(0) if self.replies else self.replies_last
        self.replies_last = reply
        return ChatResult(content=reply, model="sarvam-105b", usage={}, latency_ms=12.0)


def _assert_clean(answer: str) -> None:
    low = answer.lower()
    assert "i need to" not in low
    assert "let me" not in low
    assert not low.rstrip().endswith("wait")
    assert "<think>" not in low


def test_leaked_reasoning_is_detected() -> None:
    assert looks_like_model_reasoning(LEAKED)
    assert looks_like_model_reasoning("<think>hmm</think> answer")
    assert not looks_like_model_reasoning(
        "TCS revenue from operations was 73,188 crore, up 11.2% YoY from 65,799 crore [Page 8]."
    )


def test_strip_reasoning_blocks_keeps_json() -> None:
    raw = '<think>I need to find...</think>{"answer": "Revenue 73,188 [Page 8].", "cited_pages": [8]}'
    assert json.loads(strip_reasoning_blocks(raw))["answer"].startswith("Revenue")
    raw2 = 'Reasoning first</think>{"answer": "ok [Page 8]."}'
    assert strip_reasoning_blocks(raw2).startswith("{")


def test_english_tcs_reasoning_leak_falls_back_to_grounded_growth() -> None:
    fake = _SeqSarvam([LEAKED, LEAKED])
    resp = asyncio.run(answer_question(_tcs_index(), Q_EN, client=fake, language_code="en-IN"))
    _assert_clean(resp.answer)
    assert fake.calls == 2  # one stricter retry
    assert "73,188" in resp.answer and "13,934" in resp.answer
    assert "11.2% YoY" in resp.answer and "14.9% YoY" in resp.answer
    assert "[Page 8]" in resp.answer
    assert resp.abstained is False
    assert any(c.page == 8 for c in resp.citations)
    _assert_clean(resp.spoken_summary)


def test_reasoning_retry_clean_answer_is_used() -> None:
    clean = json.dumps({
        "answer": "TCS Q2 FY27 revenue from operations was ₹73,188 crore, up 11.2% YoY, and net profit was ₹13,934 crore, up 14.9% YoY [Page 8].",
        "spoken_summary": "TCS revenue up 11.2% YoY.",
        "cited_pages": [8],
        "abstained": False,
    })
    fake = _SeqSarvam([LEAKED, clean])
    resp = asyncio.run(answer_question(_tcs_index(), Q_EN, client=fake, language_code="en-IN"))
    assert resp.answer.startswith("TCS Q2 FY27 revenue")
    assert fake.calls == 2


def test_think_block_before_json_is_removed() -> None:
    payload = '<think>Let me look at Page 8. Wait</think>' + json.dumps({
        "answer": "TCS revenue from operations was ₹73,188 crore and net profit ₹13,934 crore [Page 8].",
        "spoken_summary": "ok",
        "cited_pages": [8],
        "abstained": False,
    })
    fake = _SeqSarvam([payload])
    resp = asyncio.run(answer_question(_tcs_index(), Q_EN, client=fake, language_code="en-IN"))
    _assert_clean(resp.answer)
    assert fake.calls == 1
    assert "73,188" in resp.answer


def test_hindi_reasoning_fallback_is_hindi() -> None:
    built = build_comparative_growth_answer(
        "TCS का Q2 FY27 में revenue और net profit कितना बढ़ा?",
        _tcs_index().retrieve("revenue profit", top_k=4),
        "hi-IN",
        "TCS",
    )
    assert built is not None
    text, page = built
    assert page == 8
    assert "11.2%" in text and "14.9%" in text and "[Page 8]" in text


def test_tamil_doubled_postposition_collapses() -> None:
    bad = "என்ஐஎம் 3.16% (3.3% கடந்த ஆண்டிலிருந்துஇலிருந்து குறைவு)"
    assert collapse_doubled_postpositions(bad) == "என்ஐஎம் 3.16% (3.3% கடந்த ஆண்டிலிருந்து குறைவு)"


def test_indic_margin_metric_yoy_is_localized_and_pages_cite_14() -> None:
    cases = {
        "ta-IN": ("என்.ஐ.எம். 3.16% (3.3% YoY இலிருந்து குறைவு)", "கடந்த ஆண்டின் 3.3%-இலிருந்து குறைவு", "நிகர வட்டி விளிம்பு 3.16% ஆக இருந்தது, Q2 FY26 இல் 3.3% [Page 3]."),
        "hi-IN": ("एन.आई.एम. 3.16% (3.3% YoY से नीचे)", "पिछले साल के 3.3% से नीचे", "शुद्ध ब्याज मार्जिन 3.16% था, जो Q2 FY26 में 3.3% से कम था [Page 3]."),
        "od-IN": ("ଏନ୍‌.ଆଇ.ଏମ୍‌. 3.16% (3.3% YoY ରୁ ହ୍ରାସ)", "ଗତ ବର୍ଷର 3.3% ରୁ ହ୍ରାସ", "x 3.3% [Page 3]."),
        "te-IN": ("ఎన్.ఐ.ఎం. 3.16% (3.3% YoY నుండి తగ్గింది)", "గత ఏడాది 3.3% నుండి తగ్గింది", "x 3.3% [Page 3]."),
        "kn-IN": ("ಎನ್.ಐ.ಎಂ. 3.16% (3.3% YoY ಇಂದ ಕಡಿಮೆ)", "ಕಳೆದ ವರ್ಷದ 3.3% ಗಿಂತ ಕಡಿಮೆ", "x 3.3% [Page 3]."),
        "ml-IN": ("എൻ.ഐ.എം. 3.16% (3.3% YoY ൽ നിന്ന് കുറവ്)", "കഴിഞ്ഞ വർഷത്തെ 3.3%-ൽ നിന്ന് കുറവ്", "x 3.3% [Page 3]."),
        "mr-IN": ("एन.आय.एम. 3.16% (3.3% YoY पासून कमी)", "पेक्षा कमी", "x 3.3% [Page 3]."),
        "bn-IN": ("এন.আই.এম. 3.16% (3.3% YoY থেকে কম)", "গত বছরের 3.3% থেকে কম", "x 3.3% [Page 3]."),
        "gu-IN": ("એન.આઈ.એમ. 3.16% (3.3% YoY થી નીચે)", "ગયા વર્ષના 3.3% થી નીચે", "x 3.3% [Page 3]."),
        "pa-IN": ("ਐੱਨ.ਆਈ.ਐੱਮ. 3.16% (3.3% YoY ਤੋਂ ਘੱਟ)", "ਪਿਛਲੇ ਸਾਲ ਦੇ 3.3% ਤੋਂ ਘੱਟ", "x 3.3% [Page 3]."),
    }
    for lang, (metric, expect, detail) in cases.items():
        payload = {
            "filing_id": "hdfc_bank_q2_fy27",
            "language_code": lang,
            "items": [{"key": "margins", "metric": metric, "detail": detail, "page": 3}],
            "citations": [{"page": 3, "filing_id": "hdfc_bank_q2_fy27"}],
        }
        out = repair_money_check_language(payload, lang)
        m = out["items"][0]
        assert "YoY" not in m["metric"], (lang, m["metric"])
        assert expect in m["metric"], (lang, m["metric"])
        assert "14" in m["detail"], (lang, m["detail"])
        assert any(c.get("page") == 14 for c in out["citations"])
        # idempotent
        again = repair_money_check_language(out, lang)
        assert again["items"][0]["detail"] == m["detail"]
        assert sum(1 for c in again["citations"] if c.get("page") == 14) == 1


def test_english_preset_margin_cites_page_3_and_14() -> None:
    preset = PRESET_MONEY_CHECKS["hdfc_bank_q2_fy27"]
    margins = next(i for i in preset["items"] if i["key"] == "margins")
    assert "[Page 3, Page 14]" in margins["detail"]
    out = repair_money_check_language(dict(preset), "en-IN")
    m = next(i for i in out["items"] if i["key"] == "margins")
    assert m["detail"].count("Page 14") == 1
    assert any(c.get("page") == 14 for c in out["citations"])


def test_glossary_has_no_leftover_yoy_in_indic_presets() -> None:
    from backend.rag import _SCORECARD_METRIC_GLOSSARY

    for key, table in _SCORECARD_METRIC_GLOSSARY.items():
        for lang, text in table.items():
            assert "YoY" not in text, (key, lang, text)
