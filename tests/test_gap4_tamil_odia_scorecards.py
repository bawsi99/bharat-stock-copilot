"""Focused tests for Gap 4: Tamil and Odia Before-you-buy scorecards & Tamil Red Flags."""
from __future__ import annotations

from backend.rag import (
    TAMIL_FINANCIAL_GLOSSARY,
    correct_red_flag_pages,
    refine_red_flags_payload,
    repair_indic_financial_semantics,
    repair_money_check_language,
)


def test_tamil_watch_out_budget_mistranslation_and_comma_and_fixed() -> None:
    raw = (
        "பட்ஜெட்டில் அறிவிக்கப்பட்ட பிஏடி வெறும் 4.7% YoY மட்டுமே வளர்ந்தது, "
        "ஒரே ஒரு முறை கருவூல லாபம் தவிர 12.6% மட்டுமே வளர்ந்தது., and நிம் 3.16% வரை சரிந்துள்ளது. [Page 4]"
    )
    fixed = repair_indic_financial_semantics(raw, "ta-IN")
    assert "பட்ஜெட்டில்" not in fixed
    assert "அறிக்கை செய்யப்பட்ட பிஏடி" in fixed
    assert ", and " not in fixed
    assert ", மேலும் " in fixed


def test_odia_margin_detail_and_comma_and_fixed() -> None:
    mc = {
        "language_code": "od-IN",
        "items": [
            {
                "key": "margins",
                "metric": "NIM 3.16%",
                "detail": "Net interest margin 3.16% (IEA-ରେ 3.32%), Q2 FY26-ରେ 3.3%-ରୁ କମି ଆସିଛି, କାରଣ deposit cost firm ରହିଥିଲା। [Page 3]",
                "page": 3,
            },
            {
                "key": "watch_out",
                "metric": "NIM ପ୍ରବାହ ଓ 4.7% ପି.ଏ.ଟି. ଗତି",
                "detail": "ରିପୋର୍ଟ ହୋଇଥିବା ପି.ଏ.ଟି. କେବଳ 4.7% YoY ବୃଦ୍ଧି ପାଇଲା।, and ନିମ୍ 3.16%କୁ ଖସି ଆସିଛି। [Page 4]",
                "page": 4,
            },
        ],
    }
    fixed = repair_money_check_language(mc, "od-IN")
    m_detail = fixed["items"][0]["detail"]
    assert "Net interest margin" not in m_detail
    assert "deposit cost firm" not in m_detail
    assert "ନିଟ୍ ସୁଧ ମାର୍ଜିନ୍" in m_detail
    assert "ଜମା ଖର୍ଚ୍ଚ ସ୍ଥିର" in m_detail
    w_detail = fixed["items"][1]["detail"]
    assert ", and " not in w_detail
    assert ", ଏବଂ " in w_detail


def test_tamil_red_flags_provisions_term_bn_units_and_page_sync() -> None:
    assert TAMIL_FINANCIAL_GLOSSARY["provisions"] == "கடன் இழப்பு ஒதுக்கீடு"
    payload = {
        "filing_id": "hdfc_bank_q2_fy27",
        "language_code": "ta-IN",
        "flags": [
            {
                "title": "கடன் ஒதுக்கீடு QoQ அதிகரிப்பு",
                "severity": "medium",
                "page": 3,
                "metric": "35.7 bn",
                "detail": "கடன் ஒதுக்கீடு முந்தைய காலாண்டை விட 16.8% QoQ உயர்ந்து 35.7 bn ஆக அதிகரித்துள்ளது [Page 4].",
            },
            {
                "title": "மொத்த வருமானமற்ற வருமான வீழ்ச்சி",
                "severity": "medium",
                "page": 4,
                "metric": "138.3 bn",
                "detail": "மொத்த வருமானமற்ற வருமானம் 3.6% YoY சரிந்து 138.3 bn ஆக உள்ளது [Page 4].",
            },
        ],
    }
    out = refine_red_flags_payload(payload, page_texts={3: "Average deposits grew 16.8% YoY", 4: "Provisions 35.7 bn Non-interest income 138.3 bn"})
    f0 = out["flags"][0]
    assert f0["page"] == 4
    assert "கடன் இழப்பு ஒதுக்கீடு" in f0["title"]
    assert "கடன் இழப்பு ஒதுக்கீடு" in f0["detail"]
    assert "35.7 bn" not in f0["detail"]
    assert "₹3,570 கோடி" in f0["detail"]
    assert "₹13,830 கோடி" in out["flags"][1]["detail"]
