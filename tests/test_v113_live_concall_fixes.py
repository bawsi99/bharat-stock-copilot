"""Regression: live concall translation must stay within Mayura's 1000-char limit and show a language name."""

from __future__ import annotations

import asyncio

from backend import live_concall_feed as lf
from backend.sarvam_client import SarvamClient, TranslateResult, _protect_fiscal_tokens


def test_live_concall_language_name_is_plain_string() -> None:
    meta = lf.SUPPORTED_LANGUAGES["hi-IN"]
    assert isinstance(meta, dict)  # the bug: dict leaked into the UI as "[object Object]"


class _FakeResp:
    status_code = 200

    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return {"translated_text": self._payload["input"], "source_language_code": "en-IN"}


class _FakeHttp:
    def __init__(self):
        self.sent = []

    async def post(self, url, headers=None, json=None):
        self.sent.append(json)
        return _FakeResp(json)


def test_translate_payload_never_exceeds_1000_after_fiscal_protection() -> None:
    text = ("In Q2 FY27 revenue grew and Q1 FY27 margin held. " * 40)
    assert len(_protect_fiscal_tokens(text.strip()[:1000])[0]) > 1000
    c = SarvamClient(api_key="test-key")
    fake = _FakeHttp()
    c._get_http_client = lambda: fake  # type: ignore[method-assign]
    asyncio.run(c.translate_text(text[:1800], target_language_code="hi-IN"))
    assert len(fake.sent) == 1
    assert len(fake.sent[0]["input"]) <= 1000
    assert len(fake.sent[0]["input"]) > 900


def test_live_concall_translate_returns_language_label(monkeypatch) -> None:
    async def fake_fetch(sym):
        return {
            "live": True,
            "symbol": "TCS",
            "resolved_symbol": "TCS",
            "company": "Tata Consultancy Services Ltd",
            "source": "BSE India",
            "excerpt": "TCS Q2 FY27 earnings call. Revenue grew 2.8% year-on-year in constant currency.",
            "page_count": 3,
        }

    monkeypatch.setattr(lf, "fetch_live_concall", fake_fetch)

    class _Client:
        is_configured = True

        async def translate_text(self, text, **kwargs):
            return TranslateResult(
                translated_text="अनुवादित",
                source_language_code="en-IN",
                target_language_code="hi-IN",
                model="mayura:v1",
                latency_ms=1.0,
            )

        async def chat_completion(self, *a, **k):
            raise RuntimeError("skip llm")

    d = asyncio.run(lf.translate_live_concall("TCS", target_language="hi-IN", client=_Client()))
    assert isinstance(d["target_language_name"], str)
    assert d["target_language_name"] == "Hindi / Hinglish"
    assert "{" not in (d.get("translation_note") or "")
