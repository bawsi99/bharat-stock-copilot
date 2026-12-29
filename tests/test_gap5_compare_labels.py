"""Focused tests for Gap 5: Compare label deduplication and Hindi Compare table header localization."""
from __future__ import annotations

import subprocess
from pathlib import Path

from backend.rag import localize_compare_table

APP_JS = Path(__file__).resolve().parent.parent / "frontend" / "app.js"


def test_expand_plain_jargon_does_not_duplicate_gross_npa() -> None:
    src = APP_JS.read_text(encoding="utf-8")
    start = src.index("function expandPlainJargon(")
    end = src.index("/* /P1.2 display helpers */", start)
    fn_src = src[start:end]
    js = (
        "function uiLangCode() { return 'en-IN'; }\n"
        "function i18nT(k, d) { return d; }\n"
        + fn_src
        + "\n"
        + "const inputs = ["
        + "  'Gross NPA (GNPA) ratio',"
        + "  'bad loans (Gross NPA) ratio',"
        + "  'bad loans (Gross NPA) (GNPA) ratio',"
        + "  'Gross NPA ratio',"
        + "];"
        + "for (const inp of inputs) {"
        + "  const out = expandPlainJargon(inp);"
        + "  if (out !== 'bad loans (Gross NPA) ratio') { console.error('FAIL', inp, '->', out); process.exit(1); }"
        + "}"
        + "console.log('OK');"
    )
    proc = subprocess.run(["node", "-e", js], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_hindi_compare_table_localizes_english_row_headers() -> None:
    md = (
        "| मेट्रिक | HDFC Bank | Reliance Industries | Wipro |\n"
        "|---|---|---|---|\n"
        "| Net revenue / Gross Revenue | ₹ 48,450 करोड़ | ₹ 3,62,268 करोड़ | ₹ 24,750 करोड़ |\n"
        "| PAT incl. associates & JVs | ₹ 19,510 करोड़ | ₹ 29,550 करोड़ | ₹ 3,200 करोड़ |\n"
        "| YoY growth in profit after tax | 4.7% | 33.8% | -1.9% |"
    )
    out = localize_compare_table(md, "hi-IN")
    assert "Net revenue / Gross Revenue" not in out
    assert "Gross Revenue" not in out
    assert "PAT incl. associates & JVs" not in out
    assert "YoY growth in profit after tax" not in out
    assert "राजस्व / नेट इंटरेस्ट इनकम" in out
    assert "कर पश्चात लाभ (PAT)" in out
    assert "PAT साल-दर-साल वृद्धि" in out
