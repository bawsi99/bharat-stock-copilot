"""Regression tests for the v9 post-deploy polish items."""

from __future__ import annotations

import re
from pathlib import Path

from fastapi.testclient import TestClient

from backend.main import app
from backend.rag import (
    normalize_inr_to_crore,
    refine_compare_payload,
    repair_markdown_table_alignment,
)

ROOT = Path(__file__).resolve().parent.parent
client = TestClient(app)

LONG_ID = "x" * 260

MISALIGNED_COMPARE_ANSWER = (
    "## Q2 FY27 Gross NPA and Net Interest Income (NII) Comparison\n\n"
    "HDFC Bank reported a Net Interest Income (NII) of ₹ 346.2 bn with a YoY growth of 9.7% [HDFC Bank, Page 4].\n\n"
    "| Metric | HDFC Bank | ICICI Bank |\n"
    "| --- | --- | --- |\n"
    "| Gross NPA (GNPA) ratio | 1.11% [HDFC Bank, Page 2] | 1.20% [ICICI Bank, Page 3] |\n"
    "| Net Interest Income (NII) | ₹ 34,620 crore (₹ 346.2 bn) [HDFC Bank, Page 4] |\n"
    "| NII YoY growth | 9.7% [HDFC Bank, Page 4] | ₹ 25,339 crore [ICICI Bank, Page 2] |\n"
    "| NII YoY growth (rate) | 9.7% [HDFC Bank, Page 4] | 17.7% [ICICI Bank, Page 2] |"
)


def _table_rows(answer: str) -> list[list[str]]:
    rows = []
    for line in answer.split("\n"):
        if line.strip().startswith("|"):
            rows.append([c.strip() for c in line.strip().strip("|").split("|")])
    return rows


def test_long_filing_id_returns_422_on_claim_check_and_ask() -> None:
    r1 = client.post(
        "/api/claim-check",
        json={"filing_id": LONG_ID, "claim": "HDFC Bank PAT jumped 20% YoY", "language_code": "en-IN"},
    )
    assert r1.status_code == 422
    r2 = client.post("/api/ask", json={"filing_id": LONG_ID, "question": "What was PAT?"})
    assert r2.status_code == 422
    r3 = client.post("/api/money-check", json={"filing_id": LONG_ID, "language_code": "en-IN"})
    assert r3.status_code == 422
    # Normal ids still work.
    ok = client.post(
        "/api/claim-check",
        json={
            "filing_id": "hdfc_bank_q2_fy27",
            "claim": "WhatsApp forward: HDFC Bank PAT jumped 20% YoY in Q2 FY27",
            "language_code": "en-IN",
        },
    )
    assert ok.status_code == 200


def test_hdfc_kpi_strip_uses_rupee_crore() -> None:
    filings = client.get("/api/filings").json()["filings"]
    hdfc = next(f for f in filings if f["filing_id"] == "hdfc_bank_q2_fy27")
    values = {k["label"]: (k["value"], k["delta"]) for k in hdfc["kpis"]}
    assert values["Net Interest Income"][0] == "₹34,620 cr"
    assert values["Standalone PAT"][0] == "₹19,510 cr"
    for label, (value, delta) in values.items():
        for text in (value, delta or ""):
            assert not re.search(r"₹\s*[\d,.]+\s*B\b", text), f"{label}: {text!r} still uses ₹ billion"
            assert "bn" not in text.lower(), f"{label}: {text!r} still uses bn"


def test_inr_billion_normalized_to_crore() -> None:
    assert normalize_inr_to_crore("NII of ₹ 346.2 bn") == "NII of ₹ 34,620 crore"
    assert normalize_inr_to_crore("₹ 34,620 crore (₹ 346.2 bn)") == "₹ 34,620 crore"
    assert normalize_inr_to_crore("₹33,274B") == "₹ 33,27,400 crore"
    # USD figures are left untouched.
    assert normalize_inr_to_crore("₹ 14,843 crore (US$ 1.5 billion)") == "₹ 14,843 crore (US$ 1.5 billion)"


def test_compare_table_alignment_repair() -> None:
    fixed = repair_markdown_table_alignment(MISALIGNED_COMPARE_ANSWER)
    rows = _table_rows(fixed)
    assert all(len(r) == 3 for r in rows), rows
    nii = next(r for r in rows if r[0].startswith("Net Interest Income"))
    assert "₹ 34,620 crore" in nii[1]
    assert "₹ 25,339 crore" in nii[2]
    growth = [r for r in rows if r[0].startswith("NII YoY growth")]
    assert len(growth) == 1
    assert growth[0][1].startswith("9.7%") and growth[0][2].startswith("17.7%")


def test_compare_hdfc_icici_gnpa_nii_aligned_golden_in_crore() -> None:
    for question in (
        "Compare HDFC Bank and ICICI Bank Gross NPA and NII in Q2 FY27",
        "Compare Q2 FY27 Gross NPA and Net Interest Income (NII) for HDFC Bank and ICICI Bank, with the cited PDF page for each number.",
    ):
        res = client.post(
            "/api/compare",
            json={
                "filing_ids": ["hdfc_bank_q2_fy27", "icici_bank_q2_fy27"],
                "question": question,
                "language_code": "en-IN",
            },
        )
        assert res.status_code == 200
        data = res.json()
        answer = data["answer"]
        rows = _table_rows(answer)
        assert rows[0] == ["Metric", "HDFC Bank", "ICICI Bank"]
        assert all(len(r) == 3 for r in rows), rows
        gnpa = next(r for r in rows if "Gross NPA" in r[0])
        assert "1.11%" in gnpa[1] and re.search(r"Page [23]\]", gnpa[1])
        assert "1.20%" in gnpa[2] and "Page 3]" in gnpa[2]
        nii = next(r for r in rows if "NII" in r[0] or "Net Interest Income" in r[0])
        assert "₹ 34,620 crore" in nii[1] and nii[1].strip()
        assert "₹ 25,339 crore" in nii[2] and nii[2].strip()
        assert "bn" not in answer.lower().replace("billion", "") or not re.search(r"₹\s*[\d.]+\s*bn\b", answer)
        assert len(data.get("pipeline_trace") or []) >= 3


def test_compare_cached_misaligned_payload_is_repaired_and_unified() -> None:
    payload = {
        "filing_ids": ["hdfc_bank_q2_fy27", "reliance_q2_fy27"],
        "question": "Compare NII",
        "language_code": "en-IN",
        "answer": MISALIGNED_COMPARE_ANSWER,
        "spoken_summary": "HDFC NII ₹ 346.2 bn",
    }
    out = refine_compare_payload(payload)
    rows = _table_rows(out["answer"])
    assert all(len(r) == 3 for r in rows)
    assert "₹ 346.2 bn" not in out["answer"]
    assert out["spoken_summary"] == "HDFC NII ₹ 34,620 crore"


def test_mobile_hero_eyebrow_wraps() -> None:
    css = (ROOT / "frontend" / "styles.css").read_text(encoding="utf-8")
    blocks = re.findall(r"\.hero-eyebrow\s*\{([^}]*)\}", css)
    assert blocks
    assert not any("white-space: nowrap" in b for b in blocks)
    mobile = re.search(r"@media \(max-width: 640px\) \{\s*\.hero-eyebrow \{([^}]*)\}", css)
    assert mobile and "white-space: normal" in mobile.group(1) and "max-width: 100%" in mobile.group(1)
