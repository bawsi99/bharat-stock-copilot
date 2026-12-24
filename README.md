# Bharat Stock Co-Pilot

> **Vernacular Indian Equities & Concall AI** — built autonomously with Grok Bot for the **Sarvam Year-End Hackathon (Dec 25–30, 2026)**.

Ask hard numeric questions about NSE/BSE earnings releases and investor presentations by voice or text in **Hindi, Hinglish, Tamil, Telugu, Kannada, or English** — and get strictly grounded, page-cited answers spoken back in seconds.

## Sarvam AI Stack (4 Flagship Products Integrated)
| Layer | Sarvam Product | API Endpoint | Role in Bharat Stock Co-Pilot |
| --- | --- | --- | --- |
| Document Parsing | **Sarvam Vision** (Document AI) | `POST /doc-ai/v1/job/parse` | Parses dense Indian quarterly PDFs, infographics & financial tables into page-indexed Markdown chunks (cached on disk) |
| Grounded Reasoning | **Sarvam 105B** | `POST /v2/chat/completions` | Strict citation-enforcing RAG Q&A (`reasoning_effort="none"`, `temperature=0.0`) + 60s earnings brief generation |
| Voice Input (STT) | **Saaras v4** | `POST /speech-to-text` | Transcribes Indian vernacular & Hinglish (`codemix`) investor voice queries |
| Voice Output (TTS) | **Bulbul** (`bulbul:v4-flash`) | `POST /text-to-speech` | Speaks concise cited answers & 60s vernacular earnings briefs |

## Live Eval Scorecard (Verified on Real Nifty 50 Q2 FY27 Filings)
Evaluated across 98 pages of official Q2 FY27 investor-relations PDFs for **Wipro**, **Reliance Industries**, and **HDFC Bank** (`data/sample_filings/`):

| Benchmark Suite | Metric | Target | Offline Baseline (PyMuPDF) | Live Sarvam Stack | Status |
| --- | --- | ---: | ---: | ---: | :---: |
| **Golden Financial (15 Q&As)** | Exact Numeric Accuracy (±0.5%) | >= 90.0% | 80.0% (HDFC 50%) | **100.0%** (15/15) | PASS |
| **Golden Financial (15 Q&As)** | Page-Citation Recall | >= 90.0% | 93.3% | **100.0%** (15/15) | PASS |
| **Golden Financial (15 Q&As)** | Hallucination-Free Rate | 100.0% | 100.0% | **100.0%** (0 fabricated) | PASS |
| **Golden Financial (15 Q&As)** | Text Q&A p50 Latency | < 2,000 ms | — | **749.8 ms** | PASS |
| **Vernacular (10 cases, 5 langs)** | Numeric Accuracy (HI/Hinglish/TA/TE/KN) | >= 90.0% | — | **100.0%** (10/10) | PASS |
| **Vernacular (10 cases, 5 langs)** | Citation Recall | >= 90.0% | — | **90.0%** (9/10) | PASS |
| **Vernacular (10 cases, 5 langs)** | Hallucination-Free / Concise (<=90w) | 100% / >=90% | — | **100.0% / 100.0%** | PASS |
| **Vernacular (10 cases, 5 langs)** | Text Q&A p50 Latency | < 2,000 ms | — | **835.2 ms** | PASS |
| **Live Voice Round-Trip** | Saaras v4 STT -> 105B RAG -> Bulbul TTS | < 4,000 ms | — | **3,407.7 ms** (923ms + 776ms + 1,709ms) | PASS |
| **Live Voice Round-Trip** | Grounded Numeric Accuracy & WAV Output | 100% | — | **100.0%** (22.05kHz mono WAV, 11.52s) | PASS |

## Architecture
```
PDF Filing (BSE/NSE) ──► Sarvam Vision (/doc-ai/v1/job/parse) [disk-cached, PyMuPDF fallback]
                                │
                                ▼
                  Page-Indexed Chunks + Clean Markdown Tables
                                │
Voice Query ──► Saaras v4 ──► Hybrid BM25 + Vernacular Financial-Term Retriever
                                │
                                ▼
                  Sarvam 105B (Strict Grounding + Page Citations)
                                │
                                ▼
                  Post-Generation Numeric Grounding Verifier
                                │
                                ▼
                  Bulbul TTS ──► Cited Text + Spoken Answer
```

## Objectives & Evals
See [`OBJECTIVES_AND_EVALS.md`](./OBJECTIVES_AND_EVALS.md) for the complete Track 1 (Product/Technical/Leaderboard) and Track 2 (Social Media / X Growth) objectives.

## Quickstart
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# Add your SARVAM_API_KEY from https://indus.sarvam.ai

# Run the FastAPI server + Web UI (http://localhost:8000)
uvicorn backend.main:app --reload

# Run offline tests
pytest -v

# Run financial, vernacular, and voice eval suites
python evals/run_evals.py --mode dry-run
python evals/run_evals.py --mode live --suite all
```
