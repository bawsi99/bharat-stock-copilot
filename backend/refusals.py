"""Day-1 P0.1: user-facing answer sanitizer + wrong-company / out-of-scope refusals.

- ``sanitize_user_facing_answer`` strips internal metadata that models sometimes echo
  into prose ("abstained: true.", '"abstained": false', JSON wrappers, raw model ids).
- ``detect_other_company`` finds when a question explicitly names a company other than
  the one whose filing is open (English, romanized Hinglish, native scripts), while
  treating a company's own subsidiaries (HDB Financial, HDFC Securities, Jio, ...) as
  part of the parent.
- ``build_scope_refusal`` returns a crisp localized refusal in all 11 UI languages.
"""

from __future__ import annotations

import json
import re
from typing import Any

try:  # native-script aliases already maintained for company search
    from backend.instruments import NATIVE_COMPANY_ALIASES
except Exception:  # pragma: no cover - defensive
    NATIVE_COMPANY_ALIASES = {}


# ---------------------------------------------------------------------------
# Sanitizer
# ---------------------------------------------------------------------------

_Q = r"[\"'\u201c\u201d\u2018\u2019\x60]?"
_META_FLAG_RE = re.compile(
    _Q + r"\babstained\b" + _Q + r"\s*[:=]\s*" + _Q + r"(?:true|false)\b" + _Q + r"\s*[,.;]?",
    re.IGNORECASE,
)
_RAW_MODEL_RE = re.compile(
    r"\s*[\(\[]?\b(?:sarvam-\d+b(?:-[\w.]+)?|offline-extractive)\b[\)\]]?",
    re.IGNORECASE,
)
_FENCE_RE = re.compile(r"^\s*\x60{3}(?:json)?\s*|\s*\x60{3}\s*$", re.IGNORECASE)
_LEADING_JSON_KEY_RE = re.compile(
    r"^\s*\{?\s*[\"'](?:answer|spoken_summary|response|text|content)[\"']\s*:\s*[\"']?",
    re.IGNORECASE,
)
_TRAILING_JSON_RE = re.compile(
    r"[\"']?\s*,\s*[\"'](?:spoken_summary|cited_pages|abstained|citations|answer)[\"']\s*:.*$",
    re.IGNORECASE | re.DOTALL,
)


def _unwrap_json_object(text: str) -> str:
    s = _FENCE_RE.sub("", text.strip()).strip()
    if not (s.startswith("{") and '"' in s):
        return text
    try:
        obj = json.loads(s)
    except Exception:
        obj = None
    if isinstance(obj, dict):
        for key in ("answer", "spoken_summary", "explanation", "text", "response"):
            val = obj.get(key)
            if isinstance(val, str) and val.strip():
                return val
    stripped = _LEADING_JSON_KEY_RE.sub("", s, count=1)
    if stripped != s:
        stripped = _TRAILING_JSON_RE.sub("", stripped)
        stripped = stripped.rstrip().rstrip("}").rstrip()
        if stripped.endswith('"'):
            stripped = stripped[:-1]
        return stripped.replace('\\"', '"').replace("\\n", "\n")
    return text


def sanitize_user_facing_answer(text: Any) -> Any:
    """Remove internal metadata / JSON-wrapper leaks from user-visible prose."""
    if not isinstance(text, str) or not text:
        return text
    original = text
    out = text
    for _ in range(3):
        prev = out
        out = _unwrap_json_object(out)
        out = _META_FLAG_RE.sub(" ", out)
        if out == prev:
            break
    if _RAW_MODEL_RE.search(out):
        out = _RAW_MODEL_RE.sub("", out)
    if out == original:
        return original
    out = re.sub(r"[ \t]{2,}", " ", out)
    out = re.sub(r"\s+([,.;:!?।])", r"\1", out)
    out = re.sub(r"^\s*[,.;:\-–—]+\s*", "", out)
    return out.strip()


_TEXT_KEYS = (
    "answer",
    "spoken_summary",
    "spoken_text",
    "explanation",
    "actual_filing_fact",
    "headline",
    "verdict_detail",
    "summary",
)


def sanitize_payload_texts(payload: Any, keys: tuple[str, ...] = _TEXT_KEYS) -> Any:
    """Sanitize user-facing text fields of a response payload (in place, returns payload)."""
    if not isinstance(payload, dict):
        return payload
    for key in keys:
        if isinstance(payload.get(key), str):
            payload[key] = sanitize_user_facing_answer(payload[key])
    for nested in ("brief", "qa"):
        if isinstance(payload.get(nested), dict):
            sanitize_payload_texts(payload[nested], keys)
    return payload


# ---------------------------------------------------------------------------
# Company detection
# ---------------------------------------------------------------------------

# key -> display name, preloaded filing id (or None), latin aliases, subsidiary aliases
_COMPANIES: dict[str, dict[str, Any]] = {
    "HDFCBANK": {
        "name": "HDFC Bank",
        "filing_id": "hdfc_bank_q2_fy27",
        "aliases": ["hdfc bank", "hdfcbank", "hdfc"],
        "subsidiaries": [
            "hdb financial", "hdb financial services", "hdbfs", "hdb", "hdfc securities",
            "hdfc life", "hdfc ergo", "hdfc amc", "hdfc mutual fund", "hdfc asset management",
            "hdfc credila", "hdfc sales", "एचडीएफसी लाइफ", "एचडीबी",
        ],
    },
    "ICICIBANK": {
        "name": "ICICI Bank",
        "filing_id": "icici_bank_q2_fy27",
        "aliases": ["icici bank", "icicibank", "icici"],
        "subsidiaries": [
            "icici prudential", "icici lombard", "icici securities", "icici direct",
            "icici home finance", "icici amc", "icici mutual fund",
        ],
    },
    "RELIANCE": {
        "name": "Reliance Industries",
        "filing_id": "reliance_q2_fy27",
        "aliases": ["reliance industries", "reliance", "ril"],
        "subsidiaries": [
            "jio", "reliance jio", "jio platforms", "jiohotstar", "reliance retail", "rrvl",
            "reliance retail ventures", "network18", "jiocinema", "रिलायंस जियो", "जियो",
        ],
    },
    "WIPRO": {"name": "Wipro", "filing_id": "wipro_q2_fy27", "aliases": ["wipro"], "subsidiaries": []},
    "BHARTIARTL": {
        "name": "Bharti Airtel",
        "filing_id": "bharti_airtel_q2_fy27",
        "aliases": ["bharti airtel", "bhartiartl", "airtel", "bharti"],
        "subsidiaries": ["airtel africa", "airtel payments bank", "indus towers"],
    },
    "TCS": {
        "name": "TCS",
        "filing_id": None,
        "aliases": ["tcs", "tata consultancy services", "tata consultancy"],
        "subsidiaries": [],
    },
    "INFY": {"name": "Infosys", "filing_id": None, "aliases": ["infosys", "infy"], "subsidiaries": []},
    "SBIN": {
        "name": "State Bank of India",
        "filing_id": None,
        "aliases": ["sbi", "sbin", "state bank of india", "state bank"],
        "subsidiaries": ["sbi life", "sbi cards", "sbi card", "sbi mutual fund"],
    },
    "TMCV": {"name": "Tata Motors", "filing_id": None, "aliases": ["tata motors", "tatamotors"], "subsidiaries": []},
    "ITC": {"name": "ITC", "filing_id": None, "aliases": ["itc", "itc limited"], "subsidiaries": []},
    "ETERNAL": {"name": "Zomato (Eternal)", "filing_id": None, "aliases": ["zomato", "eternal ltd", "eternal limited"], "subsidiaries": ["blinkit"]},
    "PAYTM": {"name": "Paytm", "filing_id": None, "aliases": ["paytm", "one97"], "subsidiaries": []},
    "KOTAKBANK": {"name": "Kotak Mahindra Bank", "filing_id": None, "aliases": ["kotak", "kotak mahindra", "kotak bank", "kotakbank"], "subsidiaries": []},
    "AXISBANK": {"name": "Axis Bank", "filing_id": None, "aliases": ["axis bank", "axisbank"], "subsidiaries": []},
    "BAJFINANCE": {"name": "Bajaj Finance", "filing_id": None, "aliases": ["bajaj finance", "bajfinance"], "subsidiaries": []},
    "LT": {"name": "L&T", "filing_id": None, "aliases": ["l&t", "l & t", "larsen & toubro", "larsen and toubro", "larsen"], "subsidiaries": []},
    "MARUTI": {"name": "Maruti Suzuki", "filing_id": None, "aliases": ["maruti", "maruti suzuki"], "subsidiaries": []},
    "HINDUNILVR": {"name": "Hindustan Unilever", "filing_id": None, "aliases": ["hindustan unilever", "hul"], "subsidiaries": []},
    "SUNPHARMA": {"name": "Sun Pharma", "filing_id": None, "aliases": ["sun pharma", "sun pharmaceutical"], "subsidiaries": []},
    "ADANIENT": {"name": "Adani Enterprises", "filing_id": None, "aliases": ["adani enterprises", "adani"], "subsidiaries": ["adani ports", "adani green", "adani power"]},
    "NTPC": {"name": "NTPC", "filing_id": None, "aliases": ["ntpc"], "subsidiaries": []},
    "POWERGRID": {"name": "Power Grid", "filing_id": None, "aliases": ["power grid", "powergrid"], "subsidiaries": []},
    "HCLTECH": {"name": "HCLTech", "filing_id": None, "aliases": ["hcltech", "hcl tech", "hcl technologies"], "subsidiaries": []},
    "TECHM": {"name": "Tech Mahindra", "filing_id": None, "aliases": ["tech mahindra", "techm"], "subsidiaries": []},
    "TITAN": {"name": "Titan", "filing_id": None, "aliases": ["titan company"], "subsidiaries": []},
    "ASIANPAINT": {"name": "Asian Paints", "filing_id": None, "aliases": ["asian paints"], "subsidiaries": []},
}

_FILING_TO_KEY = {v["filing_id"]: k for k, v in _COMPANIES.items() if v["filing_id"]}


def _norm(text: str) -> str:
    s = str(text or "").replace("\u200c", "").replace("\u200d", "").casefold()
    return re.sub(r"\s+", " ", s)


def _alias_pattern(alias: str) -> re.Pattern[str]:
    a = _norm(alias)
    esc = re.escape(a).replace(r"\ ", r"\s+")
    if re.fullmatch(r"[a-z0-9&.\s]+", a):
        return re.compile(r"(?<![a-z0-9])" + esc + r"(?![a-z0-9])")
    # Native scripts: allow attached case suffixes (टीसीएसचा) but not a leading letter.
    return re.compile(r"(?<![^\W\d_])" + esc)


_ALIAS_INDEX: list[tuple[re.Pattern[str], str, bool]] | None = None


def _alias_index() -> list[tuple[re.Pattern[str], str, bool]]:
    global _ALIAS_INDEX
    if _ALIAS_INDEX is None:
        rows: list[tuple[str, str, bool]] = []
        for key, spec in _COMPANIES.items():
            for a in spec["aliases"]:
                rows.append((a, key, False))
            for a in spec["subsidiaries"]:
                rows.append((a, key, True))
            for a in NATIVE_COMPANY_ALIASES.get(key, []):
                rows.append((a, key, False))
        # Longest alias first so "hdfc life" claims its span before "hdfc".
        rows.sort(key=lambda r: len(r[0]), reverse=True)
        _ALIAS_INDEX = [(_alias_pattern(a), k, sub) for a, k, sub in rows]
    return _ALIAS_INDEX


def current_company_key(filing_id: str, company_name: str | None = None) -> str | None:
    fid = str(filing_id or "").strip().lower()
    if fid in _FILING_TO_KEY:
        return _FILING_TO_KEY[fid]
    candidates: list[str] = []
    if fid.startswith("live_"):
        candidates.append(fid[5:].replace("_", " "))
    if company_name:
        candidates.append(str(company_name))
    for cand in candidates:
        c = _norm(cand)
        if c.replace(" ", "").upper() in _COMPANIES:
            return c.replace(" ", "").upper()
        for pat, key, _sub in _alias_index():
            if pat.search(c):
                return key
    return None


def mentioned_companies(question: str) -> list[tuple[str, bool]]:
    """Return [(company_key, is_subsidiary_mention)] in order of appearance."""
    q = _norm(question)
    spans: list[tuple[int, int, str, bool]] = []
    for pat, key, sub in _alias_index():
        for m in pat.finditer(q):
            if any(m.start() < e and m.end() > s for s, e, _, _ in spans):
                continue
            spans.append((m.start(), m.end(), key, sub))
    spans.sort()
    out: list[tuple[str, bool]] = []
    for _, _, key, sub in spans:
        if key not in [k for k, _ in out]:
            out.append((key, sub))
    return out


def detect_other_company(
    question: str, filing_id: str, company_name: str | None = None
) -> dict[str, Any] | None:
    """If the question explicitly asks about a different company, describe it."""
    current = current_company_key(filing_id, company_name)
    if current is None:
        return None
    mentions = mentioned_companies(question)
    if not mentions:
        return None
    if any(k == current for k, _ in mentions):
        # The open company is named too (comparison phrasing); let grounded Q&A handle it.
        return None
    key = mentions[0][0]
    spec = _COMPANIES[key]
    return {
        "requested_key": key,
        "requested_company": spec["name"],
        "suggested_filing_id": spec["filing_id"],
        "current_key": current,
        "current_company": _COMPANIES[current]["name"],
    }


_OUT_OF_SCOPE_RE = re.compile(
    r"\b(?:weather|temperature|forecast|cricket|ipl score|football|recipe|recipes|movie|movies|horoscope|joke|jokes)\b"
    r"|मौसम|क्रिकेट|रेसिपी|வானிலை|கிரிக்கெட்|వాతావరణం|క్రికెట్|હવામાન|ପାଣିପାଗ|আবহাওয়া|हवामान|കാലാവസ്ഥ|ਮੌਸਮ",
    re.IGNORECASE,
)
_FINANCE_HINT_RE = re.compile(
    r"profit|revenue|income|margin|filing|result|share|stock|growth|loan|deposit|npa|nim|ebitda|quarter|"
    r"मुनाफ|राजस्व|आय|लाभ|வருவாய்|லாப|આવક|નફો|ଲାଭ|ରାଜସ୍ୱ",
    re.IGNORECASE,
)


def is_out_of_scope_question(question: str) -> bool:
    q = _norm(question)
    return bool(_OUT_OF_SCOPE_RE.search(q)) and not _FINANCE_HINT_RE.search(q) and not mentioned_companies(q)


# ---------------------------------------------------------------------------
# Localized refusal text
# ---------------------------------------------------------------------------

_WRONG_COMPANY_SWITCH: dict[str, str] = {
    "en-IN": "The filing currently open is {current}. {requested} is not covered in this filing. Switch to the {requested} filing, or search for and upload its NSE/BSE filing.",
    "hi-IN": "अभी खुली हुई फाइलिंग {current} की है। {requested} इस फाइलिंग में शामिल नहीं है। {requested} की फाइलिंग पर स्विच करें, या उसकी NSE/BSE फाइलिंग खोजें या अपलोड करें।",
    "ta-IN": "இப்போது திறந்திருக்கும் ஃபைலிங் {current} நிறுவனத்தினுடையது. {requested} இந்த ஃபைலிங்கில் இல்லை. {requested} ஃபைலிங்கிற்கு மாறவும், அல்லது அதன் NSE/BSE ஃபைலிங்கைத் தேடவும் அல்லது பதிவேற்றவும்.",
    "te-IN": "ప్రస్తుతం తెరిచి ఉన్న ఫైలింగ్ {current} కంపెనీది. {requested} ఈ ఫైలింగ్‌లో లేదు. {requested} ఫైలింగ్‌కు మారండి, లేదా దాని NSE/BSE ఫైలింగ్‌ను వెతకండి లేదా అప్‌లోడ్ చేయండి.",
    "kn-IN": "ಈಗ ತೆರೆದಿರುವ ಫೈಲಿಂಗ್ {current} ಕಂಪನಿಯದು. {requested} ಈ ಫೈಲಿಂಗ್‌ನಲ್ಲಿ ಇಲ್ಲ. {requested} ಫೈಲಿಂಗ್‌ಗೆ ಬದಲಿಸಿ, ಅಥವಾ ಅದರ NSE/BSE ಫೈಲಿಂಗ್ ಅನ್ನು ಹುಡುಕಿ ಅಥವಾ ಅಪ್‌ಲೋಡ್ ಮಾಡಿ.",
    "bn-IN": "এখন খোলা ফাইলিংটি {current}-এর। {requested} এই ফাইলিংয়ে নেই। {requested}-এর ফাইলিংয়ে যান, অথবা তার NSE/BSE ফাইলিং খুঁজুন বা আপলোড করুন।",
    "mr-IN": "सध्या उघडलेली फाइलिंग {current} ची आहे. {requested} या फाइलिंगमध्ये नाही. {requested} च्या फाइलिंगवर जा, किंवा त्याची NSE/BSE फाइलिंग शोधा किंवा अपलोड करा.",
    "gu-IN": "હાલમાં ખુલેલી ફાઇલિંગ {current} ની છે. {requested} આ ફાઇલિંગમાં નથી. {requested} ની ફાઇલિંગ પર જાઓ, અથવા તેની NSE/BSE ફાઇલિંગ શોધો અથવા અપલોડ કરો.",
    "ml-IN": "ഇപ്പോൾ തുറന്നിരിക്കുന്ന ഫയലിംഗ് {current} ന്റേതാണ്. {requested} ഈ ഫയലിംഗിൽ ഇല്ല. {requested} ഫയലിംഗിലേക്ക് മാറുക, അല്ലെങ്കിൽ അതിന്റെ NSE/BSE ഫയലിംഗ് തിരയുകയോ അപ്‌ലോഡ് ചെയ്യുകയോ ചെയ്യുക.",
    "pa-IN": "ਹੁਣ ਖੁੱਲ੍ਹੀ ਫਾਈਲਿੰਗ {current} ਦੀ ਹੈ। {requested} ਇਸ ਫਾਈਲਿੰਗ ਵਿੱਚ ਨਹੀਂ ਹੈ। {requested} ਦੀ ਫਾਈਲਿੰਗ 'ਤੇ ਜਾਓ, ਜਾਂ ਉਸ ਦੀ NSE/BSE ਫਾਈਲਿੰਗ ਖੋਜੋ ਜਾਂ ਅੱਪਲੋਡ ਕਰੋ।",
    "od-IN": "ବର୍ତ୍ତମାନ ଖୋଲା ଥିବା ଫାଇଲିଂଟି {current} ର। {requested} ଏହି ଫାଇଲିଂରେ ନାହିଁ। {requested} ର ଫାଇଲିଂକୁ ଯାଆନ୍ତୁ, କିମ୍ବା ଏହାର NSE/BSE ଫାଇଲିଂ ଖୋଜନ୍ତୁ କିମ୍ବା ଅପଲୋଡ୍ କରନ୍ତୁ।",
}

_WRONG_COMPANY_SEARCH: dict[str, str] = {
    "en-IN": "The filing currently open is {current}. {requested} is not covered in this filing. Search for {requested} and open or upload its NSE/BSE filing to ask about it.",
    "hi-IN": "अभी खुली हुई फाइलिंग {current} की है। {requested} इस फाइलिंग में शामिल नहीं है। {requested} के बारे में पूछने के लिए उसे खोजें और उसकी NSE/BSE फाइलिंग खोलें या अपलोड करें।",
    "ta-IN": "இப்போது திறந்திருக்கும் ஃபைலிங் {current} நிறுவனத்தினுடையது. {requested} இந்த ஃபைலிங்கில் இல்லை. {requested} பற்றிக் கேட்க அதைத் தேடி அதன் NSE/BSE ஃபைலிங்கைத் திறக்கவும் அல்லது பதிவேற்றவும்.",
    "te-IN": "ప్రస్తుతం తెరిచి ఉన్న ఫైలింగ్ {current} కంపెనీది. {requested} ఈ ఫైలింగ్‌లో లేదు. {requested} గురించి అడగడానికి దాన్ని వెతికి దాని NSE/BSE ఫైలింగ్‌ను తెరవండి లేదా అప్‌లోడ్ చేయండి.",
    "kn-IN": "ಈಗ ತೆರೆದಿರುವ ಫೈಲಿಂಗ್ {current} ಕಂಪನಿಯದು. {requested} ಈ ಫೈಲಿಂಗ್‌ನಲ್ಲಿ ಇಲ್ಲ. {requested} ಬಗ್ಗೆ ಕೇಳಲು ಅದನ್ನು ಹುಡುಕಿ ಅದರ NSE/BSE ಫೈಲಿಂಗ್ ತೆರೆಯಿರಿ ಅಥವಾ ಅಪ್‌ಲೋಡ್ ಮಾಡಿ.",
    "bn-IN": "এখন খোলা ফাইলিংটি {current}-এর। {requested} এই ফাইলিংয়ে নেই। {requested} সম্পর্কে জানতে সেটি খুঁজে তার NSE/BSE ফাইলিং খুলুন বা আপলোড করুন।",
    "mr-IN": "सध्या उघडलेली फाइलिंग {current} ची आहे. {requested} या फाइलिंगमध्ये नाही. {requested} बद्दल विचारण्यासाठी ते शोधा आणि त्याची NSE/BSE फाइलिंग उघडा किंवा अपलोड करा.",
    "gu-IN": "હાલમાં ખુલેલી ફાઇલિંગ {current} ની છે. {requested} આ ફાઇલિંગમાં નથી. {requested} વિશે પૂછવા માટે તેને શોધો અને તેની NSE/BSE ફાઇલિંગ ખોલો અથવા અપલોડ કરો.",
    "ml-IN": "ഇപ്പോൾ തുറന്നിരിക്കുന്ന ഫയലിംഗ് {current} ന്റേതാണ്. {requested} ഈ ഫയലിംഗിൽ ഇല്ല. {requested} നെക്കുറിച്ച് ചോദിക്കാൻ അത് തിരഞ്ഞ് അതിന്റെ NSE/BSE ഫയലിംഗ് തുറക്കുകയോ അപ്‌ലോഡ് ചെയ്യുകയോ ചെയ്യുക.",
    "pa-IN": "ਹੁਣ ਖੁੱਲ੍ਹੀ ਫਾਈਲਿੰਗ {current} ਦੀ ਹੈ। {requested} ਇਸ ਫਾਈਲਿੰਗ ਵਿੱਚ ਨਹੀਂ ਹੈ। {requested} ਬਾਰੇ ਪੁੱਛਣ ਲਈ ਉਸ ਨੂੰ ਖੋਜੋ ਅਤੇ ਉਸ ਦੀ NSE/BSE ਫਾਈਲਿੰਗ ਖੋਲ੍ਹੋ ਜਾਂ ਅੱਪਲੋਡ ਕਰੋ।",
    "od-IN": "ବର୍ତ୍ତମାନ ଖୋଲା ଥିବା ଫାଇଲିଂଟି {current} ର। {requested} ଏହି ଫାଇଲିଂରେ ନାହିଁ। {requested} ବିଷୟରେ ପଚାରିବାକୁ ଏହାକୁ ଖୋଜି ଏହାର NSE/BSE ଫାଇଲିଂ ଖୋଲନ୍ତୁ କିମ୍ବା ଅପଲୋଡ୍ କରନ୍ତୁ।",
}

_OUT_OF_SCOPE: dict[str, str] = {
    "en-IN": "This question is outside the scope of the open {current} filing. Ask about the results reported in the {current} filing.",
    "hi-IN": "यह सवाल खुली हुई {current} फाइलिंग के दायरे से बाहर है। {current} फाइलिंग में दर्ज नतीजों के बारे में पूछें।",
    "ta-IN": "இந்தக் கேள்வி திறந்திருக்கும் {current} ஃபைலிங்கின் எல்லைக்கு வெளியே உள்ளது. {current} ஃபைலிங்கில் உள்ள முடிவுகள் பற்றிக் கேளுங்கள்.",
    "te-IN": "ఈ ప్రశ్న తెరిచి ఉన్న {current} ఫైలింగ్ పరిధికి వెలుపల ఉంది. {current} ఫైలింగ్‌లో ఉన్న ఫలితాల గురించి అడగండి.",
    "kn-IN": "ಈ ಪ್ರಶ್ನೆ ತೆರೆದಿರುವ {current} ಫೈಲಿಂಗ್ ವ್ಯಾಪ್ತಿಯಿಂದ ಹೊರಗಿದೆ. {current} ಫೈಲಿಂಗ್‌ನಲ್ಲಿರುವ ಫಲಿತಾಂಶಗಳ ಬಗ್ಗೆ ಕೇಳಿ.",
    "bn-IN": "এই প্রশ্নটি খোলা {current} ফাইলিংয়ের আওতার বাইরে। {current} ফাইলিংয়ে থাকা ফলাফল সম্পর্কে জিজ্ঞাসা করুন।",
    "mr-IN": "हा प्रश्न उघडलेल्या {current} फाइलिंगच्या कक्षेबाहेर आहे. {current} फाइलिंगमधील निकालांबद्दल विचारा.",
    "gu-IN": "આ પ્રશ્ન ખુલેલી {current} ફાઇલિંગના કાર્યક્ષેત્રની બહાર છે. {current} ફાઇલિંગમાં નોંધાયેલા પરિણામો વિશે પૂછો.",
    "ml-IN": "ഈ ചോദ്യം തുറന്നിരിക്കുന്ന {current} ഫയലിംഗിന്റെ പരിധിക്ക് പുറത്താണ്. {current} ഫയലിംഗിലെ ഫലങ്ങളെക്കുറിച്ച് ചോദിക്കുക.",
    "pa-IN": "ਇਹ ਸਵਾਲ ਖੁੱਲ੍ਹੀ {current} ਫਾਈਲਿੰਗ ਦੇ ਘੇਰੇ ਤੋਂ ਬਾਹਰ ਹੈ। {current} ਫਾਈਲਿੰਗ ਵਿੱਚ ਦਰਜ ਨਤੀਜਿਆਂ ਬਾਰੇ ਪੁੱਛੋ।",
    "od-IN": "ଏହି ପ୍ରଶ୍ନ ଖୋଲା ଥିବା {current} ଫାଇଲିଂର ପରିସର ବାହାରେ। {current} ଫାଇଲିଂରେ ଥିବା ଫଳାଫଳ ବିଷୟରେ ପଚାରନ୍ତୁ।",
}

_SWITCH_LABEL: dict[str, str] = {
    "en-IN": "Switch to {requested}", "hi-IN": "{requested} पर जाएँ", "ta-IN": "{requested} க்கு மாறவும்",
    "te-IN": "{requested} కు మారండి", "kn-IN": "{requested} ಗೆ ಬದಲಿಸಿ", "bn-IN": "{requested}-এ যান",
    "mr-IN": "{requested} वर जा", "gu-IN": "{requested} પર જાઓ", "ml-IN": "{requested} ലേക്ക് മാറുക",
    "pa-IN": "{requested} 'ਤੇ ਜਾਓ", "od-IN": "{requested} କୁ ଯାଆନ୍ତୁ",
}
_SEARCH_LABEL: dict[str, str] = {
    "en-IN": "Search or upload {requested} filing", "hi-IN": "{requested} की फाइलिंग खोजें या अपलोड करें",
    "ta-IN": "{requested} ஃபைலிங்கைத் தேடவும் அல்லது பதிவேற்றவும்", "te-IN": "{requested} ఫైలింగ్‌ను వెతకండి లేదా అప్‌లోడ్ చేయండి",
    "kn-IN": "{requested} ಫೈಲಿಂಗ್ ಹುಡುಕಿ ಅಥವಾ ಅಪ್‌ಲೋಡ್ ಮಾಡಿ", "bn-IN": "{requested} ফাইলিং খুঁজুন বা আপলোড করুন",
    "mr-IN": "{requested} ची फाइलिंग शोधा किंवा अपलोड करा", "gu-IN": "{requested} ની ફાઇલિંગ શોધો અથવા અપલોડ કરો",
    "ml-IN": "{requested} ഫയലിംഗ് തിരയുകയോ അപ്‌ലോഡ് ചെയ്യുകയോ ചെയ്യുക", "pa-IN": "{requested} ਦੀ ਫਾਈਲਿੰਗ ਖੋਜੋ ਜਾਂ ਅੱਪਲੋਡ ਕਰੋ",
    "od-IN": "{requested} ଫାଇଲିଂ ଖୋଜନ୍ତୁ କିମ୍ବା ଅପଲୋଡ୍ କରନ୍ତୁ",
}

SUPPORTED_REFUSAL_LANGUAGES = tuple(_WRONG_COMPANY_SWITCH.keys())


def _lang(language_code: str | None) -> str:
    return language_code if language_code in _WRONG_COMPANY_SWITCH else "en-IN"


def _empty_refusal_payload(filing_id: str, question: str, language_code: str, text: str) -> dict[str, Any]:
    return {
        "filing_id": filing_id,
        "question": question,
        "language_code": language_code,
        "answer": text,
        "spoken_summary": text,
        "citations": [],
        "cited_pages": [],
        "grounding": {"checked_count": 0, "ungrounded_numbers": [], "hallucination_free": True},
        "latency_ms": 0.0,
        "model": "scope-guard",
        "abstained": True,
        "pipeline_trace": [],
    }


def build_scope_refusal(
    filing_id: str,
    question: str,
    language_code: str = "en-IN",
    company_name: str | None = None,
) -> dict[str, Any] | None:
    """Return a localized refusal payload for wrong-company / out-of-scope questions, else None."""
    lang = _lang(language_code)
    other = detect_other_company(question, filing_id, company_name)
    if other:
        requested = other["requested_company"]
        current = other["current_company"]
        suggested = other["suggested_filing_id"]
        table = _WRONG_COMPANY_SWITCH if suggested else _WRONG_COMPANY_SEARCH
        text = table[lang].format(current=current, requested=requested)
        payload = _empty_refusal_payload(filing_id, question, language_code, text)
        payload.update({
            "refusal_kind": "wrong_company",
            "current_company": current,
            "requested_company": requested,
            "suggested_filing_id": suggested,
            "suggested_search": None if suggested else requested,
            "refusal_actions": {
                "switch_label": _SWITCH_LABEL[lang].format(requested=requested) if suggested else None,
                "search_label": _SEARCH_LABEL[lang].format(requested=requested),
            },
        })
        return payload
    if is_out_of_scope_question(question):
        current_key = current_company_key(filing_id, company_name)
        current = _COMPANIES[current_key]["name"] if current_key else (company_name or "company")
        text = re.sub(r"\s{2,}", " ", _OUT_OF_SCOPE[lang].format(current=current)).strip()
        payload = _empty_refusal_payload(filing_id, question, language_code, text)
        payload.update({
            "refusal_kind": "out_of_scope",
            "current_company": current or None,
            "requested_company": None,
            "suggested_filing_id": None,
        })
        return payload
    return None
