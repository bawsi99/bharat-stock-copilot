"""Automated financial extraction, citation recall, and latency eval harness."""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.ingest import SAMPLE_FILINGS_DIR, ingest_pdf
from backend.rag import FilingIndex, answer_question, extract_numbers
from backend.sarvam_client import SarvamClient

GOLDEN_PATH = ROOT_DIR / "evals" / "golden_qa.json"
REPORT_PATH = ROOT_DIR / "evals" / "latest_report.json"


def score_numeric_accuracy(
    answer_text: str,
    expected_numbers: list[float],
    tol: float = 0.005,
) -> dict[str, Any]:
    """Score exact numeric recall within +/-0.5% rounding tolerance."""
    found = extract_numbers(answer_text)
    matched: list[float] = []
    missing: list[float] = []
    for target in expected_numbers:
        hit = any(abs(n - target) <= max(abs(target) * tol, 0.02) for n in found)
        if hit:
            matched.append(target)
        else:
            missing.append(target)
    score = len(matched) / len(expected_numbers) if expected_numbers else 1.0
    return {
        "score": round(score, 4),
        "matched": matched,
        "missing": missing,
    }


def score_citation_recall(cited_pages: list[int], expected_pages: list[int]) -> float:
    """Return 1.0 if at least one expected source page is cited."""
    if not expected_pages:
        return 1.0
    cited_set = set(cited_pages)
    hits = sum(1 for p in expected_pages if p in cited_set)
    return 1.0 if hits >= 1 else 0.0


async def run_benchmark(mode: str = "dry-run") -> dict[str, Any]:
    cases = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))
    client = SarvamClient()
    if mode == "live" and not client.is_configured:
        raise RuntimeError("Cannot run --mode live without SARVAM_API_KEY in environment.")

    use_live = mode == "live"
    eval_client = client if use_live else SarvamClient(api_key="")
    indices: dict[str, FilingIndex] = {}

    rows: list[dict[str, Any]] = []
    latencies: list[float] = []

    for case in cases:
        fid = case["filing_id"]
        if fid not in indices:
            pdf_path = SAMPLE_FILINGS_DIR / f"{fid}.pdf"
            parsed = await ingest_pdf(
                pdf_path,
                filing_id=fid,
                use_vision=use_live,
                client=eval_client,
            )
            indices[fid] = FilingIndex(parsed)

        res = await answer_question(
            indices[fid],
            case["question"],
            language_code="en-IN",
            top_k=4,
            client=eval_client,
            offline_fallback=not use_live,
        )
        num_eval = score_numeric_accuracy(res.answer, case["expected_numbers"])
        cited_pages = [c.page for c in res.citations]
        cite_recall = score_citation_recall(cited_pages, case["expected_pages"])
        latencies.append(res.latency_ms)

        rows.append(
            {
                "id": case["id"],
                "company": case["company"],
                "numeric_accuracy": num_eval["score"],
                "missing_numbers": num_eval["missing"],
                "citation_recall": cite_recall,
                "cited_pages": cited_pages,
                "expected_pages": case["expected_pages"],
                "hallucination_free": res.grounding.get("hallucination_free", True),
                "latency_ms": res.latency_ms,
                "model": res.model,
            }
        )

    avg_num = round(statistics.mean(r["numeric_accuracy"] for r in rows), 4)
    avg_cite = round(statistics.mean(r["citation_recall"] for r in rows), 4)
    halluc_free_rate = round(
        sum(1 for r in rows if r["hallucination_free"]) / len(rows), 4
    )
    p50_ms = round(statistics.median(latencies), 1)
    p95_ms = round(sorted(latencies)[max(0, int(0.95 * len(latencies)) - 1)], 1)

    report = {
        "mode": mode,
        "total_cases": len(rows),
        "summary": {
            "numeric_accuracy": avg_num,
            "citation_recall": avg_cite,
            "hallucination_free_rate": halluc_free_rate,
            "latency_p50_ms": p50_ms,
            "latency_p95_ms": p95_ms,
            "targets_met": {
                "numeric_accuracy_ge_90": avg_num >= 0.90,
                "citation_recall_ge_90": avg_cite >= 0.90,
                "zero_hallucinations": halluc_free_rate == 1.0,
                "text_latency_p50_lt_2000ms": p50_ms < 2000.0,
            },
        },
        "cases": rows,
    }
    REPORT_PATH.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def print_markdown_table(report: dict[str, Any]) -> None:
    s = report["summary"]
    print(f"\n### Bharat Stock Co-Pilot Eval Report (mode={report['mode']})\n")
    print("| ID | Company | Numeric Acc | Citation Recall | Hallucination-Free | Latency (ms) |")
    print("| --- | --- | ---: | ---: | :---: | ---: |")
    for r in report["cases"]:
        hf = "PASS" if r["hallucination_free"] else "FAIL"
        print(
            f"| {r['id']} | {r['company']} | {r['numeric_accuracy']*100:.1f}% | "
            f"{r['citation_recall']*100:.1f}% | {hf} | {r['latency_ms']:.1f} |"
        )
    print(
        f"\n**Summary:** Numeric Accuracy = **{s['numeric_accuracy']*100:.1f}%** | "
        f"Citation Recall = **{s['citation_recall']*100:.1f}%** | "
        f"Hallucination-Free = **{s['hallucination_free_rate']*100:.1f}%** | "
        f"p50 Latency = **{s['latency_p50_ms']} ms**\n"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Bharat Stock Co-Pilot golden financial evals.")
    parser.add_argument("--mode", choices=["dry-run", "live"], default="dry-run")
    args = parser.parse_args()
    report = asyncio.run(run_benchmark(mode=args.mode))
    print_markdown_table(report)


if __name__ == "__main__":
    main()
