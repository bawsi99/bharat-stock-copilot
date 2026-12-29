# Bhav

> **Voice-first Indian filings AI** — ask Indian annual reports and earnings filings anything by voice or text, and get grounded, spoken answers with exact page citations.

<p align="center">
  <a href="https://bhav-hackathon-demo.bbw52vdp2vvqw.ap-south-1.cs.amazonlightsail.com/"><strong>▶ Try the Live Demo</strong></a>
  &nbsp;·&nbsp;
  <a href="https://youtu.be/y5IowzKWwgM"><strong>🎬 Watch the 2-Minute Demo (720p)</strong></a>
</p>

<p align="center">
  <a href="https://bhav-hackathon-demo.bbw52vdp2vvqw.ap-south-1.cs.amazonlightsail.com/"><img alt="Live demo" src="https://img.shields.io/badge/Live%20Demo-Bhav%20on%20AWS%20Mumbai-d8b36a?style=for-the-badge"></a>
  <a href="https://youtu.be/y5IowzKWwgM"><img alt="2-minute demo video (720p)" src="https://img.shields.io/badge/Demo%20Video-720p%20on%20YouTube-ff0000?style=for-the-badge&logo=youtube&logoColor=white"></a>
  <a href="https://github.com/bawsi99/bharat-stock-copilot"><img alt="GitHub" src="https://img.shields.io/badge/GitHub-bawsi99%2Fbharat--stock--copilot-181717?style=for-the-badge&logo=github"></a>
</p>

**Live demo:** [https://bhav-hackathon-demo.bbw52vdp2vvqw.ap-south-1.cs.amazonlightsail.com/](https://bhav-hackathon-demo.bbw52vdp2vvqw.ap-south-1.cs.amazonlightsail.com/) &nbsp;|&nbsp; **2-minute demo (720p):** [https://youtu.be/y5IowzKWwgM](https://youtu.be/y5IowzKWwgM) &nbsp;|&nbsp; **Launch video:** [https://youtu.be/k-WLKwlmxBU](https://youtu.be/k-WLKwlmxBU)

Bhav is a vernacular research terminal for Indian equities. Ask hard numeric questions about NSE/BSE earnings releases, investor presentations, and annual reports in **10 Indian languages + English (11 total)**, by voice or text, and inspect every cited PDF page, extracted table, red flag, cross-company comparison, and 60-second executive audio brief in one workspace.

Built for the **Sarvam AI Year-End Hackathon (Dec 25–30, 2026)** by Aaryan Manawat.

The problem is simple: investors get stock tips on WhatsApp and social media, but checking those claims means digging through long, mostly English company filings. Bhav lets you pick a language, search a company or upload a filing, and ask a question by voice or text. It answers with links to the exact PDF pages, reads the answer aloud, and can compare companies or check a tip.

**Contents:** [What Bhav does](#what-bhav-does) · [Sarvam AI products used](#sarvam-ai-products-used-11-integrated) · [Run locally or with Docker](#quickstart) · [Known limits](#known-limits--measured-benchmarks) · [Release notes](#release-notes)

> **2027 Money Resolution — *"Never buy a stock without checking the actual filing first."*** (*Read the filing before you buy.*) Built for Sarvam's **Save More Money** and **Open Initiative** tracks — Bhav turns 300-page BSE/NSE releases into a 60-second pre-buy discipline check in your own Indian language, backed by clickable PDF page citations and guardrails that check figures against the cited pages.

## 60-Second Judge Quickstart

Open the live demo: [https://bhav-hackathon-demo.bbw52vdp2vvqw.ap-south-1.cs.amazonlightsail.com/](https://bhav-hackathon-demo.bbw52vdp2vvqw.ap-south-1.cs.amazonlightsail.com/)

1. **Search any NSE/BSE stock:** type a company name, NSE symbol, or 6-digit BSE code (e.g. `INFY`, `500209`, `ZOMATO`) in the workspace search box. The whole workspace switches to that company: quote, latest BSE filing PDF, cited Q&A, and concall.
2. **Before You Buy — click `Before you buy`**: opens HDFC Bank Q2 FY27 and auto-loads the 4-point scorecard (Growth, Margins, Balance Sheet, Biggest Watch-Out) with **Sarvam Prism** checks, clickable `[Page N]` citations, an interactive **"I plan to invest ₹___"** box, **Hear summary** (Bulbul TTS), **Save card (PNG)**, and the expandable **"How we checked this"** trace.
3. **Check a Tip — click `Check a tip`** (or the **Check a tip** tab): tap any preset WhatsApp forward (e.g. *"HDFC Bank PAT jumped 20% YoY"* → stamped **FALSE**, actual +4.7% YoY / ₹19,510 cr on **Page 4**), listen with **Hear summary**, or export a crisp 1080×1350 WhatsApp verdict card via **Save card (PNG)**.
4. **Full Brief, Benchmarks & Live Voice**: open **Red Flags → Full Brief** (**Sarvam Cowork**), open **Benchmarks & Known Limits** in the homepage footer for measured benchmark results and known limits, or tap **Talk to Bhav** (**Sarvam Voice Agents**) for a live multilingual call.

## Try Bhav in 60 Seconds

1. **Pick a filing (or drop in any PDF):** Choose any of the 5 bundled Q2 FY27 Nifty 50 filings (**Reliance Industries**, **HDFC Bank**, **ICICI Bank**, **Bharti Airtel**, **Wipro**) or upload your own corporate PDF.
2. **Run a pre-buy check or ask in your language:** Switch to any of **10 Indian languages + English**, ask by text or voice (mic for **Saaras**, or **Dictate a question** to review before asking), or use the **Before you buy** quick check (**Sarvam Prism**) and a full **Deep Research Memo** (**Sarvam Cowork**).
3. **Talk to the live earnings analyst:** In the workspace, use **Talk to Bhav — Live Earnings Voice Analyst** (**Sarvam Voice Agents**) to have a spoken conversation grounded in the 5 Q2 FY27 filings, in Indian languages with mid-call switching (3-minute call cap).
4. **Verify every number & listen in your language:** Click any inline `[Page N]` citation to inspect the exact rendered PDF page side by side with **Sarvam Vision** tables, then generate or **Dub** a 60-second spoken brief (**Bulbul** + **Content Studio**).

## Product Walkthrough (Desktop & Mobile)

| 11-language-first landing (Desktop 1440×900) | Hindi Before You Buy scorecard + page-cited PDF inspector (Desktop 1440×900) |
| :---: | :---: |
| ![Bhav v12.2 landing page with the native-script picker for all 11 languages](docs/screenshots/v122-landing-11-languages-desktop.png) | ![Hindi Before You Buy scorecard beside the cited HDFC Bank PDF page 3](docs/screenshots/v122-hindi-scorecard-pdf-desktop.png) |

| Unified 5,738 NSE/BSE search — instant Nifty 50 filings (Desktop) | Hindi mobile workspace (390×844) |
| :---: | :---: |
| ![Unified stock search showing instant Nifty 50 filings and the 5,738 NSE/BSE company hint](docs/screenshots/v122-search-unified-desktop.png) | <img alt="Bhav Hindi workspace on a 390px phone" src="docs/screenshots/v122-mobile-hindi-workspace.png" width="280"> |

| Check a Tip (`FALSE` Stamp + Page 4 Proof + Save PNG) | HDFC Bank vs. ICICI Bank Compare (Aligned `₹ crore`) |
| :---: | :---: |
| ![Check a tip FALSE stamp with HDFC Bank Page 4 citation](docs/screenshots/tip-check-false.png) | ![Aligned HDFC Bank vs ICICI Bank Q2 FY27 comparison in ₹ crore](docs/screenshots/compare-hdfc-icici.png) |

| Live Concall Translator — TCS latest BSE earnings-call transcript translated to Hindi (Desktop) | Live NSE Price Strip — `Live NSE (Upstox)` badge (Desktop) |
| :---: | :---: |
| ![Live concall translator fetching the latest TCS earnings call transcript from BSE India and translating it to Hindi, with the Live NSE (Upstox) TCS price](docs/screenshots/concall-translator-desktop.png) | ![Live NSE price strip for HDFC Bank with the Live NSE (Upstox) freshness badge](docs/screenshots/price-strip-desktop.png) |

## What Bhav does

- **Cited Q&A with a live PDF page inspector.** Every answer carries inline `[Page N]` citations; clicking one opens the exact rendered filing page next to Sarvam Vision's extracted Markdown.
- **Voice in, voice out.** The composer microphone asks by voice: Saaras transcribes a Hinglish or Indian-language question, Sarvam 105B answers from the filing, and Bulbul speaks the reply. **Dictate a question** is the careful alternative: Sarvam Dictate writes the spoken question into the box with formatted numbers and financial terms, so you can review it before pressing Ask.
- **60-second Executive Audio Briefs.** One-click spoken earnings summary in the selected language, with waveform playback, speed control, and WAV download.
- **Red-Flag Scanner.** Surfaces concrete, number-backed risks and guidance shifts with severity labels and page citations.
- **Cross-Company Comparison.** Side-by-side grounded comparison across filings with per-company page citations.
- **Headline KPI strip.** Clickable filing KPIs that jump straight to the source page.
- **Strict refusal guardrails.** Questions about unstated figures, future quarters, or other companies are refused instead of guessed.
- **Upload any filing.** Drop in a new PDF and query it immediately.
- **Zero-credit public demo.** Frequently requested samples are served from a curated response cache, with per-IP and global rate limits on live Sarvam calls.

## Sarvam AI Products Used (11 Integrated)

Each product does a job a retail investor actually has. None of them is a hidden API checkbox.

| # | Sarvam Product | What the investor gets | Exact Code Location |
| :---: | --- | --- | --- |
| 1 | **Document Intelligence** (Sarvam Vision) | Multi-column PDF tables & page-indexed Markdown | [`backend/ingest.py`](backend/ingest.py) (`ingest_pdf`) & [`backend/sarvam_client.py`](backend/sarvam_client.py) (`parse_document_vision`) |
| 2 | **Sarvam-105B** (`sarvam-105b`) | Grounded Ask, Claim Check, Money Check Scorecard, Compare, Red Flags, Audio Brief | [`backend/sarvam_client.py`](backend/sarvam_client.py) (`chat_completion`) & [`backend/rag.py`](backend/rag.py) (`answer_question`, `verify_claim_against_filing`, `generate_money_check_scorecard`, `compare_filings`) |
| 3 | **Saaras STT** (`saaras:v4`) | Ask by speaking in Hinglish or 10 Indian languages | [`backend/sarvam_client.py`](backend/sarvam_client.py) (`speech_to_text`) & [`backend/main.py`](backend/main.py) (`/api/transcribe`, `/api/voice-ask`) |
| 4 | **Dictate** | Formatted financial dictation (FY27, EBITDA, GNPA) you review before Ask | [`backend/sarvam_client.py`](backend/sarvam_client.py) (`dictate_audio`) & [`backend/main.py`](backend/main.py) (`/api/transcribe?mode=dictate`) |
| 5 | **Bulbul TTS** (`bulbul:v3`) | Spoken answers & 60-second briefs in 10 Indian languages + English | [`backend/sarvam_client.py`](backend/sarvam_client.py) (`text_to_speech`) & [`backend/main.py`](backend/main.py) (`/api/audio-brief`, `/api/ask`) |
| 6 | **Mayura Translate** (`mayura:v1`) | 1-click translation of any answer or brief while preserving page citations | [`backend/sarvam_client.py`](backend/sarvam_client.py) (`translate_text`) & [`backend/main.py`](backend/main.py) (`/api/translate`) |
| 7 | **Token Factory (Gemma 4 Vision)** (`gemma4` + `embeddinggemma-2`) | Multimodal visual chart/table reading on rendered PDF pages + hybrid semantic retrieval | [`backend/sarvam_client.py`](backend/sarvam_client.py) (`token_factory_analyze_page_image`, `embed_documents`) & [`backend/main.py`](backend/main.py) (`/api/page-visual`) |
| 8 | **Prism** (Sarvam Prism) | Reliability, earnings tone, and risk-level verification badge on every Money Check & Claim Check | [`backend/sarvam_client.py`](backend/sarvam_client.py) (`create_decision`) & [`backend/rag.py`](backend/rag.py) (`score_filing_prism`) |
| 9 | **Content Studio** | Dubs the 60-second spoken brief into another Indian language with subtitles | [`backend/sarvam_client.py`](backend/sarvam_client.py) (`create_dubbing_job`, `upload_dubbing_media`, `start_dubbing_job`, `get_dubbing_status`) & [`backend/main.py`](backend/main.py) (`POST /api/dub`, status via `GET /api/dub/{job_id}`) |
| 10 | **Cowork** (Sarvam Cowork Managed Agents) | Structured **Deep Research Memo** (thesis, highlights, bull/bear risks, watchpoints) | [`backend/sarvam_client.py`](backend/sarvam_client.py) (`run_cowork_memo`) & [`backend/main.py`](backend/main.py) (`/api/cowork-memo`) |
| 11 | **Samvaad Voice Agents** | Live spoken **Talk to Bhav** earnings call grounded in the 5 Q2 FY27 filings | [`backend/main.py`](backend/main.py) (`/api/voice-agent/config`, `/api/sarvam/`) & [`frontend/app.js`](frontend/app.js) (`initVoiceAgent`) |

Sarvam's Transliteration API also converts Latin-script words into the selected Indian script before Bulbul speaks. Bundled filings reuse previously parsed Sarvam Vision indexes from disk; new PDFs use Sarvam Vision when a key is configured, with PyMuPDF as a fallback.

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
    IDX --> EMB["Token Factory<br/>embeddinggemma-2 + BM25"]
    PDF --> TFV["Token Factory<br/>gemma4 visual page analysis"]
    RAG --> EMB
    EMB --> LLM["Sarvam 105B<br/>grounded answer + citations"]
    CONV --> DICT["Dictate<br/>formatted dictation, review before Ask"]
    DICT --> RAG
    LLM --> VER["Numeric grounding<br/>& abstention verifier"]
    VER --> TTS["Bulbul TTS"]
    VER --> MAY["Mayura Translate"]
    VER --> PRISM["Sarvam Prism<br/>pre-buy check"]
    RAG --> COWORK["Sarvam Cowork<br/>Deep Research Memo agent"]
    TTS --> DUB["Content Studio<br/>dubbed brief + subtitles"]
    VER --> UI["Bhav UI<br/>answer + cited pages"]
    TTS --> UI
    MAY --> UI
    PRISM --> UI
    COWORK --> UI
    KB["Voice Agent knowledge base<br/>5 Q2 FY27 filings"] --> VA["Sarvam Voice Agents<br/>Bhav Earnings Analyst live call"]
    VA --> UI
    DUB --> UI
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

## Live Concall Translator & Live NSE Market Data (v11)

- **Concall Live (`GET /api/concall/samples`, `POST /api/concall/translate`):** Translate 1-click Q2 FY27 earnings call excerpts (HDFC Bank, Reliance, ICICI Bank), live browser mic recordings, or uploaded audio clips (`.wav`, `.mp3`, `.webm`, `.m4a`, `.ogg`, up to 10 MB) into 10 Indian languages via **Saaras → Sarvam Translate → Sarvam 105B → Filing Verifier → Bulbul** (`bulbul:v3`), with side-by-side transcripts, clickable `[p.N]` citations, and 1-click spoken takeaways.
- **Unified NSE + BSE Instrument Master (`GET /api/instruments/search?q=...`):** **5,738 companies** built from the Upstox instrument master (`NSE_EQ` + `BSE_EQ` merged by ISIN): 3,266 NSE-listed, 5,017 BSE-listed, 2,545 on both, and 2,472 BSE-only smallcaps/microcaps. Instant typeahead (~11–13 ms) by company name, NSE symbol, 6-digit BSE scrip code, `.BO` suffix, or renamed-ticker alias (`ZOMATO → ETERNAL`, `TATAMOTORS → TMPV`, `LTI`/`LTIM → LTM`, `HDFC → HDFCBANK`).
- **NSE + BSE Quotes (`GET /api/market/{symbol_or_filing_id}`):** Broker quotes from **Zerodha Kite → Upstox**, with Yahoo Finance only as a last-resort fallback. Quotes are labelled honestly by exchange and session: `Live NSE (Upstox)` / `Live BSE (Upstox)` during market hours (Mon–Fri 9:15–15:30 IST) and `NSE (Last close · 24 Dec)` / `BSE (Last close · 24 Dec)` outside market hours and on weekends. The quote powers the workspace price strip and the estimated share count in **Before you buy** (`I plan to invest ₹1,00,000`).
- **On-Demand BSE Filing Indexing (`POST /api/filings/index-live/{symbol}`):** Searching any NSE/BSE company switches the whole workspace to that stock (no leftover context from the previous company), downloads its latest BSE results PDF, indexes it on demand with a bounded 20-stock LRU cache, and answers cited questions with clickable `[Page N]` links into the PDF inspector. Companies with no downloadable BSE PDF show a clear upload prompt.
- **Live BSE Concall Transcripts (`GET /api/concall/live/{symbol}`, `POST /api/concall/live/{symbol}/translate`, `GET /api/announcements/live/{symbol}`):** Fetches the latest real earnings-call transcript PDF from BSE announcements for any mapped company, strips exchange cover letters, detects 1-page BSE cover letters (e.g. Maruti Suzuki) and falls back to the company's own transcript PDF, then translates management commentary side by side into 10 Indian languages.

## Known Limits & Measured Benchmarks

### Measured Benchmark Results (41 Live Sarvam AI Cases)

Evaluated across 108 pages of official Q2 FY27 Nifty 50 filings (**HDFC Bank**, **ICICI Bank**, **Bharti Airtel**, **Reliance Industries**, and **Wipro**), plus an offline automated regression suite:

| Suite | Cases | Measured Result |
| --- | ---: | --- |
| Golden financial Q&A | 15 | 15/15 numeric match, 15/15 citation recall (1,597.5 ms p50) |
| Vernacular Q&A (Indian languages) | 10 | 10/10 numeric match, 9/10 citation recall |
| Adversarial / unanswerable refusal | 10 | 10/10 clean abstention |
| Cross-company comparison | 5 | 5/5 numeric match and citation recall |
| Live voice round-trip (Saaras + 105B + Bulbul) | 1 | 3.53 s end-to-end (STT 1.13 s + LLM 0.75 s + TTS 1.65 s) |
| **Total live benchmark cases** | **41** | **0 ungrounded figures detected across the 41 measured cases** |

- **Median text latency:** 851 ms across live cached/uncached runs.
- **Deterministic rule shown in every result:** *"Every number must appear on the cited page, or Bhav refuses."* (including exact Indian `₹ crore ↔ ₹ billion` unit equivalence where `1 billion = 100 crore`).

### Measured Results

| Measure | Result |
| --- | --- |
| Automated offline pytest suite | 688 passing pytest tests, 0 failures (`pytest -q`) |
| Unified NSE + BSE instrument master | 5,738 companies (3,266 NSE · 5,017 BSE · 2,472 BSE-only) |
| Typeahead search latency | ~11–13 ms per query |
| Grounding on the curated live benchmark set | 0 ungrounded figures across 41 measured cases |
| Languages | 10 Indian languages + English |
| Sarvam products wired into real user actions | 11 |

### Honest Limits & What Bhav Cannot Do Yet

- **Concall Translator works on post-call transcripts, not live audio.** It translates published BSE / company earnings-call transcript PDFs after the call; it does not stream or translate audio from a call while it is in progress.
- **Live ticks only during market hours.** Zerodha Kite / Upstox live quotes are active Mon–Fri 9:15–15:30 IST. Outside market hours, on weekends, and on exchange holidays, Bhav shows the honest last close with its date instead of a "Live" badge.
- **Voice Agent (Samvaad) scope.** *Talk to Bhav* is grounded in the 5 curated Q2 FY27 filings, each call is capped at 3 minutes, and the public demo has a daily global quota.
- **Some microcaps have no downloadable BSE PDF.** When BSE has no results PDF for a company, cited Q&A is unavailable for it until you upload the filing with **+ Upload PDF**.
- **Cover-letter filings.** Some companies file only a BSE cover letter that points to their website; Bhav flags this and tries the company's own transcript, but cannot always recover the full transcript.

### Known Limits (Honest Disclosures)

- **Not investment advice:** Bhav is a pre-buy filing verification tool, not a SEBI-registered investment advisor. Every verdict and watch-out links directly to the original PDF page so investors can verify before acting.
- **Chart-only totals & scanned image PDFs:** If a figure exists only inside an unlabelled bar chart or a low-DPI scanned image PDF, text retrieval can miss it unless you trigger **Analyze Visuals · Gemma 4** on that page in the PDF Inspector.
- **Public demo rate limits:** To keep the live AWS demo responsive and within budget, bundled filing scorecards and preset stock-tip checks serve from an instant zero-quota cache, while custom live Sarvam calls are capped per IP and globally per day.
- **Vernacular nuance:** Native-script financial terminology across 10 Indian languages can occasionally simplify footnote qualifiers — always click the `[Page N]` chip when checking legal contingencies or accounting restatements.

## Quickstart

### Local

Prerequisites: Python 3.12 (the version used by the Dockerfile), Git, `poppler-utils`, and `ffmpeg`. On Debian or Ubuntu, install the system packages with:

```bash
sudo apt-get update
sudo apt-get install -y poppler-utils ffmpeg
```

Then set up and start the app:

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

`poppler-utils` renders cited PDF pages with `pdftoppm`, and `ffmpeg` converts browser voice recordings to WAV. The backend loads `.env` automatically. Never commit your real `.env` file.

### Configuration

| Variable | Purpose |
| --- | --- |
| `SARVAM_API_KEY` | Enables live Sarvam calls. Optional for browsing the UI and curated cached demo answers. |
| `SARVAM_CHAT_MODEL`, `SARVAM_STT_MODEL`, `SARVAM_TTS_MODEL`, `SARVAM_TTS_SPEAKER` | Optional model and speaker overrides. Defaults are `sarvam-105b`, `saaras:v4`, `bulbul:v3`, and `shubh`. |
| `SARVAM_VOICE_AGENT_API_KEY`, `SARVAM_VOICE_AGENT_APP_ID`, `SARVAM_VOICE_AGENT_ORG_ID`, `SARVAM_VOICE_AGENT_WORKSPACE_ID` | Optional credentials and IDs for your own Sarvam Voice Agent, needed for live **Talk to Bhav** calls. |
| `UPSTOX_ACCESS_TOKEN` | Optional Upstox market quotes. |
| `KITE_API_KEY`, `KITE_ACCESS_TOKEN` | Optional Zerodha Kite market quotes. |

Without market-data credentials, Bhav falls back to Yahoo Finance for quotes. Keep all credentials in your local environment or `.env`; don't commit them.

### Docker

```bash
docker build -t bhav .
docker run --rm -p 7860:7860 -e SARVAM_API_KEY="$SARVAM_API_KEY" bhav
# Open http://localhost:7860

# Or pass all the variables from your local .env:
docker run --rm -p 7860:7860 --env-file .env bhav
```

### Tests and benchmarks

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
evals/          Benchmark datasets and latest benchmark reports
tests/          Offline pytest suite
```

## Release notes

### New in v13.4 — Compare accuracy and plain-language wording
- **Compare YoY rows:** a "Return on assets YoY growth" or "Capital adequacy ratio YoY growth" cell no longer repeats profit growth. Such a cell is kept only when that metric's own YoY change is printed in the filing; otherwise it reads "Not disclosed in excerpt".
- **Net NPA consistency:** HDFC Bank Net NPA shows the precise 0.37% [Page 42] in the Compare table, matching the takeaway, instead of the one-decimal 0.40% from the page 18 chart.
- **Plain-language YoY / QoQ:** "down from 3.3% YoY" now reads "down from 3.3% a year earlier" and "On a YoY basis" reads "On a year-on-year basis"; Indian-language "basis" phrases use the adjective form, and the v13.3 doubled-suffix fixes are kept.
- **Hindi and Tamil copy:** the Hindi Before You Buy verdict now says "नजर रखें" (watch), the Hindi Check a Tip text no longer mixes in "Income statement", "growth" or "metric", the repeated Tamil "profit before tax" phrase is collapsed, and an English red-flags summary fallback is spoken in the selected language.

### New in v12.6 — Indic polish and honest retrieval trace
- **Cleaner Indic scorecards:** "excl." / "incl." are expanded to "excluding" / "including" before Mayura, so Hindi, Tamil, and Odia growth lines no longer split into broken sentences, and unmatched doubled closing parentheses such as "(+9.7% YoY))" are removed.
- **Devanagari Hindi red flags:** the cached Hindi HDFC Bank red flags are rewritten in Devanagari with the same figures and page citations, and live Hindi red-flag prompts ask for Devanagari instead of romanized Hinglish.
- **Odia metric labels:** decimal commas and bare translation markers no longer make a correct Odia translation fail the number checks, and a short HDFC metric left in English is shown with a native-script label copied from the verified English numbers. The invented-number guard is unchanged.
- **Hindi Check a Tip:** a parent PAT growth verdict that cites standalone PAT growth of 4.7% YoY [Page 4] also states the verified standalone PAT of ₹ 19,510 करोड़.
- **Honest trace:** "Token Factory Embeddings" appears in the pipeline trace only when embeddinggemma-2 similarity actually reranked retrieved chunks, never on the lexical BM25 fallback.

### New in v12.5 — 11-language-first research workspace
- **11-language-first Stranger Test rebuild:** the landing page opens with a native-script picker for all 11 languages (English + 10 Indian languages, including Odia `od-IN`). The whole UI — landing, workspace, Before You Buy scorecard, citations, and mobile labels — switches instantly on the client, and a question typed in an Indic script is answered in that script.
- **Zero-English-flip Indic audio:** 60-second Hindi and other Indic audio briefs stay in the native script end to end, with Latin/Hinglish finance phrases rewritten before **Bulbul TTS** speaks them.
- **Deterministic numerical-direction verification on Red Flags:** when a red flag says a figure moved "to X from Y" (or "from Y to X"), Bhav checks the direction against the cited page, corrects a reversed verb, and drops the verified stamp if the direction cannot be confirmed.
- **Unified 5,738 NSE + BSE search:** one header search covers company names, NSE symbols, and 6-digit BSE codes, with instant Nifty 50 filings on focus and fuzzy matches while typing. Live stocks show the canonical company name, and quarterly results PDFs are preferred over transcripts.
- **Live Upstox NSE/BSE quotes:** the price strip labels `Live NSE (Upstox)` / `Live BSE (Upstox)` during market hours and shows the dated last close otherwise.
- **Mobile and iPad polish:** Escape closes the voice panel and restores focus, tap targets are at least 44px, Compare shows a localized swipe hint with a sticky first column, Malayalam and Tamil fit a 390px screen, and Back to Research restores the previous scroll position.

### Also in v11.1 — Live Any-Stock BSE/Screener Concall Translator
- **Any NSE/BSE stock, no key needed from the user:** Enter any NSE/BSE symbol (e.g., `TCS`, `INFY`, `ZOMATO` → `ETERNAL`, `HDFCBANK`, `RELIANCE`, `BAJFINANCE`) in the **Concall** tab to fetch the latest real **Earnings Call Transcript PDF** from BSE India's public announcements API (`AttachLive` with automatic `AttachHis` fallback, plus public Screener.in fallback), extract clean management commentary with PyMuPDF, translate side-by-side into **10 Indian languages** via **Sarvam Translate**, synthesize key management takeaways via **Sarvam 105B**, and play 1-click spoken takeaways via **Bulbul v3** — with a direct link to open the original BSE PDF.
