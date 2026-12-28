"""Bhav v12.6: Indic polish and honest Token Factory Embeddings trace.

Live payloads: /tmp/audit-v1251/ (tests fall back to inline copies of the live text).
"""

from __future__ import annotations

import asyncio
import copy
import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend import demo_cache as dc
from backend.ingest import DocumentChunk, ParsedFiling
from backend.main import app
from backend.rag import (
    FilingIndex,
    collapse_doubled_closing_parens,
    include_standalone_pat_amount_in_claim,
    is_romanized_hindi,
    localize_known_scorecard_metric,
    normalize_decimal_commas,
    restore_bare_period_markers,
    standalone_pat_amount,
    translate_scorecard_from_canonical,
    translation_invents_numbers,
    verify_scorecard_direction,
)
from backend.sarvam_client import SarvamClient, expand_translation_abbreviations

ROOT = Path(__file__).resolve().parent.parent
AUDIT = Path("/tmp/audit-v1251")
client = TestClient(app)


def _index(filing_id: str) -> FilingIndex:
    raw = json.loads((ROOT / "data" / "index_cache" / f"{filing_id}_vision.json").read_text(encoding="utf-8"))
    chunks = [DocumentChunk(**c) for c in raw["chunks"]]
    return FilingIndex(ParsedFiling(
        filing_id=raw["filing_id"], title=raw["title"], source_path=raw.get("source_path", ""),
        num_pages=raw["num_pages"], parser=raw.get("parser", "sarvam-vision"), chunks=chunks,
    ))


def _live(name: str) -> dict | None:
    p = AUDIT / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


HDFC_CANONICAL = {
    "filing_id": "hdfc_bank_q2_fy27",
    "company": "HDFC Bank",
    "language_code": "en-IN",
    "overall_verdict": "Steady core deposit growth and low 1.11% GNPA, but watch NIM compression (3.16%) and modest 4.7% reported PAT growth before buying.",
    "items": [
        {"key": "growth", "title": "Revenue / Growth Trend", "badge": "green", "page": 4,
         "metric": "NII ₹34,620 cr (+9.7% YoY) · PAT ₹19,510 cr (+4.7% YoY)",
         "detail": "Standalone Net Interest Income rose 9.7% YoY to ₹34,620 crore, while PAT grew 4.7% YoY to ₹19,510 crore, or +12.6% YoY excl. treasury trading gains [Page 4]."},
        {"key": "margins", "title": "Margin & Profitability Direction", "badge": "amber", "page": 3,
         "metric": "NIM 3.16% (down from 3.3% YoY)",
         "detail": "Net Interest Margin stood at 3.16% (3.32% on IEA), easing from 3.3% in Q2 FY26 as deposit costs stayed firm [Page 3]."},
        {"key": "balance_sheet", "title": "Balance Sheet / Asset Quality", "badge": "green", "page": 3,
         "metric": "Gross NPA 1.11% · Ex-Agri 0.87%",
         "detail": "Asset quality remains resilient with Gross NPA at 1.11% (0.87% ex-agri) and average deposits growing 16.8% YoY to ₹ 31,66,400 crore [Page 3]."},
        {"key": "watch_out", "title": "Biggest Red Flag / Watch-Out", "badge": "amber", "page": 4,
         "metric": "NIM drift & 4.7% headline PAT pace",
         "detail": "Reported PAT grew only 4.7% YoY vs 12.6% ex-treasury gains, and NIM has drifted down to 3.16% — check whether margin stabilizes next quarter [Page 4]."},
    ],
}


# --- 1. "excl." split and doubled "))" ---------------------------------------------

@pytest.mark.parametrize("src,want", [
    ("or +12.6% YoY excl. treasury trading gains", "or +12.6% YoY excluding treasury trading gains"),
    ("(4.28% excl. tax-refund interest)", "(4.28% excluding tax-refund interest)"),
    ("Net Debt excl. leases", "Net Debt excluding leases"),
    ("PAT incl. associates & JVs", "PAT including associates & JVs"),
    ("Excl. Treasury Trading gains", "Excluding Treasury Trading gains"),
    ("EXCL. treasury", "EXCLUDING treasury"),
    ("excluding treasury", "excluding treasury"),
    ("ex-agri 0.87%", "ex-agri 0.87%"),
])
def test_abbreviations_expand_before_translation(src: str, want: str) -> None:
    assert expand_translation_abbreviations(src) == want


def test_translate_text_sends_expanded_abbreviations_to_mayura(monkeypatch: pytest.MonkeyPatch) -> None:
    sarvam = SarvamClient(api_key="test-key")
    sent: dict[str, str] = {}

    class _Http:
        async def post(self, url: str, **kwargs):
            sent["input"] = kwargs["json"]["input"]
            return SimpleNamespace(
                raise_for_status=lambda: None,
                json=lambda: {"translated_text": "ठीक", "source_language_code": "en-IN"},
            )

    monkeypatch.setattr(sarvam, "_get_http_client", lambda: _Http())
    asyncio.run(sarvam.translate_text(
        "PAT grew 4.7% YoY, or +12.6% YoY excl. treasury trading gains",
        source_language_code="en-IN", target_language_code="hi-IN",
    ))
    assert "excl." not in sent["input"]
    assert "excluding treasury trading gains" in sent["input"]


def test_canonical_hdfc_preset_uses_excluding() -> None:
    from backend.rag import PRESET_MONEY_CHECKS
    detail = PRESET_MONEY_CHECKS["hdfc_bank_q2_fy27"]["items"][0]["detail"]
    assert "excl." not in detail
    # P0.2: plain-English "excluding one-time treasury trading gains".
    assert "excluding one-time treasury trading gains" in detail


class _RecordingTranslator:
    is_configured = True

    def __init__(self, prefix: str = "अनुवाद: ") -> None:
        self.seen: list[str] = []
        self.prefix = prefix

    async def translate_text(self, text, *, source_language_code="en-IN", target_language_code="hi-IN", model=None, mode="formal"):
        self.seen.append(text)
        return SimpleNamespace(translated_text=self.prefix + text)


def test_scorecard_translation_never_sends_excl_abbreviation() -> None:
    tr = _RecordingTranslator()
    asyncio.run(translate_scorecard_from_canonical(copy.deepcopy(HDFC_CANONICAL), "hi-IN", tr))
    assert tr.seen
    assert not any("excl." in t for t in tr.seen)
    # P0.2: plain-English "excluding one-time treasury trading gains".
    assert any("excluding one-time treasury trading gains" in t for t in tr.seen)


@pytest.mark.parametrize("src,want", [
    ("एन.आई.आई. ₹34,620 करोड़ (+9.7% YoY)) · पी.ए.टी. ₹19,510 करोड़ (+4.7% YoY))",
     "एन.आई.आई. ₹34,620 करोड़ (+9.7% YoY) · पी.ए.टी. ₹19,510 करोड़ (+4.7% YoY)"),
    ("ଏନ୍‌.ଆଇ.ଆଇ. ₹34,620 କୋଟି (+9.7% YoY)) · ପି.ଏ.ଟି. ₹19,510 କୋଟି (+4.7% YoY))",
     "ଏନ୍‌.ଆଇ.ଆଇ. ₹34,620 କୋଟି (+9.7% YoY) · ପି.ଏ.ଟି. ₹19,510 କୋଟି (+4.7% YoY)"),
    ("(a (b))", "(a (b))"),
    ("(₹19,500 करोड़ (195.1))", "(₹19,500 करोड़ (195.1))"),
])
def test_doubled_closing_parens_collapse_only_when_unmatched(src: str, want: str) -> None:
    assert collapse_doubled_closing_parens(src) == want


def test_live_hindi_scorecard_doubled_parens_are_cleaned() -> None:
    live = _live("mc_hdfc_hi-IN.json")
    payload = copy.deepcopy(live) if live else {
        "language_code": "hi-IN",
        "items": [{"key": "growth", "metric": "एन.आई.आई. ₹34,620 करोड़ (+9.7% YoY)) · पी.ए.टी. ₹19,510 करोड़ (+4.7% YoY))",
                   "detail": "x [Page 4]"}],
    }
    out = verify_scorecard_direction(payload)
    blob = json.dumps(out["items"], ensure_ascii=False)
    assert "))" not in blob
    assert "(+9.7% YoY)" in blob and "(+4.7% YoY)" in blob


# --- 2. Devanagari Hindi red flags ---------------------------------------------------

ROMAN_MARKERS = ("mein", "girawat", "badhkar", "ke muqable", "ho gaye", "hai", "ka ")


def test_cached_hindi_red_flags_are_devanagari_with_same_numbers() -> None:
    res = client.post("/api/red-flags", json={"filing_id": "hdfc_bank_q2_fy27", "language_code": "hi-IN"})
    assert res.status_code == 200
    body = res.json()
    assert len(body["flags"]) == 4
    blob = " ".join(f"{f['title']} {f['metric']} {f['detail']}" for f in body["flags"]) + " " + body["spoken_summary"]
    assert not is_romanized_hindi(blob)
    low = blob.lower()
    for marker in ROMAN_MARKERS:
        assert marker not in low, marker
    for num in ("-3.6%", "3.6%", "+16.8%", "16.8%", "30.6", "35.7", "+4.3%", "4.3%", "181.9", "189.7", "3.16%", "3.32%"):
        assert num in blob, num
    assert [f["page"] for f in body["flags"]] == [4, 4, 4, 3]
    assert "[Page 42]" not in blob and "[Page 3]" in blob
    assert "sep'20" not in low and "proforma" not in low
    assert all(f["severity"] != "high" for f in body["flags"])


def test_hindi_red_flag_prompt_requires_devanagari() -> None:
    captured: list[list[dict[str, str]]] = []

    class _Stub:
        is_configured = True

        async def chat_completion(self, messages, **kwargs):
            captured.append(messages)
            return SimpleNamespace(content=json.dumps({
                "flags": [{"title": "प्रावधानों में तेज QoQ उछाल", "severity": "high", "metric": "प्रावधान +16.8% QoQ",
                           "detail": "प्रावधान 16.8% बढ़कर ₹ 35.7 bn हो गए [Page 4].", "page": 4}],
                "spoken_summary": "प्रावधान बढ़े हैं।",
            }, ensure_ascii=False), model="sarvam-105b")

    from backend.rag import scan_red_flags
    asyncio.run(scan_red_flags(_index("hdfc_bank_q2_fy27"), language_code="hi-IN", client=_Stub()))
    system = captured[0][0]["content"]
    assert "Devanagari" in system
    assert "Hinglish" in system


def test_romanized_hindi_red_flags_trigger_devanagari_retry() -> None:
    calls: list[int] = []

    class _Stub:
        is_configured = True

        async def chat_completion(self, messages, **kwargs):
            calls.append(1)
            if len(calls) == 1:
                flags = [{"title": "Provisions mein sharp QoQ uchhal", "severity": "high", "metric": "Provisions +16.8% QoQ",
                          "detail": "Provisions Q1 FY27 ke ₹ 30.6 bn se Q2 FY27 mein 16.8% badhkar ₹ 35.7 bn ho gaye hain [Page 4].", "page": 4}]
                summary = "HDFC Bank ke filing mein provisions badhe hain."
            else:
                flags = [{"title": "प्रावधानों में तेज QoQ उछाल", "severity": "high", "metric": "प्रावधान +16.8% QoQ",
                          "detail": "प्रावधान Q1 FY27 के ₹ 30.6 bn से Q2 FY27 में 16.8% बढ़कर ₹ 35.7 bn हो गए हैं [Page 4].", "page": 4}]
                summary = "HDFC Bank की फाइलिंग में प्रावधान बढ़े हैं।"
            return SimpleNamespace(content=json.dumps({"flags": flags, "spoken_summary": summary}, ensure_ascii=False), model="sarvam-105b")

    from backend.rag import scan_red_flags
    res = asyncio.run(scan_red_flags(_index("hdfc_bank_q2_fy27"), language_code="hi-IN", client=_Stub()))
    assert len(calls) == 2
    assert "प्रावधानों" in res.flags[0].title


# --- 3. Odia HDFC margin metric English fallback ------------------------------------

def test_decimal_comma_normalization_keeps_thousands_separators() -> None:
    src = "Gross NPA 1.11% · Ex-Agri 0.87%"
    assert normalize_decimal_commas(src, "ମୋଟ ଏନପିଏ 1,11% · କୃଷି ବାହାର 0,87% ₹1,00,000 ₹19,510") == \
        "ମୋଟ ଏନପିଏ 1.11% · କୃଷି ବାହାର 0.87% ₹1,00,000 ₹19,510"
    assert normalize_decimal_commas("deposits ₹ 31,66,400 crore", "₹ 31,66,400") == "₹ 31,66,400"


def test_bare_marker_restored_to_yoy() -> None:
    src = "NIM 3.16% (down from 3.3% YoY)"
    out = restore_bare_period_markers(src, "ଏନ୍ 3.16% (3.3% 9901 ରୁ ହ୍ରାସ)")
    assert "9901" not in out and "YoY" in out
    # A real 9901 printed in the source is never rewritten.
    assert restore_bare_period_markers("value 9901 YoY", "9901 YoY") == "9901 YoY"


class _OdiaCommaTranslator:
    is_configured = True

    async def translate_text(self, text, *, source_language_code="en-IN", target_language_code="od-IN", model=None, mode="formal"):
        odia = {
            "NIM 3.16% (down from 3.3% YoY)": "ଏନ୍‌.ଆଇ.ଏମ୍‌ 3,16% (3,3% 9901 ରୁ ହ୍ରାସ)",
            "Gross NPA 1.11% · Ex-Agri 0.87%": "ମୋଟ ଏନ୍‌.ପି.ଏ. 1,11% · କୃଷି-ବାହାର 0,87%",
        }
        if text in odia:
            return SimpleNamespace(translated_text=odia[text])
        return SimpleNamespace(translated_text="ଓଡ଼ିଆ ଅନୁବାଦ " + text)


def test_odia_decimal_comma_and_bare_marker_no_longer_fall_back_to_english() -> None:
    out = asyncio.run(translate_scorecard_from_canonical(copy.deepcopy(HDFC_CANONICAL), "od-IN", _OdiaCommaTranslator()))
    margins = out["items"][1]["metric"]
    balance = out["items"][2]["metric"]
    assert margins != "NIM 3.16% (down from 3.3% YoY)"
    assert "3.16%" in margins and "3.3%" in margins and "YoY" in margins and "9901" not in margins
    assert balance != "Gross NPA 1.11% · Ex-Agri 0.87%"
    assert "1.11%" in balance and "0.87%" in balance
    assert out.get("translation_number_mismatch", 0) == 0


class _EnglishEchoTranslator:
    is_configured = True

    async def translate_text(self, text, *, source_language_code="en-IN", target_language_code="od-IN", model=None, mode="formal"):
        return SimpleNamespace(translated_text=text)


def test_odia_metric_left_in_english_gets_native_label() -> None:
    live = _live("mc_hdfc_od-IN.json")
    if live:
        assert live["items"][1]["metric"] == "NIM 3.16% (down from 3.3% YoY)"
    out = asyncio.run(translate_scorecard_from_canonical(copy.deepcopy(HDFC_CANONICAL), "od-IN", _EnglishEchoTranslator()))
    assert out["items"][1]["metric"] == localize_known_scorecard_metric("NIM 3.16% (down from 3.3% YoY)", "od-IN")
    assert out["items"][2]["metric"] == localize_known_scorecard_metric("Gross NPA 1.11% · Ex-Agri 0.87%", "od-IN")
    assert re.search(r"[\u0b00-\u0b7f]", out["items"][1]["metric"])
    cleaned = verify_scorecard_direction({"language_code": "od-IN", "items": [
        {"key": "margins", "metric": "NIM 3.16% (down from 3.3% YoY)", "detail": "x"},
    ]})
    assert cleaned["items"][0]["metric"] != "NIM 3.16% (down from 3.3% YoY)"


class _InventingOdiaTranslator:
    is_configured = True

    async def translate_text(self, text, *, source_language_code="en-IN", target_language_code="od-IN", model=None, mode="formal"):
        if text.startswith("NIM 3.16%"):
            return SimpleNamespace(translated_text="ଏନ୍‌.ଆଇ.ଏମ୍‌ 3.16% (3.3% YoY ରୁ ହ୍ରାସ) ₹1,00,000")
        return SimpleNamespace(translated_text="ଓଡ଼ିଆ ଅନୁବାଦ " + text)


def test_invented_number_guard_still_rejects_invented_odia_amount() -> None:
    assert translation_invents_numbers("NIM 3.16% (down from 3.3% YoY)", "ଏନ୍‌.ଆଇ.ଏମ୍‌ 3.16% (3.3% YoY ରୁ ହ୍ରାସ) ₹1,00,000")
    out = asyncio.run(translate_scorecard_from_canonical(copy.deepcopy(HDFC_CANONICAL), "od-IN", _InventingOdiaTranslator()))
    assert "1,00,000" not in json.dumps(out, ensure_ascii=False)
    assert out.get("translation_number_mismatch", 0) >= 1
    # The rejected field is replaced by the verified glossary label, never by the invented amount.
    assert "3.16%" in out["items"][1]["metric"]


# --- 4. Hindi Check a Tip includes standalone PAT amount -----------------------------

HI_CLAIM = "WhatsApp forward: HDFC Bank PAT jumped 20% YoY in Q2 FY27"


def _claim_fields(name: str, fallback: dict) -> dict:
    live = _live(name)
    src = live or fallback
    return {k: copy.deepcopy(src[k]) for k in ("headline", "explanation", "actual_filing_fact", "cited_pages")}


def test_standalone_pat_amount_reads_hdfc_page_4() -> None:
    assert standalone_pat_amount(_index("hdfc_bank_q2_fy27")) == (195.1, 4, "bn")
    assert standalone_pat_amount(_index("icici_bank_q2_fy27")) is None


def test_hindi_claim_check_adds_standalone_pat_amount() -> None:
    fields = _claim_fields("claim_hdfc_hi-IN.json", {
        "headline": "WhatsApp forward का दावा है कि HDFC Bank का PAT Q2 FY27 में 20% YoY बढ़ा, जो कि गलत है।",
        "explanation": "स्टैंडअलोन Profit after tax (PAT) का YoY ग्रोथ केवल 4.7% है, 20% नहीं।",
        "actual_filing_fact": "स्टैंडअलोन Income statement (P&L) के अनुसार, Profit after tax (YoY) 4.7% है [Page 4]।",
        "cited_pages": [4],
    })
    out = include_standalone_pat_amount_in_claim(
        fields, HI_CLAIM, (4.7, 4), standalone_pat_amount(_index("hdfc_bank_q2_fy27")), "hi-IN", "HDFC Bank",
    )
    assert out["_amount_added"] is True
    assert "₹ 19,510 करोड़" in out["actual_filing_fact"]
    assert "4.7%" in out["actual_filing_fact"]
    assert "[Page 4]" in out["actual_filing_fact"]


def test_tamil_claim_check_already_has_amount_and_is_unchanged() -> None:
    fields = _claim_fields("claim_hdfc_ta-IN.json", {
        "headline": "HDFC Bank PAT 20% YoY உயர்வு Q2 FY27",
        "explanation": "தனித்தனி PAT YoY வளர்ச்சி 4.7% மட்டுமே உள்ளது.",
        "actual_filing_fact": "தனித்தனி Profit after tax YoY வளர்ச்சி 4.7% [Page 4]. தனித்தனி Profit after tax ₹ 19,510 கோடி [Page 3].",
        "cited_pages": [3, 4],
    })
    before = copy.deepcopy(fields)
    out = include_standalone_pat_amount_in_claim(
        fields, HI_CLAIM, (4.7, 4), standalone_pat_amount(_index("hdfc_bank_q2_fy27")), "ta-IN", "HDFC Bank",
    )
    assert out["_amount_added"] is False
    assert out["actual_filing_fact"] == before["actual_filing_fact"]


@pytest.mark.parametrize("claim", [
    "HDFC Bank PBT jumped 20% YoY",
    "HDFC Securities PAT jumped 20% YoY",
    "HDFC Bank NIM fell 20%",
])
def test_pat_amount_not_added_for_non_parent_pat_claims(claim: str) -> None:
    fields = {
        "headline": "x",
        "explanation": "PAT 4.7% YoY",
        "actual_filing_fact": "Profit after tax 4.7% [Page 4]",
        "cited_pages": [4],
    }
    out = include_standalone_pat_amount_in_claim(
        fields, claim, (4.7, 4), (195.1, 4, "bn"), "hi-IN", "HDFC Bank",
    )
    assert out["_amount_added"] is False


def test_pat_amount_not_added_when_yoy_absent() -> None:
    fields = {"headline": "x", "explanation": "लाभ बढ़ा", "actual_filing_fact": "PAT [Page 4]", "cited_pages": [4]}
    out = include_standalone_pat_amount_in_claim(fields, HI_CLAIM, (4.7, 4), (195.1, 4, "bn"), "hi-IN", "HDFC Bank")
    assert out["_amount_added"] is False


# --- 5. Tamil Compare HDFC GNPA page -------------------------------------------------

def test_hdfc_gnpa_1_11_is_printed_on_page_2_and_page_3() -> None:
    idx = _index("hdfc_bank_q2_fy27")
    pages = {}
    for ch in idx.chunks:
        pages.setdefault(ch.page, "")
        pages[ch.page] += "\n" + (ch.text or "") + "\n" + "\n".join(ch.tables_md or [])
    assert "GNPA ratio at 1.11%" in pages[2]
    assert "Gross NPA at 1.11%" in pages[3]


# --- 6. Honest Token Factory Embeddings trace ----------------------------------------

def _emb_index() -> FilingIndex:
    return FilingIndex(ParsedFiling(
        filing_id="test_emb", title="Test Filing", source_path="test.pdf", num_pages=2, parser="sarvam-vision",
        chunks=[
            DocumentChunk(filing_id="test_emb", chunk_id="p1", page=1, text="General corporate boilerplate and address.", tables_md=[]),
            DocumentChunk(filing_id="test_emb", chunk_id="p2", page=2, text="Asset quality improved with GNPA at 1.24%.", tables_md=[]),
        ],
    ))


def test_embeddings_status_true_only_when_dense_rerank_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    idx = _emb_index()
    sarvam = SarvamClient(api_key="test-key")

    class _EmbHttp:
        async def post(self, url: str, **kwargs):
            inputs = kwargs["json"]["input"]
            data = [{"index": i, "embedding": [0.0, 1.0]} for i in range(len(inputs))]
            return SimpleNamespace(raise_for_status=lambda: None, json=lambda: {"data": data})

    monkeypatch.setattr(sarvam, "_get_http_client", lambda: _EmbHttp())
    status: dict = {}
    asyncio.run(idx.retrieve_semantic("gnpa", top_k=2, client=sarvam, status=status))
    assert status["embeddings_used"] is True

    class _FailHttp:
        async def post(self, url: str, **kwargs):
            raise RuntimeError("offline")

    monkeypatch.setattr(sarvam, "_get_http_client", lambda: _FailHttp())
    status2: dict = {}
    asyncio.run(FilingIndex(idx.filing).retrieve_semantic("gnpa", top_k=2, client=sarvam, status=status2))
    assert status2["embeddings_used"] is False

    status3: dict = {}
    asyncio.run(idx.retrieve_semantic("gnpa", top_k=2, client=SarvamClient(api_key=""), status=status3))
    assert status3["embeddings_used"] is False


def test_ask_trace_lists_embeddings_only_when_they_ran(monkeypatch: pytest.MonkeyPatch) -> None:
    from backend.rag import answer_question

    idx = _index("hdfc_bank_q2_fy27")

    async def fake_semantic(self, query, top_k=4, client=None, status=None):
        if status is not None:
            status["embeddings_used"] = True
            status["embedded_chunks"] = 3
        return self.retrieve(query, top_k=top_k)

    async def fake_lexical(self, query, top_k=4, client=None, status=None):
        if status is not None:
            status["embeddings_used"] = False
        return self.retrieve(query, top_k=top_k)

    class _Chat:
        is_configured = True

        async def embed_documents(self, documents, **kwargs):
            return SimpleNamespace(embeddings=[])

        async def chat_completion(self, messages, **kwargs):
            return SimpleNamespace(content=json.dumps({
                "answer": "Standalone PAT was ₹19,510 crore [Page 4].",
                "spoken_summary": "PAT ₹19,510 crore.",
                "cited_pages": [4],
                "abstained": False,
            }), model="sarvam-105b")

    monkeypatch.setattr(FilingIndex, "retrieve_semantic", fake_semantic)
    res = asyncio.run(answer_question(idx, "What was HDFC Bank standalone PAT?", language_code="en-IN", client=_Chat()))
    products = [s["product"] for s in res.pipeline_trace]
    assert "Token Factory Embeddings" in products
    assert products.index("Token Factory Embeddings") == 1

    monkeypatch.setattr(FilingIndex, "retrieve_semantic", fake_lexical)
    res2 = asyncio.run(answer_question(idx, "What was HDFC Bank standalone PAT?", language_code="en-IN", client=_Chat()))
    assert "Token Factory Embeddings" not in [s["product"] for s in res2.pipeline_trace]


def test_compare_trace_does_not_claim_embeddings() -> None:
    res = client.post("/api/compare", json={
        "filing_ids": ["hdfc_bank_q2_fy27", "icici_bank_q2_fy27"],
        "question": "Compare HDFC Bank and ICICI Bank Gross NPA and NII in Q2 FY27",
        "language_code": "en-IN",
    })
    assert res.status_code == 200
    assert "Token Factory Embeddings" not in [s.get("product") for s in res.json().get("pipeline_trace") or []]


# --- 7. Version ------------------------------------------------------------------------

def test_cache_and_benchmarks_version_v126() -> None:
    assert dc.make_key("money-check", "hdfc_bank_q2_fy27", "", "od-IN").endswith("v12 7")
    assert dc.make_key("claim-check", "hdfc_bank_q2_fy27", "pat", "hi-IN").endswith("v12 7")
    assert client.get("/api/benchmarks").json()["version"] == "v12.6"
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "New in v12.6" in readme


# --- 8. v12.6 review fixes -----------------------------------------------------------

_SWAP_SRC = "Reported PAT grew 4.7% YoY in Q2 FY27 [Page 4]."


def test_bare_marker_numbering_matches_protect_fiscal_tokens_order() -> None:
    from backend.sarvam_client import _protect_fiscal_tokens

    protected, replacements = _protect_fiscal_tokens(_SWAP_SRC)
    assert [term for _, term in replacements] == ["Q2 FY27", "YoY"]
    assert [tok.strip("[]") for tok, _ in replacements] == ["9901", "9902"]
    # Both brackets dropped: 9901 is the fiscal tag, 9902 is YoY (never swapped).
    out = restore_bare_period_markers(_SWAP_SRC, "Reported PAT grew 4.7% 9902 in 9901 [Page 4].")
    assert out == "Reported PAT grew 4.7% YoY in Q2 FY27 [Page 4]."
    # Only the fiscal marker lost its brackets; YoY survived as text.
    out = restore_bare_period_markers(_SWAP_SRC, "Reported PAT grew 4.7% YoY in 9901 [Page 4].")
    assert out == "Reported PAT grew 4.7% YoY in Q2 FY27 [Page 4]."
    # Only the YoY marker lost its brackets.
    out = restore_bare_period_markers(_SWAP_SRC, "Reported PAT grew 4.7% 9902 in Q2 FY27 [Page 4].")
    assert out == "Reported PAT grew 4.7% YoY in Q2 FY27 [Page 4]."


def test_bare_marker_followed_by_decimal_point_is_kept() -> None:
    src = "NIM 3.16% (down from 3.3% YoY)"
    assert restore_bare_period_markers(src, "value 9901.5 YoY") == "value 9901.5 YoY"
    # A sentence-ending period is not a decimal point, so the marker is still restored.
    assert restore_bare_period_markers(src, "down from 3.3% 9901.") == "down from 3.3% YoY."


@pytest.mark.parametrize("src", ["branches 9,901 YoY", "branches 9901 YoY"])
def test_bare_marker_kept_when_source_has_literal_number(src: str) -> None:
    assert restore_bare_period_markers(src, "शाखाएँ 9901 YoY") == "शाखाएँ 9901 YoY"


@pytest.mark.parametrize("claim", [
    "HDFC Bank consolidated PAT jumped 20% YoY",
    "HDFC Bank PAT jumped 20% QoQ",
    "HDFC Bank PAT grew 20% sequentially",
    "HDFC Life PAT jumped 20% YoY",
    "HDFC Ergo PAT jumped 20% YoY",
])
def test_pat_amount_not_added_for_consolidated_qoq_or_insurance_claims(claim: str) -> None:
    fields = {
        "headline": "x",
        "explanation": "PAT 4.7% YoY",
        "actual_filing_fact": "Profit after tax 4.7% [Page 4]",
        "cited_pages": [4],
    }
    out = include_standalone_pat_amount_in_claim(
        fields, claim, (4.7, 4), (195.1, 4, "bn"), "hi-IN", "HDFC Bank",
    )
    assert out["_amount_added"] is False
    assert "19,510" not in out["actual_filing_fact"]


def test_pat_amount_still_added_for_parent_yoy_claim() -> None:
    fields = {
        "headline": "x",
        "explanation": "PAT 4.7% YoY",
        "actual_filing_fact": "Profit after tax 4.7% [Page 4]",
        "cited_pages": [4],
    }
    out = include_standalone_pat_amount_in_claim(
        fields, HI_CLAIM, (4.7, 4), (195.1, 4, "bn"), "hi-IN", "HDFC Bank",
    )
    assert out["_amount_added"] is True
