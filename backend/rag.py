"""Hybrid BM25 + financial-keyword retrieval and strictly grounded Sarvam 105B Q&A."""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from typing import Any

from rank_bm25 import BM25Okapi

from backend.ingest import DocumentChunk, ParsedFiling
from backend.sarvam_client import SUPPORTED_LANGUAGES, SarvamClient

FINANCIAL_TERMS = {
    "revenue", "ebitda", "pat", "profit", "margin", "eps", "income", "nii",
    "nim", "npa", "gnpa", "car", "cet1", "advances", "deposits", "debt",
    "cash", "bookings", "attrition", "guidance", "outlook", "yoy", "qoq",
    "crore", "billion", "million", "rrvl", "jpl", "o2c", "standalone",
    "consolidated", "balance", "sheet", "assets", "liabilities",
}

# Vernacular (Hindi, Tamil, Telugu, Kannada) financial terms -> English filing tokens for BM25
VERNACULAR_FIN_SYNONYMS: dict[str, list[str]] = {
    # Hindi (Devanagari)
    "राजस्व": ["revenue", "gross"],
    "रेवेन्यू": ["revenue", "gross"],
    "आय": ["income", "revenue"],
    "मुनाफा": ["profit", "pat", "net", "income"],
    "लाभ": ["profit", "pat", "net"],
    "मार्जिन": ["margin", "operating"],
    "कर्ज": ["debt", "outstanding"],
    "नकद": ["cash", "equivalents"],
    "डिपॉजिट": ["deposits", "balance", "sheet"],
    "एडवांस": ["advances", "net", "balance", "sheet"],
    "ब्याज": ["interest", "nii", "nim"],
    "बुकिंग": ["bookings", "deal"],
    "रिलायंस": ["reliance", "industries"],
    "रिटेल": ["retail", "rrvl"],
    "विप्रो": ["wipro"],
    "बैंक": ["bank"],
    # Tamil
    "வருவாய்": ["revenue", "gross"],
    "லாபம்": ["profit", "pat", "net", "income"],
    "நிகர": ["net"],
    "வட்டி": ["interest", "nii", "nim"],
    "வருமானம்": ["income", "net"],
    "டெபாசிட்": ["deposits", "balance", "sheet"],
    "அட்வான்ஸ்": ["advances", "net"],
    "மார்ஜின்": ["margin"],
    "விப்ரோ": ["wipro"],
    "ரிலையன்ஸ்": ["reliance"],
    "வங்கி": ["bank"],
    # Telugu
    "ఆదాయం": ["revenue", "income"],
    "లాభం": ["profit", "pat", "net"],
    "మార్జిన్": ["margin", "ebitda"],
    "డిపాజిట్లు": ["deposits", "balance", "sheet"],
    "డిపాజిట్": ["deposits", "balance", "sheet"],
    "అడ్వాన్సులు": ["advances", "net", "balance", "sheet"],
    "అడ్వాన్స్": ["advances", "net"],
    "నెట్": ["net"],
    "సెప్టెంబర్": ["september", "sep"],
    "రిలయన్స్": ["reliance", "industries"],
    "విప్రో": ["wipro"],
    "బ్యాంక్": ["bank"],
    # Kannada
    "ಆದಾಯ": ["revenue", "income"],
    "ಲಾಭ": ["profit", "pat", "net"],
    "ಬುಕಿಂಗ್ಸ್": ["bookings", "total", "large", "deal"],
    "ಡೀಲ್": ["deal", "large", "bookings"],
    "ದೊಡ್ಡ": ["large"],
    "ಒಟ್ಟು": ["total"],
    "ರಿಟೇಲ್": ["retail", "rrvl"],
    "ರಿಲಯನ್ಸ್": ["reliance", "industries"],
    "ವಿಪ್ರೋ": ["wipro"],
    "ಬ್ಯಾಂಕ್": ["bank"],
}

NUMBER_RE = re.compile(r"(?<!\w)(?:₹|\$)?\s*(\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|\d+(?:\.\d+)?)(?!\d)\s*%?")
PAGE_TAG_RE = re.compile(r"\[Page\s+\d+\]", re.IGNORECASE)
FENCE_PREFIX = chr(96) * 3


def _tokenize(text: str) -> list[str]:
    tokens = re.findall(r"[a-z0-9]+(?:\.[0-9]+)?", text.lower())
    for term, expansions in VERNACULAR_FIN_SYNONYMS.items():
        if term in text:
            tokens.extend(expansions)
    return tokens


def extract_numbers(text: str) -> list[float]:
    """Extract numeric values from financial text, normalizing Indian/Western commas."""
    cleaned = PAGE_TAG_RE.sub(" ", text)
    nums: list[float] = []
    for match in NUMBER_RE.finditer(cleaned):
        raw = match.group(1).replace(",", "")
        try:
            nums.append(float(raw))
        except ValueError:
            continue
    return nums


def verify_numeric_grounding(answer: str, context_text: str, tol: float = 0.005) -> dict[str, Any]:
    """Check whether financial figures in the answer appear in the retrieved context."""
    ctx_nums = extract_numbers(context_text)
    ans_nums = extract_numbers(answer)
    ignored = {1.0, 2.0, 3.0, 4.0, 5.0, 12.0, 26.0, 27.0, 30.0, 31.0, 2025.0, 2026.0, 2027.0}
    checked = [n for n in ans_nums if n not in ignored]
    ungrounded: list[float] = []
    for n in checked:
        matched = any(
            abs(n - c) <= max(abs(c) * tol, 0.02)
            for c in ctx_nums
        )
        if not matched:
            ungrounded.append(n)
    return {
        "checked_count": len(checked),
        "ungrounded_numbers": ungrounded,
        "hallucination_free": len(ungrounded) == 0,
    }


@dataclass
class Citation:
    page: int
    chunk_id: str
    score: float
    snippet: str


@dataclass
class AskResponse:
    filing_id: str
    question: str
    language_code: str
    answer: str
    spoken_summary: str
    citations: list[Citation] = field(default_factory=list)
    grounding: dict[str, Any] = field(default_factory=dict)
    latency_ms: float = 0.0
    model: str = "sarvam-105b"


class FilingIndex:
    """In-memory hybrid BM25 + financial-term/position retriever over a ParsedFiling."""

    def __init__(self, filing: ParsedFiling) -> None:
        self.filing = filing
        self.chunks = filing.chunks
        self._corpus_tokens = [
            _tokenize(c.text + "\n" + "\n".join(c.tables_md))
            for c in self.chunks
        ]
        self._bm25 = BM25Okapi(self._corpus_tokens) if self._corpus_tokens else None

    def retrieve(self, query: str, top_k: int = 4) -> list[tuple[DocumentChunk, float]]:
        if not self.chunks or self._bm25 is None:
            return []
        q_tokens = _tokenize(query)
        if not q_tokens:
            return [(c, 1.0) for c in self.chunks[:top_k]]

        bm25_scores = self._bm25.get_scores(q_tokens)
        max_bm25 = float(max(bm25_scores)) if len(bm25_scores) else 1.0
        if max_bm25 <= 0:
            max_bm25 = 1.0

        q_fin = set(q_tokens) & FINANCIAL_TERMS
        scored: list[tuple[DocumentChunk, float]] = []
        for idx, chunk in enumerate(self.chunks):
            c_tokens = set(self._corpus_tokens[idx])
            bm25_norm = float(bm25_scores[idx]) / max_bm25
            fin_overlap = (len(q_fin & c_tokens) / max(1, len(q_fin))) if q_fin else 0.0
            # Financial highlights, P&L, and abridged balance sheets live in the opening pages
            early_page_boost = 0.24 if chunk.page <= 5 else (0.08 if chunk.page <= 10 else 0.0)
            has_table_boost = 0.06 if chunk.tables_md else 0.0
            has_numbers = 0.06 if len(extract_numbers(chunk.text)) >= 4 else 0.0
            score = (
                0.54 * bm25_norm
                + 0.30 * fin_overlap
                + early_page_boost
                + has_table_boost
                + has_numbers
            )
            scored.append((chunk, round(score, 4)))

        scored.sort(key=lambda item: item[1], reverse=True)
        return scored[:top_k]


def _build_grounding_messages(
    question: str,
    retrieved: list[tuple[DocumentChunk, float]],
    language_code: str,
) -> list[dict[str, str]]:
    lang_label = SUPPORTED_LANGUAGES.get(language_code, {}).get("label", "English (India)")
    context_blocks = []
    for chunk, _ in retrieved:
        block = f"[Page {chunk.page}]\n{chunk.text}"
        if chunk.tables_md:
            block += "\nTables:\n" + "\n\n".join(chunk.tables_md)
        context_blocks.append(block)
    context_str = "\n\n---\n\n".join(context_blocks)

    system_prompt = (
        "You are Bharat Stock Co-Pilot, a precise Indian equities analyst.\n"
        "STRICT RULES:\n"
        "1. Answer ONLY using facts and numbers explicitly present in the provided filing excerpts.\n"
        "2. NEVER invent, estimate, or extrapolate any number not present in the context. "
        "If a figure is missing, explicitly say it is not reported in the retrieved pages.\n"
        "3. Cite exact page numbers inline like [Page 1] or [Page 4]. When a filing reports both a headline figure (e.g. PAT including associates/JVs) and a subtotal, include both exact figures from the context.\n"
        f"4. Respond in {lang_label} (keep exact numeric digits and currency units like ₹ crore / ₹ billion / $ million intact).\n"
        "5. Return valid JSON with keys: "
        '{"answer": "detailed cited answer", "spoken_summary": "concise natural <=70-word voice summary in the target language", "cited_pages": [1]}.'
    )
    user_prompt = f"Filing Excerpts:\n{context_str}\n\nInvestor Question: {question}"
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]


def _parse_llm_json(raw: str) -> dict[str, Any]:
    raw = raw.strip()
    fence_re = re.compile(
        re.escape(FENCE_PREFIX) + r"(?:json)?\s*(\{.*?\})\s*" + re.escape(FENCE_PREFIX),
        re.DOTALL,
    )
    fence = fence_re.search(raw)
    candidate = fence.group(1) if fence else raw
    try:
        parsed = json.loads(candidate)
        if isinstance(parsed, dict) and "answer" in parsed:
            return parsed
    except json.JSONDecodeError:
        pass
    pages = sorted({int(p) for p in re.findall(r"\[Page\s+(\d+)\]", raw)})
    return {
        "answer": raw,
        "spoken_summary": raw[:320],
        "cited_pages": pages,
    }


def _offline_extractive_answer(
    question: str,
    retrieved: list[tuple[DocumentChunk, float]],
) -> dict[str, Any]:
    """Deterministic extractive fallback for offline tests / dry-run evals (zero hallucination)."""
    q_tokens = set(_tokenize(question))
    best_spans: list[tuple[float, int, str]] = []
    for chunk, chunk_score in retrieved:
        full_block = chunk.text + ("\n" + "\n".join(chunk.tables_md) if chunk.tables_md else "")
        lines = [ln.strip() for ln in full_block.splitlines() if len(ln.strip()) >= 4]
        # Score 2-line sliding windows so wrapped sentences / table rows stay intact
        for i, line in enumerate(lines):
            window = line if i + 1 >= len(lines) else f"{line} {lines[i + 1]}"
            l_tokens = set(_tokenize(window))
            overlap = len(q_tokens & l_tokens)
            if overlap == 0:
                continue
            has_num = 1.5 if extract_numbers(window) else 0.0
            score = overlap + has_num + (2.0 * chunk_score)
            best_spans.append((score, chunk.page, window))

    best_spans.sort(key=lambda x: x[0], reverse=True)
    selected: list[tuple[float, int, str]] = []
    seen: set[str] = set()
    for item in best_spans:
        key = item[2][:60]
        if key in seen:
            continue
        seen.add(key)
        selected.append(item)
        if len(selected) >= 6:
            break

    if not selected:
        top_page = retrieved[0][0].page if retrieved else 1
        return {
            "answer": f"No matching figures found in retrieved pages [Page {top_page}].",
            "spoken_summary": "This figure was not found in the retrieved pages.",
            "cited_pages": [top_page],
        }

    pages = sorted({p for _, p, _ in selected})
    answer = " ".join(f"{span} [Page {pg}]" for _, pg, span in selected)
    return {
        "answer": answer,
        "spoken_summary": selected[0][2],
        "cited_pages": pages,
    }


async def answer_question(
    index: FilingIndex,
    question: str,
    *,
    language_code: str = "en-IN",
    top_k: int = 4,
    client: SarvamClient | None = None,
    offline_fallback: bool = True,
) -> AskResponse:
    """Run hybrid retrieval + strictly grounded Sarvam 105B generation with numeric verification."""
    t0 = time.perf_counter()
    retrieved = index.retrieve(question, top_k=top_k)
    context_text = "\n\n".join(c.text + "\n" + "\n".join(c.tables_md) for c, _ in retrieved)

    sarvam = client or SarvamClient()
    model_used = "offline-extractive"
    if sarvam.is_configured:
        messages = _build_grounding_messages(question, retrieved, language_code)
        chat_res = await sarvam.chat_completion(messages)
        parsed = _parse_llm_json(chat_res.content)
        model_used = chat_res.model
    elif offline_fallback:
        parsed = _offline_extractive_answer(question, retrieved)
    else:
        raise RuntimeError("SARVAM_API_KEY is required when offline_fallback=False.")

    answer_text = str(parsed.get("answer", "")).strip()
    spoken_summary = str(parsed.get("spoken_summary") or answer_text[:300]).strip()
    cited_pages = parsed.get("cited_pages") or [c.page for c, _ in retrieved[:2]]

    citations = [
        Citation(
            page=chunk.page,
            chunk_id=chunk.chunk_id,
            score=score,
            snippet=chunk.text[:240].replace("\n", " "),
        )
        for chunk, score in retrieved
        if chunk.page in set(cited_pages) or len(retrieved) <= 2
    ] or [
        Citation(
            page=chunk.page,
            chunk_id=chunk.chunk_id,
            score=score,
            snippet=chunk.text[:240].replace("\n", " "),
        )
        for chunk, score in retrieved[:2]
    ]

    grounding = verify_numeric_grounding(answer_text, context_text)
    latency_ms = round((time.perf_counter() - t0) * 1000, 1)

    return AskResponse(
        filing_id=index.filing.filing_id,
        question=question,
        language_code=language_code,
        answer=answer_text,
        spoken_summary=spoken_summary,
        citations=citations,
        grounding=grounding,
        latency_ms=latency_ms,
        model=model_used,
    )
