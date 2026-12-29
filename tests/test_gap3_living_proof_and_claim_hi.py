"""Focused tests for Gap 3: Hindi Living Proof localization guard and Check-a-Tip English leak cleanup."""
from __future__ import annotations

import subprocess
from pathlib import Path

from backend.rag import localize_hindi_claim_terms, polish_claim_verdict_clarity

APP_JS = Path(__file__).resolve().parent.parent / "frontend" / "app.js"


def test_living_proof_rejects_mixed_latin_in_hindi() -> None:
    src = APP_JS.read_text(encoding="utf-8")
    start = src.index("function livingProofTextLooksLocalized(")
    end = src.index("function renderLivingProofQuote(", start)
    fn_src = src[start:end]
    js = (
        fn_src
        + "\n"
        + "const cases = ["
        + "  [livingProofTextLooksLocalized('WhatsApp forward का दावा गलत है: HDFC Bank का PAT YoY 20% नहीं, बल्कि 4.7% बढ़ा है', 'hi-IN'), false],"
        + "  [livingProofTextLooksLocalized('स्टैंडअलोन लाभ 4.7% बढ़ा और ₹19,510 करोड़ रहा। 20% वाला दावा फाइलिंग से मेल नहीं खाता।', 'hi-IN'), true],"
        + "  [livingProofTextLooksLocalized('फ़ाइलिंग से मेल नहीं खाता — गलत', 'hi-IN'), true],"
        + "  [livingProofTextLooksLocalized('Standalone PAT grew 4.7% YoY.', 'en-IN'), true],"
        + "];"
        + "for (const [got, want] of cases) { if (got !== want) { console.error('FAIL', got, want); process.exit(1); } }"
        + "console.log('OK');"
    )
    proc = subprocess.run(["node", "-e", js], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_hindi_claim_check_localizes_whatsapp_pat_yoy() -> None:
    raw = "WhatsApp forward का दावा गलत है: HDFC Bank का PAT YoY 20% नहीं, बल्कि 4.7% बढ़ा है [Page 4]।"
    cleaned = localize_hindi_claim_terms(raw, "hi-IN")
    assert "WhatsApp" not in cleaned
    assert "forward" not in cleaned
    assert "PAT" not in cleaned
    assert "YoY" not in cleaned
    assert "व्हाट्सएप फॉरवर्ड" in cleaned
    assert "शुद्ध लाभ" in cleaned
    assert "4.7%" in cleaned
    assert "[Page 4]" in cleaned


def test_polish_claim_verdict_clarity_cleans_hindi_payload() -> None:
    payload = {
        "verdict": "FALSE",
        "headline": "WhatsApp forward का दावा गलत है: HDFC Bank का PAT YoY 20% नहीं, बल्कि 4.7% बढ़ा है",
        "explanation": "HDFC Bank का Standalone PAT YoY 4.7% बढ़ा है [Page 4]।",
        "language_code": "hi-IN",
    }
    out = polish_claim_verdict_clarity(payload, "hi-IN")
    assert "WhatsApp" not in out["headline"]
    assert "PAT" not in out["headline"]
    assert "YoY" not in out["headline"]
    assert "Standalone" not in out["explanation"]
