"""Tests for the 11th Sarvam product: Sarvam Voice Agents (Samvaad).

Covers the public widget config, the server-side reverse proxy at
/api/sarvam/{path} (mocked upstream), credit-protection rate limits, the
missing-key 503, and that the Voice Agent API key is never exposed.
"""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

import backend.main as main_mod
from backend.main import app
from backend.rate_limit import voice_agent_limiter

client = TestClient(app)
ROOT = Path(__file__).resolve().parents[1]

FAKE_KEY = "test-voice-agent-secret-key-do-not-leak"
IDS = {
    "app_id": "Bhav-Earnin-7cac12e4-7a5d",
    "org_id": "01a2a70e-5910-77ff-b04e-187d15376185",
    "workspace_id": "01a2a70e-5915-747b-98e8-12dacb2184e0",
}
SIGNED_PATH = f"orgs/{IDS['org_id']}/workspaces/{IDS['workspace_id']}/apps/{IDS['app_id']}/url"


@pytest.fixture(autouse=True)
def _voice_env(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SARVAM_VOICE_AGENT_API_KEY", FAKE_KEY)
    monkeypatch.setenv("SARVAM_VOICE_AGENT_APP_ID", IDS["app_id"])
    monkeypatch.setenv("SARVAM_VOICE_AGENT_ORG_ID", IDS["org_id"])
    monkeypatch.setenv("SARVAM_VOICE_AGENT_WORKSPACE_ID", IDS["workspace_id"])
    monkeypatch.delenv("VOICE_AGENT_IP_HOURLY_LIMIT", raising=False)
    monkeypatch.delenv("VOICE_AGENT_GLOBAL_DAILY_LIMIT", raising=False)
    voice_agent_limiter.reset()
    yield
    voice_agent_limiter.reset()


class _UpstreamResponse:
    def __init__(self, status_code: int, content: bytes, content_type: str = "application/json") -> None:
        self.status_code = status_code
        self.content = content
        self.headers = {"content-type": content_type}


def _mock_upstream(monkeypatch: pytest.MonkeyPatch, response: _UpstreamResponse | None = None) -> list[dict]:
    calls: list[dict] = []
    resp = response or _UpstreamResponse(200, b'{"url":"wss://apps.sarvam.ai/example","reference_id":"ref-1"}')

    class _FakeAsyncClient:
        def __init__(self, *a, **kw) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc) -> None:
            return None

        async def request(self, method, url, content=None, headers=None):
            calls.append({"method": method, "url": url, "content": content, "headers": dict(headers or {})})
            return resp

    monkeypatch.setattr(main_mod.httpx, "AsyncClient", _FakeAsyncClient)
    return calls


def test_voice_agent_config_enabled_without_secret() -> None:
    res = client.get("/api/voice-agent/config")
    assert res.status_code == 200
    body = res.json()
    assert body["enabled"] is True
    assert body["app_id"] == IDS["app_id"]
    assert body["org_id"] == IDS["org_id"]
    assert body["workspace_id"] == IDS["workspace_id"]
    assert body["session_endpoint"] == "/api/sarvam/"
    assert body["agent_name"] == "Bhav Earnings Analyst"
    assert body["knowledge_base"] == "5 Q2 FY27 Nifty 50 PDFs"
    assert body["languages_count"] == 11
    assert body["max_call_minutes"] == 3
    assert FAKE_KEY not in res.text
    assert "api_key" not in body


def test_voice_agent_config_disabled_without_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SARVAM_VOICE_AGENT_API_KEY", raising=False)
    res = client.get("/api/voice-agent/config")
    assert res.status_code == 200
    assert res.json()["enabled"] is False
    assert FAKE_KEY not in res.text


def test_proxy_forwards_widget_signed_url_request(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _mock_upstream(monkeypatch)
    res = client.get(
        f"/api/sarvam/{SIGNED_PATH}?interaction_type=call",
        headers={"X-API-Key": "server-side-proxy"},
    )
    assert res.status_code == 200
    assert res.json()["reference_id"] == "ref-1"
    assert len(calls) == 1
    call = calls[0]
    assert call["method"] == "GET"
    assert call["url"] == f"https://apps.sarvam.ai/api/app-runtime/{SIGNED_PATH}?interaction_type=call"
    # The browser placeholder is replaced by the real key, injected server-side.
    assert call["headers"]["X-API-Key"] == FAKE_KEY
    assert FAKE_KEY not in res.text


def test_proxy_post_preserves_body_and_content_type(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _mock_upstream(monkeypatch, _UpstreamResponse(201, b'{"ok":true}'))
    res = client.post(f"/api/sarvam/{SIGNED_PATH}", content=b'{"hello":"bhav"}', headers={"Content-Type": "application/json"})
    assert res.status_code == 201
    assert calls[0]["method"] == "POST"
    assert calls[0]["content"] == b'{"hello":"bhav"}'
    assert calls[0]["headers"]["Content-Type"] == "application/json"


def test_proxy_options_preflight_is_not_limited(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _mock_upstream(monkeypatch)
    res = client.options(f"/api/sarvam/{SIGNED_PATH}", headers={"Origin": "https://example.com", "Access-Control-Request-Method": "GET"})
    assert res.status_code in (200, 204)
    assert calls == []
    assert voice_agent_limiter.snapshot()["global_daily_used"] == 0


def test_proxy_passes_upstream_errors_through(monkeypatch: pytest.MonkeyPatch) -> None:
    _mock_upstream(monkeypatch, _UpstreamResponse(401, b'{"error":"unauthorized"}'))
    res = client.get(f"/api/sarvam/{SIGNED_PATH}?interaction_type=call")
    assert res.status_code == 401


def test_proxy_never_relays_key_even_if_upstream_echoes_it(monkeypatch: pytest.MonkeyPatch) -> None:
    _mock_upstream(monkeypatch, _UpstreamResponse(400, f'{{"echo":"{FAKE_KEY}"}}'.encode()))
    res = client.get(f"/api/sarvam/{SIGNED_PATH}")
    assert res.status_code == 400
    assert FAKE_KEY not in res.text


def test_proxy_rejects_other_routes_without_calling_upstream(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _mock_upstream(monkeypatch)
    for bad in ("orgs/other/workspaces/x/apps/y/url", "v1/credits", ""):
        res = client.get(f"/api/sarvam/{bad}")
        assert res.status_code == 404
    assert calls == []


def test_proxy_missing_key_returns_503(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _mock_upstream(monkeypatch)
    monkeypatch.delenv("SARVAM_VOICE_AGENT_API_KEY", raising=False)
    res = client.get(f"/api/sarvam/{SIGNED_PATH}?interaction_type=call")
    assert res.status_code == 503
    assert res.json()["error"] == "voice_agent_unconfigured"
    assert calls == []


def test_proxy_per_ip_hourly_limit_returns_429(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _mock_upstream(monkeypatch)
    for _ in range(5):
        assert client.get(f"/api/sarvam/{SIGNED_PATH}?interaction_type=call").status_code == 200
    res = client.get(f"/api/sarvam/{SIGNED_PATH}?interaction_type=call")
    assert res.status_code == 429
    assert res.json()["error"] == "rate_limited"
    assert res.json()["reason"] == "ip_hourly"
    assert int(res.headers["Retry-After"]) > 0
    assert len(calls) == 5


def test_proxy_global_daily_limit_returns_429(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _mock_upstream(monkeypatch)
    monkeypatch.setenv("VOICE_AGENT_GLOBAL_DAILY_LIMIT", "3")
    monkeypatch.setenv("VOICE_AGENT_IP_HOURLY_LIMIT", "50")
    for i in range(3):
        assert client.get(f"/api/sarvam/{SIGNED_PATH}", headers={"CF-Connecting-IP": f"203.0.113.{i + 1}"}).status_code == 200
    res = client.get(f"/api/sarvam/{SIGNED_PATH}", headers={"CF-Connecting-IP": "203.0.113.99"})
    assert res.status_code == 429
    assert res.json()["reason"] == "global_daily"
    assert len(calls) == 3


def test_health_lists_eleven_sarvam_products() -> None:
    res = client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert body["sarvam_products_count"] == 11
    assert len(body["sarvam_products"]) == 11
    assert "Sarvam Voice Agents (Samvaad)" in body["sarvam_products"]
    assert "voice_agents" in body["models"]
    assert body["voice_agent_configured"] is True
    assert FAKE_KEY not in res.text


def test_frontend_mounts_real_sarvam_widget_without_secret() -> None:
    html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    js = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    assert "https://cdn.jsdelivr.net/npm/@sarvam/voice-agents-embed@1.0.0" in html
    assert "Talk to Bhav — <em>Live Earnings Voice Analyst</em>" in html
    assert 'document.createElement("sarvam-widget")' in js
    assert '"/api/voice-agent/config"' in js
    assert '"Talk to Bhav"' in js
    assert "Eleven Sarvam AI Products" in html
    real_key = ""
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if line.startswith("SARVAM_VOICE_AGENT_API_KEY="):
                real_key = line.split("=", 1)[1].strip().strip('"').strip("'")
    if real_key:
        assert real_key not in html and real_key not in js
        assert real_key not in (ROOT / "README.md").read_text(encoding="utf-8")
