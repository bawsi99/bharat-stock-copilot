"""Hybrid BM25 + financial-keyword retrieval and strictly grounded Sarvam 105B Q&A."""

from __future__ import annotations

import asyncio
import json
import re
import time
from dataclasses import asdict, dataclass, field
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
    "arpu", "subscribers", "customers", "ebitdaal", "casa", "airtel", "icici",
}

COMPANY_DISPLAY_NAMES: dict[str, str] = {
    "wipro_q2_fy27": "Wipro",
    "reliance_q2_fy27": "Reliance Industries",
    "hdfc_bank_q2_fy27": "HDFC Bank",
    "icici_bank_q2_fy27": "ICICI Bank",
    "bharti_airtel_q2_fy27": "Bharti Airtel",
}

# Vernacular (Hindi, Tamil, Telugu, Kannada, Bengali, Marathi, Gujarati, Malayalam, Punjabi) financial terms -> English filing tokens for BM25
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
    "ಬ್ಯಾంಕ್": ["bank"],
    "ಬ್ಯಾಂಕ್": ["bank"],
    # Bengali
    "রাজস্ব": ["revenue", "gross"],
    "আয়": ["income", "revenue"],
    "লাভ": ["profit", "pat", "net"],
    "মুনাফা": ["profit", "pat", "net", "income"],
    "নিট": ["net"],
    "সুদ": ["interest", "nii", "nim"],
    "মার্জিন": ["margin", "operating"],
    "আমানত": ["deposits", "balance", "sheet"],
    "ঋণ": ["advances", "debt", "loan"],
    "ব্যাংক": ["bank"],
    "রিলায়েন্স": ["reliance", "industries"],
    "উইপ্রো": ["wipro"],
    # Marathi (Devanagari; many finance terms are shared with Hindi above)
    "महसूल": ["revenue", "gross"],
    "उत्पन्न": ["income", "revenue"],
    "नफा": ["profit", "pat", "net"],
    "निव्वळ": ["net"],
    "व्याज": ["interest", "nii", "nim"],
    "ठेवी": ["deposits", "balance", "sheet"],
    "कर्जे": ["advances", "debt"],
    # Gujarati
    "આવક": ["income", "revenue"],
    "મહેસૂલ": ["revenue", "gross"],
    "નફો": ["profit", "pat", "net"],
    "ચોખ્ખો": ["net"],
    "વ્યાજ": ["interest", "nii", "nim"],
    "માર્જિન": ["margin", "operating"],
    "થાપણો": ["deposits", "balance", "sheet"],
    "ધિરાણ": ["advances", "net"],
    "બેંક": ["bank"],
    "રિલાયન્સ": ["reliance", "industries"],
    "વિપ્રો": ["wipro"],
    # Malayalam
    "വരുമാനം": ["revenue", "income"],
    "ലാഭം": ["profit", "pat", "net"],
    "അറ്റ": ["net"],
    "പലിശ": ["interest", "nii", "nim"],
    "മാർജിൻ": ["margin", "operating"],
    "നിക്ഷേപം": ["deposits", "balance", "sheet"],
    "വായ്പ": ["advances", "debt", "loan"],
    "ബാങ്ക്": ["bank"],
    "റിലയൻസ്": ["reliance", "industries"],
    "വിപ്രോ": ["wipro"],
    # Punjabi (Gurmukhi)
    "ਆਮਦਨ": ["income", "revenue"],
    "ਮਾਲੀਆ": ["revenue"],
    "ਮੁਨਾਫ਼ਾ": ["profit", "pat", "net", "income"],
    "ਮੁਨਾਫਾ": ["profit", "pat", "net", "income"],
    "ਲਾਭ": ["profit", "pat", "net"],
    "ਸ਼ੁੱਧ": ["net"],
    "ਵਿਆਜ": ["interest", "nii", "nim"],
    "ਮਾਰਜਿਨ": ["margin", "operating"],
    "ਜਮ੍ਹਾਂ": ["deposits", "balance", "sheet"],
    "ਬੈਂਕ": ["bank"],
    "ਰਿਲਾਇੰਸ": ["reliance", "industries"],
    "ਵਿਪਰੋ": ["wipro"],
    # Odia
    "ରାଜସ୍ୱ": ["revenue", "income"],
    "ଆୟ": ["income", "revenue"],
    "ଲାଭ": ["profit", "pat", "net"],
    "ମାର୍ଜିନ୍": ["margin", "operating"],
    "ବ୍ୟାଙ୍କ": ["bank"],
    "ଋଣ": ["loan", "advances"],
    "ଜମା": ["deposits", "balance", "sheet"],
}

NUMBER_RE = re.compile(r"(?<!\w)(?:₹|\$)?\s*(\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|\d+(?:\.\d+)?)(?!\d)\s*%?")
_LOCALIZED_PAGE_WORD = r"(?:Pages?|പേജ്|पेज|पृष्ठ|பக்கம்|పేజీ|ಪುಟ|পৃষ্ঠা|પાનું|ਪੰਨਾ|ପୃଷ୍ଠା)"
PAGE_TAG_RE = re.compile(
    rf"(?:\[(?:[^\]]*,\s*)?{_LOCALIZED_PAGE_WORD}\s*\d+(?:\s*(?:,|&|and|-)\s*(?:{_LOCALIZED_PAGE_WORD}\s*)?\d+)*\]|\bPages?\s+\d+(?:\s*(?:,|&|and|-)\s*\d+)*)",
    re.IGNORECASE,
)
INLINE_PAGE_NUM_RE = re.compile(rf"\[(?:[^\]]*,\s*)?{_LOCALIZED_PAGE_WORD}\s*(\d+)\]", re.IGNORECASE)


def _extract_inline_pages(text: str) -> list[int]:
    return [int(m.group(1)) for m in INLINE_PAGE_NUM_RE.finditer(text or "")]


def _dedupe_citations(citations: list[Any]) -> list[Any]:
    seen: set[tuple[str, int]] = set()
    out: list[Any] = []
    for c in citations:
        if isinstance(c, Citation):
            key = (c.filing_id, int(c.page))
        elif isinstance(c, dict) and str(c.get("page", "")).isdigit():
            key = (str(c.get("filing_id") or ""), int(c["page"]))
        else:
            out.append(c)
            continue
        if key in seen:
            continue
        seen.add(key)
        out.append(c)
    return out
FENCE_PREFIX = chr(96) * 3

ABSTENTION_PATTERNS = [
    r"not\s+(?:explicitly\s+)?(?:reported|disclosed|mentioned|present|available|provided|found|included)",
    r"does\s+not\s+(?:report|disclose|mention|contain|include|provide)",
    r"no\s+(?:information|data|figures?|mention|disclosure|details?)\s+(?:is\s+)?(?:available|reported|found|provided|present|disclosed)",
    r"cannot\s+(?:be\s+)?(?:answered|determined|verified|found)",
    r"outside\s+the\s+scope",
    r"not\s+in\s+the\s+(?:retrieved|provided)?\s*(?:filing|excerpts|document|pages)",
    r"unable\s+to\s+(?:find|answer|provide)",
    r"unavailable\s+in\s+the",
    r"different\s+company",
    r"belongs\s+to\s+a\s+different",
]
ABSTENTION_RE = re.compile("|".join(ABSTENTION_PATTERNS), re.IGNORECASE)


def display_company_name(filing_id: str, fallback_title: str | None = None) -> str:
    if filing_id in COMPANY_DISPLAY_NAMES:
        return COMPANY_DISPLAY_NAMES[filing_id]
    return fallback_title or filing_id.replace("_", " ").title()


def _tokenize(text: str) -> list[str]:
    lowered = text.lower()
    tokens = re.findall(r"[a-z0-9]+(?:\.[0-9]+)?", lowered)
    if "profit after tax" in lowered or "net profit" in lowered:
        tokens.extend(["pat", "profit"])
    elif "pat" in tokens:
        tokens.extend(["profit", "after", "tax"])
    if "net interest margin" in lowered:
        tokens.append("nim")
    if "non performing" in lowered:
        tokens.extend(["npa", "gnpa"])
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


def detect_abstention(answer_text: str, explicit_flag: bool | None = None) -> bool:
    """Detect whether the model cleanly abstained from answering an unanswerable question."""
    if explicit_flag is True:
        return True
    if ABSTENTION_RE.search(answer_text or ""):
        return True
    return False

# Strict native-script Unicode ranges for non-English Indian languages (hi-IN permits Devanagari or Hinglish)
STRICT_NATIVE_SCRIPT_RANGES: dict[str, tuple[str, int, int]] = {
    "mr-IN": ("Devanagari", 0x0900, 0x097F),
    "bn-IN": ("Bengali", 0x0980, 0x09FF),
    "pa-IN": ("Gurmukhi", 0x0A00, 0x0A7F),
    "gu-IN": ("Gujarati", 0x0A80, 0x0AFF),
    "od-IN": ("Odia", 0x0B00, 0x0B7F),
    "ta-IN": ("Tamil", 0x0B80, 0x0BFF),
    "te-IN": ("Telugu", 0x0C00, 0x0C7F),
    "kn-IN": ("Kannada", 0x0C80, 0x0CFF),
    "ml-IN": ("Malayalam", 0x0D00, 0x0D7F),
}

_RAW_JSON_KEY_RE = re.compile(
    r'"(?:flags|answer|spoken_summary|cited_pages|severity|metric|detail|title)"\s*:',
)


def has_expected_script(text: str, language_code: str, min_chars: int = 8) -> bool:
    """Return True when text contains sufficient native-script characters for strict regional languages."""
    spec = STRICT_NATIVE_SCRIPT_RANGES.get(language_code or "")
    if spec is None:
        return True
    _, lo, hi = spec
    cleaned = str(text or "").strip()
    if not cleaned:
        return False
    script_chars = sum(1 for ch in cleaned if lo <= ord(ch) <= hi)
    alpha_chars = sum(1 for ch in cleaned if ch.isalpha())
    threshold = min_chars if alpha_chars >= 20 else max(2, min(min_chars, alpha_chars // 2 or 1))
    return script_chars >= threshold


def looks_like_raw_json(text: str) -> bool:
    """Detect raw/unparsed JSON blobs that should never be displayed or cached."""
    s = (text or "").strip()
    if not s:
        return False
    if s.startswith(FENCE_PREFIX):
        return True
    if (s.startswith("{") or s.startswith("[")) and _RAW_JSON_KEY_RE.search(s):
        return True
    if s.startswith('{"') or s.startswith('[{"'):
        return True
    return False


def _normalize_history(
    history: list[dict[str, str]] | None,
    max_turns: int = 6,
    max_chars: int = 700,
) -> list[dict[str, str]]:
    """Keep the last `max_turns` valid user/assistant turns, trimmed for token safety."""
    if not history:
        return []
    cleaned: list[dict[str, str]] = []
    for item in history:
        if not isinstance(item, dict):
            continue
        role = str(item.get("role", "")).strip().lower()
        content = str(item.get("content", "")).strip()
        if role in {"user", "assistant"} and content:
            cleaned.append({"role": role, "content": content[:max_chars]})
    return cleaned[-max_turns:]


def _build_retrieval_query(question: str, history: list[dict[str, str]] | None) -> str:
    """Augment follow-up questions with recent prior user topics so BM25 retrieves the right pages."""
    if not history:
        return question
    prior_user_msgs = [
        PAGE_TAG_RE.sub(" ", turn["content"]).strip()[:240]
        for turn in history
        if turn.get("role") == "user" and turn.get("content")
    ]
    if not prior_user_msgs:
        return question
    context_tail = " ".join(prior_user_msgs[-2:])
    return f"{question} {context_tail}".strip()



@dataclass
class Citation:
    page: int
    chunk_id: str
    score: float
    snippet: str
    filing_id: str | None = None
    company: str | None = None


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
    abstained: bool = False


@dataclass
class CompareResponse:
    filing_ids: list[str]
    question: str
    language_code: str
    answer: str
    spoken_summary: str
    citations: list[Citation] = field(default_factory=list)
    citations_by_filing: dict[str, list[int]] = field(default_factory=dict)
    grounding: dict[str, Any] = field(default_factory=dict)
    latency_ms: float = 0.0
    model: str = "sarvam-105b"


@dataclass
class RedFlagItem:
    title: str
    severity: str  # "high" | "medium" | "watch"
    metric: str
    detail: str
    page: int


@dataclass
class RedFlagsResponse:
    filing_id: str
    language_code: str
    flags: list[RedFlagItem] = field(default_factory=list)
    spoken_summary: str = ""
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
        self._chunk_embeddings: dict[str, list[float]] | None = None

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
        q_lower = query.lower()
        asks_jio = any(k in q_lower for k in ("jio", "jpl", "digital services", "telecom", "subscriber", "arpu"))
        asks_retail = any(k in q_lower for k in ("retail", "rrvl", "store", "grocery"))
        scored: list[tuple[DocumentChunk, float]] = []
        for idx, chunk in enumerate(self.chunks):
            c_tokens = set(self._corpus_tokens[idx])
            bm25_norm = float(bm25_scores[idx]) / max_bm25
            fin_overlap = (len(q_fin & c_tokens) / max(1, len(q_fin))) if q_fin else 0.0
            # Consolidated headline highlights sit on Page 1-2; subsidiary breakdowns follow on Page 5+
            early_page_boost = (
                0.32 if chunk.page == 1
                else (0.29 if chunk.page == 2
                else (0.16 if chunk.page <= 5
                else (0.08 if chunk.page <= 10 else 0.0)))
            )
            has_table_boost = 0.06 if chunk.tables_md else 0.0
            has_numbers = 0.06 if len(extract_numbers(chunk.text)) >= 4 else 0.0
            chunk_head = chunk.text[:220].lower()
            subsidiary_penalty = 0.0
            if not asks_jio and ("jio platforms" in chunk_head or 'limited ("jpl")' in chunk_head):
                subsidiary_penalty = 0.14
            elif not asks_retail and ("reliance retail" in chunk_head or 'limited ("rrvl")' in chunk_head):
                subsidiary_penalty = 0.14
            score = (
                0.54 * bm25_norm
                + 0.30 * fin_overlap
                + early_page_boost
                + has_table_boost
                + has_numbers
                - subsidiary_penalty
            )
            scored.append((chunk, round(score, 4)))

        scored.sort(key=lambda item: item[1], reverse=True)
        return scored[:top_k]


    async def retrieve_semantic(
        self,
        query: str,
        top_k: int = 4,
        client: SarvamClient | None = None,
    ) -> list[tuple[DocumentChunk, float]]:
        """Hybrid Token Factory Embeddings (embeddinggemma-2) + BM25 retrieval with graceful fallback."""
        bm25_ranked = self.retrieve(query, top_k=len(self.chunks))
        if not self.chunks or not bm25_ranked:
            return []
        if client is None or not client.is_configured or not hasattr(client, "embed_documents"):
            return bm25_ranked[:top_k]

        try:
            candidates = bm25_ranked[: max(top_k * 4, 16)]
            cand_chunks = [c for c, _ in candidates]
            if self._chunk_embeddings is None:
                self._chunk_embeddings = {}
            missing = [c for c in cand_chunks if c.chunk_id not in self._chunk_embeddings]
            if missing:
                doc_texts = [
                    (c.text + ("\n" + "\n".join(c.tables_md) if c.tables_md else ""))[:2400]
                    for c in missing
                ]
                emb_res = await client.embed_documents(doc_texts)
                if len(emb_res.embeddings) == len(missing):
                    for c, vec in zip(missing, emb_res.embeddings):
                        self._chunk_embeddings[c.chunk_id] = vec
            q_vec = await client.embed_query(query)
            if not q_vec:
                return bm25_ranked[:top_k]

            bm25_map = {c.chunk_id: s for c, s in candidates}
            max_bm = max(bm25_map.values()) if bm25_map else 1.0
            if max_bm <= 0:
                max_bm = 1.0

            blended: list[tuple[DocumentChunk, float]] = []
            for chunk in cand_chunks:
                vec = self._chunk_embeddings.get(chunk.chunk_id)
                if not vec:
                    continue
                cos = sum(a * b for a, b in zip(q_vec, vec))
                cos_norm = max(0.0, min(1.0, (cos + 1.0) / 2.0))
                bm_norm = bm25_map.get(chunk.chunk_id, 0.0) / max_bm
                score = 0.65 * bm_norm + 0.35 * cos_norm
                blended.append((chunk, round(score, 4)))
            blended.sort(key=lambda item: item[1], reverse=True)
            return blended[:top_k]
        except Exception:
            return bm25_ranked[:top_k]

    def get_page_content(self, page_num: int) -> dict[str, Any]:
        page_chunks = [c for c in self.chunks if c.page == page_num]
        text = "\n\n".join(c.text for c in page_chunks if c.text).strip()
        tables_md: list[str] = []
        for c in page_chunks:
            tables_md.extend(c.tables_md)
        return {
            "filing_id": self.filing.filing_id,
            "title": display_company_name(self.filing.filing_id, self.filing.title),
            "page": page_num,
            "num_pages": self.filing.num_pages,
            "parser": self.filing.parser,
            "text": text,
            "tables_md": tables_md,
        }


def _build_grounding_messages(
    question: str,
    retrieved: list[tuple[DocumentChunk, float]],
    language_code: str,
    company_name: str = "",
    history: list[dict[str, str]] | None = None,
) -> list[dict[str, str]]:
    lang_label = SUPPORTED_LANGUAGES.get(language_code, {}).get("label", "English (India)")
    script_spec = STRICT_NATIVE_SCRIPT_RANGES.get(language_code)
    context_blocks = []
    for chunk, _ in sorted(retrieved, key=lambda item: item[0].page):
        block = f"[Page {chunk.page}]\n{chunk.text}"
        if chunk.tables_md:
            block += "\nTables:\n" + "\n\n".join(chunk.tables_md)
        context_blocks.append(block)
    context_str = "\n\n---\n\n".join(context_blocks)

    scope_note = f"These excerpts are ONLY from {company_name}'s filing. " if company_name else ""
    script_rule = (
        f"Write the ENTIRE answer and spoken_summary strictly in {lang_label} using {script_spec[0]} script "
        "(keep only company names, ticker symbols, [Page N] tags, and exact figures/units like ₹, $, %, bps, Cr, B, M as needed). "
        "NEVER fall back to English prose."
        if script_spec
        else "Keep exact numeric digits and currency units like ₹ crore / ₹ billion / $ million intact."
    )
    clean_history = _normalize_history(history)
    followup_rule = (
        "\n7. FOLLOW-UP CONTEXT: Prior conversation turns are included below. Resolve references like 'that', "
        "'last year', 'previous quarter', or 'compare' using the prior turns, while grounding every figure strictly in the Filing Excerpts."
        if clean_history
        else ""
    )
    system_prompt = (
        "You are Bhav, a precise Indian equities analyst.\n"
        f"{scope_note}\n"
        "STRICT RULES:\n"
        "1. Answer ONLY using facts and numbers explicitly present in the provided filing excerpts.\n"
        "2. NEVER invent, estimate, guess, or extrapolate any number not present in the context.\n"
        "3. NUMERIC & DIRECTION FIDELITY: Always preserve exact signs (+/-), basis points (bps), and direction "
        "(increased/rose/expanded vs decreased/fell/contracted) from the source filing. Double-check QoQ and YoY "
        "sign/direction before writing in any Indian language — NEVER invert a positive (+) increase into a decrease or a negative (-) decline into an increase.\n"
        "4. ADVERSARIAL / UNANSWERABLE CHECK: If the question asks about a DIFFERENT company not covered in these excerpts, "
        "a future/unreported quarter's actual results (note: explicit management outlook/guidance IS answerable when present), "
        "or a metric/fact NOT disclosed in the excerpts (e.g. CEO salary, cryptocurrency holdings, unrelated divisions), "
        'you MUST abstain: set "abstained": true, explicitly state that the requested information is not reported in the filing excerpts, '
        "and DO NOT invent or substitute unrelated numbers.\n"
        '5. When the requested information IS present, set "abstained": false and cite exact page numbers inline like [Page 1] or [Page 4]. '
        "When the same figure appears on multiple pages, cite the earliest highlights/summary page first. When a filing reports both a headline consolidated figure (e.g. PAT including associates/JVs) and a segment/subtotal figure, always report the headline consolidated figure first.\n"
        f"6. Respond in {lang_label}. {script_rule}{followup_rule}\n"
        "Return valid JSON with keys: "
        '{"answer": "detailed cited answer or clear refusal", "spoken_summary": "concise natural <=35-word voice summary in the target language", "cited_pages": [1], "abstained": false}.'
    )
    user_prompt = f"Filing Excerpts:\n{context_str}\n\nInvestor Question: {question}"
    messages: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]
    for turn in clean_history:
        messages.append({"role": turn["role"], "content": turn["content"]})
    messages.append({"role": "user", "content": user_prompt})
    return messages


def _recover_answer_field(raw: str) -> str | None:
    """Salvage the "answer" string when the model emits duplicated or truncated JSON."""
    m = re.search(r'"answer"\s*:\s*"', raw)
    if not m:
        return None
    i = m.end()
    out: list[str] = []
    while i < len(raw):
        ch = raw[i]
        if ch == "\\" and i + 1 < len(raw):
            nxt = raw[i + 1]
            out.append({"n": "\n", "t": "\t", '"': '"', "\\": "\\"}.get(nxt, nxt))
            i += 2
            continue
        if ch == '"':
            break
        out.append(ch)
        i += 1
    text = "".join(out).strip()
    return text or None


def _parse_llm_json(raw: str) -> dict[str, Any]:
    raw = raw.strip()
    fence_re = re.compile(
        re.escape(FENCE_PREFIX) + r"(?:json)?\s*(\{.*\})\s*" + re.escape(FENCE_PREFIX),
        re.DOTALL,
    )
    fence = fence_re.search(raw)
    candidate = fence.group(1) if fence else raw
    try:
        parsed = json.loads(candidate)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        # Try extracting first JSON object if trailing text exists
        start = candidate.find("{")
        end = candidate.rfind("}")
        if start != -1 and end > start:
            try:
                parsed = json.loads(candidate[start : end + 1])
                if isinstance(parsed, dict):
                    return parsed
            except json.JSONDecodeError:
                pass
    pages = sorted({int(p) for p in re.findall(r"\[Page\s+(\d+)\]", raw)})
    recovered = _recover_answer_field(raw)
    return {
        "answer": recovered or raw,
        "spoken_summary": raw[:320],
        "cited_pages": pages,
        "abstained": detect_abstention(raw),
    }

def _extract_balanced_json_objects(text: str) -> list[dict[str, Any]]:
    """Recover all complete JSON object items from a possibly truncated JSON array."""
    items: list[dict[str, Any]] = []
    i = 0
    n = len(text)
    while i < n:
        if text[i] != "{":
            i += 1
            continue
        depth = 0
        in_str = False
        esc = False
        start = i
        j = i
        while j < n:
            ch = text[j]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
            else:
                if ch == '"':
                    in_str = True
                elif ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        candidate = text[start : j + 1]
                        try:
                            obj = json.loads(candidate)
                            if isinstance(obj, dict) and ("title" in obj or "detail" in obj):
                                items.append(obj)
                        except json.JSONDecodeError:
                            pass
                        i = j
                        break
            j += 1
        i += 1
    return items


def _recover_json_string_field(raw: str, field_name: str) -> str | None:
    m = re.search(rf'"{re.escape(field_name)}"\s*:\s*"', raw)
    if not m:
        return None
    i = m.end()
    out: list[str] = []
    while i < len(raw):
        ch = raw[i]
        if ch == "\\" and i + 1 < len(raw):
            nxt = raw[i + 1]
            out.append({"n": "\n", "t": "\t", '"': '"', "\\": "\\"}.get(nxt, nxt))
            i += 2
            continue
        if ch == '"':
            break
        out.append(ch)
        i += 1
    val = "".join(out).strip()
    return val or None


def _parse_red_flags_json(raw: str) -> dict[str, Any]:
    """Robustly parse Red-Flag JSON, handling fences, bare arrays, and mid-array truncation."""
    text = (raw or "").strip()
    if not text:
        return {"flags": [], "spoken_summary": ""}

    # Strip opening/closing markdown code fences even if closing fence was truncated
    fence_re = re.compile(
        re.escape(FENCE_PREFIX) + r"(?:json)?\s*(.*?)\s*" + re.escape(FENCE_PREFIX),
        re.DOTALL,
    )
    m = fence_re.search(text)
    if m:
        candidate = m.group(1).strip()
    elif text.startswith(FENCE_PREFIX):
        candidate = re.sub(r"^" + re.escape(FENCE_PREFIX) + r"(?:json)?\s*", "", text).strip()
    else:
        candidate = text

    for attempt in (candidate,):
        try:
            parsed = json.loads(attempt)
            if isinstance(parsed, dict):
                return parsed
            if isinstance(parsed, list):
                return {"flags": parsed, "spoken_summary": ""}
        except json.JSONDecodeError:
            pass

    # Try outer {...} or [...]
    start_obj, end_obj = candidate.find("{"), candidate.rfind("}")
    if start_obj != -1 and end_obj > start_obj:
        try:
            parsed = json.loads(candidate[start_obj : end_obj + 1])
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass

    start_arr, end_arr = candidate.find("["), candidate.rfind("]")
    if start_arr != -1 and end_arr > start_arr:
        try:
            parsed = json.loads(candidate[start_arr : end_arr + 1])
            if isinstance(parsed, list):
                return {"flags": parsed, "spoken_summary": _recover_json_string_field(candidate, "spoken_summary") or ""}
        except json.JSONDecodeError:
            pass

    # Truncated JSON recovery: salvage all complete flag objects inside "flags"
    flags_match = re.search(r'"flags"\s*:\s*\[', candidate)
    search_region = candidate[flags_match.end() :] if flags_match else candidate
    recovered_flags = _extract_balanced_json_objects(search_region)
    recovered_summary = _recover_json_string_field(candidate, "spoken_summary") or ""
    return {"flags": recovered_flags, "spoken_summary": recovered_summary}



def _is_offline_unanswerable(question: str, filing_id: str, context_text: str) -> bool:
    """Lightweight offline detector for obviously out-of-scope / unanswerable questions."""
    q_lower = question.lower()
    ctx_lower = context_text.lower()
    other_entities = ["infosys", "tcs", "tata motors", "bitcoin", "cryptocurrency", "aerospace", "ceo salary", "ceo compensation", "q4 fy27"]
    if filing_id != "reliance_q2_fy27":
        other_entities.extend(["jio", "reliance retail", "rrvl"])
    for entity in other_entities:
        if entity in q_lower and entity not in ctx_lower:
            return True
    if "q3 fy27" in q_lower and "outlook" not in q_lower and "guidance" not in q_lower:
        if "q3 fy27" not in ctx_lower and "q3fy27" not in ctx_lower:
            return True
    return False


def _offline_extractive_answer(
    question: str,
    retrieved: list[tuple[DocumentChunk, float]],
    filing_id: str = "",
) -> dict[str, Any]:
    """Deterministic extractive fallback for offline tests / dry-run evals (zero hallucination)."""
    context_text = "\n".join(c.text + "\n" + "\n".join(c.tables_md) for c, _ in retrieved)
    if _is_offline_unanswerable(question, filing_id, context_text):
        return {
            "answer": "This information is not reported in the provided filing excerpts.",
            "spoken_summary": "This information is not reported in the provided filing excerpts.",
            "cited_pages": [],
            "abstained": True,
        }

    q_tokens = set(_tokenize(question))
    best_spans: list[tuple[float, int, str]] = []
    for chunk, chunk_score in retrieved:
        full_block = chunk.text + ("\n" + "\n".join(chunk.tables_md) if chunk.tables_md else "")
        lines = [ln.strip() for ln in full_block.splitlines() if len(ln.strip()) >= 4]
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
            "answer": f"This information is not reported in the retrieved pages [Page {top_page}].",
            "spoken_summary": "This figure was not found in the retrieved pages.",
            "cited_pages": [top_page],
            "abstained": True,
        }

    pages = sorted({p for _, p, _ in selected})
    answer = " ".join(f"{span} [Page {pg}]" for _, pg, span in selected)
    return {
        "answer": answer,
        "spoken_summary": selected[0][2],
        "cited_pages": pages,
        "abstained": False,
    }


# --- Citation precision & page-support refinement -------------------------------
# A highlights page often restates a table figure in rounded form (e.g. "PAT ₹ 195 bn"
# for the income-statement value 195.1). Answers should quote the precise table value
# and cite only pages that actually contain the quoted figures.
_FIGURE_TOKEN_RE = re.compile(r"(?<![\d.,])(\d{1,3}(?:,\d{2,3})+|\d+)(\.\d+)?(?!\d)(?!\.\d)")


def _filing_page_texts(index: "FilingIndex") -> dict[int, str]:
    texts: dict[int, list[str]] = {}
    for chunk in index.chunks:
        texts.setdefault(chunk.page, []).append((chunk.text or "") + "\n" + "\n".join(chunk.tables_md or []))
    return {page: "\n".join(parts).replace(",", "") for page, parts in texts.items()}


def _figure_tokens(text: str) -> list[tuple[str, int, int]]:
    """Return (normalized figure, start, end) for numbers outside [Page N] tags."""
    spans = [m.span() for m in PAGE_TAG_RE.finditer(text or "")]
    out: list[tuple[str, int, int]] = []
    for m in _FIGURE_TOKEN_RE.finditer(text or ""):
        if any(a <= m.start() < b for a, b in spans):
            continue
        # Fiscal/quarter labels (FY27, Q2, H1, 9M) are periods, not quoted figures.
        if re.search(r"(?:FY|Q|H|M|CY)\s?'?$", text[max(0, m.start() - 3):m.start()], re.IGNORECASE):
            continue
        out.append((m.group(1).replace(",", "") + (m.group(2) or ""), m.start(), m.end()))
    return out


def _page_has_figure(page_text: str, figure: str) -> bool:
    return re.search(r"(?<![\d.])" + re.escape(figure) + r"(?!\d)(?!\.\d)", page_text) is not None


def _is_key_figure(figure: str) -> bool:
    try:
        value = float(figure)
    except ValueError:
        return False
    if "." not in figure and 2020 <= value <= 2030:
        return False
    return value >= 10 or "." in figure


def _precise_replacement(figure: str, page_texts: dict[int, str]) -> str | None:
    """If an integer figure is the rounded form of exactly one 1-decimal source value, return it."""
    if "." in figure:
        return None
    try:
        target = int(figure)
    except ValueError:
        return None
    if target < 10 or 2020 <= target <= 2030:
        return None
    candidates: set[str] = set()
    pat = re.compile(r"(?<![\d.])" + re.escape(figure) + r"\.(\d)(?!\d)")
    for text in page_texts.values():
        for m in pat.finditer(text):
            candidates.add(f"{figure}.{m.group(1)}")
    if len(candidates) != 1:
        return None
    precise = next(iter(candidates))
    # Only a genuine rounding (…​.1–….4 keeps the same integer), never a different value.
    return precise if int(precise.split(".")[1]) <= 4 else None


def _restore_precision(text: str, page_texts: dict[int, str], cache: dict[str, str | None]) -> str:
    if not text:
        return text
    pieces: list[str] = []
    last = 0
    for figure, start, end in _figure_tokens(text):
        if figure not in cache:
            cache[figure] = _precise_replacement(figure, page_texts)
        repl = cache[figure]
        if repl:
            pieces.append(text[last:start])
            pieces.append(repl)
            last = end
    pieces.append(text[last:])
    return "".join(pieces)


def _drop_page_tags(text: str, dropped: set[int]) -> str:
    if not text or not dropped:
        return text

    def _sub(m: re.Match[str]) -> str:
        pages = [int(p) for p in re.findall(r"\d+", m.group(0))]
        return "" if pages and all(p in dropped for p in pages) else m.group(0)

    cleaned = PAGE_TAG_RE.sub(_sub, text)
    return re.sub(r"[ \t]{2,}", " ", cleaned).replace(" .", ".").strip()


def refine_ask_payload(payload: dict[str, Any], index: "FilingIndex") -> dict[str, Any]:
    """Restore 1-decimal table precision, strip citations on abstentions, deduplicate, and drop unsupported pages."""
    if not isinstance(payload, dict):
        return payload
    if payload.get("abstained"):
        out = dict(payload)
        out["citations"] = []
        return out
    try:
        page_texts = _filing_page_texts(index)
        if not page_texts:
            return payload
        out = dict(payload)
        cache: dict[str, str | None] = {}
        answer = _restore_precision(str(out.get("answer") or ""), page_texts, cache)
        spoken = _restore_precision(str(out.get("spoken_summary") or ""), page_texts, cache)

        citations = [dict(c) if isinstance(c, dict) else c for c in (out.get("citations") or [])]
        cited = {int(c.get("page")) for c in citations if isinstance(c, dict) and str(c.get("page", "")).isdigit()}
        cited |= set(_extract_inline_pages(answer))
        keys = [f for f, _, _ in _figure_tokens(answer) if _is_key_figure(f)]
        dropped: set[int] = set()
        if keys and len(cited) > 1:
            supporting = {
                p for p in cited
                if p in page_texts and any(_page_has_figure(page_texts[p], k) for k in keys)
            }
            if supporting:
                dropped = cited - supporting
        if dropped:
            answer = _drop_page_tags(answer, dropped)
            spoken = _drop_page_tags(spoken, dropped)
            citations = [c for c in citations if not (isinstance(c, dict) and int(c.get("page", -1)) in dropped)]
        out["answer"] = answer
        if out.get("spoken_summary"):
            out["spoken_summary"] = spoken
        out["citations"] = _dedupe_citations(citations)
        return out
    except Exception:
        return payload


async def answer_question(
    index: FilingIndex,
    question: str,
    *,
    language_code: str = "en-IN",
    top_k: int = 4,
    client: SarvamClient | None = None,
    offline_fallback: bool = True,
    history: list[dict[str, str]] | None = None,
) -> AskResponse:
    """Run hybrid retrieval + strictly grounded Sarvam 105B generation with numeric verification."""
    t0 = time.perf_counter()
    clean_history = _normalize_history(history)
    retrieval_query = _build_retrieval_query(question, clean_history)
    sarvam = client or SarvamClient()
    if sarvam.is_configured and hasattr(sarvam, "embed_documents"):
        retrieved = await index.retrieve_semantic(retrieval_query, top_k=top_k, client=sarvam)
    else:
        retrieved = index.retrieve(retrieval_query, top_k=top_k)
    context_text = "\n\n".join(c.text + "\n" + "\n".join(c.tables_md) for c, _ in retrieved)
    company_name = display_company_name(index.filing.filing_id, index.filing.title)
    model_used = "offline-extractive"
    if sarvam.is_configured:
        messages = _build_grounding_messages(
            question,
            retrieved,
            language_code,
            company_name=company_name,
            history=clean_history,
        )
        chat_res = await sarvam.chat_completion(messages)
        parsed = _parse_llm_json(chat_res.content)
        model_used = chat_res.model

        # Strict native-script post-check for regional Indian languages (one automatic retry)
        cand_answer = str(parsed.get("answer", "")).strip()
        script_spec = STRICT_NATIVE_SCRIPT_RANGES.get(language_code)
        if script_spec and (not has_expected_script(cand_answer, language_code) or looks_like_raw_json(cand_answer)):
            lang_label = SUPPORTED_LANGUAGES.get(language_code, {}).get("label", language_code)
            retry_messages = messages + [
                {"role": "assistant", "content": chat_res.content[:1200]},
                {
                    "role": "user",
                    "content": (
                        f"IMPORTANT: Your previous response was not written in {lang_label} ({script_spec[0]} script). "
                        f"Rewrite the exact same grounded answer strictly in {lang_label} using {script_spec[0]} script, "
                        "preserving all exact numbers, +/- signs, QoQ/YoY direction, and [Page N] citations. "
                        'Return ONLY valid JSON: {"answer": "...", "spoken_summary": "...", "cited_pages": [...], "abstained": false}.'
                    ),
                },
            ]
            retry_res = await sarvam.chat_completion(retry_messages, temperature=0.0)
            retry_parsed = _parse_llm_json(retry_res.content)
            retry_ans = str(retry_parsed.get("answer", "")).strip()
            if retry_ans and not looks_like_raw_json(retry_ans) and has_expected_script(retry_ans, language_code):
                parsed = retry_parsed
                model_used = retry_res.model
    elif offline_fallback:
        parsed = _offline_extractive_answer(retrieval_query, retrieved, filing_id=index.filing.filing_id)
    else:
        raise RuntimeError("SARVAM_API_KEY is required when offline_fallback=False.")

    answer_text = str(parsed.get("answer", "")).strip()
    if looks_like_raw_json(answer_text):
        recovered = _recover_answer_field(answer_text)
        if recovered and not looks_like_raw_json(recovered):
            answer_text = recovered
    spoken_summary = str(parsed.get("spoken_summary") or answer_text[:300]).strip()
    if looks_like_raw_json(spoken_summary):
        spoken_summary = answer_text[:300]
    abstained = detect_abstention(answer_text, parsed.get("abstained"))
    raw_cited = parsed.get("cited_pages")
    inline_pages = _extract_inline_pages(answer_text)
    if abstained:
        cited_pages: list[int] = []
    else:
        base_pages = [int(p) for p in (raw_cited or []) if str(p).isdigit()]
        cited_pages = sorted(set(base_pages + inline_pages)) or [c.page for c, _ in retrieved[:2]]
        # Corroborate with any earlier retrieved highlights page that contains all key figures cited in the answer
        ans_nums = [
            n for n in extract_numbers(answer_text)
            if (n >= 10 or (n % 1 != 0)) and not (2020 <= n <= 2030) and n not in set(cited_pages)
        ]
        if ans_nums and cited_pages:
            earliest_cited = min(cited_pages)
            for chunk, _ in retrieved:
                if chunk.page < earliest_cited:
                    chunk_nums = extract_numbers(chunk.text + "\n" + "\n".join(chunk.tables_md))
                    if all(any(abs(cn - an) <= max(abs(an) * 0.005, 0.02) for cn in chunk_nums) for an in ans_nums):
                        cited_pages = sorted(set(cited_pages + [chunk.page]))

    citations = [
        Citation(
            page=chunk.page,
            chunk_id=chunk.chunk_id,
            score=score,
            snippet=chunk.text[:240].replace("\n", " "),
            filing_id=index.filing.filing_id,
            company=company_name,
        )
        for chunk, score in retrieved
        if chunk.page in set(cited_pages)
    ]
    if not citations and not abstained:
        citations = [
            Citation(
                page=chunk.page,
                chunk_id=chunk.chunk_id,
                score=score,
                snippet=chunk.text[:240].replace("\n", " "),
                filing_id=index.filing.filing_id,
                company=company_name,
            )
            for chunk, score in retrieved[:2]
        ]

    citations = [] if abstained else _dedupe_citations(citations)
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
        abstained=abstained,
    )


async def compare_filings(
    indices: dict[str, FilingIndex],
    filing_ids: list[str],
    question: str,
    *,
    language_code: str = "en-IN",
    top_k_per_filing: int = 4,
    client: SarvamClient | None = None,
    offline_fallback: bool = True,
) -> CompareResponse:
    """Compare 2-3 filings side-by-side with per-company grounded citations."""
    t0 = time.perf_counter()
    lang_label = SUPPORTED_LANGUAGES.get(language_code, {}).get("label", "English (India)")

    retrieved_by_filing: dict[str, list[tuple[DocumentChunk, float]]] = {}
    context_blocks: list[str] = []
    combined_context_parts: list[str] = []

    for fid in filing_ids:
        idx = indices[fid]
        company = display_company_name(fid, idx.filing.title)
        # Scope query slightly by removing other companies' names so cross-company terms don't skew BM25
        scoped_q = question
        for other_fid in filing_ids:
            if other_fid != fid:
                other_name = display_company_name(other_fid, indices[other_fid].filing.title)
                scoped_q = re.sub(re.escape(other_name), "", scoped_q, flags=re.IGNORECASE)
        hits = idx.retrieve(scoped_q, top_k=top_k_per_filing)
        # Always ensure headline page 1 is available for cross-company financial comparisons
        if hits and all(c.page != 1 for c, _ in hits):
            p1 = next((c for c in idx.chunks if c.page == 1), None)
            if p1 is not None:
                hits = list(hits) + [(p1, 0.5)]
        hits = sorted(hits, key=lambda item: item[0].page)
        retrieved_by_filing[fid] = hits
        for chunk, _ in hits:
            block = f"[{company}, Page {chunk.page}] (filing_id={fid})\n{chunk.text}"
            if chunk.tables_md:
                block += "\nTables:\n" + "\n\n".join(chunk.tables_md)
            context_blocks.append(block)
            combined_context_parts.append(chunk.text + "\n" + "\n".join(chunk.tables_md))

    combined_context = "\n\n".join(combined_context_parts)
    sarvam = client or SarvamClient()
    model_used = "offline-extractive"

    if sarvam.is_configured:
        system_prompt = (
            "You are Bhav, a precise Indian equities analyst comparing multiple Indian corporate filings.\n"
            "STRICT RULES:\n"
            "1. Compare ONLY using facts and numbers explicitly present in the provided excerpts.\n"
            "2. NEVER invent, estimate, calculate derived ratios/differences/percentages, convert currencies, or extrapolate any figure not explicitly printed in the excerpts.\n"
            "3. Cite every metric inline using exact company and page tags like [Wipro, Page 1], [Reliance Industries, Page 1], or [HDFC Bank, Page 4].\n"
            "4. Include a clean Markdown comparison table (pipe-separated rows) covering EVERY requested metric for EACH company (do not omit any requested metric or sub-metric like NIM on total assets). Keep original units (\u20b9 crore, \u20b9 billion, %, $ million) intact.\n"
            "4b. Put exactly ONE headline value per metric per company cell: never list two alternative figures for the same metric in one cell. "
            "When a company reports both a headline consolidated figure (e.g. PAT including share of associates & JVs) and a subtotal (e.g. PAT before associates), use the headline consolidated figure and name the metric row accordingly (e.g. PAT incl. associates & JVs). "
            "Use the same metric definition consistently for the value and its YoY growth.\n"
            "4c. The table must include EVERY company being compared as its own column, in the order the excerpts are provided. "
            "Only include rows for the metrics explicitly requested in the comparison question; do not add rows for alternative definitions (e.g. PAT before associates) unless asked. "
            "For banks, use the bank's reported net revenue / total income when gross revenue is requested, and label the row accordingly.\n"
            "4d. Preserve the direction of every change: if the filing says a figure decreased or declined YoY, write the growth as negative (e.g. -1.9%), never as a positive number. "
            "Do not put citation tags in the table header row.\n"
            "4e. BANK & METRIC PRECISION: Strictly distinguish Gross NPA (GNPA) vs Net NPA (NNPA) — NEVER label Net NPA as Gross NPA or vice versa. "
            "Strictly distinguish Net Interest Income (NII) YoY growth vs Net Interest Margin (NIM) — NEVER attribute NII growth to NIM. "
            "If a requested metric or YoY change is not explicitly printed in a company's excerpt, write 'Not disclosed in excerpt' instead of guessing or extrapolating.\n"
            "4f. UNIT NORMALIZATION: Present monetary values consistently in ₹ crore as the primary unit for apples-to-apples comparison across Indian companies. "
            "If a filing reports in ₹ billion (1 billion = 100 crore, e.g. HDFC Bank ₹ 346.2 bn), write the normalized ₹ crore value with the exact filing figure in parentheses, e.g. '₹ 34,620 crore (₹ 346.2 bn)'. "
            "Write each currency symbol once per value (never '₹ 484.5 ₹ bn').\n"
            f"5. Respond in {lang_label}.\n"
            "6. Return valid JSON with keys: "
            '{"answer": "markdown comparison with [Company, Page X] citations", "spoken_summary": "concise <=70-word voice takeaway", "citations_by_filing": {"filing_id": [1]}}.'
        )
        user_prompt = (
            f"Filing Excerpts:\n{'\n\n---\n\n'.join(context_blocks)}\n\n"
            f"Comparison Question: {question}"
        )
        chat_res = await sarvam.chat_completion(
            [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            max_tokens=1100,
        )
        parsed = _parse_llm_json(chat_res.content)
        model_used = chat_res.model
    elif offline_fallback:
        parts: list[str] = []
        cite_map: dict[str, list[int]] = {}
        for fid in filing_ids:
            company = display_company_name(fid, indices[fid].filing.title)
            ext = _offline_extractive_answer(question, retrieved_by_filing[fid], filing_id=fid)
            pages = ext.get("cited_pages") or [c.page for c, _ in retrieved_by_filing[fid][:1]]
            cite_map[fid] = pages
            parts.append(f"**{company}**: {ext['answer']} [{company}, Page {pages[0] if pages else 1}]")
        parsed = {
            "answer": "\n\n".join(parts),
            "spoken_summary": f"Side-by-side comparison across {', '.join(display_company_name(f) for f in filing_ids)}.",
            "citations_by_filing": cite_map,
        }
    else:
        raise RuntimeError("SARVAM_API_KEY is required when offline_fallback=False.")

    answer_text = str(parsed.get("answer", "")).strip()
    spoken_summary = str(parsed.get("spoken_summary") or answer_text[:300]).strip()
    raw_cites = parsed.get("citations_by_filing") or {}

    citations: list[Citation] = []
    citations_by_filing: dict[str, list[int]] = {}
    for fid in filing_ids:
        company = display_company_name(fid, indices[fid].filing.title)
        hits = retrieved_by_filing[fid]
        pages_from_llm = raw_cites.get(fid) or raw_cites.get(company) or []
        valid_pages = {int(p) for p in pages_from_llm if str(p).isdigit()}
        inline_re = re.compile(rf"\[{re.escape(company)},\s*Page\s+(\d+)\]", re.IGNORECASE)
        for m in inline_re.finditer(answer_text):
            valid_pages.add(int(m.group(1)))
        matched = [
            Citation(
                page=chunk.page,
                chunk_id=chunk.chunk_id,
                score=score,
                snippet=chunk.text[:220].replace("\n", " "),
                filing_id=fid,
                company=company,
            )
            for chunk, score in hits
            if chunk.page in valid_pages
        ]
        if not matched and hits:
            matched = [
                Citation(
                    page=chunk.page,
                    chunk_id=chunk.chunk_id,
                    score=score,
                    snippet=chunk.text[:220].replace("\n", " "),
                    filing_id=fid,
                    company=company,
                )
                for chunk, score in hits[:2]
            ]
        matched = _dedupe_citations(matched)
        citations.extend(matched)
        citations_by_filing[fid] = sorted({c.page for c in matched})

    grounding = verify_numeric_grounding(answer_text, combined_context)
    latency_ms = round((time.perf_counter() - t0) * 1000, 1)

    return CompareResponse(
        filing_ids=filing_ids,
        question=question,
        language_code=language_code,
        answer=answer_text,
        spoken_summary=spoken_summary,
        citations=citations,
        citations_by_filing=citations_by_filing,
        grounding=grounding,
        latency_ms=latency_ms,
        model=model_used,
    )


def _extract_valid_flags(
    parsed: dict[str, Any],
    valid_pages: set[int],
    default_page: int,
) -> list[RedFlagItem]:
    raw_flags = parsed.get("flags") or []
    flags: list[RedFlagItem] = []
    if not isinstance(raw_flags, list):
        return flags
    for item in raw_flags[:5]:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title", "")).strip()
        metric = str(item.get("metric", "")).strip()
        detail = str(item.get("detail", "")).strip()
        if not title or not (detail or metric):
            continue
        if looks_like_raw_json(title) or looks_like_raw_json(detail):
            continue
        sev = str(item.get("severity", "watch")).lower().strip()
        if sev not in {"high", "medium", "watch"}:
            sev = "watch"
        try:
            pg = int(item.get("page", default_page))
        except (TypeError, ValueError):
            pg = default_page
        if pg not in valid_pages and valid_pages:
            pg = default_page
        flags.append(
            RedFlagItem(
                title=title,
                severity=sev,
                metric=metric,
                detail=detail or metric,
                page=pg,
            )
        )
    return flags


def _offline_red_flags(
    retrieved: list[tuple[DocumentChunk, float]],
    company: str,
) -> tuple[list[RedFlagItem], str]:
    flags: list[RedFlagItem] = []
    severities = ["high", "medium", "medium", "watch"]
    for i, (chunk, _) in enumerate(retrieved[:4]):
        lines = [ln.strip() for ln in chunk.text.splitlines() if len(ln.strip()) >= 20 and extract_numbers(ln)]
        snippet = lines[0] if lines else chunk.text[:160].replace("\n", " ")
        nums = extract_numbers(snippet)
        flags.append(
            RedFlagItem(
                title=f"Page {chunk.page} Financial Watch-Out",
                severity=severities[i % len(severities)],
                metric=str(nums[0]) if nums else f"Page {chunk.page}",
                detail=f"{snippet[:190]} [Page {chunk.page}]",
                page=chunk.page,
            )
        )
    summary = f"Extracted {len(flags)} grounded financial watch-outs for {company}."
    return flags, summary


async def scan_red_flags(
    index: FilingIndex,
    *,
    language_code: str = "en-IN",
    client: SarvamClient | None = None,
    offline_fallback: bool = True,
) -> RedFlagsResponse:
    """Extract 4-5 concrete, number-backed watch-outs, red flags, and guidance shifts."""
    t0 = time.perf_counter()
    company = display_company_name(index.filing.filing_id, index.filing.title)
    lang_label = SUPPORTED_LANGUAGES.get(language_code, {}).get("label", "English (India)")
    script_spec = STRICT_NATIVE_SCRIPT_RANGES.get(language_code)

    risk_query = (
        "risk watch-out decline contraction margin pressure debt net debt attrition "
        "NPA provisions guidance outlook slowdown YoY QoQ"
    )
    retrieved = index.retrieve(risk_query, top_k=6)
    seen_ids = {c.chunk_id for c, _ in retrieved}
    # Ensure opening highlight pages are represented
    for chunk in index.chunks:
        if chunk.page <= 4 and chunk.chunk_id not in seen_ids and len(retrieved) < 7:
            retrieved.append((chunk, 0.5))
            seen_ids.add(chunk.chunk_id)

    context_blocks = []
    for chunk, _ in retrieved:
        block = f"[Page {chunk.page}]\n{chunk.text}"
        if chunk.tables_md:
            block += "\nTables:\n" + "\n\n".join(chunk.tables_md)
        context_blocks.append(block)
    context_text = "\n\n".join(c.text + "\n" + "\n".join(c.tables_md) for c, _ in retrieved)

    valid_pages = {c.page for c, _ in retrieved}
    default_page = retrieved[0][0].page if retrieved else 1

    sarvam = client or SarvamClient()
    model_used = "offline-extractive"
    flags: list[RedFlagItem] = []
    spoken_summary = ""

    if sarvam.is_configured:
        script_rule = (
            f"Write ALL titles, details, and spoken_summary strictly in {lang_label} using {script_spec[0]} script "
            "(keep only company names, [Page N] tags, and exact numeric figures/units intact). NEVER fall back to English prose."
            if script_spec
            else f"Write titles, details, and spoken_summary in {lang_label} (keep numeric digits and currency units intact)."
        )
        system_prompt = (
            f"You are Bhav, a sharp institutional equity analyst scanning {company}'s filing for investor watch-outs.\n"
            "STRICT RULES:\n"
            "1. Extract 4 to 5 concrete, number-backed watch-outs, red flags, margin/growth decelerations, debt/asset-quality points, or guidance shifts.\n"
            "2. EVERY number and fact MUST come directly from the provided excerpts. NEVER invent or estimate figures. Preserve exact +/- signs and QoQ/YoY direction.\n"
            "3. Assign each item a severity: 'high', 'medium', or 'watch', an exact integer 'page', a concise 'metric' callout (e.g. '₹117,140 Cr Net Debt' or '13.8% Attrition'), and a grounded 'detail' with [Page X].\n"
            f"4. {script_rule}\n"
            "5. Return ONLY raw valid JSON (no markdown fences, no commentary) with keys: "
            '{"flags": [{"title": "...", "severity": "high|medium|watch", "metric": "...", "detail": "... [Page 1]", "page": 1}], "spoken_summary": "<=55-word voice summary in target language"}.'
        )
        user_prompt = f"Filing Excerpts:\n{'\n\n---\n\n'.join(context_blocks)}\n\nExtract 4-5 grounded investor red flags / watch-outs."
        base_messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]
        chat_res = await sarvam.chat_completion(base_messages, max_tokens=1800)
        parsed = _parse_red_flags_json(chat_res.content)
        model_used = chat_res.model
        flags = _extract_valid_flags(parsed, valid_pages, default_page)
        spoken_summary = str(parsed.get("spoken_summary") or "").strip()

        combined_check = " ".join(f"{f.title} {f.detail}" for f in flags) + " " + spoken_summary
        needs_retry = (
            len(flags) == 0
            or looks_like_raw_json(spoken_summary)
            or (script_spec is not None and not has_expected_script(combined_check, language_code))
        )
        if needs_retry:
            script_hint = (
                f" Write all text strictly in {lang_label} ({script_spec[0]} script)."
                if script_spec
                else f" Write all text in {lang_label}."
            )
            retry_messages = base_messages + [
                {
                    "role": "user",
                    "content": (
                        "Your previous output could not be parsed as clean structured JSON or missed the target script. "
                        "Return ONLY a single compact valid JSON object with 4 items in 'flags' and a short 'spoken_summary'. "
                        f"No markdown fences, no extra text.{script_hint}"
                    ),
                }
            ]
            retry_res = await sarvam.chat_completion(retry_messages, max_tokens=1800, temperature=0.0)
            retry_parsed = _parse_red_flags_json(retry_res.content)
            retry_flags = _extract_valid_flags(retry_parsed, valid_pages, default_page)
            retry_summary = str(retry_parsed.get("spoken_summary") or "").strip()
            if retry_flags:
                flags = retry_flags
                spoken_summary = retry_summary
                model_used = retry_res.model

        if not flags:
            # Never return empty or raw JSON braces — degrade to clean structured extraction and mark non-cacheable.
            flags, spoken_summary = _offline_red_flags(retrieved, company)
            model_used = "offline-extractive"
    elif offline_fallback:
        flags, spoken_summary = _offline_red_flags(retrieved, company)
    else:
        raise RuntimeError("SARVAM_API_KEY is required when offline_fallback=False.")

    if not spoken_summary or looks_like_raw_json(spoken_summary):
        spoken_summary = f"Found {len(flags)} investor watch-outs for {company}."

    cited_pages = {f.page for f in flags}
    citations = [
        Citation(
            page=chunk.page,
            chunk_id=chunk.chunk_id,
            score=score,
            snippet=chunk.text[:220].replace("\n", " "),
            filing_id=index.filing.filing_id,
            company=company,
        )
        for chunk, score in retrieved
        if chunk.page in cited_pages
    ]

    combined_flag_text = "\n".join(f"{f.title} {f.metric} {f.detail}" for f in flags)
    grounding = verify_numeric_grounding(combined_flag_text, context_text)
    latency_ms = round((time.perf_counter() - t0) * 1000, 1)

    return RedFlagsResponse(
        filing_id=index.filing.filing_id,
        language_code=language_code,
        flags=flags,
        spoken_summary=spoken_summary,
        citations=citations,
        grounding=grounding,
        latency_ms=latency_ms,
        model=model_used,
    )


async def score_filing_prism(
    index: FilingIndex,
    *,
    client: SarvamClient | None = None,
    excerpt: str | None = None,
) -> dict[str, Any]:
    """Run Sarvam Prism (POST /v2/systemone) calibrated pre-buy triage on a filing."""
    t0 = time.perf_counter()
    company_name = display_company_name(index.filing.filing_id, index.filing.title)
    if excerpt and excerpt.strip():
        state_text = excerpt.strip()[:6000]
        cited_pages = []
    else:
        top_chunks = index.retrieve("revenue profit pat margin gnpa debt guidance growth highlights", top_k=3)
        state_text = f"Company: {company_name}\n\n" + "\n\n".join(
            f"[Page {c.page}] {c.text[:1500]}" for c, _ in top_chunks
        )
        cited_pages = sorted({c.page for c, _ in top_chunks})

    questions = {
        "earnings_tone": {
            "type": "choice",
            "instructions": "Classify the overall financial tone of this Indian equity filing excerpt.",
            "criteria": {
                "bullish": "Solid revenue/PAT growth, healthy margins, and stable asset quality",
                "neutral": "Mixed, inline, or steady performance with no major surprise",
                "bearish": "Revenue/profit contraction, margin compression, or rising stress",
            },
        },
        "risk_severity": {
            "type": "score",
            "instructions": "Rate the investor red-flag risk level in this excerpt.",
            "criteria": ["very_low", "low", "moderate", "high", "critical"],
        },
        "pre_buy_caution": {
            "type": "noul",
            "instructions": "Should a retail investor pause and inspect footnotes before buying based on this excerpt?",
        },
        "primary_focus": {
            "type": "choice",
            "instructions": "What is the primary financial driver highlighted in this excerpt?",
            "criteria": {
                "growth_momentum": "Top-line or profit expansion",
                "margin_pressure": "Cost, EBITDA, or NIM compression",
                "asset_quality": "GNPA, NNPA, provisions, or credit cost",
                "balance_sheet_strength": "Capital adequacy, liquidity, cash flow, or low leverage",
            },
        },
    }

    sarvam = client or SarvamClient()
    if sarvam.is_configured:
        res = await sarvam.create_decision(state_text, questions)
        return {
            "filing_id": index.filing.filing_id,
            "company": company_name,
            "model": res.model,
            "latency_ms": res.latency_ms,
            "cited_pages": cited_pages,
            "decisions": res.answers,
            "usage": res.usage,
        }

    # Deterministic offline fallback for unit tests without live key
    latency_ms = round((time.perf_counter() - t0) * 1000, 1)
    return {
        "filing_id": index.filing.filing_id,
        "company": company_name,
        "model": "offline-prism-fallback",
        "latency_ms": latency_ms,
        "cited_pages": cited_pages,
        "decisions": {
            "earnings_tone": {"type": "choice", "choice": "neutral", "confidence": 0.5, "probabilities": {"bullish": 0.34, "neutral": 0.36, "bearish": 0.30}},
            "risk_severity": {"type": "score", "score": 1.5, "confidence": 0.5},
            "pre_buy_caution": {"type": "noul", "noul": 0.45},
            "primary_focus": {"type": "choice", "choice": "growth_momentum", "confidence": 0.5},
        },
        "usage": {},
    }

async def generate_cowork_research_memo(
    index: FilingIndex,
    *,
    client: SarvamClient | None = None,
    language_code: str = "en-IN",
    focus: str | None = None,
) -> dict[str, Any]:
    """Generate a structured multi-angle pre-buy Deep Research Memo via Sarvam Cowork Managed Agents."""
    company = display_company_name(index.filing.filing_id, index.filing.title)
    lang_label = SUPPORTED_LANGUAGES.get(language_code, {}).get("label", "English (India)")
    retrieval_q = (
        f"{company} consolidated revenue profit PAT EBITDA margin cash debt asset quality guidance risks outlook "
        + (focus or "")
    ).strip()
    retrieved = await index.retrieve_semantic(retrieval_q, top_k=5, client=client)
    if not retrieved:
        retrieved = [(c, 1.0) for c in index.chunks[:4]]

    context_blocks: list[str] = []
    available_pages: list[int] = []
    for chunk, _ in retrieved:
        if chunk.page not in available_pages:
            available_pages.append(chunk.page)
        block = f"[Page {chunk.page}]\n{chunk.text[:1600]}"
        if chunk.tables_md:
            block += "\nTables:\n" + "\n\n".join(t[:900] for t in chunk.tables_md[:2])
        context_blocks.append(block)
    context_str = "\n\n---\n\n".join(context_blocks)

    if client is None or not client.is_configured or not hasattr(client, "run_cowork_memo"):
        first_page = available_pages[0] if available_pages else 1
        second_page = available_pages[1] if len(available_pages) > 1 else first_page
        snippet = re.sub(r"\s+", " ", retrieved[0][0].text).strip()[:280] if retrieved else ""
        offline_memo = (
            f"### Investment Thesis\n"
            f"- {company}'s latest filing highlights core operational performance documented on [Page {first_page}].\n"
            f"- Key disclosures to review before investing are indexed across [Page {first_page}] and [Page {second_page}].\n\n"
            f"### Financial Highlights\n"
            f"- Filing excerpt: {snippet} [Page {first_page}]\n\n"
            f"### Bull Case & Bear Risks\n"
            f"- **Bull Case:** Verified headline scale and operating disclosures reported in the primary release [Page {first_page}].\n"
            f"- **Bear Risks:** Check footnote details, margin movement, and balance-sheet trends on [Page {second_page}] before sizing a position.\n\n"
            f"### Questions to Watch Next Quarter\n"
            f"- Can topline momentum and operating margins hold steady relative to [Page {first_page}]?\n"
            f"- Are there any one-off adjustments or cost pressures highlighted in the footnotes [Page {second_page}]?"
        )
        return {
            "filing_id": index.filing.filing_id,
            "company": company,
            "language_code": language_code,
            "memo_markdown": offline_memo,
            "cited_pages": available_pages[:3],
            "grounding": verify_numeric_grounding(offline_memo, context_str),
            "agent_id": "offline-preview",
            "session_id": "offline-preview",
            "response_id": "offline-preview",
            "latency_ms": 0.0,
            "product": "Sarvam Cowork (Offline Preview)",
        }

    focus_line = f"\nInvestor focus area: {focus.strip()}" if focus and focus.strip() else ""
    prompt = (
        f"Prepare a crisp, plain-English pre-buy Deep Research Memo for {company} based ONLY on the official filing excerpts below.\n"
        f"Respond in {lang_label}. Keep all numeric digits, currency units (₹ crore / ₹ billion / %), and [Page N] citation tags exact.\n"
        f"Structure the memo with exactly these 4 Markdown headings:\n"
        f"### Investment Thesis\n"
        f"### Financial Highlights\n"
        f"### Bull Case & Bear Risks\n"
        f"### Questions to Watch Next Quarter\n"
        f"Rules: Use 2-4 crisp bullet points per section. Every numeric figure MUST come strictly from the excerpts below and include its [Page N] citation inline. Never invent figures.{focus_line}\n\n"
        f"Filing Excerpts:\n{context_str}"
    )

    cowork_res = await client.run_cowork_memo(prompt)
    cited_pages = sorted(set(_extract_inline_pages(cowork_res.memo_markdown)))
    if not cited_pages:
        cited_pages = available_pages[:3]
    grounding = verify_numeric_grounding(cowork_res.memo_markdown, context_str)

    return {
        "filing_id": index.filing.filing_id,
        "company": company,
        "language_code": language_code,
        "memo_markdown": cowork_res.memo_markdown,
        "cited_pages": cited_pages,
        "grounding": grounding,
        "agent_id": cowork_res.agent_id,
        "session_id": cowork_res.session_id,
        "response_id": cowork_res.response_id,
        "latency_ms": cowork_res.latency_ms,
        "usage": cowork_res.usage,
        "product": "Sarvam Cowork",
    }


_MONEY_CHECK_DEFAULT_ITEMS = (
    ("growth", "Revenue / Growth Trend"),
    ("margins", "Margin & Profitability Direction"),
    ("balance_sheet", "Balance Sheet / Asset Quality"),
    ("watch_out", "Biggest Red Flag / Watch-Out"),
)


def _normalize_badge(raw: str | None, *, default: str = "amber", is_watch_out: bool = False) -> str:
    val = (raw or "").strip().lower()
    if is_watch_out:
        return "red" if val in {"red", "high", "critical", "bearish"} else "amber"
    if val in {"green", "positive", "strong", "healthy", "bullish", "low"}:
        return "green"
    if val in {"red", "negative", "weak", "high", "critical", "bearish"}:
        return "red"
    if val in {"amber", "neutral", "mixed", "moderate", "caution", "watch"}:
        return "amber"
    return default


def _offline_money_check_items(
    index: FilingIndex,
    retrieved: list[tuple[DocumentChunk, float]],
) -> tuple[str, list[dict[str, Any]]]:
    """Deterministic grounded fallback for the 4-point Pre-Buy Money Check Scorecard."""
    company = display_company_name(index.filing.filing_id, index.filing.title)
    chunks = [c for c, _ in retrieved] or index.chunks[:3]

    def _find_line(keywords: tuple[str, ...]) -> tuple[str, int]:
        for ch in chunks:
            for line in ch.text.splitlines():
                clean = line.strip(" -*•\t")
                if len(clean) < 18:
                    continue
                low = clean.lower()
                if any(k in low for k in keywords) and re.search(r"\d", clean):
                    return clean[:190], ch.page
        ch0 = chunks[0]
        first = next((l.strip() for l in ch0.text.splitlines() if len(l.strip()) > 20), ch0.text[:160])
        return first[:190], ch0.page

    g_line, g_pg = _find_line(("revenue", "net interest income", "nii", "profit", "pat", "income"))
    m_line, m_pg = _find_line(("margin", "ebitda", "nim", "operating", "cost"))
    b_line, b_pg = _find_line(("npa", "capital adequacy", "car", "cet", "debt", "cash", "deposits", "advances"))
    w_line, w_pg = _find_line(("provision", "npa", "attrition", "debt", "decline", "pressure", "capex", "risk"))

    items = [
        {
            "key": "growth",
            "title": "Revenue / Growth Trend",
            "badge": "green",
            "metric": f"{company} headline growth",
            "detail": f"{g_line} [Page {g_pg}]",
            "page": g_pg,
        },
        {
            "key": "margins",
            "title": "Margin & Profitability Direction",
            "badge": "amber",
            "metric": "Margin trajectory",
            "detail": f"{m_line} [Page {m_pg}]",
            "page": m_pg,
        },
        {
            "key": "balance_sheet",
            "title": "Balance Sheet / Asset Quality",
            "badge": "green",
            "metric": "Capital / balance sheet",
            "detail": f"{b_line} [Page {b_pg}]",
            "page": b_pg,
        },
        {
            "key": "watch_out",
            "title": "Biggest Red Flag / Watch-Out",
            "badge": "amber",
            "metric": "Key pre-buy watch-out",
            "detail": f"{w_line} [Page {w_pg}]",
            "page": w_pg,
        },
    ]
    return "Verify key watch-outs in the cited pages before buying.", items


async def generate_money_check_scorecard(
    index: FilingIndex,
    *,
    language_code: str = "en-IN",
    client: SarvamClient | None = None,
) -> dict[str, Any]:
    """Generate the 1-Click Pre-Buy Money Check 4-point scorecard + Sarvam Prism verification badge."""
    t0 = time.perf_counter()
    company = display_company_name(index.filing.filing_id, index.filing.title)
    lang = language_code if language_code in SUPPORTED_LANGUAGES else "en-IN"
    lang_label = SUPPORTED_LANGUAGES.get(lang, {}).get("label", "English (India)")
    sarvam = client or SarvamClient()

    query = f"{company} revenue profit PAT YoY margin EBITDA NIM GNPA NNPA debt cash capital adequacy provisions risks outlook"
    if sarvam.is_configured and hasattr(sarvam, "embed_documents"):
        retrieved = await index.retrieve_semantic(query, top_k=5, client=sarvam)
    else:
        retrieved = index.retrieve(query, top_k=5)
    if retrieved and all(c.page != 1 for c, _ in retrieved):
        p1 = next((c for c in index.chunks if c.page == 1), None)
        if p1 is not None:
            retrieved = [(p1, 1.0)] + list(retrieved[:4])

    context_blocks: list[str] = []
    valid_pages: set[int] = set()
    for ch, _ in retrieved:
        valid_pages.add(ch.page)
        blk = f"[Page {ch.page}]\n{ch.text}"
        if ch.tables_md:
            blk += "\nTables:\n" + "\n".join(ch.tables_md[:2])
        context_blocks.append(blk)
    context_text = "\n\n---\n\n".join(context_blocks)
    fallback_page = min(valid_pages) if valid_pages else 1

    async def _run_scorecard_llm() -> tuple[str, list[dict[str, Any]], str]:
        if not sarvam.is_configured:
            verdict, items = _offline_money_check_items(index, retrieved)
            return verdict, items, "offline-extractive"

        system_prompt = (
            f"You are Bhav's Pre-Buy Money Check analyst helping retail investors save money by spotting risks BEFORE buying {company}.\n"
            "Use ONLY facts and numbers explicitly printed in the filing excerpts below. NEVER invent figures.\n"
            f"Write all prose strictly in {lang_label}, keeping digits, units (₹ crore, ₹ billion, %), and [Page N] tags exact.\n"
            "Return ONLY valid JSON matching this exact schema:\n"
            "{\n"
            '  "overall_verdict": "1-sentence plain-language pre-buy takeaway (not investment advice)",\n'
            '  "items": [\n'
            '    {"key": "growth", "title": "Revenue / Growth Trend", "badge": "green|amber|red", "metric": "exact headline figure", "detail": "concise grounded sentence with [Page N]", "page": 1},\n'
            '    {"key": "margins", "title": "Margin & Profitability Direction", "badge": "green|amber|red", "metric": "exact margin figure", "detail": "concise grounded sentence with [Page N]", "page": 1},\n'
            '    {"key": "balance_sheet", "title": "Balance Sheet / Asset Quality", "badge": "green|amber|red", "metric": "exact balance-sheet/NPA/debt figure", "detail": "concise grounded sentence with [Page N]", "page": 1},\n'
            '    {"key": "watch_out", "title": "Biggest Red Flag / Watch-Out", "badge": "amber|red", "metric": "exact watch-out figure", "detail": "concise grounded watch-out with [Page N]", "page": 1}\n'
            "  ]\n"
            "}"
        )
        try:
            chat_res = await sarvam.chat_completion(
                [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": f"Filing Excerpts ({company}):\n{context_text}"},
                ],
                temperature=0.0,
                max_tokens=900,
            )
            parsed = _parse_llm_json(chat_res.content)
            raw_items = parsed.get("items")
            if not isinstance(raw_items, list) or len(raw_items) < 4:
                verdict, items = _offline_money_check_items(index, retrieved)
                return verdict, items, chat_res.model

            by_key = {str(it.get("key", "")).strip().lower(): it for it in raw_items if isinstance(it, dict)}
            normalized: list[dict[str, Any]] = []
            for idx_pos, (key, default_title) in enumerate(_MONEY_CHECK_DEFAULT_ITEMS):
                src = by_key.get(key) or (raw_items[idx_pos] if idx_pos < len(raw_items) and isinstance(raw_items[idx_pos], dict) else {})
                detail = str(src.get("detail") or "").strip()
                pg_raw = src.get("page")
                pg = int(pg_raw) if str(pg_raw).isdigit() and int(pg_raw) in valid_pages else None
                if pg is None:
                    inline_pgs = [p for p in _extract_inline_pages(detail) if p in valid_pages]
                    pg = inline_pgs[0] if inline_pgs else fallback_page
                if f"[Page {pg}]" not in detail and not _extract_inline_pages(detail):
                    detail = f"{detail} [Page {pg}]".strip()
                normalized.append(
                    {
                        "key": key,
                        "title": str(src.get("title") or default_title).strip() or default_title,
                        "badge": _normalize_badge(src.get("badge"), is_watch_out=(key == "watch_out")),
                        "metric": str(src.get("metric") or "").strip()[:120],
                        "detail": detail[:320],
                        "page": pg,
                    }
                )
            verdict = str(parsed.get("overall_verdict") or "").strip() or "Inspect cited pages before making any investment decision."
            return verdict, normalized, chat_res.model
        except Exception:
            verdict, items = _offline_money_check_items(index, retrieved)
            return verdict, items, "offline-extractive"

    async def _run_prism_safe() -> dict[str, Any]:
        try:
            return await score_filing_prism(index, client=sarvam)
        except Exception:
            return await score_filing_prism(index, client=SarvamClient(api_key=""))

    (overall_verdict, items, model_used), prism_res = await asyncio.gather(
        _run_scorecard_llm(),
        _run_prism_safe(),
    )

    cited_pages = sorted({int(it["page"]) for it in items if str(it.get("page", "")).isdigit()})
    citations = _dedupe_citations([
        asdict(
            Citation(
                page=ch.page,
                chunk_id=ch.chunk_id,
                score=score,
                snippet=ch.text[:220].replace("\n", " "),
                filing_id=index.filing.filing_id,
                company=company,
            )
        )
        for ch, score in retrieved
        if ch.page in set(cited_pages)
    ])
    combined_prose = overall_verdict + "\n" + "\n".join(f"{it['metric']} {it['detail']}" for it in items)
    grounding = verify_numeric_grounding(combined_prose, context_text)
    latency_ms = round((time.perf_counter() - t0) * 1000, 1)

    return {
        "filing_id": index.filing.filing_id,
        "company": company,
        "language_code": lang,
        "overall_verdict": overall_verdict,
        "items": items,
        "prism": {
            "model": prism_res.get("model", "sarvam-prism"),
            "decisions": prism_res.get("decisions", {}),
            "latency_ms": prism_res.get("latency_ms", 0.0),
        },
        "citations": citations,
        "cited_pages": cited_pages,
        "grounding": grounding,
        "latency_ms": latency_ms,
        "model": model_used,
    }
