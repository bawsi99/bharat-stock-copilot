# Objectives & Evals — Bharat Stock Co-Pilot

**Hackathon:** Sarvam Year-End Hackathon (Dec 25–30, 2026)  
**Builder:** Aaryan Manawat (`bawsi99`), building autonomously with Grok Bot  
**Product:** Vernacular Indian Equities & Concall Co-Pilot powered by **Sarvam Vision**, **Sarvam 105B**, **Saaras v4**, and **Bulbul**.

---

## Track 1: Product, Technical & Leaderboard Objectives

### Objective 1 — Financial Extraction & Grounding (`Sarvam Vision` + `Sarvam 105B`)
- **Goal:** Retail investors can ask hard numeric questions over real BSE/NSE earnings releases & presentations and receive exact, cited answers with zero hallucinated figures.
- **Target Evals (`evals/golden_qa.json` — 15 verified questions across 3 real Nifty 50 Q2 FY27 PDFs: Wipro, Reliance Industries, HDFC Bank):**
  - **Exact Numeric Accuracy:** **>= 90%** (within ±0.5% rounding tolerance across all expected figures per question).
  - **Page-Citation Recall:** **>= 90%** (retrieved & cited page numbers match the verified source PDF pages).
  - **Hallucinated Figures Rate:** **0%** (strict grounding prompt + post-generation numeric verification against retrieved context; refuses to invent numbers not present in the filing).

### Objective 2 — Vernacular & Hinglish Voice Q&A Quality (`Saaras v4` + `Sarvam 105B` + `Bulbul`)
- **Goal:** Spoken questions in Hindi, Hinglish, Tamil, Telugu, and Kannada return natural, investor-friendly spoken answers in the user's chosen language without losing numeric precision.
- **Target Evals (`evals/multilingual_cases.json` — 10 queries across 5 languages):**
  - **Faithfulness & Numeric Preservation:** **>= 90%** exact numbers preserved across language translation/generation.
  - **Native-Language Naturalness:** **>= 90%** rubric pass (conversational phrasing, proper Indian numbering/currency conventions like ₹ crore / ₹ billion, concise <= 90 words for spoken delivery).

### Objective 3 — Interactive Voice & Text Latency
- **Goal:** Live demo feels snappy enough for real-time voice conversation.
- **Target Evals (measured per request in `backend/sarvam_client.py` & `evals/run_evals.py`):**
  - **Text Q&A (`/api/ask`) p50 latency:** **< 2.0s**
  - **Voice Q&A (`/api/voice-ask`: Saaras v4 STT -> Hybrid RAG -> Sarvam 105B -> Bulbul TTS) p50 time-to-first-audio:** **< 4.0s**

### Objective 4 — Hackathon Leaderboard 100/100 (10% of Final Score) + Judge Review (90%)
| Category | Max Pts | Execution Plan |
| --- | ---: | --- |
| Sarvam Products Used | 30 | 4 products visibly integrated in public repo: **Sarvam Vision** (`/doc-ai/v1/job/parse`), **Sarvam 105B** (`/v2/chat/completions`), **Saaras v4** (`/speech-to-text`), **Bulbul** (`/text-to-speech`) |
| Progress Updates | 25 | Daily structured progress updates submitted via hackathon form using `aaryanmanawat99@gmail.com` |
| Social Posts | 20 | 2+ X posts tagging `@SarvamAI`, `@SarvamForDevs`, and `#SarvamYearEndHackathon` |
| Build Streak | 15 | Public commits on `bawsi99/bharat-stock-copilot` every day Dec 25–29 (5/5 days) |
| Feedback Form | 10 | Detailed developer feedback submitted before Dec 30 deadline |
| **Total** | **100** | **Target: 100/100 leaderboard + top judge score** |

---

## Track 2: Social Media / X Growth Objectives & Evals

### Objective — High-Signal Build-in-Public Reach (Dec 25–30)
- **Goal:** Maximize reach, impressions, likes, replies, reposts, and profile clicks across the 5-day build-in-public sprint ("human sets the financial evals, Grok Bot executes the autonomous build-and-eval loop") while securing the full **20/20 leaderboard social points** (`@SarvamAI`, `@SarvamForDevs`, `#SarvamYearEndHackathon`).
- **Cadence:**
  - **Day 1 (Dec 25):** Kickoff post + clean FY 2025–26/27 architecture graphic announcing the eval-driven autonomous build.
  - **Days 2–4 (Dec 26–28):** 1 high-signal daily update — short 15-second Hindi/Tamil voice Q&A clips, side-by-side eval scorecards (before/after prompt & RAG tuning), and real latency/accuracy numbers.
  - **Day 5 (Dec 29–30):** Final 2-minute demo video + launch thread with public GitHub link and full eval report.

### Social Evals & Iteration Loop
- **Measurement Windows:** Pull post metrics via X API at **6 hours** and **24 hours** post-publish.
- **Tracked Metrics per Post:**
  - **Impressions** (reach)
  - **Engagement Rate** = `(likes + replies + reposts) / impressions` (target **>= 3.0%**)
  - **Profile Clicks & Repo Visits** (conversion)
  - **Qualitative Replies** (questions from builders, Indian fintech folks, and Sarvam team)
- **Hook-Format Optimization:** Test and compare three hook archetypes across Days 1–4 and double down on the winner for Day 5 launch:
  1. *Problem-first hook* ("95% of Indian retail investors don't speak Wall Street English, yet every NSE/BSE filing is a 45-page English PDF...")
  2. *Live 15s vernacular audio demo clip* (asking Reliance/HDFC Q2 FY27 earnings a tough question in Hinglish/Tamil and hearing an instant cited reply)
  3. *Side-by-side eval scorecard* (real 15-question Nifty 50 numeric accuracy & citation recall table from `evals/latest_report.json`)

---

## Confidentiality & Compliance Guardrail
- Any preview/beta TTS model details received via the Beta Testers track email are kept strictly out of the public repo and public X posts (configured only via local `.env` `SARVAM_TTS_MODEL`, referred to publicly only as "Sarvam's latest TTS model" if used).
