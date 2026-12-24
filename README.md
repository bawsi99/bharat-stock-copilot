# Bharat Stock Co-Pilot

> **Vernacular Indian Equities & Concall AI Terminal** — built autonomously with Grok Bot for the **Sarvam Year-End Hackathon (Dec 25–30, 2026)**.

Ask hard numeric questions about NSE/BSE earnings releases and investor presentations by voice or text in **Hindi, Hinglish, Tamil, Telugu, Kannada, or English** — and inspect every cited PDF page, extracted Markdown table, red flag, cross-company comparison, and 60-second vernacular audio brief in one dark-mode investor workspace.

## Key Features
- **Bloomberg / Zerodha Kite-Inspired Investor Terminal UI:** Dark-mode financial workspace with tabular-nums KPIs, live **Headline KPI Snapshot Strip** (clickable to jump straight to source pages), and a live **Sarvam Stack Telemetry Bar** showing real-time model latencies.
- **Live Split-Pane Cited Page Inspector:** Clicking any `[Page X]` or `[Company, Page X]` citation pill anywhere in the app loads the exact rendered PDF page PNG (`pdftoppm`, disk-cached) with smooth zoom controls and a **PDF Page | Side-by-Side | Vision MD** toggle to verify Sarvam Vision's extracted Markdown tables directly against the original page.
- **Ask & Voice Q&A:** Interactive chat + browser microphone recording (`MediaRecorder` → Saaras v4 STT → Sarvam 105B → Bulbul TTS) with zero-hallucination numeric grounding and strict adversarial refusal when a metric, quarter, or company is absent from the filing.
- **60-Second Vernacular Earnings Audio Brief:** One-click spoken executive summary with animated canvas waveform visualizer, playback speed toggle (`1x` / `1.25x` / `1.5x`), and one-click `.wav` download.
- **Earnings Red-Flag & Guidance Scanner:** Extracts 4–5 concrete, number-backed watch-outs and guidance shifts with `HIGH` / `MEDIUM` / `WATCH` severity badges and exact page citations.
- **Cross-Company Comparison:** Side-by-side grounded comparison across 2–3 Nifty 50 filings with Markdown tables and clickable per-company page citations.
- **Drag-and-Drop PDF Upload:** Upload any NSE/BSE quarterly release or concall PDF (`POST /api/upload`), parsed via Sarvam Vision (with PyMuPDF fallback) and immediately queryable.

## Sarvam AI Stack (4 Flagship Products Integrated)
| Layer | Sarvam Product | API Endpoint | Role in Bharat Stock Co-Pilot |
| --- | --- | --- | --- |
| Document Parsing | **Sarvam Vision** (Document AI) | `POST /doc-ai/v1/job/parse` | Parses dense Indian quarterly PDFs, infographics & financial tables into page-indexed Markdown chunks (cached on disk) |
| Grounded Reasoning | **Sarvam 105B** | `POST /v2/chat/completions` | Strict citation-enforcing RAG Q&A, Red-Flag Scanner, Cross-Company Comparison, and 60s brief generation (`reasoning_effort="none"`, `temperature=0.0`) |
| Voice Input (STT) | **Saaras v4** | `POST /speech-to-text` | Transcribes Indian vernacular & Hinglish (`codemix`) investor voice queries |
| Voice Output (TTS) | **Bulbul** (`bulbul:v4-flash`) | `POST /text-to-speech` | Speaks concise cited answers & 60s vernacular earnings briefs |

## 5-Suite Live Eval Scorecard (Verified on Real Nifty 50 Q2 FY27 Filings)
Evaluated across 98 pages of official Q2 FY27 investor-relations PDFs for **Wipro**, **Reliance Industries**, and **HDFC Bank** (`data/sample_filings/`) via `python evals/run_evals.py --mode live --suite all` (`all_targets_met = True`):

| Benchmark Suite | Cases | Primary Metric | Citation Recall | Hallucination-Free | Latency | Status |
| --- | ---: | ---: | ---: | ---: | ---: | :---: |
| **1. Golden Financial Q&A** | 15 | **93.3%** Numeric Acc | **100.0%** | **100.0%** | **850.7 ms** p50 | PASS |
| **2. Vernacular (HI/Hinglish/TA/TE/KN)** | 10 | **100.0%** Numeric Acc | **90.0%** | **100.0%** | **922.8 ms** p50 | PASS |
| **3. Adversarial / Unanswerable** | 10 | **100.0%** Clean Abstention | — | **100.0%** | **863.1 ms** p50 | PASS |
| **4. Cross-Company Comparison** | 5 | **100.0%** Numeric Acc | **100.0%** | **100.0%** | **1,823.4 ms** p50 | PASS |
| **5. Live Voice Round-Trip** | 1 | **100.0%** Numeric Acc | **100.0%** | **100.0%** | **3,528.3 ms** total (STT 1126 + LLM 755 + TTS 1648 ms) | PASS |

- **Targets:** Numeric Accuracy `>= 90%`, Citation Recall `>= 90%`, Adversarial Abstention `>= 90%`, Hallucination-Free `100%`, Text p50 `< 2,000 ms`, Voice Round-Trip `< 4,000 ms`.
- **Offline Test Suite:** `pytest -v` — **8/8 passing** (ingestion, hybrid retrieval, grounding & abstention helpers, UI, KPIs, page text & PNG rendering, adversarial refusal, compare, red flags, audio brief, and PDF upload).

## Architecture
```
PDF Filing (BSE/NSE) ──► Sarvam Vision (/doc-ai/v1/job/parse) [disk-cached, PyMuPDF fallback]
                                │
                                ▼
             Page-Indexed Chunks + Clean Markdown Tables + pdftoppm PNG Cache
                                │
Voice Query ──► Saaras v4 ──► Hybrid BM25 + Vernacular Financial-Term Retriever
                                │
                                ▼
             Sarvam 105B (Ask · Compare · Red Flags · Audio Brief · Adversarial Guardrail)
                                │
                                ▼
             Post-Generation Numeric Grounding & Abstention Verifier
                                │
                                ▼
             Bulbul TTS ──► Split-Pane Terminal UI + Clickable PDF Page Inspector
```

## Quickstart
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# Add your SARVAM_API_KEY from https://indus.sarvam.ai

# Run the FastAPI server + Investor Terminal UI (http://localhost:8000)
uvicorn backend.main:app --reload

# Run offline unit & API integration tests
pytest -v

# Run all 5 eval suites (golden, multilingual, adversarial, compare, voice)
python evals/run_evals.py --mode dry-run --suite all
python evals/run_evals.py --mode live --suite all
```
