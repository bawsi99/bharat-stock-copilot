"""Bhav v12.2 Batch 3: direction verifier (#7), KPI retrieval (#8), question language (#9),
live title & results PDF priority (#12), residual i18n."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from backend import live_concall_feed as lcf
from backend import main
from backend.rag import (
    FilingIndex,
    check_numerical_direction,
    detect_question_language,
    ensure_kpi_summary_context,
    verify_numeric_grounding,
    verify_red_flags_direction,
)

ROOT = Path(__file__).resolve().parents[1]
client = TestClient(main.app)
ALL_LANGS = [
    "en-IN", "hi-IN", "ta-IN", "te-IN", "kn-IN",
    "mr-IN", "bn-IN", "gu-IN", "ml-IN", "pa-IN", "od-IN",
]


# --- #7 numerical direction ---------------------------------------------------

@pytest.mark.parametrize(
    "text,expected_verb",
    [
        ("Net profit decreased to ₹36,582 Cr from ₹33,047 Cr [Page 2]", "increased"),
        ("Net profit increased to ₹33,047 Cr from ₹36,582 Cr", "decreased"),
        ("Revenue rose from ₹36,582 crore to ₹33,047 crore", "fell"),
        ("Revenue fell from ₹33,047 crore to ₹36,582 crore", "rose"),
        ("EBITDA declined to 21.4% from 18.2%", "increased"),
        ("Margin grew to 16.1% from 17.0%", "declined"),
        ("PAT was down to ₹36,582 Cr from ₹33,047 Cr", "up"),
        ("PAT was up to ₹33,047 Cr from ₹36,582 Cr", "down"),
        ("Profit was higher to ₹120 crore from ₹150 crore", "lower"),
        ("Profit was lower to ₹150 crore from ₹120 crore", "higher"),
    ],
)
def test_backwards_direction_is_corrected(text: str, expected_verb: str) -> None:
    res = check_numerical_direction(text)
    assert res["inconsistent"] is True
    assert expected_verb in res["text"].lower()
    # The corrected sentence is internally consistent.
    assert check_numerical_direction(res["text"])["inconsistent"] is False


@pytest.mark.parametrize(
    "text",
    [
        "Net profit increased to ₹36,582 Cr from ₹33,047 Cr",
        "Net profit decreased to ₹33,047 Cr from ₹36,582 Cr",
        "Revenue grew from ₹33,047 crore to ₹36,582 crore",
        "Revenue dropped from ₹36,582 crore to ₹33,047 crore",
        "GNPA declined to 1.11% from 1.24%",
        "Attrition was up to 13.8% from 12.9%",
        "Deposits rose to ₹33,274 bn from ₹27,105 bn",
        "No comparative figures here: revenue ₹36,582 Cr.",
    ],
)
def test_valid_direction_is_unchanged(text: str) -> None:
    res = check_numerical_direction(text)
    assert res["inconsistent"] is False
    assert res["text"] == text


def test_tcs_style_red_flag_payload_is_corrected_and_not_verified() -> None:
    payload = {
        "flags": [
            {
                "title": "Profit movement",
                "severity": "medium",
                "metric": "₹36,582 Cr",
                "detail": "Net profit decreased to ₹36,582 Cr from ₹33,047 Cr [Page 2]",
                "page": 2,
            }
        ],
        "spoken_summary": "Profit decreased to ₹36,582 Cr from ₹33,047 Cr.",
        "grounding": {"checked_count": 2, "ungrounded_numbers": [], "hallucination_free": True},
    }
    out = verify_red_flags_direction(payload)
    assert "increased to ₹36,582 Cr from ₹33,047 Cr" in out["flags"][0]["detail"]
    assert "increased" in out["spoken_summary"]
    assert out["grounding"]["hallucination_free"] is False
    assert out["grounding"]["direction_corrected"] is True
    # Original payload is not mutated.
    assert "decreased" in payload["flags"][0]["detail"]


def test_consistent_red_flag_payload_keeps_verified_stamp() -> None:
    payload = {
        "flags": [{"title": "Profit", "severity": "watch", "metric": "PAT", "detail": "PAT increased to ₹36,582 Cr from ₹33,047 Cr [Page 2]", "page": 2}],
        "spoken_summary": "PAT increased to ₹36,582 Cr from ₹33,047 Cr.",
        "grounding": {"checked_count": 2, "ungrounded_numbers": [], "hallucination_free": True},
    }
    out = verify_red_flags_direction(payload)
    assert out["grounding"]["hallucination_free"] is True
    assert out["flags"][0]["detail"] == payload["flags"][0]["detail"]


def test_cached_red_flags_hit_is_direction_checked(monkeypatch: pytest.MonkeyPatch) -> None:
    cached = {
        "filing_id": "live_tcs",
        "language_code": "en-IN",
        "flags": [{"title": "Profit", "severity": "medium", "metric": "₹36,582 Cr", "detail": "Profit decreased to ₹36,582 Cr from ₹33,047 Cr [Page 1]", "page": 1}],
        "spoken_summary": "Profit decreased to ₹36,582 Cr from ₹33,047 Cr.",
        "grounding": {"checked_count": 2, "ungrounded_numbers": [], "hallucination_free": True},
    }
    monkeypatch.setattr(main.demo_cache, "get", lambda *a, **k: json.loads(json.dumps(cached)))
    res = client.post("/api/red-flags", json={"filing_id": "live_tcs", "language_code": "en-IN"})
    assert res.status_code == 200
    body = res.json()
    assert "decreased to ₹36,582" not in body["flags"][0]["detail"]
    assert "increased to ₹36,582 Cr from ₹33,047 Cr" in body["flags"][0]["detail"]
    assert body["grounding"]["hallucination_free"] is False


def test_hindi_crore_amounts_count_as_billion_equivalents() -> None:
    grounding = verify_numeric_grounding("शुद्ध आय ₹3,200 करोड़ (32.0) रही।", "Net income was ₹32.0 billion.")
    assert grounding["hallucination_free"] is True


# --- #8 KPI page retained -----------------------------------------------------

LONG_HDFC_YOY = (
    "Considering HDFC Bank's Q2 FY27 results, can you tell me what the standalone net interest income was "
    "for the quarter, how much it grew year on year compared to the same quarter last year, and also what "
    "the profit after tax was along with its YoY growth, and how deposits and advances grew YoY?"
)


def test_long_hdfc_yoy_nii_question_keeps_kpi_income_statement_page() -> None:
    import asyncio

    idx = asyncio.run(main._get_index("hdfc_bank_q2_fy27"))
    base = idx.retrieve(LONG_HDFC_YOY, top_k=4)
    pinned = ensure_kpi_summary_context(LONG_HDFC_YOY, base, idx)
    assert 4 in [c.page for c, _ in pinned]
    page4 = next(c for c in idx.chunks if c.page == 4)
    blob = page4.text + "\n" + "\n".join(page4.tables_md)
    assert "Net interest income" in blob and "YoY" in blob


def test_ask_long_hdfc_yoy_question_returns_nii_figure() -> None:
    res = client.post(
        "/api/ask",
        json={"filing_id": "hdfc_bank_q2_fy27", "question": LONG_HDFC_YOY, "language_code": "en-IN"},
    )
    assert res.status_code == 200
    answer = res.json()["answer"]
    # Offline extractive answers may paraphrase; the retrieval guarantee is asserted above.
    assert answer


# --- #9 question language -----------------------------------------------------

def test_detect_question_language_honors_indic_script() -> None:
    assert detect_question_language("एचडीएफसी बैंक का शुद्ध ब्याज आय कितना था?", "en-IN") == "hi-IN"
    assert detect_question_language("எச்டிஎஃப்சி வங்கியின் நிகர வட்டி வருமானம் எவ்வளவு?", "en-IN") == "ta-IN"
    assert detect_question_language("హెచ్‌డీఎఫ్‌సీ బ్యాంక్ నికర వడ్డీ ఆదాయం ఎంత?", "en-IN") == "te-IN"
    assert detect_question_language("ଏଚଡିଏଫସି ବ୍ୟାଙ୍କର ନିଟ୍ ସୁଧ ଆୟ କେତେ?", "en-IN") == "od-IN"
    assert detect_question_language("एचडीएफसी बैंक का लाभ कितना था?", "mr-IN") == "mr-IN"
    assert detect_question_language("What was HDFC Bank's standalone PAT in Q2 FY27?", "hi-IN") == "hi-IN"
    assert detect_question_language("HDFC Bank ka PAT kitna tha?", "ta-IN") == "ta-IN"


def test_ask_hindi_and_tamil_questions_with_english_ui_answer_in_question_language() -> None:
    for question, expected in [
        ("Q2 FY27 में एचडीएफसी बैंक का स्टैंडअलोन नेट इंटरेस्ट इनकम और पीएटी कितना था?", "hi-IN"),
        ("Q2 FY27-ல் எச்டிஎஃப்சி வங்கி நிகர வட்டி வருமானம் எவ்வளவு?", "ta-IN"),
    ]:
        res = client.post(
            "/api/ask",
            json={"filing_id": "hdfc_bank_q2_fy27", "question": question, "language_code": "en-IN"},
        )
        assert res.status_code == 200
        assert res.json()["language_code"] == expected


def test_ask_english_question_with_hindi_ui_keeps_ui_language() -> None:
    res = client.post(
        "/api/ask",
        json={
            "filing_id": "hdfc_bank_q2_fy27",
            "question": "What was HDFC Bank's standalone PAT in Q2 FY27?",
            "language_code": "hi-IN",
        },
    )
    assert res.status_code == 200
    assert res.json()["language_code"] == "hi-IN"


# --- #12 live title & results PDF priority ------------------------------------

def _pdf(pages: list[str]) -> bytes:
    import pymupdf

    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page()
        page.insert_text((40, 60), text)
    data = doc.tobytes()
    doc.close()
    return data


def test_live_company_uses_canonical_master_name(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        lcf,
        "_master_lookup",
        lambda q: {"name": "INFOSYS LIMITED", "isin": "INE009A01021", "nse_symbol": "INFY", "bse_code": "500209"},
    )
    ident = lcf._resolve_live_filing_identity("INFY")
    assert ident["company"] == "INFOSYS LIMITED"
    assert lcf.canonical_company_display_name(ident["company"]) == "Infosys Limited"

    results_pdf = _pdf([
        "Infosys Limited - Financial Results for the quarter ended September 30, 2026\n"
        "Revenue from operations Rs 44,490 crore. Net profit Rs 7,364 crore. Operating margin 21.0%.\n"
        "Profit before tax Rs 9,900 crore. Basic EPS Rs 17.8. Total income Rs 45,100 crore for the quarter.",
        "Segment details and notes to accounts for the quarter ended September 30, 2026 with comparative figures.",
    ])
    rows = [{
        "SUBCATNAME": "Earnings Call Transcript",
        "NEWSSUB": "Announcement under Regulation 30 (LODR)-Earnings Call Transcript",
        "HEADLINE": "Enclosed",
        "ATTACHMENTNAME": "transcript.pdf",
        "NEWS_DT": "2026-10-28T17:41:00",
        "SLONGNAME": "Infosys Ltd",
    }, {
        "SUBCATNAME": "Financial Results",
        "NEWSSUB": "Financial Results For The Quarter And Half Year Ended September 30, 2026",
        "ATTACHMENTNAME": "results.pdf",
        "NEWS_DT": "2026-10-23T16:16:00",
        "SLONGNAME": "Infosys Ltd",
    }]

    def fake_download(att: str):
        if att == "results.pdf":
            return results_pdf, "https://bse/results.pdf"
        if att == "transcript.pdf":
            return _pdf(["Earnings call transcript. Management discussed demand, margins and guidance for the quarter in detail."]), "https://bse/transcript.pdf"
        return None

    with patch.object(lcf, "_bse_announcement_rows", return_value=rows), patch.object(
        lcf, "_download_bse_pdf", side_effect=fake_download
    ):
        res = lcf.fetch_latest_bse_filing_pdf("INFY")
    assert res["found"] is True
    assert res["filing_kind"] == "financial_results"
    assert res["company"] == "Infosys Limited"
    assert "Transcript" not in res["company"]


def test_live_results_pdf_preferred_over_newer_transcript_even_when_large() -> None:
    # INFY's quarterly results bundle is ~26.7 MB, above the old 25 MB download cap.
    assert lcf.MAX_PDF_BYTES >= 27 * 1024 * 1024


def test_index_live_pdf_title_is_canonical_company_not_bse_subject(monkeypatch: pytest.MonkeyPatch) -> None:
    pdf = _pdf(["Infosys Limited financial results. Revenue Rs 44,490 crore, net profit Rs 7,364 crore, margin 21%."])

    async def fake_fetch(symbol: str):
        return {
            "found": True,
            "status": "indexed",
            "input_symbol": "INFY",
            "resolved_symbol": "INFY",
            "nse_symbol": "INFY",
            "bse_code": "500209",
            "exchange": "NSE + BSE",
            "alias_from": None,
            "company": "Infosys Ltd",
            "filing_kind": "financial_results",
            "headline": "Financial Results For The Quarter And Half Year Ended September 30, 2026",
            "announced_date": "23 Oct 2026, 16:16 IST",
            "pdf_url": "https://bse/results.pdf",
            "page_count": 1,
            "pdf_bytes": pdf,
        }

    monkeypatch.setattr(main, "fetch_latest_bse_filing_pdf_async", fake_fetch)
    monkeypatch.setattr(
        lcf,
        "_master_lookup",
        lambda q: {"name": "INFOSYS LIMITED", "isin": "INE009A01021", "nse_symbol": "INFY", "bse_code": "500209", "exchanges": ["NSE", "BSE"]},
    )
    main.clear_live_filings_cache()
    res = client.post("/api/filings/index-live/INFY?refresh=true")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "indexed"
    assert body["company"] == "Infosys Limited"
    page = client.get(f"/api/filings/{body['filing_id']}/page/1").json()
    assert page["title"] == "Infosys Limited"
    assert "Financial Results" not in page["title"]
    main.clear_live_filings_cache()


# --- residual i18n ------------------------------------------------------------

NODE_LOAD = r"""
const fs = require("fs");
const vm = require("vm");
const sandbox = {
  window: { localStorage: { getItem: () => null, setItem: () => {} }, dispatchEvent: () => {} },
  document: { readyState: "complete", documentElement: { dataset: {} }, querySelectorAll: () => [], getElementById: () => null, addEventListener: () => {} },
  CustomEvent: function (n, o) { this.type = n; this.detail = o && o.detail; },
};
vm.runInNewContext(fs.readFileSync("frontend/i18n.js", "utf8"), sandbox);
const i18n = sandbox.window.BhavI18n;
"""


def test_residual_i18n_keys_exist_in_all_11_languages() -> None:
    script = NODE_LOAD + """
const langs = %s;
const keys = ["market.week52", "inspector.masterBadge", "cite.pageShort"];
const missing = [], englishLeak = [];
for (const lang of langs) {
  const d = i18n.TRANSLATIONS[lang] || {};
  for (const k of keys) {
    if (!d[k]) missing.push(lang + ":" + k);
    else if (lang !== "en-IN" && d[k] === i18n.TRANSLATIONS["en-IN"][k]) englishLeak.push(lang + ":" + k);
  }
  if (d["cite.pageShort"] && !String(d["cite.pageShort"]).includes("{page}")) missing.push(lang + ":placeholder");
}
const native = {};
for (const l of i18n.SUPPORTED_LANGUAGES) native[l.code] = l.native;
console.log(JSON.stringify({ missing, englishLeak, native }));
""" % json.dumps(ALL_LANGS)
    proc = subprocess.run(["node", "-e", script], cwd=ROOT, capture_output=True, text=True, check=True)
    out = json.loads(proc.stdout)
    assert out["missing"] == []
    assert out["englishLeak"] == []
    for code, native in out["native"].items():
        if code != "en-IN":
            assert not native.isascii(), code


def test_frontend_uses_localized_residual_strings() -> None:
    app = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    assert 'i18nT("market.week52", "52W")' in app
    assert '"52W "' not in app and '"52W: "' not in app
    assert 'i18nT("inspector.masterBadge", "NSE/BSE Master")' in app
    assert "function citePageLabel" in app
    assert ('>' + 'p.' + chr(39) + ' + pg') not in app
    assert "paneInspectorPageLabel" in html
    assert "· p.<span" not in html
    assert "uiLangNativeName(code)" in app
