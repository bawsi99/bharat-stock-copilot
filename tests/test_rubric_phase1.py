"""Phase 1 rubric upgrades: compression, caching, HEAD /, favicon, citation precision."""

from fastapi.testclient import TestClient

from backend import main
from backend.demo_cache import demo_cache
from backend.rag import refine_ask_payload

client = TestClient(main.app)

HDFC_DEMO_Q = "Q2 FY27 mein HDFC Bank ka standalone Net Interest Income aur PAT kitna tha?"


def test_head_root_returns_200() -> None:
    assert client.head("/").status_code == 200
    assert client.get("/").status_code == 200


def test_favicon_returns_png() -> None:
    res = client.get("/favicon.ico")
    assert res.status_code == 200
    assert res.content.startswith(b"\x89PNG")
    assert client.head("/favicon.ico").status_code == 200


def test_static_assets_are_gzipped_and_cacheable() -> None:
    res = client.get("/static/vendor/three.min.js", headers={"Accept-Encoding": "gzip"})
    assert res.status_code == 200
    assert res.headers.get("content-encoding") == "gzip"
    assert "max-age" in res.headers.get("cache-control", "")
    css = client.get("/static/styles.css")
    assert "max-age" in css.headers.get("cache-control", "")


def test_index_does_not_block_on_three_js() -> None:
    html = client.get("/").text
    assert 'src="/static/vendor/three.min.js"' not in html
    assert 'id="judgeVisualBtn"' in html and 'id="judgeTalkBtn"' in html


def test_hdfc_hinglish_demo_cites_page_4_with_precise_pat() -> None:
    res = client.post(
        "/api/ask",
        json={"filing_id": "hdfc_bank_q2_fy27", "question": HDFC_DEMO_Q, "language_code": "hi-IN"},
    )
    assert res.status_code == 200
    data = res.json()
    assert "19,510" in data["answer"] and "(195.1)" not in data["answer"]
    assert "34,620" in data["answer"] and "(346.2)" not in data["answer"]
    assert "[Page 4]" in data["answer"]
    assert "[Page 2]" not in data["answer"]
    assert sorted({c["page"] for c in data["citations"]}) == [4]


def test_refine_keeps_single_supported_citation() -> None:
    import asyncio

    idx = asyncio.run(main._get_index("hdfc_bank_q2_fy27"))
    payload = {
        "answer": "Standalone PAT was 195.1 bn [Page 4].",
        "spoken_summary": "PAT 195.1 bn",
        "citations": [{"page": 4}],
        "abstained": False,
    }
    out = refine_ask_payload(payload, idx)
    assert out["answer"] == payload["answer"]
    assert out["citations"] == [{"page": 4}]
    abstained = {"answer": "Not in this filing.", "citations": [], "abstained": True}
    assert refine_ask_payload(abstained, idx) == abstained
    assert demo_cache.size() > 0
