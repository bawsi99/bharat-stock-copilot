"""Tests for Odia (od-IN) and the 5 newly integrated Sarvam AI products:
Mayura Translate, Dictate, Token Factory Embeddings, Sarvam Prism, and Content Studio Dubbing.
"""

from __future__ import annotations

import asyncio
import base64
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import backend.main as main_mod
from backend.ingest import DocumentChunk, ParsedFiling
from backend.main import app
from backend.rag import FilingIndex, STRICT_NATIVE_SCRIPT_RANGES, has_expected_script, score_filing_prism
from backend.sarvam_client import DUBBING_LANGUAGE_NAMES, SUPPORTED_LANGUAGES, SarvamClient

client = TestClient(app)
ROOT = Path(__file__).resolve().parents[1]


class _FakeResp:
    def __init__(self, payload: dict, status_code: int = 200) -> None:
        self._payload = payload
        self.status_code = status_code

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return self._payload


class _MockHttp:
    def __init__(self, routes: dict[str, dict]) -> None:
        self.routes = routes
        self.calls: list[dict] = []

    async def post(self, url: str, **kwargs):
        self.calls.append({"method": "POST", "url": url, **kwargs})
        for suffix, payload in self.routes.items():
            if url.endswith(suffix):
                return _FakeResp(payload)
        raise AssertionError(f"Unexpected POST url: {url}")

    async def get(self, url: str, **kwargs):
        self.calls.append({"method": "GET", "url": url, **kwargs})
        for suffix, payload in self.routes.items():
            if url.endswith(suffix):
                return _FakeResp(payload)
        raise AssertionError(f"Unexpected GET url: {url}")

    async def put(self, url: str, **kwargs):
        self.calls.append({"method": "PUT", "url": url, **kwargs})
        return _FakeResp({"ok": True})


def test_odia_language_support_and_script_guard() -> None:
    assert "od-IN" in SUPPORTED_LANGUAGES
    assert SUPPORTED_LANGUAGES["od-IN"]["label"] == "Odia"
    assert "od-IN" in STRICT_NATIVE_SCRIPT_RANGES
    assert DUBBING_LANGUAGE_NAMES["od-IN"] == "Odia"
    assert has_expected_script("ରିଲାଏନ୍ସ ଇଣ୍ଡଷ୍ଟ୍ରିଜ୍ Q2 FY27 ରାଜସ୍ୱ ବୃଦ୍ଧି ପାଇଛି।", "od-IN") is True
    assert has_expected_script("Reliance Industries revenue grew strongly.", "od-IN") is False
    html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    assert '<option value="od-IN">Odia (od-IN)</option>' in html


def test_mayura_translate_client_and_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    sarvam = SarvamClient(api_key="test-key")
    http = _MockHttp({
        "/translate": {
            "translated_text": "ରିଲାଏନ୍ସ Q2 FY27 ରାଜସ୍ୱ",
            "source_language_code": "en-IN",
        }
    })
    monkeypatch.setattr(sarvam, "_get_http_client", lambda: http)
    monkeypatch.setattr(main_mod, "_get_sarvam_client", lambda: sarvam)

    res = client.post(
        "/api/translate",
        json={"text": "Reliance Q2 FY27 revenue", "source_language_code": "en-IN", "target_language_code": "od-IN"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["translated_text"] == "ରିଲାଏନ୍ସ Q2 FY27 ରାଜସ୍ୱ"
    assert body["target_language_code"] == "od-IN"
    assert body["model"] == "mayura:v1"
    assert http.calls[0]["url"].endswith("/translate")


def test_dictate_client_and_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    sarvam = SarvamClient(api_key="test-key")
    http = _MockHttp({
        "/v2/dictate": {
            "text": "HDFC Bank Q2 FY27 PAT grew 11%.",
            "transcript": "HDFC Bank Q2 FY2 7 PAT grew 11%",
            "language_code": "en-IN",
            "model": "dictate-v1-2026-11-11",
            "corrections": [{"heard": "FY2 7", "wrote": "FY27", "source": "vocabulary"}],
            "degraded": None,
        }
    })
    monkeypatch.setattr(sarvam, "_get_http_client", lambda: http)
    monkeypatch.setattr(main_mod, "_get_sarvam_client", lambda: sarvam)

    wav_header = b"RIFF\x24\x00\x00\x00WAVEfmt " + b"\x00" * 36
    res = client.post(
        "/api/dictate",
        files={"audio": ("clip.wav", wav_header, "audio/wav")},
        data={"language_code": "en-IN", "mode": "codemix"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["text"] == "HDFC Bank Q2 FY27 PAT grew 11%."
    assert body["corrections"][0]["wrote"] == "FY27"
    assert http.calls[0]["url"].endswith("/v2/dictate")


def test_token_factory_embeddings_semantic_retrieval(monkeypatch: pytest.MonkeyPatch) -> None:
    filing = ParsedFiling(
        filing_id="test_emb",
        title="Test Filing",
        source_path="test.pdf",
                parser="test",
        num_pages=2,
        chunks=[
            DocumentChunk(filing_id="test_emb", chunk_id="p1", page=1, text="General corporate boilerplate and address.", tables_md=[]),
            DocumentChunk(filing_id="test_emb", chunk_id="p2", page=2, text="Asset quality improved with GNPA at 1.24%.", tables_md=[]),
        ],
    )
    idx = FilingIndex(filing)
    sarvam = SarvamClient(api_key="test-key")
    # Return orthogonal unit vectors where query aligns strongly with p2
    call_count = {"n": 0}

    class _EmbHttp:
        async def post(self, url: str, **kwargs):
            assert url.endswith("/v2/embeddings")
            call_count["n"] += 1
            inputs = kwargs["json"]["input"]
            if len(inputs) == 2:
                return _FakeResp({"data": [{"index": 0, "embedding": [1.0, 0.0]}, {"index": 1, "embedding": [0.0, 1.0]}]})
            return _FakeResp({"data": [{"index": 0, "embedding": [0.0, 1.0]}]})

    monkeypatch.setattr(sarvam, "_get_http_client", lambda: _EmbHttp())
    ranked = asyncio.run(idx.retrieve_semantic("non performing loans ratio", top_k=2, client=sarvam))
    assert ranked[0][0].chunk_id == "p2"
    # Second query reuses cached chunk embeddings (only 1 extra call for query)
    asyncio.run(idx.retrieve_semantic("credit stress", top_k=2, client=sarvam))
    assert call_count["n"] == 3


def test_sarvam_prism_triage_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    sarvam = SarvamClient(api_key="test-key")
    http = _MockHttp({
        "/v2/systemone": {
            "model": "sarvam-prism",
            "answers": {
                "earnings_tone": {"type": "choice", "choice": "bullish", "confidence": 0.92},
                "risk_severity": {"type": "score", "score": 0.6, "confidence": 0.8},
                "pre_buy_caution": {"type": "noul", "noul": 0.18},
                "primary_focus": {"type": "choice", "choice": "growth_momentum", "confidence": 0.85},
            },
            "usage": {"input_tokens": 120, "output_tokens": 0},
        }
    })
    monkeypatch.setattr(sarvam, "_get_http_client", lambda: http)
    monkeypatch.setattr(main_mod, "_get_sarvam_client", lambda: sarvam)

    res = client.post("/api/prism-triage", json={"filing_id": "wipro_q2_fy27"})
    assert res.status_code == 200
    body = res.json()
    assert body["model"] == "sarvam-prism"
    assert body["decisions"]["earnings_tone"]["choice"] == "bullish"
    assert http.calls[0]["url"].endswith("/v2/systemone")


def test_content_studio_dubbing_endpoints(monkeypatch: pytest.MonkeyPatch) -> None:
    sarvam = SarvamClient(api_key="test-key")
    wav_b64 = base64.b64encode(b"RIFF\x24\x00\x00\x00WAVEfmt " + b"\x00" * 36).decode()
    http = _MockHttp({
        "/text-to-speech": {"audios": [wav_b64]},
        "/dubbing/jobs": {
            "status": "success",
            "data": {"job_id": "dub_test_123", "upload_url": "https://upload.example/dub_test_123.wav"},
        },
        "/dubbing/jobs/dub_test_123/start": {"status": "queued"},
        "/dubbing/jobs/dub_test_123/live-status": {"status": "in_progress", "progress": 50},
        "/dubbing/jobs/dub_test_123/export-status": {"exports": []},
    })
    monkeypatch.setattr(sarvam, "_get_http_client", lambda: http)
    monkeypatch.setattr(main_mod, "_get_sarvam_client", lambda: sarvam)

    res = client.post(
        "/api/dub",
        json={"filing_id": "wipro_q2_fy27", "source_language_code": "en-IN", "target_language_codes": ["hi-IN", "od-IN"]},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["job_id"] == "dub_test_123"
    assert body["status"] == "queued"
    assert body["target_langs"] == ["Hindi", "Odia"]

    st = client.get("/api/dub/dub_test_123")
    assert st.status_code == 200
    assert st.json()["live"]["status"] == "in_progress"


def test_health_exposes_all_nine_sarvam_products() -> None:
    res = client.get("/health")
    assert res.status_code == 200
    models = res.json()["models"]
    for key in ("vision", "llm", "stt", "tts", "translate", "dictate", "embeddings", "prism", "dubbing", "cowork"):
        assert key in models


def test_cowork_memo_endpoint_live_mock(monkeypatch: pytest.MonkeyPatch) -> None:
    sarvam = SarvamClient(api_key="test-key")
    http = _MockHttp({
        "/v2/agents": {"data": [{"id": "agent_cowork_1", "name": "bhav-research-memo"}]},
        "/v1/conversations": {"id": "sess_cowork_1"},
        "/v1/responses": {"responseId": "resp_cowork_1", "status": "completed"},
        "/v1/conversations/sess_cowork_1/responses/resp_cowork_1": {
            "responseId": "resp_cowork_1",
            "status": "completed",
            "output": [
                {
                    "role": "assistant",
                    "parts": [
                        {
                            "type": "text",
                            "text": (
                                "### Investment Thesis\n"
                                "- Steady quarterly execution backed by core disclosures [Page 1].\n\n"
                                "### Financial Highlights\n"
                                "- Headline figures verified directly from the release [Page 1].\n\n"
                                "### Bull Case & Bear Risks\n"
                                "- **Bull Case:** Resilient core business [Page 1].\n"
                                "- **Bear Risks:** Monitor margin trajectory [Page 2].\n\n"
                                "### Questions to Watch Next Quarter\n"
                                "- Does margin momentum hold next quarter? [Page 2]"
                            ),
                        }
                    ],
                }
            ],
        },
    })
    monkeypatch.setattr(sarvam, "_get_http_client", lambda: http)
    monkeypatch.setattr(main_mod, "_get_sarvam_client", lambda: sarvam)

    res = client.post(
        "/api/cowork-memo",
        json={"filing_id": "wipro_q2_fy27", "language_code": "en-IN"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["product"] == "Sarvam Cowork"
    assert body["agent_id"] == "agent_cowork_1"
    assert body["session_id"] == "sess_cowork_1"
    assert "Investment Thesis" in body["memo_markdown"]
    assert 1 in body["cited_pages"]


def test_cowork_memo_offline_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    sarvam = SarvamClient(api_key="")
    monkeypatch.setattr(main_mod, "_get_sarvam_client", lambda: sarvam)

    res = client.post(
        "/api/cowork-memo",
        json={"filing_id": "hdfc_bank_q2_fy27", "language_code": "en-IN"},
    )
    assert res.status_code == 200
    body = res.json()
    assert "Investment Thesis" in body["memo_markdown"]
    assert "Questions to Watch Next Quarter" in body["memo_markdown"]
    assert len(body["cited_pages"]) >= 1


def test_reliance_consolidated_pat_ranks_page_1_first() -> None:
    from backend.ingest import SAMPLE_FILINGS_DIR, ingest_pdf
    from backend.rag import FilingIndex

    parsed = asyncio.run(
        ingest_pdf(
            SAMPLE_FILINGS_DIR / "reliance_q2_fy27.pdf",
            filing_id="reliance_q2_fy27",
            use_vision=False,
        )
    )
    idx = FilingIndex(parsed)
    hits = idx.retrieve(
        "What was Reliance Industries' quarterly Profit After Tax including share of associates and JVs in ₹ crore and its YoY growth in Q2 FY27?",
        top_k=3,
    )
    assert hits, "Expected non-empty retrieval hits"
    assert hits[0][0].page == 1, f"Expected consolidated Page 1 first, got Page {hits[0][0].page}"


def test_token_factory_analyze_page_image_uses_gemma4_multimodal(monkeypatch: pytest.MonkeyPatch) -> None:
    sarvam = SarvamClient(api_key="test-key")
    assert sarvam.token_factory_model == "gemma4"
    http = _MockHttp({
        "/v2/chat/completions": {
            "model": "gemma4",
            "choices": [{"message": {"role": "assistant", "content": "Standalone results table: PAT ₹1,000 crore."}}],
            "usage": {"prompt_tokens": 300, "completion_tokens": 20},
        }
    })
    monkeypatch.setattr(sarvam, "_get_http_client", lambda: http)
    png = b"\x89PNG\r\n\x1a\n" + b"fake-page-bytes"
    res = asyncio.run(
        sarvam.token_factory_analyze_page_image(
            png, company="HDFC Bank", page_number=1, language_code="hi-IN", question="What is PAT?"
        )
    )
    assert res.content.startswith("Standalone results table")
    assert res.model == "gemma4"
    call = http.calls[0]
    assert call["url"].endswith("/v2/chat/completions")
    payload = call["json"]
    assert payload["model"] == "gemma4"
    parts = payload["messages"][0]["content"]
    assert isinstance(parts, list)
    image_parts = [p for p in parts if p.get("type") == "image_url"]
    assert len(image_parts) == 1
    url = image_parts[0]["image_url"]["url"]
    assert url.startswith("data:image/png;base64,")
    assert base64.b64decode(url.split(",", 1)[1]) == png
    text_parts = [p["text"] for p in parts if p.get("type") == "text"]
    assert text_parts and "HDFC Bank" in text_parts[0] and "Hindi" in text_parts[0] and "What is PAT?" in text_parts[0]


def test_page_visual_endpoint_renders_page_and_calls_token_factory(monkeypatch: pytest.MonkeyPatch) -> None:
    sarvam = SarvamClient(api_key="test-key")
    http = _MockHttp({
        "/v2/chat/completions": {
            "model": "gemma4",
            "choices": [{"message": {"role": "assistant", "content": "- Quarterly results table with revenue and PAT."}}],
        }
    })
    monkeypatch.setattr(sarvam, "_get_http_client", lambda: http)
    monkeypatch.setattr(main_mod, "_get_sarvam_client", lambda: sarvam)

    res = client.post("/api/page-visual", json={"company": "HDFC Bank", "page_number": 1, "language_code": "en-IN"})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["company"] == "HDFC Bank"
    assert body["filing_id"] == "hdfc_bank_q2_fy27"
    assert body["page_number"] == 1
    assert body["language_code"] == "en-IN"
    assert "results table" in body["analysis"]
    assert body["model"] == "gemma4"
    assert isinstance(body["latency_ms"], (int, float))
    call = http.calls[0]
    assert call["url"].endswith("/v2/chat/completions")
    assert call["json"]["model"] == "gemma4"
    parts = call["json"]["messages"][0]["content"]
    url = next(p for p in parts if p.get("type") == "image_url")["image_url"]["url"]
    assert url.startswith("data:image/png;base64,")
    assert base64.b64decode(url.split(",", 1)[1]).startswith(b"\x89PNG")

    # filing_id form is accepted too; out-of-range pages and unknown companies are rejected before any model call.
    ok = client.post("/api/page-visual", json={"company": "wipro_q2_fy27", "page_number": 1})
    assert ok.status_code == 200
    assert ok.json()["company"] == "Wipro"
    calls_before = len(http.calls)
    assert client.post("/api/page-visual", json={"company": "HDFC Bank", "page_number": 9999}).status_code == 404
    assert client.post("/api/page-visual", json={"company": "No Such Corp", "page_number": 1}).status_code == 404
    assert len(http.calls) == calls_before


def test_page_visual_endpoint_requires_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    sarvam = SarvamClient(api_key="")
    monkeypatch.setattr(main_mod, "_get_sarvam_client", lambda: sarvam)
    res = client.post("/api/page-visual", json={"company": "HDFC Bank", "page_number": 1})
    assert res.status_code == 503


def test_health_and_ui_expose_token_factory_gemma4() -> None:
    body = client.get("/health").json()
    assert body["models"]["token_factory"] == "gemma4"
    assert body["models"]["embeddings"] == "embeddinggemma-2"
    assert body["sarvam_products_count"] == 11
    html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    assert "Analyze Visuals · Gemma 4" in html
    assert "gemma4" in html and "embeddinggemma-2" in html
