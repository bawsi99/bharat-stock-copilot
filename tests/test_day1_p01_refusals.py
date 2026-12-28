"""Day-1 P0.1: metadata-leak sanitizer + wrong-company / out-of-scope refusals."""

from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.refusals import (
    SUPPORTED_REFUSAL_LANGUAGES,
    build_scope_refusal,
    detect_other_company,
    sanitize_payload_texts,
    sanitize_user_facing_answer,
)

client = TestClient(app)
HDFC = "hdfc_bank_q2_fy27"
LEAK_RE = re.compile(r"abstained\W{0,3}[:=]\W{0,3}(true|false)", re.IGNORECASE)
# Distinctive HDFC Bank Q2 FY27 figures that must never appear in a refusal.
HDFC_FIGURES = ["19,510", "19510", "195.1", "195 bn", "4.7%", "1.11", "0.37", "[Page"]


def ask(question: str, lang: str = "en-IN", filing_id: str = HDFC) -> dict:
    res = client.post("/api/ask", json={"filing_id": filing_id, "question": question, "language_code": lang})
    assert res.status_code == 200, res.text
    return res.json()


def assert_clean(payload: dict) -> None:
    for key in ("answer", "spoken_summary"):
        text = str(payload.get(key) or "")
        assert not LEAK_RE.search(text), (key, text)
        assert "sarvam-105b" not in text.lower()


def assert_no_hdfc_figures(payload: dict) -> None:
    text = str(payload.get("answer") or "") + " " + str(payload.get("spoken_summary") or "")
    for fig in HDFC_FIGURES:
        assert fig not in text, (fig, text)
    assert payload.get("citations") == []
    assert not payload.get("cited_pages")


# --- sanitizer -----------------------------------------------------------------


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("abstained: true. The requested information is not reported.", "The requested information is not reported."),
        ("Abstained: True - Not in filing.", "Not in filing."),
        ('"abstained": false, PAT grew 4.7%.', "PAT grew 4.7%."),
        ("abstained = true. Nothing here.", "Nothing here."),
        ('{"answer": "abstained: true. Not reported.", "spoken_summary": "x", "cited_pages": [], "abstained": true}', "Not reported."),
        ('```json\n{"answer": "Revenue rose.", "abstained": false}\n```', "Revenue rose."),
        ('{"answer": "Truncated answer here", "cited_pages": [1', "Truncated answer here"),
        ("PAT was ₹19,510 crore (sarvam-105b) [Page 4].", "PAT was ₹19,510 crore [Page 4]."),
    ],
)
def test_sanitizer_strips_metadata(raw: str, expected: str) -> None:
    assert sanitize_user_facing_answer(raw) == expected


def test_sanitizer_leaves_normal_answers_untouched() -> None:
    for text in [
        "Standalone PAT was ₹19,510 crore, up 4.7% YoY [Page 4].",
        "The answer: revenue grew. Verdict: fine.",
        "एचडीएफसी बैंक का स्टैंडअलोन PAT ₹19,510 करोड़ रहा [Page 4]।",
    ]:
        assert sanitize_user_facing_answer(text) == text


def test_sanitizer_cleans_spoken_summary_and_claim_fields() -> None:
    payload = {
        "answer": "abstained: true. Not reported.",
        "spoken_summary": '"abstained": true. Not reported.',
        "explanation": "abstained: false. The claim is false.",
        "citations": [{"snippet": "abstained: true."}],
    }
    sanitize_payload_texts(payload)
    assert payload["answer"] == "Not reported."
    assert payload["spoken_summary"] == "Not reported."
    assert payload["explanation"] == "The claim is false."


def test_cached_abstention_leak_is_stripped_by_api() -> None:
    # Seeded demo cache entries literally start with "abstained: true.".
    for filing_id, question in [
        ("icici_bank_q2_fy27", "What was HDFC Bank's standalone PAT in Q2 FY27?"),
        ("bharti_airtel_q2_fy27", "What was Reliance Jio's Q2 FY27 ARPU?"),
    ]:
        data = ask(question, "en-IN", filing_id)
        assert_clean(data)
        assert data["abstained"] is True


def test_cached_wrong_company_becomes_localized_refusal() -> None:
    data = ask("What was HDFC Bank's standalone PAT in Q2 FY27?", "en-IN", "icici_bank_q2_fy27")
    assert data["refusal_kind"] == "wrong_company"
    assert data["suggested_filing_id"] == HDFC
    assert "ICICI Bank" in data["answer"] and "HDFC Bank" in data["answer"]
    jio = ask("What was Reliance Jio's Q2 FY27 ARPU?", "en-IN", "bharti_airtel_q2_fy27")
    assert jio["suggested_filing_id"] == "reliance_q2_fy27"
    assert "Bharti Airtel" in jio["answer"]


# --- wrong company -------------------------------------------------------------


@pytest.mark.parametrize("lang", ["hi-IN", "en-IN"])
def test_tcs_on_hdfc(lang: str) -> None:
    data = ask("TCS lena chahiye kya?", lang)
    assert data["abstained"] is True
    assert data["refusal_kind"] == "wrong_company"
    assert "TCS" in data["answer"] and "HDFC Bank" in data["answer"]
    assert "TCS" in data["spoken_summary"]
    assert data["language_code"] == lang
    assert_clean(data)
    assert_no_hdfc_figures(data)
    assert data["refusal_actions"]["search_label"]


@pytest.mark.parametrize("lang", ["en-IN", "hi-IN", "ta-IN", "gu-IN", "od-IN"])
def test_infosys_profit_on_hdfc(lang: str) -> None:
    data = ask("Infosys profit?", lang)
    assert data["abstained"] is True
    assert "Infosys" in data["answer"] and "HDFC Bank" in data["answer"]
    assert_clean(data)
    assert_no_hdfc_figures(data)
    if lang != "en-IN":
        assert not data["answer"].startswith("The filing")


@pytest.mark.parametrize(
    "question",
    ["टीसीएस लेना चाहिए क्या?", "இன்ஃபோசிஸ் லாபம்?", "इन्फोसिस का मुनाफा?", "स्टेट बैंक का मुनाफा कितना था?", "SBI profit?", "L&T order book?", "Zomato profit?", "Paytm revenue?", "Kotak NIM?", "Axis Bank deposits?", "Bajaj Finance AUM?", "Tata Motors revenue?", "ITC profit?"],
)
def test_other_company_aliases_trigger_refusal(question: str) -> None:
    data = ask(question)
    assert data["abstained"] is True
    assert data.get("refusal_kind") == "wrong_company", data["answer"]
    assert_no_hdfc_figures(data)
    assert_clean(data)


def test_wipro_on_hdfc_suggests_wipro_filing() -> None:
    data = ask("Wipro revenue?")
    assert data["suggested_filing_id"] == "wipro_q2_fy27"
    assert data["refusal_actions"]["switch_label"]
    assert_no_hdfc_figures(data)


def test_refusal_available_in_all_11_languages() -> None:
    assert len(SUPPORTED_REFUSAL_LANGUAGES) == 11
    for lang in SUPPORTED_REFUSAL_LANGUAGES:
        p = build_scope_refusal(HDFC, "TCS lena chahiye kya?", lang)
        assert p and "TCS" in p["answer"] and "HDFC Bank" in p["answer"]
        assert p["abstained"] is True and p["citations"] == []


@pytest.mark.parametrize("question", ["HDB Financial profit?", "HDFC Securities revenue?", "HDFC Life premium growth?", "HDB Financial Services asset quality?"])
def test_hdfc_subsidiaries_do_not_trigger_wrong_company(question: str) -> None:
    assert detect_other_company(question, HDFC) is None
    data = ask(question)
    assert data.get("refusal_kind") != "wrong_company"


@pytest.mark.parametrize(
    "question,filing_id",
    [
        ("What was HDFC Bank's standalone PAT in Q2 FY27?", HDFC),
        ("Q2 FY27 mein HDFC Bank ka standalone Net Interest Income aur PAT kitna tha?", HDFC),
        ("Did profit grow?", HDFC),
        ("मुनाफा कितना बढ़ा?", HDFC),
        ("Jio ARPU?", "reliance_q2_fy27"),
        ("Reliance Retail revenue?", "reliance_q2_fy27"),
        ("ICICI Prudential profit?", "icici_bank_q2_fy27"),
        ("axis of the chart", HDFC),
    ],
)
def test_same_company_questions_not_refused(question: str, filing_id: str) -> None:
    assert detect_other_company(question, filing_id) is None


def test_normal_hdfc_question_still_answered() -> None:
    data = ask("What was HDFC Bank's standalone PAT in Q2 FY27?")
    assert data.get("refusal_kind") is None
    assert data["abstained"] is False
    assert "19,510" in data["answer"] or "195" in data["answer"]


# --- out of scope --------------------------------------------------------------


@pytest.mark.parametrize("lang", ["en-IN", "hi-IN", "ta-IN", "gu-IN", "od-IN"])
def test_weather_out_of_scope_refusal(lang: str) -> None:
    data = ask("weather in Mumbai", lang)
    assert data["abstained"] is True
    assert data["refusal_kind"] == "out_of_scope"
    assert_clean(data)
    assert_no_hdfc_figures(data)
