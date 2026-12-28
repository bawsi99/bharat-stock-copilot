"""v11.12: keep every non-English audio-brief script in the target language's native script.

Bulbul follows the script of the text it is given. Hindi briefs were generated as
Hinglish (hi-IN permits Latin financial phrases), so long Latin runs such as
"Net income (before exceptional items)" or "Consolidated Net Debt (excluding lease
obligations) to EBITDAaL" made the voice switch to an English reading mid-clip.

localize_speech_text rewrites Latin-script words into the target script before TTS:
1. a curated glossary that translates common financial phrases/abbreviations into
   natural target-language wording (YoY -> साल-दर-साल, EBITDA -> एबिटा, ...);
2. Sarvam transliteration (English -> target script) for any remaining Latin words,
   batched into one request;
3. a deterministic offline letter-name fallback so no Latin word can ever reach
   Bulbul, even when transliteration is unavailable.
Numbers, currency symbols and percentages are preserved exactly.
"""

from __future__ import annotations

import re
from typing import Awaitable, Callable

NATIVE_SCRIPT_RANGES: dict[str, tuple[int, int]] = {
    "hi-IN": (0x0900, 0x097F),
    "mr-IN": (0x0900, 0x097F),
    "bn-IN": (0x0980, 0x09FF),
    "pa-IN": (0x0A00, 0x0A7F),
    "gu-IN": (0x0A80, 0x0AFF),
    "od-IN": (0x0B00, 0x0B7F),
    "ta-IN": (0x0B80, 0x0BFF),
    "te-IN": (0x0C00, 0x0C7F),
    "kn-IN": (0x0C80, 0x0CFF),
    "ml-IN": (0x0D00, 0x0D7F),
}

# Bump when the speech-script rules change so cached audio briefs regenerate.
SPEECH_SCRIPT_VERSION = "v1112"

_LATIN_WORD_RE = re.compile(r"(?:\d+)?[A-Za-z][A-Za-z\d]*(?:[.'’\-][A-Za-z\d]+)*\.?")
# Bracketed citation tags in any script, e.g. [Page 1], [పేజీ 1], [पृष्ठ 3].
_CITATION_RE = re.compile(r"\[\s*[^\d\]\n]{0,24}?\d+[^\d\]\n]{0,12}\]")

# Glossary: lowercase English phrase -> replacement, per language. Longest match wins.
_HI_GLOSSARY: dict[str, str] = {
    "year-on-year": "साल-दर-साल", "year on year": "साल-दर-साल", "year-over-year": "साल-दर-साल",
    "year over year": "साल-दर-साल", "yoy": "साल-दर-साल", "y-o-y": "साल-दर-साल", "y/y": "साल-दर-साल",
    "quarter-on-quarter": "तिमाही-दर-तिमाही", "quarter on quarter": "तिमाही-दर-तिमाही",
    "quarter-over-quarter": "तिमाही-दर-तिमाही", "quarter over quarter": "तिमाही-दर-तिमाही",
    "qoq": "तिमाही-दर-तिमाही", "q-o-q": "तिमाही-दर-तिमाही", "q/q": "तिमाही-दर-तिमाही",
    "sequentially": "पिछली तिमाही के मुकाबले", "sequential": "तिमाही-दर-तिमाही",
    "constant currency": "स्थिर मुद्रा", "non-gaap": "नॉन-गैप",
    "net income (before exceptional items)": "असाधारण मदों से पहले का शुद्ध लाभ",
    "before exceptional items": "असाधारण मदों से पहले",
    "exceptional items": "असाधारण मदें",
    "profit after tax": "कर के बाद लाभ", "net profit": "शुद्ध लाभ", "net income": "शुद्ध लाभ",
    "net revenue": "शुद्ध आय", "net interest income": "शुद्ध ब्याज आय",
    "net interest margin": "शुद्ध ब्याज मार्जिन",
    "consolidated net debt (excluding lease obligations) to ebitdaal":
        "समेकित शुद्ध कर्ज (लीज देनदारियों को छोड़कर) बनाम एबिटडाल",
    "excluding lease obligations": "लीज देनदारियों को छोड़कर",
    "lease obligations": "लीज देनदारियाँ",
    "net debt-to-ebitda": "शुद्ध कर्ज-बनाम-एबिटा", "debt-to-ebitda": "कर्ज-बनाम-एबिटा",
    "ebitda margin": "एबिटा मार्जिन", "ebitdaal": "एबिटडाल", "ebitda": "एबिटा",
    "operating margin": "ऑपरेटिंग मार्जिन",
    "india business": "भारत कारोबार", "key growth drivers": "मुख्य विकास चालक",
    "growth drivers": "विकास चालक", "average deposits": "औसत जमा",
    "average advances under management": "प्रबंधन के तहत औसत अग्रिम",
    "asset quality": "एसेट क्वालिटी", "gross npa ratio": "सकल एनपीए अनुपात",
    "gross npa": "सकल एनपीए", "net npa": "शुद्ध एनपीए", "ex-agri npas": "कृषि को छोड़कर एनपीए",
    "ex-agri": "कृषि को छोड़कर", "npas": "एनपीए", "npa": "एनपीए",
    "watch-outs": "ध्यान देने योग्य बातें", "watch-out": "ध्यान देने योग्य बात",
    "watchouts": "ध्यान देने योग्य बातें", "watchout": "ध्यान देने योग्य बात",
    "annualised": "वार्षिक आधार पर", "annualized": "वार्षिक आधार पर",
    "consolidated": "समेकित", "provisions": "प्रावधान", "postpaid": "पोस्टपेड",
    "pat": "पैट", "arpu": "एआरपीयू", "eps": "ईपीएस", "nim": "एनआईएम",
    "bps": "बेसिस पॉइंट",
    "million": "मिलियन", "mn": "मिलियन", "billion": "अरब", "bn": "अरब",
    "crores": "करोड़", "crore": "करोड़", "cr": "करोड़", "lakhs": "लाख", "lakh": "लाख",
    "bharti airtel": "भारती एयरटेल", "airtel": "एयरटेल", "reliance industries": "रिलायंस इंडस्ट्रीज",
    "reliance": "रिलायंस", "hdfc bank": "एचडीएफसी बैंक", "hdfc": "एचडीएफसी",
    "icici bank": "आईसीआईसीआई बैंक", "icici": "आईसीआईसीआई", "wipro": "विप्रो",
    "india": "भारत", "jio": "जियो", "it services": "आईटी सर्विसेज",
    "segment revenue": "सेगमेंट रेवेन्यू", "flat": "स्थिर", "us": "अमेरिकी डॉलर में",
    "rrvl": "आरआरवीएल", "o2c": "ओ2सी", "jpl": "जेपीएल",
}

_MR_GLOSSARY: dict[str, str] = {
    "yoy": "वार्षिक", "y-o-y": "वार्षिक", "qoq": "तिमाही-दर-तिमाही", "q-o-q": "तिमाही-दर-तिमाही",
    "ebitda": "एबिटा", "ebitdaal": "एबिटडाल", "pat": "पॅट",
}

GLOSSARIES: dict[str, dict[str, str]] = {
    "hi-IN": _HI_GLOSSARY,
    "mr-IN": _MR_GLOSSARY,
}

# Currency prefixes: "Rs 60,878 crore" -> "60,878 crore" + currency word after the amount.
_CURRENCY_WORDS: dict[str, str] = {
    "hi-IN": "रुपये", "mr-IN": "रुपये", "bn-IN": "টাকা", "pa-IN": "ਰੁਪਏ", "gu-IN": "રૂપિયા",
    "od-IN": "ଟଙ୍କା", "ta-IN": "ரூபாய்", "te-IN": "రూపాయలు", "kn-IN": "ರೂಪಾಯಿ", "ml-IN": "രൂപ",
}
_SPEECH_CRORE_WORDS = {
    "hi-IN": "करोड़", "mr-IN": "करोड़", "ta-IN": "கோடி", "te-IN": "కోట్లు", "kn-IN": "ಕೋಟಿ",
    "bn-IN": "কোটি", "gu-IN": "કરોડ", "ml-IN": "കോടി", "pa-IN": "ਕਰੋੜ", "od-IN": "କୋଟି",
}
_SPEECH_LAKH_WORDS = {
    "hi-IN": "लाख", "mr-IN": "लाख", "ta-IN": "லட்சம்", "te-IN": "లక్షలు", "kn-IN": "ಲಕ್ಷ",
    "bn-IN": "লাখ", "gu-IN": "લાખ", "ml-IN": "ലക്ഷം", "pa-IN": "ਲੱਖ", "od-IN": "ଲକ୍ଷ",
}
_SPEECH_LATIN_CRORE_RE = re.compile(
    r"(?<![A-Za-z])(?:crores|crore)(?![A-Za-z])|(?<=\d)cr(?![A-Za-z])|(?<=\d )cr(?![A-Za-z])", re.IGNORECASE
)
_SPEECH_LATIN_LAKH_RE = re.compile(r"(?<![A-Za-z])(?:lakhs|lakh)(?![A-Za-z])", re.IGNORECASE)

_UNIT_ALT = (
    r"करोड़|करोड|crores?|Cr|लाख|lakhs?|अरब|billions?|bn|millions?|mn|"
    r"கோடி|কোটি|కోట్ల\w*|ಕೋಟಿ|കോടി|કરોડ|ਕਰੋੜ|କୋଟି|பில்லியன்|மில்லியன்|বিলিয়ন|মিলিয়ন|బిలియన్|మిలియన్|ಬಿಲಿಯನ್|ബില്യൺ|બિલિયન|ਬਿਲੀਅਨ|ବିଲିୟନ"
)
_RS_PREFIX_RE = re.compile(
    r"(?:\b(?:Rs|INR)\.?|₹)\s*(\d[\d,]*(?:\.\d+)?)(\s*(?:" + _UNIT_ALT + r")(?![A-Za-z]))?",
    re.IGNORECASE,
)

# Fiscal tags: Q2 FY27, Q2'26, 2Q FY27, 1H FY27, H1, 9M, FY27.
_QUARTER_RE = re.compile(r"\b(?:Q([1-4])|([1-4])Q)(?:\s*['’]\s*(\d{2})|\s+(\d{2})(?!\d))?\b", re.IGNORECASE)
_HALF_RE = re.compile(r"\b(?:H([12])|([12])H)\b", re.IGNORECASE)
_NINE_MONTH_RE = re.compile(r"\b9M\b", re.IGNORECASE)
_FY_RE = re.compile(r"\bFY\s*['’]?\s*(\d{2,4})\b", re.IGNORECASE)

# Letter names used by the offline fallback (always native script).
_DEVA_LETTERS = dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", [
    "ए", "बी", "सी", "डी", "ई", "एफ", "जी", "एच", "आई", "जे", "के", "एल", "एम",
    "एन", "ओ", "पी", "क्यू", "आर", "एस", "टी", "यू", "वी", "डब्ल्यू", "एक्स", "वाई", "जेड"]))


def is_native_language(language_code: str | None) -> bool:
    return (language_code or "") in NATIVE_SCRIPT_RANGES


def latin_words(text: str) -> list[str]:
    return _LATIN_WORD_RE.findall(text or "")


def has_latin_words(text: str) -> bool:
    return bool(_LATIN_WORD_RE.search(text or ""))


def _glossary_sub(text: str, glossary: dict[str, str]) -> str:
    if not glossary:
        return text
    keys = sorted(glossary, key=len, reverse=True)
    pattern = re.compile(
        r"(?<![A-Za-z])(?:" + "|".join(re.escape(k) for k in keys) + r")(?![A-Za-z])",
        re.IGNORECASE,
    )
    return pattern.sub(lambda m: glossary[m.group(0).lower()], text)


def _currency_sub(text: str, language_code: str) -> str:
    word = _CURRENCY_WORDS.get(language_code)
    if not word:
        return text

    def _sub(m: re.Match[str]) -> str:
        amount = m.group(1)
        unit = (m.group(2) or "").strip()
        if unit.lower() in {"crore", "crores", "cr"}:
            unit = _SPEECH_CRORE_WORDS.get(language_code, unit)
        elif unit.lower() in {"lakh", "lakhs"}:
            unit = _SPEECH_LAKH_WORDS.get(language_code, unit)
        return f"{amount} {unit} {word}" if unit else f"{amount} {word}"

    return _RS_PREFIX_RE.sub(_sub, text)


_Q_WORDS = {
    "ta-IN": "க்யூ", "te-IN": "క్యూ", "kn-IN": "ಕ್ಯೂ", "bn-IN": "কিউ", "gu-IN": "ક્યૂ",
    "ml-IN": "ക്യു", "pa-IN": "ਕਿਊ", "od-IN": "କ୍ୟୁ",
}
_FY_WORDS = {
    "ta-IN": "எஃப்ஒய்", "te-IN": "ఎఫ్వై", "kn-IN": "ಎಫ್‌ವೈ", "bn-IN": "এফওয়াই", "gu-IN": "એફવાય",
    "ml-IN": "എഫ്വൈ", "pa-IN": "ਐਫ ਵਾਈ", "od-IN": "ଏଫ୍‌ୱାଇ",
}
_H_WORDS = {
    "ta-IN": "எச்", "te-IN": "హెచ్", "kn-IN": "ಎಚ್", "bn-IN": "এইচ", "gu-IN": "એચ",
    "ml-IN": "എച്ച്", "pa-IN": "ਐਚ", "od-IN": "ଏଚ୍",
}


def _fiscal_sub(text: str, language_code: str) -> str:
    if language_code not in NATIVE_SCRIPT_RANGES:
        return text
    hindi = language_code in {"hi-IN", "mr-IN"}
    qw = "क्यू" if hindi else _Q_WORDS[language_code]
    fw = "वित्त वर्ष " if hindi else _FY_WORDS[language_code] + " "
    hw = "एच" if hindi else _H_WORDS[language_code]
    nw = "नौ महीने" if hindi else "9" + {"ta-IN": " மாத", "te-IN": " నెలల", "kn-IN": " ತಿಂಗಳ", "bn-IN": " মাস", "gu-IN": " મહિના", "ml-IN": " മാസ", "pa-IN": " ਮਹੀਨੇ", "od-IN": " ମାସ"}[language_code]

    def _q(m: re.Match[str]) -> str:
        num = m.group(1) or m.group(2)
        year = m.group(3) or m.group(4)
        return f"{qw}{num}" + (f" {year}" if year else "")

    text = _QUARTER_RE.sub(_q, text)
    text = _HALF_RE.sub(lambda m: hw + (m.group(1) or m.group(2)), text)
    text = _NINE_MONTH_RE.sub(nw, text)
    text = _FY_RE.sub(lambda m: fw + m.group(1), text)
    return text


# Unicode offsets from the Devanagari block to the other Indic blocks.
_BLOCK_OFFSET = {
    "hi-IN": 0x000, "mr-IN": 0x000, "bn-IN": 0x080, "pa-IN": 0x100, "gu-IN": 0x180,
    "od-IN": 0x200, "ta-IN": 0x280, "te-IN": 0x300, "kn-IN": 0x380, "ml-IN": 0x400,
}


def _script_shift(text: str, language_code: str) -> str:
    off = _BLOCK_OFFSET.get(language_code, 0)
    if not off:
        return text
    return "".join(chr(ord(ch) + off) if 0x0900 <= ord(ch) <= 0x097F else ch for ch in text)


def _offline_fallback(text: str, language_code: str) -> str:
    """Spell leftover Latin words with native-script letter names (deterministic, no network)."""

    def _sub(m: re.Match[str]) -> str:
        names = [_DEVA_LETTERS[ch.upper()] for ch in m.group(0) if ch.isalpha()]
        digits = "".join(ch for ch in m.group(0) if ch.isdigit())
        return _script_shift(" ".join(names), language_code) + digits

    return _LATIN_WORD_RE.sub(_sub, text)


def prepare_speech_text(text: str, language_code: str) -> str:
    """Deterministic offline part: citations, currency, glossary, fiscal tags."""
    if not text or not is_native_language(language_code):
        return text
    out = _CITATION_RE.sub("", text)
    out = out.replace("`", "")
    out = _currency_sub(out, language_code)
    out = _glossary_sub(out, GLOSSARIES.get(language_code, {}))
    out = _fiscal_sub(out, language_code)
    # v12.4: any remaining English crore/lakh (e.g. without a ₹/Rs prefix) is localized too.
    if language_code in _SPEECH_CRORE_WORDS:
        out = _SPEECH_LATIN_CRORE_RE.sub(_SPEECH_CRORE_WORDS[language_code], out)
        out = _SPEECH_LATIN_LAKH_RE.sub(_SPEECH_LAKH_WORDS[language_code], out)
    out = re.sub(r"\s+([,.।])", r"\1", out)
    return re.sub(r"\s{2,}", " ", out).strip()


Transliterator = Callable[[str, str], Awaitable[str]]

_SEP = " | "


async def localize_speech_text(
    text: str,
    language_code: str,
    transliterate: Transliterator | None = None,
) -> str:
    """Rewrite text so a non-English brief contains no Latin-script words."""
    if not text or not is_native_language(language_code):
        return text
    out = prepare_speech_text(text, language_code)
    words = latin_words(out)
    if words and transliterate is not None:
        unique = list(dict.fromkeys(words))
        try:
            rendered = await transliterate(_SEP.join(unique), language_code)
            parts = [p.strip() for p in (rendered or "").split("|")]
            if len(parts) == len(unique) and all(parts):
                mapping = dict(zip(unique, parts))
                out = _LATIN_WORD_RE.sub(lambda m: mapping.get(m.group(0), m.group(0)), out)
        except Exception:
            pass
    if has_latin_words(out):
        out = _offline_fallback(out, language_code)
    out = re.sub(r"\s+([,.।])", r"\1", out)
    return re.sub(r"\s{2,}", " ", out).strip()
