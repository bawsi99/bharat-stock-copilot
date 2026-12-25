# Bhav

> **Voice-first Indian filings AI** — ask Indian annual reports and earnings filings anything by voice or text, and get grounded, spoken answers with exact page citations.

<p align="center">
  <a href="https://bhav-hackathon-demo.bbw52vdp2vvqw.ap-south-1.cs.amazonlightsail.com/"><strong>▶ Try the live Bhav demo</strong></a>
</p>

<p align="center">
  <a href="https://bhav-hackathon-demo.bbw52vdp2vvqw.ap-south-1.cs.amazonlightsail.com/"><img alt="Live demo" src="https://img.shields.io/badge/Live%20Demo-Bhav%20on%20AWS%20Mumbai-d8b36a?style=for-the-badge"></a>
  <a href="https://github.com/bawsi99/bharat-stock-copilot"><img alt="GitHub" src="https://img.shields.io/badge/GitHub-bawsi99%2Fbharat--stock--copilot-181717?style=for-the-badge&logo=github"></a>
</p>

**Live demo:** [https://bhav-hackathon-demo.bbw52vdp2vvqw.ap-south-1.cs.amazonlightsail.com/](https://bhav-hackathon-demo.bbw52vdp2vvqw.ap-south-1.cs.amazonlightsail.com/)

Bhav is a vernacular research terminal for Indian equities. Ask hard numeric questions about NSE/BSE earnings releases, investor presentations, and annual reports in **10 Indian languages + English (11 total)**, by voice or text, and inspect every cited PDF page, extracted table, red flag, cross-company comparison, and 60-second executive audio brief in one workspace.

Built for the **Sarvam AI Year-End Hackathon (Dec 25–30, 2026)** by Aaryan Manawat.

> **2027 Money & Financial Discipline Resolution (*"Read the filing before you buy"*):** Built for both Sarvam's **New Year Resolution (Money)** and **Open Initiative** tracks — Bhav turns dense Indian earnings releases into a 60-second pre-buy discipline check in your own language, with multi-turn follow-ups and clickable PDF page citations.

## Screenshots

| Homepage | Research workspace |
| :---: | :---: |
| ![Bhav homepage](docs/screenshots/bhav_homepage.png) | ![Bhav workspace answering a Hinglish HDFC Bank question with the cited PDF page](docs/screenshots/bhav_workspace_hdfc_citation.png) |

<p align="center">
  <img alt="Bhav mobile view answering a Hinglish question with page citations" src="docs/screenshots/bhav_mobile_hinglish.png" width="320">
</p>

*Mobile-first workspace: a Hinglish question about HDFC Bank's Q2 FY27 standalone PAT, answered in Hindi with clickable page citations.*

## What Bhav does

- **Cited Q&A with a live PDF page inspector.** Every answer carries inline `[Page N]` citations; clicking one opens the exact rendered filing page next to Sarvam Vision's extracted Markdown.
- **Voice in, voice out (`/api/transcribe` + `/api/ask` + `/api/voice-ask`).** Apple-style composer microphone button captures browser/mobile audio (WebM/OGG/WAV, auto-normalized via `ffmpeg` to 16kHz mono WAV) → Saaras codemix STT transcription into the composer → grounded Sarvam 105B answer → Bulbul spoken reply.
- **60-second Executive Audio Briefs.** One-click spoken earnings summary in the selected language, with waveform playback, speed control, and WAV download.
- **Red-Flag Scanner.** Surfaces concrete, number-backed risks and guidance shifts with severity labels and page citations.
- **Cross-Company Comparison.** Side-by-side grounded comparison across filings with per-company page citations.
- **Headline KPI strip.** Clickable filing KPIs that jump straight to the source page.
- **Strict refusal guardrails.** Questions about unstated figures, future quarters, or other companies are refused instead of guessed.
- **Upload any filing.** Drop in a new PDF and query it immediately.
- **Zero-credit public demo.** Frequently requested samples are served from a curated response cache, with per-IP and global rate limits on live Sarvam calls.

## Sarvam AI Products Used (9 Integrated)

| # | Sarvam Product | API Endpoint | Role in Bhav |
| :---: | --- | --- | --- |
| 1 | **Sarvam 105B** | `POST /v2/chat/completions` | Grounded financial Q&A, Red-Flag Scanner, Cross-Company Comparison, and Executive Audio Brief generation with strict inline `[Page N]` citations |
| 2 | **Sarvam Vision (Document AI)** | `POST /doc-ai/v1/job/parse` | Layout-aware parsing of Indian annual reports and earnings filings into page-indexed Markdown, preserving multi-column tables and footnotes |
| 3 | **Saaras** | `POST /speech-to-text` | Multilingual Indian speech-to-text for live Hinglish and regional-language voice queries (`/api/transcribe`, `/api/voice-ask`) |
| 4 | **Bulbul** | `POST /text-to-speech` | Natural spoken answers and 60-second Executive Audio Briefs in the selected Indian language |
| 5 | **Mayura / Sarvam Translate** | `POST /translate` (`mayura:v1`) | One-click formal financial translation of answers, KPI summaries, and briefings across all 10 Indian languages and English (`/api/translate`) |
| 6 | **Dictate** | `POST /v2/dictate` | Punctuated financial voice dictation with Indian market keyterm vocabulary (`FY27`, `EBITDA`, `GNPA`, `NIM`, `Nifty 50`, company names) via `/api/dictate` |
| 7 | **Token Factory** | `POST /v2/embeddings` (`embeddinggemma-2`) | 768-dim semantic chunk embeddings blended with BM25 for accurate page retrieval across long 45–300 page filings |
| 8 | **Sarvam Prism** | `POST /v2/systemone` (`sarvam-prism`) | Calibrated System-1 pre-buy decision triage scoring earnings tone, red-flag risk severity, and footnote caution probabilities (`/api/prism-triage`) |
| 9 | **Content Studio** | `POST /dubbing/jobs` | Voice-cloned multi-language dubbing and SRT subtitle generation for executive earnings briefs across Indian languages (`/api/dub`) |

## 10 Indian Languages (+ English — 11 Total)

| # | Language | Code | Native Script |
| :---: | --- | --- | --- |
| 1 | Hindi / Hinglish | `hi-IN` | हिन्दी |
| 2 | Tamil | `ta-IN` | தமிழ் |
| 3 | Telugu | `te-IN` | తెలుగు |
| 4 | Kannada | `kn-IN` | ಕನ್ನಡ |
| 5 | Bengali | `bn-IN` | বাংলা |
| 6 | Marathi | `mr-IN` | मराठी |
| 7 | Gujarati | `gu-IN` | ગુજરાતી |
| 8 | Malayalam | `ml-IN` | മലയാളം |
| 9 | Punjabi | `pa-IN` | ਪੰਜਾਬੀ |
| 10 | Odia | `od-IN` | ଓଡ଼ିଆ |
| + | English (India) | `en-IN` | English |

The language selector applies to typed Q&A, voice Q&A, red-flag scans, comparisons, and audio briefs. Answers are generated in the chosen language while keeping filing numbers and currency units intact.

## Architecture

```mermaid
flowchart LR
    PDF["PDF filing<br/>(BSE / NSE)"] --> VIS["Sarvam Vision<br/>Document AI"]
    VIS --> IDX["Page-indexed chunks<br/>+ Markdown tables"]
    MIC["Voice query<br/>(composer mic · WebM/OGG/WAV)"] --> CONV["ffmpeg 16kHz WAV<br/>(/api/transcribe)"]
    CONV --> STT["Saaras STT<br/>(codemix + auto-detect)"]
    STT --> RAG["Hybrid retrieval<br/>(BM25 + vernacular finance terms)"]
    TEXT["Typed query"] --> RAG
    IDX --> RAG
    RAG --> LLM["Sarvam 105B<br/>grounded answer + citations"]
    LLM --> VER["Numeric grounding<br/>& abstention verifier"]
    VER --> TTS["Bulbul TTS"]
    VER --> UI["Bhav UI<br/>answer + cited pages"]
    TTS --> UI
```

```
PDF Filing (BSE/NSE) ──► Sarvam Vision (/doc-ai/v1/job/parse) [disk-cached, PyMuPDF fallback]
                                │
                                ▼
             Page-Indexed Chunks + Clean Markdown Tables + pdftoppm PNG Cache
                                │
Voice Query (WebM/OGG/WAV) ──► /api/transcribe (ffmpeg → Saaras STT) ──► Hybrid BM25 + Vernacular Financial-Term Retriever
                                │
                                ▼
             Sarvam 105B (Ask · Compare · Red Flags · Audio Brief · Adversarial Guardrail)
                                │
                                ▼
             Post-Generation Numeric Grounding & Abstention Verifier
                                │
                                ▼
             Bulbul TTS ──► Split-Pane UI + Clickable PDF Page Inspector
```

## 5 bundled Nifty 50 Q2 FY27 filings (instant load)

All 5 official Q2 FY27 (quarter ended September 30, 2026) corporate filings are pre-parsed with **Sarvam Vision** and ship with headline KPI snapshots, pre-rendered PDF page images, and pre-warmed demo responses:

| # | Company | Ticker | Sector | Filing |
| :---: | --- | --- | --- | --- |
| 1 | **Reliance Industries** | `NSE: RELIANCE` | Conglomerate · O2C · Retail · Digital | Q2 FY27 Consolidated Financial Results |
| 2 | **HDFC Bank** | `NSE: HDFCBANK` | Private Sector Banking | Q2 FY27 Financial Results |
| 3 | **ICICI Bank** | `NSE: ICICIBANK` | Private Sector Banking | Q2 FY27 Performance Review News Release |
| 4 | **Bharti Airtel** | `NSE: BHARTIARTL` | Telecom · Digital · Africa | Q2 FY27 Consolidated Media Release |
| 5 | **Wipro** | `NSE: WIPRO` | IT Services | Q2 FY27 Consolidated Financial Results |

## Verified eval benchmarks

Evaluated live against 98 pages of official Q2 FY27 filings for **HDFC Bank**, **Reliance Industries**, and **Wipro**.

| Suite | Cases | Result |
| --- | ---: | --- |
| Golden financial Q&A | 15 | 93.3% numeric accuracy, 100% citation recall, 850.7 ms p50 |
| Vernacular Q&A | 10 | 100% numeric accuracy, 90% citation recall |
| Adversarial / unanswerable | 10 | 100% clean abstention |
| Cross-company comparison | 5 | 100% numeric accuracy and citation recall |
| Live voice round-trip | 1 | 3.53 s end-to-end (STT 1.13 s + LLM 0.75 s + TTS 1.65 s) |
| **Total** | **41** | **0 hallucinations across all 41 live cases** |

- **851 ms** median text answer latency.
- **3.53 s** end-to-end voice round-trip.
- **100% pytest passing** for the offline test suite.

## Quickstart

### Local

```bash
git clone https://github.com/bawsi99/bharat-stock-copilot.git
cd bharat-stock-copilot
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# Add SARVAM_API_KEY to .env for live model calls.
# Without a key, Bhav still serves the UI and curated cached demo answers.

uvicorn backend.main:app --reload --port 8000
# Open http://localhost:8000
```

Install `poppler-utils` for cited PDF page rendering (`pdftoppm`) and `ffmpeg` for browser WebM/OGG voice-to-WAV normalization.

### Docker

```bash
docker build -t bhav .
docker run --rm -p 7860:7860 -e SARVAM_API_KEY="$SARVAM_API_KEY" bhav
# Open http://localhost:7860
```

### Tests and evals

```bash
pytest -v
python evals/run_evals.py --mode dry-run --suite all
python evals/run_evals.py --mode live --suite all
```

## Project layout

```
backend/        FastAPI routes, ingestion, retrieval, Sarvam client, demo cache, rate limits
frontend/       Bhav UI (HTML, CSS, JavaScript, 3D homepage)
data/           Sample Nifty 50 filings, cached Vision indexes, demo response cache
docs/screenshots/  UI screenshots used in this README
evals/          Evaluation datasets and latest benchmark reports
tests/          Offline pytest suite
```
