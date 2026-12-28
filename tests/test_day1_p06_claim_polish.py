"""Day-1 P0.6: Check-a-Tip verdict clarity & polish regressions."""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pytest

from backend.rag import (
    claim_verdict_banner,
    claim_verdict_explainer,
    ensure_claim_headline_states_verdict,
    get_preset_claim_check,
    polish_claim_verdict_clarity,
)

ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
I18N = (ROOT / "frontend" / "i18n.js").read_text(encoding="utf-8")
CSS = (ROOT / "frontend" / "styles.css").read_text(encoding="utf-8")

LANGS = ["en-IN", "hi-IN", "ta-IN", "te-IN", "kn-IN", "bn-IN", "mr-IN", "gu-IN", "ml-IN", "pa-IN", "od-IN"]
VERDICTS = ["TRUE", "FALSE", "MISLEADING", "NOT STATED"]


def _node(script: str) -> str:
    proc = subprocess.run(["node", "-e", script], cwd=ROOT, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    return proc.stdout


# --- 1. Localized verdict banners -------------------------------------------------

@pytest.mark.parametrize("lang", LANGS)
@pytest.mark.parametrize("verdict", VERDICTS)
def test_banner_localized_for_every_language_and_verdict(lang: str, verdict: str) -> None:
    banner = claim_verdict_banner(verdict, lang)
    explainer = claim_verdict_explainer(verdict, lang)
    assert banner.strip() and explainer.strip()
    assert banner.upper() not in {"TRUE", "FALSE", "MISLEADING", "NOT STATED"}
    if lang != "en-IN":
        assert not banner.isascii(), (lang, verdict, banner)
        assert not explainer.isascii(), (lang, verdict, explainer)


def test_required_false_banner_wording() -> None:
    assert claim_verdict_banner("FALSE", "hi-IN") == "यह टिप गलत है"
    assert claim_verdict_banner("FALSE", "ta-IN") == "தவறான தகவல்"
    assert claim_verdict_banner("FALSE", "en-IN") == "This tip is FALSE"


def test_banners_are_distinct_per_verdict() -> None:
    for lang in LANGS:
        banners = [claim_verdict_banner(v, lang) for v in VERDICTS]
        assert len(set(banners)) == 4, lang


def test_polish_attaches_banner_and_is_idempotent() -> None:
    payload = {"verdict": "false", "headline": "HDFC Bank PAT 20% YoY உயர்வு Q2 FY27", "language_code": "ta-IN"}
    once = polish_claim_verdict_clarity(dict(payload), "ta-IN")
    twice = polish_claim_verdict_clarity(dict(once), "ta-IN")
    assert once["verdict"] == "FALSE"
    assert once["verdict_banner"] == "தவறான தகவல்"
    assert once["verdict_explainer"]
    assert once == twice


def test_english_preset_claim_check_carries_banner() -> None:
    preset = get_preset_claim_check(
        "hdfc_bank_q2_fy27", "WhatsApp forward: HDFC Bank PAT jumped 20% YoY in Q2 FY27", "en-IN"
    )
    assert preset is not None
    assert preset["verdict"] == "FALSE"
    assert preset["verdict_banner"] == "This tip is FALSE"
    assert preset["headline"].startswith("False — ")


def test_claim_endpoint_polishes_every_path() -> None:
    main = (ROOT / "backend" / "main.py").read_text(encoding="utf-8")
    start = main.index('@app.post("/api/claim-check")')
    body = main[start:start + 3000]
    assert body.count("polish_claim_verdict_clarity(") >= 3


# --- 2. FALSE / MISLEADING headlines state the verdict -----------------------------

def test_tamil_false_headline_gets_false_prefix() -> None:
    out = ensure_claim_headline_states_verdict("HDFC Bank PAT 20% YoY உயர்வு Q2 FY27", "FALSE", "ta-IN")
    assert out == "தவறான தகவல் — HDFC Bank PAT 20% YoY உயர்வு Q2 FY27"


@pytest.mark.parametrize(
    "lang,headline,prefix",
    [
        ("en-IN", "HDFC Bank PAT grew 20% YoY in Q2 FY27", "False — "),
        ("hi-IN", "HDFC Bank का PAT Q2 FY27 में 20% YoY बढ़ा", "गलत — "),
        ("te-IN", "HDFC Bank PAT 20% YoY పెరిగింది", "తప్పు — "),
        ("kn-IN", "HDFC Bank PAT 20% YoY ಹೆಚ್ಚಾಗಿದೆ", "ತಪ್ಪು — "),
        ("bn-IN", "HDFC Bank PAT 20% YoY বেড়েছে", "ভুল — "),
        ("mr-IN", "HDFC Bank चा PAT 20% YoY वाढला", "चुकीचे — "),
        ("gu-IN", "HDFC Bank નો PAT 20% YoY વધ્યો", "ખોટું — "),
        ("ml-IN", "HDFC Bank PAT 20% YoY വർദ്ധിച്ചു", "തെറ്റ് — "),
        ("pa-IN", "HDFC Bank ਦਾ PAT 20% YoY ਵਧਿਆ", "ਗਲਤ — "),
        ("od-IN", "HDFC Bank PAT 20% YoY ବୃଦ୍ଧି ପାଇଛି", "ଭୁଲ — "),
    ],
)
def test_false_headline_prefix_all_languages(lang: str, headline: str, prefix: str) -> None:
    out = ensure_claim_headline_states_verdict(headline, "FALSE", lang)
    assert out.startswith(prefix), out
    assert headline in out


@pytest.mark.parametrize(
    "lang,headline",
    [
        ("en-IN", "False — HDFC Bank Q2 FY27 PAT grew 4.7% YoY, not 20%"),
        ("hi-IN", "WhatsApp forward का दावा है कि HDFC Bank का PAT Q2 FY27 में 20% YoY बढ़ा, जो कि गलत है।"),
        ("ta-IN", "வாட்ஸ்அப் ஃபார்வர்டு தவறானது"),
        ("ta-IN", "HDFC Bank-இன் PAT 20% YoY அதிகரிக்கவில்லை"),
    ],
)
def test_headline_already_saying_false_is_not_prefixed(lang: str, headline: str) -> None:
    assert ensure_claim_headline_states_verdict(headline, "FALSE", lang) == headline


def test_misleading_headline_gets_misleading_prefix() -> None:
    out = ensure_claim_headline_states_verdict("HDFC Bank PAT 20% YoY உயர்வு Q2 FY27", "MISLEADING", "ta-IN")
    assert out.startswith("தவறாக வழிநடத்தும் — ")
    assert ensure_claim_headline_states_verdict(out, "MISLEADING", "ta-IN") == out


@pytest.mark.parametrize("verdict", ["TRUE", "NOT STATED"])
def test_true_and_not_stated_headlines_untouched(verdict: str) -> None:
    headline = "HDFC Bank PAT 20% YoY உயர்வு Q2 FY27"
    assert ensure_claim_headline_states_verdict(headline, verdict, "ta-IN") == headline


def test_saved_live_tamil_payload_headline_fixed() -> None:
    saved = Path("/tmp/audit-v1251/claim_hdfc_ta-IN.json")
    if not saved.exists():
        pytest.skip("saved live payload not present")
    data = json.loads(saved.read_text(encoding="utf-8"))
    out = polish_claim_verdict_clarity(dict(data), "ta-IN")
    assert out["verdict"] == "FALSE"
    assert out["headline"].startswith("தவறான தகவல் — ")
    assert out["verdict_banner"] == "தவறான தகவல்"


# --- 3. Clean company names in loading states --------------------------------------

def test_claim_loading_uses_clean_company_name() -> None:
    assert '{ filing: fid }' not in APP
    assert 'loading.claim' in APP
    m = re.search(r'i18nT\("loading\.claim"[^\n]*', APP)
    assert m and "companyDisplayName(fid)" in m.group(0)


def test_company_display_name_helper_maps_curated_ids() -> None:
    for fid, name in [
        ("hdfc_bank_q2_fy27", "HDFC Bank"),
        ("icici_bank_q2_fy27", "ICICI Bank"),
        ("reliance_q2_fy27", "Reliance Industries"),
        ("wipro_q2_fy27", "Wipro"),
        ("bharti_airtel_q2_fy27", "Bharti Airtel"),
    ]:
        assert f'{fid}: "{name}"' in APP
    assert "function companyDisplayName(filingId)" in APP


def test_no_loading_state_interpolates_raw_filing_id() -> None:
    for line in APP.splitlines():
        if "spinner" in line and "loading" in line.lower():
            assert not re.search(r"\{\s*(filing|company)\s*:\s*(fid|filingId|state\.activeFilingId)\s*\}", line), line


# --- 4. Consistent single localized page citation ----------------------------------

def _extract_fn(name: str) -> str:
    start = APP.index("function " + name)
    depth = 0
    i = APP.index("{", start)
    for j in range(i, len(APP)):
        if APP[j] == "{":
            depth += 1
        elif APP[j] == "}":
            depth -= 1
            if depth == 0:
                return APP[start:j + 1]
    raise AssertionError(name)


def test_multi_page_citation_not_rendered_as_company_page() -> None:
    words = re.search(r'const LOCALIZED_PAGE_WORDS = "([^"]+)";', APP).group(1)
    script = f"""
    const LOCALIZED_PAGE_WORDS = {json.dumps(words)};
    const state = {{ activeFilingId: "hdfc_bank_q2_fy27" }};
    const escapeHtml = (s) => String(s || "");
    const citePageLabel = (p) => "पृष्ठ " + p;
    const resolveFilingIdFromCompany = () => "hdfc_bank_q2_fy27";
    const SINGLE_PAGE_CITE_RE = new RegExp("\\\\[(?:" + LOCALIZED_PAGE_WORDS + ")\\\\s*(\\\\d+)\\\\]", "gi");
    const COMP_PAGE_CITE_RE = new RegExp("\\\\[([^\\\\],]+),\\\\s*(?:" + LOCALIZED_PAGE_WORDS + ")\\\\s*(\\\\d+)\\\\]", "gi");
    const MULTI_PAGE_CITE_RE = new RegExp("\\\\[(?:" + LOCALIZED_PAGE_WORDS + ")\\\\s*\\\\d+(?:\\\\s*(?:,|&|and)\\\\s*(?:(?:" + LOCALIZED_PAGE_WORDS + ")\\\\s*)?\\\\d+)+\\\\]", "gi");
    {_extract_fn("uniquePageNumbers")}
    {_extract_fn("pageCiteButton")}
    {_extract_fn("multiPageCiteButtons")}
    {_extract_fn("looksLikePageToken")}
    {_extract_fn("replacePageCitations")}
    const a = replacePageCitations("[Page 3, Page 4]", "hdfc_bank_q2_fy27");
    const b = replacePageCitations("[HDFC Bank, Page 3] and [Page 4]", "hdfc_bank_q2_fy27");
    const c = replacePageCitations("[पृष्ठ 3, पृष्ठ 4]", "hdfc_bank_q2_fy27");
    console.log(JSON.stringify({{a, b, c}}));
    """
    out = json.loads(_node(script))
    assert "Page 3 · " not in out["a"]
    assert out["a"].count("<button") == 2
    assert 'data-page="3"' in out["a"] and 'data-page="4"' in out["a"]
    assert "HDFC Bank · पृष्ठ 3" in out["b"]
    assert "पृष्ठ 3 · " not in out["c"]
    assert out["c"].count("<button") == 2


def test_citation_pills_use_full_localized_page_word() -> None:
    fn = _extract_fn("citePageLabel")
    assert 'i18nT("inspector.pageWord"' in fn
    assert "cite.pageShort" not in fn
    for word in ["पृष्ठ", "பக்கம்", "ପୃଷ୍ଠା", "પાનું"]:
        assert f'"inspector.pageWord": "{word}"' in I18N


def test_claim_proof_shows_single_deduped_primary_page() -> None:
    words = re.search(r'const LOCALIZED_PAGE_WORDS = "([^"]+)";', APP).group(1)
    script = f"""
    const LOCALIZED_PAGE_WORDS = {json.dumps(words)};
    {_extract_fn("uniquePageNumbers")}
    const CLAIM_PAGE_REF_RE = new RegExp("(?:" + LOCALIZED_PAGE_WORDS + ")\\\\s*(\\\\d+)", "gi");
    {_extract_fn("claimProofPages")}
    console.log(JSON.stringify([
      claimProofPages({{cited_pages: [3, 4, 4], actual_filing_fact: "தனித்தனி PAT YoY 4.7% [Page 4]. PAT ₹ 19,510 கோடி [Page 3]."}}),
      claimProofPages({{cited_pages: [4], actual_filing_fact: "Standalone PAT +4.7% YoY [Page 4]."}}),
      claimProofPages({{cited_pages: [3, 3], actual_filing_fact: "no page tag"}}),
      claimProofPages({{cited_pages: [], actual_filing_fact: ""}}),
    ]));
    """
    out = json.loads(_node(script))
    assert out == [[4], [4], [3], []]


def test_claim_proof_chip_uses_localized_label() -> None:
    assert 'i18nT("card.verifyOnPage"' not in APP[APP.index("async function runClaimCheck"):APP.index("async function runClaimCheck") + 6000]


# --- 1b. Frontend banner rendering ---------------------------------------------------

def test_frontend_renders_banner_instead_of_small_stamp() -> None:
    claim_src = APP[APP.index("async function runClaimCheck"):]
    claim_src = claim_src[: claim_src.index("copyVerdictCardBtn")]
    assert "claim-verdict-banner" in claim_src
    assert '<span class="claim-stamp ' not in claim_src
    assert "claim-verdict-explainer" in claim_src
    for cls in ["claim-banner-false", "claim-banner-true", "claim-banner-misleading", "claim-banner-not-stated"]:
        assert cls in APP and "." + cls in CSS
    assert "यह टिप गलत है" in APP and "தவறான தகவல்" in APP


def test_i18n_has_banner_keys_for_all_languages() -> None:
    for lang in LANGS:
        for key in ["claim.banner.false", "claim.banner.true", "claim.banner.misleading", "claim.banner.not_stated"]:
            assert I18N.count(f'"{key}"') >= 11, key
    assert '"claim.banner.false": "यह टिप गलत है"' in I18N
    assert '"claim.banner.false": "தவறான தகவல்"' in I18N
    assert '"claim.banner.false": "This tip is FALSE"' in I18N
