"""Focused tests for Gap 2: Hindi Simple Voice Mode / Before-you-buy Gross NPA and NIM wording."""
from __future__ import annotations

from backend.rag import (
    repair_indic_financial_semantics,
    repair_money_check_language,
    simplify_financial_english_for_translation,
)


def test_hindi_gross_npa_and_nim_drift_repaired() -> None:
    bad_verdict = (
        "निरंतर कोर जमा वृद्धि और ऋण-अदायगी (कुल एन.पी.ए.) कम 1.11% पर बनी रही, "
        "लेकिन खरीद से पहले एन.आई.एम. संपीड़न (3.16%) पर नजर रखी गई।"
    )
    fixed_verdict = repair_indic_financial_semantics(bad_verdict, "hi-IN")
    assert "ऋण-अदायगी" not in fixed_verdict
    assert "सकल एनपीए (डूबे कर्ज़)" in fixed_verdict
    assert "1.11%" in fixed_verdict

    bad_metric = "निम प्रवाह और 4.7% की रिपोर्ट की गई पी.ए.टी. गति"
    fixed_metric = repair_indic_financial_semantics(bad_metric, "hi-IN")
    assert "निम प्रवाह" not in fixed_metric
    assert "एनआईएम दबाव" in fixed_metric
    assert "4.7%" in fixed_metric


def test_pre_translation_simplifies_nim_drift() -> None:
    plain = simplify_financial_english_for_translation("NIM drift and 4.7% reported PAT pace")
    assert "NIM drift" not in plain
    assert "Net Interest Margin pressure" in plain


def test_cached_hdfc_hindi_money_check_repaired_in_postprocessing() -> None:
    cached_payload = {
        "filing_id": "hdfc_bank_q2_fy27",
        "language_code": "hi-IN",
        "overall_verdict": "निरंतर कोर जमा वृद्धि और ऋण-अदायगी (कुल एन.पी.ए.) कम 1.11% पर बनी रही।",
        "items": [
            {
                "key": "watch_out",
                "metric": "निम प्रवाह और 4.7% की रिपोर्ट की गई पी.ए.टी. गति",
                "detail": "एन.आई.एम. 3.16% तक नीचे आ गया है [Page 4]",
                "page": 4,
            }
        ],
    }
    fixed = repair_money_check_language(cached_payload, "hi-IN")
    assert "ऋण-अदायगी" not in fixed["overall_verdict"]
    assert "सकल एनपीए (डूबे कर्ज़)" in fixed["overall_verdict"]
    assert "निम प्रवाह" not in fixed["items"][0]["metric"]
    assert "एनआईएम दबाव" in fixed["items"][0]["metric"]
