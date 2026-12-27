"""Bhav v11.7: real-fintech declutter, clean mobile tab labels, and accurate README endpoints."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def test_readme_documents_only_real_endpoints_and_current_data_sources() -> None:
    readme = _read("README.md")
    main = _read("backend/main.py")
    assert "/api/dub-brief" not in readme
    routes = set(re.findall(r'@app\.(?:get|post|api_route)\("([^"]+)"', main))
    routes = {re.sub(r":path\}", "}", r) for r in routes}
    for ep in set(re.findall(r"/api/[A-Za-z0-9_/{}\.-]+", readme)):
        ep = ep.rstrip(".")
        assert ep in routes or any(r.startswith(ep) for r in routes), f"README documents unknown endpoint {ep}"
    assert "5,738" in readme
    assert "### Measured Results" in readme
    assert "Honest Limits & What Bhav Cannot Do Yet" in readme
    assert "Yahoo Finance's v8 chart API" not in readme


def test_ui_declutter_and_clean_mobile_tab_labels() -> None:
    html = _read("frontend/index.html")
    js = _read("frontend/app.js")
    css = _read("frontend/styles.css")
    assert '<footer class="ws-telemetry" hidden' in html
    for gone in ["90s tour", "90S TOUR", 'id="wsJudgeTourBtn"', 'id="heroJudgeTourBtn"', 'id="wsBenchmarksBtn"']:
        assert gone not in html, gone
    for gone in ["Adversarial:", "2027 Resolution"]:
        assert gone not in js, gone
    assert "How we checked this" not in js
    tabs = re.findall(r'class="ws-tab[^"]*" data-tab="([a-z]+)"[^>]*>(.*?)</button>', html)
    assert [t[0] for t in tabs] == ["ask", "claim", "concall", "brief", "flags", "compare"]
    for _, inner in tabs:
        short = re.search(r'class="tab-label-short">([^<]+)<', inner)
        label = short.group(1) if short else re.sub(r"<[^>]+>", "", inner).strip()
        assert len(label) <= 9, label
    assert ".tab-label-short { display: inline; }" in css
    # Benchmarks stay reachable from the homepage footer
    assert 'id="footerBenchmarksBtn"' in html
