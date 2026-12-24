# Bharat Stock Co-Pilot

> **Vernacular Indian Equities & Concall AI** — built autonomously with Grok Bot for the **Sarvam Year-End Hackathon (Dec 25–30, 2026)**.

Ask hard numeric questions about NSE/BSE earnings releases and investor presentations by voice or text in **Hindi, Hinglish, Tamil, Telugu, Kannada, or English** — and get strictly grounded, page-cited answers spoken back in seconds.

## Sarvam AI Stack (4 Flagship Products Integrated)
| Layer | Sarvam Product | API Endpoint | Role in Bharat Stock Co-Pilot |
| --- | --- | --- | --- |
| Document Parsing | **Sarvam Vision** (Document AI) | `POST /doc-ai/v1/job/parse` | Parses dense Indian quarterly PDFs & financial tables into page-indexed chunks |
| Grounded Reasoning | **Sarvam 105B** | `POST /v2/chat/completions` | Strict citation-enforcing RAG Q&A + 60s earnings brief generation |
| Voice Input (STT) | **Saaras v4** | `POST /speech-to-text` | Transcribes Indian vernacular & Hinglish (`codemix`) investor voice queries |
| Voice Output (TTS) | **Bulbul** (`bulbul:v4-flash`) | `POST /text-to-speech` | Speaks concise cited answers & 60s vernacular earnings briefs |

## Architecture
```
PDF Filing (BSE/NSE) ──► Sarvam Vision (/doc-ai/v1/job/parse) [PyMuPDF offline fallback]
                                │
                                ▼
                  Page-Indexed Chunks + Markdown Tables
                                │
Voice Query ──► Saaras v4 ──► Hybrid BM25 + Financial-Term Retriever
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

- **15-Question Golden Financial Benchmark (`evals/golden_qa.json`):** 100% real, verified Q2 FY27 figures from official investor-relations PDFs of **Wipro**, **Reliance Industries**, and **HDFC Bank** (`data/sample_filings/`).
- **Targets:** >=90% exact numeric accuracy (±0.5% tolerance), >=90% page-citation recall, 0% hallucinated figures, <2.0s text Q&A p50, <4.0s voice time-to-first-audio p50.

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

# Run financial eval harness (dry-run offline or live with SARVAM_API_KEY)
python evals/run_evals.py --mode dry-run
python evals/run_evals.py --mode live
```
