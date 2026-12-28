"""Bhav v12.1 tests: localized Before You Buy scorecard, non-English /api/money-check, and mobile FAB clearance."""
from __future__ import annotations

import asyncio
import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend.main import app, demo_cache
from backend.rag import (
    _MONEY_CHECK_TITLES_BY_LANG,
    generate_money_check_scorecard,
    get_preset_money_check,
    is_money_check_localized,
    needs_native_script_localization,
)
from backend.ingest import DocumentChunk, ParsedFiling
from backend.rag import FilingIndex

ROOT = Path(__file__).resolve().parents[1]
ALL_LANGS = [
    "en-IN", "hi-IN", "ta-IN", "te-IN", "kn-IN",
    "mr-IN", "bn-IN", "gu-IN", "ml-IN", "pa-IN", "od-IN",
]


def test_i18n_js_has_all_v121_card_and_kpi_keys_across_11_languages() -> None:
    node_script = r"""
const fs = require("fs");
const vm = require("vm");
const code = fs.readFileSync("frontend/i18n.js", "utf8");
const sandbox = {
  window: { localStorage: { getItem: () => null, setItem: () => {} }, dispatchEvent: () => {} },
  document: {
    readyState: "complete",
    documentElement: { dataset: {} },
    querySelectorAll: () => [],
    getElementById: () => null,
    addEventListener: () => {},
  },
  CustomEvent: function(n, o) { this.type = n; this.detail = o && o.detail; },
};
vm.runInNewContext(code, sandbox);
const i18n = sandbox.window.BhavI18n;
const required = [
  "card.beforeYouBuy", "card.summaryLabel", "card.hearSummary",
  "card.saveCardPng", "card.copyVerdict", "card.verifyOnPage",
  "card.planToInvest", "card.badgeGreen", "card.badgeAmber", "card.badgeRed",
  "card.verifiedFigures", "card.audioBrief", "inspector.analyzeVisuals",
  "kpi.revenue", "kpi.netProfit", "kpi.pat", "kpi.ebitda",
  "kpi.netInterestIncome", "kpi.standalonePat", "kpi.netInterestMargin",
  "kpi.grossNpaCar", "kpi.depositsAdvances", "kpi.arpu",
  "kpi.operatingMargin", "kpi.operatingCashFlow",
];
const out = { missing: [], hiVerify: "", hiVerified: "", hiKpi: "" };
for (const lang of Object.keys(i18n.TRANSLATIONS)) {
  for (const k of required) {
    if (!i18n.TRANSLATIONS[lang][k]) out.missing.push(lang + ":" + k);
  }
}
out.langCount = Object.keys(i18n.TRANSLATIONS).length;
out.hiVerify = i18n.t("card.verifyOnPage", "hi-IN", { page: 4 });
out.hiVerified = i18n.t("card.verifiedFigures", "hi-IN", { n: 7 });
out.hiKpi = i18n.translateKpi("Net Interest Income", "hi-IN");
out.taBefore = i18n.t("card.beforeYouBuy", "ta-IN");
console.log(JSON.stringify(out));
"""
    res = subprocess.run(
        ["node", "-e", node_script],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=True,
    )
    data = json.loads(res.stdout.strip())
    assert data["langCount"] == 11
    assert data["missing"] == []
    assert "4" in data["hiVerify"] and "पृष्ठ" in data["hiVerify"]
    assert "7" in data["hiVerified"] and "सत्यापित" in data["hiVerified"]
    assert "शुद्ध ब्याज आय" == data["hiKpi"]
    assert "வாங்கும் முன்" == data["taBefore"]


def test_app_js_and_styles_css_v121_hooks() -> None:
    js = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    css = (ROOT / "frontend" / "styles.css").read_text(encoding="utf-8")
    assert 'i18nT("card.beforeYouBuy"' in js
    assert 'i18nT("card.summaryLabel"' in js
    assert 'i18nT("card.hearSummary"' in js
    assert 'i18nT("card.verifyOnPage"' in js
    assert 'i18nT("card.planToInvest"' in js
    assert "translateKpiLabel(" in js
    assert 'i18nT("inspector.analyzeVisuals"' in js
    assert "Bhav v12.1 — Mobile 390x844" in css
    assert "#briefOutput" in css
    assert ".audio-studio" in css


def test_money_check_localization_validators() -> None:
    assert needs_native_script_localization("Strong revenue growth with steady margins [Page 1]", "hi-IN") is True
    assert needs_native_script_localization("राजस्व में 9.7% की मजबूत वृद्धि हुई [Page 1]", "hi-IN") is False
    assert needs_native_script_localization("Strong revenue growth", "en-IN") is False

    en_payload = get_preset_money_check("hdfc_bank_q2_fy27", "en-IN")
    assert en_payload is not None
    assert is_money_check_localized(en_payload, "en-IN") is True
    assert is_money_check_localized(en_payload, "hi-IN") is False
    assert get_preset_money_check("hdfc_bank_q2_fy27", "hi-IN") is None
    assert get_preset_money_check("hdfc_bank_q2_fy27", "ta-IN") is None
    assert set(_MONEY_CHECK_TITLES_BY_LANG.keys()) == set(ALL_LANGS)


def test_generate_money_check_translates_english_llm_drift_for_hi_and_ta() -> None:
    chunk = DocumentChunk(
        chunk_id="hdfc_p1",
        filing_id="hdfc_bank_q2_fy27",
        page=1,
        text="Net Interest Income rose 9.7% YoY to ₹34,620 cr. Standalone PAT was ₹19,510 cr (+4.7% YoY). NIM stood at 3.16%. GNPA was 1.11%.",
        tables_md=[],
    )
    filing = ParsedFiling(
        filing_id="hdfc_bank_q2_fy27",
        title="HDFC Bank Q2 FY27",
        source_path="hdfc_bank_q2_fy27.pdf",
        num_pages=1,
        parser="pymupdf",
        chunks=[chunk],
    )
    idx = FilingIndex(filing=filing)

    class FakeSarvam:
        is_configured = True

        async def chat_completion(self, messages, temperature=0.0, max_tokens=900):
            # Simulate LLM drifting into English despite hi-IN / ta-IN prompt
            payload = {
                "overall_verdict": "Solid asset quality but watch net interest margin pressure.",
                "items": [
                    {"key": "growth", "title": "Revenue / Growth Trend", "badge": "green", "metric": "NII ₹34,620 cr (+9.7% YoY)", "detail": "Net Interest Income grew 9.7% YoY [Page 1].", "page": 1},
                    {"key": "margins", "title": "Margin & Profitability Direction", "badge": "amber", "metric": "NIM 3.16%", "detail": "Net Interest Margin stayed tight at 3.16% [Page 1].", "page": 1},
                    {"key": "balance_sheet", "title": "Balance Sheet / Asset Quality", "badge": "green", "metric": "GNPA 1.11%", "detail": "Gross NPA remained healthy at 1.11% [Page 1].", "page": 1},
                    {"key": "watch_out", "title": "Biggest Red Flag / Watch-Out", "badge": "amber", "metric": "PAT +4.7% YoY", "detail": "Headline PAT growth slowed to 4.7% YoY [Page 1].", "page": 1},
                ],
            }
            return SimpleNamespace(content=json.dumps(payload), model="sarvam-105b")

        async def translate_text(self, text, *, source_language_code="en-IN", target_language_code="hi-IN", model=None, mode="formal"):
            if target_language_code == "hi-IN":
                return SimpleNamespace(translated_text="हिंदी अनुवाद: यह हिंदी में स्कोरकार्ड का अनुवाद है और इसमें सभी सत्यापित आंकड़े सुरक्षित रखे गए हैं: " + text)
            return SimpleNamespace(translated_text="தமிழ் மொழிபெயர்ப்பு: இது தமிழில் மதிப்பெண் அட்டையின் மொழிபெயர்ப்பு மற்றும் சரிபார்க்கப்பட்ட அனைத்து எண்களும் பாதுகாக்கப்பட்டுள்ளன: " + text)

        async def prism_classify(self, *args, **kwargs):
            return SimpleNamespace(decisions={"grounded": "yes"}, latency_ms=10.0, model="sarvam-prism")

    hi_res = asyncio.run(generate_money_check_scorecard(idx, language_code="hi-IN", client=FakeSarvam()))
    assert hi_res["language_code"] == "hi-IN"
    assert is_money_check_localized(hi_res, "hi-IN") is True
    assert "हिंदी अनुवाद" in hi_res["overall_verdict"]
    assert all("[Page 1]" in it["detail"] for it in hi_res["items"])

    ta_res = asyncio.run(generate_money_check_scorecard(idx, language_code="ta-IN", client=FakeSarvam()))
    assert ta_res["language_code"] == "ta-IN"
    assert is_money_check_localized(ta_res, "ta-IN") is True
    assert "தமிழ் மொழிபெயர்ப்பு" in ta_res["overall_verdict"]


def test_money_check_endpoint_rejects_english_cached_entry_for_hindi(monkeypatch) -> None:
    en_poison = dict(get_preset_money_check("hdfc_bank_q2_fy27", "en-IN"))
    en_poison["language_code"] = "hi-IN"  # English prose wrongly tagged hi-IN
    monkeypatch.setattr(demo_cache, "get", lambda *a, **kw: en_poison)
    monkeypatch.setattr(demo_cache, "put", lambda *a, **kw: None)

    async def _fake_gen(idx, language_code="en-IN", client=None):
        return {
            "filing_id": "hdfc_bank_q2_fy27",
            "company": "HDFC Bank",
            "language_code": language_code,
            "overall_verdict": "मजबूत परिसंपत्ति गुणवत्ता, लेकिन मार्जिन पर नज़र रखें।",
            "items": [
                {"key": "growth", "title": "राजस्व और वृद्धि रुझान", "badge": "green", "metric": "₹34,620 करोड़", "detail": "शुद्ध ब्याज आय 9.7% बढ़ी [Page 4]", "page": 4},
                {"key": "margins", "title": "मार्जिन और लाभप्रदता की दिशा", "badge": "amber", "metric": "3.16%", "detail": "शुद्ध ब्याज मार्जिन 3.16% रहा [Page 3]", "page": 3},
                {"key": "balance_sheet", "title": "बैलेंस शीट / परिसंपत्ति गुणवत्ता", "badge": "green", "metric": "1.11%", "detail": "ग्रॉस NPA 1.11% पर स्थिर रहा [Page 3]", "page": 3},
                {"key": "watch_out", "title": "सबसे बड़ा जोखिम / सावधानी बिंदु", "badge": "amber", "metric": "+4.7%", "detail": "PAT वृद्धि 4.7% रही [Page 4]", "page": 4},
            ],
            "prism": {"model": "sarvam-prism", "decisions": {"grounded": "yes"}, "latency_ms": 10.0},
            "citations": [],
            "cited_pages": [3, 4],
            "grounding": {"checked_count": 4, "ungrounded_numbers": [], "hallucination_free": True},
            "latency_ms": 42.0,
            "model": "sarvam-105b",
            "cached": False,
        }

    monkeypatch.setattr("backend.main.generate_money_check_scorecard", _fake_gen)
    client = TestClient(app)
    r = client.post("/api/money-check", json={"filing_id": "hdfc_bank_q2_fy27", "language_code": "hi-IN"})
    assert r.status_code == 200
    body = r.json()
    assert is_money_check_localized(body, "hi-IN") is True
    assert "मजबूत परिसंपत्ति गुणवत्ता" in body["overall_verdict"]
