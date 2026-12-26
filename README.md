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

## Judge Quickstart (30 seconds)

Open the live demo: [https://bhav-hackathon-demo.bbw52vdp2vvqw.ap-south-1.cs.amazonlightsail.com/](https://bhav-hackathon-demo.bbw52vdp2vvqw.ap-south-1.cs.amazonlightsail.com/)

0. **1-Click Pre-Buy Money Check Scorecard (`Save More Money` track):** In the workspace, click **Pre-Buy Money Check · 4-Point + Prism** to get a 4-point verdict (**Revenue/Growth Trend**, **Margin Direction**, **Balance Sheet / Asset Quality**, **Biggest Red Flag / Watch-Out**) with green/amber/red badges, clickable PDF citations, and a live **Sarvam Prism** verification badge — in any of 10 Indian languages + English. All 11 Sarvam AI products (including **Sarvam Cowork Deep Research Memo**) are 1-click accessible.
1. **Cited Hinglish Q&A with PDF page jump:** Click **Try HDFC Hinglish Demo**. Bhav answers in Hindi that HDFC Bank's Q2 FY27 standalone NII was ₹346.2 bn and PAT ₹195.1 bn, cited to **[Page 4]**. Click the citation to jump to the exact rendered PDF page in the inspector.
2. **Sub-second Visual Chart Read:** In the workspace, click **Visual Chart Read · Gemma 4** (above the sample questions). The PDF Page Inspector opens the cited page and **Token Factory Gemma 4** reads its charts and tables in seconds.
3. **Live Talk to Bhav voice call:** Click **Talk to Bhav · Live Voice Call** to jump to the **Talk to Bhav** voice widget (Sarvam Voice Agents), then tap it to start a live multilingual earnings call grounded in the 5 Q2 FY27 filings.

## Try Bhav in 60 Seconds

1. **Pick a filing (or drop in any PDF):** Choose any of the 5 bundled Q2 FY27 Nifty 50 filings (**Reliance Industries**, **HDFC Bank**, **ICICI Bank**, **Bharti Airtel**, **Wipro**) or upload your own corporate PDF.
2. **Run a pre-buy check or ask in your language:** Switch to any of **10 Indian languages + English**, ask by text or voice (mic for **Saaras**, or **Dictate a question** to review before asking), or open the **Audit** tab for a fast **Pre-Buy Check** (**Sarvam Prism**) and a full **Deep Research Memo** (**Sarvam Cowork**).
3. **Talk to the live earnings analyst:** In the workspace, use **Talk to Bhav — Live Earnings Voice Analyst** (**Sarvam Voice Agents**) to have a spoken conversation grounded in the 5 Q2 FY27 filings, in Indian languages with mid-call switching (3-minute call cap).
4. **Verify every number & listen in your language:** Click any inline `[Page N]` citation to inspect the exact rendered PDF page side by side with **Sarvam Vision** tables, then generate or **Dub** a 60-second spoken brief (**Bulbul** + **Content Studio**).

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

| # | Sarvam Product | What the investor gets | Why it belongs in Bhav |
| :---: | --- | --- | --- |
| 1 | **Sarvam Vision (Document AI)** | The cited PDF page, with tables intact | Indian earnings PDFs are multi-column and table-heavy. Vision turns them into page-indexed Markdown so every later answer can point at the exact page. |
| 2 | **Sarvam 105B** | Grounded answers, follow-ups, red flags, comparisons, and the 60-second brief | Reads the retrieved pages, answers in the chosen language, cites `[Page N]`, and refuses figures the filing does not state. |
| 3 | **Saaras** | Ask by speaking | Retail investors often mix Hindi and English. Saaras codemix speech-to-text turns that spoken question into the query Bhav answers aloud. |
| 4 | **Dictate** | A formatted question you can check before asking | Dictation writes numbers and market terms (FY27, EBITDA, GNPA, NIM) cleanly into the composer, then waits for Ask instead of firing immediately. |
| 5 | **Bulbul** | Spoken answers and 60-second briefs in 10 Indian languages + English | A pre-buy check is easier to hear on a phone than to read as a dense filing. |
| 6 | **Mayura / Sarvam Translate** | Translate an answer or brief into another language | After a Hindi answer, one control translates it to English, Tamil, Odia, or any other supported language, while the original page citations stay visible. |
| 7 | **Token Factory** (`gemma4` multimodal chart/table analysis + `embeddinggemma-2` semantic retrieval) | A visual read of any cited page, plus better page retrieval on long filings | **Analyze Visuals · Gemma 4** in the PDF Page Inspector sends the rendered page image to the open-weight `gemma4` model on `POST /v2/chat/completions`, which explains the page's charts, tables, and headline figures in the selected language. Separately, `embeddinggemma-2` vectors are blended with keyword retrieval, so a vernacular or paraphrased question can still land on the right page of a long filing. |
| 8 | **Sarvam Prism** | A fast pre-buy check: tone, risk level, caution, and source pages | Before reading every red flag, Prism scores whether the filing reads bullish, how severe the risk looks, and whether the footnotes deserve a pause. |
| 9 | **Content Studio** | The earnings brief dubbed into another Indian language, with subtitles | One grounded brief can be heard in a second language without rewriting it, which is the point of a vernacular research desk. |
| 10 | **Sarvam Cowork (Managed Agents)** | A structured **Deep Research Memo** (thesis, financial highlights, bull/bear risks, and next-quarter watchpoints) | A pre-buy decision needs more than a single Q&A — Cowork synthesizes multi-angle filing research with inline `[Page N]` citations into one investor-ready memo. |
| 11 | **Sarvam Voice Agents (Samvaad)** | A live spoken conversation with the **Bhav Earnings Analyst** via **Talk to Bhav** in the workspace | Some investors would rather talk than type. The embedded Sarvam voice agent holds a real-time call grounded in a knowledge base of the 5 Q2 FY27 Nifty 50 filings, supports Indian languages with mid-call switching, and caps each call at 3 minutes. Its API key stays on the server behind a rate-limited proxy (`/api/sarvam/`). |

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

## Verified eval benchmarks

Evaluated live against 98 pages of official Q2 FY27 filings for **HDFC Bank**, **Reliance Industries**, and **Wipro**.

| Suite | Cases | Result |
| --- | ---: | --- |
| Golden financial Q&A | 15 | **100.0% numeric accuracy, 100.0% citation recall**, 1597.5 ms p50 |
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
