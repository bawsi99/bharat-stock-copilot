"""v13.5 fixes: marker leaks in red flags, HDFC non-interest period mix-ups, verdict tense, printed arithmetic."""
import copy
import json
from pathlib import Path

import pytest

from backend import rag
from backend.demo_cache import is_valid_cacheable_response

ROOT = Path(__file__).resolve().parent.parent

COLD_TA = {
    "filing_id": "hdfc_bank_q2_fy27",
    "language_code": "ta-IN",
    "flags": [
        {
            "title": "லாபத்திற்கு முந்தைய வட்டி அல்லாத வருமானத்தில் QoQ வீழ்ச்சி",
            "severity": "medium",
            "metric": "வட்டி அல்லாத வருமானம் [9901-3.6%]",
            "detail": "Q2 FY27-ல் வட்டி அல்லாத வருமானம் ₹13,830 கோடி ஆக QoQ அடிப்படையில் (3.6%) குறைந்துள்ளது [Page 4].",
            "page": 4,
        },
        {
            "title": "கடன் இழப்பு ஒதுக்கீட்டில் QoQ கூர்மையான உயர்வு",
            "severity": "watch",
            "metric": "provisions QoQ +16.8%",
            "detail": "கடன் இழப்பு ஒதுக்கீடு ₹3,570 கோடி ஆக QoQ அடிப்படையில் 16.8% உயர்ந்துள்ளது [Page 4].",
            "page": 4,
        },
        {
            "title": "லாபத்திற்கு முந்தைய வட்டி அல்லாத வருமானத்தில் YoY சரிவு",
            "severity": "medium",
            "metric": "வட்டி அல்லாத வருமானம் [9901-3.6%]",
            "detail": "Q2 FY27-ல் வட்டி அல்லாத வருமானம் YoY அடிப்படையில் (3.6%) குறைந்து ₹13,830 கோடி ஆக உள்ளது [Page 4].",
            "page": 4,
        },
    ],
    "spoken_summary": "HDFC வங்கிக்கான 5 முதலீட்டாளர் கவனிக்க வேண்டியவை கண்டறியப்பட்டன.",
    "model": "sarvam-105b",
}


def _blob(payload):
    parts = [str(payload.get("spoken_summary") or "")]
    for f in payload.get("flags") or []:
        parts += [str(f.get(k) or "") for k in ("title", "metric", "detail")]
    return " ".join(parts)


def test_loose_marker_leak_detected_and_repaired():
    assert rag.has_loose_marker_leak("வட்டி அல்லாத வருமானம் [9901-3.6%]")
    assert rag.repair_loose_marker_leaks("வட்டி அல்லாத வருமானம் [9901-3.6%]") == "வட்டி அல்லாத வருமானம் (3.6%)"
    assert not rag.has_loose_marker_leak("Average deposits [Page 3] ₹9,901 crore")
    assert rag.repair_loose_marker_leaks("[Page 4] 12.6%") == "[Page 4] 12.6%"


def test_cold_tamil_red_flags_are_repaired():
    out = rag.refine_red_flags_payload(copy.deepcopy(COLD_TA))
    blob = _blob(out)
    assert "9901" not in blob
    assert "[" + "9901" not in blob
    assert not rag.red_flags_payload_has_marker_leak(out)
    assert "லாபத்திற்கு முந்தைய வட்டி அல்லாத" not in blob
    first = out["flags"][0]
    assert "QoQ" in first["title"] and "உயர்வு" in first["title"]
    assert "வீழ்ச்சி" not in first["title"]
    assert "7.9%" in first["detail"] and "உயர்ந்துள்ளது" in first["detail"]
    assert "3.6%" not in first["detail"]
    # YoY decline flag stays a YoY decline.
    yoy = out["flags"][2]
    assert "YoY" in yoy["title"] and "சரிவு" in yoy["title"]
    assert "(3.6%)" in yoy["detail"]


def test_cached_marker_leak_is_not_cacheable():
    leaky = copy.deepcopy(COLD_TA)
    assert not is_valid_cacheable_response("red-flags", leaky, "ta-IN")
    # The repaired cold scan still has an English metric ("provisions QoQ +16.8%"), which the
    # pre-existing Latin-heavy rule may reject; the leak check itself must not reject it.
    clean = rag.refine_red_flags_payload(copy.deepcopy(COLD_TA))
    assert not rag.red_flags_payload_has_marker_leak(clean)
    current = copy.deepcopy(clean)
    current["flags"][1]["metric"] = "கடன் இழப்பு ஒதுக்கீடு QoQ +16.8%"
    assert is_valid_cacheable_response("red-flags", current, "ta-IN")


def test_tamil_yoy_noninterest_uses_year_ago_base():
    payload = {
        "filing_id": "hdfc_bank_q2_fy27",
        "language_code": "ta-IN",
        "flags": [
            {
                "title": "வட்டி அல்லாத வருமானத்தில் YoY சரிவு",
                "severity": "medium",
                "metric": "₹13,830 கோடி வட்டி அல்லாத வருமானம்",
                "detail": "வட்டி அல்லாத வருமானம் YoY அடிப்படையில் (3.6%) சரிந்து ₹13,830 கோடி ஆக உள்ளது, முந்தைய காலாண்டில் இது ₹12,820 கோடி ஆக இருந்தது [Page 4].",
                "page": 4,
            },
            {
                "title": "கடன் இழப்பு ஒதுக்கீடு QoQ அடிப்படையில் 16.8% அதிகரிப்பு",
                "severity": "medium",
                "metric": "₹3,570 கோடி கடன் இழப்பு ஒதுக்கீடு",
                "detail": "QoQ அடிப்படையில் கடன் இழப்பு ஒதுக்கீடு 16.8% உயர்ந்துள்ளது, இது முந்தைய காலாண்டில் ₹3,060 கோடி ஆக இருந்தது [Page 4].",
                "page": 4,
            },
        ],
        "spoken_summary": "வட்டி அல்லாத வருமானம் YoY சரிந்துள்ளது.",
        "model": "sarvam-105b",
    }
    out = rag.refine_red_flags_payload(payload)
    d = out["flags"][0]["detail"]
    assert "12,820" not in d
    assert "₹14,350" in d and "Q2 FY26" in d
    assert "முந்தைய காலாண்டில் இது" not in d
    assert "₹3,060" in out["flags"][1]["detail"]


def test_non_hdfc_flags_untouched_by_period_repair():
    payload = {
        "filing_id": "icici_bank_q2_fy27",
        "language_code": "en-IN",
        "flags": [{"title": "Non-interest income fell QoQ", "severity": "watch", "metric": "3.6%",
                   "detail": "Non-interest income fell 3.6% QoQ [Page 4].", "page": 4}],
        "spoken_summary": "x",
    }
    out = rag.repair_hdfc_noninterest_red_flags(copy.deepcopy(payload))
    assert out["flags"][0]["detail"] == payload["flags"][0]["detail"]


@pytest.mark.parametrize(
    "lang,before,after",
    [
        ("ta-IN", "ஆனால் வாங்கும் முன் NIM சுருக்கம் (3.16%) மற்றும் மிதமான 4.7% PAT வளர்ச்சி குறித்து கண்காணித்தன.", "கண்காணியுங்கள்"),
        ("kn-IN", "ಬೆಳವಣಿಗೆಯನ್ನು ಗಮನಿಸಲಾಯಿತು.", "ಗಮನಿಸಿ"),
        ("mr-IN", "वाढीवर लक्ष ठेवले.", "लक्ष ठेवा"),
        ("gu-IN", "વૃદ્ધિ પર નજર રાખવામાં આવી.", "નજર રાખો"),
        ("od-IN", "ଅଭିବୃଦ୍ଧି ଉପରେ ନଜର ରଖାଯାଇଥିଲା।", "ନଜର ରଖନ୍ତୁ"),
        ("bn-IN", "সামান্য 4.7% পি.এ.টি বৃদ্ধির খবর পাওয়া গেছে।", "বৃদ্ধির দিকে নজর রাখুন"),
        ("ml-IN", "4.7% പിഎടി വളർച്ചയും റിപ്പോർട്ട് ചെയ്യപ്പെട്ടു.", "ശ്രദ്ധിക്കുക"),
        ("hi-IN", "वृद्धि पर नजर रखी गई।", "नजर रखें"),
    ],
)
def test_verdict_watch_is_imperative(lang, before, after):
    out = rag.repair_money_check_language({"language_code": lang, "overall_verdict": before, "items": []}, lang)
    assert after in out["overall_verdict"]
    assert before.split()[-1] not in out["overall_verdict"] or after == before.split()[-1]


def test_telugu_and_punjabi_imperatives_unchanged():
    te = "మితమైన 4.7% నివేదించబడిన పిఎటి వృద్ధిని గమనించండి."
    assert rag.fix_indic_verdict_watch_imperative(te, "te-IN") == te
    pa = "ਪੀ.ਏ.ਟੀ. ਵਾਧਾ ਦੇਖਦੇ ਰਹੋ।"
    assert rag.fix_indic_verdict_watch_imperative(pa, "pa-IN") == pa


def test_growth_arithmetic_removed_but_figures_and_pages_kept():
    ans = (
        "revenue increased from ₹65,799 crore to ₹73,188 crore, representing a growth of 11.2% "
        "((73,188 - 65,799) / 65,799 * 100 = 11.2%) [Page 8]. Profit grew 14.9% "
        "((13,934 - 12,131) / 12,131 * 100 = 14.9%) [Page 8]."
    )
    out = rag.strip_growth_arithmetic(ans)
    assert "=" not in out
    assert "73,188 - 65,799" not in out
    assert "11.2%" in out and "14.9%" in out
    assert out.count("[Page 8]") == 2
    assert "growth of 11.2% [Page 8]." in out


def test_arithmetic_strip_leaves_normal_text():
    txt = "PAT was ₹19,510 crore (up 4.7% YoY) [Page 4]. Ratio = 1.2x."
    assert rag.strip_growth_arithmetic(txt) == txt

def test_formula_closed_before_equals_is_removed():
    ans = "The YoY growth is ((73,188 - 65,799) / 65,799 * 100) = 11.2%. Profit growth is ((13,934 - 12,131) / 12,131 * 100) = 14.9%."
    out = rag.strip_growth_arithmetic(ans)
    assert out == "The YoY growth is 11.2%. Profit growth is 14.9%."


def test_tamil_ex_treasury_pat_not_labelled_pretax():
    payload = {
        "filing_id": "hdfc_bank_q2_fy27",
        "language_code": "ta-IN",
        "flags": [{
            "title": "லாபத்திற்கு முந்தைய வரி (கஜார் வர்த்தக ஆதாயங்கள் தவிர) YoY மந்தம்",
            "severity": "watch",
            "metric": "₹18,930 கோடி லாபத்திற்கு முந்தைய வரி (கஜார் வர்த்தக ஆதாயங்கள் தவிர)",
            "detail": "கஜார் வர்த்தக ஆதாயங்கள் தவிர்த்து லாபத்திற்கு முந்தைய வரி YoY 12.6% ஆக உயர்ந்து ₹18,930 கோடி ஆக உள்ளது [Page 4].",
            "page": 4,
        }],
        "spoken_summary": "சோதனை.",
        "model": "sarvam-105b",
    }
    blob = _blob(rag.refine_red_flags_payload(payload))
    assert "கஜார்" not in blob
    assert "லாபத்திற்கு முந்தைய வரி" not in blob
    assert "வரிக்குப் பிந்தைய லாபம்" in blob
