# Bhav

> **Voice-first Indian filings AI** — ask Indian annual reports and earnings filings anything by voice or text, and get grounded, spoken answers with exact page citations.

<p align="center">
  <a href="https://bhav-hackathon-demo.bbw52vdp2vvqw.ap-south-1.cs.amazonlightsail.com/"><strong>▶ Try the Live Demo</strong></a>
  &nbsp;·&nbsp;
  <a href="https://youtu.be/v-Ikyu2-WM8"><strong>🎬 Watch the Launch Video (1080p)</strong></a>
</p>

<p align="center">
  <a href="https://bhav-hackathon-demo.bbw52vdp2vvqw.ap-south-1.cs.amazonlightsail.com/"><img alt="Live demo" src="https://img.shields.io/badge/Live%20Demo-Bhav%20on%20AWS%20Mumbai-d8b36a?style=for-the-badge"></a>
  <a href="https://youtu.be/v-Ikyu2-WM8"><img alt="Launch video (1080p)" src="https://img.shields.io/badge/Launch%20Video-1080p%20on%20YouTube-ff0000?style=for-the-badge&logo=youtube&logoColor=white"></a>
  <a href="https://github.com/bawsi99/bharat-stock-copilot"><img alt="GitHub" src="https://img.shields.io/badge/GitHub-bawsi99%2Fbharat--stock--copilot-181717?style=for-the-badge&logo=github"></a>
</p>

**Live demo:** [https://bhav-hackathon-demo.bbw52vdp2vvqw.ap-south-1.cs.amazonlightsail.com/](https://bhav-hackathon-demo.bbw52vdp2vvqw.ap-south-1.cs.amazonlightsail.com/) &nbsp;|&nbsp; **Launch video (1080p):** [https://youtu.be/v-Ikyu2-WM8](https://youtu.be/v-Ikyu2-WM8)

Bhav is a vernacular research terminal for Indian equities. Ask hard numeric questions about NSE/BSE earnings releases, investor presentations, and annual reports in **10 Indian languages + English (11 total)**, by voice or text, and inspect every cited PDF page, extracted table, red flag, cross-company comparison, and 60-second executive audio brief in one workspace.

Built for the **Sarvam AI Year-End Hackathon (Dec 25–30, 2026)** by Aaryan Manawat.

> **2027 Money Resolution — *"Never buy a stock without checking the actual filing first."*** (*Read the filing before you buy.*) Built for Sarvam's **New Year Resolution (Money)** and **Open Initiative** tracks — Bhav turns 300-page BSE/NSE releases into a 60-second pre-buy discipline check in your own Indian language, backed by clickable PDF page citations and zero-hallucination guardrails.

### New in v11.1 — Live Any-Stock BSE/Screener Concall Translator
- **Any NSE/BSE stock, zero API keys:** Enter any NSE/BSE symbol (e.g., `TCS`, `INFY`, `ZOMATO` → `ETERNAL`, `HDFCBANK`, `RELIANCE`, `BAJFINANCE`) in the **Concall** tab to fetch the latest real **Earnings Call Transcript PDF** from BSE India's public announcements API (`AttachLive` with automatic `AttachHis` fallback, plus public Screener.in fallback), extract clean management commentary with PyMuPDF, translate side-by-side into **10 Indian languages** via **Sarvam Translate**, synthesize key management takeaways via **Sarvam 105B**, and play 1-click spoken takeaways via **Bulbul v3** — with a direct link to open the original BSE PDF.

## 60-Second Judge Quickstart

Open the live demo: [https://bhav-hackathon-demo.bbw52vdp2vvqw.ap-south-1.cs.amazonlightsail.com/](https://bhav-hackathon-demo.bbw52vdp2vvqw.ap-south-1.cs.amazonlightsail.com/)

1. **Guided Walkthrough — click `90s tour →`** (on the hero or workspace top bar): runs a 4-step walkthrough (Before you buy scorecard → Check a tip → Clickable PDF Page 4 Inspector → Hindi Spoken Brief & Live Voice) with zero mic, login, or live-quota friction.
2. **Before You Buy — click `Before you buy`**: opens HDFC Bank Q2 FY27 and auto-loads the 4-point scorecard (Growth, Margins, Balance Sheet, Biggest Watch-Out) with **Sarvam Prism** checks, clickable `[Page N]` citations, an interactive **"I plan to invest ₹___"** box, **Hear summary** (Bulbul TTS), **Save card (PNG)**, and the expandable **"How we checked this"** trace.
3. **Check a Tip — click `Check a tip`** (or the **Check a tip** tab): tap any preset WhatsApp forward (e.g. *"HDFC Bank PAT jumped 20% YoY"* → stamped **FALSE**, actual +4.7% YoY / ₹19,510 cr on **Page 4**), listen with **Hear summary**, or export a crisp 1080×1350 WhatsApp verdict card via **Save card (PNG)**.
4. **Full Brief, Benchmarks & Live Voice**: open **Red Flags → Full Brief** (**Sarvam Cowork**), click **Benchmarks** in the header/footer for measured evals and known limits, or tap **Talk to Bhav** (**Sarvam Voice Agents**) for a live multilingual call.

## Try Bhav in 60 Seconds

1. **Pick a filing (or drop in any PDF):** Choose any of the 5 bundled Q2 FY27 Nifty 50 filings (**Reliance Industries**, **HDFC Bank**, **ICICI Bank**, **Bharti Airtel**, **Wipro**) or upload your own corporate PDF.
2. **Run a pre-buy check or ask in your language:** Switch to any of **10 Indian languages + English**, ask by text or voice (mic for **Saaras**, or **Dictate a question** to review before asking), or open the **Audit** tab for a fast **Pre-Buy Check** (**Sarvam Prism**) and a full **Deep Research Memo** (**Sarvam Cowork**).
3. **Talk to the live earnings analyst:** In the workspace, use **Talk to Bhav — Live Earnings Voice Analyst** (**Sarvam Voice Agents**) to have a spoken conversation grounded in the 5 Q2 FY27 filings, in Indian languages with mid-call switching (3-minute call cap).
4. **Verify every number & listen in your language:** Click any inline `[Page N]` citation to inspect the exact rendered PDF page side by side with **Sarvam Vision** tables, then generate or **Dub** a 60-second spoken brief (**Bulbul** + **Content Studio**).

## Product Walkthrough (Desktop & Mobile)

| Clean Editorial Hero (Desktop 1440×900) | Before You Buy Scorecard + ₹1,00,000 Watch-Out |
| :---: | :---: |
| ![Bhav desktop hero](docs/screenshots/hero-desktop.png) | ![Before you buy scorecard with ₹1,00,000 watch-out and How we checked this trace](docs/screenshots/scorecard-desktop.png) |

| Check a Tip (`FALSE` Stamp + Page 4 Proof + Save PNG) | HDFC Bank vs. ICICI Bank Compare (Aligned `₹ crore`) |
| :---: | :---: |
| ![Check a tip FALSE stamp with HDFC Bank Page 4 citation](docs/screenshots/tip-check-false.png) | ![Aligned HDFC Bank vs ICICI Bank Q2 FY27 comparison in ₹ crore](docs/screenshots/compare-hdfc-icici.png) |

| Mobile Hero (390×844) | Mobile Workspace (390×844) |
| :---: | :---: |
| <img alt="Bhav mobile hero at 390px" src="docs/screenshots/hero-mobile.png" width="280"> | <img alt="Bhav mobile workspace at 390px" src="docs/screenshots/scorecard-mobile.png" width="280"> |

| Live Concall Translator — TCS latest BSE earnings-call transcript translated to Hindi (Desktop) | Live NSE Price Strip — `Live NSE (Upstox)` badge (Desktop) |
| :---: | :---: |
| ![Live concall translator fetching the latest TCS earnings call transcript from BSE India and translating it to Hindi, with the Live NSE (Upstox) TCS price](docs/screenshots/concall-translator-desktop.png) | ![Live NSE price strip for HDFC Bank with the Live NSE (Upstox) freshness badge](docs/screenshots/price-strip-desktop.png) |

| Live Concall Translator (Mobile 390px) | Live NSE Price Strip (Mobile 390px) |
| :---: | :---: |
| <img alt="Live concall translator on mobile showing the TCS BSE transcript translated to Hindi" src="docs/screenshots/concall-translator-mobile.png" width="280"> | <img alt="Live NSE price strip on mobile with the Live NSE (Upstox) badge" src="docs/screenshots/price-strip-mobile.png" width="280"> |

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
| 1 | **Sarvam Vision (Document AI)** | Multi-column PDF tables & page-indexed Markdown | [`backend/ingest.py`](backend/ingest.py) (`ingest_pdf`) & [`backend/sarvam_client.py`](backend/sarvam_client.py) (`parse_document_vision`) |
| 2 | **Sarvam 105B** | Grounded Ask, Claim Check, Money Check Scorecard, Compare, Red Flags, Audio Brief | [`backend/sarvam_client.py`](backend/sarvam_client.py) (`chat_completion`) & [`backend/rag.py`](backend/rag.py) (`answer_question`, `verify_claim_against_filing`, `generate_money_check_scorecard`, `compare_filings`) |
| 3 | **Saaras** | Ask by speaking in Hinglish or 10 Indian languages | [`backend/sarvam_client.py`](backend/sarvam_client.py) (`speech_to_text`) & [`backend/main.py`](backend/main.py) (`/api/transcribe`, `/api/voice-ask`) |
| 4 | **Dictate** | Formatted financial dictation (FY27, EBITDA, GNPA) you review before Ask | [`backend/sarvam_client.py`](backend/sarvam_client.py) (`dictate_audio`) & [`backend/main.py`](backend/main.py) (`/api/transcribe?mode=dictate`) |
| 5 | **Bulbul** | Spoken answers & 60-second briefs in 10 Indian languages + English | [`backend/sarvam_client.py`](backend/sarvam_client.py) (`text_to_speech`) & [`backend/main.py`](backend/main.py) (`/api/audio-brief`, `/api/ask`) |
| 6 | **Mayura / Sarvam Translate** | 1-click translation of any answer or brief while preserving page citations | [`backend/sarvam_client.py`](backend/sarvam_client.py) (`translate_text`) & [`backend/main.py`](backend/main.py) (`/api/translate`) |
| 7 | **Token Factory** (`gemma4` + `embeddinggemma-2`) | Multimodal visual chart/table reading on rendered PDF pages + hybrid semantic retrieval | [`backend/sarvam_client.py`](backend/sarvam_client.py) (`analyze_page_visual`, `embed_documents`) & [`backend/main.py`](backend/main.py) (`/api/page-visual`) |
| 8 | **Sarvam Prism** | Reliability, earnings tone, and risk-level verification badge on every Money Check & Claim Check | [`backend/sarvam_client.py`](backend/sarvam_client.py) (`prism_classify`) & [`backend/rag.py`](backend/rag.py) (`score_filing_prism`) |
| 9 | **Content Studio** | Dubs the 60-second spoken brief into another Indian language with subtitles | [`backend/sarvam_client.py`](backend/sarvam_client.py) (`dub_audio`) & [`backend/main.py`](backend/main.py) (`/api/dub-brief`) |
| 10 | **Sarvam Cowork (Managed Agents)** | Structured **Deep Research Memo** (thesis, highlights, bull/bear risks, watchpoints) | [`backend/sarvam_client.py`](backend/sarvam_client.py) (`run_cowork_research_memo`) & [`backend/main.py`](backend/main.py) (`/api/cowork-memo`) |
| 11 | **Sarvam Voice Agents (Samvaad)** | Live spoken **Talk to Bhav** earnings call grounded in the 5 Q2 FY27 filings | [`backend/main.py`](backend/main.py) (`/api/voice-agent/config`, `/api/sarvam/`) & [`frontend/app.js`](frontend/app.js) (`initVoiceAgent`) |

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
- **Live NSE Market Data (`GET /api/market/{symbol_or_filing_id}`):** Fetches public NSE quotes via Yahoo Finance's v8 chart API (5-minute TTL cache) for all 5 pre-indexed Nifty 50 filings plus any sanitized NSE ticker, powering the workspace **NSE Market Snapshot** strip and exact estimated share counts in **Before you buy** (`I plan to invest ₹1,00,000`).

## Known Limits & Measured Benchmarks

### Measured Evaluation Results (41 Live Sarvam AI Cases)

Evaluated across 108 pages of official Q2 FY27 Nifty 50 filings (**HDFC Bank**, **ICICI Bank**, **Bharti Airtel**, **Reliance Industries**, and **Wipro**), plus an offline automated regression suite:

| Suite | Cases | Measured Result |
| --- | ---: | --- |
| Golden financial Q&A | 15 | 15/15 numeric match, 15/15 citation recall (1,597.5 ms p50) |
| Vernacular Q&A (Indian languages) | 10 | 10/10 numeric match, 9/10 citation recall |
| Adversarial / unanswerable refusal | 10 | 10/10 clean abstention |
| Cross-company comparison | 5 | 5/5 numeric match and citation recall |
| Live voice round-trip (Saaras + 105B + Bulbul) | 1 | 3.53 s end-to-end (STT 1.13 s + LLM 0.75 s + TTS 1.65 s) |
| **Total Live Evals** | **41** | **0 ungrounded figures detected across the 41 measured cases** |

- **Median text latency:** 851 ms across live cached/uncached runs.
- **Deterministic rule shown in every result:** *"Every number must appear on the cited page, or Bhav refuses."* (including exact Indian `₹ crore ↔ ₹ billion` unit equivalence where `1 billion = 100 crore`).

### Known Limits (Honest Disclosures)

- **Not investment advice:** Bhav is a pre-buy filing verification tool, not a SEBI-registered investment advisor. Every verdict and watch-out links directly to the original PDF page so investors can verify before acting.
- **Chart-only totals & scanned image PDFs:** If a figure exists only inside an unlabelled bar chart or a low-DPI scanned image PDF, text retrieval can miss it unless you trigger **Analyze Visuals · Gemma 4** on that page in the PDF Inspector.
- **Public demo rate limits:** To keep the live AWS demo responsive and within budget, bundled filing scorecards and preset stock-tip checks serve from an instant zero-quota cache, while custom live Sarvam calls are capped per IP and globally per day.
- **Vernacular nuance:** Native-script financial terminology across 10 Indian languages can occasionally simplify footnote qualifiers — always click the `[Page N]` chip when checking legal contingencies or accounting restatements.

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
