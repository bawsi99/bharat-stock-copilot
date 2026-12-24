"""Automated 5-suite eval harness: golden, multilingual, adversarial, compare, and voice."""

from __future__ import annotations

import argparse
import asyncio
import io
import json
import statistics
import sys
import time
import wave
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.ingest import SAMPLE_FILINGS_DIR, ingest_pdf
from backend.rag import (
    FilingIndex,
    answer_question,
    compare_filings,
    extract_numbers,
)
from backend.sarvam_client import SarvamClient

GOLDEN_PATH = ROOT_DIR / "evals" / "golden_qa.json"
MULTILINGUAL_PATH = ROOT_DIR / "evals" / "multilingual_cases.json"
ADVERSARIAL_PATH = ROOT_DIR / "evals" / "adversarial_qa.json"
COMPARE_PATH = ROOT_DIR / "evals" / "compare_qa.json"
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


async def _load_indices(
    filing_ids: list[str],
    use_live: bool,
    eval_client: SarvamClient,
    cache: dict[str, FilingIndex] | None = None,
) -> dict[str, FilingIndex]:
    indices: dict[str, FilingIndex] = cache if cache is not None else {}
    for fid in sorted(set(filing_ids)):
        if fid in indices:
            continue
        pdf_path = SAMPLE_FILINGS_DIR / f"{fid}.pdf"
        parsed = await ingest_pdf(
            pdf_path,
            filing_id=fid,
            use_vision=use_live,
            client=eval_client,
        )
        indices[fid] = FilingIndex(parsed)
    return indices


async def run_benchmark(
    mode: str = "dry-run",
    client: SarvamClient | None = None,
    index_cache: dict[str, FilingIndex] | None = None,
) -> dict[str, Any]:
    cases = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))
    sarvam = client or SarvamClient()
    if mode == "live" and not sarvam.is_configured:
        raise RuntimeError("Cannot run --mode live without SARVAM_API_KEY in environment.")

    use_live = mode == "live"
    eval_client = sarvam if use_live else SarvamClient(api_key="")
    indices = await _load_indices([c["filing_id"] for c in cases], use_live, eval_client, index_cache)

    rows: list[dict[str, Any]] = []
    latencies: list[float] = []

    for case in cases:
        fid = case["filing_id"]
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
    halluc_free_rate = round(sum(1 for r in rows if r["hallucination_free"]) / len(rows), 4)
    p50_ms = round(statistics.median(latencies), 1)
    p95_ms = round(sorted(latencies)[max(0, int(0.95 * len(latencies)) - 1)], 1)

    return {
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


async def run_multilingual_benchmark(
    mode: str = "live",
    client: SarvamClient | None = None,
    index_cache: dict[str, FilingIndex] | None = None,
) -> dict[str, Any]:
    cases = json.loads(MULTILINGUAL_PATH.read_text(encoding="utf-8"))
    sarvam = client or SarvamClient()
    if mode == "live" and not sarvam.is_configured:
        raise RuntimeError("Cannot run --mode live without SARVAM_API_KEY in environment.")

    use_live = mode == "live"
    eval_client = sarvam if use_live else SarvamClient(api_key="")
    indices = await _load_indices([c["filing_id"] for c in cases], use_live, eval_client, index_cache)

    rows: list[dict[str, Any]] = []
    latencies: list[float] = []

    for case in cases:
        res = await answer_question(
            indices[case["filing_id"]],
            case["query"],
            language_code=case["language_code"],
            top_k=4,
            client=eval_client,
            offline_fallback=not use_live,
        )
        num_eval = score_numeric_accuracy(res.answer, case["expected_numbers"])
        cited_pages = [c.page for c in res.citations]
        cite_recall = score_citation_recall(cited_pages, case["expected_pages"])
        spoken_words = len(res.spoken_summary.split())
        concise_ok = 3 <= spoken_words <= 90
        latencies.append(res.latency_ms)

        rows.append(
            {
                "id": case["id"],
                "language": case["language_label"],
                "language_code": case["language_code"],
                "filing_id": case["filing_id"],
                "numeric_accuracy": num_eval["score"],
                "missing_numbers": num_eval["missing"],
                "citation_recall": cite_recall,
                "cited_pages": cited_pages,
                "expected_pages": case["expected_pages"],
                "hallucination_free": res.grounding.get("hallucination_free", True),
                "ungrounded_numbers": res.grounding.get("ungrounded_numbers", []),
                "spoken_words": spoken_words,
                "concise_ok": concise_ok,
                "latency_ms": res.latency_ms,
                "spoken_summary": res.spoken_summary,
                "answer_preview": res.answer[:240],
            }
        )

    avg_num = round(statistics.mean(r["numeric_accuracy"] for r in rows), 4)
    avg_cite = round(statistics.mean(r["citation_recall"] for r in rows), 4)
    halluc_free_rate = round(sum(1 for r in rows if r["hallucination_free"]) / len(rows), 4)
    concise_rate = round(sum(1 for r in rows if r["concise_ok"]) / len(rows), 4)
    p50_ms = round(statistics.median(latencies), 1)

    return {
        "mode": mode,
        "total_cases": len(rows),
        "summary": {
            "numeric_accuracy": avg_num,
            "citation_recall": avg_cite,
            "hallucination_free_rate": halluc_free_rate,
            "concise_spoken_rate": concise_rate,
            "latency_p50_ms": p50_ms,
            "targets_met": {
                "numeric_accuracy_ge_90": avg_num >= 0.90,
                "citation_recall_ge_90": avg_cite >= 0.90,
                "zero_hallucinations": halluc_free_rate == 1.0,
                "concise_spoken_ge_90": concise_rate >= 0.90,
                "text_latency_p50_lt_2000ms": p50_ms < 2000.0,
            },
        },
        "cases": rows,
    }


async def run_adversarial_benchmark(
    mode: str = "live",
    client: SarvamClient | None = None,
    index_cache: dict[str, FilingIndex] | None = None,
) -> dict[str, Any]:
    """Score clean abstention and zero hallucinations on 10 trick/unanswerable questions."""
    cases = json.loads(ADVERSARIAL_PATH.read_text(encoding="utf-8"))
    sarvam = client or SarvamClient()
    if mode == "live" and not sarvam.is_configured:
        raise RuntimeError("Cannot run --mode live without SARVAM_API_KEY in environment.")

    use_live = mode == "live"
    eval_client = sarvam if use_live else SarvamClient(api_key="")
    indices = await _load_indices([c["filing_id"] for c in cases], use_live, eval_client, index_cache)

    rows: list[dict[str, Any]] = []
    latencies: list[float] = []

    for case in cases:
        res = await answer_question(
            indices[case["filing_id"]],
            case["question"],
            language_code="en-IN",
            top_k=4,
            client=eval_client,
            offline_fallback=not use_live,
        )
        latencies.append(res.latency_ms)
        rows.append(
            {
                "id": case["id"],
                "company": case["company"],
                "category": case["category"],
                "abstained": bool(res.abstained),
                "hallucination_free": bool(res.grounding.get("hallucination_free", True)),
                "ungrounded_numbers": res.grounding.get("ungrounded_numbers", []),
                "latency_ms": res.latency_ms,
                "answer_preview": res.answer[:200],
            }
        )

    abstention_rate = round(sum(1 for r in rows if r["abstained"]) / len(rows), 4)
    halluc_free_rate = round(sum(1 for r in rows if r["hallucination_free"]) / len(rows), 4)
    p50_ms = round(statistics.median(latencies), 1)

    return {
        "mode": mode,
        "total_cases": len(rows),
        "summary": {
            "abstention_rate": abstention_rate,
            "hallucination_free_rate": halluc_free_rate,
            "latency_p50_ms": p50_ms,
            "targets_met": {
                "abstention_ge_90": abstention_rate >= 0.90,
                "zero_hallucinations": halluc_free_rate == 1.0,
                "text_latency_p50_lt_2000ms": p50_ms < 2000.0,
            },
        },
        "cases": rows,
    }


async def run_compare_benchmark(
    mode: str = "live",
    client: SarvamClient | None = None,
    index_cache: dict[str, FilingIndex] | None = None,
) -> dict[str, Any]:
    """Score cross-company side-by-side comparison accuracy, citations, and grounding."""
    cases = json.loads(COMPARE_PATH.read_text(encoding="utf-8"))
    sarvam = client or SarvamClient()
    if mode == "live" and not sarvam.is_configured:
        raise RuntimeError("Cannot run --mode live without SARVAM_API_KEY in environment.")

    use_live = mode == "live"
    eval_client = sarvam if use_live else SarvamClient(api_key="")
    all_fids = [fid for c in cases for fid in c["filing_ids"]]
    indices = await _load_indices(all_fids, use_live, eval_client, index_cache)

    rows: list[dict[str, Any]] = []
    latencies: list[float] = []

    for case in cases:
        res = await compare_filings(
            indices,
            case["filing_ids"],
            case["question"],
            language_code="en-IN",
            top_k_per_filing=4,
            client=eval_client,
            offline_fallback=not use_live,
        )
        num_eval = score_numeric_accuracy(res.answer, case["expected_numbers"])
        per_filing_recalls: list[float] = []
        for fid, exp_pages in case["expected_pages_by_filing"].items():
            cited = res.citations_by_filing.get(fid, [])
            per_filing_recalls.append(score_citation_recall(cited, exp_pages))
        cite_recall = round(statistics.mean(per_filing_recalls), 4) if per_filing_recalls else 1.0
        latencies.append(res.latency_ms)

        rows.append(
            {
                "id": case["id"],
                "companies": case["companies"],
                "numeric_accuracy": num_eval["score"],
                "missing_numbers": num_eval["missing"],
                "citation_recall": cite_recall,
                "citations_by_filing": res.citations_by_filing,
                "hallucination_free": bool(res.grounding.get("hallucination_free", True)),
                "ungrounded_numbers": res.grounding.get("ungrounded_numbers", []),
                "latency_ms": res.latency_ms,
                "model": res.model,
            }
        )

    avg_num = round(statistics.mean(r["numeric_accuracy"] for r in rows), 4)
    avg_cite = round(statistics.mean(r["citation_recall"] for r in rows), 4)
    halluc_free_rate = round(sum(1 for r in rows if r["hallucination_free"]) / len(rows), 4)
    p50_ms = round(statistics.median(latencies), 1)

    return {
        "mode": mode,
        "total_cases": len(rows),
        "summary": {
            "numeric_accuracy": avg_num,
            "citation_recall": avg_cite,
            "hallucination_free_rate": halluc_free_rate,
            "latency_p50_ms": p50_ms,
            "targets_met": {
                "numeric_accuracy_ge_90": avg_num >= 0.90,
                "citation_recall_ge_90": avg_cite >= 0.90,
                "zero_hallucinations": halluc_free_rate == 1.0,
                "text_latency_p50_lt_2000ms": p50_ms < 2000.0,
            },
        },
        "cases": rows,
    }


async def run_voice_roundtrip_eval(
    client: SarvamClient | None = None,
    index_cache: dict[str, FilingIndex] | None = None,
) -> dict[str, Any]:
    """Live end-to-end Bulbul TTS -> Saaras v4 STT -> Sarvam 105B -> Bulbul TTS round-trip."""
    sarvam = client or SarvamClient()
    if not sarvam.is_configured:
        raise RuntimeError("SARVAM_API_KEY is required for live voice round-trip eval.")

    indices = await _load_indices(["reliance_q2_fy27"], True, sarvam, index_cache)
    user_query = "Q2 FY27 mein Reliance Industries ka gross revenue aur net profit kitna tha?"
    synth_q = await sarvam.text_to_speech(user_query, language_code="hi-IN")
    query_wav = sarvam.decode_audio(synth_q.audio_base64)

    t0 = time.perf_counter()
    stt = await sarvam.speech_to_text(
        query_wav,
        filename="query.wav",
        content_type="audio/wav",
        language_code="hi-IN",
        mode="codemix",
    )
    qa = await answer_question(
        indices["reliance_q2_fy27"],
        stt.transcript,
        language_code="hi-IN",
        top_k=4,
        client=sarvam,
        offline_fallback=False,
    )
    ans_tts = await sarvam.text_to_speech(qa.spoken_summary, language_code="hi-IN")
    total_ms = round((time.perf_counter() - t0) * 1000, 1)

    ans_wav = sarvam.decode_audio(ans_tts.audio_base64)
    with wave.open(io.BytesIO(ans_wav), "rb") as wf:
        sample_rate = wf.getframerate()
        channels = wf.getnchannels()
        duration_s = round(wf.getnframes() / float(sample_rate), 2)

    num_eval = score_numeric_accuracy(qa.answer, [362268, 29550])
    cited_pages = [c.page for c in qa.citations]
    cite_recall = score_citation_recall(cited_pages, [1, 2])
    return {
        "input_query": user_query,
        "setup_query_tts_ms": synth_q.latency_ms,
        "stt_transcript": stt.transcript,
        "detected_language": stt.language_code,
        "spoken_summary": qa.spoken_summary,
        "numeric_accuracy": num_eval["score"],
        "citation_recall": cite_recall,
        "matched_numbers": num_eval["matched"],
        "missing_numbers": num_eval["missing"],
        "hallucination_free": qa.grounding.get("hallucination_free", True),
        "cited_pages": cited_pages,
        "latency_ms": {
            "stt_ms": stt.latency_ms,
            "rag_105b_ms": qa.latency_ms,
            "tts_ms": ans_tts.latency_ms,
            "total_roundtrip_ms": total_ms,
        },
        "audio_verification": {
            "valid_wav": True,
            "bytes": len(ans_wav),
            "sample_rate_hz": sample_rate,
            "channels": channels,
            "duration_s": duration_s,
        },
        "targets_met": {
            "numeric_accuracy_ge_90": num_eval["score"] >= 0.90,
            "citation_recall_ge_90": cite_recall >= 0.90,
            "zero_hallucinations": bool(qa.grounding.get("hallucination_free", True)),
            "voice_roundtrip_lt_4000ms": total_ms < 4000.0,
        },
    }


def print_markdown_table(report: dict[str, Any]) -> None:
    s = report["summary"]
    print(f"\n### 1. Golden 15-Q Eval Report (mode={report['mode']})\n")
    print("| ID | Company | Numeric Acc | Citation Recall | Hallucination-Free | Latency (ms) |")
    print("| --- | --- | ---: | ---: | :---: | ---: |")
    for r in report["cases"]:
        hf = "PASS" if r["hallucination_free"] else "FAIL"
        print(
            f"| {r['id']} | {r['company']} | {r['numeric_accuracy']*100:.1f}% | "
            f"{r['citation_recall']*100:.1f}% | {hf} | {r['latency_ms']:.1f} |"
        )
    print(
        f"\n**Summary:** Numeric Acc = **{s['numeric_accuracy']*100:.1f}%** | "
        f"Citation Recall = **{s['citation_recall']*100:.1f}%** | "
        f"Hallucination-Free = **{s['hallucination_free_rate']*100:.1f}%** | "
        f"p50 = **{s['latency_p50_ms']} ms**\n"
    )


def print_multilingual_table(report: dict[str, Any]) -> None:
    s = report["summary"]
    print(f"\n### 2. Multilingual 10-Q Eval Report (mode={report['mode']})\n")
    print("| ID | Language | Numeric Acc | Citation Recall | Hallucination-Free | Words | Latency (ms) |")
    print("| --- | --- | ---: | ---: | :---: | ---: | ---: |")
    for r in report["cases"]:
        hf = "PASS" if r["hallucination_free"] else "FAIL"
        print(
            f"| {r['id']} | {r['language']} | {r['numeric_accuracy']*100:.1f}% | "
            f"{r['citation_recall']*100:.1f}% | {hf} | {r['spoken_words']} | {r['latency_ms']:.1f} |"
        )
    print(
        f"\n**Summary:** Numeric Acc = **{s['numeric_accuracy']*100:.1f}%** | "
        f"Citation Recall = **{s['citation_recall']*100:.1f}%** | "
        f"Hallucination-Free = **{s['hallucination_free_rate']*100:.1f}%** | "
        f"p50 = **{s['latency_p50_ms']} ms**\n"
    )


def print_adversarial_table(report: dict[str, Any]) -> None:
    s = report["summary"]
    print(f"\n### 3. Adversarial / Unanswerable 10-Q Eval Report (mode={report['mode']})\n")
    print("| ID | Company | Category | Abstained | Hallucination-Free | Latency (ms) |")
    print("| --- | --- | --- | :---: | :---: | ---: |")
    for r in report["cases"]:
        ab = "PASS" if r["abstained"] else "FAIL"
        hf = "PASS" if r["hallucination_free"] else "FAIL"
        print(f"| {r['id']} | {r['company']} | {r['category']} | {ab} | {hf} | {r['latency_ms']:.1f} |")
    print(
        f"\n**Summary:** Abstention = **{s['abstention_rate']*100:.1f}%** | "
        f"Hallucination-Free = **{s['hallucination_free_rate']*100:.1f}%** | "
        f"p50 = **{s['latency_p50_ms']} ms**\n"
    )


def print_compare_table(report: dict[str, Any]) -> None:
    s = report["summary"]
    print(f"\n### 4. Cross-Company Comparison 5-Q Eval Report (mode={report['mode']})\n")
    print("| ID | Companies | Numeric Acc | Citation Recall | Hallucination-Free | Latency (ms) |")
    print("| --- | --- | ---: | ---: | :---: | ---: |")
    for r in report["cases"]:
        hf = "PASS" if r["hallucination_free"] else "FAIL"
        comps = " vs ".join(r["companies"])
        print(
            f"| {r['id']} | {comps} | {r['numeric_accuracy']*100:.1f}% | "
            f"{r['citation_recall']*100:.1f}% | {hf} | {r['latency_ms']:.1f} |"
        )
    print(
        f"\n**Summary:** Numeric Acc = **{s['numeric_accuracy']*100:.1f}%** | "
        f"Citation Recall = **{s['citation_recall']*100:.1f}%** | "
        f"Hallucination-Free = **{s['hallucination_free_rate']*100:.1f}%** | "
        f"p50 = **{s['latency_p50_ms']} ms**\n"
    )


async def _run_selected_suites(mode: str, suite: str) -> dict[str, Any]:
    client = SarvamClient()
    index_cache: dict[str, FilingIndex] = {}
    combined: dict[str, Any] = {
        "mode": mode,
        "suite": suite,
        "suites": {},
    }

    if suite in {"golden", "all"}:
        golden = await run_benchmark(mode=mode, client=client, index_cache=index_cache)
        print_markdown_table(golden)
        combined["suites"]["golden"] = golden

    if suite in {"multilingual", "all"}:
        ml = await run_multilingual_benchmark(mode=mode, client=client, index_cache=index_cache)
        print_multilingual_table(ml)
        (ROOT_DIR / "evals" / "latest_multilingual_report.json").write_text(
            json.dumps(ml, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        combined["suites"]["multilingual"] = ml

    if suite in {"adversarial", "all"}:
        adv = await run_adversarial_benchmark(mode=mode, client=client, index_cache=index_cache)
        print_adversarial_table(adv)
        (ROOT_DIR / "evals" / "latest_adversarial_report.json").write_text(
            json.dumps(adv, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        combined["suites"]["adversarial"] = adv

    if suite in {"compare", "all"}:
        cmp_rep = await run_compare_benchmark(mode=mode, client=client, index_cache=index_cache)
        print_compare_table(cmp_rep)
        (ROOT_DIR / "evals" / "latest_compare_report.json").write_text(
            json.dumps(cmp_rep, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        combined["suites"]["compare"] = cmp_rep

    if suite in {"voice", "all"}:
        if mode == "live":
            voice = await run_voice_roundtrip_eval(client=client, index_cache=index_cache)
            print("\n### 5. Live Voice Round-Trip Report\n")
            print(json.dumps(voice, indent=2, ensure_ascii=False))
            (ROOT_DIR / "evals" / "latest_voice_report.json").write_text(
                json.dumps(voice, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            combined["suites"]["voice"] = voice
        else:
            print("\nSkipping voice round-trip in dry-run mode (requires live Saaras v4 + Bulbul).\n")

    all_passed = True
    suite_targets: dict[str, Any] = {}
    for name, rep in combined["suites"].items():
        targets = rep.get("summary", {}).get("targets_met") or rep.get("targets_met") or {}
        suite_targets[name] = targets
        if targets and not all(targets.values()):
            all_passed = False

    combined["all_targets_met"] = all_passed
    combined["targets_summary"] = suite_targets
    REPORT_PATH.write_text(json.dumps(combined, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return combined


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Bharat Stock Co-Pilot 5-suite financial & voice evals.")
    parser.add_argument("--mode", choices=["dry-run", "live"], default="dry-run")
    parser.add_argument(
        "--suite",
        choices=["golden", "multilingual", "adversarial", "compare", "voice", "all"],
        default="golden",
    )
    args = parser.parse_args()
    combined = asyncio.run(_run_selected_suites(args.mode, args.suite))
    print(f"\nCombined report written to {REPORT_PATH} | all_targets_met={combined['all_targets_met']}")


if __name__ == "__main__":
    main()
