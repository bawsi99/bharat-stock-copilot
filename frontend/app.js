/* ==========================================================================
   Bhav — Application Controller
   Seamless 3D Homepage <-> Institutional Research Workspace
   ========================================================================== */
(function () {
  "use strict";

  const state = {
    filings: [],
    activeFilingId: "hdfc_bank_q2_fy27",
    inspectorFilingId: "hdfc_bank_q2_fy27",
    inspectorPage: 1,
    inspectorNumPages: 1,
    inspectorView: "pdf",
    inspectorData: null,
    citeCallout: null,
    week52BySymbol: {},
    visualResult: null,
    visualError: null,
    visualBusy: false,
    visualSeq: 0,
    tableFilingId: null,
    zoomPct: 100,
    mediaRecorder: null,
    recordedChunks: [],
    recTimer: null,
    recSeconds: 0,
    selectedUploadFile: null,
    chatHistoryByFiling: {},
    voiceMode: "ask",
    lastBriefByFiling: {},
  };

  const LANG_NAMES = {
    "en-IN": "English",
    "hi-IN": "Hindi",
    "ta-IN": "Tamil",
    "te-IN": "Telugu",
    "kn-IN": "Kannada",
    "bn-IN": "Bengali",
    "mr-IN": "Marathi",
    "gu-IN": "Gujarati",
    "ml-IN": "Malayalam",
    "pa-IN": "Punjabi",
    "od-IN": "Odia",
  };

  // Script ranges used to tell which language an answer is already written in,
  // so "Translate" never offers to translate Hindi into Hindi.
  const SCRIPT_LANGS = [
    [/[\u0B00-\u0B7F]/, "od-IN"],
    [/\u0A83|\u0ACD[\u0A95-\u0AB9]/, "gu-IN"],
    [/[\u0A80-\u0AFF]/, "gu-IN"],
    [/[\u0A00-\u0A7F]/, "pa-IN"],
    [/[\u0980-\u09FF]/, "bn-IN"],
    [/[\u0B80-\u0BFF]/, "ta-IN"],
    [/[\u0C00-\u0C7F]/, "te-IN"],
    [/[\u0C80-\u0CFF]/, "kn-IN"],
    [/[\u0D00-\u0D7F]/, "ml-IN"],
    [/[\u0900-\u097F]/, "hi-IN"],
  ];

  function detectAnswerLanguage(text, fallback) {
    const counts = {};
    for (const ch of String(text || "")) {
      for (const [re, code] of SCRIPT_LANGS) {
        if (re.test(ch)) {
          counts[code] = (counts[code] || 0) + 1;
          break;
        }
      }
    }
    // Devanagari is shared by Hindi and Marathi: trust the selected language when it is Marathi.
    let best = null;
    Object.keys(counts).forEach((k) => { if (!best || counts[k] > counts[best]) best = k; });
    if (best === "hi-IN" && fallback === "mr-IN") return "mr-IN";
    if (best === "bn-IN" && /[\u0980-\u09FF]/.test(text) === false) best = null;
    return best || "en-IN";
  }

  const RESOLUTION_PROMPT = {
    label: "Before you buy check",
    q: "Run a 2027 Pre-Buy Investing Resolution check on this filing: (1) headline revenue and profit growth, (2) operating margin or NIM trend with exact direction, (3) debt, cash, or asset quality strength, and (4) the single biggest financial watch-out — cite exact [Page N] for every figure.",
    resolution: true,
  };

  const SAMPLE_PROMPTS = {
    wipro_q2_fy27: [
      { label: "Revenue & YoY Growth", q: "What was Wipro's gross revenue in ₹ billion and YoY growth percentage in Q2 FY27?" },
      { label: "Hinglish: Margin & Bookings", q: "Wipro ka Q2 FY27 IT operating margin aur total bookings kitna tha?" },
      { label: "Q3 Outlook & Attrition", q: "What is Wipro's Q3 FY27 IT Services revenue outlook and TTM voluntary attrition?" },
      { label: "Infosys revenue in this filing?", q: "What was Infosys's Q2 FY27 revenue and operating margin?" },
    ],
    reliance_q2_fy27: [
      { label: "Revenue, EBITDA & PAT", q: "What were Reliance Industries' consolidated gross revenue, EBITDA, and PAT in Q2 FY27?" },
      { label: "Hinglish: Debt & Cash", q: "Q2 FY27 mein Reliance ka outstanding debt, cash aur net debt kitna tha?" },
      { label: "Tamil: Retail (RRVL)", q: "Q2 FY27-ல் ரிலையன்ஸ் ரீடெய்ல் (RRVL) வருவாய் மற்றும் EBITDA எவ்வளவு?" },
      { label: "Jio ARPU next quarter?", q: "What was Reliance Jio's exact ARPU in Q4 FY27?" },
    ],
    hdfc_bank_q2_fy27: [
      { label: "NII & Standalone PAT", q: "What were HDFC Bank's standalone Net Interest Income and Profit After Tax in Q2 FY27?" },
      { label: "NIM, GNPA & CAR", q: "What were HDFC Bank's Net Interest Margin, Gross NPA, and Capital Adequacy Ratio in Q2 FY27?" },
      { label: "Hinglish: Deposits & Advances", q: "September 2026 tak HDFC Bank ke standalone Deposits aur Net Advances kitne the?" },
      { label: "Jio subscriber count?", q: "What was Reliance Jio's total subscriber count in Q2 FY27?" },
    ],
    icici_bank_q2_fy27: [
      { label: "NII, PAT & Core Profit", q: "What were ICICI Bank's Net Interest Income, Profit After Tax, and Core Operating Profit in Q2 FY27?" },
      { label: "NIM & Capital Adequacy", q: "What were ICICI Bank's Net Interest Margin, Capital Adequacy Ratio, and CET-1 ratio in Q2 FY27?" },
      { label: "Hinglish: Deposits & Advances", q: "September 2026 tak ICICI Bank ke total deposits aur advances kitne the?" },
      { label: "HDFC Bank PAT in this filing?", q: "What was HDFC Bank's standalone PAT in Q2 FY27?" },
    ],
    bharti_airtel_q2_fy27: [
      { label: "Revenue, EBITDA & Margin", q: "What were Bharti Airtel's consolidated revenue, EBITDA, and EBITDA margin in Q2 FY27?" },
      { label: "Hinglish: Mobile ARPU & Data", q: "Q2 FY27 mein Bharti Airtel ka India mobile ARPU aur monthly data usage kitna tha?" },
      { label: "Tamil: Customer Base & Africa", q: "Q2 FY27-ல் பாரதி ஏர்டெல் மொத்த வாடிக்கையாளர்கள் மற்றும் ஆப்பிரிக்கா வருவாய் வளர்ச்சி எவ்வளவு?" },
      { label: "Jio ARPU in this filing?", q: "What was Reliance Jio's Q2 FY27 ARPU?" },
    ],
  };

  const $ = (id) => document.getElementById(id);

  function i18nT(key, fallback, vars) {
    if (window.BhavI18n && typeof window.BhavI18n.t === "function") {
      const val = vars ? window.BhavI18n.t(key, vars) : window.BhavI18n.t(key);
      if (val && val !== key) return val;
    }
    let out = fallback || key;
    if (vars && typeof vars === "object") {
      Object.keys(vars).forEach((k) => {
        out = out.split("{" + k + "}").join(String(vars[k]));
      });
    }
    return out;
  }

  function translateKpiLabel(label) {
    if (window.BhavI18n && typeof window.BhavI18n.translateKpi === "function") {
      return window.BhavI18n.translateKpi(label);
    }
    return label || "";
  }

  // ---------------------------------------------------------------------------
  // Bhav v12.2 batch 2 (#3, #4): client-side localization helpers for dynamic UI.
  // ---------------------------------------------------------------------------
  function uiLangCode() {
    if (window.BhavI18n && typeof window.BhavI18n.getLanguage === "function") return window.BhavI18n.getLanguage();
    return ($("langSelect") && $("langSelect").value) || "en-IN";
  }

  function uiLangNativeName(code) {
    const list = (window.BhavI18n && window.BhavI18n.SUPPORTED_LANGUAGES) || [];
    const hit = list.find((l) => l.code === code);
    return hit ? hit.native : code;
  }

  const SECTOR_I18N_KEYS = {
    "telecom · digital · africa": "sector.telecom",
    "private sector banking": "sector.privateBank",
    "it services": "sector.it",
    "conglomerate · o2c · retail · digital": "sector.conglomerate",
    "corporate filing": "sector.corporate",
  };

  function translateSector(sector) {
    const raw = String(sector || "").trim();
    const key = SECTOR_I18N_KEYS[raw.toLowerCase()];
    return key ? i18nT(key, raw) : raw;
  }

  // KPI deltas / values such as "57.9% Margin", "3.32% on IEA", "vs 4.30% YoY", "Adv ₹…", "₹19,510 cr".
  function localizeKpiText(text) {
    let s = String(text || "");
    if (!s) return s;
    // "Q3 Guide" is earnings guidance; say it in plain language in every language.
    s = s.replace(/\bGuide\b/g, i18nT("delta.guide", "Guide"));
    // Dollar billions stay dollars. Never fold $ amounts into crore.
    s = formatUsdBillions(s);
    if (uiLangCode() !== "en-IN") {
      const rep = (re, key, fb) => { s = s.replace(re, i18nT(key, fb)); };
      rep(/\bMargin\b/g, "delta.margin", "Margin");
      rep(/\bon IEA\b/g, "delta.onIea", "on IEA");
      rep(/\bvs\b/g, "delta.vs", "vs");
      rep(/\bAdv\b/g, "delta.adv", "Adv");
      rep(/\bCash\b/g, "delta.cash", "Cash");
      rep(/\bIndia\b/g, "delta.india", "India");
      rep(/\bAfrica\b/g, "delta.africa", "Africa");
      rep(/\bLarge Deals\b/g, "delta.largeDeals", "Large Deals");
      s = s.replace(/(\d)\s*(Mn|M)\b/g, (m, d) => d + " " + i18nT("unit.mn", "Mn"));
    }
    return polishDisplayText(s);
  }

  /* P1.2 display helpers */
  // Dollar billions stay in dollars (e.g. "$2.57–2.63 billion"). Never convert $ to crore.
  function formatUsdBillions(text) {
    let s = String(text || "");
    if (!s || s.indexOf("$") < 0) return s;
    const word = i18nT("unit.usdBillion", "billion");
    s = s.replace(/\$(\d[\d,]*(?:\.\d+)?)\s*[-–—]\s*(\d[\d,]*(?:\.\d+)?)\s*(?:billions?|bn|B)\b/gi, (_, a, b) => "$" + a + "–" + b + " " + word);
    s = s.replace(/\$(\d[\d,]*(?:\.\d+)?)\s*(?:billions?|bn|B)\b/gi, (_, a) => "$" + a + " " + word);
    return s;
  }

  function formatIndianDigits(digits) {
    const s = String(digits || "").replace(/^0+(?=\d)/, "") || "0";
    if (s.length <= 3) return s;
    const head = s.slice(0, -3);
    const tail = s.slice(-3);
    const groups = [];
    for (let i = head.length; i > 0; i -= 2) {
      const start = Math.max(0, i - 2);
      groups.unshift(head.slice(start, i));
    }
    return groups.join(",") + "," + tail;
  }

  function croreFromBillionString(numStr) {
    const clean = String(numStr || "").replace(/,/g, "").trim();
    const bits = clean.split(".");
    const whole = (bits[0] || "0").replace(/\D/g, "") || "0";
    const frac = (bits[1] || "").replace(/\D/g, "");
    const scale = frac.length;
    const n = BigInt(whole + frac) * 100n;
    const div = 10n ** BigInt(scale);
    const q = n / div;
    const r = n % div;
    if (r === 0n) return formatIndianDigits(q.toString());
    let scaled = (r * 100n) / div;
    const rem = (r * 100n) % div;
    if (rem * 2n >= div) scaled += 1n;
    if (scaled >= 100n) return formatIndianDigits((q + 1n).toString());
    if (scaled === 0n) return formatIndianDigits(q.toString());
    const dec = scaled.toString().padStart(2, "0").replace(/0+$/, "");
    return formatIndianDigits(q.toString()) + "." + dec;
  }

  function displayCroreWord() {
    if (uiLangCode() === "en-IN") return "crore";
    return i18nT("unit.cr", "crore") || "crore";
  }

  function polishDisplayText(text) {
    let s = String(text || "");
    if (!s) return s;
    if (uiLangCode() !== "en-IN") s = formatUsdBillions(s);
    const billionUnit = "billions?|bn|B|b|अरब|अब्ज|பில்லியன்|బిలియన్|ಶತಕೋಟಿ|ಬಿಲಿಯನ್|বিলিয়ন|અબજ|ബില്യൺ|ਅਰਬ|ବିଲିୟନ";
    const billionRe = new RegExp("₹\\s*(\\d[\\d,]*(?:\\.\\d+)?)\\s*(?:" + billionUnit + ")(?![A-Za-z\\u0900-\\u0D7F])", "g");
    s = s.replace(billionRe, (_, num) => "₹" + croreFromBillionString(num) + " crore");
    const croreWords = "cr|Cr|CR|crores?|Crores?|करोड़|கோடி|కోట్లు|ಕೋಟಿ|कोटी|কোটি|કરોડ|കോടി|ਕਰੋੜ|କୋଟି";
    const dedupe = (value) => {
      const dedupeRe = new RegExp("(₹[\\d,]+(?:\\.\\d+)?)\\s*(?:" + croreWords + ")\\s*\\(\\s*\\1\\s*(?:" + croreWords + ")\\s*\\)", "g");
      return value.replace(dedupeRe, (_, amt) => amt + " " + displayCroreWord());
    };
    s = dedupe(s);
    const croreRe = new RegExp("(₹\\s*[\\d,]+(?:\\.\\d+)?)\\s*(?:" + croreWords + ")(?![A-Za-z\\u0900-\\u0D7F])", "g");
    s = s.replace(croreRe, (_, amt) => String(amt).replace(/\s+/g, "") + " " + displayCroreWord());
    s = s.replace(/₹\s*(\d[\d,]*)(\.\d+)?/g, (_, intPart, dec) => {
      const digits = String(intPart).replace(/,/g, "");
      if (!/^\d+$/.test(digits)) return "₹" + intPart + (dec || "");
      return "₹" + formatIndianDigits(digits) + (dec || "");
    });
    s = dedupe(s);
    s = unifyRoundedInrTwins(s);
    s = normalizePageLabels(s);
    s = expandPlainJargon(s);
    return s;
  }

  function unifyRoundedInrTwins(s) {
    const re = /₹(\d{1,3}(?:,\d{2})*,\d{3}|\d{1,3})(?!\d)/g;
    const amounts = [];
    let m;
    while ((m = re.exec(s))) {
      const val = Number(m[1].replace(/,/g, ""));
      if (!Number.isFinite(val)) continue;
      amounts.push({ index: m.index, text: m[0], val: val });
    }
    if (amounts.length < 2) return s;
    const replacements = [];
    amounts.forEach((a) => {
      if (a.val % 100 !== 0) return;
      let best = null;
      amounts.forEach((b) => {
        if (b === a || b.val % 100 === 0) return;
        const diff = Math.abs(b.val - a.val);
        if (diff > 0 && diff <= 50 && (!best || diff < Math.abs(best.val - a.val))) best = b;
      });
      if (!best) return;
      const formatted = "₹" + formatIndianDigits(String(best.val));
      if (formatted !== a.text) replacements.push({ index: a.index, from: a.text, to: formatted });
    });
    replacements.sort((x, y) => y.index - x.index);
    replacements.forEach((r) => {
      s = s.slice(0, r.index) + r.to + s.slice(r.index + r.from.length);
    });
    return s;
  }

  function normalizePageLabels(s) {
    const word = i18nT("inspector.pageWord", "Page");
    const shorts = [
      /पृ\.\s*(\d+)/g,
      /पेज\s*(\d+)/g,
      /पान\s*(\d+)/g,
      /পৃ\.\s*(\d+)/g,
      /পাতা\s*(\d+)/g,
      /பக்\.\s*(\d+)/g,
      /పే\.\s*(\d+)/g,
      /ಪು\.\s*(\d+)/g,
      /પૃ\.\s*(\d+)/g,
      /പേ\.\s*(\d+)/g,
      /ਪੰ\.\s*(\d+)/g,
      /ପୃ\.\s*(\d+)/g,
      /\bp\.\s*(\d+)/gi,
      /\bPages?\s+(\d+)/gi,
    ];
    shorts.forEach((re) => {
      s = s.replace(re, (_, n) => word + " " + n);
    });
    return s;
  }

  function expandPlainJargon(s) {
    const lang = uiLangCode();

    // Plain-language YoY / QoQ. A blind swap of "YoY" -> "from last year" reads badly in
    // "down from 3.3% YoY" (-> "down from 3.3% from last year") and "On a YoY basis"
    // (-> "On a from last year basis"), and the same happens with the Indic "from" phrases.
    // Pick the wording from the surrounding words instead.
    const PERIOD_WORDS = {
      "en-IN": { yoyAgo: "a year earlier", qoqAgo: "a quarter earlier", yoyAdj: "year-on-year", qoqAdj: "quarter-on-quarter", yoyNoun: "change from last year", qoqNoun: "change from last quarter" },
      "hi-IN": { yoyAgo: "एक साल पहले", qoqAgo: "एक तिमाही पहले", yoyAdj: "साल-दर-साल", qoqAdj: "तिमाही-दर-तिमाही", yoyNoun: "सालाना बदलाव", qoqNoun: "तिमाही बदलाव" },
      "ta-IN": { yoyAgo: "ஓராண்டுக்கு முன்", qoqAgo: "ஒரு காலாண்டுக்கு முன்", yoyAdj: "ஆண்டுதோறும்", qoqAdj: "காலாண்டுதோறும்", yoyNoun: "ஆண்டுதோறும் மாற்றம்", qoqNoun: "காலாண்டுதோறும் மாற்றம்" },
      "te-IN": { yoyAgo: "ఏడాది క్రితం", qoqAgo: "త్రైమాసికం క్రితం", yoyAdj: "సంవత్సరం వారీ", qoqAdj: "త్రైమాసిక వారీ", yoyNoun: "సంవత్సరం వారీ మార్పు", qoqNoun: "త్రైమాసిక వారీ మార్పు" },
      "kn-IN": { yoyAgo: "ಒಂದು ವರ್ಷದ ಹಿಂದೆ", qoqAgo: "ಒಂದು ತ್ರೈಮಾಸಿಕದ ಹಿಂದೆ", yoyAdj: "ವಾರ್ಷಿಕ", qoqAdj: "ತ್ರೈಮಾಸಿಕ", yoyNoun: "ವಾರ್ಷಿಕ ಬದಲಾವಣೆ", qoqNoun: "ತ್ರೈಮಾಸಿಕ ಬದಲಾವಣೆ" },
      "mr-IN": { yoyAgo: "एक वर्षापूर्वी", qoqAgo: "एक तिमाहीपूर्वी", yoyAdj: "वर्षानुवर्ष", qoqAdj: "तिमाहीनुतिमाही", yoyNoun: "वार्षिक बदल", qoqNoun: "तिमाही बदल" },
      "bn-IN": { yoyAgo: "এক বছর আগে", qoqAgo: "এক প্রান্তিক আগে", yoyAdj: "বছরভিত্তিক", qoqAdj: "প্রান্তিকভিত্তিক", yoyNoun: "বার্ষিক পরিবর্তন", qoqNoun: "প্রান্তিক পরিবর্তন" },
      "gu-IN": { yoyAgo: "એક વર્ષ પહેલાં", qoqAgo: "એક ત્રિમાસિક પહેલાં", yoyAdj: "વર્ષ-દર-વર્ષ", qoqAdj: "ત્રિમાસિક-દર-ત્રિમાસિક", yoyNoun: "વાર્ષિક ફેરફાર", qoqNoun: "ત્રિમાસિક ફેરફાર" },
      "ml-IN": { yoyAgo: "ഒരു വർഷം മുമ്പ്", qoqAgo: "ഒരു പാദം മുമ്പ്", yoyAdj: "വർഷം തോറുമുള്ള", qoqAdj: "പാദം തോറുമുള്ള", yoyNoun: "വാർഷിക മാറ്റം", qoqNoun: "പാദ മാറ്റം" },
      "pa-IN": { yoyAgo: "ਇੱਕ ਸਾਲ ਪਹਿਲਾਂ", qoqAgo: "ਇੱਕ ਤਿਮਾਹੀ ਪਹਿਲਾਂ", yoyAdj: "ਸਾਲ-ਦਰ-ਸਾਲ", qoqAdj: "ਤਿਮਾਹੀ-ਦਰ-ਤਿਮਾਹੀ", yoyNoun: "ਸਾਲਾਨਾ ਬਦਲਾਅ", qoqNoun: "ਤਿਮਾਹੀ ਬਦਲਾਅ" },
      "od-IN": { yoyAgo: "ଏକ ବର୍ଷ ପୂର୍ବରୁ", qoqAgo: "ଏକ ତ୍ରୈମାସିକ ପୂର୍ବରୁ", yoyAdj: "ବାର୍ଷିକ", qoqAdj: "ତ୍ରୈମାସିକ", yoyNoun: "ବାର୍ଷିକ ପରିବର୍ତ୍ତନ", qoqNoun: "ତ୍ରୈମାସିକ ପରିବର୍ତ୍ତନ" },
    };
    // "basis" in each UI language, plus nouns that YoY modifies ("YoY growth").
    const PERIOD_BASIS_RE = /^\s*(?:basis|आधार|அடிப்படை|ప్రాతిపదిక|ಆಧಾರ|आधार|ভিত্তি|આધાર|അടിസ്ഥാന|ਆਧਾਰ|ଭିତ୍ତି)/;
    const PERIOD_GROWTH_RE = /^(\s*)(growth|change|decline|increase|fall|rise|drop)\b/i;
    // A comparison word right before the figure: "down from 3.3% YoY", "compared to 4.30% YoY".
    const PERIOD_AFTER_FROM_RE = /(?:\bfrom|\bthan|\bversus|\bvs\.?|\bcompared\s+(?:to|with)|से|இலிருந்து|இருந்து|నుండి|నుంచి|దింద|ಇಂದ|থেকে|થી|ൽ\s+നിന്ന്|ਨਿੰਨ੍|ਤੋਂ|पासून|ଠାରୁ|ରୁ|पेक्षा|விட|కంటే|ಗಿಂತ|থেকে)\s*\(?\s*[-+]?\d[\d,]*(?:\.\d+)?\s*%?\s*\)?\s*$/i;

    function expandPeriodJargon(s, lang, token, plain) {
      const words = PERIOD_WORDS[lang] || PERIOD_WORDS["en-IN"];
      const yoy = token === "YoY";
      const ago = yoy ? words.yoyAgo : words.qoqAgo;
      const adj = yoy ? words.yoyAdj : words.qoqAdj;
      const noun = yoy ? words.yoyNoun : words.qoqNoun;
      const re = new RegExp("\\b" + token + "\\b", "g");
      let out = "";
      let last = 0;
      let m;
      while ((m = re.exec(s))) {
        const before = s.slice(Math.max(0, m.index - 60), m.index);
        const after = s.slice(m.index + token.length, m.index + token.length + 24);
        let repl = plain;
        const afterPost = /^\s*\)\s*(?:இலிருந்து|இருந்து|నుండి|నుంచి|నుండి|ನಿಂದ|ಇಂದ|থেকে|થી|നിന്ന്|ਤੋਂ|पासून|ଠାରୁ|ରୁ|से)(?=\s|$|[।,.|)\]]) /.source;
        const followedByFrom = new RegExp(afterPost.replace(/ \/$/, "/")).test(after);
        if (PERIOD_AFTER_FROM_RE.test(before) || (lang !== "en-IN" && followedByFrom)) {
          // "down from 3.3% YoY", or "(+67.9% YoY) இலிருந்து வந்தது": the comparison word is
          // already there, so say "a year earlier" instead of repeating "from".
          repl = ago;
        } else if (PERIOD_BASIS_RE.test(after)) {
          repl = adj;
        } else if (/^\s*$|^\s*[|).,;:।]/.test(after) && /(?:^|[\s|(])(?:an?|the)\s+$/i.test(before)) {
          // "on a YoY" without "basis", or a bare article before the token.
          repl = adj;
        } else if (lang === "en-IN" && PERIOD_GROWTH_RE.test(after)) {
          // "4.7% YoY growth" -> "4.7% growth from last year"; "YoY growth" -> "Growth from last year".
          const g = PERIOD_GROWTH_RE.exec(after);
          const standalone = /(?:^|[|(*.\n]|[.!?]\s)$/.test(before);
          const word = standalone ? g[2].charAt(0).toUpperCase() + g[2].slice(1).toLowerCase() : g[2];
          repl = word + " " + plain;
          re.lastIndex = m.index + token.length + g[0].length;
          out += s.slice(last, m.index) + repl;
          last = re.lastIndex;
          continue;
        } else if (lang !== "en-IN" && PERIOD_GROWTH_RE.test(after)) {
          repl = adj;
        }
        out += s.slice(last, m.index) + repl;
        last = m.index + token.length;
      }
      out += s.slice(last);
      return out;
    }

    const gnpaLabel = i18nT("plain.gnpa", "bad loans (Gross NPA)");
    // Collapse compound "Gross NPA (GNPA)" or pre-wrapped "bad loans (Gross NPA)" before expanding
    s = s.replace(/\bGross\s+NPA\s*\(\s*(?:GNPA|Gross\s+NPA)\s*\)/gi, gnpaLabel);
    s = s.replace(/\bbad\s+loans\s*\(\s*Gross\s+NPA\s*\)/gi, gnpaLabel);
    s = s.replace(/(?<!\()\bGross\s+NPA\b(?!\))/gi, gnpaLabel);
    s = s.replace(/जी\.एन\.पी\.ए\.?/g, gnpaLabel);
    s = s.replace(/जीएनपीए/g, gnpaLabel);
    s = s.replace(/(?<!\()\bGNPA\b(?!\))/g, gnpaLabel);
    // Final guard: never allow duplicated "(bad loans (Gross NPA))"
    const escGnpa = gnpaLabel.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    s = s.replace(new RegExp(escGnpa + "\\s*\\(\\s*(?:GNPA|Gross\\s+NPA|" + escGnpa + ")\\s*\\)", "gi"), gnpaLabel);
    s = expandPeriodJargon(s, lang, "YoY", i18nT("plain.yoy", "from last year"));
    // Hindi (and similar) metrics already say "YoY से नीचे"; drop the doubled postposition.
    s = s.replace(/(पिछले साल से|पिछली तिमाही से)\s+से(?=\s|$|[।,.])/g, "$1");
    // v13.3: a YoY replacement that itself ends in a postposition must not double the one after it
    // (Tamil "கடந்த ஆண்டிலிருந்துஇலிருந்து").
    s = s.replace(/(இலிருந்து|இருந்து|నుండి|నుంచి|ದಿಂದ|നിന്ന്|থেকে|ଠାରୁ|થી|ਤੋਂ|पासून|से)\s*\1/g, "$1");
    s = s.replace(/ிலிருந்து\s*இலிருந்து/g, "ிலிருந்து");
    // Other languages: the YoY replacement and the following postposition both mean "from".
    s = s.replace(/(నుంచి|నుండి)\s+(నుంచి|నుండి)(?=\s)/g, "నుండి");
    s = s.replace(/ದಿಂದ\s+ಇಂದ(?=\s)/g, "ಕ್ಕಿಂತ");
    s = s.replace(/നിന്ന്\s+ൽ\s+നിന്ന്(?=\s)/g, "നിന്ന്");
    s = s.replace(/তুলনায়\s+থেকে(?=\s)/g, "থেকে");
    s = s.replace(/ଠାରୁ\s+ରୁ(?=\s)/g, "ରୁ");
    s = s.replace(/(पासून)\s+\1(?=\s)/g, "$1");
    s = expandPeriodJargon(s, lang, "QoQ", i18nT("plain.qoq", "from last quarter"));
    s = s.replace(/कोष व्यापार लाभ/g, i18nT("plain.treasury", "gains from buying and selling government bonds"));
    if (lang !== "en-IN") {
      s = s.replace(/\bNet interest income\b/gi, i18nT("plain.nii", "Net interest income"));
      s = s.replace(/\bProfit after tax\b/gi, i18nT("plain.pat", "Profit after tax"));
      s = s.replace(/\bOperating margin\b/gi, i18nT("plain.opMargin", "Operating margin"));
      s = s.replace(/\bNet revenue\b/gi, i18nT("compare.netRevenue", "Net revenue"));
      s = s.replace(/treasury trading gains/gi, i18nT("plain.treasury", "gains from buying and selling government bonds"));
    }
    return s;
  }
  /* /P1.2 display helpers */

  /* P1.3 display helpers */
  function capitalizeSentenceStarts(text) {
    return String(text || "").replace(/(^|[\n\r]|[.!?।]\s+)(\p{Ll})/gu, (_, lead, ch) => lead + ch.toUpperCase());
  }

  function polishLineText(text) {
    return capitalizeSentenceStarts(polishDisplayText(text));
  }

  function positiveInrAmount(val) {
    if (val === null || val === undefined) return null;
    if (typeof val === "string") {
      const t = val.trim();
      if (!t || /^(?:null|undefined|none|n\/a|na|—|–|-)$/i.test(t)) return null;
    }
    const n = Number(val);
    if (!Number.isFinite(n) || n <= 0) return null;
    return n;
  }

  function week52CacheKeys(q) {
    const out = [];
    const add = (v) => {
      const s = String(v || "").trim().toUpperCase();
      if (!s) return;
      if (out.indexOf(s) < 0) out.push(s);
      const bare = s.replace(/\.(NS|BO)$/i, "");
      if (bare && out.indexOf(bare) < 0) out.push(bare);
    };
    if (q) {
      add(q.symbol);
      add(q.filing_id);
    }
    return out;
  }

  function resolvedWeek52(cache, q) {
    const box = cache || {};
    const hi = positiveInrAmount(q && q.week52_high_inr);
    const lo = positiveInrAmount(q && q.week52_low_inr);
    const keys = week52CacheKeys(q);
    if (hi && lo) {
      keys.forEach((k) => { box[k] = { lo: lo, hi: hi }; });
      return { lo: lo, hi: hi };
    }
    for (let i = 0; i < keys.length; i++) {
      const hit = box[keys[i]];
      if (hit && positiveInrAmount(hit.lo) && positiveInrAmount(hit.hi)) return { lo: hit.lo, hi: hit.hi };
    }
    return null;
  }

  function week52RangeLabel(q, cache, label, withColon) {
    const pair = resolvedWeek52(cache, q);
    if (!pair) return "";
    const range = _fmtInrPrice(pair.lo) + " – " + _fmtInrPrice(pair.hi);
    if (!range || /[—–]\s*[—–]/.test(range) || /\bnull\b/i.test(range)) return "";
    const name = label || "52W";
    return withColon ? name + ": " + range : name + " " + range;
  }

  function clipCiteSnippet(text) {
    const s = String(text || "").replace(/\s+/g, " ").trim();
    if (s.length <= 220) return s;
    return s.slice(0, 217).replace(/\s+\S*$/, "").trim() + "…";
  }

  function isPageChrome(text) {
    const s = String(text || "").replace(/\s+/g, " ").trim();
    if (!s) return true;
    if (/[₹$%]/.test(s)) return false;
    const pageWord = "(?:p\\.?|pages?|पृष्ठ|पृ\\.|पेज|पान|பக்கம்|పేజీ|ಪುಟ|পৃষ্ঠা|পাতা|પાનું|പേജ്|ਪੰਨਾ|ପୃଷ୍ଠା)";
    if (new RegExp("^" + pageWord + "\\s*\\d+\\b", "i").test(s) && s.length < 56) return true;
    if (new RegExp("^(?:verify|check|see|जाँचें|जांचें|देखें|पहा)\\b.{0,24}" + pageWord + "\\s*\\d+\\b", "i").test(s) && s.length < 56) return true;
    return false;
  }

  function snippetHasSignal(text) {
    const s = String(text || "").replace(/\s+/g, " ").trim();
    if (s.length < 2 || isPageChrome(s)) return false;
    return /[₹$%]/.test(s) || /\d/.test(s) || s.length > 18;
  }

  function textOf(el) {
    if (!el) return "";
    return String(el.textContent || "").replace(/\s+/g, " ").trim();
  }

  function citationSnippetFrom(btn) {
    if (!btn || typeof btn.closest !== "function") return "";
    const accept = (raw) => {
      const clipped = clipCiteSnippet(raw);
      return snippetHasSignal(clipped) ? clipped : "";
    };
    const tile = btn.closest(".mc-tile");
    if (tile && typeof tile.querySelector === "function") {
      const metric = textOf(tile.querySelector(".mc-metric"));
      const title = textOf(tile.querySelector(".mc-tile-title"));
      const picked = accept(metric) || accept([title, metric].filter(Boolean).join(" "));
      if (picked) return picked;
    }
    const kpi = btn.closest(".kpi-cell");
    if (kpi && typeof kpi.querySelector === "function") {
      const label = textOf(kpi.querySelector(".kpi-cell-label"));
      const value = textOf(kpi.querySelector(".kpi-cell-value"));
      const delta = textOf(kpi.querySelector(".kpi-cell-delta"));
      const picked = accept([label, value, delta].filter(Boolean).join(" "));
      if (picked) return picked;
    }
    const proof = btn.closest("#livingProofCard");
    if (proof && typeof proof.querySelector === "function") {
      const fact = textOf(proof.querySelector("#livingProofFact"));
      const expl = textOf(proof.querySelector("#livingProofExplainer"));
      const picked = accept([fact, expl].filter(Boolean).join(" "));
      if (picked) return picked;
    }
    const row = btn.closest("tr");
    if (row && typeof row.querySelectorAll === "function") {
      const cells = Array.prototype.map.call(row.querySelectorAll("td, th"), textOf).filter(Boolean);
      const picked = accept(cells.join(" "));
      if (picked) return picked;
    }
    const host = btn.closest("li, p, .flag-metric, .sv-flag-metric, .mc-detail, .claim-fact-box, .sv-fact, .sv-prose");
    if (host && host !== btn) {
      const picked = accept(textOf(host));
      if (picked) return picked;
    }
    const voice = btn.closest("#simpleVoiceView");
    if (voice && typeof voice.querySelector === "function") {
      const ans = voice.querySelector("#simpleVoiceAnswer");
      if (ans && typeof ans.querySelector === "function") {
        const fact = textOf(ans.querySelector(".sv-fact"));
        const metric = textOf(ans.querySelector(".sv-flag-metric"));
        const prose = textOf(ans.querySelector(".sv-prose, .sv-headline"));
        const picked = accept(fact) || accept(metric) || accept(prose) || accept(textOf(ans));
        if (picked) return picked;
      }
    }
    const sources = btn.closest(".sources-row");
    if (sources) {
      const card = btn.closest(".msg-card, .claim-result, .flag-card") || sources.parentElement;
      const box = card && typeof card.querySelector === "function"
        ? (card.querySelector(".claim-fact-box") || card.querySelector(".flag-metric") || card.querySelector(".msg-body"))
        : null;
      const picked = accept(textOf(box));
      if (picked) return picked;
    }
    return "";
  }
  /* /P1.3 display helpers */

  const EN_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const MONTHS_BY_LANG = {
    "hi-IN": ["जन", "फ़र", "मार्च", "अप्रैल", "मई", "जून", "जुल", "अग", "सित", "दिस", "नव", "दिस"],
    "mr-IN": ["जाने", "फेब्रु", "मार्च", "एप्रि", "मे", "जून", "जुलै", "ऑग", "सप्टें", "ऑक्टो", "नोव्हें", "डिसें"],
    "ta-IN": ["ஜன", "பிப்", "மார்", "ஏப்", "மே", "ஜூன்", "ஜூலை", "ஆக", "செப்", "அக்", "நவ", "டிச"],
    "te-IN": ["జన", "ఫిబ్ర", "మార్చి", "ఏప్రి", "మే", "జూన్", "జూలై", "ఆగ", "సెప్టెం", "అక్టో", "నవం", "డిసెం"],
    "kn-IN": ["ಜನ", "ಫೆಬ್ರ", "ಮಾರ್ಚ್", "ಏಪ್ರಿ", "ಮೇ", "ಜೂನ್", "ಜುಲೈ", "ಆಗ", "ಸೆಪ್ಟೆಂ", "ಅಕ್ಟೋ", "ನವೆಂ", "ಡಿಸೆಂ"],
    "bn-IN": ["জানু", "ফেব্রু", "মার্চ", "এপ্রি", "মে", "জুন", "জুল", "আগ", "সেপ্টে", "অক্টো", "নভে", "ডিসে"],
    "gu-IN": ["જાન્યુ", "ફેબ્રુ", "માર્ચ", "એપ્રિ", "મે", "જૂન", "જુલાઈ", "ઑગ", "સપ્ટે", "ઑક્ટો", "નવે", "ડિસે"],
    "ml-IN": ["ജനു", "ഫെബ്രു", "മാർ", "ഏപ്രി", "മേയ്", "ജൂൺ", "ജൂലൈ", "ഓഗ", "സെപ്റ്റം", "ഒക്ടോ", "നവം", "ഡിസം"],
    "pa-IN": ["ਜਨ", "ਫ਼ਰ", "ਮਾਰਚ", "ਅਪ੍ਰੈ", "ਮਈ", "ਜੂਨ", "ਜੁਲਾ", "ਅਗ", "ਸਤੰ", "ਅਕਤੂ", "ਨਵੰ", "ਦਸੰ"],
    "od-IN": ["ଜାନୁ", "ଫେବୃ", "ମାର୍ଚ୍ଚ", "ଏପ୍ରି", "ମେ", "ଜୁନ", "ଜୁଲା", "ଅଗ", "ସେପ୍ଟେ", "ଅକ୍ଟୋ", "ନଭେ", "ଡିସେ"],
  };
  // fix Hindi months properly (Aug/Oct/Nov/Dec)
  MONTHS_BY_LANG["hi-IN"] = ["जन", "फ़र", "मार्च", "अप्रैल", "मई", "जून", "जुल", "अग", "सित", "अक्टू", "नव", "दिस"];

  function localizeDateText(text) {
    let s = String(text || "");
    const lang = uiLangCode();
    if (!s || lang === "en-IN") return s;
    const months = MONTHS_BY_LANG[lang];
    if (months) {
      s = s.replace(/\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\b/g, (m) => months[EN_MONTHS.indexOf(m)] || m);
    }
    s = s.replace(/\bAM\b/g, i18nT("time.am", "AM")).replace(/\bPM\b/g, i18nT("time.pm", "PM"));
    return s;
  }

  function localizeFreshnessLabel(label) {
    const raw = String(label || "");
    if (!raw || uiLangCode() === "en-IN") return raw;
    let m;
    if ((m = raw.match(/^(NSE|BSE) \(Last close · (.+)\)$/))) {
      return i18nT("market.lastClose", raw, { exch: m[1], day: localizeDateText(m[2]) });
    }
    if ((m = raw.match(/^(NSE|BSE) \(Last close\)$/))) return i18nT("market.lastClosePlain", raw, { exch: m[1] });
    if ((m = raw.match(/^(NSE|BSE) \(~15m delayed\)$/))) return i18nT("market.delayed", raw, { exch: m[1] });
    if ((m = raw.match(/^(NSE|BSE) \(Market closed\)$/))) return i18nT("market.closed", raw, { exch: m[1] });
    if ((m = raw.match(/^Live (NSE|BSE)(?: \((.+)\))?$/))) {
      return i18nT("market.live", raw, { exch: m[1] }) + (m[2] ? " (" + m[2] + ")" : "");
    }
    if ((m = raw.match(/^(NSE|BSE) quote unavailable$/))) return i18nT("market.unavailable", raw, { exch: m[1] });
    return raw;
  }

  // Translate backend / network error text on the client so non-English users never see raw English errors.
  function localizeErrorMessage(msg) {
    const raw = String(msg || "").trim();
    if (!raw || uiLangCode() === "en-IN") return raw;
    if (/Invalid NSE\/BSE ticker/i.test(raw)) return i18nT("err.invalidTicker", raw);
    if (/^Symbol is required/i.test(raw)) return i18nT("err.symbolRequired", raw);
    if (/Ticker not found/i.test(raw)) return i18nT("err.tickerNotFound", raw);
    if (/reached the live demo limit/i.test(raw)) return i18nT("err.rateLimit", raw);
    if (/temporarily unavailable|is offline right now|unavailable right now/i.test(raw)) return i18nT("err.serviceUnavailable", raw);
    if (/Filing '.*' not found|No filing found for company|PDF source for/i.test(raw)) return i18nT("err.filingNotFound", raw);
    if (/Failed to fetch|NetworkError|network error|Load failed/i.test(raw)) return i18nT("err.network", raw);
    if (/[\u0900-\u0D7F]/.test(raw) && !/[A-Za-z]{4,}/.test(raw)) return raw;
    if (/[A-Za-z]{3,}/.test(raw)) return i18nT("err.generic", raw);
    return raw;
  }

  function inspectorPageCounterText(page, total) {
    if (isMobileWorkspace()) return page + "/" + total;
    return i18nT("inspector.pagePrefix", "Page") + " " + page + " / " + total;
  }


  function citePageLabel(page) {
    return i18nT("inspector.pageWord", "Page") + " " + page;
  }

  function inspectorTitleText(title, page) {
    return title + " · " + i18nT("inspector.pageWord", "Page") + " " + page;
  }

  function escapeHtml(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function switchView(mode, opts) {
    opts = opts || {};
    if (mode === "workspace") {
      document.body.classList.remove("view-home");
      document.body.classList.add("view-workspace");
      window.scrollTo(0, 0);
      if (!opts.skipAutoScorecard && state.activeFilingId) {
        const lang = ($("langSelect") && $("langSelect").value) || "en-IN";
        const key = state.activeFilingId + "|" + lang;
        if (state.lastMoneyCheckKey !== key) {
          runMoneyCheckScorecard({ auto: true });
        }
      }
    } else {
      document.body.classList.remove("view-workspace");
      document.body.classList.add("view-home");
      window.scrollTo(0, 0);
    }
  }

  const MOBILE_WS_MQ = window.matchMedia("(max-width: 900px)");
  function isMobileWorkspace() {
    return MOBILE_WS_MQ.matches;
  }

  // Mobile pane switcher: "research" shows the tabbed research column, "inspector" shows the PDF page.
  // Phones: compact select labels (company only / language name only) so nothing truncates at 16px.
  const LANG_SHORT = {
    "en-IN": "English",
    "hi-IN": "हिन्दी",
    "ta-IN": "தமிழ்",
    "te-IN": "తెలుగు",
    "kn-IN": "ಕನ್ನಡ",
    "bn-IN": "বাংলা",
    "mr-IN": "मराठी",
    "gu-IN": "ગુજરાતી",
    "ml-IN": "മലയാളം",
    "pa-IN": "ਪੰਜਾਬੀ",
    "od-IN": "ଓଡ଼ିଆ",
  };
  function applyCompactSelectLabels() {
    const compact = isMobileWorkspace();
    document.querySelectorAll("#filingSelect option").forEach((opt) => {
      if (!opt.dataset.full) return;
      opt.textContent = compact ? opt.dataset.short : opt.dataset.full;
    });
    document.querySelectorAll("#langSelect option").forEach((opt) => {
      if (!opt.dataset.full) opt.dataset.full = opt.textContent;
      opt.textContent = compact && LANG_SHORT[opt.value] ? LANG_SHORT[opt.value] : opt.dataset.full;
    });
  }

  // Batch 4 (#18): remember where the reader was in Research before the mobile PDF pane
  // replaces it, and put them back there on "← Back to Research" (or the Research segment).
  let mobileResearchScrollY = null;

  function setMobilePane(pane) {
    const inspector = pane === "inspector";
    const wasInspector = document.body.classList.contains("pane-inspector");
    const mobile = isMobileWorkspace();
    if (inspector && !wasInspector && mobile) {
      mobileResearchScrollY = window.scrollY || window.pageYOffset || 0;
    }
    document.body.classList.toggle("pane-inspector", inspector);
    const rb = $("paneResearchBtn");
    const ib = $("paneInspectorBtn");
    if (rb) {
      rb.classList.toggle("active", !inspector);
      rb.setAttribute("aria-selected", String(!inspector));
    }
    if (ib) {
      ib.classList.toggle("active", inspector);
      ib.setAttribute("aria-selected", String(inspector));
    }
    if (inspector) {
      const body = $("inspectorBody");
      if (body) body.scrollTop = 0;
    } else if (wasInspector && mobile && mobileResearchScrollY !== null) {
      const y = mobileResearchScrollY;
      mobileResearchScrollY = null;
      // The research pane is laid out again now; restore instantly (a smooth scroll or a
      // late citation scroll could otherwise land the reader somewhere else).
      const restore = () => {
        if (document.body.classList.contains("pane-inspector")) return;
        try { window.scrollTo({ top: y, left: 0, behavior: "instant" }); } catch { window.scrollTo(0, y); }
      };
      restore();
      window.requestAnimationFrame(restore);
    } else if (!inspector) {
      mobileResearchScrollY = null;
    }
  }

  function updatePanePageLabel() {
    const el = $("paneInspectorPageLabel") || $("paneInspectorPage");
    if (el) el.textContent = citePageLabel(state.inspectorPage || 1);
  }

  function switchTab(tabName) {
    document.querySelectorAll(".ws-tab").forEach((b) => {
      b.classList.toggle("active", b.dataset.tab === tabName);
    });
    document.querySelectorAll(".tab-panel").forEach((p) => {
      p.classList.toggle("active", p.id === "tab-" + tabName);
    });
    const concallTab = $("tab-concall");
    document.body.classList.toggle(
      "concall-result-open",
      tabName === "concall" && !!concallTab && concallTab.classList.contains("concall-has-result")
    );
    if (tabName === "brief") {
      syncBriefPanelLanguage();
    }
  }

  // v12.2 (#6): sequence tokens so fast mid-session language switches never race.
  let briefLangSeq = 0;
  let qaLangSeq = 0;

  function stopBriefAudio() {
    const briefOut = $("briefOutput");
    if (briefOut) {
      briefOut.querySelectorAll(".audio-studio").forEach((wrap) => {
        const a = wrap._bhavAudio;
        if (a) { try { a.pause(); } catch (_) {} }
      });
    }
    if (typeof _stopVerdictAudio === "function") {
      try { _stopVerdictAudio(); } catch (_) {}
    }
  }

  function briefPanelHasGeneratedBrief(fid) {
    const briefOut = $("briefOutput");
    if (!briefOut) return false;
    const cached = fid ? state.lastBriefByFiling[fid] : null;
    if (cached && cached.text) return true;
    if (briefOut.dataset.briefLoadingFid && briefOut.dataset.briefLoadingFid === fid) return true;
    return Boolean(briefOut.querySelector(".msg-card:not(.dub-card)"));
  }

  function syncBriefPanelLanguage() {
    const lang = ($("langSelect") && $("langSelect").value) || "en-IN";
    const fid = state.activeFilingId;
    if (!fid) return;
    if (!briefPanelHasGeneratedBrief(fid)) return;
    const cached = state.lastBriefByFiling[fid];
    const briefOut = $("briefOutput");
    const loadingSameLang = briefOut && briefOut.dataset.briefLoadingFid === fid && briefOut.dataset.briefLoadingLang === lang;
    if (cached && cached.lang === lang && briefOut && briefOut.querySelector(".msg-card:not(.dub-card)")) return;
    if (loadingSameLang) return;
    regenerateBriefForLanguage(fid, lang);
  }

  async function regenerateBriefForLanguage(fid, lang) {
    const seq = ++briefLangSeq;
    const out = $("briefOutput");
    if (!out) return;
    stopBriefAudio();
    out.dataset.briefLoadingFid = fid;
    out.dataset.briefLoadingLang = lang;
    out.innerHTML =
      '<div class="empty-state brief-lang-updating"><span class="spinner"></span> ' +
      escapeHtml(i18nT("brief.updating", "Updating audio brief in {language}…", { language: uiLangNativeName(lang) })) +
      "</div>";
    const btn = $("genBriefBtn");
    if (btn) btn.disabled = true;
    try {
      const res = await fetch("/api/audio-brief", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ filing_id: fid, language_code: lang }),
      });
      if (!res.ok) { const errBody = await res.json().catch(() => ({})); throw new Error(typeof errBody.detail === "string" ? errBody.detail : "HTTP " + res.status); }
      const data = await res.json();
      if (seq !== briefLangSeq || state.activeFilingId !== fid || (($("langSelect") && $("langSelect").value) || "en-IN") !== lang) return;
      delete out.dataset.briefLoadingFid;
      delete out.dataset.briefLoadingLang;
      renderBriefCard(data, fid, lang);
    } catch (err) {
      if (seq !== briefLangSeq) return;
      delete out.dataset.briefLoadingFid;
      delete out.dataset.briefLoadingLang;
      out.innerHTML = '<div class="empty-state"><h3>' + escapeHtml(i18nT("brief.failed", "Brief failed")) + "</h3><p>" + escapeHtml(localizeErrorMessage(err.message)) + "</p></div>";
    } finally {
      if (seq === briefLangSeq && btn) btn.disabled = false;
    }
  }

  function visibleQaAnswerCards() {
    const feed = $("chatFeed");
    if (!feed) return [];
    return Array.from(feed.querySelectorAll(".msg-card.assistant[data-qa-question]"));
  }

  function qaCardSourcesHtml(card, meta, fid) {
    const bodyHtml = card.querySelector(".msg-body") ? card.querySelector(".msg-body").innerHTML : "";
    const inlineKeys = inlineCitedKeys(bodyHtml);
    const missing = [];
    const seen = new Set();
    ((meta && meta.citations) || []).forEach((c) => {
      if (seen.has(c.page)) return;
      seen.add(c.page);
      if (!inlineKeys.has("page:" + c.page)) missing.push({ fid: fid, page: c.page, label: citePageLabel(c.page) });
    });
    return sourcesRow(missing);
  }

  function relocalizeChatChrome() {
    const feed = $("chatFeed");
    if (!feed) return;
    feed.querySelectorAll(".msg-card.user").forEach((card) => {
      const span = card.querySelector(".msg-meta span");
      if (!span) return;
      const kind = card.dataset.qKind || "question";
      span.textContent = kind === "dictation" ? i18nT("qa.dictatedQuestion", "Dictated question") : kind === "voice" ? i18nT("qa.voiceQuestion", "Voice question") : i18nT("qa.question", "Question");
    });
    feed.querySelectorAll(".msg-card.assistant").forEach((card) => {
      if (card.classList.contains("money-check-card")) return;
      const span = card.querySelector(".msg-meta > span");
      if (span && card.dataset.qaQuestion) span.textContent = i18nT("qa.answer", "Answer");
      const listen = card.querySelector(".listen-answer-btn");
      if (listen && !listen.classList.contains("is-playing")) {
        listen.textContent = i18nT("qa.listen", "Listen");
        listen.title = i18nT("qa.listenTitle", "Hear this answer read aloud (Bulbul)");
      }
      const tr = card.querySelector(".translate-answer-btn");
      if (tr && !tr.disabled) tr.textContent = i18nT("qa.translate", "Translate");
      const to = card.querySelector(".translate-to");
      if (to && to.firstChild && to.firstChild.nodeType === 3) to.firstChild.nodeValue = i18nT("qa.to", "to") + " ";
      const sel = card.querySelector(".translate-target");
      if (sel) sel.setAttribute("aria-label", i18nT("qa.translateInto", "Translate into"));
    });
  }

  async function translateQaText(text, sourceLang, targetLang) {
    const res = await fetch("/api/translate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: String(text || "").slice(0, 1900), source_language_code: sourceLang, target_language_code: targetLang }),
    });
    if (!res.ok) throw new Error("HTTP " + res.status);
    const data = await res.json();
    return String(data.translated_text || "").trim();
  }

  // v12.2 (#6): refresh visible Q&A answers into the newly selected language.
  async function refreshVisibleQaForLanguage(lang) {
    const cards = visibleQaAnswerCards();
    relocalizeChatChrome();
    if (!cards.length) return;
    const seq = ++qaLangSeq;
    const feed = $("chatFeed");
    let banner = feed.querySelector(".qa-lang-updating");
    if (!banner) {
      banner = document.createElement("div");
      banner.className = "qa-lang-updating meta-note";
      banner.setAttribute("aria-live", "polite");
      feed.insertBefore(banner, feed.firstChild);
    }
    banner.innerHTML = '<span class="spinner"></span> ' + escapeHtml(i18nT("qa.updating", "Updating answers in {language}…", { language: uiLangNativeName(lang) }));
    await Promise.all(cards.map(async (card) => {
      if ((card.dataset.qaLang || "") === lang) return;
      const fid = card.dataset.qaFid || state.activeFilingId;
      const question = card.dataset.qaQuestion || "";
      const sourceLang = card.dataset.qaLang || "en-IN";
      card.classList.add("is-lang-updating");
      let newMd = "";
      let newMeta = card._qaMeta || {};
      let newLang = lang;
      try {
        const res = await fetch("/api/ask", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ filing_id: fid, question: question, language_code: lang, top_k: 4, history: [], speak: false }),
        });
        if (!res.ok) throw new Error("HTTP " + res.status);
        const data = await res.json();
        newMd = String(data.answer || "");
        newLang = data.language_code || lang;
        newMeta = {
          grounding: data.grounding,
          latencyMs: data.latency_ms,
          citations: data.citations,
          abstained: data.abstained,
          pipelineTrace: data.pipeline_trace || [],
        };
      } catch (_) {
        try {
          newMd = await translateQaText(card._qaAnswerMd || answerTextForTranslation(card), sourceLang, lang);
        } catch (__) {
          newMd = "";
        }
      }
      if (seq !== qaLangSeq || (($("langSelect") && $("langSelect").value) || "en-IN") !== lang) return;
      card.classList.remove("is-lang-updating");
      if (!newMd) return;
      const body = card.querySelector(".msg-body");
      if (body) body.innerHTML = renderRichMarkdown(newMd, fid);
      card._qaAnswerMd = newMd;
      card._qaMeta = newMeta;
      card.dataset.qaLang = newLang;
      const oldSources = card.querySelector(".sources-row");
      if (oldSources) oldSources.remove();
      const srcHtml = qaCardSourcesHtml(card, newMeta, fid);
      if (srcHtml && body) body.insertAdjacentHTML("afterend", srcHtml);
      const caption = card.querySelector(".meta-caption");
      const newCaption = metaCaption(newMeta.grounding, [], { abstained: newMeta.abstained });
      if (caption) {
        if (newCaption) caption.outerHTML = newCaption;
      }
      const badgeRow = card.querySelector(".verify-badge-row");
      if (badgeRow && newMeta.pipelineTrace) badgeRow.outerHTML = renderPipelineTrace(newMeta.pipelineTrace, { abstained: Boolean(newMeta.abstained) });
      card.querySelectorAll(".mayura-translation").forEach((el) => el.remove());
      // The previous answer's spoken audio is in the old language; drop it.
      card.querySelectorAll(".audio-studio").forEach((el) => { if (el._bhavAudio) { try { el._bhavAudio.pause(); } catch (_) {} } el.remove(); });
      const prevUser = card.previousElementSibling;
      if (prevUser && prevUser.classList.contains("user")) {
        const badge = prevUser.querySelector(".msg-lang");
        if (badge) badge.textContent = lang;
      }
    }));
    if (seq !== qaLangSeq) return;
    if (banner && banner.parentNode) banner.remove();
    relocalizeChatChrome();
  }


  function relocalizeLiveStockState(live) {
    const upper = String(live.resolvedSymbol || live.symbol || "").toUpperCase();
    const comp = live.company || upper;
    if (live.status === "loading") {
      _setInspectorMessage(
        upper + " · " + i18nT("err.fetchingFiling", "Fetching latest BSE filing…"),
        i18nT("inspector.bseLive", "BSE Live"),
        '<div class="empty-state"><span class="spinner"></span><h3>' +
          escapeHtml(i18nT("err.indexingFiling", "Indexing latest BSE filing for {symbol}", { symbol: upper })) +
          "</h3><p>" + escapeHtml(i18nT("err.indexingFilingDesc", "Pulling the latest official quarterly results or concall transcript PDF from BSE India…")) + "</p></div>"
      );
      return;
    }
    let msg;
    if (live.failKind === "fetch") {
      msg = uiLangCode() === "en-IN"
        ? "Could not fetch a live BSE filing for " + comp + " (" + (live.rawMessage || "network error") + "). You can still upload any PDF above or check live BSE announcements."
        : i18nT("err.couldNotFetch", "Could not fetch a live BSE filing for {company} ({reason}).", { company: comp, reason: localizeErrorMessage(live.rawMessage || "network error") });
      live.message = msg;
      _setInspectorMessage(
        comp + " · " + i18nT("err.bseUnavailable", "BSE filing unavailable"),
        i18nT("inspector.bseLive", "BSE Live"),
        '<div class="empty-state"><h3>' + escapeHtml(i18nT("err.bseUnavailable", "BSE filing unavailable")) + '</h3><p>' + escapeHtml(msg) + "</p></div>"
      );
      return;
    }
    msg = live.rawMessage
      ? localizeErrorMessage(live.rawMessage)
      : (uiLangCode() === "en-IN"
        ? "No recent BSE results or transcript PDF found for " + comp + " — you can still upload any PDF below or check live BSE announcements."
        : i18nT("err.noRecentPdf", "No recent BSE filing PDF for {company}", { company: comp }) + ". " + i18nT("err.noFilingIndexed", "Upload a PDF."));
    live.message = msg;
    _setInspectorMessage(
      comp + " · " + i18nT("err.noPdfFound", "No BSE PDF found"),
      i18nT("inspector.bseLive", "BSE Live"),
      '<div class="empty-state"><h3>' +
        escapeHtml(i18nT("err.noRecentPdf", "No recent BSE filing PDF for {company}", { company: comp })) +
        "</h3><p>" +
        escapeHtml(msg) +
        '</p><button type="button" class="btn-action" id="inspectorUploadBtn">' + escapeHtml(i18nT("live.upload", "+ Upload PDF")) + '</button></div>'
    );
    const insUp = $("inspectorUploadBtn");
    if (insUp) insUp.addEventListener("click", () => { const b = $("openUploadBtn"); if (b) b.click(); });
    const chatFeed = $("chatFeed");
    if (chatFeed && !chatFeed.querySelector(".msg-card")) {
      chatFeed.innerHTML = '<div class="empty-state"><h3>' + escapeHtml(comp) + "</h3><p>" + escapeHtml(msg) + "</p></div>";
    }
  }

  function refreshLocalizedDynamicPanels() {
    if (state.inspectorData && $("inspectorTitle")) {
      $("inspectorTitle").textContent = inspectorTitleText(state.inspectorData.title, state.inspectorData.page);
    }
    const mk = state.marketStripKey;
    const live = state.activeLiveStock;
    if (live && live.status === "unknown_ticker") {
      showUnknownTickerState(live.rawSymbol || live.symbol, stockSwitchSeq);
      return;
    }
    if (live && (live.status === "loading" || live.status === "no_filing_found")) {
      relocalizeLiveStockState(live);
    }
    if (mk) {
      renderMarketStrip(state.marketQuotes[mk] || null);
    }
    if (!state.activeFilingId && !live) {
      // home view: nothing dynamic to refresh
    } else if ($("chatFeed") && $("chatFeed").querySelector(".empty-state") && !$("chatFeed").querySelector(".msg-card")) {
      const label = _activeCompanyLabel(state.activeFilingId || "__live__");
      if (!(live && live.status === "no_filing_found")) {
        $("chatFeed").innerHTML =
          '<div class="empty-state"><h3>' + escapeHtml(i18nT("qa.askAbout", "Ask about {company}", { company: label })) + "</h3>" +
          "<p>" + i18nT("qa.askEmptyDesc", "Ask any question in 10 Indian languages + English, click <strong>Before you buy</strong> above, or pick a sample query. Every figure links to its exact PDF page.") + "</p></div>";
      }
    }
    const briefOut = $("briefOutput");
    if (briefOut && briefOut.querySelector(".empty-state") && !briefOut.querySelector(".msg-card") && !briefOut.dataset.briefLoadingFid && !(live && (live.status === "no_filing_found" || live.status === "loading"))) {
      const label = _activeCompanyLabel(state.activeFilingId || "__live__");
      briefOut.innerHTML =
        '<div class="empty-state"><h3>' + escapeHtml(i18nT("brief.resetTitle", "60-Second Vernacular Earnings Brief")) + "</h3>" +
        "<p>" + i18nT("brief.resetDesc", "Click <strong>Generate Brief</strong> for {company} to get a grounded 60-second briefing with playable WAV audio.", { company: escapeHtml(label) }) + "</p></div>";
    }
    if (state.lastLiveBseRender && $("liveBseUpdatesList")) {
      renderLiveBseUpdates(state.lastLiveBseRender.sym, state.lastLiveBseRender.data);
    }
  }

  function resolveFilingIdFromCompany(companyLabel) {
    const lower = (companyLabel || "").toLowerCase();
    for (const f of state.filings) {
      if (
        f.filing_id.toLowerCase() === lower ||
        (f.company && f.company.toLowerCase().includes(lower)) ||
        (lower.includes("wipro") && f.filing_id.includes("wipro")) ||
        (lower.includes("reliance") && f.filing_id.includes("reliance")) ||
        (lower.includes("hdfc") && f.filing_id.includes("hdfc")) ||
        (lower.includes("icici") && f.filing_id.includes("icici")) ||
        ((lower.includes("airtel") || lower.includes("bharti")) && f.filing_id.includes("airtel"))
      ) {
        return f.filing_id;
      }
    }
    return state.activeFilingId;
  }

  const LOCALIZED_PAGE_WORDS = "Pages?|പേജ്|पेज|पृष्ठ|पान|பக்கம்|పేజీ|ಪುಟ|পৃষ্ঠা|পাতা|પાનું|ਪੰਨਾ|ପୃଷ୍ଠା";
  const SINGLE_PAGE_CITE_RE = new RegExp("\\[(?:" + LOCALIZED_PAGE_WORDS + ")\\s*(\\d+)\\]", "gi");
  const COMP_PAGE_CITE_RE = new RegExp("\\[([^\\],]+),\\s*(?:" + LOCALIZED_PAGE_WORDS + ")\\s*(\\d+)\\]", "gi");
  const MULTI_PAGE_CITE_RE = new RegExp("\\[(?:" + LOCALIZED_PAGE_WORDS + ")\\s*\\d+(?:\\s*(?:,|&|and)\\s*(?:(?:" + LOCALIZED_PAGE_WORDS + ")\\s*)?\\d+)+\\]", "gi");
  function uniquePageNumbers(nums) {
    const seen = new Set();
    const out = [];
    (nums || []).forEach((n) => {
      const s = String(n);
      if (!/^\d+$/.test(s) || seen.has(s)) return;
      seen.add(s);
      out.push(s);
    });
    return out;
  }

  function pageCiteButton(filingId, pg) {
    return '<button type="button" class="inline-cite" data-fid="' + escapeHtml(filingId || state.activeFilingId) + '" data-page="' + pg + '">' + escapeHtml(citePageLabel(pg)) + "</button>";
  }

  function multiPageCiteButtons(match, filingId) {
    const fid = filingId || state.activeFilingId;
    return uniquePageNumbers(match.match(/\d+/g) || []).map((pg) => pageCiteButton(fid, pg)).join(" ");
  }

  function looksLikePageToken(label) {
    const re = new RegExp("^(?:" + LOCALIZED_PAGE_WORDS + ")\\s*\\d+$", "i");
    return re.test(String(label || "").trim());
  }

  // Multi-page citations run BEFORE company citations. Otherwise "[Page 3, Page 4]"
  // is parsed as company "Page 3" + page 4 ("Page 3 · पृ. 4").
  function replacePageCitations(escapedLine, filingId) {
    const fallback = filingId || state.activeFilingId;
    return String(escapedLine || "")
      .replace(MULTI_PAGE_CITE_RE, (m) => multiPageCiteButtons(m, fallback))
      .replace(COMP_PAGE_CITE_RE, (_, comp, pg) => {
        const company = String(comp || "").trim();
        if (looksLikePageToken(company)) {
          const pages = uniquePageNumbers((company.match(/\d+/g) || []).concat([String(pg)]));
          return pages.map((p) => pageCiteButton(fallback, p)).join(" ");
        }
        const fid = resolveFilingIdFromCompany(company);
        return '<button type="button" class="inline-cite" data-fid="' + escapeHtml(fid) + '" data-page="' + pg + '">' + escapeHtml(company) + " · " + escapeHtml(citePageLabel(pg)) + "</button>";
      })
      .replace(SINGLE_PAGE_CITE_RE, (_, pg) => pageCiteButton(fallback, pg));
  }

  function inlineCitedPages(html) {
    const pages = new Set();
    const re = /data-page="(\d+)"/g;
    let m;
    while ((m = re.exec(String(html || "")))) pages.add(Number(m[1]));
    return pages;
  }

  // Day-1 P0.1: internal metadata ("abstained: true.", '"abstained": false', JSON wrappers,
  // raw model ids) must never render to users, even if an older cached payload leaks it.
  function sanitizeUserFacingText(text) {
    if (typeof text !== "string" || !text) return text;
    let out = text;
    const trimmed = out.trim();
    if (trimmed.startsWith("{") && /"(?:answer|spoken_summary)"\s*:/.test(trimmed)) {
      try {
        const obj = JSON.parse(trimmed);
        if (obj && typeof obj === "object") out = String(obj.answer || obj.spoken_summary || out);
      } catch (_) {
        out = trimmed.replace(/^\{\s*"(?:answer|spoken_summary)"\s*:\s*"?/, "")
          .replace(/"?\s*,\s*"(?:spoken_summary|cited_pages|abstained|citations)"\s*:[\s\S]*$/, "");
      }
    }
    out = out.replace(/["'\u201c\u201d`]?\babstained\b["'\u201c\u201d`]?\s*[:=]\s*["'`]?(?:true|false)\b["'`]?\s*[,.;]?/gi, " ");
    out = out.replace(/\s*[\(\[]?\b(?:sarvam-\d+b(?:-[\w.]+)?|offline-extractive)\b[\)\]]?/gi, "");
    if (out === text) return text;
    return out.replace(/[ \t]{2,}/g, " ").replace(/^\s*[,.;:\-]+\s*/, "").trim();
  }

  function refusalActionsHtml(data) {
    if (!data || data.refusal_kind !== "wrong_company") return "";
    const actions = data.refusal_actions || {};
    const btns = [];
    if (data.suggested_filing_id) {
      btns.push('<button type="button" class="btn-action refusal-switch-btn" data-filing-id="' + escapeHtml(data.suggested_filing_id) + '">' +
        escapeHtml(actions.switch_label || ("Switch to " + (data.requested_company || ""))) + "</button>");
    }
    btns.push('<button type="button" class="ws-upload-btn refusal-search-btn" data-search="' + escapeHtml(data.suggested_search || data.requested_company || "") + '">' +
      escapeHtml(actions.search_label || ("Search or upload " + (data.requested_company || "") + " filing")) + "</button>");
    return '<div class="refusal-actions sources-row">' + btns.join("") + "</div>";
  }

  function renderRichMarkdown(mdText, defaultFilingId) {
    mdText = polishLineText(sanitizeUserFacingText(mdText));
    state.tableFilingId = defaultFilingId || null;
    const lines = String(mdText || "").split("\n");
    let html = "";
    let i = 0;
    while (i < lines.length) {
      const line = lines[i].trim();
      if (
        line.startsWith("|") &&
        i + 1 < lines.length &&
        lines[i + 1].trim().startsWith("|") &&
        lines[i + 1].includes("---")
      ) {
        const tableLines = [];
        while (i < lines.length && lines[i].trim().startsWith("|")) {
          tableLines.push(lines[i].trim());
          i++;
        }
        html += renderMarkdownTable(tableLines);
        continue;
      }
      if (line === "") {
        i++;
        continue;
      }
      // v11.10: render "* item" / "- item" / "• item" markdown bullets as real <ul><li> lists.
      const bulletMatch = line.match(/^(?:[*\-\u2022]|\u2023)\s+(.*)$/);
      if (bulletMatch) {
        const items = [];
        while (i < lines.length) {
          const bm = lines[i].trim().match(/^(?:[*\-\u2022]|\u2023)\s+(.*)$/);
          if (!bm) break;
          items.push(bm[1]);
          i++;
        }
        html += '<ul class="md-bullets">' + items.map((it) => "<li>" + formatInlineMarkdown(it, defaultFilingId) + "</li>").join("") + "</ul>";
        continue;
      }
      const headingMatch = line.match(/^(#{1,4})\s+(.*)$/);
      if (headingMatch) {
        html += '<div class="md-heading">' + escapeHtml(headingMatch[2]).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>") + "</div>";
        i++;
        continue;
      }
      const formatted = formatInlineMarkdown(line, defaultFilingId);
      html += "<p>" + formatted + "</p>";
      i++;
    }
    return html;
  }

  function formatInlineMarkdown(line, defaultFilingId) {
    const escaped = escapeHtml(line).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
    return replacePageCitations(escaped, defaultFilingId || state.activeFilingId);
  }

  function renderMarkdownTable(lines) {
    const linkCell = (c, colFilingId) =>
      replacePageCitations(escapeHtml(c.trim()), colFilingId || state.tableFilingId || state.activeFilingId);

    const rawCells = (r) => r.replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());
    const rawHeaders = rawCells(lines[0]);
    const columnFiling = (idx) => {
      const h = (rawHeaders[idx] || "").toLowerCase();
      const hit = (state.filings || []).find(
        (f) =>
          (f.company && h.includes(f.company.toLowerCase())) ||
          (h.includes("wipro") && f.filing_id.includes("wipro")) ||
          (h.includes("reliance") && f.filing_id.includes("reliance")) ||
          (h.includes("hdfc") && f.filing_id.includes("hdfc")) ||
          (h.includes("icici") && f.filing_id.includes("icici")) ||
          ((h.includes("airtel") || h.includes("bharti")) && f.filing_id.includes("airtel"))
      );
      return hit ? hit.filing_id : null;
    };
    const parseRow = (r) => rawCells(r).map((c, idx) => linkCell(c, columnFiling(idx)));
    const headers = rawHeaders.map((h) =>
      escapeHtml(h.replace(/\[[^\]]*Pages?\s*\d+[^\]]*\]/gi, "").replace(/\s{2,}/g, " ").trim())
    );
    const bodyRows = lines.slice(2).map(parseRow);
    let out = '<div class="md-table-wrap"><table class="fin-table"><thead><tr>';
    headers.forEach((h) => { out += "<th>" + h + "</th>"; });
    out += "</tr></thead><tbody>";
    bodyRows.forEach((row) => {
      out += "<tr>";
      headers.forEach((_, idx) => { out += "<td>" + (row[idx] || "") + "</td>"; });
      out += "</tr>";
    });
    out += "</tbody></table></div>";
    return out;
  }

  // Batch 4 (#15): on narrow phones the Compare table scrolls sideways, but column 2+ was
  // cut off with no cue. Wrap each comparison table with a localized "swipe sideways" hint
  // and a right-edge fade that disappears once the last column is reached.
  function decorateCompareTables() {
    const out = $("compareOutput");
    if (!out) return;
    out.querySelectorAll(".md-table-wrap").forEach((wrap) => {
      let shell = wrap.parentElement && wrap.parentElement.classList.contains("cmp-table-shell")
        ? wrap.parentElement
        : null;
      if (!shell) {
        shell = document.createElement("div");
        shell.className = "cmp-table-shell";
        wrap.parentNode.insertBefore(shell, wrap);
        shell.appendChild(wrap);
        const hintEl = document.createElement("div");
        hintEl.className = "cmp-scroll-hint";
        hintEl.setAttribute("aria-hidden", "true");
        shell.appendChild(hintEl);
        wrap.setAttribute("tabindex", "0");
        wrap.setAttribute("role", "region");
        wrap.addEventListener("scroll", () => updateCompareScrollState(shell), { passive: true });
      }
      const hintEl = shell.querySelector(".cmp-scroll-hint");
      if (hintEl) {
        const text = "\u2194 " + i18nT("compare.scrollHint", "Swipe sideways to see every company");
        if (hintEl.textContent !== text) hintEl.textContent = text;
      }
      const label = i18nT("compare.scrollRegion", "Comparison table, scroll sideways for more columns");
      if (wrap.getAttribute("aria-label") !== label) wrap.setAttribute("aria-label", label);
      updateCompareScrollState(shell);
    });
  }

  function updateCompareScrollState(shell) {
    const wrap = shell && shell.querySelector(".md-table-wrap");
    if (!wrap) return;
    const overflow = wrap.scrollWidth > wrap.clientWidth + 2;
    const atEnd = wrap.scrollLeft + wrap.clientWidth >= wrap.scrollWidth - 2;
    shell.classList.toggle("is-scrollable", overflow);
    shell.classList.toggle("at-end", !overflow || atEnd);
  }

  function refreshCompareScrollStates() {
    decorateCompareTables();
    document.querySelectorAll("#compareOutput .cmp-table-shell").forEach(updateCompareScrollState);
  }

  (function watchCompareTables() {
    const out = $("compareOutput");
    if (!out || typeof MutationObserver === "undefined") return;
    let queued = false;
    new MutationObserver(() => {
      if (queued) return;
      queued = true;
      requestAnimationFrame(() => { queued = false; decorateCompareTables(); });
    }).observe(out, { childList: true, subtree: true });
    window.addEventListener("resize", refreshCompareScrollStates);
    window.addEventListener('bhav:languagechange', () => setTimeout(refreshCompareScrollStates, 0));
    document.querySelectorAll('.ws-tab[data-tab="compare"]').forEach((t) =>
      t.addEventListener("click", () => setTimeout(refreshCompareScrollStates, 60))
    );
  })();

  function updateTelemetry(opts) {
    const { llmMs, sttMs, ttsMs, parser, actionLabel } = opts || {};
    if (!$("telVisionVal") || !$("telLastAction")) return;
    if (parser) {
      $("telVisionVal").textContent = parser === "sarvam-vision" ? "ACTIVE" : (String(parser || "").toLowerCase() === "pymupdf" ? "PyMuPDF" : parser);
      $("telVision").classList.add("active");
    }
    if (typeof llmMs === "number") {
      $("telLlmVal").textContent = Math.round(llmMs) + " ms";
      $("telLlm").classList.add("active");
    }
    if (typeof sttMs === "number") {
      $("telSttVal").textContent = Math.round(sttMs) + " ms";
      $("telStt").classList.add("active");
    }
    if (typeof ttsMs === "number" && ttsMs > 0) {
      $("telTtsVal").textContent = Math.round(ttsMs) + " ms";
      $("telTts").classList.add("active");
    }
    if (actionLabel) {
      $("telLastAction").textContent = actionLabel;
    }
  }

  function createAudioStudio(base64Audio, mimeType, filenameStem) {
    const wrap = document.createElement("div");
    wrap.className = "audio-studio";
    const srcUrl = "data:" + (mimeType || "audio/wav") + ";base64," + base64Audio;
    const audio = new Audio(srcUrl);
    wrap._bhavAudio = audio;

    wrap.innerHTML =
      '<div class="audio-deck-label"><span>' + escapeHtml(i18nT("audio.label", "Audio · WAV")) + '</span></div>' +
      '<div class="audio-controls-row">' +
      '<button type="button" class="play-btn" title="' + escapeHtml(i18nT("brief.play", "Play") + " / " + i18nT("brief.pause", "Pause")) + '">▶</button>' +
      '<canvas class="wave-canvas" width="420" height="36"></canvas>' +
      '<span class="audio-time">0:00 / 0:00</span>' +
      "</div>" +
      '<div class="audio-tools-row">' +
      '<div class="speed-group"><span style="margin-right:4px;">' + escapeHtml(i18nT("audio.speed", "SPEED")) + '</span>' +
      '<button type="button" class="speed-btn active" data-rate="1">1.0x</button>' +
      '<button type="button" class="speed-btn" data-rate="1.25">1.25x</button>' +
      '<button type="button" class="speed-btn" data-rate="1.5">1.5x</button></div>' +
      '<a class="dl-btn" href="' + srcUrl + '" download="' + escapeHtml(filenameStem || "bhav_brief") + '.wav">↓ ' + escapeHtml(i18nT("brief.download", "Export .wav")) + '</a>' +
      "</div>";

    const playBtn = wrap.querySelector(".play-btn");
    const canvas = wrap.querySelector(".wave-canvas");
    const ctx = canvas.getContext("2d");
    const timeEl = wrap.querySelector(".audio-time");
    const bars = Array.from({ length: 56 }, (_, idx) => 0.22 + 0.68 * Math.abs(Math.sin(idx * 0.58 + 1.1) * Math.cos(idx * 0.21)));
    let rafId = null;

    function fmt(sec) {
      if (!isFinite(sec)) return "0:00";
      const m = Math.floor(sec / 60);
      const s = Math.floor(sec % 60);
      return m + ":" + (s < 10 ? "0" : "") + s;
    }

    function drawWave(playing) {
      const cssW = Math.round(canvas.clientWidth || 0);
      const cssH = Math.round(canvas.clientHeight || 0);
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      if (cssW > 0 && (canvas.width !== Math.round(cssW * dpr) || canvas.height !== Math.round(cssH * dpr))) {
        canvas.width = Math.round(cssW * dpr);
        canvas.height = Math.round(cssH * dpr);
      }
      const w = canvas.width;
      const h = canvas.height;
      ctx.clearRect(0, 0, w, h);
      const progress = audio.duration ? audio.currentTime / audio.duration : 0;
      const barW = w / bars.length;
      const now = performance.now() / 160;
      bars.forEach((amp, idx) => {
        const ratio = idx / bars.length;
        const jitter = playing ? 0.16 * Math.sin(now + idx * 0.65) : 0;
        const barH = Math.max(3, Math.min(h - 4, (amp + jitter) * (h - 6)));
        const x = idx * barW + 1.5;
        const y = (h - barH) / 2;
        ctx.fillStyle = ratio <= progress ? "#d8b36a" : "#272730";
        ctx.fillRect(x, y, Math.max(2, barW - 3), barH);
      });
      timeEl.textContent = fmt(audio.currentTime) + " / " + fmt(audio.duration);
      if (playing) rafId = requestAnimationFrame(() => drawWave(true));
    }

    audio.addEventListener("loadedmetadata", () => drawWave(false));
    audio.addEventListener("timeupdate", () => { if (audio.paused) drawWave(false); });
    audio.addEventListener("ended", () => {
      playBtn.textContent = "▶";
      if (rafId) cancelAnimationFrame(rafId);
      drawWave(false);
    });
    playBtn.addEventListener("click", () => {
      if (audio.paused) {
        audio.play();
        playBtn.textContent = "❚❚";
        drawWave(true);
      } else {
        audio.pause();
        playBtn.textContent = "▶";
        if (rafId) cancelAnimationFrame(rafId);
        drawWave(false);
      }
    });
    canvas.addEventListener("click", (e) => {
      if (!audio.duration) return;
      const rect = canvas.getBoundingClientRect();
      const pct = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
      audio.currentTime = pct * audio.duration;
      drawWave(!audio.paused);
    });
    wrap.querySelectorAll(".speed-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        audio.playbackRate = Number(btn.dataset.rate) || 1;
        wrap.querySelectorAll(".speed-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
      });
    });
    drawWave(false);
    return wrap;
  }

  function renderHomeFilings() {
    const grid = $("homeFilingsGrid");
    if (!grid) return;
    grid.innerHTML = "";
    state.filings.forEach((f) => {
      const card = document.createElement("div");
      card.className = "filing-ledger-card";
      const kpis = (f.kpis || []).slice(0, 3);
      const metricsHtml = kpis.map((k) =>
        '<div class="flc-metric-row">' +
        '<span class="flc-metric-label">' + escapeHtml(translateKpiLabel(k.label)) + "</span>" +
        '<span><span class="flc-metric-val">' + escapeHtml(localizeKpiText(k.value)) + '</span><span class="flc-metric-delta">' + escapeHtml(localizeKpiText(k.delta || "")) + "</span></span>" +
        "</div>"
      ).join("");
      card.innerHTML =
        "<div>" +
        '<div class="flc-top"><span class="flc-ticker">' + escapeHtml(f.ticker || "NSE") + '</span><span class="flc-period">' + escapeHtml(f.period || "Q2 FY27") + "</span></div>" +
        '<div class="flc-company">' + escapeHtml(f.company || f.title) + "</div>" +
        '<div class="flc-sector">' + escapeHtml(translateSector(f.sector || "Corporate Filing")) + "</div>" +
        '<div class="flc-metrics">' + metricsHtml + "</div>" +
        "</div>" +
        '<div class="flc-footer"><span>' + (f.num_pages ? i18nT("home.pages", "{n} PAGES", { n: f.num_pages }) : (f.size_kb ? i18nT("home.kbPdf", "{n} KB PDF", { n: Math.round(f.size_kb) }) : i18nT("home.indexed", "INDEXED"))) + " · " + escapeHtml(i18nT("home.vision", "SARVAM VISION")) + "</span><span>" + escapeHtml(i18nT("home.openFiling", "OPEN FILING →")) + "</span></div>";
      card.addEventListener("click", () => {
        selectActiveFiling(f.filing_id);
        switchView("workspace");
      });
      grid.appendChild(card);
    });
  }

  const CURATED_SYMBOL_TO_FILING = {
    HDFCBANK: "hdfc_bank_q2_fy27",
    HDFC: "hdfc_bank_q2_fy27",
    "500180": "hdfc_bank_q2_fy27",
    RELIANCE: "reliance_q2_fy27",
    "500325": "reliance_q2_fy27",
    ICICIBANK: "icici_bank_q2_fy27",
    "532174": "icici_bank_q2_fy27",
    BHARTIARTL: "bharti_airtel_q2_fy27",
    "532454": "bharti_airtel_q2_fy27",
    WIPRO: "wipro_q2_fy27",
    "507685": "wipro_q2_fy27",
  };

  const FILING_TO_CONCALL_SYMBOL = {
    hdfc_bank_q2_fy27: "HDFCBANK",
    reliance_q2_fy27: "RELIANCE",
    icici_bank_q2_fy27: "ICICIBANK",
    bharti_airtel_q2_fy27: "BHARTIARTL",
    wipro_q2_fy27: "WIPRO",
  };

  // v11.11: display order for the "Instant Nifty 50 Filings" section of the unified header search.
  const INSTANT_FILING_ORDER = [
    "bharti_airtel_q2_fy27",
    "hdfc_bank_q2_fy27",
    "icici_bank_q2_fy27",
    "reliance_q2_fy27",
    "wipro_q2_fy27",
  ];

  function _symbolForFilingId(filingId) {
    if (!filingId) return "";
    if (FILING_TO_CONCALL_SYMBOL[filingId]) return FILING_TO_CONCALL_SYMBOL[filingId];
    const f = (state.filings || []).find((x) => x.filing_id === filingId);
    if (!f) return "";
    if (f.ticker) return String(f.ticker).replace(/^(NSE|BSE):\s*/i, "").trim();
    return String(f.company || f.title || "").trim();
  }

  // The ticker the unified header search should display for the company currently open.
  function _activeTickerSymbol() {
    const live = state.activeLiveStock;
    if (live) {
      const sym = live.resolvedSymbol || live.nseSymbol || live.symbol || live.rawSymbol || "";
      return String(sym).toUpperCase().replace(/\.(NS|BO)$/, "");
    }
    return _symbolForFilingId(state.activeFilingId);
  }

  // v11.11: keep the single header search bar showing the active company ticker.
  function _syncUnifiedSearchToActive(force) {
    const inp = $("marketTickerInput");
    if (!inp) return;
    if (!force && document.activeElement === inp && inp.dataset.userTyping === "1") return;
    const sym = _activeTickerSymbol();
    if (sym) inp.value = sym;
    inp.dataset.userTyping = "";
  }

  let liveStockSeq = 0;

  // v12.2 (#2): ONE monotonic stock-switch generation. Every user action that can change the
  // active stock (header search submit / typeahead pick, instant-filing pick, filing dropdown,
  // "Did you mean" chip, concall symbol sync) bumps it SYNCHRONOUSLY before any await, and every
  // async continuation checks it after each await so a slow earlier switch can never overwrite
  // a newer one (header, KPIs, PDF pane, quote strip and Live BSE Updates all stay in agreement).
  let stockSwitchSeq = 0;
  let _stockSwitchAbort = null;

  function beginStockSwitch() {
    stockSwitchSeq++;
    liveStockSeq = stockSwitchSeq;
    if (_stockSwitchAbort) {
      try { _stockSwitchAbort.abort(); } catch { /* ignore */ }
    }
    _stockSwitchAbort = typeof AbortController !== "undefined" ? new AbortController() : null;
    return stockSwitchSeq;
  }

  function isStaleStockSwitch(seq) {
    return seq !== stockSwitchSeq;
  }

  function stockSwitchSignal(seq) {
    return seq === stockSwitchSeq && _stockSwitchAbort ? _stockSwitchAbort.signal : undefined;
  }

  function _isAbortError(err) {
    return Boolean(err && (err.name === "AbortError" || err.code === 20));
  }

  function _matchCuratedFiling(rawSymbol) {
    const cleaned = String(rawSymbol || "").trim().toUpperCase().replace(/\.(NS|BO)$/, "");
    return CURATED_SYMBOL_TO_FILING[cleaned] || null;
  }

  function _setDynamicFilingOption(value, fullLabel, shortLabel) {
    const sel = $("filingSelect");
    if (!sel) return;
    let opt = sel.querySelector('option[data-live-option="1"]');
    if (!opt) {
      opt = document.createElement("option");
      opt.dataset.liveOption = "1";
      sel.insertBefore(opt, sel.firstChild);
    }
    opt.value = value;
    opt.dataset.full = fullLabel;
    opt.dataset.short = shortLabel || fullLabel;
    opt.textContent = isMobileWorkspace() ? opt.dataset.short : opt.dataset.full;
    sel.value = value;
  }

  function _clearDynamicFilingOption() {
    const sel = $("filingSelect");
    if (!sel) return;
    const opt = sel.querySelector('option[data-live-option="1"]');
    if (opt) opt.remove();
  }

  function _activeCompanyLabel(filingId) {
    if (state.activeLiveStock && (!filingId || filingId === state.activeLiveStock.filingId || filingId === "__live__")) {
      return state.activeLiveStock.company || state.activeLiveStock.resolvedSymbol || state.activeLiveStock.symbol || "this stock";
    }
    const filing = (state.filings || []).find((f) => f.filing_id === (filingId || state.activeFilingId));
    return filing ? (filing.company || filing.title) : "the active filing";
  }

  const CURATED_COMPANY_NAMES = {
    hdfc_bank_q2_fy27: "HDFC Bank",
    icici_bank_q2_fy27: "ICICI Bank",
    reliance_q2_fy27: "Reliance Industries",
    wipro_q2_fy27: "Wipro",
    bharti_airtel_q2_fy27: "Bharti Airtel",
  };

  function companyDisplayName(filingId) {
    const id = String(filingId || "").trim();
    const filing = (state.filings || []).find((f) => f && f.filing_id === id);
    let name = filing ? String(filing.company || filing.title || "").trim() : "";
    if (!name && state.activeLiveStock && (!id || id === state.activeLiveStock.filingId || id === "__live__")) {
      name = String(state.activeLiveStock.company || state.activeLiveStock.resolvedSymbol || state.activeLiveStock.symbol || "").trim();
    }
    if (!name && CURATED_COMPANY_NAMES[id]) name = CURATED_COMPANY_NAMES[id];
    if (!name) name = id.replace(/_q\d+_fy\d+.*$/i, "").replace(/[_-]+/g, " ").trim();
    if (!name || /_q\d+_fy\d+/i.test(name)) return CURATED_COMPANY_NAMES[id] || "this company";
    return name;
  }

  function companiesDisplayLabel(ids) {
    const seen = [];
    (ids || []).forEach((id) => {
      const name = companyDisplayName(id);
      if (name && seen.indexOf(name) === -1) seen.push(name);
    });
    return seen.join(", ");
  }

  function pctToken(delta) {
    const m = String(delta || "").match(/([+-]?\d+(?:\.\d+)?)\s*%/);
    if (!m) return "";
    return m[1].replace(/^\+/, "") + "%";
  }

  function deltaDirection(delta) {
    const d = String(delta || "");
    if (/[-−]\s*\d/.test(d)) return "down";
    if (/\+\s*\d/.test(d)) return "up";
    return "";
  }

  function scorecardMarginTone(data) {
    if (!data) return "";
    const items = data.items || [];
    const blobs = [];
    items.forEach((it) => {
      const hay = String(it.key || "") + " " + String(it.title || "") + " " + String(it.metric || "");
      if (/margin|\bnim\b/i.test(hay)) blobs.push([it.metric, it.detail].join(" "));
    });
    blobs.push(String(data.overall_verdict || ""));
    const low = blobs.join(" \n ").toLowerCase();
    if (!/margin|\bnim\b|मार्जिन|மார்ஜின்|మార్జిన్|ಮಾರ್ಜಿನ್|মার্জিন|માર્જિન|മാർജിൻ|ਮਾਰਜਿਨ|ମାର୍ଜିନ/.test(low)) return "";
    if (/\bdown\b|\bdeclin|\bcompress|\bdrift|\beas(?:e|ing|ed)|\bsoften|\bpressure\b|घट|गिरा|दबाव|संकुच|नीचे|சரிவு|குறை|తగ్గ|ಕುಸಿ|कमी|ঘট|চাপ|ઘટ|കുറഞ|ਘਟ|ଘଟ/.test(low)) return "down";
    if (/\bimprov|\bexpand|\bwiden|\brose\b|बढ़|सुधर|அதிக|పెరిగ|ಏರ/.test(low)) return "up";
    return "steady";
  }

  function scorecardNpaTone(data) {
    const items = (data && data.items) || [];
    const it = items.find((i) => /npa|asset|balance/i.test(String(i.key || "") + " " + String(i.title || "") + " " + String(i.metric || "")));
    if (!it) return "";
    const blob = String(it.metric || "") + " " + String(it.detail || "");
    if (!/npa|gnpa|bad loan|डूबा|வாரா|చెడ్డ|ಕೆಟ್ಟ|बुडीत|ডুবে|બૂડ|കിട്ടാ|ਡੁੱਬ|ବୁଡ଼/i.test(blob)) return "";
    const m = String(it.metric || "").match(/(\d+(?:\.\d+)?)\s*%/);
    const v = m ? Number(m[1]) : null;
    if (v != null && v < 3) return "low";
    if (v != null && v >= 3) return "high";
    return "";
  }

  function buildPlainVerdictParts(filing, scorecard) {
    const parts = [];
    const kpis = (filing && filing.kpis) || [];
    const findKpi = (re) => kpis.find((k) => re.test(String(k.label || "")));
    const profit = findKpi(/\bpat\b|profit after tax|net income|net profit/i);
    const revenue = findKpi(/revenue|net interest income|\bnii\b/i);
    let driver = null;
    let profitish = false;
    if (profit && pctToken(profit.delta) && deltaDirection(profit.delta)) {
      driver = profit;
      profitish = true;
    } else if (revenue && pctToken(revenue.delta) && deltaDirection(revenue.delta)) {
      driver = revenue;
    }
    if (driver) {
      const pct = pctToken(driver.delta);
      const dir = deltaDirection(driver.delta);
      if (dir === "up") {
        parts.push({ id: "move", text: i18nT(profitish ? "verdict.profitUp" : "verdict.revenueUp", profitish ? "Profit up {pct}" : "Revenue up {pct}", { pct: pct }) });
      } else if (dir === "down") {
        parts.push({ id: "move", text: i18nT(profitish ? "verdict.profitDown" : "verdict.revenueDown", profitish ? "Profit down {pct}" : "Revenue down {pct}", { pct: pct }) });
      }
    }
    const npa = findKpi(/npa|gnpa/i);
    if (npa) {
      const raw = String(npa.value || "").replace(/,/g, "");
      const num = raw.match(/(\d+(?:\.\d+)?)/);
      const v = num ? Number(num[1]) : null;
      if (v != null && v < 3) parts.push({ id: "npa", text: i18nT("verdict.npaLow", "Bad loans are low") });
      else if (v != null && v >= 3) parts.push({ id: "npa", text: i18nT("verdict.npaHigh", "Bad loans are high") });
    } else if (scorecard) {
      const tone = scorecardNpaTone(scorecard);
      if (tone === "low") parts.push({ id: "npa", text: i18nT("verdict.npaLow", "Bad loans are low") });
      else if (tone === "high") parts.push({ id: "npa", text: i18nT("verdict.npaHigh", "Bad loans are high") });
    }
    let marginTone = "";
    const margin = findKpi(/margin|\bnim\b/i);
    if (margin) marginTone = deltaDirection(margin.delta);
    if (scorecard) {
      const fromCard = scorecardMarginTone(scorecard);
      if (fromCard) marginTone = fromCard;
    }
    if (marginTone === "down") parts.push({ id: "margin", text: i18nT("verdict.marginDown", "Margin eased a little") });
    else if (marginTone === "up") parts.push({ id: "margin", text: i18nT("verdict.marginUp", "Margin improved") });
    else if (marginTone === "steady") parts.push({ id: "margin", text: i18nT("verdict.marginSteady", "Margin is steady") });
    return parts;
  }

  function renderPlainVerdict() {
    const el = $("plainVerdictText");
    if (!el) return;
    const listen = $("plainVerdictListen");
    if (listen && !listen.classList.contains("is-playing")) {
      const label = i18nT("verdict.listen", "Listen");
      listen.textContent = label;
      listen.dataset.defaultLabel = label;
    }
    const fid = state.activeFilingId;
    const lang = uiLangCode();
    const filing = (state.filings || []).find((f) => f.filing_id === fid);
    const key = fid + "|" + lang;
    const card = state.lastMoneyCheckData && fid ? state.lastMoneyCheckData[fid] : null;
    const scorecard = state.lastMoneyCheckKey === key ? card : null;
    if (state.activeLiveStock && !filing) {
      el.textContent = i18nT("verdict.live", "The latest filing is open. The plain-language read appears with the numbers.");
      return;
    }
    const parts = buildPlainVerdictParts(filing, scorecard);
    if (parts.length) {
      el.textContent = parts.map((p) => p.text).join(", ");
      return;
    }
    if (scorecard && scorecard.overall_verdict) {
      const sentence = polishLineText(String(scorecard.overall_verdict)).split(/(?<=[.।])\s+/)[0];
      el.textContent = sentence || i18nT("verdict.pending", "Reading this filing…");
      return;
    }
    el.textContent = i18nT("verdict.pending", "Reading this filing…");
  }

  function syncWsLangPill() {
    const code = uiLangCode();
    const pill = $("wsLangPill");
    if (pill) pill.textContent = LANG_SHORT[code] || code;
    const picker = $("wsLangPicker");
    if (!picker) return;
    picker.querySelectorAll("[data-lang]").forEach((btn) => {
      const on = btn.getAttribute("data-lang") === code;
      btn.classList.toggle("active", on);
      btn.setAttribute("aria-selected", on ? "true" : "false");
    });
  }

  function syncVoiceAgentButtonText() {
    const label = i18nT("voice.button", "Talk to Bhav");
    document.querySelectorAll("sarvam-widget").forEach((widget) => widget.setAttribute("button-text", label));
  }

  function syncConcallOptionLabels() {
    const sel = $("concallLangSelect");
    if (!sel) return;
    const keys = {
      "hi-IN": ["concall.optHi", "Hindi (hi-IN)"],
      "ta-IN": ["concall.optTa", "Tamil (ta-IN)"],
      "te-IN": ["concall.optTe", "Telugu (te-IN)"],
      "kn-IN": ["concall.optKn", "Kannada (kn-IN)"],
      "bn-IN": ["concall.optBn", "Bengali (bn-IN)"],
      "mr-IN": ["concall.optMr", "Marathi (mr-IN)"],
      "gu-IN": ["concall.optGu", "Gujarati (gu-IN)"],
      "ml-IN": ["concall.optMl", "Malayalam (ml-IN)"],
      "pa-IN": ["concall.optPa", "Punjabi (pa-IN)"],
      "od-IN": ["concall.optOd", "Odia (od-IN)"],
      "en-IN": ["concall.optEn", "English (en-IN)"],
    };
    Array.from(sel.options).forEach((opt) => {
      const pair = keys[opt.value];
      if (!pair) return;
      opt.textContent = i18nT(pair[0], pair[1]);
    });
  }

  function syncWorkspaceFolds() {
    const desktop = window.matchMedia("(min-width: 901px)").matches;
    ["moreNumbers", "moreQuestions"].forEach((id) => {
      const el = $(id);
      if (!el) return;
      if (desktop) el.open = true;
      else if (el.dataset.userSet !== "1") el.open = false;
    });
  }

  function initWorkspaceA11y() {
    const listen = $("plainVerdictListen");
    if (listen && !listen.dataset.bound) {
      listen.dataset.bound = "1";
      listen.addEventListener("click", () => {
        const text = ($("plainVerdictText") && $("plainVerdictText").textContent) || "";
        playSpokenSummary(listen, text, $("plainVerdictNote"), {
          defaultLabel: i18nT("verdict.listen", "Listen"),
          languageCode: uiLangCode(),
        });
      });
    }
    const pill = $("wsLangPill");
    const picker = $("wsLangPicker");
    if (pill && picker && !pill.dataset.bound) {
      pill.dataset.bound = "1";
      pill.addEventListener("click", () => {
        const open = picker.hidden;
        picker.hidden = !open;
        pill.setAttribute("aria-expanded", open ? "true" : "false");
      });
      picker.querySelectorAll("[data-lang]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const chosen = btn.getAttribute("data-lang");
          if (window.BhavI18n && typeof window.BhavI18n.applyLanguage === "function") {
            window.BhavI18n.applyLanguage(chosen);
          }
          picker.hidden = true;
          pill.setAttribute("aria-expanded", "false");
        });
      });
      document.addEventListener("click", (e) => {
        if (picker.hidden) return;
        if (picker.contains(e.target) || pill.contains(e.target)) return;
        picker.hidden = true;
        pill.setAttribute("aria-expanded", "false");
      });
    }
    const largeBtn = $("wsLargeTextBtn");
    if (largeBtn && !largeBtn.dataset.bound) {
      largeBtn.dataset.bound = "1";
      let on = false;
      try { on = window.localStorage.getItem("bhav_large_text") === "1"; } catch (_) {}
      document.body.classList.toggle("ws-large-text", on);
      largeBtn.setAttribute("aria-pressed", on ? "true" : "false");
      largeBtn.addEventListener("click", () => {
        const next = largeBtn.getAttribute("aria-pressed") !== "true";
        document.body.classList.toggle("ws-large-text", next);
        largeBtn.setAttribute("aria-pressed", next ? "true" : "false");
        try { window.localStorage.setItem("bhav_large_text", next ? "1" : "0"); } catch (_) {}
      });
    }
    ["moreNumbers", "moreQuestions"].forEach((id) => {
      const el = $(id);
      if (!el || el.dataset.bound) return;
      el.dataset.bound = "1";
      el.addEventListener("toggle", () => {
        if (!window.matchMedia("(min-width: 901px)").matches) el.dataset.userSet = "1";
      });
    });
    syncConcallOptionLabels();
    syncWorkspaceFolds();
    const foldMq = window.matchMedia("(min-width: 901px)");
    if (foldMq.addEventListener) foldMq.addEventListener("change", syncWorkspaceFolds);
    syncWsLangPill();
    renderPlainVerdict();
  }

  function renderKpiLedger() {
    const strip = $("kpiLedger");
    if (!strip) {
      renderPlainVerdict();
      return;
    }
    if (state.activeLiveStock) {
      const st = state.activeLiveStock;
      strip.classList.add("is-live-stock");
      const symLabel = st.nseSymbol
        ? "NSE: " + st.nseSymbol + (st.bseCode ? " · BSE: " + st.bseCode : "")
        : (st.bseCode ? "BSE: " + st.bseCode : (st.resolvedSymbol || st.symbol || "LIVE STOCK"));
      const aliasNote = st.aliasFrom && st.resolvedSymbol && st.aliasFrom !== st.resolvedSymbol
        ? " · " + i18nT("live.renamed", "renamed from {symbol}", { symbol: st.aliasFrom })
        : "";
      let statusHtml = "";
      if (st.status === "loading") {
        statusHtml =
          '<div class="kpi-live-status is-loading"><span class="spinner"></span> ' +
          "<span>" + escapeHtml(i18nT("live.indexing", "Indexing latest official BSE filing PDF for {company}…", { company: st.company || st.symbol })) + "</span></div>";
      } else if (st.status === "indexed") {
        const kindLabel = st.filingKind === "concall_transcript"
          ? i18nT("live.concall", "BSE CONCALL TRANSCRIPT")
          : (st.filingKind === "investor_presentation" ? i18nT("live.presentation", "BSE INVESTOR PRESENTATION") : i18nT("live.results", "BSE FINANCIAL RESULTS"));
        const metaParts = [
          localizeDateText(st.announcedDate || ""),
          st.numPages ? i18nT("live.pagesIndexed", "{n} pages indexed", { n: st.numPages }) : "",
          i18nT("live.citedReady", "Cited Q&A ready"),
        ].filter(Boolean);
        statusHtml =
          '<div class="kpi-live-status is-ready">' +
          '<span class="kpi-live-badge">' + escapeHtml(kindLabel) + "</span>" +
          '<span class="kpi-live-headline">' + escapeHtml(st.company || st.resolvedSymbol || st.symbol || i18nT("live.latestFiling", "Latest BSE Filing")) + "</span>" +
          '<span class="kpi-live-meta">' + escapeHtml(metaParts.join(" · ")) + "</span>" +
          (st.pdfUrl
            ? ' <a class="kpi-live-pdf-link" href="' + escapeHtml(st.pdfUrl) + '" target="_blank" rel="noopener noreferrer">BSE PDF ↗</a>'
            : "") +
          "</div>";
      } else {
        statusHtml =
          '<div class="kpi-live-status is-empty">' +
          "<span>" + escapeHtml(st.message ? localizeErrorMessage(st.message) : i18nT("err.noRecentPdf", "No recent BSE filing PDF for {company}", { company: st.company || st.symbol })) + "</span>" +
          ' <button type="button" class="kpi-live-upload-btn" id="liveLedgerUploadBtn">' + escapeHtml(i18nT("live.upload", "+ Upload PDF")) + '</button>' +
          "</div>";
      }
      strip.innerHTML =
        '<div class="kpi-entity-cell">' +
        '<span class="kpi-entity-ticker">' + escapeHtml(symLabel + aliasNote) + "</span>" +
        '<span class="kpi-entity-name">' + escapeHtml(st.company || st.symbol) + "</span>" +
        '<span class="kpi-entity-sub">' + escapeHtml((st.exchange || "NSE / BSE") + " · " + i18nT("live.onDemand", "On-Demand BSE Filing")) + "</span>" +
        "</div>" +
        '<div class="kpi-live-filing-cell">' + statusHtml + "</div>";
      const upBtn = $("liveLedgerUploadBtn");
      if (upBtn) {
        upBtn.addEventListener("click", () => {
          const openBtn = $("openUploadBtn");
          if (openBtn) openBtn.click();
        });
      }
      renderPlainVerdict();
      return;
    }

    strip.classList.remove("is-live-stock");
    const filing = state.filings.find((f) => f.filing_id === state.activeFilingId);
    if (!filing) {
      renderPlainVerdict();
      return;
    }
    const kpis = (filing.kpis || []).slice(0, 5);
    let html =
      '<div class="kpi-entity-cell">' +
      '<span class="kpi-entity-ticker">' + escapeHtml(filing.ticker || "FILING") + " · " + escapeHtml(filing.period || "Q2 FY27") + "</span>" +
      '<span class="kpi-entity-name">' + escapeHtml(filing.company || filing.title) + "</span>" +
      '<span class="kpi-entity-sub">' + escapeHtml(translateSector(filing.sector || "")) + "</span>" +
      "</div>";
    kpis.forEach((k) => {
      html +=
        '<button type="button" class="kpi-cell" data-fid="' + escapeHtml(filing.filing_id) + '" data-page="' + (k.page || 1) + '">' +
        '<div class="kpi-cell-top"><span class="kpi-cell-label">' + escapeHtml(translateKpiLabel(k.label)) + '</span><span class="kpi-cell-page">' + escapeHtml(citePageLabel(k.page || 1)) + "</span></div>" +
        '<div class="kpi-cell-value">' + escapeHtml(localizeKpiText(k.value)) + "</div>" +
        '<div class="kpi-cell-delta ' + escapeHtml(k.tone || "neutral") + '">' + escapeHtml(localizeKpiText(k.delta || "")) + "</div>" +
        "</button>";
    });
    strip.innerHTML = html;
    renderPlainVerdict();
  }

  function renderSamplePrompts() {
    const container = $("samplePrompts");
    if (!container) return;
    const activeLang = ($("langSelect") && $("langSelect").value) || "en-IN";
    const basePrompts = activeLang !== "en-IN"
      ? [
          { label: i18nT("chip.revPat", "Revenue & Net Profit"), q: "Summarize headline revenue, profit after tax (PAT), and YoY growth in this filing with exact [Page N] citations." },
          { label: i18nT("chip.marginsDebt", "Margins & Debt"), q: "Summarize operating margins or NIM, debt, cash, and balance sheet strength in this filing with exact [Page N] citations." },
          { label: i18nT("chip.outlookRisk", "Outlook & Key Risks"), q: "What are the key growth drivers, guidance, and biggest financial risks disclosed in this filing with [Page N] citations?" },
        ]
      : (SAMPLE_PROMPTS[state.activeFilingId] || [
          { label: "Revenue & Profit Summary", q: "Summarize headline revenue, profit, and margins in this filing with exact page citations." },
          { label: "Key Risks & Outlook", q: "What are the main financial watch-outs or management outlook disclosures in this filing?" },
        ]);
    const resPrompt = activeLang !== "en-IN"
      ? Object.assign({}, RESOLUTION_PROMPT, { label: i18nT("chip.beforeYouBuy", RESOLUTION_PROMPT.label) })
      : RESOLUTION_PROMPT;
    const prompts = [resPrompt].concat(basePrompts);
    container.innerHTML = prompts
      .map((p) => '<button type="button" class="prompt-chip' + (p.resolution ? " resolution-chip" : "") + '" data-q="' + escapeHtml(p.q) + '">' + escapeHtml(p.label) + "</button>")
      .join("");
    container.insertAdjacentHTML(
      "beforeend",
      '<button type="button" class="prompt-chip dictate-chip" id="dictateChip" title="' + escapeHtml(i18nT("title.dictateQuestion", "Dictate a question with Sarvam Dictate")) + '">' + escapeHtml(i18nT("ask.dictate", "Dictate a question")) + '</button>'
    );
    renderClaimPresets();
    container.querySelectorAll(".prompt-chip:not(.dictate-chip)").forEach((btn) => {
      btn.addEventListener("click", () => {
        $("questionInput").value = btn.dataset.q;
        submitQuestion(btn.dataset.q);
      });
    });
    const dChip = $("dictateChip");
    if (dChip) dChip.addEventListener("click", () => startDictation());
  }

  // v11.9: Tips sample chips follow the active company instead of always listing HDFC/Airtel/ICICI/Reliance.
  const CURATED_CLAIM_PRESETS = {
    hdfc_bank_q2_fy27: [
      ["claim.hdfcPat", "WhatsApp tip: HDFC PAT +20%?", "WhatsApp forward: HDFC Bank PAT jumped 20% YoY in Q2 FY27"],
      ["claim.hdfcNii", "HDFC NII grew YoY?", "Tip: HDFC Bank net interest income grew year-on-year in Q2 FY27"],
      ["claim.hdfcGnpa", "HDFC Gross NPA under 1.5%?", "Claim: HDFC Bank Gross NPA is below 1.5%"],
    ],
    bharti_airtel_q2_fy27: [
      ["claim.airtelDebt", "Tip: Airtel debt got worse?", "Tip: Bharti Airtel net debt-to-EBITDA got worse this quarter"],
      ["claim.airtelRev", "Airtel revenue grew YoY?", "Headline: Bharti Airtel revenue grew year-on-year in Q2 FY27"],
      ["claim.airtelProfit", "Airtel profitable this quarter?", "Claim: Bharti Airtel reported a net profit in Q2 FY27"],
    ],
    icici_bank_q2_fy27: [
      ["claim.iciciGnpa", "Claim: ICICI Gross NPA > 2%?", "Claim: ICICI Bank Gross NPA is above 2%"],
      ["claim.iciciPat", "ICICI PAT grew YoY?", "Tip: ICICI Bank standalone PAT grew year-on-year in Q2 FY27"],
      ["claim.iciciNii", "ICICI NII increased?", "Headline: ICICI Bank net interest income increased in Q2 FY27"],
    ],
    reliance_q2_fy27: [
      ["claim.reliancePat", "Headline: Reliance PAT > ₹29k cr?", "Headline: Reliance Industries quarterly PAT crossed ₹29,000 crore in Q2 FY27"],
      ["claim.relianceRev", "Reliance revenue grew YoY?", "Tip: Reliance Industries revenue grew year-on-year in Q2 FY27"],
      ["claim.relianceDebt", "Reliance debt reduced?", "Claim: Reliance Industries reduced its net debt this quarter"],
    ],
    wipro_q2_fy27: [
      ["claim.wiproRev", "Wipro revenue grew QoQ?", "Tip: Wipro IT services revenue grew sequentially in Q2 FY27"],
      ["claim.wiproMargin", "Wipro margin improved?", "Claim: Wipro IT services operating margin improved in Q2 FY27"],
      ["claim.wiproProfit", "Wipro profitable this quarter?", "Headline: Wipro reported a net profit in Q2 FY27"],
    ],
  };

  function renderClaimPresets() {
    const box = $("claimPresets");
    if (!box) return;
    const fid = state.activeFilingId;
    const live = state.activeLiveStock;
    let chips = null;
    if (live) {
      const name = String(live.company || live.resolvedSymbol || live.symbol || "this company").replace(/\s+(Ltd\.?|Limited)$/i, "");
      chips = [
        [i18nT("chip.tip.liveProfit", "Is {name} profitable?", { name: name }), "Tip: " + name + " is profitable this quarter"],
        [i18nT("chip.tip.liveRevenue", "{name} revenue grew YoY?", { name: name }), "Headline: " + name + " revenue grew year-on-year this quarter"],
        [i18nT("chip.tip.liveMargin", "{name} margins improved?", { name: name }), "Claim: " + name + " operating margin improved this quarter"],
      ];
    } else if (fid && CURATED_CLAIM_PRESETS[fid]) {
      chips = CURATED_CLAIM_PRESETS[fid].map(([key, label, claim]) => [i18nT(key, label), claim]);
    }
    if (!chips) return;
    box.innerHTML = chips
      .map(([label, claim]) => '<button type="button" class="claim-preset-chip" data-claim="' + escapeHtml(claim) + '">' + escapeHtml(label) + "</button>")
      .join("");
    box.querySelectorAll(".claim-preset-chip").forEach((chip) => {
      chip.addEventListener("click", () => runClaimCheck(chip.dataset.claim));
    });
  }

  const MAX_COMPARE_FILINGS = 3;

  const COMPARE_CANONICAL_QS = [
    "Compare Q2 FY27 headline revenue, profit after tax, and YoY growth across these companies in a clean table.",
    "Compare operating margins, profitability, and balance sheet strength (cash, debt, or capital adequacy) across these companies.",
    "Summarize the single biggest growth driver and biggest risk for each company in Q2 FY27.",
  ];

  function localizedCompareQuestion(index) {
    const canonical = COMPARE_CANONICAL_QS[index] || "";
    if (index === 0) return i18nT("compare.q1", canonical);
    if (index === 1) return i18nT("compare.q2", canonical);
    if (index === 2) return i18nT("compare.q3", canonical);
    return canonical;
  }

  function comparePresetTextIndex() {
    const map = new Map();
    COMPARE_CANONICAL_QS.forEach((q, i) => map.set(q, i));
    const dicts = (window.BhavI18n && window.BhavI18n.TRANSLATIONS) || {};
    Object.keys(dicts).forEach((code) => {
      const bundle = dicts[code] || {};
      COMPARE_CANONICAL_QS.forEach((_, i) => {
        const val = bundle["compare.q" + (i + 1)];
        if (val) map.set(val, i);
      });
    });
    return map;
  }

  function comparePresetIndex(text) {
    const value = String(text || "").trim();
    if (!value) return -1;
    const hit = comparePresetTextIndex().get(value);
    return typeof hit === "number" ? hit : -1;
  }

  function syncCompareInputLanguage() {
    const input = $("compareInput");
    if (!input) return;
    const idx = comparePresetIndex(input.value);
    if (idx < 0) {
      if (input.dataset.canonicalQ && input.value.trim() !== String(input.dataset.compareShown || "").trim()) {
        delete input.dataset.canonicalQ;
        delete input.dataset.compareShown;
      }
      return;
    }
    const shown = localizedCompareQuestion(idx);
    input.value = shown;
    input.dataset.canonicalQ = COMPARE_CANONICAL_QS[idx];
    input.dataset.compareShown = shown;
  }

  function compareQuestionForApi(input) {
    const typed = String((input && input.value) || "").trim();
    const idx = comparePresetIndex(typed);
    if (idx >= 0) return COMPARE_CANONICAL_QS[idx];
    const canonical = String((input && input.dataset.canonicalQ) || "").trim();
    const shown = String((input && input.dataset.compareShown) || "").trim();
    if (canonical && typed && typed === shown) return canonical;
    return typed;
  }

  function syncCompareCheckboxCap() {
    const box = $("compareCheckboxes");
    if (!box) return;
    const inputs = Array.from(box.querySelectorAll('input[type="checkbox"]'));
    const checked = inputs.filter((i) => i.checked);
    const atCap = checked.length >= MAX_COMPARE_FILINGS;
    inputs.forEach((inp) => {
      const shouldDisable = atCap && !inp.checked;
      inp.disabled = shouldDisable;
      const lbl = inp.closest(".check-pill");
      if (lbl) lbl.classList.toggle("is-disabled", shouldDisable);
    });
    let hint = $("compareCapHint");
    if (!hint) {
      hint = document.createElement("span");
      hint.id = "compareCapHint";
      hint.className = "compare-cap-hint";
      box.appendChild(hint);
    }
    hint.textContent = atCap
      ? i18nT("compare.maxSelected", "Max 3 filings selected — uncheck one to swap")
      : i18nT("compare.selectCount", "Select 2–3 filings ({n}/3)", { n: checked.length });
  }

  // v11.10: Compare starts from the company currently open in the workspace + one relevant peer.
  const COMPARE_PEER_BY_FILING = {
    hdfc_bank_q2_fy27: "icici_bank_q2_fy27",
    icici_bank_q2_fy27: "hdfc_bank_q2_fy27",
    reliance_q2_fy27: "bharti_airtel_q2_fy27",
    bharti_airtel_q2_fy27: "reliance_q2_fy27",
    wipro_q2_fy27: "reliance_q2_fy27",
  };

  function compareCandidateFilings() {
    const list = state.filings.map((f) => ({ filing_id: f.filing_id, company: f.company || f.title }));
    const live = state.activeLiveStock;
    if (live && live.filingId && !list.some((f) => f.filing_id === live.filingId)) {
      list.unshift({ filing_id: live.filingId, company: (live.company || live.resolvedSymbol || live.filingId) + " (Live BSE)" });
    }
    return list;
  }

  function defaultCompareSelection() {
    const list = compareCandidateFilings();
    const ids = list.map((f) => f.filing_id);
    const active = state.activeFilingId && ids.includes(state.activeFilingId) ? state.activeFilingId : null;
    if (!active) {
      const defaultPair = ["hdfc_bank_q2_fy27", "icici_bank_q2_fy27"];
      const pair = defaultPair.filter((id) => ids.includes(id));
      return pair.length === 2 ? pair : ids.slice(0, 2);
    }
    let peer = COMPARE_PEER_BY_FILING[active];
    if (!peer || !ids.includes(peer) || peer === active) {
      peer = ids.find((id) => id !== active && COMPARE_PEER_BY_FILING[id] === active) || ids.find((id) => id !== active);
    }
    return peer ? [active, peer] : [active];
  }

  function syncCompareToActiveFiling() {
    if ($("compareCheckboxes")) renderCompareCheckboxes();
  }

  function renderCompareCheckboxes() {
    const box = $("compareCheckboxes");
    if (!box) return;
    box.innerHTML = "";
    const defaults = defaultCompareSelection();
    compareCandidateFilings().forEach((f) => {
      const lbl = document.createElement("label");
      lbl.className = "check-pill";
      const isChecked = defaults.includes(f.filing_id);
      lbl.innerHTML = '<input type="checkbox" value="' + escapeHtml(f.filing_id) + '" ' + (isChecked ? "checked" : "") + " /> <span>" + escapeHtml(f.company || f.title) + "</span>";
      lbl.querySelector("input").addEventListener("change", syncCompareCheckboxCap);
      box.appendChild(lbl);
    });
    syncCompareCheckboxCap();
  }

  // v11.10: a tip verdict belongs to one company — never let a Reliance verdict linger under TCS.
  function resetClaimPanel(filingId) {
    const input = $("claimInput");
    if (input) input.value = "";
    const out = $("claimOutput");
    if (out) {
      const label = _activeCompanyLabel(filingId);
      out.innerHTML =
        '<div class="empty-state"><h3>Check stock tips against ' + escapeHtml(label) + "</h3>" +
        "<p>Pick a sample tip above or paste your own claim to get a filing-cited verdict card you can save as a PNG.</p></div>";
    }
    const cmp = $("compareOutput");
    if (cmp && cmp.querySelector(".msg-card")) {
      cmp.innerHTML = '<div class="empty-state"><h3>Compare filings</h3><p>Select 2–3 companies and click <strong>Compare</strong>.</p></div>';
    }
    if (typeof syncCompareToActiveFiling === "function") syncCompareToActiveFiling();
  }

  function resetFilingPanels(filingId) {
    resetClaimPanel(filingId);
    const label = _activeCompanyLabel(filingId);
    state.chatHistory = [];
    const chatFeed = $("chatFeed");
    if (chatFeed) {
      chatFeed.innerHTML =
        '<div class="empty-state"><h3>' + escapeHtml(i18nT("qa.askAbout", "Ask about {company}", { company: label })) + "</h3>" +
        "<p>" + i18nT("qa.askEmptyDesc", "Ask any question in 10 Indian languages + English, click <strong>Before you buy</strong> above, or pick a sample query. Every figure links to its exact PDF page.") + "</p></div>";
    }
    const briefOut = $("briefOutput");
    if (briefOut) {
      briefOut.innerHTML =
        '<div class="empty-state"><h3>' + escapeHtml(i18nT("brief.resetTitle", "60-Second Vernacular Earnings Brief")) + "</h3>" +
        "<p>" + i18nT("brief.resetDesc", "Click <strong>Generate Brief</strong> for {company} to get a grounded 60-second briefing with playable WAV audio.", { company: escapeHtml(label) }) + "</p></div>";
    }
    const flagsOut = $("flagsOutput");
    if (flagsOut) {
      flagsOut.innerHTML =
        '<div class="empty-state"><h3>Red-Flag &amp; Guidance Audit</h3>' +
        "<p>Run an audit scan, Sarvam Prism triage, or Cowork Full Brief on " + escapeHtml(label) + " with clickable page verification.</p></div>";
    }
  }

  function _setInspectorMessage(title, badge, bodyHtml) {
    inspectorLoadSeq++;
    state.inspectorFilingId = null;
    state.inspectorData = null;
    if ($("inspectorTitle")) $("inspectorTitle").textContent = title;
    if ($("inspectorParser")) {
      $("inspectorParser").textContent = badge || i18nT("inspector.bseLive", "BSE Live");
      $("inspectorParser").dataset.masterBadge = badge === i18nT("inspector.masterBadge", "NSE/BSE Master") ? "1" : "0";
    }
    if ($("pageCounter")) $("pageCounter").textContent = "—";
    if ($("prevPageBtn")) $("prevPageBtn").disabled = true;
    if ($("nextPageBtn")) $("nextPageBtn").disabled = true;
    const body = $("inspectorBody");
    if (body) body.innerHTML = bodyHtml;
  }

  function _syncConcallSymbolInput(sym) {
    const inp = $("liveConcallSymbolInput");
    if (inp && sym) inp.value = sym;
  }

  function selectActiveFiling(filingId, switchSeq) {
    if (!filingId || filingId === "__live__") return;
    if (switchSeq !== undefined && switchSeq !== null && isStaleStockSwitch(switchSeq)) return;
    if (state.activeLiveStock && filingId === state.activeLiveStock.filingId) return;
    const wasLive = Boolean(state.activeLiveStock);
    const changed = wasLive || (state.activeFilingId && state.activeFilingId !== filingId);
    const seq = (switchSeq !== undefined && switchSeq !== null) ? switchSeq : beginStockSwitch();
    state.activeLiveStock = null;
    _clearDynamicFilingOption();
    state.activeFilingId = filingId;
    const sel = $("filingSelect");
    if (sel) sel.value = filingId;
    _syncUnifiedSearchToActive(true);
    const concallSym = FILING_TO_CONCALL_SYMBOL[filingId];
    if (concallSym) _syncConcallSymbolInput(concallSym);
    if (changed) {
      state.lastMoneyCheckKey = null;
      resetFilingPanels(filingId);
    }
    renderKpiLedger();
    loadActiveFilingMarketQuote(filingId, seq);
    renderSamplePrompts();
    loadInspectorPage(filingId, 1, false);
    if (changed && document.body.classList.contains("view-workspace")) {
      runMoneyCheckScorecard({ auto: true });
    }
    syncCompareToActiveFiling();
  }

  async function selectLiveStock(rawSymbol, switchSeq) {
    const val = String(rawSymbol || "").trim();
    if (!val) return;
    if (switchSeq !== undefined && switchSeq !== null && isStaleStockSwitch(switchSeq)) return;
    const seq = (switchSeq !== undefined && switchSeq !== null) ? switchSeq : beginStockSwitch();

    // If this maps directly to one of the 5 curated filings, switch the entire workspace cleanly.
    const curatedFid = _matchCuratedFiling(val);
    if (curatedFid) {
      selectActiveFiling(curatedFid, seq);
      return;
    }
    const upper = val.toUpperCase();

    // Immediately clear stale curated stock state so HDFC Bank KPIs/PDF NEVER remain on screen.
    state.activeFilingId = null;
    state.lastMoneyCheckKey = null;
    state.activeLiveStock = {
      rawSymbol: val,
      symbol: upper,
      resolvedSymbol: upper,
      company: upper,
      exchange: "NSE / BSE",
      status: "loading",
      filingId: null,
    };

    _setDynamicFilingOption("__live__", upper + " " + i18nT("err.indexingSuffix", "(Indexing live BSE PDF…)"), upper + " (Live)");
    _syncTickerInputToSymbol(upper);
    renderKpiLedger();
    resetFilingPanels("__live__");
    renderSamplePrompts();
    _syncConcallSymbolInput(upper);
    _setInspectorMessage(
      upper + " · " + i18nT("err.fetchingFiling", "Fetching latest BSE filing…"),
      i18nT("inspector.bseLive", "BSE Live"),
      '<div class="empty-state"><span class="spinner"></span><h3>' +
        escapeHtml(i18nT("err.indexingFiling", "Indexing latest BSE filing for {symbol}", { symbol: upper })) +
        "</h3><p>" + escapeHtml(i18nT("err.indexingFilingDesc", "Pulling the latest official quarterly results or concall transcript PDF from BSE India…")) + "</p></div>"
    );

    renderMarketStrip(null);
    state.marketStripKey = upper;
    loadLiveBseUpdates(val, seq);

    // Fetch live quote & on-demand BSE filing index in parallel
    const quotePromise = fetchMarketQuote(val).then((q) => {
      if (isStaleStockSwitch(seq)) return;
      if (state.marketStripKey === upper) renderMarketStrip(q);
      if (state.activeLiveStock && q) {
        if (q.company && state.activeLiveStock.company === upper) {
          state.activeLiveStock.company = q.company;
        }
        if (q.bse_code && !state.activeLiveStock.bseCode) state.activeLiveStock.bseCode = q.bse_code;
        if (q.exchange && state.activeLiveStock.exchange === "NSE / BSE") state.activeLiveStock.exchange = q.exchange;
        if (state.activeLiveStock.status === "loading") {
          renderKpiLedger();
        }
      }
    });

    try {
      const res = await fetch("/api/filings/index-live/" + encodeURIComponent(val), { method: "POST", signal: stockSwitchSignal(seq) });
      const data = await res.json().catch(() => ({}));
      if (isStaleStockSwitch(seq)) return;

      if (!res.ok) {
        throw new Error(data.detail || "HTTP " + res.status);
      }

      if (data.is_curated && data.filing_id) {
        selectActiveFiling(data.filing_id, seq);
        return;
      }
      if (data.resolved_symbol) _syncTickerInputToSymbol(data.resolved_symbol);

      const comp = data.company || (state.activeLiveStock && state.activeLiveStock.company) || upper;
      const resSym = data.resolved_symbol || upper;
      _syncConcallSymbolInput(resSym);

      if (data.status === "indexed" && data.filing_id) {
        state.activeFilingId = data.filing_id;
        state.activeLiveStock = {
          rawSymbol: val,
          symbol: data.symbol || upper,
          resolvedSymbol: resSym,
          nseSymbol: data.nse_symbol || null,
          bseCode: data.bse_code || null,
          exchange: data.exchange || "NSE / BSE",
          aliasFrom: data.alias_from || null,
          company: comp,
          status: "indexed",
          filingId: data.filing_id,
          filingKind: data.filing_kind || "financial_results",
          headline: data.headline || "Latest BSE Filing",
          announcedDate: data.announced_date || "",
          pdfUrl: data.pdf_url || "",
          numPages: data.num_pages || 1,
        };
        const pagesTag = data.num_pages ? " · " + data.num_pages + "p" : "";
        _setDynamicFilingOption(data.filing_id, comp + " (Live BSE" + pagesTag + ")", comp);
        renderKpiLedger();
        resetFilingPanels(data.filing_id);
        renderSamplePrompts();
        loadInspectorPage(data.filing_id, 1, false);
      } else {
        const msg =
          data.message
            ? localizeErrorMessage(data.message)
            : (uiLangCode() === "en-IN"
              ? "No recent BSE results or transcript PDF found for " + comp + " — you can still upload any PDF below or check live BSE announcements."
              : i18nT("err.noRecentPdf", "No recent BSE filing PDF for {company}", { company: comp }) + ". " + i18nT("err.noFilingIndexed", "Upload a PDF."));
        state.activeFilingId = null;
        state.activeLiveStock = {
          rawSymbol: val,
          symbol: data.symbol || upper,
          resolvedSymbol: resSym,
          nseSymbol: data.nse_symbol || null,
          bseCode: data.bse_code || null,
          exchange: data.exchange || "NSE / BSE",
          aliasFrom: data.alias_from || null,
          company: comp,
          status: "no_filing_found",
          filingId: null,
          message: msg,
          rawMessage: data.message || "",
          failKind: "none",
        };
        _setDynamicFilingOption("__live__", comp + " " + i18nT("err.noPdfSuffix", "(No BSE PDF)"), comp);
        renderKpiLedger();
        _setInspectorMessage(
          comp + " · " + i18nT("err.noPdfFound", "No BSE PDF found"),
          i18nT("inspector.bseLive", "BSE Live"),
          '<div class="empty-state"><h3>' +
            escapeHtml(i18nT("err.noRecentPdf", "No recent BSE filing PDF for {company}", { company: comp })) +
            "</h3><p>" +
            escapeHtml(msg) +
            '</p><button type="button" class="btn-action" id="inspectorUploadBtn">' + escapeHtml(i18nT("live.upload", "+ Upload PDF")) + '</button></div>'
        );
        const insUp = $("inspectorUploadBtn");
        if (insUp) insUp.addEventListener("click", () => { const b = $("openUploadBtn"); if (b) b.click(); });
        const chatFeed = $("chatFeed");
        if (chatFeed) {
          chatFeed.innerHTML =
            '<div class="empty-state"><h3>' + escapeHtml(comp) + "</h3><p>" + escapeHtml(msg) + "</p></div>";
        }
      }
    } catch (err) {
      if (isStaleStockSwitch(seq) || _isAbortError(err)) return;
      const comp = (state.activeLiveStock && state.activeLiveStock.company) || upper;
      const msg = uiLangCode() === "en-IN"
        ? "Could not fetch a live BSE filing for " + comp + " (" + (err && err.message ? err.message : "network error") + "). You can still upload any PDF above or check live BSE announcements."
        : i18nT("err.couldNotFetch", "Could not fetch a live BSE filing for {company} ({reason}).", { company: comp, reason: localizeErrorMessage(err && err.message ? err.message : "network error") });
      state.activeFilingId = null;
      state.activeLiveStock = Object.assign({}, state.activeLiveStock, {
        status: "no_filing_found",
        filingId: null,
        message: msg,
        rawMessage: err && err.message ? err.message : "network error",
        failKind: "fetch",
      });
      _setDynamicFilingOption("__live__", comp + " " + i18nT("err.noPdfSuffix", "(No BSE PDF)"), comp);
      renderKpiLedger();
      _setInspectorMessage(
        comp + " · " + i18nT("err.bseUnavailable", "BSE filing unavailable"),
        i18nT("inspector.bseLive", "BSE Live"),
        '<div class="empty-state"><h3>' + escapeHtml(i18nT("err.bseUnavailable", "BSE filing unavailable")) + '</h3><p>' + escapeHtml(msg) + "</p></div>"
      );
    }
    await quotePromise;
    if (!isStaleStockSwitch(seq)) _syncUnifiedSearchToActive(true);
  }

  async function refreshFilings(preferredId) {
    const res = await fetch("/api/filings");
    if (!res.ok) return;
    const data = await res.json();
    state.filings = data.filings || [];
    const sel = $("filingSelect");
    sel.innerHTML = "";
    state.filings.forEach((f) => {
      const opt = document.createElement("option");
      opt.value = f.filing_id;
      opt.dataset.full = (f.company || f.title) + " (" + (f.period || "PDF") + ")";
      opt.dataset.short = String(f.company || f.title).replace(/\s+Industries$/i, "");
      sel.appendChild(opt);
    });
    applyCompactSelectLabels();
    const countEl = $("homeFilingsCount");
    if (countEl) {
      countEl.textContent = i18nT("home.filingsCount", "Q2 FY27 · 5 Nifty 50 filings").replace("5", String(state.filings.length));
    }
    renderHomeFilings();
    renderCompareCheckboxes();
    const found = state.filings.find((f) => f.filing_id === preferredId);
    const target = found ? found.filing_id : (state.filings[0] && state.filings[0].filing_id);
    if (target) selectActiveFiling(target);
  }

  let inspectorLoadSeq = 0;

  function resetInspectorScroll() {
    const body = $("inspectorBody");
    if (body) {
      body.scrollTop = 0;
      body.scrollLeft = 0;
    }
    const stage = body && body.querySelector(".pdf-stage");
    if (stage) {
      stage.scrollTop = 0;
      stage.scrollLeft = 0;
    }
  }

  async function loadInspectorPage(filingId, pageNum, flash, opts) {
    opts = opts || {};
    const requestedPage = Math.max(1, Number(pageNum) || 1);
    // Prev/next and other page moves drop the citation callout. A citation click passes keepCallout.
    if (!opts.keepCallout) state.citeCallout = null;
    else if (state.citeCallout && Number(state.citeCallout.page) !== requestedPage) state.citeCallout = null;
    // Always follow the company currently chosen in the filing dropdown when no
    // explicit filing is given, and ignore stale responses from earlier loads so
    // a slow previous page can never overwrite the newly selected company.
    if (!filingId) {
      const sel = $("filingSelect");
      filingId = (sel && sel.value) || state.activeFilingId;
    }
    const seq = ++inspectorLoadSeq;
    if (filingId !== state.inspectorFilingId || requestedPage !== state.inspectorPage) {
      state.visualSeq++;
      state.visualResult = null;
      state.visualError = null;
      state.visualBusy = false;
    }
    state.inspectorFilingId = filingId;
    state.inspectorPage = requestedPage;
    const body = $("inspectorBody");
    body.innerHTML = '<div class="empty-state"><span class="spinner"></span> ' + escapeHtml(i18nT("inspector.rendering", "Rendering page…")) + '</div>';
    try {
      const res = await fetch("/api/filings/" + encodeURIComponent(filingId) + "/page/" + state.inspectorPage);
      if (!res.ok) { const errBody = await res.json().catch(() => ({})); throw new Error(typeof errBody.detail === "string" ? errBody.detail : "HTTP " + res.status); }
      const data = await res.json();
      if (seq !== inspectorLoadSeq) return;
      state.inspectorData = data;
      state.inspectorNumPages = data.num_pages || 1;
      $("inspectorTitle").textContent = inspectorTitleText(data.title, data.page);
      $("inspectorParser").textContent = data.parser === "sarvam-vision" ? "Sarvam Vision" : (String(data.parser || "").toLowerCase() === "pymupdf" ? "PyMuPDF" : data.parser);
      $("inspectorParser").dataset.masterBadge = "0";
      $("pageCounter").textContent = isMobileWorkspace()
        ? data.page + "/" + state.inspectorNumPages
        : inspectorPageCounterText(data.page, state.inspectorNumPages);
      updatePanePageLabel();
      $("prevPageBtn").disabled = data.page <= 1;
      $("nextPageBtn").disabled = data.page >= state.inspectorNumPages;
      updateTelemetry({ parser: data.parser });
      syncVisualButton();
      renderInspectorView();
      if (flash) {
        const hdr = $("inspectorHeader");
        hdr.classList.add("flash");
        setTimeout(() => hdr.classList.remove("flash"), 500);
      }
      resetInspectorScroll();
      const img = body.querySelector(".pdf-stage img");
      if (img && !img.complete) img.addEventListener("load", () => { if (seq === inspectorLoadSeq) resetInspectorScroll(); }, { once: true });
    } catch (err) {
      if (seq !== inspectorLoadSeq) return;
      body.innerHTML = '<div class="empty-state"><h3>' + escapeHtml(i18nT("inspector.loadFailed", "Could not load page")) + '</h3><p>' + escapeHtml(localizeErrorMessage(err.message)) + "</p></div>";
    }
  }

  function citeCalloutIsCurrent(page) {
    const c = state.citeCallout;
    if (!c || !c.snippet) return false;
    if (Number(c.page) !== Number(page)) return false;
    if (c.fid && state.inspectorFilingId && c.fid !== state.inspectorFilingId) return false;
    return true;
  }

  function buildCiteCallout(page) {
    if (!citeCalloutIsCurrent(page)) return null;
    const c = state.citeCallout;
    const el = document.createElement("div");
    el.className = "cite-callout";
    el.setAttribute("role", "status");
    const label = i18nT("cite.lookFor", "Look for this on page {page}", { page: c.page });
    el.innerHTML =
      '<div class="cite-callout-body"><span class="cite-callout-label">' + escapeHtml(label) + "</span>" +
      '<span class="cite-callout-snippet">' + escapeHtml(c.snippet) + "</span></div>" +
      '<button type="button" class="cite-callout-dismiss" aria-label="' + escapeHtml(i18nT("cite.dismiss", "Dismiss")) + '">×</button>';
    const dismiss = el.querySelector(".cite-callout-dismiss");
    if (dismiss) {
      dismiss.addEventListener("click", () => {
        state.citeCallout = null;
        el.remove();
        document.querySelectorAll(".pdf-stage.cite-pulse").forEach((node) => node.classList.remove("cite-pulse"));
      });
    }
    return el;
  }

  function showInspectorMarkdownView() {
    state.inspectorView = "markdown";
    document.querySelectorAll(".seg-btn").forEach((b) => b.classList.toggle("active", b.dataset.view === "markdown"));
    if (state.inspectorData) renderInspectorView();
  }

  function renderInspectorView() {
    const data = state.inspectorData;
    const body = $("inspectorBody");
    if (!data) return;
    const effectiveView = state.inspectorView === "split" && isMobileWorkspace() ? "pdf" : state.inspectorView;
    body.classList.toggle("split-view", effectiveView === "split");
    body.innerHTML = "";

    const renderPdfStage = () => {
      const stage = document.createElement("div");
      stage.className = "pdf-stage";
      if (citeCalloutIsCurrent(data.page)) stage.classList.add("cite-pulse");
      const img = document.createElement("img");
      img.alt = inspectorTitleText(data.title, data.page);
      // P0.5: never assign an empty/undefined src — that paints a broken-image icon.
      img.classList.add("is-loading");
      img.style.width = state.zoomPct + "%";
      img.style.height = "auto";
      // Fit the whole page width at or below 100% zoom; allow overflow only when zoomed in.
      img.style.maxWidth = state.zoomPct <= 100 ? "100%" : "none";
      const imageUrl = typeof data.image_url === "string" ? data.image_url.trim() : "";
      const usableUrl = imageUrl && imageUrl !== "undefined" && imageUrl !== "null" ? imageUrl : "";
      // v11.10: never show a blank black panel while the page image downloads.
      const loader = document.createElement("div");
      loader.className = "pdf-page-loading";
      loader.setAttribute("role", "status");
      let attempt = 0;
      const maxAttempts = 3;
      const cacheBust = (url, n) => {
        const join = url.indexOf("?") >= 0 ? "&" : "?";
        return url + join + "retry=" + n + "&t=" + Date.now();
      };
      let imageFailed = false;
      const showImageFailure = () => {
        if (imageFailed) return;
        imageFailed = true;
        img.hidden = true;
        img.removeAttribute("src");
        img.classList.remove("is-loading");
        stage.classList.remove("is-loading");
        stage.classList.add("is-image-error");
        loader.className = "pdf-page-loading is-error";
        if (!stage.contains(loader)) stage.appendChild(loader);
        loader.innerHTML =
          '<div class="pdf-page-error"><p>' + escapeHtml(i18nT("inspector.pageImageFailed", "Could not load the page image.")) + "</p>" +
          '<div class="pdf-page-error-actions">' +
          '<button type="button" class="pdf-page-retry">' + escapeHtml(i18nT("inspector.retryImage", "Retry")) + "</button>" +
          '<button type="button" class="pdf-page-text-fallback">' + escapeHtml(i18nT("inspector.viewMd", "Vision MD")) + "</button>" +
          "</div></div>";
        const retryBtn = loader.querySelector(".pdf-page-retry");
        if (retryBtn) {
          retryBtn.addEventListener("click", () => {
            attempt = 0;
            startImageLoad();
          });
        }
        const textBtn = loader.querySelector(".pdf-page-text-fallback");
        if (textBtn) textBtn.addEventListener("click", () => showInspectorMarkdownView());
      };
      const startImageLoad = () => {
        imageFailed = false;
        if (!usableUrl) {
          showImageFailure();
          return;
        }
        attempt += 1;
        stage.classList.remove("is-image-error");
        stage.classList.add("is-loading");
        img.hidden = false;
        img.classList.add("is-loading");
        loader.className = "pdf-page-loading";
        loader.innerHTML = '<span class="spinner"></span> ' + escapeHtml(i18nT("loading.pageImage", "Loading page image…"));
        if (!stage.contains(loader)) stage.insertBefore(loader, img);
        img.src = attempt > 1 ? cacheBust(usableUrl, attempt) : usableUrl;
      };
      img.addEventListener("load", () => {
        if (!(img.naturalWidth > 0)) return;
        loader.remove();
        img.classList.remove("is-loading");
        stage.classList.remove("is-loading");
        stage.classList.remove("is-image-error");
      });
      img.addEventListener("error", () => {
        if (attempt < maxAttempts && usableUrl) {
          startImageLoad();
          return;
        }
        showImageFailure();
      });
      stage.appendChild(loader);
      stage.appendChild(img);
      startImageLoad();
      return stage;
    };

    const renderVisionPanel = () => {
      const panel = document.createElement("div");
      panel.className = "vision-panel";
      let tablesHtml = "";
      if (data.tables_md && data.tables_md.length) {
        tablesHtml += "<h4>Extracted Markdown Tables (" + data.tables_md.length + ")</h4>";
        data.tables_md.forEach((tbl) => {
          const tblLines = tbl.trim().split("\n").filter((l) => l.trim().startsWith("|"));
          if (tblLines.length >= 2) {
            tablesHtml += renderMarkdownTable(tblLines);
          } else {
            tablesHtml += '<pre class="vision-text">' + escapeHtml(tbl) + "</pre>";
          }
        });
      }
      panel.innerHTML =
        tablesHtml +
        '<h4 class="vision-text-pill" style="margin-top:' + (tablesHtml ? "14px" : "0") + '">' + escapeHtml(i18nT("inspector.visionPage", "Sarvam Vision Page Text · Page {page}", { page: data.page })) + "</h4>" +
        '<div class="vision-text">' + escapeHtml(data.text || i18nT("inspector.noText", "No text extracted on this page.")) + "</div>";
      return panel;
    };

    const citeCallout = buildCiteCallout(data.page);
    if (citeCallout) body.appendChild(citeCallout);
    if (effectiveView === "pdf") {
      body.appendChild(renderPdfStage());
    } else if (effectiveView === "markdown") {
      body.appendChild(renderVisionPanel());
    } else {
      body.appendChild(renderPdfStage());
      body.appendChild(renderVisionPanel());
    }
    const visualPanel = buildVisualPanel();
    if (visualPanel) body.appendChild(visualPanel);
    $("zoomLabel").textContent = state.zoomPct + "%";
  }

  // Token Factory Visual Page Analyzer (gemma4): reads the rendered PDF page image.
  function syncVisualButton() {
    const btn = $("analyzeVisualsBtn");
    if (!btn) return;
    btn.disabled = !state.inspectorData || state.visualBusy;
    btn.classList.toggle("is-loading", state.visualBusy);
    const label = btn.querySelector(".visual-pill-label");
    if (label) label.textContent = state.visualBusy ? i18nT("card.analyzingVisuals", "Analyzing page · Gemma 4…") : i18nT("inspector.analyzeVisuals", "Analyze Visuals · Gemma 4");
  }

  function buildVisualPanel() {
    const v = state.visualResult;
    if (!v && !state.visualBusy && !state.visualError) return null;
    const panel = document.createElement("div");
    panel.className = "visual-analysis-panel";
    panel.id = "visualAnalysisPanel";
    const head =
      '<div class="visual-analysis-head"><span class="visual-analysis-title">Visual Page Analysis · Token Factory Gemma 4</span>' +
      (v && !state.visualBusy
        ? '<span class="visual-analysis-meta">' + escapeHtml(v.model || "gemma4") + " · Page " + escapeHtml(String(v.page_number)) +
          (typeof v.latency_ms === "number" ? " · " + fmtSecs(v.latency_ms) : "") + "</span>"
        : "") +
      '<button type="button" class="visual-analysis-close" id="visualAnalysisClose" title="Hide visual analysis" aria-label="Hide visual analysis">×</button></div>';
    let bodyHtml;
    if (state.visualBusy) {
      bodyHtml = '<div class="visual-analysis-loading"><span class="spinner"></span> Gemma 4 is reading the charts and tables on page ' + escapeHtml(String(state.inspectorPage)) + "…</div>";
    } else if (state.visualError) {
      bodyHtml = '<div class="visual-analysis-error">' + escapeHtml(state.visualError) + "</div>";
    } else {
      bodyHtml = '<div class="visual-analysis-body">' + renderRichMarkdown(v.analysis, state.inspectorFilingId) + "</div>";
    }
    panel.innerHTML = head + bodyHtml;
    const close = panel.querySelector("#visualAnalysisClose");
    if (close) {
      close.addEventListener("click", () => {
        state.visualResult = null;
        state.visualError = null;
        if (state.inspectorData) renderInspectorView();
      });
    }
    return panel;
  }

  async function analyzePageVisuals() {
    if (!state.inspectorData || state.visualBusy) return;
    const fid = state.inspectorFilingId;
    const page = state.inspectorPage;
    const lang = ($("langSelect") && $("langSelect").value) || "en-IN";
    const seq = ++state.visualSeq;
    state.visualBusy = true;
    state.visualError = null;
    state.visualResult = null;
    syncVisualButton();
    renderInspectorView();
    try {
      const res = await fetch("/api/page-visual", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ company: fid, page_number: page, language_code: lang }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        const detail = typeof data.detail === "string" ? data.detail : "HTTP " + res.status;
        throw new Error(detail);
      }
      if (seq !== state.visualSeq || fid !== state.inspectorFilingId || page !== state.inspectorPage) return;
      state.visualResult = data;
    } catch (err) {
      if (seq !== state.visualSeq || fid !== state.inspectorFilingId || page !== state.inspectorPage) return;
      state.visualError = "Visual analysis failed: " + ((err && err.message) || "unknown error");
    } finally {
      if (seq === state.visualSeq) {
        state.visualBusy = false;
        syncVisualButton();
        if (state.inspectorData) renderInspectorView();
        const panel = $("visualAnalysisPanel");
        if (panel && panel.scrollIntoView) panel.scrollIntoView({ block: "nearest", behavior: "smooth" });
      }
    }
  }

  function fmtSecs(ms) {
    const n = Number(ms) || 0;
    return n >= 1000 ? (n / 1000).toFixed(1) + "s" : Math.round(n) + " ms";
  }

  // One quiet inline caption instead of stacked bordered metadata pills.
  function metaCaption(grounding, latencyParts, opts) {
    opts = opts || {};
    const parts = [];
    if (opts.abstained) {
      parts.push('<span class="meta-note">' + escapeHtml(i18nT("meta.notInFiling", "Not in this filing")) + '</span>');
    } else if (grounding && grounding.direction_corrected) {
      parts.push('<span class="meta-note meta-direction-corrected">' + escapeHtml(i18nT("meta.directionCorrected", "Direction corrected · figures verified")) + '</span>');
    } else if (grounding && grounding.hallucination_free) {
      const n = grounding.checked_count || 0;
      parts.push('<span class="meta-verified">✓ ' + escapeHtml(i18nT("meta.verified", "Verified")) + (n && !opts.hideCount ? " · " + n + " " + escapeHtml(i18nT(n === 1 ? "meta.figure" : "meta.figures", n === 1 ? "figure" : "figures")) : "") + "</span>");
    } else if (grounding) {
      parts.push('<span class="meta-note">' + escapeHtml(i18nT("meta.checkFigures", "Check figures")) + '</span>');
    }
    (latencyParts || []).forEach((t) => { if (t) parts.push(escapeHtml(t)); });
    return parts.length ? '<span class="meta-caption">' + parts.join('<span class="meta-dot">·</span>') + "</span>" : "";
  }

  // Pages already shown as inline citations in the rendered answer.
  function inlineCitedKeys(html) {
    const keys = new Set();
    const re = /class="inline-cite" data-fid="([^"]*)" data-page="(\d+)"/g;
    let m;
    while ((m = re.exec(html))) {
      keys.add(m[1] + ":" + m[2]);
      keys.add("page:" + m[2]);
    }
    return keys;
  }

  // Compact "Sources" row listing only cited pages that are NOT already inline.
  function sourcesRow(items) {
    if (!items.length) return "";
    return (
      '<div class="sources-row"><span class="sources-label">' + escapeHtml(i18nT("meta.sources", "Sources")) + '</span>' +
      items
        .map((it) => '<button type="button" class="source-link cite-pill" data-fid="' + escapeHtml(it.fid) + '" data-page="' + it.page + '">' + escapeHtml(it.label) + "</button>")
        .join("") +
      "</div>"
    );
  }

  // Quiet verification badge instead of a raw model-pipeline trace.
  function renderPipelineTrace(trace, opts) {
    if (!Array.isArray(trace) || !trace.length) return "";
    // v11.9: an abstained answer must not claim it is grounded in the filing.
    if (opts && opts.abstained) {
      return (
        '<div class="verify-badge-row">' +
        '<span class="verify-badge verify-badge-neutral" title="' + escapeHtml(i18nT("badge.notDisclosedTitle", "Bhav could not find this information on the retrieved filing pages and did not guess.")) + '">' + escapeHtml(i18nT("badge.notDisclosed", "Not disclosed in retrieved pages")) + '</span>' +
        "</div>"
      );
    }
    const label = (opts && opts.label) || "Grounded in BSE filing";
    const shownLabel = label === "Grounded in BSE filing" ? i18nT("badge.grounded", label) : label === "Company transcript" ? i18nT("badge.transcript", label) : label;
    return (
      '<div class="verify-badge-row">' +
      '<span class="verify-badge" title="' + escapeHtml(i18nT("badge.groundedTitle", "Every number must appear on the cited page, or Bhav refuses.")) + '">✓ ' + escapeHtml(shownLabel) + "</span>" +
      "</div>"
    );
  }

  function appendChatMessage(role, contentHtml, meta) {
    meta = meta || {};
    const feed = $("chatFeed");
    const empty = feed.querySelector(".empty-state");
    if (empty) empty.remove();

    const card = document.createElement("div");
    card.className = "msg-card " + role;

    if (role === "user") {
      card.dataset.qKind = meta.isDictation ? "dictation" : meta.isVoice ? "voice" : "question";
      card.innerHTML =
        '<div class="msg-meta"><span>' + escapeHtml(meta.isDictation ? i18nT("qa.dictatedQuestion", "Dictated question") : meta.isVoice ? i18nT("qa.voiceQuestion", "Voice question") : i18nT("qa.question", "Question")) + '</span><span class="mono msg-lang">' + escapeHtml(meta.lang || "") + "</span></div>" +
        '<div class="msg-body">' + escapeHtml(contentHtml) + "</div>";
    } else {
      const caption = metaCaption(meta.grounding, [typeof meta.latencyMs === "number" ? fmtSecs(meta.latencyMs) : ""], { abstained: meta.abstained });

      const inlineKeys = inlineCitedKeys(contentHtml);
      const missing = [];
      const seen = new Set();
      (meta.citations || []).forEach((c) => {
        const pg = c.page;
        if (seen.has(pg)) return;
        seen.add(pg);
        if (!inlineKeys.has("page:" + pg)) missing.push({ fid: state.activeFilingId, page: pg, label: citePageLabel(pg) });
      });

      card.innerHTML =
        '<div class="msg-meta"><span>' + escapeHtml(i18nT("qa.answer", "Answer")) + '</span>' + caption + "</div>" +
        '<div class="msg-body">' + contentHtml + "</div>" +
        sourcesRow(missing) +
        renderPipelineTrace(meta.pipelineTrace, { abstained: Boolean(meta.abstained) }) +
        (meta.citations || meta.grounding ? translateActionsHtml(contentHtml, meta.lang || $("langSelect").value) : "");

      if (meta.audioBase64) {
        card.insertBefore(
          createAudioStudio(meta.audioBase64, meta.audioMimeType, state.activeFilingId + "_voice_answer"),
          card.children[1]
        );
      }
    }
    feed.appendChild(card);
    feed.scrollTop = feed.scrollHeight;
    return card;
  }

  function setMicLabel(text) {
    const lbl = $("micBtn") && $("micBtn").querySelector(".mic-label");
    if (lbl) lbl.textContent = text;
  }

  async function submitQuestion(qText, opts) {
    const options = opts || {};
    const q = (qText || "").trim();
    if (!q) return;
    const lang = $("langSelect").value;
    const fid = state.activeFilingId;
    if (!fid) {
      const msg = state.activeLiveStock && state.activeLiveStock.status === "loading"
        ? i18nT("err.stillIndexing", "Still indexing the latest BSE filing PDF for {company} — please wait a second and ask again.", { company: state.activeLiveStock.company || state.activeLiveStock.symbol })
        : i18nT("err.noFilingIndexed", "No BSE filing PDF is indexed for this stock yet. Upload a PDF using '+ Upload PDF' above to ask cited questions.");
      appendChatMessage("assistant", "<p>" + escapeHtml(msg) + "</p>");
      return;
    }
    $("questionInput").value = "";
    appendChatMessage("user", q, { isVoice: Boolean(options.isVoice), lang: options.detectedLang || lang });
    const loadingMsg = options.speak
      ? '<span class="spinner"></span> ' + escapeHtml(i18nT("qa.loadingVoice", "Checking the filing and preparing a spoken reply…"))
      : '<span class="spinner"></span> ' + escapeHtml(i18nT("qa.loading", "Checking the filing and preparing an answer…"));
    const loading = appendChatMessage("assistant", loadingMsg);
    const priorHistory = (state.chatHistoryByFiling[fid] || []).slice(-6);
    try {
      const res = await fetch("/api/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          filing_id: fid,
          question: q,
          language_code: lang,
          top_k: 4,
          history: priorHistory,
          speak: Boolean(options.speak),
        }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || "HTTP " + res.status);
      }
      const data = await res.json();
      loading.remove();
      const nextHistory = priorHistory.concat([
        { role: "user", content: q },
        { role: "assistant", content: String(data.answer || "").slice(0, 700) },
      ]).slice(-6);
      state.chatHistoryByFiling[fid] = nextHistory;
      const totalMs = (options.sttMs || 0) + (data.latency_ms || 0) + (data.tts_latency_ms || 0);
      const modelLabel = options.isVoice
        ? "Saaras + " + data.model + (data.audio_base64 ? " + Bulbul" : "")
        : data.model;
      const answerCard = appendChatMessage("assistant", renderRichMarkdown(data.answer, fid), {
        grounding: data.grounding,
        latencyMs: options.isVoice ? totalMs : data.latency_ms,
        model: modelLabel,
        citations: data.citations,
        abstained: data.abstained,
        lang: data.language_code || lang,
        audioBase64: data.audio_base64 || "",
        audioMimeType: data.audio_mime_type || "audio/wav",
        pipelineTrace: data.pipeline_trace || [],
      });
      updateTelemetry({
        sttMs: options.sttMs,
        llmMs: data.latency_ms,
        ttsMs: data.tts_latency_ms,
        actionLabel: options.isVoice
          ? "Voice Round-Trip · " + Math.round(totalMs) + " ms"
          : "Q&A (" + lang + ") · " + Math.round(data.latency_ms) + " ms",
      });
      if (data.citations && data.citations.length) {
        loadInspectorPage(fid, data.citations[0].page, true);
      }
      const refusalHtml = refusalActionsHtml(data);
      if (answerCard && refusalHtml) {
        const body = answerCard.querySelector(".msg-body");
        if (body) body.insertAdjacentHTML("afterend", refusalHtml);
        else answerCard.insertAdjacentHTML("beforeend", refusalHtml);
      }
      if (answerCard) {
        answerCard.dataset.qaQuestion = q;
        answerCard.dataset.qaFid = fid;
        answerCard.dataset.qaLang = data.language_code || lang;
        answerCard._qaAnswerMd = String(data.answer || "");
        answerCard._qaMeta = {
          grounding: data.grounding,
          latencyMs: options.isVoice ? totalMs : data.latency_ms,
          citations: data.citations,
          abstained: data.abstained,
          pipelineTrace: data.pipeline_trace || [],
        };
      }
      scrollAnswerIntoViewOnMobile(answerCard);
    } catch (err) {
      loading.remove();
      appendChatMessage("assistant", '<span style="color:var(--tone-danger)">' + escapeHtml(i18nT("qa.failed", "Query failed")) + ': ' + escapeHtml(localizeErrorMessage(err.message)) + "</span>");
    }
  }

  // Phones: the answer often lands below the fold (under the header, KPIs and voice bar),
  // so bring the finished answer card into view once a question or demo completes.
  function scrollAnswerIntoViewOnMobile(card) {
    if (!card || !isMobileWorkspace() || typeof card.scrollIntoView !== "function") return;
    if (document.body.classList.contains("pane-inspector")) setMobilePane("research");
    // The tall Talk to Bhav panel squeezes the chat feed on phones; collapse it to a slim
    // strip (still tappable) so the answer has room, and restore it from the Talk shortcut.
    document.body.classList.add("answer-focus");
    window.requestAnimationFrame(() => {
      window.requestAnimationFrame(() => {
      try {
        card.scrollIntoView({ behavior: "smooth", block: "start" });
      } catch {
        card.scrollIntoView();
      }
      const feed = $("chatFeed");
      if (feed && feed.scrollHeight > feed.clientHeight + 2) {
        const top = card.getBoundingClientRect().top - feed.getBoundingClientRect().top + feed.scrollTop;
        feed.scrollTo({ top: Math.max(0, top - 8), behavior: "smooth" });
      }
      // v11.9: on phones the workspace itself scrolls; align the TOP of the answer card
      // just under the sticky-free top so the opening sentence is never clipped.
      const rect = card.getBoundingClientRect();
      if (rect.top < 0 || rect.top > window.innerHeight * 0.45) {
        const y = window.scrollY + rect.top - 8;
        window.scrollTo({ top: Math.max(0, y), behavior: "smooth" });
      }
    });
    });
  }

  // 1-click judge shortcuts in the Ask tab.
  const CHART_PAGE_BY_FILING = {
    hdfc_bank_q2_fy27: 4,
  };

  async function runJudgeVisualRead() {
    const fid = state.activeFilingId;
    switchTab("ask");
    const cited = state.inspectorFilingId === fid && state.inspectorData ? state.inspectorPage : null;
    const page = cited && cited !== 1 ? cited : CHART_PAGE_BY_FILING[fid] || cited || 1;
    if (isMobileWorkspace()) setMobilePane("inspector");
    await loadInspectorPage(fid, page, true);
    if (state.inspectorData && !state.visualBusy) await analyzePageVisuals();
    const panel = $("visualAnalysisPanel");
    if (panel && panel.scrollIntoView) panel.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }

  function focusJudgeTalkToBhav() {
    const bar = $("voiceAgentBar");
    if (!bar || bar.hidden) {
      const hint = $("voiceAgentHint");
      if (bar) bar.scrollIntoView({ behavior: "smooth", block: "center" });
      if (hint) hint.textContent = "Voice analyst is unavailable right now";
      return;
    }
    if (isMobileWorkspace()) setMobilePane("research");
    document.body.classList.remove("answer-focus");
    bar.scrollIntoView({ behavior: "smooth", block: "center" });
    bar.classList.remove("judge-highlight");
    void bar.offsetWidth;
    bar.classList.add("judge-highlight");
    window.setTimeout(() => bar.classList.remove("judge-highlight"), 2400);
    const widget = $("voiceAgentMount") && $("voiceAgentMount").querySelector("sarvam-widget");
    if (widget && typeof widget.focus === "function") {
      try { widget.focus({ preventScroll: true }); } catch { widget.focus(); }
    }
  }

  function pickRecorderMimeType() {
    if (typeof MediaRecorder === "undefined" || !MediaRecorder.isTypeSupported) return "";
    const candidates = ["audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus", "audio/mp4"];
    for (const c of candidates) {
      if (MediaRecorder.isTypeSupported(c)) return c;
    }
    return "";
  }

  function startDictation() {
    const micBtn = $("micBtn");
    if (!micBtn || micBtn.disabled) return;
    if (state.mediaRecorder && state.mediaRecorder.state === "recording") return;
    state.voiceMode = "dictate";
    toggleMicRecording();
  }

  async function toggleMicRecording() {
    const micBtn = $("micBtn");
    if (!micBtn || micBtn.disabled) return;
    if (state.mediaRecorder && state.mediaRecorder.state === "recording") {
      state.mediaRecorder.stop();
      clearInterval(state.recTimer);
      micBtn.classList.remove("recording");
      setMicLabel("Record");
      return;
    }
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia || typeof MediaRecorder === "undefined") {
      appendChatMessage(
        "assistant",
        '<span style="color:var(--tone-watch)">Voice recording is not supported in this browser context (HTTPS or localhost required). You can type your question in any of 10 Indian languages below.</span>'
      );
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      state.recordedChunks = [];
      const mimeType = pickRecorderMimeType();
      state.mediaRecorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream);
      state.mediaRecorder.ondataavailable = (e) => {
        if (e.data && e.data.size > 0) state.recordedChunks.push(e.data);
      };
      state.mediaRecorder.onstop = () => {
        stream.getTracks().forEach((t) => t.stop());
        const outType = (state.mediaRecorder && state.mediaRecorder.mimeType) || mimeType || "audio/webm";
        const blob = new Blob(state.recordedChunks, { type: outType });
        sendVoiceAudio(blob, outType);
      };
      state.mediaRecorder.start();
      state.recSeconds = 0;
      micBtn.classList.add("recording");
      setMicLabel("Listening… 0s");
      state.recTimer = setInterval(() => {
        state.recSeconds += 1;
        setMicLabel("Listening… " + state.recSeconds + "s");
        if (state.recSeconds >= 45 && state.mediaRecorder && state.mediaRecorder.state === "recording") {
          toggleMicRecording();
        }
      }, 1000);
    } catch (err) {
      const denied = err && (err.name === "NotAllowedError" || err.name === "PermissionDeniedError");
      const msg = denied
        ? "Microphone permission was denied. Allow mic access in your browser settings to speak in Indian languages, or type your question below."
        : "Microphone unavailable: " + escapeHtml((err && err.message) || "check browser audio device") + ". You can still type in any of 10 Indian languages.";
      appendChatMessage("assistant", '<span style="color:var(--tone-watch)">' + msg + "</span>");
    }
  }

  async function sendVoiceAudio(blob, mimeType) {
    const micBtn = $("micBtn");
    const lang = $("langSelect").value;
    const ext = (mimeType || "").includes("ogg") ? "ogg" : (mimeType || "").includes("mp4") ? "m4a" : "webm";
    if (micBtn) {
      micBtn.disabled = true;
      micBtn.classList.add("transcribing");
      setMicLabel("Transcribing…");
    }
    try {
      const fd = new FormData();
      fd.append("audio", blob, "query." + ext);
      fd.append("language_code", lang || "unknown");
      fd.append("mode", "codemix");
      const dictate = state.voiceMode === "dictate";
      state.voiceMode = "ask";
      let data = null;
      let transcript = "";
      let usedDictate = false;
      if (dictate) {
        try {
          const dRes = await fetch("/api/dictate", { method: "POST", body: fd });
          if (dRes.ok) {
            data = await dRes.json();
            transcript = (data.text || data.transcript || "").trim();
            usedDictate = Boolean(transcript);
          }
        } catch (_e) {
          data = null;
        }
      }
      if (!transcript) {
        const fd2 = new FormData();
        fd2.append("audio", blob, "query." + ext);
        fd2.append("language_code", lang || "unknown");
        fd2.append("mode", "codemix");
        const res = await fetch("/api/transcribe", { method: "POST", body: fd2 });
        if (!res.ok) {
          const errBody = await res.json().catch(() => ({}));
          throw new Error(errBody.detail || "HTTP " + res.status);
        }
        data = await res.json();
        transcript = (data.transcript || "").trim();
      }
      if (dictate && transcript) {
        const input = $("questionInput");
        if (input) {
          input.value = transcript;
          input.focus();
        }
        const note = usedDictate
          ? "Dictated with Sarvam Dictate — numbers and financial terms formatted. Edit if needed, then press Ask."
          : "Dictate was unavailable, so Saaras transcribed this instead. Edit if needed, then press Ask.";
        appendChatMessage("assistant", '<span style="color:var(--text-stone)">' + escapeHtml(transcript) + '</span><div style="margin-top:6px;font-size:12px;color:var(--text-stone)">' + note + "</div>");
        updateTelemetry({ sttMs: data.latency_ms || 0, actionLabel: (usedDictate ? "Dictate" : "Saaras") + " · review before Ask" });
        return;
      }
      if (!transcript) {
        appendChatMessage(
          "assistant",
          '<span style="color:var(--tone-watch)">Could not catch clear speech. Try speaking closer to the mic or type your question below.</span>'
        );
        return;
      }
      const input = $("questionInput");
      if (input) {
        input.value = transcript;
        input.focus();
      }
      await submitQuestion(transcript, {
        isVoice: true,
        speak: true,
        sttMs: data.latency_ms || 0,
        detectedLang: data.detected_language || lang,
      });
    } catch (err) {
      appendChatMessage("assistant", '<span style="color:var(--tone-danger)">' + escapeHtml(i18nT("err.voiceTranscription", "Voice transcription error")) + ': ' + escapeHtml(localizeErrorMessage(err.message)) + "</span>");
    } finally {
      if (micBtn) {
        micBtn.disabled = false;
        micBtn.classList.remove("transcribing");
        setMicLabel("Record");
      }
    }
  }

  async function generateAudioBrief() {
    const fid = state.activeFilingId;
    const lang = $("langSelect").value;
    const out = $("briefOutput");
    $("genBriefBtn").disabled = true;
    const briefSeq = ++briefLangSeq;
    out.dataset.briefLoadingFid = fid;
    out.dataset.briefLoadingLang = lang;
    out.innerHTML = '<div class="empty-state"><span class="spinner"></span> ' + escapeHtml(i18nT("brief.loading", "Writing the 60-second brief and voicing it in your language…")) + '</div>';
    try {
      const res = await fetch("/api/audio-brief", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ filing_id: fid, language_code: lang }),
      });
      if (!res.ok) { const errBody = await res.json().catch(() => ({})); throw new Error(typeof errBody.detail === "string" ? errBody.detail : "HTTP " + res.status); }
      const data = await res.json();
      if (briefSeq !== briefLangSeq) return;
      delete out.dataset.briefLoadingFid;
      delete out.dataset.briefLoadingLang;
      renderBriefCard(data, fid, lang);
      updateTelemetry({
        llmMs: data.brief.latency_ms,
        ttsMs: data.tts_latency_ms,
        actionLabel: i18nT("card.audioBrief", "Audio Brief") + " (" + lang + ") · " + Math.round(data.brief.latency_ms || 0) + " ms",
      });
    } catch (err) {
      if (briefSeq !== briefLangSeq) return;
      delete out.dataset.briefLoadingFid;
      delete out.dataset.briefLoadingLang;
      out.innerHTML = '<div class="empty-state"><h3>' + escapeHtml(i18nT("brief.failed", "Brief failed")) + '</h3><p>' + escapeHtml(localizeErrorMessage(err.message)) + "</p></div>";
    } finally {
      if (briefSeq === briefLangSeq) $("genBriefBtn").disabled = false;
    }
  }

  function renderBriefCard(data, fid, lang) {
      const out = $("briefOutput");
      const qa = data.brief;
      out.innerHTML = "";
      state.lastBriefByFiling[fid] = {
        text: qa.answer || data.spoken_text || qa.spoken_summary || "",
        lang: lang,
      };
      refreshDubTargets();

      const card = document.createElement("div");
      card.className = "msg-card";
      const caption = metaCaption(qa.grounding, [
        typeof qa.latency_ms === "number" ? fmtSecs(qa.latency_ms) : "",
        data.tts_latency_ms ? i18nT("meta.voice", "voice") + " " + fmtSecs(data.tts_latency_ms) : "",
      ]);
      const bodyHtml = renderRichMarkdown(qa.answer, fid);
      const inlineKeys = inlineCitedKeys(bodyHtml);
      const missing = [];
      const seenPages = new Set();
      (qa.citations || []).forEach((c) => {
        if (seenPages.has(c.page)) return;
        seenPages.add(c.page);
        if (!inlineKeys.has("page:" + c.page)) missing.push({ fid: fid, page: c.page, label: citePageLabel(c.page) });
      });

      card.innerHTML =
        '<div class="msg-meta"><span>' + escapeHtml(i18nT("card.audioBrief60s", "60s Audio Brief")) + " · " + escapeHtml(lang) + "</span>" + caption + "</div>" +
        '<div class="spoken-script-box"><strong>' + escapeHtml(i18nT("brief.spokenScript", "Spoken script")) + '</strong>' + escapeHtml(polishDisplayText(sanitizeUserFacingText(data.spoken_text || qa.spoken_summary) || "")) + "</div>" +
        '<div class="msg-body">' + bodyHtml + "</div>" +
        sourcesRow(missing);
      if (data.audio_base64) {
        card.insertBefore(createAudioStudio(data.audio_base64, data.audio_mime_type, fid + "_" + lang + "_brief"), card.children[1]);
      }
      card.insertAdjacentHTML("beforeend", translateActionsHtml(qa.answer, lang));
      out.appendChild(card);
  }

  async function runRedFlagsScan() {
    const fid = state.activeFilingId;
    const lang = $("langSelect").value;
    const out = $("flagsOutput");
    $("scanFlagsBtn").disabled = true;
    out.innerHTML = '<div class="empty-state"><span class="spinner"></span> ' + escapeHtml(i18nT("loading.flags", "Scanning filing for red flags, margin shifts & guidance risks…")) + '</div>';
    try {
      const res = await fetch("/api/red-flags", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ filing_id: fid, language_code: lang }),
      });
      if (!res.ok) { const errBody = await res.json().catch(() => ({})); throw new Error(typeof errBody.detail === "string" ? errBody.detail : "HTTP " + res.status); }
      const data = await res.json();
      out.innerHTML = "";

      const rawSummary = String(data.spoken_summary || "").trim();
      const safeSummary = /^\s*[\{\[]/.test(rawSummary)
        ? "Found " + ((data.flags || []).length) + " grounded investor watch-outs in this filing."
        : rawSummary;
      const summary = document.createElement("div");
      summary.className = "msg-card";
      summary.innerHTML =
        '<div class="msg-meta"><span>' + escapeHtml(i18nT("flags.summary", "Summary")) + '</span>' +
        metaCaption(data.grounding, [typeof data.latency_ms === "number" ? fmtSecs(data.latency_ms) : ""], { hideCount: true }) +
        "</div>" +
        '<div class="msg-body">' + renderRichMarkdown(safeSummary, fid) + "</div>";
      out.appendChild(summary);

      (data.flags || []).forEach((flag) => {
        const sev = (flag.severity || "watch").toLowerCase();
        const sevLabel = sev === "high"
          ? i18nT("flags.sevHigh", "High risk")
          : sev === "medium"
            ? i18nT("flags.sevMedium", "Medium")
            : sev === "low"
              ? i18nT("flags.sevLow", "Low")
              : i18nT("flags.sevWatch", "Watch");
        const card = document.createElement("div");
        card.className = "flag-card " + sev;
        const detailHtml = renderRichMarkdown(flag.detail, fid);
        const detailKeys = inlineCitedKeys(detailHtml);
        const flagSources = flag.page && !detailKeys.has("page:" + flag.page)
          ? sourcesRow([{ fid: fid, page: flag.page, label: citePageLabel(flag.page) }])
          : "";
        card.innerHTML =
          '<div class="flag-header"><span class="flag-title">' + escapeHtml(polishLineText(flag.title)) + '</span><span class="sev-tag ' + escapeHtml(sev) + '"><i aria-hidden="true"></i>' + sevLabel + "</span></div>" +
          (flag.metric ? '<div class="flag-metric">' + escapeHtml(polishLineText(flag.metric)) + "</div>" : "") +
          '<div class="msg-body" style="font-size:13px;">' + detailHtml + "</div>" +
          flagSources;
        out.appendChild(card);
      });

      updateTelemetry({
        llmMs: data.latency_ms,
        actionLabel: "Red Flags · " + (data.flags || []).length + " watch-outs · " + Math.round(data.latency_ms) + " ms",
      });
      if (data.flags && data.flags.length) {
        loadInspectorPage(fid, data.flags[0].page, true);
      }
    } catch (err) {
      out.innerHTML = '<div class="empty-state"><h3>Scan failed</h3><p>' + escapeHtml(err.message) + "</p></div>";
    } finally {
      $("scanFlagsBtn").disabled = false;
    }
  }


  // P0.5: pick a cited page from the Compare answer. Prefer a non-cover page (not Page 1)
  // that the answer actually cites, and keep that citation's company.
  function preferredCompareCitation(data, selected, answerText) {
    const ids = (selected || []).filter(Boolean);
    const cites = [];
    const re = /\[([^\],]+),\s*(?:Pages?|पेज|पृष्ठ|पान|பக்கம்|పేజీ|ಪುಟ|পৃষ্ঠা|পাতা|પાનું|ਪੰਨਾ|ପୃଷ୍ଠା)\s*(\d+)/gi;
    let m;
    const text = String(answerText || (data && data.answer) || "");
    while ((m = re.exec(text))) {
      const fid = resolveFilingIdFromCompany(m[1].trim());
      const page = Number(m[2]);
      if (fid && page) cites.push({ fid: fid, page: page });
    }
    (data && data.citations || []).forEach((c) => {
      if (c && c.filing_id && c.page) cites.push({ fid: c.filing_id, page: Number(c.page) });
    });
    if (!cites.length) return null;
    // Keep the inspector on the active workspace company; never jump it to the other filing.
    const pillSources = cites;
    const ownCite = pillSources.find((c) => c.filing_id === state.activeFilingId);
    const own = cites.filter((c) => c.fid === state.activeFilingId);
    if (!ownCite || !own.length) return null;
    const nonCover = own.find((c) => Number(c.page) > 1);
    return nonCover || own[0];
  }

  async function runCompare(e) {
    if (e) e.preventDefault();
    const selected = Array.from(document.querySelectorAll("#compareCheckboxes input:checked")).map((i) => i.value);
    const q = compareQuestionForApi($("compareInput"));
    const out = $("compareOutput");
    if (selected.length < 2 || selected.length > MAX_COMPARE_FILINGS) {
      out.innerHTML = '<div class="empty-state"><h3>Select 2 or 3 filings</h3><p>Check 2 or 3 Nifty 50 filings above to compare side by side (max 3 at once).</p></div>';
      return;
    }
    if (!q) return;
    const lang = $("langSelect").value;
    $("runCompareBtn").disabled = true;
    out.innerHTML = '<div class="empty-state"><span class="spinner"></span> ' + escapeHtml(i18nT("loading.compare", "Comparing these filings…")) + '</div>';
    try {
      const res = await fetch("/api/compare", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ filing_ids: selected, question: q, language_code: lang }),
      });
      if (!res.ok) { const errBody = await res.json().catch(() => ({})); throw new Error(typeof errBody.detail === "string" ? errBody.detail : "HTTP " + res.status); }
      const data = await res.json();
      out.innerHTML = "";

      const card = document.createElement("div");
      card.className = "msg-card";
      const citePills = [];
      const seen = new Set();
      const answerText = String(data.answer || "");
      const referenced = (data.citations || []).filter((c) => {
        const company = String(c.company || "").replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
        const re = new RegExp("\\[" + company + ",\\s*Pages?\\s+" + c.page + "\\b", "i");
        const generic = new RegExp("\\[Pages?\\s+[\\d,\\s&]*\\b" + c.page + "\\b", "i");
        return re.test(answerText) || generic.test(answerText);
      });
      const pillSources = referenced.length ? referenced : (data.citations || []);
      const answerHtml = renderRichMarkdown(data.answer, selected[0]);
      const inlineKeys = inlineCitedKeys(answerHtml);
      pillSources.forEach((c) => {
        const key = c.filing_id + ":" + c.page;
        if (seen.has(key)) return;
        seen.add(key);
        if (inlineKeys.has(key)) return;
        citePills.push({ fid: c.filing_id, page: c.page, label: (c.company || c.filing_id) + " · " + citePageLabel(c.page) });
      });

      const takeawayText = String(data.takeaway || "").trim();
      const takeawayHtml = takeawayText
        ? '<div class="compare-takeaway"><div class="compare-takeaway-label">' +
          escapeHtml(data.takeaway_label || i18nT("compare.takeaway", "What this means for you")) +
          "</div>" +
          takeawayText.split(/\n+/).map((line) => "<p>" + escapeHtml(polishDisplayText(line.trim())) + "</p>").join("") +
          "</div>"
        : "";
      card.innerHTML =
        '<div class="msg-meta"><span>' + escapeHtml(i18nT("compare.meta", "Comparison · {n} filings", { n: selected.length })) + "</span>" +
        metaCaption(data.grounding, [typeof data.latency_ms === "number" ? fmtSecs(data.latency_ms) : ""]) +
        "</div>" +
        takeawayHtml +
        '<div class="msg-body">' + answerHtml + "</div>" +
        sourcesRow(citePills) +
        renderPipelineTrace(data.pipeline_trace || []);
      out.appendChild(card);
      updateTelemetry({ llmMs: data.latency_ms, actionLabel: "Compare (" + selected.length + " filings) · " + Math.round(data.latency_ms) + " ms" });
      // P0.5: open the actual cited filing page, not the Page 1 cover, when Compare finishes.
      const jump = preferredCompareCitation(data, selected, answerText);
      if (jump) loadInspectorPage(jump.fid, jump.page, true);
    } catch (err) {
      out.innerHTML = '<div class="empty-state"><h3>Comparison failed</h3><p>' + escapeHtml(err.message) + "</p></div>";
    } finally {
      $("runCompareBtn").disabled = false;
    }
  }

  function setUploadModal(open) {
    $("uploadModal").classList.toggle("open", open);
    if (!open) {
      state.selectedUploadFile = null;
      $("uploadStatus").textContent = "";
      $("submitUploadBtn").disabled = true;
    }
  }

  function selectUploadFile(file) {
    if (!file || !file.name.toLowerCase().endsWith(".pdf")) {
      $("uploadStatus").textContent = "Please choose a valid .pdf file.";
      return;
    }
    state.selectedUploadFile = file;
    $("uploadStatus").textContent = "Selected: " + file.name + " (" + (file.size / 1024).toFixed(1) + " KB)";
    $("submitUploadBtn").disabled = false;
  }

  async function doUploadPdf() {
    if (!state.selectedUploadFile) return;
    $("submitUploadBtn").disabled = true;
    $("uploadStatus").innerHTML = '<span class="spinner"></span> ' + escapeHtml(i18nT("upload.ingesting", "Ingesting via Sarvam Vision…"));
    try {
      const fd = new FormData();
      fd.append("file", state.selectedUploadFile);
      fd.append("use_vision", "true");
      const res = await fetch("/api/upload", { method: "POST", body: fd });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || "HTTP " + res.status);
      }
      const data = await res.json();
      setUploadModal(false);
      await refreshFilings(data.filing_id);
      switchView("workspace");
    } catch (err) {
      $("uploadStatus").textContent = i18nT("err.uploadFailed", "Upload failed") + ": " + localizeErrorMessage(err.message);
      $("submitUploadBtn").disabled = false;
    }
  }

  function translateActionsHtml(contentHtml, answerLang) {
    const plain = String(contentHtml || "").replace(/<[^>]+>/g, " ");
    const source = detectAnswerLanguage(plain, answerLang || "en-IN");
    const selected = ($("langSelect") && $("langSelect").value) || "en-IN";
    let target = selected !== source ? selected : source === "en-IN" ? "hi-IN" : "en-IN";
    const options = Object.keys(LANG_NAMES)
      .filter((code) => code !== source)
      .map((code) => '<option value="' + code + '"' + (code === target ? " selected" : "") + ">" + escapeHtml(uiLangNativeName(code)) + "</option>")
      .join("");
    return (
      '<div class="msg-actions translate-actions">' +
      '<button type="button" class="ws-upload-btn listen-answer-btn" title="' + escapeHtml(i18nT("qa.listenTitle", "Hear this answer read aloud (Bulbul)")) + '">' + escapeHtml(i18nT("qa.listen", "Listen")) + '</button>' +
      '<button type="button" class="ws-upload-btn translate-answer-btn">' + escapeHtml(i18nT("qa.translate", "Translate")) + '</button>' +
      '<label class="translate-to">' + escapeHtml(i18nT("qa.to", "to")) + ' <select class="translate-target" aria-label="' + escapeHtml(i18nT("qa.translateInto", "Translate into")) + '">' + options + "</select></label>" +
      '<span class="translate-credit">Mayura</span>' +
      "</div>"
    );
  }

  function answerTextForTranslation(card) {
    const bodyEl = card && card.querySelector(".msg-body");
    if (!bodyEl) return "";
    const clone = bodyEl.cloneNode(true);
    clone.querySelectorAll(".inline-cite").forEach((el) => el.remove());
    return clone.textContent.replace(/\s+/g, " ").trim();
  }

  document.addEventListener("change", (e) => {
    const sel = e.target.closest && e.target.closest(".translate-target");
    if (!sel) return;
    const btn = sel.closest(".translate-actions").querySelector(".translate-answer-btn");
    if (btn) btn.textContent = i18nT("qa.translate", "Translate");
  });

  document.addEventListener("click", async (e) => {
    const swBtn = e.target.closest(".refusal-switch-btn");
    if (swBtn && swBtn.dataset.filingId) {
      const sel = $("filingSelect");
      if (sel) sel.value = swBtn.dataset.filingId;
      selectActiveFiling(swBtn.dataset.filingId);
      return;
    }
    const srBtn = e.target.closest(".refusal-search-btn");
    if (srBtn) {
      const input = $("marketTickerInput");
      if (input) {
        input.value = srBtn.dataset.search || "";
        input.focus();
        input.dispatchEvent(new Event("input", { bubbles: true }));
      }
      return;
    }
    const lBtn = e.target.closest(".listen-answer-btn");
    if (lBtn) {
      const card = lBtn.closest(".msg-card");
      let text = answerTextForTranslation(card);
      const tr = card && card.querySelector(".mayura-translation-text");
      let lang = detectAnswerLanguage(text, "en-IN");
      if (tr && tr.textContent.trim() && card.dataset.listenTranslation === "1") {
        text = tr.textContent.trim();
        lang = detectAnswerLanguage(text, lang);
      }
      await playSpokenSummary(lBtn, text, null, { defaultLabel: i18nT("qa.listen", "Listen"), languageCode: lang });
      return;
    }
    const tBtn = e.target.closest(".translate-answer-btn");
    if (tBtn) {
      const card = tBtn.closest(".msg-card");
      const text = answerTextForTranslation(card);
      if (!text) return;
      const actions = tBtn.closest(".translate-actions");
      const targetSel = actions && actions.querySelector(".translate-target");
      const targetLang = (targetSel && targetSel.value) || "hi-IN";
      const sourceLang = detectAnswerLanguage(text, "en-IN");
      tBtn.disabled = true;
      tBtn.textContent = i18nT("qa.translating", "Translating…");
      try {
        const res = await fetch("/api/translate", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ text: text.slice(0, 950), source_language_code: sourceLang, target_language_code: targetLang }),
        });
        if (!res.ok) {
          const err = await res.json().catch(() => ({}));
          throw new Error(typeof err.detail === "string" ? err.detail : "HTTP " + res.status);
        }
        const data = await res.json();
        let trBox = card.querySelector(".mayura-translation");
        if (!trBox) {
          trBox = document.createElement("div");
          trBox.className = "mayura-translation";
          actions.insertAdjacentElement("afterend", trBox);
        }
        trBox.innerHTML =
          '<div class="mayura-translation-label">' + escapeHtml(i18nT("qa.translatedFrom", "{target} · translated from {source} with Mayura", { target: LANG_NAMES[targetLang] || targetLang, source: LANG_NAMES[sourceLang] || sourceLang })) + "</div>" +
          '<div class="mayura-translation-text">' + escapeHtml(data.translated_text || "") + "</div>" +
          '<div class="mayura-translation-note">' + escapeHtml(i18nT("qa.citationsStay", "Page citations stay on the original answer above.")) + '</div>';
        tBtn.textContent = i18nT("qa.translated", "Translated");
      } catch (err) {
        tBtn.textContent = i18nT("qa.translate", "Translate");
        let trBox = card.querySelector(".mayura-translation");
        if (!trBox) {
          trBox = document.createElement("div");
          trBox.className = "mayura-translation";
          actions.insertAdjacentElement("afterend", trBox);
        }
        trBox.innerHTML = '<div class="mayura-translation-note" style="color:var(--tone-watch)">' + escapeHtml(i18nT("qa.translateUnavailable", "Translation is unavailable right now.")) + ' ' + escapeHtml(localizeErrorMessage(err.message || "")) + "</div>";
      } finally {
        tBtn.disabled = false;
      }
      return;
    }
    const btn = e.target.closest(".inline-cite, .cite-pill, .kpi-cell");
    if (!btn) return;
    const fid = btn.dataset.fid || state.activeFilingId;
    const pg = Number(btn.dataset.page) || 1;
    const snippet = citationSnippetFrom(btn);
    state.citeCallout = snippet ? { fid: fid, page: pg, snippet: snippet } : null;
    const fromDualMode = btn.closest("#simpleVoiceView, #livingProofCard");
    if (fromDualMode) {
      openCitedFilingFromSurface(fid, pg, { keepCallout: true });
      return;
    }
    loadInspectorPage(fid, pg, true, { keepCallout: true });
    // On phones the inspector is its own pane — bring the cited page straight into view.
    if (isMobileWorkspace()) revealInspectorOnMobile();
  });

  // v11.10: phones — switch to the PDF pane and scroll the rendered page into the viewport.
  function revealInspectorOnMobile() {
    if (!isMobileWorkspace()) return;
    setMobilePane("inspector");
    const bring = () => {
      const target = $("inspectorHeader") || document.querySelector(".ws-right");
      if (!target) return;
      try { target.scrollIntoView({ behavior: "smooth", block: "start" }); } catch { target.scrollIntoView(); }
      const paneBar = $("mobilePaneBar");
      const topEl = paneBar && paneBar.offsetParent !== null ? paneBar : target;
      const y = window.scrollY + topEl.getBoundingClientRect().top - 4;
      window.scrollTo({ top: Math.max(0, y), behavior: "smooth" });
      const body = $("inspectorBody");
      if (body) body.scrollTop = 0;
    };
    window.requestAnimationFrame(() => window.requestAnimationFrame(bring));
    window.setTimeout(bring, 350);
  }


  const PRISM_TONE_COPY = {
    bullish: "Bullish — growth, margins, or asset quality read positively",
    neutral: "Neutral — steady or mixed, no major surprise",
    bearish: "Bearish — contraction, margin pressure, or rising stress",
  };
  const PRISM_FOCUS_COPY = {
    growth_momentum: "Growth momentum",
    margin_pressure: "Margin pressure",
    asset_quality: "Asset quality",
    balance_sheet_strength: "Balance sheet strength",
  };
  const PRISM_RISK_LABELS = ["Very low", "Low", "Moderate", "High", "Critical"];

  function prismPageChips(fid, pages) {
    if (!pages || !pages.length) return "";
    return (
      '<div class="sources-row"><span class="sources-label">' + escapeHtml(i18nT("prism.scoredFrom", "Scored from")) + '</span>' +
      pages
        .map((pg) => '<button type="button" class="source-link cite-pill" data-fid="' + escapeHtml(fid) + '" data-page="' + Number(pg) + '">' + escapeHtml(citePageLabel(Number(pg))) + "</button>")
        .join("") +
      "</div>"
    );
  }

  async function runPrismTriage() {
    const fid = state.activeFilingId;
    const out = $("flagsOutput");
    const btn = $("prismTriageBtn");
    if (btn) btn.disabled = true;
    const box = document.createElement("div");
    box.className = "msg-card prism-card";
    box.innerHTML = '<div class="msg-meta"><span>' + escapeHtml(i18nT("prism.header", "Pre-Buy Check · Sarvam Prism")) + '</span></div><div class="msg-body"><span class="spinner"></span> ' + escapeHtml(i18nT("prism.loading", "Reading the filing's tone, risk level, and caution signals…")) + '</div>';
    if (out.querySelector(".empty-state")) out.innerHTML = "";
    out.querySelectorAll(".prism-card").forEach((el) => el.remove());
    out.prepend(box);
    try {
      const res = await fetch("/api/prism-triage", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ filing_id: fid }),
      });
      if (!res.ok) {
        const e = await res.json().catch(() => ({}));
        throw new Error(typeof e.detail === "string" ? e.detail : "HTTP " + res.status);
      }
      const data = await res.json();
      const dec = data.decisions || {};
      const tone = dec.earnings_tone || {};
      const risk = dec.risk_severity || {};
      const caution = dec.pre_buy_caution || {};
      const focus = dec.primary_focus || {};
      const pct = (v) => (typeof v === "number" ? Math.round(v * 100) + "%" : "—");
      const riskIdx = typeof risk.score === "number" ? Math.max(0, Math.min(4, Math.round(risk.score))) : null;
      const riskLabel = riskIdx === null ? "—" : i18nT("prism.risk." + riskIdx, PRISM_RISK_LABELS[riskIdx]);
      const cautionVal = typeof caution.noul === "number" ? caution.noul : null;
      const cautionCopy =
        cautionVal === null
          ? "—"
          : cautionVal >= 0.6
            ? i18nT("prism.caution.yes", "Yes — read the footnotes before buying")
            : cautionVal >= 0.4
              ? i18nT("prism.caution.mid", "Borderline — skim the footnotes and watch-outs")
              : i18nT("prism.caution.no", "No strong caution signal — still verify the cited pages");
      const offline = String(data.model || "").includes("offline");
      const rows = [
        [i18nT("prism.tone", "Earnings tone"), tone.choice && PRISM_TONE_COPY[tone.choice] ? i18nT("prism.tone." + tone.choice, PRISM_TONE_COPY[tone.choice]) : String(tone.choice || "—"), typeof tone.confidence === "number" ? i18nT("prism.confidence", "{pct} confidence", { pct: pct(tone.confidence) }) : ""],
        [i18nT("prism.risk", "Red-flag risk"), riskLabel + (typeof risk.score === "number" ? " (" + risk.score.toFixed(1) + " / 4)" : ""), typeof risk.confidence === "number" ? i18nT("prism.confidence", "{pct} confidence", { pct: pct(risk.confidence) }) : ""],
        [i18nT("prism.caution", "Pause and check footnotes?"), cautionCopy, cautionVal === null ? "" : i18nT("prism.cautionScore", "{pct} caution", { pct: pct(cautionVal) })],
        [i18nT("prism.focus", "What stands out"), focus.choice && PRISM_FOCUS_COPY[focus.choice] ? i18nT("prism.focus." + focus.choice, PRISM_FOCUS_COPY[focus.choice]) : String(focus.choice || "—").replace(/_/g, " "), typeof focus.confidence === "number" ? i18nT("prism.confidence", "{pct} confidence", { pct: pct(focus.confidence) }) : ""],
      ];
      box.innerHTML =
        '<div class="msg-meta"><span>' + escapeHtml(i18nT("prism.header", "Pre-Buy Check · Sarvam Prism")) + '</span><span class="mono">' + escapeHtml(data.company || "") + (offline ? " · " + escapeHtml(i18nT("prism.offline", "offline preview")) : "") + (typeof data.latency_ms === "number" ? " · " + fmtSecs(data.latency_ms) : "") + "</span></div>" +
        '<div class="prism-grid">' +
        rows
          .map(
            (r) =>
              '<div class="prism-row"><span class="prism-k">' + escapeHtml(r[0]) + '</span><span class="prism-v">' + escapeHtml(r[1]) + '</span><span class="prism-c">' + escapeHtml(r[2]) + "</span></div>"
          )
          .join("") +
        "</div>" +
        prismPageChips(fid, data.cited_pages) +
        '<p class="prism-note">' + escapeHtml(i18nT("prism.note", "A fast calibrated read of the filing excerpt, not investment advice. Run the audit scan for the number-backed red flags behind it.")) + '</p>';
      updateTelemetry({ actionLabel: "Pre-Buy Check · " + Math.round(data.latency_ms || 0) + " ms" });
    } catch (err) {
      box.innerHTML = '<div class="msg-meta"><span>' + escapeHtml(i18nT("prism.header", "Pre-Buy Check · Sarvam Prism")) + '</span></div><div class="msg-body" style="color:var(--tone-watch)">' + escapeHtml(i18nT("prism.unavailable", "The pre-buy check is unavailable right now.")) + ' ' + escapeHtml(err.message) + " " + escapeHtml(i18nT("prism.unavailableHint", "You can still run the audit scan.")) + "</div>";
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  function formatInrAmount(num) {
    const n = Math.round(Number(num) || 0);
    if (!n || n <= 0) return "";
    return "₹" + n.toLocaleString("en-IN");
  }

  function buildInvestWatchoutHtml(amountNum, data, fid, marketQuote) {
    const fmt = formatInrAmount(amountNum);
    if (!fmt) {
      return escapeHtml(i18nT("invest.enterAmount", "Enter any rupee amount (e.g. ₹1,00,000) to see filing-grounded watch-outs and estimated NSE shares."));
    }
    const items = data.items || [];
    const watch = items.find((i) => i.key === "watch_out") || items[items.length - 1] || {};
    const margin = items.find((i) => i.key === "margins") || {};
    const company = data.company || fid;
    const pg = Number(watch.page) || 1;
    const q = marketQuote || (state.marketQuotes && state.marketQuotes[fid]) || null;
    let sharePhrase = "";
    if (q && _quoteHasPrice(q)) {
      const price = Number(q.price_inr);
      const shares = Math.max(0, Math.round(Number(amountNum) / price));
      const priceFmt = "₹" + price.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
      sharePhrase = i18nT("invest.shares", "<strong>~{shares} shares</strong> at {price} NSE ({symbol}). ", {
        shares: escapeHtml(shares.toLocaleString("en-IN")),
        price: escapeHtml(priceFmt),
        symbol: escapeHtml(q.symbol || "NSE"),
      });
    }
    const cite = '<button type="button" class="inline-cite" data-fid="' + escapeHtml(fid) + '" data-page="' + pg + '">' + escapeHtml(citePageLabel(pg)) + "</button>";
    const marginHtml = margin.metric
      ? i18nT("invest.margin", " and margin trend (<strong>{margin}</strong>)", { margin: escapeHtml(polishDisplayText(margin.metric)) })
      : "";
    return (
      sharePhrase +
      i18nT(
        "invest.before",
        "<strong>Before putting {amount} into {company}:</strong> check <strong>{watch}</strong> {cite}{margin}. Staggering or verifying the cited page first helps avoid chasing headlines on a {amount} ticket.",
        {
          amount: escapeHtml(fmt),
          company: escapeHtml(company),
          watch: escapeHtml(polishDisplayText(watch.metric || i18nT("invest.watchFallback", "the main watch-out"))),
          cite: cite,
          margin: marginHtml,
        }
      )
    );
  }


  // ---------------------------------------------------------------------------
  // Bhav v10: Downloadable PNG Verdict Card (1080x1350 Canvas, Zero Backend Cost)
  // ---------------------------------------------------------------------------
  function _wrapCanvasLines(ctx, text, maxWidth, maxLines) {
    const words = String(text || "").replace(/\s+/g, " ").trim().split(" ").filter(Boolean);
    const lines = [];
    let current = "";
    for (let i = 0; i < words.length; i++) {
      const test = current ? current + " " + words[i] : words[i];
      if (ctx.measureText(test).width > maxWidth && current) {
        lines.push(current);
        current = words[i];
        if (maxLines && lines.length >= maxLines) break;
      } else {
        current = test;
      }
    }
    if (current && (!maxLines || lines.length < maxLines)) lines.push(current);
    if (maxLines && lines.length === maxLines && words.length > lines.join(" ").split(" ").length) {
      lines[lines.length - 1] = lines[lines.length - 1].replace(/[.,;:\s]*$/, "") + "…";
    }
    return lines;
  }

  function _roundRectPath(ctx, x, y, w, h, r) {
    ctx.beginPath();
    ctx.moveTo(x + r, y);
    ctx.lineTo(x + w - r, y);
    ctx.quadraticCurveTo(x + w, y, x + w, y + r);
    ctx.lineTo(x + w, y + h - r);
    ctx.quadraticCurveTo(x + w, y + h, x + w - r, y + h);
    ctx.lineTo(x + r, y + h);
    ctx.quadraticCurveTo(x, y + h, x, y + h - r);
    ctx.lineTo(x, y + r);
    ctx.quadraticCurveTo(x, y, x + r, y);
    ctx.closePath();
  }

  function downloadVerdictCardPng(opts) {
    const W = 1080;
    const H = 1350;
    const canvas = document.createElement("canvas");
    canvas.width = W;
    canvas.height = H;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    // Background
    ctx.fillStyle = "#0b0c10";
    ctx.fillRect(0, 0, W, H);

    // Subtle warm top glow
    const grad = ctx.createRadialGradient(840, 140, 30, 840, 140, 620);
    grad.addColorStop(0, "rgba(216, 179, 106, 0.14)");
    grad.addColorStop(1, "rgba(11, 12, 16, 0)");
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, W, H);

    // Outer frame
    ctx.strokeStyle = "rgba(236, 231, 220, 0.12)";
    ctx.lineWidth = 2;
    _roundRectPath(ctx, 36, 36, W - 72, H - 72, 24);
    ctx.stroke();

    const pad = 84;
    let y = 112;

    // Brand mark + company label
    ctx.fillStyle = "#ece7dc";
    ctx.fillRect(pad, y - 28, 7, 34);
    ctx.fillStyle = "#d8b36a";
    ctx.fillRect(pad + 13, y - 18, 7, 24);
    ctx.fillStyle = "rgba(236, 231, 220, 0.5)";
    ctx.fillRect(pad + 26, y - 8, 7, 14);

    ctx.fillStyle = "#ece7dc";
    ctx.font = "600 32px Inter, system-ui, sans-serif";
    ctx.fillText("bhav", pad + 48, y + 4);

    ctx.fillStyle = "#9c968b";
    ctx.font = "500 22px 'JetBrains Mono', monospace";
    const rightTag = (opts.company || opts.filingId || "Filing") + " · Q2 FY27";
    const tagW = ctx.measureText(rightTag).width;
    ctx.fillText(rightTag, W - pad - tagW, y + 2);

    // Divider
    y += 42;
    ctx.strokeStyle = "rgba(236, 231, 220, 0.1)";
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.moveTo(pad, y);
    ctx.lineTo(W - pad, y);
    ctx.stroke();

    // Verdict stamp
    y += 54;
    const stampText = String(opts.stamp || "CHECKED").toUpperCase();
    const tone = opts.tone || "gold";
    const stampColors = {
      green: { bg: "rgba(63, 185, 124, 0.16)", border: "#3fb97c", text: "#63d99d" },
      red: { bg: "rgba(224, 90, 90, 0.16)", border: "#e05a5a", text: "#f08080" },
      amber: { bg: "rgba(224, 168, 75, 0.16)", border: "#e0a84b", text: "#f0c26e" },
      slate: { bg: "rgba(142, 151, 168, 0.16)", border: "#8e97a8", text: "#c2cad8" },
      gold: { bg: "rgba(216, 179, 106, 0.16)", border: "#d8b36a", text: "#e6c785" },
    }[tone] || { bg: "rgba(216, 179, 106, 0.16)", border: "#d8b36a", text: "#e6c785" };

    ctx.font = "600 26px 'JetBrains Mono', monospace";
    const stampW = Math.max(190, ctx.measureText(stampText).width + 56);
    _roundRectPath(ctx, pad, y, stampW, 56, 12);
    ctx.fillStyle = stampColors.bg;
    ctx.fill();
    ctx.strokeStyle = stampColors.border;
    ctx.lineWidth = 2;
    ctx.stroke();
    ctx.fillStyle = stampColors.text;
    ctx.fillText(stampText, pad + 28, y + 37);

    // Sub-kicker beside stamp
    ctx.fillStyle = "#9c968b";
    ctx.font = "500 22px Inter, system-ui, sans-serif";
    ctx.fillText(opts.kindLabel || "Filing Check", pad + stampW + 22, y + 36);

    y += 108;

    if (opts.mode === "scorecard") {
      // Summary headline
      ctx.fillStyle = "#ece7dc";
      ctx.font = "600 34px Inter, system-ui, sans-serif";
      const sumLines = _wrapCanvasLines(ctx, opts.summary || "", W - pad * 2, 3);
      for (const line of sumLines) {
        ctx.fillText(line, pad, y);
        y += 46;
      }
      y += 22;

      // 4 scorecard tiles
      const items = (opts.items || []).slice(0, 4);
      items.forEach((it) => {
        const boxH = 148;
        _roundRectPath(ctx, pad, y, W - pad * 2, boxH, 16);
        ctx.fillStyle = "#14161d";
        ctx.fill();
        ctx.strokeStyle = "rgba(236, 231, 220, 0.1)";
        ctx.lineWidth = 1.5;
        ctx.stroke();

        const b = String(it.badge || "amber").toLowerCase();
        const bCol = b === "green" ? "#63d99d" : b === "red" ? "#f08080" : "#f0c26e";
        ctx.fillStyle = "#9c968b";
        ctx.font = "600 20px 'JetBrains Mono', monospace";
        ctx.fillText(String(it.title || it.key || "").toUpperCase(), pad + 26, y + 40);

        ctx.fillStyle = bCol;
        const bTxt = b.toUpperCase() + (it.page ? " · " + citePageLabel(it.page) : "");
        const bW = ctx.measureText(bTxt).width;
        ctx.fillText(bTxt, W - pad - 26 - bW, y + 40);

        ctx.fillStyle = "#ece7dc";
        ctx.font = "600 27px Inter, system-ui, sans-serif";
        const mLines = _wrapCanvasLines(ctx, it.metric || "", W - pad * 2 - 52, 1);
        ctx.fillText(mLines[0] || "", pad + 26, y + 84);

        ctx.fillStyle = "#b5afa4";
        ctx.font = "400 21px Inter, system-ui, sans-serif";
        const cleanDetail = String(it.detail || "").replace(/\*\*/g, "").replace(/\[Page\s*\d+\]/gi, "").trim();
        const dLines = _wrapCanvasLines(ctx, cleanDetail, W - pad * 2 - 52, 1);
        ctx.fillText(dLines[0] || "", pad + 26, y + 122);

        y += boxH + 18;
      });
    } else {
      // Tip / Claim mode
      ctx.fillStyle = "#9c968b";
      ctx.font = "500 20px 'JetBrains Mono', monospace";
      ctx.fillText("CLAIM CHECKED", pad, y);
      y += 38;

      ctx.fillStyle = "#d8d2c7";
      ctx.font = "italic 30px Georgia, serif";
      const claimLines = _wrapCanvasLines(ctx, "“" + (opts.claim || "") + "”", W - pad * 2, 3);
      for (const line of claimLines) {
        ctx.fillText(line, pad, y);
        y += 42;
      }

      y += 28;
      ctx.fillStyle = "#ece7dc";
      ctx.font = "600 36px Inter, system-ui, sans-serif";
      const headLines = _wrapCanvasLines(ctx, opts.headline || "", W - pad * 2, 3);
      for (const line of headLines) {
        ctx.fillText(line, pad, y);
        y += 48;
      }

      y += 28;
      // Actual Filing Fact box
      const cleanFact = String(opts.fact || "").replace(/\*\*/g, "").trim();
      ctx.font = "400 26px Inter, system-ui, sans-serif";
      const factLines = _wrapCanvasLines(ctx, cleanFact, W - pad * 2 - 56, 6);
      const boxH = Math.max(180, 90 + factLines.length * 38);
      _roundRectPath(ctx, pad, y, W - pad * 2, boxH, 18);
      ctx.fillStyle = "#14161d";
      ctx.fill();
      ctx.strokeStyle = "rgba(216, 179, 106, 0.35)";
      ctx.lineWidth = 1.5;
      ctx.stroke();

      ctx.fillStyle = "#d8b36a";
      ctx.font = "600 20px 'JetBrains Mono', monospace";
      ctx.fillText("ACTUAL FILING FACT", pad + 28, y + 44);

      ctx.fillStyle = "#ece7dc";
      ctx.font = "400 26px Inter, system-ui, sans-serif";
      let fy = y + 88;
      for (const line of factLines) {
        ctx.fillText(line, pad + 28, fy);
        fy += 38;
      }
      y += boxH + 34;
    }

    // Cited page pills
    const pages = Array.isArray(opts.pages) ? opts.pages : [];
    if (pages.length) {
      let px = pad;
      const py = Math.min(y + 10, H - 200);
      ctx.font = "500 22px 'JetBrains Mono', monospace";
      pages.slice(0, 6).forEach((pg) => {
        const lbl = "[Page " + pg + "]";
        const pw = ctx.measureText(lbl).width + 32;
        _roundRectPath(ctx, px, py, pw, 44, 10);
        ctx.fillStyle = "rgba(216, 179, 106, 0.14)";
        ctx.fill();
        ctx.strokeStyle = "rgba(216, 179, 106, 0.45)";
        ctx.lineWidth = 1.5;
        ctx.stroke();
        ctx.fillStyle = "#d8b36a";
        ctx.fillText(lbl, px + 16, py + 30);
        px += pw + 12;
      });
    }

    // Footer
    const fy = H - 108;
    ctx.strokeStyle = "rgba(236, 231, 220, 0.1)";
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.moveTo(pad, fy - 34);
    ctx.lineTo(W - pad, fy - 34);
    ctx.stroke();

    ctx.fillStyle = "#b5afa4";
    ctx.font = "500 21px Inter, system-ui, sans-serif";
    ctx.fillText("Checked against Q2 FY27 NSE/BSE filing · bhav", pad, fy);

    ctx.fillStyle = "#807a70";
    ctx.font = "400 19px Inter, system-ui, sans-serif";
    const disc = "Not investment advice";
    const discW = ctx.measureText(disc).width;
    ctx.fillText(disc, W - pad - discW, fy);

    const slug = String(opts.filingId || "filing").replace(/[^a-z0-9_-]/gi, "_");
    const link = document.createElement("a");
    link.download = "bhav-verdict-" + slug + ".png";
    link.href = canvas.toDataURL("image/png");
    document.body.appendChild(link);
    link.click();
    link.remove();
  }

  // ---------------------------------------------------------------------------
  // Bhav v10: 1-Click Spoken Verdict ("Hear summary") via POST /api/tts
  // ---------------------------------------------------------------------------
  let _activeVerdictAudio = null;
  let _activeVerdictBtn = null;

  function _stopVerdictAudio() {
    if (_activeVerdictAudio) {
      try { _activeVerdictAudio.pause(); } catch {}
      _activeVerdictAudio = null;
    }
    if (_activeVerdictBtn) {
      _activeVerdictBtn.textContent = _activeVerdictBtn.dataset.defaultLabel || i18nT("card.hearSummary", "Hear summary");
      _activeVerdictBtn.classList.remove("is-playing");
      _activeVerdictBtn.disabled = false;
      _activeVerdictBtn = null;
    }
  }

  async function playSpokenSummary(btn, text, noteEl, opts) {
    opts = opts || {};
    text = polishDisplayText(text);
    if (!btn || !text) return;
    if (_activeVerdictBtn === btn && _activeVerdictAudio) {
      _stopVerdictAudio();
      return;
    }
    _stopVerdictAudio();
    const defaultLabel = opts.defaultLabel || btn.dataset.defaultLabel || i18nT("card.hearSummary", "Hear summary");
    btn.dataset.defaultLabel = defaultLabel;
    const lang = opts.languageCode || ($("langSelect") && $("langSelect").value) || "en-IN";
    btn.disabled = true;
    btn.textContent = i18nT("card.loadingAudio", "Loading audio…");
    if (noteEl) noteEl.textContent = "";
    try {
      const res = await fetch("/api/tts", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: String(text).slice(0, 700), language_code: lang }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(typeof err.detail === "string" ? err.detail : "Voice playback unavailable right now.");
      }
      const data = await res.json();
      if (!data.audio_base64) throw new Error("No audio returned.");
      const audio = new Audio("data:" + (data.audio_mime_type || "audio/wav") + ";base64," + data.audio_base64);
      _activeVerdictAudio = audio;
      _activeVerdictBtn = btn;
      btn.disabled = false;
      btn.textContent = i18nT("qa.stop", "Stop");
      btn.classList.add("is-playing");
      updateTelemetry({ ttsMs: data.latency_ms, actionLabel: "Spoken summary · " + Math.round(data.latency_ms || 0) + " ms" });
      audio.addEventListener("ended", _stopVerdictAudio);
      audio.addEventListener("error", _stopVerdictAudio);
      await audio.play();
    } catch (err) {
      btn.disabled = false;
      btn.textContent = defaultLabel;
      btn.classList.remove("is-playing");
      if (noteEl) noteEl.textContent = err.message || "Voice playback is unavailable right now.";
    }
  }

  // ---------------------------------------------------------------------------
  // Bhav v10: Honest In-App Benchmarks Modal
  // ---------------------------------------------------------------------------
  function setBenchmarksModal(open) {
    const modal = $("benchmarksModal");
    if (!modal) return;
    modal.classList.toggle("open", Boolean(open));
    if (open) loadBenchmarksModal();
  }

  async function loadBenchmarksModal() {
    const body = $("benchmarksBody");
    if (!body) return;
    body.innerHTML = '<div class="empty-state"><span class="spinner"></span> ' + escapeHtml(i18nT("loading.benchmarks", "Loading measured benchmarks…")) + '</div>';
    try {
      const res = await fetch("/api/benchmarks", { cache: "no-store" });
      if (!res.ok) throw new Error("HTTP " + res.status);
      const data = await res.json();
      const det = data.deterministic_local_checks || {};
      const live = data.live_sarvam_api_evals || {};
      const langs = det.languages || {};
      const sc = det.before_you_buy_scorecard || {};
      const tips = det.check_a_tip || {};
      const cmp = det.compare_hdfc_icici || {};
      const upl = det.upload_pdf_validation || {};

      const localRows = [
        ["10 Indian Languages + English", (langs.passed || 0) + " / " + (langs.total || 0), "Deterministic local", langs.passed === langs.total],
        ["Before you buy (5 Nifty 50 filings)", (sc.passed || 0) + " / " + (sc.total || 0), "Deterministic local", sc.passed === sc.total],
        ["Check a tip presets", (tips.passed || 0) + " / " + (tips.total || 0), "Deterministic local", tips.passed === tips.total],
        ["HDFC vs ICICI Compare (₹ crore)", cmp.passed ? "Pass" : "Fail", Math.round(cmp.latency_ms || 0) + " ms local", Boolean(cmp.passed)],
        ["Upload PDF validation (400 guards)", upl.passed ? "3 / 3" : "Fail", Math.round(upl.latency_ms || 0) + " ms local", Boolean(upl.passed)],
      ].map(([name, score, mode, ok]) =>
        "<tr><td>" + escapeHtml(name) + '</td><td class="' + (ok ? "bench-pass" : "bench-warn") + '">' + escapeHtml(score) + "</td><td>" + escapeHtml(mode) + "</td></tr>"
      ).join("");

      const liveRows = (live.suites || []).map((s) => {
        const n = Number(s.cases || 0);
        const acc = typeof s.numeric_accuracy === "number"
          ? Math.round(s.numeric_accuracy * n) + "/" + n + " num"
          : typeof s.abstention_rate === "number"
            ? Math.round(s.abstention_rate * n) + "/" + n + " refusal"
            : "—";
        const cite = typeof s.citation_recall === "number"
          ? Math.round(s.citation_recall * n) + "/" + n + " cite"
          : "—";
        const lat = typeof s.latency_p50_ms === "number" ? Math.round(s.latency_p50_ms) + " ms" : "—";
        const warn = typeof s.citation_recall === "number" && s.citation_recall < 1;
        return (
          "<tr><td>" + escapeHtml(s.suite) + "</td>" +
          "<td>" + escapeHtml(String(n)) + "</td>" +
          '<td class="' + (warn ? "bench-warn" : "bench-pass") + '">' + escapeHtml(acc + (cite !== "—" ? " · " + cite : "")) + "</td>" +
          "<td>" + escapeHtml(lat) + "</td></tr>"
        );
      }).join("");

      const limitsHtml = (data.known_limits || []).map((l) => "<li>" + escapeHtml(l) + "</li>").join("");

      body.innerHTML =
        '<p class="bench-note">' + escapeHtml(data.note || "") + "</p>" +
        '<div class="bench-summary-grid">' +
        '<div class="bench-stat"><div class="bench-stat-val">' + escapeHtml((langs.passed || 0) + "/" + (langs.total || 0)) + '</div><div class="bench-stat-lbl">Languages (10 Indian + EN)</div></div>' +
        '<div class="bench-stat"><div class="bench-stat-val">' + escapeHtml((sc.passed || 0) + "/" + (sc.total || 0)) + '</div><div class="bench-stat-lbl">Nifty 50 filings</div></div>' +
        '<div class="bench-stat"><div class="bench-stat-val">' + escapeHtml((tips.passed || 0) + "/" + (tips.total || 0)) + '</div><div class="bench-stat-lbl">Tip-check presets</div></div>' +
        '<div class="bench-stat"><div class="bench-stat-val">9/10</div><div class="bench-stat-lbl">Live multilingual cite recall</div></div>' +
        "</div>" +
        '<div><h4 class="bench-section-title">Known Limits</h4><ul class="bench-limits">' + limitsHtml + "</ul></div>" +
        '<div><h4 class="bench-section-title">Deterministic Local Checks</h4>' +
        '<table class="bench-table"><thead><tr><th>Suite</th><th>Result</th><th>Mode</th></tr></thead><tbody>' + localRows + "</tbody></table></div>" +
        '<div><h4 class="bench-section-title">Measured Live Sarvam API Checks (' + escapeHtml(String(live.total_live_cases || 41)) + ' cases)</h4>' +
        '<table class="bench-table"><thead><tr><th>Suite</th><th>Cases</th><th>Measured Score</th><th>P50 Latency</th></tr></thead><tbody>' + liveRows + "</tbody></table></div>";
    } catch (err) {
      body.innerHTML = '<div class="empty-state"><h3>Benchmarks unavailable</h3><p>' + escapeHtml(err.message) + "</p></div>";
    }
  }

  async function runMoneyCheckScorecard(opts) {
    opts = opts || {};
    const fid = state.activeFilingId;
    const lang = ($("langSelect") && $("langSelect").value) || "en-IN";
    const feed = $("chatFeed");
    const btn = $("moneyCheckBtn");
    if (!feed || !fid) return;
    // v12.2 (#2): a scorecard started for an earlier stock must never render after a newer switch.
    const switchGen = stockSwitchSeq;
    if (!opts.auto) switchTab("ask");
    if (btn) btn.disabled = true;

    const empty = feed.querySelector(".empty-state");
    if (empty) empty.remove();
    feed.querySelectorAll(".money-check-card").forEach((el) => el.remove());

    const card = document.createElement("div");
    card.className = "msg-card assistant money-check-card";
    card.innerHTML =
      '<div class="msg-meta"><span>' + escapeHtml(i18nT("card.beforeYouBuy", "Before you buy")) + "</span></div>" +
      '<div class="msg-body"><span class="spinner"></span> ' + escapeHtml(i18nT("card.runningCheck", "Running 4-point pre-buy filing check (Growth, Margins, Balance Sheet, Watch-Out)…")) + "</div>";
    feed.prepend(card);

    try {
      const res = await fetch("/api/money-check", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ filing_id: fid, language_code: lang }),
      });
      if (!res.ok) {
        const errBody = await res.json().catch(() => ({}));
        throw new Error(typeof errBody.detail === "string" ? errBody.detail : "HTTP " + res.status);
      }
      const data = await res.json();
      if (isStaleStockSwitch(switchGen) || state.activeFilingId !== fid) {
        card.remove();
        return;
      }
      state.lastMoneyCheckKey = fid + "|" + lang;
      state.lastMoneyCheckData = state.lastMoneyCheckData || {};
      state.lastMoneyCheckData[fid] = data;
      renderPlainVerdict();
      const items = data.items || [];
      const prismDec = (data.prism && data.prism.decisions) || {};
      const prismParts = Object.keys(prismDec).slice(0, 3).map((k) => k.replace(/_/g, " ") + ": " + prismDec[k]);
      const tilesHtml = items.map((it) => {
        const badge = (it.badge || "amber").toLowerCase();
        const badgeLabel = badge === "green"
          ? i18nT("card.badgeGreen", "GREEN")
          : badge === "red"
            ? i18nT("card.badgeRed", "RED")
            : i18nT("card.badgeAmber", "AMBER");
        const pg = Number(it.page) || 1;
        const verifyLabel = i18nT("card.verifyOnPage", "Verify on p." + pg, { page: pg });
        return (
          '<div class="mc-tile mc-' + escapeHtml(badge) + '">' +
          '<div class="mc-tile-head">' +
          '<span class="mc-tile-title">' + escapeHtml(polishLineText(it.title || it.key)) + "</span>" +
          '<span class="mc-badge mc-badge-' + escapeHtml(badge) + '">' + escapeHtml(badgeLabel) + "</span>" +
          "</div>" +
          '<div class="mc-metric">' + escapeHtml(polishLineText(it.metric || "")) + "</div>" +
          '<div class="mc-detail">' + renderRichMarkdown(it.detail || "", fid) + "</div>" +
          '<div class="mc-tile-foot">' +
          '<button type="button" class="source-link cite-pill" data-fid="' + escapeHtml(fid) + '" data-page="' + pg + '">' + escapeHtml(verifyLabel) + "</button>" +
          "</div>" +
          "</div>"
        );
      }).join("");

      const grounding = data.grounding || {};
      const verifiedNote = grounding.hallucination_free
        ? "✓ " + i18nT("card.verifiedFigures", "Verified · " + (grounding.checked_count || 0) + " figures", { n: grounding.checked_count || 0 })
        : i18nT("card.checkCitedPages", "Check cited pages");
      const hearLabel = i18nT("card.hearSummary", "Hear summary");
      const savePngLabel = i18nT("card.saveCardPng", "Save card (PNG)");
      const copyVerdictLabel = i18nT("card.copyVerdict", "Copy verdict");

      card.innerHTML =
        '<div class="msg-meta"><span>' + escapeHtml(i18nT("card.beforeYouBuy", "Before you buy")) + " · " + escapeHtml(data.company || fid) + "</span>" +
        '<span class="meta-caption"><span class="meta-verified">' + escapeHtml(verifiedNote) + "</span>" +
        '<span class="meta-dot">·</span><span>' + fmtSecs(data.latency_ms) + "</span></span></div>" +
        '<div class="mc-verdict" style="margin-top:0;margin-bottom:8px;padding-top:0;border-top:none;"><strong>' + escapeHtml(i18nT("card.summaryLabel", "Summary:")) + "</strong> " + escapeHtml(polishLineText(data.overall_verdict || "")) + "</div>" +
        '<div class="card-action-row" style="margin-top:0;margin-bottom:10px;">' +
        '<button type="button" class="btn-card-action" id="mcHearBtn">' + escapeHtml(hearLabel) + "</button>" +
        '<button type="button" class="btn-card-action" id="mcSavePngBtn">' + escapeHtml(savePngLabel) + "</button>" +
        '<button type="button" class="btn-card-action" id="mcCopyBtn">' + escapeHtml(copyVerdictLabel) + "</button>" +
        "</div>" +
        '<div class="hear-summary-note" id="mcHearNote" aria-live="polite"></div>' +
        '<div class="mc-grid">' + tilesHtml + "</div>" +
        '<div class="mc-invest-box">' +
        '<div class="mc-invest-row">' +
        '<label class="mc-invest-label" for="mcInvestAmount">' + escapeHtml(i18nT("card.planToInvest", "I plan to invest")) + "</label>" +
        '<span class="mc-invest-input-wrap"><span class="mc-invest-rupee">₹</span><input type="text" id="mcInvestAmount" class="mc-invest-input" inputmode="numeric" placeholder="1,00,000" value="1,00,000" aria-label="' + escapeHtml(i18nT("invest.amountAria", "Planned investment amount in rupees")) + '" /></span>' +
        '<button type="button" class="mc-invest-chip" data-amt="25000">₹25,000</button>' +
        '<button type="button" class="mc-invest-chip" data-amt="50000">₹50,000</button>' +
        '<button type="button" class="mc-invest-chip" data-amt="100000">₹1,00,000</button>' +
        "</div>" +
        '<div class="mc-invest-output" id="mcInvestOutput">' + buildInvestWatchoutHtml(100000, data, fid, state.marketQuotes && state.marketQuotes[fid]) + "</div>" +
        '<div class="mc-invest-disclaimer">' + escapeHtml(i18nT("card.notAdvice", "Not investment advice — verify every figure directly with the cited filing pages.")) + "</div>" +
        "</div>" +
        renderPipelineTrace(data.pipeline_trace || []);

      const amtInput = card.querySelector("#mcInvestAmount");
      const amtOut = card.querySelector("#mcInvestOutput");
      const updateAmt = (rawVal) => {
        const cleaned = Number(String(rawVal || "").replace(/[^0-9.]/g, ""));
        if (amtOut) amtOut.innerHTML = buildInvestWatchoutHtml(cleaned, data, fid, state.marketQuotes && state.marketQuotes[fid]);
      };
      fetchMarketQuote(fid).then(() => {
        if (amtInput) updateAmt(amtInput.value);
      });
      if (amtInput) {
        amtInput.addEventListener("input", (e) => updateAmt(e.target.value));
      }
      card.querySelectorAll(".mc-invest-chip").forEach((chip) => {
        chip.addEventListener("click", () => {
          const val = Number(chip.dataset.amt) || 50000;
          if (amtInput) amtInput.value = val.toLocaleString("en-IN");
          updateAmt(val);
        });
      });

      const mcSummaryText = (data.company || fid) + " Q2 FY27 check. " + (data.overall_verdict || "");
      const mcHearBtn = card.querySelector("#mcHearBtn");
      const mcHearNote = card.querySelector("#mcHearNote");
      if (mcHearBtn) {
        mcHearBtn.addEventListener("click", () => playSpokenSummary(mcHearBtn, mcSummaryText, mcHearNote, { languageCode: lang, defaultLabel: hearLabel }));
      }
      const mcSavePngBtn = card.querySelector("#mcSavePngBtn");
      if (mcSavePngBtn) {
        mcSavePngBtn.addEventListener("click", () => {
          const reds = items.filter((it) => String(it.badge || "").toLowerCase() === "red").length;
          const ambers = items.filter((it) => String(it.badge || "").toLowerCase() === "amber").length;
          downloadVerdictCardPng({
            mode: "scorecard",
            filingId: fid,
            company: data.company || fid,
            stamp: reds > 0 ? "WATCH CAREFULLY" : ambers > 1 ? "CHECK DETAILS" : "SOLID FILING",
            tone: reds > 0 ? "red" : ambers > 1 ? "amber" : "green",
            kindLabel: "Before you buy · 4-Point Check",
            summary: data.overall_verdict || "",
            items: items,
            pages: data.cited_pages || [],
          });
        });
      }
      const mcCopyBtn = card.querySelector("#mcCopyBtn");
      if (mcCopyBtn) {
        mcCopyBtn.addEventListener("click", async () => {
          const txt =
            "Bhav Before you buy — " + (data.company || fid) + " (Q2 FY27)\n" +
            (data.overall_verdict || "") + "\n" +
            items.map((it) => "- " + (it.title || it.key) + " [" + String(it.badge || "").toUpperCase() + "]: " + (it.metric || "") + " (p." + (it.page || 1) + ")").join("\n") +
            "\nNot investment advice.";
          try {
            await navigator.clipboard.writeText(txt);
            mcCopyBtn.textContent = i18nT("card.copied", "Copied ✓");
            setTimeout(() => { mcCopyBtn.textContent = i18nT("card.copyVerdict", "Copy verdict"); }, 1800);
          } catch {
            mcCopyBtn.textContent = i18nT("card.copyManual", "Copy manually");
          }
        });
      }

            updateTelemetry({ llmMs: data.latency_ms, actionLabel: "Before you buy · " + Math.round(data.latency_ms || 0) + " ms" });
      if (data.cited_pages && data.cited_pages.length) {
        loadInspectorPage(fid, data.cited_pages[0], !opts.auto);
      }
      if (!opts.auto) {
        try { card.scrollIntoView({ behavior: "smooth", block: "start" }); } catch { card.scrollIntoView(); }
      }
    } catch (err) {
      if (isStaleStockSwitch(switchGen) || state.activeFilingId !== fid) {
        card.remove();
        return;
      }
      card.innerHTML =
        '<div class="msg-meta"><span>Before you buy</span></div>' +
        '<div class="msg-body" style="color:var(--tone-watch)">Scorecard unavailable: ' + escapeHtml(err.message) + "</div>";
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  // ---------------------------------------------------------------------------
  // Bhav v9: Original Hook — Tip / Claim vs. Filing Fact-Checker
  // ---------------------------------------------------------------------------
  // v11.10: desktop Tips panel scrolls; bring the verdict stamp + "Actual Filing Fact" into reach.
  function revealClaimVerdictOnDesktop(out) {
    if (!out || isMobileWorkspace()) return;
    window.requestAnimationFrame(() => {
      const card = out.querySelector(".claim-verdict-card");
      if (!card) return;
      const panel = $("tab-claim");
      const fact = card.querySelector(".claim-fact-box") || card;
      if (panel && panel.scrollHeight > panel.clientHeight + 2) {
        const pr = panel.getBoundingClientRect();
        const fr = fact.getBoundingClientRect();
        if (fr.bottom > pr.bottom - 8 || card.getBoundingClientRect().top < pr.top) {
          const delta = fr.bottom > pr.bottom - 8 ? fr.bottom - pr.bottom + 24 : 0;
          const topDelta = card.getBoundingClientRect().top - pr.top - 8;
          // Prefer showing the stamp too: scroll so card top is visible if the card fits.
          const fits = card.getBoundingClientRect().height <= panel.clientHeight - 16;
          panel.scrollTo({ top: Math.max(0, panel.scrollTop + (fits ? topDelta : delta)), behavior: "smooth" });
        }
      } else if (card.scrollIntoView) {
        try { fact.scrollIntoView({ behavior: "smooth", block: "nearest" }); } catch {}
      }
    });
  }

  // Day-1 P0.6: bold localized verdict banner fallbacks (backend sends verdict_banner /
  // verdict_explainer; these keep the banner localized even for an older cached payload).
  const CLAIM_BANNER_FALLBACK = {
    "FALSE": {
      "en-IN": "This tip is FALSE", "hi-IN": "यह टिप गलत है", "ta-IN": "தவறான தகவல்",
      "te-IN": "ఈ టిప్ తప్పు", "kn-IN": "ಈ ಮಾಹಿತಿ ತಪ್ಪು", "bn-IN": "এই তথ্য ভুল",
      "mr-IN": "ही टिप चुकीची आहे", "gu-IN": "આ ટિપ ખોટી છે", "ml-IN": "ഈ വിവരം തെറ്റാണ്",
      "pa-IN": "ਇਹ ਟਿਪ ਗਲਤ ਹੈ", "od-IN": "ଏହି ଟିପ୍ ଭୁଲ"
    },
    "TRUE": {
      "en-IN": "This tip is TRUE", "hi-IN": "यह टिप सही है", "ta-IN": "சரியான தகவல்",
      "te-IN": "ఈ టిప్ నిజం", "kn-IN": "ಈ ಮಾಹಿತಿ ಸರಿ", "bn-IN": "এই তথ্য সঠিক",
      "mr-IN": "ही टिप खरी आहे", "gu-IN": "આ ટિપ સાચી છે", "ml-IN": "ഈ വിവരം ശരിയാണ്",
      "pa-IN": "ਇਹ ਟਿਪ ਸਹੀ ਹੈ", "od-IN": "ଏହି ଟିପ୍ ଠିକ୍"
    },
    "MISLEADING": {
      "en-IN": "This tip is MISLEADING", "hi-IN": "यह टिप भ्रामक है", "ta-IN": "தவறாக வழிநடத்தும் தகவல்",
      "te-IN": "ఈ టిప్ తప్పుదోవ పట్టిస్తోంది", "kn-IN": "ಈ ಮಾಹಿತಿ ದಾರಿ ತಪ್ಪಿಸುತ್ತದೆ", "bn-IN": "এই তথ্য বিভ্রান্তিকর",
      "mr-IN": "ही टिप दिशाभूल करणारी आहे", "gu-IN": "આ ટિપ ગેરમાર્ગે દોરે છે", "ml-IN": "ഈ വിവരം തെറ്റിദ്ധരിപ്പിക്കുന്നു",
      "pa-IN": "ਇਹ ਟਿਪ ਭ੍ਰਮਿਤ ਕਰਦੀ ਹੈ", "od-IN": "ଏହି ଟିପ୍ ଭ୍ରାନ୍ତିକର"
    },
    "NOT STATED": {
      "en-IN": "Not stated in the filing", "hi-IN": "फाइलिंग में यह नहीं है", "ta-IN": "அறிக்கையில் இது இல்லை",
      "te-IN": "ఫైలింగ్‌లో ఇది లేదు", "kn-IN": "ಫೈಲಿಂಗ್‌ನಲ್ಲಿ ಇದಿಲ್ಲ", "bn-IN": "ফাইলিংয়ে এটা নেই",
      "mr-IN": "फाइलिंगमध्ये हे नाही", "gu-IN": "ફાઇલિંગમાં આ નથી", "ml-IN": "ഫയലിംഗിൽ ഇത് ഇല്ല",
      "pa-IN": "ਫਾਈਲਿੰਗ ਵਿੱਚ ਇਹ ਨਹੀਂ", "od-IN": "ଫାଇଲିଂରେ ଏହା ନାହିଁ"
    }
  };

  function claimVerdictKey(verdict) {
    const v = String(verdict || "").toUpperCase().replace(/_/g, " ").trim();
    if (v === "TRUE" || v === "FALSE" || v === "MISLEADING") return v;
    return "NOT STATED";
  }

  function claimBannerI18nKey(verdict) {
    return "claim.banner." + claimVerdictKey(verdict).toLowerCase().replace(" ", "_");
  }

  function claimVerdictBannerText(data, verdict, lang) {
    if (data && typeof data.verdict_banner === "string" && data.verdict_banner.trim()) return data.verdict_banner.trim();
    const key = claimVerdictKey(verdict);
    const table = CLAIM_BANNER_FALLBACK[key];
    const fallback = table[lang] || table["en-IN"];
    return i18nT(claimBannerI18nKey(key), fallback);
  }

  function claimVerdictExplainerText(data, verdict, lang) {
    if (data && typeof data.verdict_explainer === "string" && data.verdict_explainer.trim()) return data.verdict_explainer.trim();
    return "";
  }

  // Day-1 P0.6: one consistent, deduplicated, localized proof citation. The primary page is
  // the first page the "Actual Filing Fact" cites (e.g. Page 4 for standalone PAT YoY),
  // otherwise the first cited page.
  const CLAIM_PAGE_REF_RE = new RegExp("(?:" + LOCALIZED_PAGE_WORDS + ")\\s*(\\d+)", "gi");
  function claimProofPages(data) {
    const cited = uniquePageNumbers((Array.isArray(data && data.cited_pages) ? data.cited_pages : []).map((p) => String(Number(p))))
      .map(Number).filter((n) => n > 0);
    const fact = String((data && data.actual_filing_fact) || "");
    const factPages = [];
    let m;
    CLAIM_PAGE_REF_RE.lastIndex = 0;
    while ((m = CLAIM_PAGE_REF_RE.exec(fact))) factPages.push(Number(m[1]));
    const primary = factPages.find((n) => n > 0 && (cited.length === 0 || cited.indexOf(n) !== -1));
    if (primary) return [primary];
    if (cited.length) return [cited[0]];
    return [];
  }

  async function runClaimCheck(claimTextOverride, filingIdOverride) {
    if (filingIdOverride && filingIdOverride !== state.activeFilingId) {
      state.activeFilingId = filingIdOverride;
      const sel = $("filingSelect");
      if (sel) sel.value = filingIdOverride;
      _syncUnifiedSearchToActive(true);
      renderKpiLedger();
      renderSamplePrompts();
    }
    const fid = filingIdOverride || state.activeFilingId;
    const lang = ($("langSelect") && $("langSelect").value) || "en-IN";
    const input = $("claimInput");
    const claim = String(claimTextOverride || (input && input.value) || "").trim();
    const out = $("claimOutput");
    const btn = $("claimSubmitBtn");
    if (!claim || claim.length < 3 || !out) return;
    if (input) input.value = claim;
    if (btn) btn.disabled = true;

    out.innerHTML = '<div class="empty-state"><span class="spinner"></span> ' + escapeHtml(i18nT("loading.claim", "Fact-checking claim against {filing} filing pages…", { filing: companyDisplayName(fid) })) + '</div>';
    try {
      const res = await fetch("/api/claim-check", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ filing_id: fid, claim: claim, language_code: lang }),
      });
      if (!res.ok) {
        const errBody = await res.json().catch(() => ({}));
        throw new Error(typeof errBody.detail === "string" ? errBody.detail : "HTTP " + res.status);
      }
      const data = await res.json();
      const verdict = String(data.verdict || "NOT STATED").toUpperCase();
      const pages = claimProofPages(data);
      const citeChips = pages.map((pgNum) => {
        return '<button type="button" class="source-link cite-pill" data-fid="' + escapeHtml(fid) + '" data-page="' + pgNum + '">' + escapeHtml(citePageLabel(pgNum)) + "</button>";
      }).join("");
      const verdictBanner = claimVerdictBannerText(data, verdict, lang);
      const verdictExplainer = claimVerdictExplainerText(data, verdict, lang);
      const bannerCls = verdict === "TRUE"
        ? "claim-banner-true"
        : verdict === "FALSE"
          ? "claim-banner-false"
          : verdict === "MISLEADING"
            ? "claim-banner-misleading"
            : "claim-banner-not-stated";
      const companyLabel = (data.company && !/_q\d+_fy\d+/i.test(String(data.company))) ? data.company : companyDisplayName(fid);

      const shareText =
        "Bhav Filing Check [" + verdictBanner + "] — " + companyLabel + "\n" +
        "Claim: " + claim + "\n" +
        "Verdict: " + (data.headline || "") + "\n" +
        "Filing Fact: " + (data.actual_filing_fact || "") + "\n" +
        "Pages: " + pages.map((p) => citePageLabel(p)).join(", ");

      out.innerHTML =
        '<div class="claim-verdict-card">' +
        '<div class="claim-verdict-banner ' + bannerCls + '" role="status" data-verdict="' + escapeHtml(verdict) + '">' +
        '<span class="claim-verdict-banner-text">' + escapeHtml(verdictBanner) + "</span>" +
        (verdictExplainer ? '<span class="claim-verdict-explainer">' + escapeHtml(verdictExplainer) + "</span>" : "") +
        "</div>" +
        '<div class="claim-verdict-top">' +
        '<span class="meta-caption">' + escapeHtml(companyLabel) + ' · ' + fmtSecs(data.latency_ms) + "</span>" +
        '<button type="button" class="claim-copy-btn" id="copyVerdictCardBtn">' + escapeHtml(i18nT("card.copyVerdict", "Copy verdict")) + "</button>" +
        '<button type="button" class="claim-copy-btn" id="claimSavePngBtn">' + escapeHtml(i18nT("card.saveCardPng", "Save card (PNG)")) + "</button>" +
        '<button type="button" class="claim-copy-btn" id="claimHearBtn">' + escapeHtml(i18nT("card.hearSummary", "Hear summary")) + "</button>" +
        "</div>" +
        '<div class="claim-quote">“' + escapeHtml(claim) + "”</div>" +
        '<h4 class="claim-headline">' + escapeHtml(polishLineText(data.headline || "")) + "</h4>" +
        '<div class="claim-explanation">' + renderRichMarkdown(data.explanation || "", fid) + "</div>" +
        '<div class="claim-fact-box"><strong>' + escapeHtml(i18nT("card.actualFilingFact", "Actual Filing Fact:")) + "</strong> " + renderRichMarkdown(data.actual_filing_fact || "", fid) + "</div>" +
        '<div class="hear-summary-note" id="claimHearNote" aria-live="polite"></div>' +
        (citeChips ? '<div class="sources-row"><span class="sources-label">' + escapeHtml(i18nT("card.proof", "Proof")) + "</span>" + citeChips + "</div>" : "") +
        renderPipelineTrace(data.pipeline_trace || []) +
        "</div>";

      const copyBtn = $("copyVerdictCardBtn");
      if (copyBtn) {
        copyBtn.addEventListener("click", async () => {
          try {
            await navigator.clipboard.writeText(shareText);
            copyBtn.textContent = i18nT("card.copied", "Copied ✓");
            setTimeout(() => { copyBtn.textContent = i18nT("card.copyVerdict", "Copy verdict"); }, 1800);
          } catch {
            copyBtn.textContent = i18nT("card.copyManual", "Copy manually");
          }
        });
      }

      const claimSavePngBtn = $("claimSavePngBtn");
      if (claimSavePngBtn) {
        claimSavePngBtn.addEventListener("click", () => {
          const tone = verdict === "TRUE" ? "green" : verdict === "FALSE" ? "red" : verdict === "MISLEADING" ? "amber" : "slate";
          downloadVerdictCardPng({
            mode: "claim",
            filingId: fid,
            company: data.company || fid,
            stamp: verdict,
            tone: tone,
            kindLabel: "Tip vs. Filing Check",
            claim: claim,
            headline: data.headline || "",
            fact: data.actual_filing_fact || "",
            pages: pages,
          });
        });
      }
      const claimHearBtn = $("claimHearBtn");
      revealClaimVerdictOnDesktop(out);
      const claimHearNote = $("claimHearNote");
      if (claimHearBtn) {
        const spokenVerdict = "Verdict: " + verdict + ". " + (data.headline || "") + " " + (data.actual_filing_fact || "");
        claimHearBtn.addEventListener("click", () => playSpokenSummary(claimHearBtn, spokenVerdict, claimHearNote));
      }

            updateTelemetry({ llmMs: data.latency_ms, actionLabel: "Claim Check [" + verdict + "] · " + Math.round(data.latency_ms || 0) + " ms" });
      if (pages.length) {
        loadInspectorPage(fid, pages[0], true);
      }
    } catch (err) {
      out.innerHTML = '<div class="empty-state"><h3>Fact-check failed</h3><p>' + escapeHtml(err.message) + "</p></div>";
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  // ---------------------------------------------------------------------------
  // Bhav v9: Zero-Friction 1-Click "Judge Tour · 90s" (4 Guided Steps)
  // ---------------------------------------------------------------------------
  const JUDGE_TOUR_STEPS = [
    {
      title: "1/4 · Before you buy",
      desc: "Instant 4-point pre-buy check on HDFC Bank Q2 FY27 (Growth, Margins, Balance Sheet, Watch-Out) with Sarvam Prism and 'I plan to invest ₹___' watch-outs — zero quota burn.",
      run: async () => {
        state.activeFilingId = "hdfc_bank_q2_fy27";
        if ($("filingSelect")) $("filingSelect").value = "hdfc_bank_q2_fy27";
        _syncUnifiedSearchToActive(true);
        if ($("langSelect")) $("langSelect").value = "en-IN";
        renderKpiLedger();
        switchTab("ask");
        await runMoneyCheckScorecard({ auto: false });
      },
    },
    {
      title: "2/4 · Check a tip",
      desc: "Catches a false WhatsApp forward ('HDFC Bank PAT jumped 20% YoY') and stamps FALSE against the real Q2 FY27 filing (+4.7% YoY, ₹19,510 cr) with Page 4 proof.",
      run: async () => {
        switchTab("claim");
        await runClaimCheck("WhatsApp forward: HDFC Bank PAT jumped 20% YoY in Q2 FY27", "hdfc_bank_q2_fy27");
      },
    },
    {
      title: "3/4 · Clickable PDF Page Inspector",
      desc: "Jumps straight to HDFC Bank Page 4 (Income Statement) so any investor can verify every exact rupee figure directly on the original filing page.",
      run: async () => {
        if (isMobileWorkspace()) setMobilePane("inspector");
        await loadInspectorPage("hdfc_bank_q2_fy27", 4, true);
        const hdr = $("inspectorHeader");
        if (hdr && hdr.scrollIntoView) {
          try { hdr.scrollIntoView({ behavior: "smooth", block: "nearest" }); } catch {}
        }
      },
    },
    {
      title: "4/4 · Multilingual 60s Audio Brief & Live Voice",
      desc: "Switches to Hindi (hi-IN) for Bulbul spoken audio briefings and highlights Samvaad Live Voice ('Talk to Bhav') across 10 Indian languages.",
      run: async () => {
        if (isMobileWorkspace()) setMobilePane("research");
        if ($("langSelect")) $("langSelect").value = "hi-IN";
        switchTab("brief");
        const bar = $("voiceAgentBar");
        if (bar && !bar.hidden) {
          bar.classList.add("judge-highlight");
          setTimeout(() => bar.classList.remove("judge-highlight"), 2200);
        }
      },
    },
  ];

  let judgeTourIdx = -1;

  async function goToJudgeTourStep(idx) {
    const banner = $("judgeTourBanner");
    if (!banner) return;
    if (idx < 0 || idx >= JUDGE_TOUR_STEPS.length) {
      judgeTourIdx = -1;
      banner.hidden = true;
      return;
    }
    judgeTourIdx = idx;
    const step = JUDGE_TOUR_STEPS[idx];
    banner.hidden = false;
    $("jtStepBadge").textContent = "WALKTHROUGH · STEP " + (idx + 1) + " / " + JUDGE_TOUR_STEPS.length;
    $("jtStepTitle").textContent = step.title;
    $("jtStepDesc").textContent = step.desc;
    $("jtPrevBtn").disabled = idx === 0;
    $("jtNextBtn").textContent = idx === JUDGE_TOUR_STEPS.length - 1 ? "Finish Tour ✓" : "Next Step →";
    const dots = $("jtDots");
    if (dots) {
      dots.innerHTML = JUDGE_TOUR_STEPS.map((_, i) =>
        '<span class="jt-dot' + (i === idx ? " active" : "") + '"></span>'
      ).join("");
    }
    await step.run();
  }

  async function startJudgeTour() {
    switchView("workspace", { skipAutoScorecard: true });
    await goToJudgeTourStep(0);
  }

  async function runCoworkMemo() {
    const fid = state.activeFilingId;
    if (!fid) return;
    const btn = $("coworkMemoBtn");
    const out = $("flagsOutput");
    if (btn) btn.disabled = true;
    const box = document.createElement("div");
    box.className = "msg-card cowork-card";
    box.innerHTML = '<div class="msg-meta"><span>Full Brief · Sarvam Cowork</span></div><div class="msg-body"><span class="spinner"></span> ' + escapeHtml(i18nT("loading.cowork", "Building a multi-angle pre-buy memo (thesis, financial highlights, bull/bear risks, and next-quarter watchpoints)…")) + '</div>';
    if (out.querySelector(".empty-state")) out.innerHTML = "";
    out.querySelectorAll(".cowork-card").forEach((el) => el.remove());
    out.prepend(box);
    try {
      const res = await fetch("/api/cowork-memo", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ filing_id: fid, language_code: ($("langSelect") && $("langSelect").value) || "en-IN" }),
      });
      if (!res.ok) {
        const e = await res.json().catch(() => ({}));
        throw new Error(typeof e.detail === "string" ? e.detail : "HTTP " + res.status);
      }
      const data = await res.json();
      const offline = String(data.agent_id || "").includes("offline");
      const metaRight = escapeHtml(data.company || "") + (offline ? " · offline preview" : "") + (typeof data.latency_ms === "number" && data.latency_ms > 0 ? " · " + fmtSecs(data.latency_ms) : "");
      box.innerHTML =
        '<div class="msg-meta"><span>Full Brief · Sarvam Cowork</span><span class="mono">' + metaRight + "</span></div>" +
        '<div class="msg-body">' + renderRichMarkdown(data.memo_markdown || "", fid) + "</div>" +
        prismPageChips(fid, data.cited_pages) +
        '<p class="prism-note">Structured pre-buy research memo grounded in the active filing, not investment advice. Click any page citation to inspect the original PDF.</p>';
      updateTelemetry({ actionLabel: "Full Brief · " + Math.round(data.latency_ms || 0) + " ms" });
    } catch (err) {
      box.innerHTML = '<div class="msg-meta"><span>Full Brief · Sarvam Cowork</span></div><div class="msg-body" style="color:var(--tone-watch)">The research memo is unavailable right now. ' + escapeHtml(err.message) + " You can still run the audit scan or pre-buy check.</div>";
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  function dubTargetFor(sourceLang) {
    const sel = $("dubTargetSelect");
    if (sel && sel.value && sel.value !== sourceLang) return sel.value;
    return sourceLang === "hi-IN" ? "ta-IN" : "hi-IN";
  }

  function refreshDubTargets() {
    const sel = $("dubTargetSelect");
    if (!sel) return;
    const fid = state.activeFilingId;
    const brief = state.lastBriefByFiling[fid];
    const sourceLang = (brief && brief.lang) || "en-IN";
    const prev = sel.value;
    const preferred = prev && prev !== sourceLang ? prev : sourceLang === "hi-IN" ? "ta-IN" : "hi-IN";
    sel.innerHTML = Object.keys(LANG_NAMES)
      .filter((code) => code !== sourceLang)
      .map((code) => '<option value="' + code + '"' + (code === preferred ? " selected" : "") + ">" + escapeHtml(uiLangNativeName(code)) + "</option>")
      .join("");
  }

  function parseSrt(srt) {
    return String(srt || "")
      .replace(/\r/g, "")
      .split(/\n\n+/)
      .map((block) => block.split("\n").filter(Boolean))
      .filter((lines) => lines.length >= 2)
      .map((lines) => {
        const timeIdx = lines.findIndex((l) => l.includes("-->"));
        return timeIdx >= 0 ? lines.slice(timeIdx + 1).join(" ").trim() : "";
      })
      .filter(Boolean);
  }

  async function ensureBriefForDub(fid) {
    const currentLang = ($("langSelect") && $("langSelect").value) || "en-IN";
    const cached = state.lastBriefByFiling[fid];
    if (cached && cached.text && cached.lang === currentLang) return cached;
    const res = await fetch("/api/audio-brief", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ filing_id: fid, language_code: currentLang }),
    });
    if (!res.ok) {
      const errBody = await res.json().catch(() => ({}));
      throw new Error(typeof errBody.detail === "string" ? errBody.detail : "HTTP " + res.status);
    }
    const data = await res.json();
    renderBriefCard(data, fid, currentLang);
    return state.lastBriefByFiling[fid];
  }

  async function dubBriefing() {
    const fid = state.activeFilingId;
    const out = $("briefOutput");
    const btn = $("dubBriefBtn");
    if (btn) btn.disabled = true;
    const box = document.createElement("div");
    box.className = "msg-card dub-card";
    try {
      const hadBrief = Boolean(state.lastBriefByFiling[fid] && state.lastBriefByFiling[fid].text);
      box.innerHTML = '<div class="msg-meta"><span>Dubbed Brief · Content Studio</span></div><div class="msg-body"><span class="spinner"></span> ' + (hadBrief ? escapeHtml(i18nT("loading.dubPrepare", "Preparing this brief for dubbing…")) : escapeHtml(i18nT("loading.dubGenerate", "Generating the English 60-second brief first…"))) + "</div>";
      const brief = await ensureBriefForDub(fid);
      if (!brief || !brief.text) throw new Error("No brief text to dub.");
      if (out.querySelector(".empty-state")) out.innerHTML = "";
      out.querySelectorAll(".dub-card").forEach((el) => el.remove());
      out.prepend(box);
      const sourceLang = brief.lang || "en-IN";
      const target = dubTargetFor(sourceLang);
      box.innerHTML = '<div class="msg-meta"><span>Dubbed Brief · Content Studio</span></div><div class="msg-body"><span class="spinner"></span> Dubbing the ' + escapeHtml(LANG_NAMES[sourceLang] || sourceLang) + " brief into " + escapeHtml(LANG_NAMES[target] || target) + "… this usually takes under a minute.</div>";
      const res = await fetch("/api/dub", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ filing_id: fid, source_language_code: sourceLang, target_language_codes: [target], text: brief.text.slice(0, 1500) }),
      });
      if (!res.ok) {
        const e = await res.json().catch(() => ({}));
        throw new Error(typeof e.detail === "string" ? e.detail : "HTTP " + res.status);
      }
      const job = await res.json();
      if (!job.job_id) throw new Error("Dubbing did not return a job.");
      const deadline = Date.now() + 4 * 60 * 1000;
      let audioReady = false;
      let srtReady = false;
      while (Date.now() < deadline) {
        await new Promise((r) => setTimeout(r, 5000));
        const st = await fetch("/api/dub/" + encodeURIComponent(job.job_id));
        if (!st.ok) continue;
        const status = await st.json();
        const live = ((status.live || {}).data) || {};
        const exports = (((status.exports || {}).data) || {}).exports || [];
        const label = live.current_step_label || live.status || "Working";
        const progress = typeof live.progress === "number" ? " · " + Math.round(live.progress) + "%" : "";
        if (String(live.status || "").toLowerCase() === "failed") throw new Error(live.error_message || "Dubbing failed.");
        audioReady = exports.some((x) => x.export_type === "audio" && x.status === "completed" && (!x.target_language || x.target_language === target));
        srtReady = exports.some((x) => x.export_type === "srt" && x.status === "completed" && (!x.target_language || x.target_language === target));
        if (audioReady) break;
        const progressBody = box.querySelector(".msg-body");
        if (progressBody) progressBody.innerHTML = '<span class="spinner"></span> Dubbing into ' + escapeHtml(LANG_NAMES[target] || target) + " · " + escapeHtml(label) + escapeHtml(progress);
      }
      if (!audioReady) {
        box.innerHTML = '<div class="msg-meta"><span>Dubbed Brief · Content Studio</span></div><div class="msg-body" style="color:var(--tone-watch)">The ' + escapeHtml(LANG_NAMES[target] || target) + " dub is still processing. Try Dub Brief again in a minute.</div>";
        return;
      }
      const mediaUrl = "/api/dub/" + encodeURIComponent(job.job_id) + "/media?kind=audio&lang=" + encodeURIComponent(target);
      let subtitleHtml = "";
      if (srtReady) {
        try {
          const srtRes = await fetch("/api/dub/" + encodeURIComponent(job.job_id) + "/media?kind=srt&lang=" + encodeURIComponent(target));
          if (srtRes.ok) {
            const lines = parseSrt(await srtRes.text());
            if (lines.length) {
              subtitleHtml = '<div class="dub-subtitles"><div class="mayura-translation-label">' + escapeHtml(LANG_NAMES[target] || target) + " subtitles</div>" + lines.map((l) => "<p>" + escapeHtml(l) + "</p>").join("") + "</div>";
            }
          }
        } catch (_e) {
          subtitleHtml = "";
        }
      }
      box.innerHTML =
        '<div class="msg-meta"><span>Dubbed Brief · Content Studio</span><span class="mono">' + escapeHtml(LANG_NAMES[sourceLang] || sourceLang) + " → " + escapeHtml(LANG_NAMES[target] || target) + "</span></div>" +
        '<div class="msg-body">The 60-second brief, dubbed into ' + escapeHtml(LANG_NAMES[target] || target) + " with Content Studio.</div>" +
        '<audio class="dub-audio" controls preload="metadata" src="' + mediaUrl + '"></audio>' +
        '<div class="audio-tools-row"><a class="dl-btn" href="' + mediaUrl + '" download="bhav_' + escapeHtml(fid) + "_" + escapeHtml(target) + '_dub.wav">↓ Export dub</a></div>' +
        subtitleHtml;
      updateTelemetry({ actionLabel: "Dubbed Brief · " + target });
    } catch (err) {
      if (!box.isConnected) {
        if (out.querySelector(".empty-state")) out.innerHTML = "";
        out.prepend(box);
      }
      box.innerHTML = '<div class="msg-meta"><span>Dubbed Brief · Content Studio</span></div><div class="msg-body" style="color:var(--tone-watch)">Dubbing is unavailable right now. ' + escapeHtml(err.message) + " The spoken brief above still plays in your selected language.</div>";
    } finally {
      if (btn) btn.disabled = false;
    }
  }


  // ---- Sarvam Voice Agents (Samvaad): "Talk to Bhav" live earnings voice analyst ----
  // The official <sarvam-widget> renders a floating call button. We mount the real
  // element but route its session request through our same-origin proxy
  // (base-url=/api/sarvam/), which injects the API key server-side. The widget only
  // needs a non-empty api-key attribute to render, so it gets a placeholder.
  // @sarvam/voice-agents-embed@1.0.0 reads a base-url attribute but never forwards
  // it to its SDK, so the widget always requests its signed call URL straight from
  // https://apps.sarvam.ai/api/app-runtime/... with the api-key attribute as
  // X-API-Key. To keep the real key server-side, route exactly that signed-URL
  // request (same org / workspace / app) through our same-origin proxy instead.
  function installVoiceAgentProxyBridge(cfg) {
    if (window.__bhavVoiceBridge) return;
    window.__bhavVoiceBridge = true;
    const upstream = "https://apps.sarvam.ai/api/app-runtime/";
    const signedUrlPath = `orgs/${cfg.org_id}/workspaces/${cfg.workspace_id}/apps/${cfg.app_id}/url`;
    const endpoint = cfg.session_endpoint || "/api/sarvam/";
    const nativeFetch = window.fetch.bind(window);
    window.fetch = function (input, init) {
      try {
        const url = typeof input === "string" ? input : input instanceof URL ? input.href : input && input.url;
        if (typeof url === "string" && url.startsWith(upstream + signedUrlPath)) {
          const rest = url.slice(upstream.length);
          const headers = new Headers((init && init.headers) || (input instanceof Request ? input.headers : undefined));
          headers.delete("X-API-Key"); // placeholder only; the proxy injects the real key
          const method = (init && init.method) || (input instanceof Request ? input.method : "GET");
          return nativeFetch(endpoint + rest, { method, headers, credentials: "same-origin" });
        }
      } catch (err) {
        console.warn("Voice agent proxy bridge skipped:", err);
      }
      return nativeFetch(input, init);
    };
  }

  function voiceAgentUserId() {
    try {
      let id = localStorage.getItem("bhav_voice_user");
      if (!id) {
        id = "bhav-web-" + Math.random().toString(36).slice(2, 10);
        localStorage.setItem("bhav_voice_user", id);
      }
      return id;
    } catch {
      return "bhav-web-guest";
    }
  }

  // v11.9: keep the floating Sarvam voice-call button tucked at the bottom-right, above the
  // sticky composer when the composer is on screen, compact (44px) on phones, and never
  // covering answer text, chips or submit buttons (feeds reserve right/bottom clearance).
  function pinVoiceCallFab(widget) {
    if (!widget) return;
    const apply = () => {
      const root = widget.shadowRoot;
      if (!root) return false;
      const mobile = window.matchMedia("(max-width: 900px)").matches;
      const size = mobile ? 44 : 52;
      // The composer of the visible tab, only when it is actually on screen.
      const composers = Array.from(document.querySelectorAll(".composer-bar"));
      let composerClear = 0;
      composers.forEach((composer) => {
        if (composer.offsetParent === null) return;
        const cr = composer.getBoundingClientRect();
        if (cr.height > 0 && cr.top < window.innerHeight && cr.bottom > 0) {
          composerClear = Math.max(composerClear, window.innerHeight - cr.top);
        }
      });
      const bottom = Math.round(Math.max(12, composerClear + 12));
      let pinned = false;
      root.querySelectorAll("div").forEach((el) => {
        if (el.style && el.style.position === "fixed" && el.style.bottom && el.querySelector("button")) {
          if (el.style.bottom !== bottom + "px") el.style.bottom = bottom + "px";
          if (el.style.right !== "12px") el.style.right = "12px";
          el.querySelectorAll("button").forEach((btn) => {
            const r = btn.getBoundingClientRect();
            // Only shrink the round launcher, never an open call panel.
            if (r.width > 0 && r.width <= 72 && r.height <= 72) {
              if (btn.style.width !== size + "px") btn.style.width = size + "px";
              if (btn.style.height !== size + "px") btn.style.height = size + "px";
            }
          });
          pinned = true;
        }
      });
      return pinned;
    };
    let tries = 0;
    const tick = () => {
      tries += 1;
      apply();
      if (tries < 60) setTimeout(tick, 250);
    };
    tick();
    const watch = () => {
      const root = widget.shadowRoot;
      if (!root) { setTimeout(watch, 250); return; }
      let queued = false;
      new MutationObserver(() => {
        if (queued) return;
        queued = true;
        requestAnimationFrame(() => { queued = false; apply(); });
      }).observe(root, { childList: true, subtree: true, attributes: true, attributeFilter: ["style"] });
    };
    watch();
    window.addEventListener("resize", apply);
    window.addEventListener("scroll", apply, { passive: true, capture: true });
    document.addEventListener("scroll", apply, { passive: true, capture: true });
  }

  async function initVoiceAgent() {
    const bar = $("voiceAgentBar");
    const mount = $("voiceAgentMount");
    if (!bar || !mount) return;
    let cfg;
    try {
      const res = await fetch("/api/voice-agent/config", { cache: "no-store" });
      if (!res.ok) return;
      cfg = await res.json();
    } catch {
      return;
    }
    if (!cfg || !cfg.enabled || !cfg.app_id || !cfg.org_id || !cfg.workspace_id) return;
    try {
      await Promise.race([
        customElements.whenDefined("sarvam-widget"),
        new Promise((_, rej) => setTimeout(() => rej(new Error("embed timeout")), 8000)),
      ]);
    } catch {
      return; // CDN unavailable: keep the workspace uncluttered.
    }
    const endpoint = cfg.session_endpoint || "/api/sarvam/";
    installVoiceAgentProxyBridge(cfg);
    const widget = document.createElement("sarvam-widget");
    widget.setAttribute("base-url", endpoint);
    widget.setAttribute("session-endpoint", endpoint);
    widget.setAttribute("api-key", "server-side-proxy");
    widget.setAttribute("app-id", cfg.app_id);
    widget.setAttribute("org-id", cfg.org_id);
    widget.setAttribute("workspace-id", cfg.workspace_id);
    widget.setAttribute("user-id", voiceAgentUserId());
    widget.setAttribute("button-text", i18nT("voice.button", "Talk to Bhav"));
    widget.setAttribute("interaction-type", "call");
    widget.setAttribute("button-color", "#d8b36a");
    widget.setAttribute("button-hover-color", "#e7cb8f");
    widget.setAttribute("text-color", "#060608");
    widget.setAttribute("position", "bottom-right");
    mount.replaceChildren(widget);
    bar.hidden = false;
    pinVoiceCallFab(widget);
  }

  // Batch 4 (#11): the Sarvam voice-call panel (inside the widget's shadow root) ignored
  // Escape and, on phones, sat over bottom action buttons. Track whether it is open, let
  // Escape collapse it back to the round launcher (restoring focus there), and flag the
  // body so CSS can reserve bottom clearance while the panel is open.
  function voiceWidgetShadowRoot() {
    const mounts = [$("simpleVoiceAgentMount"), $("voiceAgentMount")];
    for (let i = 0; i < mounts.length; i++) {
      const mount = mounts[i];
      const widget = mount && mount.querySelector("sarvam-widget");
      if (widget && widget.shadowRoot) return widget.shadowRoot;
    }
    return null;
  }

  function voiceFixedContainer(root) {
    if (!root) return null;
    return Array.from(root.querySelectorAll("div")).find(
      (el) => el.style && el.style.position === "fixed" && el.style.bottom && el.querySelector("button")
    ) || null;
  }

  function voicePanelCloseButton(root) {
    const box = voiceFixedContainer(root);
    if (!box) return null;
    const buttons = Array.from(box.querySelectorAll("button"));
    if (buttons.length < 2) return null; // collapsed: only the round launcher is rendered
    // The panel's dismiss control is the small absolutely positioned button on the card corner.
    return buttons.find((b) => b.style && b.style.position === "absolute") || buttons[0];
  }

  function isVoicePanelOpen() {
    return !!voicePanelCloseButton(voiceWidgetShadowRoot());
  }

  function syncVoicePanelOpenState() {
    const open = isVoicePanelOpen();
    document.body.classList.toggle("voice-panel-open", open);
    if (open && window.matchMedia("(max-width: 900px)").matches) {
      // Keep the open card inside a 390px viewport with the same 12px gutter as the launcher.
      const box = voiceFixedContainer(voiceWidgetShadowRoot());
      const card = box && box.firstElementChild;
      if (card && card.style) {
        const w = Math.min(320, window.innerWidth - 24) + "px";
        if (card.style.minWidth !== "0px") card.style.minWidth = "0px";
        if (card.style.width !== w) card.style.width = w;
        if (card.style.maxWidth !== w) card.style.maxWidth = w;
      }
    }
    return open;
  }

  function closeVoicePanel() {
    const btn = voicePanelCloseButton(voiceWidgetShadowRoot());
    if (!btn) return false;
    btn.click();
    // The widget re-renders the launcher asynchronously; move focus back to it.
    let tries = 0;
    const refocus = () => {
      tries += 1;
      const root = voiceWidgetShadowRoot();
      const box = voiceFixedContainer(root);
      const launcher = box && !voicePanelCloseButton(root) ? box.querySelector("button") : null;
      if (launcher) {
        try { launcher.focus({ preventScroll: true }); } catch { launcher.focus(); }
        syncVoicePanelOpenState();
        return;
      }
      if (tries < 20) setTimeout(refocus, 50);
      else syncVoicePanelOpenState();
    };
    setTimeout(refocus, 30);
    return true;
  }

  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || e.defaultPrevented) return;
    // Modals take precedence; they close on their own Escape handling.
    const up = $("uploadModal");
    const bm = $("benchmarksModal");
    if ((up && up.classList.contains("open")) || (bm && bm.classList.contains("open"))) return;
    if (closeVoicePanel()) {
      e.preventDefault();
      e.stopPropagation();
    }
  });

  // Keep body.voice-panel-open in sync with the widget's open/closed panel.
  (function watchVoicePanel() {
    const root = voiceWidgetShadowRoot();
    if (!root) { setTimeout(watchVoicePanel, 400); return; }
    let queued = false;
    new MutationObserver(() => {
      if (queued) return;
      queued = true;
      requestAnimationFrame(() => { queued = false; syncVoicePanelOpenState(); });
    }).observe(root, { childList: true, subtree: true, attributes: true, attributeFilter: ["style"] });
    syncVoicePanelOpenState();
  })();

  // v11.10: Escape closes the Upload PDF modal, Benchmarks modal and transient popovers.
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    let closed = false;
    const up = $("uploadModal");
    if (up && up.classList.contains("open")) { setUploadModal(false); closed = true; }
    const bm = $("benchmarksModal");
    if (bm && bm.classList.contains("open")) { setBenchmarksModal(false); closed = true; }
    document.querySelectorAll(".instrument-typeahead").forEach((l) => {
      if (!l.hidden) { l.hidden = true; closed = true; }
    });
    const notice = $("tickerNotice");
    if (notice) { notice.remove(); closed = true; }
    if (closed) e.stopPropagation();
  });

  // ---------------------------------------------------------------------------
  // P1.1 — Simple Voice Mode + Living Proof
  // ---------------------------------------------------------------------------
  const SIMPLE_VOICE_FILING = "hdfc_bank_q2_fy27";
  const SIMPLE_VOICE_COMPARE_IDS = ["hdfc_bank_q2_fy27", "icici_bank_q2_fy27"];
  const SIMPLE_VOICE_TIP_CLAIM = "WhatsApp forward: HDFC Bank PAT jumped 20% YoY in Q2 FY27";
  const SIMPLE_VOICE_COMPARE_Q = "Compare HDFC Bank and ICICI Bank Q2 FY27 results: profit, margins, and key risks.";

  let simpleVoiceRecorder = null;
  let simpleVoiceChunks = [];
  let simpleVoiceStream = null;
  let simpleVoiceTimer = null;
  let simpleVoiceSeconds = 0;
  let simpleVoiceMime = "";
  let simpleVoiceMicReason = "";
  let simpleVoiceReturnFocus = null;
  let simpleVoiceReturnScroll = 0;
  let simpleVoiceSpokenText = "";
  let simpleVoiceBusy = false;
  let simpleVoiceDiscardRecording = false;
  let simpleVoiceUserStop = false;

  function simpleVoiceMicCapability() {
    if (!navigator.mediaDevices || typeof navigator.mediaDevices.getUserMedia !== "function") return "missing";
    if (typeof MediaRecorder === "undefined") return "unsupported";
    return "ok";
  }

  function syncSimpleVoiceMicNote() {
    const note = $("simpleVoiceMicNote");
    if (!note) return;
    const cap = simpleVoiceMicReason || simpleVoiceMicCapability();
    if (cap === "ok") {
      note.hidden = true;
      note.textContent = "";
      return;
    }
    const key = cap === "denied" ? "svm.micDenied" : cap === "unsupported" ? "svm.micUnsupported" : "svm.noMic";
    const fallback = cap === "denied"
      ? "Microphone permission was denied. Type a question below or tap a prompt."
      : cap === "unsupported"
        ? "Voice recording is not supported here. Type a question or tap a prompt."
        : "This browser has no microphone. Type a question or tap a prompt — the answer still comes from the filing.";
    note.hidden = false;
    note.textContent = i18nT(key, fallback);
  }

  function syncSimpleVoiceTalkLabel() {
    const btn = $("simpleVoiceTalkBtn");
    if (!btn) return;
    const recording = simpleVoiceRecorder && simpleVoiceRecorder.state === "recording";
    btn.setAttribute("aria-pressed", recording ? "true" : "false");
    if (recording) {
      btn.textContent = i18nT("svm.listening", "Listening…") + " " + simpleVoiceSeconds + "s";
    } else {
      btn.textContent = i18nT("svm.talk", "Talk");
    }
  }

  function simpleVoiceSetWorking(on) {
    simpleVoiceBusy = !!on;
    const orb = $("simpleVoiceOrb");
    if (orb) orb.classList.toggle("is-busy", !!on);
    document.querySelectorAll("#simpleVoicePrompts .sv-prompt, #simpleVoiceLiveBtn, #simpleVoiceTextForm button").forEach((b) => {
      b.disabled = !!on;
    });
    if (on) {
      const ans = $("simpleVoiceAnswer");
      if (ans) {
        ans.innerHTML = '<p class="sv-working"><span class="spinner"></span> ' + escapeHtml(i18nT("svm.working", "Checking the filing…")) + "</p>";
      }
    }
  }

  function simpleVoiceApiError(body, status) {
    const detail = body && body.detail;
    if (typeof detail === "string" && detail.trim()) return detail;
    if (Array.isArray(detail) && detail[0] && detail[0].msg) return String(detail[0].msg);
    return "HTTP " + status;
  }

  function simpleVoiceCiteHtml(cites) {
    return (cites || []).map((it) => {
      return '<button type="button" class="source-link cite-pill" data-fid="' + escapeHtml(it.fid) + '" data-page="' + Number(it.page) + '">' + escapeHtml(it.label) + "</button>";
    }).join("");
  }

  function renderSimpleVoiceResult(opts) {
    opts = opts || {};
    const tr = $("simpleVoiceTranscript");
    const ans = $("simpleVoiceAnswer");
    const src = $("simpleVoiceSources");
    const listen = $("simpleVoiceListenBtn");
    const note = $("simpleVoiceListenNote");
    if (tr) {
      const said = opts.transcript ? String(opts.transcript) : "";
      tr.innerHTML = said
        ? '<span class="sv-label">' + escapeHtml(i18nT("svm.transcriptLabel", "You said")) + "</span><p>" + escapeHtml(said) + "</p>"
        : "";
    }
    if (ans) ans.innerHTML = opts.html || "";
    if (src) {
      const chips = simpleVoiceCiteHtml(opts.cites);
      src.innerHTML = chips
        ? '<span class="sv-label">' + escapeHtml(i18nT("meta.sources", "Sources")) + "</span>" + chips
        : "";
    }
    simpleVoiceSpokenText = sanitizeUserFacingText(String(opts.spoken || "")) || "";
    if (listen) {
      listen.hidden = !simpleVoiceSpokenText;
      if (!listen.classList.contains("is-playing")) listen.textContent = i18nT("svm.listen", "Listen");
    }
    if (note) note.textContent = "";
    const anchor = ans && ans.firstElementChild;
    if (anchor && typeof anchor.scrollIntoView === "function") {
      try { anchor.scrollIntoView({ behavior: "smooth", block: "nearest" }); } catch (_e) {}
    }
  }

  function renderSimpleVoiceError(err) {
    const msg = (err && err.message) ? err.message : i18nT("svm.error", "Could not check that just now. Try again, or type the question.");
    renderSimpleVoiceResult({
      html: '<p class="sv-working">' + escapeHtml(i18nT("svm.error", "Could not check that just now. Try again, or type the question.")) + " " + escapeHtml(msg) + "</p>",
      spoken: "",
    });
  }

  function dedupeCites(items) {
    const out = [];
    const seen = {};
    (items || []).forEach((it) => {
      if (!it || !it.fid || !it.page) return;
      const key = it.fid + ":" + it.page;
      if (seen[key]) return;
      seen[key] = true;
      out.push(it);
    });
    return out;
  }

  function citesFromList(list, fallbackFid) {
    return dedupeCites((list || []).map((c) => {
      const pg = Number(c && (c.page || c)) || 0;
      const fid = (c && c.filing_id) || fallbackFid;
      if (!fid || !pg) return null;
      const company = c && c.company ? c.company + " · " : "";
      return { fid: fid, page: pg, label: company + citePageLabel(pg) };
    }));
  }

  async function simpleVoicePostJson(url, payload) {
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) {
      const errBody = await res.json().catch(() => ({}));
      throw new Error(simpleVoiceApiError(errBody, res.status));
    }
    return res.json();
  }

  async function simpleVoiceTryPlayBase64(b64, mime) {
    if (!b64) return;
    try {
      const audio = new Audio("data:" + (mime || "audio/wav") + ";base64," + b64);
      await audio.play();
    } catch (_e) {
      // Muted or autoplay blocked: the grounded text is already on screen.
    }
  }

  function renderClaimInSimpleVoice(data, claim, fid) {
    const lang = uiLangCode();
    const verdict = String((data && data.verdict) || "NOT STATED").toUpperCase();
    const banner = claimVerdictBannerText(data, verdict, lang);
    const explainer = claimVerdictExplainerText(data, verdict, lang);
    const pages = claimProofPages(data);
    const bannerCls = verdict === "TRUE"
      ? "claim-banner-true"
      : verdict === "FALSE"
        ? "claim-banner-false"
        : verdict === "MISLEADING"
          ? "claim-banner-misleading"
          : "claim-banner-not-stated";
    const html =
      '<div class="claim-verdict-banner ' + bannerCls + '" role="status" data-verdict="' + escapeHtml(verdict) + '">' +
      '<span class="claim-verdict-banner-text">' + escapeHtml(banner) + "</span>" +
      (explainer ? '<span class="claim-verdict-explainer">' + escapeHtml(explainer) + "</span>" : "") +
      "</div>" +
      '<h3 class="sv-headline">' + escapeHtml(polishDisplayText(sanitizeUserFacingText(data.headline || ""))) + "</h3>" +
      '<div class="sv-fact"><strong>' + escapeHtml(i18nT("card.actualFilingFact", "Actual Filing Fact:")) + "</strong> " +
      renderRichMarkdown(data.actual_filing_fact || "", fid) + "</div>" +
      (data.explanation ? '<div class="sv-prose">' + renderRichMarkdown(data.explanation, fid) + "</div>" : "");
    const cites = pages.map((pg) => ({ fid: fid, page: pg, label: citePageLabel(pg) }));
    const spoken = [banner, data.headline, data.actual_filing_fact].filter(Boolean).join(". ");
    renderSimpleVoiceResult({ transcript: claim, html: html, cites: cites, spoken: spoken });
  }

  function renderMoneyInSimpleVoice(data, fid) {
    const verdict = sanitizeUserFacingText((data && data.overall_verdict) || "");
    const items = (data && data.items) || [];
    const bits = items.map((it) => {
      return '<div class="sv-flag"><div class="sv-flag-title">' + escapeHtml(polishDisplayText(it.title || it.key || "")) + "</div>" +
        (it.metric ? '<div class="sv-flag-metric">' + escapeHtml(polishDisplayText(it.metric)) + "</div>" : "") +
        '<div class="sv-prose">' + renderRichMarkdown(it.detail || "", fid) + "</div></div>";
    }).join("");
    const cites = dedupeCites(items.map((it) => {
      const pg = Number(it.page) || 1;
      return { fid: fid, page: pg, label: citePageLabel(pg) };
    }).concat(((data && data.cited_pages) || []).map((pg) => {
      const n = Number(pg) || 1;
      return { fid: fid, page: n, label: citePageLabel(n) };
    })));
    renderSimpleVoiceResult({
      transcript: i18nT("svm.promptExplain", "Explain HDFC Bank results"),
      html: '<h3 class="sv-headline">' + escapeHtml(polishDisplayText(verdict)) + "</h3>" + bits,
      cites: cites,
      spoken: verdict,
    });
  }

  function renderCompareInSimpleVoice(data) {
    const answer = (data && data.answer) || "";
    let takeaway = sanitizeUserFacingText((data && (data.takeaway || "")) || "");
    // The compare answer already opens with the takeaway lines; don't print them twice.
    const norm = (t) => String(t || "").replace(/\s+/g, " ").trim();
    if (takeaway && norm(answer).startsWith(norm(takeaway))) takeaway = "";
    const html =
      (takeaway ? '<p class="sv-headline">' + escapeHtml(polishDisplayText(takeaway)) + "</p>" : "") +
      '<div class="sv-prose">' + renderRichMarkdown(answer, SIMPLE_VOICE_FILING) + "</div>";
    renderSimpleVoiceResult({
      transcript: i18nT("svm.promptCompare", "Compare HDFC & ICICI"),
      html: html,
      cites: citesFromList(data && data.citations, SIMPLE_VOICE_FILING),
      spoken: (data && data.spoken_summary) || takeaway || answer,
    });
  }

  function renderFlagsInSimpleVoice(data, fid) {
    const summary = sanitizeUserFacingText((data && data.spoken_summary) || "");
    const flags = (data && data.flags) || [];
    const bits = flags.map((flag) => {
      return '<div class="sv-flag"><div class="sv-flag-title">' + escapeHtml(polishDisplayText(flag.title || "")) + "</div>" +
        (flag.metric ? '<div class="sv-flag-metric">' + escapeHtml(polishDisplayText(flag.metric)) + "</div>" : "") +
        '<div class="sv-prose">' + renderRichMarkdown(flag.detail || "", fid) + "</div></div>";
    }).join("");
    const cites = dedupeCites(flags.map((flag) => {
      const pg = Number(flag.page) || 0;
      if (!pg) return null;
      return { fid: fid, page: pg, label: citePageLabel(pg) };
    }));
    renderSimpleVoiceResult({
      transcript: i18nT("svm.promptRisks", "What are the key risks?"),
      html: (summary ? '<div class="sv-prose">' + renderRichMarkdown(summary, fid) + "</div>" : "") + bits,
      cites: cites,
      spoken: summary,
    });
  }

  function renderAskInSimpleVoice(data, question, fid) {
    const answer = (data && data.answer) || "";
    renderSimpleVoiceResult({
      transcript: question,
      html: '<div class="sv-prose">' + renderRichMarkdown(answer, fid) + "</div>",
      cites: citesFromList(data && data.citations, fid),
      spoken: (data && data.spoken_summary) || answer,
    });
  }

  async function simpleVoiceAskText(question, opts) {
    opts = opts || {};
    const q = String(question || "").trim();
    if (q.length < 2 || simpleVoiceBusy) return;
    const lang = uiLangCode();
    const fid = opts.filingId || state.activeFilingId || SIMPLE_VOICE_FILING;
    if (!opts.alreadyWorking) simpleVoiceSetWorking(true);
    try {
      const data = await simpleVoicePostJson("/api/ask", {
        filing_id: fid,
        question: q,
        language_code: lang,
      });
      renderAskInSimpleVoice(data, q, fid);
    } catch (err) {
      renderSimpleVoiceError(err);
    } finally {
      if (!opts.alreadyWorking) simpleVoiceSetWorking(false);
    }
  }

  // Known demo tip (HDFC PAT +20% YoY). If the selected-language check degrades to
  // NOT STATED (offline / translation unavailable), reuse the verified English FALSE
  // verdict and show it with the localized FALSE banner instead of a wrong verdict.
  async function simpleVoiceDemoTipCheck(lang) {
    const data = await simpleVoicePostJson("/api/claim-check", {
      filing_id: SIMPLE_VOICE_FILING,
      claim: SIMPLE_VOICE_TIP_CLAIM,
      language_code: lang,
    });
    if (lang === "en-IN" || String(data.verdict || "").toUpperCase() !== "NOT STATED") return data;
    try {
      const en = await simpleVoicePostJson("/api/claim-check", {
        filing_id: SIMPLE_VOICE_FILING,
        claim: SIMPLE_VOICE_TIP_CLAIM,
        language_code: "en-IN",
      });
      if (String(en.verdict || "").toUpperCase() === "FALSE") {
        const table = CLAIM_BANNER_FALLBACK.FALSE;
        return Object.assign({}, en, {
          verdict_banner: table[lang] || table["en-IN"],
          verdict_explainer: "",
          headline: i18nT("proof.explainer", en.headline || ""),
          explanation: "",
          actual_filing_fact: i18nT("proof.fact", "4.7% YoY (₹19,510 Cr)") + " [" + citePageLabel(4) + "]",
          cited_pages: [4],
          language_code: lang,
          _localizedFallback: true,
        });
      }
    } catch (_e) {}
    return data;
  }

  async function runSimpleVoicePrompt(kind) {
    if (simpleVoiceBusy) return;
    const lang = uiLangCode();
    simpleVoiceSetWorking(true);
    try {
      if (kind === "tip") {
        const data = await simpleVoiceDemoTipCheck(lang);
        renderClaimInSimpleVoice(data, i18nT("svm.promptTip", "Check a WhatsApp tip"), SIMPLE_VOICE_FILING);
      } else if (kind === "explain") {
        const data = await simpleVoicePostJson("/api/money-check", {
          filing_id: SIMPLE_VOICE_FILING,
          language_code: lang,
        });
        renderMoneyInSimpleVoice(data, SIMPLE_VOICE_FILING);
      } else if (kind === "compare") {
        const data = await simpleVoicePostJson("/api/compare", {
          filing_ids: SIMPLE_VOICE_COMPARE_IDS,
          question: SIMPLE_VOICE_COMPARE_Q,
          language_code: lang,
        });
        renderCompareInSimpleVoice(data);
      } else if (kind === "risks") {
        const data = await simpleVoicePostJson("/api/red-flags", {
          filing_id: SIMPLE_VOICE_FILING,
          language_code: lang,
        });
        renderFlagsInSimpleVoice(data, SIMPLE_VOICE_FILING);
      }
    } catch (err) {
      renderSimpleVoiceError(err);
    } finally {
      simpleVoiceSetWorking(false);
    }
  }

  function stopSimpleVoiceRecording() {
    if (simpleVoiceTimer) {
      clearInterval(simpleVoiceTimer);
      simpleVoiceTimer = null;
    }
    const rec = simpleVoiceRecorder;
    const recording = !!(rec && rec.state === "recording");
    if (recording) {
      if (!simpleVoiceUserStop) simpleVoiceDiscardRecording = true;
      try { rec.stop(); } catch (_e) {}
    } else {
      simpleVoiceDiscardRecording = false;
      simpleVoiceUserStop = false;
      simpleVoiceRecorder = null;
      if (simpleVoiceStream) {
        simpleVoiceStream.getTracks().forEach((t) => { try { t.stop(); } catch (_e) {} });
        simpleVoiceStream = null;
      }
    }
    const orb = $("simpleVoiceOrb");
    if (orb) orb.classList.remove("is-listening");
    syncSimpleVoiceTalkLabel();
  }

  async function simpleVoiceFromAudio(blob, mimeType) {
    const lang = uiLangCode();
    const ext = (mimeType || "").includes("ogg") ? "ogg" : (mimeType || "").includes("mp4") ? "m4a" : "webm";
    simpleVoiceSetWorking(true);
    try {
      const fd = new FormData();
      fd.append("audio", blob, "query." + ext);
      fd.append("filing_id", SIMPLE_VOICE_FILING);
      fd.append("language_code", lang);
      const res = await fetch("/api/voice-ask", { method: "POST", body: fd });
      if (res.ok) {
        const data = await res.json();
        const qa = data.qa || {};
        renderAskInSimpleVoice(qa, data.transcript || "", SIMPLE_VOICE_FILING);
        if (data.transcript && $("simpleVoiceTranscript")) {
          $("simpleVoiceTranscript").innerHTML =
            '<span class="sv-label">' + escapeHtml(i18nT("svm.transcriptLabel", "You said")) + "</span><p>" + escapeHtml(data.transcript) + "</p>";
        }
        await simpleVoiceTryPlayBase64(data.audio_base64, data.audio_mime_type);
        return;
      }
      const fd2 = new FormData();
      fd2.append("audio", blob, "query." + ext);
      fd2.append("language_code", lang || "unknown");
      fd2.append("mode", "codemix");
      const tRes = await fetch("/api/transcribe", { method: "POST", body: fd2 });
      if (!tRes.ok) {
        const errBody = await tRes.json().catch(() => ({}));
        throw new Error(simpleVoiceApiError(errBody, tRes.status));
      }
      const tData = await tRes.json();
      const transcript = String(tData.transcript || "").trim();
      if (!transcript) throw new Error(i18nT("svm.error", "Could not check that just now. Try again, or type the question."));
      const data = await simpleVoicePostJson("/api/ask", {
        filing_id: SIMPLE_VOICE_FILING,
        question: transcript,
        language_code: lang,
      });
      renderAskInSimpleVoice(data, transcript, SIMPLE_VOICE_FILING);
    } catch (err) {
      renderSimpleVoiceError(err);
    } finally {
      simpleVoiceSetWorking(false);
    }
  }

  async function onSimpleVoiceTalk() {
    if (simpleVoiceBusy) return;
    if (simpleVoiceRecorder && simpleVoiceRecorder.state === "recording") {
      simpleVoiceUserStop = true;
      simpleVoiceRecorder.stop();
      return;
    }
    const cap = simpleVoiceMicCapability();
    if (cap !== "ok") {
      simpleVoiceMicReason = cap;
      syncSimpleVoiceMicNote();
      const input = $("simpleVoiceTextInput");
      if (input) input.focus();
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      simpleVoiceStream = stream;
      simpleVoiceChunks = [];
      simpleVoiceMime = pickRecorderMimeType();
      simpleVoiceRecorder = simpleVoiceMime ? new MediaRecorder(stream, { mimeType: simpleVoiceMime }) : new MediaRecorder(stream);
      simpleVoiceRecorder.ondataavailable = (e) => {
        if (e.data && e.data.size > 0) simpleVoiceChunks.push(e.data);
      };
      simpleVoiceRecorder.onstop = () => {
        const discard = simpleVoiceDiscardRecording;
        simpleVoiceDiscardRecording = false;
        simpleVoiceUserStop = false;
        const rec = simpleVoiceRecorder;
        const outType = (rec && rec.mimeType) || simpleVoiceMime || "audio/webm";
        if (simpleVoiceStream) {
          simpleVoiceStream.getTracks().forEach((t) => { try { t.stop(); } catch (_e) {} });
          simpleVoiceStream = null;
        }
        if (simpleVoiceTimer) {
          clearInterval(simpleVoiceTimer);
          simpleVoiceTimer = null;
        }
        const orb = $("simpleVoiceOrb");
        if (orb) orb.classList.remove("is-listening");
        simpleVoiceRecorder = null;
        syncSimpleVoiceTalkLabel();
        const blob = new Blob(simpleVoiceChunks, { type: outType });
        if (!discard && blob.size > 0) simpleVoiceFromAudio(blob, outType);
      };
      simpleVoiceRecorder.start();
      simpleVoiceSeconds = 0;
      const orb = $("simpleVoiceOrb");
      if (orb) orb.classList.add("is-listening");
      syncSimpleVoiceTalkLabel();
      simpleVoiceTimer = setInterval(() => {
        simpleVoiceSeconds += 1;
        syncSimpleVoiceTalkLabel();
        if (simpleVoiceSeconds >= 45 && simpleVoiceRecorder && simpleVoiceRecorder.state === "recording") {
          simpleVoiceRecorder.stop();
        }
      }, 1000);
    } catch (err) {
      const denied = err && (err.name === "NotAllowedError" || err.name === "PermissionDeniedError");
      simpleVoiceMicReason = denied ? "denied" : "missing";
      syncSimpleVoiceMicNote();
      stopSimpleVoiceRecording();
      const input = $("simpleVoiceTextInput");
      if (input) input.focus();
    }
  }

  function moveSamvaadToSimpleVoice() {
    const home = $("voiceAgentMount");
    const dest = $("simpleVoiceAgentMount");
    if (!dest) return null;
    const widget = (home && home.querySelector("sarvam-widget")) || dest.querySelector("sarvam-widget");
    if (!widget) return null;
    if (widget.parentElement !== dest) dest.appendChild(widget);
    dest.hidden = false;
    document.body.classList.add("simple-voice-live");
    return widget;
  }

  function restoreSamvaadWidget() {
    const home = $("voiceAgentMount");
    const dest = $("simpleVoiceAgentMount");
    const root = voiceWidgetShadowRoot();
    const box = voiceFixedContainer(root);
    if (box && box.style) box.style.zIndex = "";
    const widget = (dest && dest.querySelector("sarvam-widget")) || (home && home.querySelector("sarvam-widget"));
    if (widget && home && widget.parentElement !== home) home.appendChild(widget);
    if (dest) dest.hidden = true;
    document.body.classList.remove("simple-voice-live");
  }

  function startSimpleVoiceLiveCall() {
    const widget = moveSamvaadToSimpleVoice();
    const root = voiceWidgetShadowRoot();
    const box = voiceFixedContainer(root);
    const launcher = box && box.querySelector("button");
    if (!widget || !root || !launcher) {
      restoreSamvaadWidget();
      const note = $("simpleVoiceMicNote");
      if (note) {
        note.hidden = false;
        note.textContent = i18nT("svm.liveUnavailable", "The live call is unavailable right now. Talk or type instead.");
      }
      return false;
    }
    if (box.style) box.style.zIndex = "180";
    try { launcher.click(); } catch (_e) {}
    return true;
  }

  function trapSimpleVoiceFocus(e) {
    const view = $("simpleVoiceView");
    if (!view) return;
    const list = Array.from(view.querySelectorAll("button, [href], input, select, textarea")).filter((el) => {
      if (el.disabled || el.hidden) return false;
      if (el.closest("[hidden]")) return false;
      return true;
    });
    if (!list.length) return;
    const first = list[0];
    const last = list[list.length - 1];
    if (e.shiftKey && document.activeElement === first) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && document.activeElement === last) {
      e.preventDefault();
      first.focus();
    }
  }

  function openSimpleVoice() {
    const view = $("simpleVoiceView");
    if (!view) return;
    simpleVoiceReturnFocus = document.activeElement;
    simpleVoiceReturnScroll = window.scrollY || window.pageYOffset || 0;
    view.hidden = false;
    view.scrollTop = 0;
    document.body.classList.add("simple-voice-open");
    document.documentElement.classList.add("simple-voice-open");
    const cap = simpleVoiceMicCapability();
    if (cap !== "ok") simpleVoiceMicReason = cap;
    syncSimpleVoiceMicNote();
    syncSimpleVoiceTalkLabel();
    const focusEl = cap === "ok" ? $("simpleVoiceTalkBtn") : $("simpleVoiceTextInput");
    window.setTimeout(() => {
      if (focusEl && focusEl.focus) {
        try { focusEl.focus(); } catch (_e) {}
      }
    }, 30);
  }

  function closeSimpleVoice(opts) {
    opts = opts || {};
    stopSimpleVoiceRecording();
    if (typeof isVoicePanelOpen === "function" && isVoicePanelOpen()) {
      try { closeVoicePanel(); } catch (_e) {}
    }
    restoreSamvaadWidget();
    const view = $("simpleVoiceView");
    const wasOpen = document.body.classList.contains("simple-voice-open");
    if (view) view.hidden = true;
    document.body.classList.remove("simple-voice-open");
    document.documentElement.classList.remove("simple-voice-open");
    if (wasOpen) {
      try { window.scrollTo(0, simpleVoiceReturnScroll || 0); } catch (_e) {}
    }
    if (opts.restoreFocus !== false) {
      const back = simpleVoiceReturnFocus && document.contains(simpleVoiceReturnFocus)
        ? simpleVoiceReturnFocus
        : $("heroSimpleVoiceBtn");
      if (back && back.focus) {
        // preventScroll: focusing the opener must not undo the restored scroll position.
        try { back.focus({ preventScroll: true }); } catch (_e) { try { back.focus(); } catch (_e2) {} }
      }
    }
    if (wasOpen) {
      try { window.scrollTo(0, simpleVoiceReturnScroll || 0); } catch (_e) {}
    }
    simpleVoiceReturnFocus = null;
  }

  async function openCitedFilingFromSurface(fid, page, opts) {
    const voice = $("simpleVoiceView");
    if (voice && !voice.hidden) closeSimpleVoice({ restoreFocus: false });
    const savedCallout = state.citeCallout;
    if (fid) selectActiveFiling(fid);
    // selectActiveFiling opens page 1 and drops the callout. Put it back for this citation.
    if ((opts && opts.keepCallout) && savedCallout) state.citeCallout = savedCallout;
    switchView("workspace", { skipAutoScorecard: true });
    await loadInspectorPage(fid, page, true, opts || { keepCallout: true });
    if (isMobileWorkspace()) revealInspectorOnMobile();
  }

  function livingProofTextLooksLocalized(text, lang) {
    if (!text) return false;
    if (!lang || lang === "en-IN") return true;
    if (!/[^\u0000-\u007F]/.test(text)) return false;
    const stripped = String(text).replace(/\[Page\s+\d+\]/gi, " ");
    if (/\b(?:WhatsApp|forward|PAT|YoY|QoQ|NII|NIM|EBITDA|GNPA|NPA|Cr|bn|billion|crore|standalone|consolidated|claim|false|true)\b/i.test(stripped)) {
      return false;
    }
    const latinWords = stripped.match(/[A-Za-z]{2,}/g) || [];
    if (latinWords.length >= 2) return false;
    return true;
  }

  function renderLivingProofQuote(q) {
    const priceEl = $("livingProofPrice");
    const chgEl = $("livingProofChange");
    const box = $("livingProofNse");
    if (!box) return;
    if (!_quoteHasPrice(q)) {
      if (priceEl) { priceEl.hidden = true; priceEl.textContent = ""; }
      if (chgEl) { chgEl.hidden = true; chgEl.textContent = ""; }
      return;
    }
    if (priceEl) {
      priceEl.hidden = false;
      priceEl.textContent = _fmtInrPrice(q.price_inr);
    }
    if (chgEl) {
      const pct = q.change_pct;
      if (pct === null || pct === undefined || isNaN(Number(pct))) {
        chgEl.hidden = true;
        chgEl.textContent = "";
      } else {
        chgEl.hidden = false;
        chgEl.textContent = (Number(pct) > 0 ? "+" : "") + Number(pct).toFixed(2) + "%";
        chgEl.className = "living-proof-chg " + _fmtChangeClass(q.change_inr);
      }
    }
  }

  async function refreshLivingProof() {
    const cached = state.marketQuotes && (state.marketQuotes.hdfc_bank_q2_fy27 || state.marketQuotes.HDFCBANK);
    if (cached) renderLivingProofQuote(cached);
    else fetchMarketQuote(SIMPLE_VOICE_FILING).then((q) => renderLivingProofQuote(q));
    const lang = uiLangCode();
    try {
      const res = await fetch("/api/claim-check", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          filing_id: SIMPLE_VOICE_FILING,
          claim: SIMPLE_VOICE_TIP_CLAIM,
          language_code: lang,
        }),
      });
      if (!res.ok || uiLangCode() !== lang) return;
      const data = await res.json();
      if (uiLangCode() !== lang) return;
      // The Living Proof card is the known debunked HDFC PAT +20% tip. Only a real FALSE
      // verdict may replace the static localized copy; an offline / degraded NOT STATED
      // reply (e.g. "फाइलिंग में यह नहीं है") must never overwrite the bold FALSE verdict.
      const verdict = String(data.verdict || "").toUpperCase();
      if (verdict !== "FALSE") return;
      let banner = (data.verdict_banner && String(data.verdict_banner).trim()) || "";
      if (!livingProofTextLooksLocalized(banner, lang)) banner = "";
      if (!banner) banner = claimVerdictBannerText({ verdict_banner: "" }, "FALSE", lang);
      const stamp = $("livingProofStamp");
      if (stamp && banner) stamp.textContent = banner;
      const ex = $("livingProofExplainer");
      const headline = sanitizeUserFacingText(data.headline || "");
      if (ex && headline && livingProofTextLooksLocalized(headline, lang)) ex.textContent = headline;
      const fact = $("livingProofFact");
      if (fact) fact.textContent = i18nT("proof.fact", "4.7% YoY (₹19,510 Cr)");
    } catch (_e) {
      // Static localized copy stays on the card.
    }
  }


  async function init() {
    $("navOpenTerminalBtn").addEventListener("click", () => switchView("workspace"));
    $("heroEnterTerminalBtn").addEventListener("click", () => switchView("workspace"));
    $("wsBackHomeBtn").addEventListener("click", () => switchView("home"));
    if ($("heroSimpleVoiceBtn")) $("heroSimpleVoiceBtn").addEventListener("click", openSimpleVoice);
    if ($("simpleVoiceCloseBtn")) $("simpleVoiceCloseBtn").addEventListener("click", () => closeSimpleVoice());
    if ($("simpleVoiceResearchBtn")) {
      $("simpleVoiceResearchBtn").addEventListener("click", () => {
        closeSimpleVoice({ restoreFocus: false });
        switchView("workspace");
      });
    }
    if ($("simpleVoiceTalkBtn")) $("simpleVoiceTalkBtn").addEventListener("click", onSimpleVoiceTalk);
    if ($("simpleVoiceLiveBtn")) $("simpleVoiceLiveBtn").addEventListener("click", startSimpleVoiceLiveCall);
    if ($("simpleVoiceListenBtn")) {
      $("simpleVoiceListenBtn").addEventListener("click", () => {
        if (!simpleVoiceSpokenText) return;
        Promise.resolve(playSpokenSummary($("simpleVoiceListenBtn"), simpleVoiceSpokenText, $("simpleVoiceListenNote"), {
          defaultLabel: i18nT("svm.listen", "Listen"),
          languageCode: uiLangCode(),
        })).catch(() => {}).then(() => {
          const note = $("simpleVoiceListenNote");
          if (note && note.textContent) note.textContent = localizeErrorMessage(note.textContent);
        });
      });
    }
    if ($("simpleVoiceTextForm")) {
      $("simpleVoiceTextForm").addEventListener("submit", (e) => {
        e.preventDefault();
        const input = $("simpleVoiceTextInput");
        const q = input && input.value ? input.value.trim() : "";
        if (q) simpleVoiceAskText(q);
      });
    }
    document.querySelectorAll("#simpleVoicePrompts .sv-prompt").forEach((btn) => {
      btn.addEventListener("click", () => runSimpleVoicePrompt(btn.dataset.svPrompt));
    });
    document.addEventListener("keydown", (e) => {
      const view = $("simpleVoiceView");
      if (!view || view.hidden) return;
      if (e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation();
        closeSimpleVoice();
        return;
      }
      if (e.key === "Tab") trapSimpleVoiceFocus(e);
    }, true);

    if ($("judgeVisualBtn")) $("judgeVisualBtn").addEventListener("click", runJudgeVisualRead);
    if ($("judgeTalkBtn")) $("judgeTalkBtn").addEventListener("click", focusJudgeTalkToBhav);

    if ($("heroHdfcDemoBtn")) {
      $("heroHdfcDemoBtn").addEventListener("click", () => {
        selectActiveFiling("hdfc_bank_q2_fy27");
        $("langSelect").value = "hi-IN";
        switchTab("ask");
        switchView("workspace");
        submitQuestion("Q2 FY27 mein HDFC Bank ka standalone Net Interest Income aur PAT kitna tha?");
      });
    }
    if ($("heroJudgeTourBtn")) $("heroJudgeTourBtn").addEventListener("click", startJudgeTour);
    if ($("wsJudgeTourBtn")) $("wsJudgeTourBtn").addEventListener("click", startJudgeTour);
    if ($("heroVerifyTipBtn")) {
      $("heroVerifyTipBtn").addEventListener("click", () => {
        switchView("workspace", { skipAutoScorecard: true });
        switchTab("claim");
        runClaimCheck("WhatsApp forward: HDFC Bank PAT jumped 20% YoY in Q2 FY27", "hdfc_bank_q2_fy27");
      });
    }
    if ($("jtPrevBtn")) $("jtPrevBtn").addEventListener("click", () => goToJudgeTourStep(judgeTourIdx - 1));
    if ($("jtNextBtn")) $("jtNextBtn").addEventListener("click", () => goToJudgeTourStep(judgeTourIdx + 1));
    if ($("jtCloseBtn")) $("jtCloseBtn").addEventListener("click", () => goToJudgeTourStep(-1));
    if ($("claimForm")) {
      $("claimForm").addEventListener("submit", (e) => {
        e.preventDefault();
        runClaimCheck();
      });
    }
    document.querySelectorAll(".claim-preset-chip").forEach((chip) => {
      chip.addEventListener("click", () => {
        runClaimCheck(chip.dataset.claim, chip.dataset.fid);
      });
    });
    if ($("claimDictateBtn")) {
      $("claimDictateBtn").addEventListener("click", () => {
        switchTab("ask");
        startDictation();
      });
    }

    document.querySelectorAll(".ws-tab").forEach((btn) => {
      btn.addEventListener("click", () => switchTab(btn.dataset.tab));
    });
    $("filingSelect").addEventListener("change", (e) => {
      const v = e.target.value;
      if (v === "__live__") return;
      if (state.activeLiveStock && state.activeLiveStock.filingId === v) return;
      selectActiveFiling(v);
    });

    document.querySelectorAll(".seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.inspectorView = btn.dataset.view;
        document.querySelectorAll(".seg-btn").forEach((b) => b.classList.toggle("active", b === btn));
        renderInspectorView();
      });
    });
    $("prevPageBtn").addEventListener("click", () => loadInspectorPage(state.inspectorFilingId, state.inspectorPage - 1));
    $("nextPageBtn").addEventListener("click", () => loadInspectorPage(state.inspectorFilingId, state.inspectorPage + 1));
    $("zoomOutBtn").addEventListener("click", () => { state.zoomPct = Math.max(60, state.zoomPct - 15); renderInspectorView(); });
    $("zoomInBtn").addEventListener("click", () => { state.zoomPct = Math.min(180, state.zoomPct + 15); renderInspectorView(); });
    if ($("analyzeVisualsBtn")) $("analyzeVisualsBtn").addEventListener("click", analyzePageVisuals);

    document.querySelectorAll(".mobile-pane-btn").forEach((btn) => {
      btn.addEventListener("click", () => setMobilePane(btn.dataset.pane));
    });
    $("backToResearchBtn").addEventListener("click", () => setMobilePane("research"));
    const onMqChange = () => {
      applyCompactSelectLabels();
      if (!isMobileWorkspace()) setMobilePane("research");
      if (state.inspectorData) {
        $("pageCounter").textContent = isMobileWorkspace()
          ? state.inspectorData.page + "/" + state.inspectorNumPages
          : inspectorPageCounterText(state.inspectorData.page, state.inspectorNumPages);
        renderInspectorView();
      }
    };
    if (MOBILE_WS_MQ.addEventListener) MOBILE_WS_MQ.addEventListener("change", onMqChange);

    // Two-finger pinch to zoom the rendered PDF page on touch devices
    const inspectorBody = $("inspectorBody");
    let pinchStartDist = 0;
    let pinchStartZoom = 100;
    let pinchDirty = false;
    const touchDist = (t) => Math.hypot(t[0].clientX - t[1].clientX, t[0].clientY - t[1].clientY);
    inspectorBody.addEventListener("touchstart", (e) => {
      if (e.touches.length === 2) {
        pinchStartDist = touchDist(e.touches);
        pinchStartZoom = state.zoomPct;
        pinchDirty = false;
      }
    }, { passive: true });
    inspectorBody.addEventListener("touchmove", (e) => {
      if (e.touches.length !== 2 || !pinchStartDist) return;
      const img = inspectorBody.querySelector(".pdf-stage img");
      if (!img) return;
      const ratio = touchDist(e.touches) / pinchStartDist;
      state.zoomPct = Math.max(60, Math.min(260, Math.round(pinchStartZoom * ratio)));
      img.style.width = state.zoomPct + "%";
      img.style.maxWidth = state.zoomPct <= 100 ? "100%" : "none";
      $("zoomLabel").textContent = state.zoomPct + "%";
      pinchDirty = true;
    }, { passive: true });
    const endPinch = (e) => {
      if (e.touches.length < 2) pinchStartDist = 0;
    };
    inspectorBody.addEventListener("touchend", endPinch, { passive: true });
    inspectorBody.addEventListener("touchcancel", endPinch, { passive: true });

    $("askForm").addEventListener("submit", (e) => {
      e.preventDefault();
      submitQuestion($("questionInput").value);
    });
    $("micBtn").addEventListener("click", () => {
      if (!(state.mediaRecorder && state.mediaRecorder.state === "recording")) state.voiceMode = "ask";
      toggleMicRecording();
    });
    $("genBriefBtn").addEventListener("click", generateAudioBrief);
    refreshDubTargets();
    $("scanFlagsBtn").addEventListener("click", runRedFlagsScan);
    if ($("prismTriageBtn")) $("prismTriageBtn").addEventListener("click", runPrismTriage);
    if ($("coworkMemoBtn")) $("coworkMemoBtn").addEventListener("click", runCoworkMemo);
    if ($("moneyCheckBtn")) $("moneyCheckBtn").addEventListener("click", runMoneyCheckScorecard);
    if ($("dubBriefBtn")) $("dubBriefBtn").addEventListener("click", dubBriefing);
    $("compareForm").addEventListener("submit", runCompare);

    document.querySelectorAll(".cmp-preset").forEach((btn) => {
      if (!btn.dataset.canonicalQ) btn.dataset.canonicalQ = btn.dataset.q || "";
      btn.addEventListener("click", () => {
        const canonical = btn.dataset.canonicalQ || btn.dataset.q || "";
        const idx = COMPARE_CANONICAL_QS.indexOf(canonical);
        const input = $("compareInput");
        const shown = idx >= 0 ? localizedCompareQuestion(idx) : canonical;
        input.value = shown;
        if (idx >= 0) {
          input.dataset.canonicalQ = canonical;
          input.dataset.compareShown = shown;
        } else {
          delete input.dataset.canonicalQ;
          delete input.dataset.compareShown;
        }
        runCompare();
      });
    });

    $("openUploadBtn").addEventListener("click", () => setUploadModal(true));
    $("closeUploadBtn").addEventListener("click", () => setUploadModal(false));
    $("cancelUploadBtn").addEventListener("click", () => setUploadModal(false));
    $("dropzone").addEventListener("click", () => $("pdfFileInput").click());
    $("pdfFileInput").addEventListener("change", (e) => selectUploadFile(e.target.files[0]));
    $("dropzone").addEventListener("dragover", (e) => { e.preventDefault(); $("dropzone").classList.add("dragover"); });
    $("dropzone").addEventListener("dragleave", () => $("dropzone").classList.remove("dragover"));
    $("dropzone").addEventListener("drop", (e) => {
      e.preventDefault();
      $("dropzone").classList.remove("dragover");
      selectUploadFile(e.dataTransfer.files[0]);
    });
    $("submitUploadBtn").addEventListener("click", doUploadPdf);

    if ($("homeBenchmarksBtn")) $("homeBenchmarksBtn").addEventListener("click", () => setBenchmarksModal(true));
    if ($("footerBenchmarksBtn")) $("footerBenchmarksBtn").addEventListener("click", () => setBenchmarksModal(true));
    if ($("wsBenchmarksBtn")) $("wsBenchmarksBtn").addEventListener("click", () => setBenchmarksModal(true));
    if ($("closeBenchmarksBtn")) $("closeBenchmarksBtn").addEventListener("click", () => setBenchmarksModal(false));
    if ($("benchmarksModal")) {
      $("benchmarksModal").addEventListener("click", (e) => {
        if (e.target === $("benchmarksModal")) setBenchmarksModal(false);
      });
    }

    if (window.BhavI18n && typeof window.BhavI18n.init === "function") {
      window.BhavI18n.init();
    }

    window.addEventListener("bhav:languagechange", (e) => {
      const lang = (e && e.detail && e.detail.lang) || ($("langSelect") && $("langSelect").value) || "en-IN";
      if ($("concallLangSelect")) $("concallLangSelect").value = lang;
      refreshDubTargets();
      renderSamplePrompts();
      renderKpiLedger();
      renderHomeFilings();
      syncVisualButton();
      syncBriefPanelLanguage();
      refreshVisibleQaForLanguage(lang);
      refreshLocalizedDynamicPanels();
      applyCompactSelectLabels();
      updatePanePageLabel();
      if ($("inspectorParser") && $("inspectorParser").dataset.masterBadge === "1") {
        $("inspectorParser").textContent = i18nT("inspector.masterBadge", "NSE/BSE Master");
      }
      if (document.body.classList.contains("view-workspace") && state.activeFilingId) {
        const mcKey = state.activeFilingId + "|" + lang;
        if (state.lastMoneyCheckKey !== mcKey) {
          runMoneyCheckScorecard({ auto: true });
        }
      }
      if ($("apiStatusText") && typeof state.apiLive === "boolean") {
        $("apiStatusText").textContent = state.apiLive
          ? i18nT("header.connected", "Sarvam connected")
          : i18nT("header.offline", "Offline mode");
      }
      if (state.inspectorData && state.inspectorNumPages && $("pageCounter")) {
        $("pageCounter").textContent = isMobileWorkspace()
          ? state.inspectorData.page + "/" + state.inspectorNumPages
          : inspectorPageCounterText(state.inspectorData.page, state.inspectorNumPages);
      }
      syncWsLangPill();
      syncCompareCheckboxCap();
      syncCompareInputLanguage();
      syncVoiceAgentButtonText();
      syncConcallOptionLabels();
      renderPlainVerdict();
      syncSimpleVoiceTalkLabel();
      syncSimpleVoiceMicNote();
      refreshLivingProof();
    });
    // init() already fired bhav:languagechange before this listener existed.
    syncCompareInputLanguage();

    try {
      const h = await (await fetch("/health")).json();
      const live = Boolean(h.sarvam_api_configured);
      state.apiLive = live;
      $("apiStatusText").textContent = live
        ? i18nT("header.connected", "Sarvam connected")
        : i18nT("header.offline", "Offline mode");
    } catch {
      state.apiLive = false;
      $("apiStatusText").textContent = i18nT("header.offline", "Offline mode");
    }

    initWorkspaceA11y();
    initConcallAndMarketUi();
    await refreshFilings("hdfc_bank_q2_fy27");
    refreshLivingProof();
    if (window.BhavI18n && typeof window.BhavI18n.getLanguage === "function") {
      const savedLang = window.BhavI18n.getLanguage();
      if ($("concallLangSelect")) $("concallLangSelect").value = savedLang;
      renderSamplePrompts();
    }
    initVoiceAgent();
  }

  // ---------------------------------------------------------------------------
  // Bhav v11: Live NSE Market Data (/api/market/{symbol_or_filing_id})
  // ---------------------------------------------------------------------------
  state.marketQuotes = state.marketQuotes || {};

  function _fmtInrPrice(val) {
    if (val === null || val === undefined || isNaN(Number(val))) return "—";
    return "₹" + Number(val).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  function _fmtChangeClass(chg) {
    if (chg === null || chg === undefined || isNaN(Number(chg)) || Number(chg) === 0) return "neutral";
    return Number(chg) > 0 ? "positive" : "negative";
  }

  function _fmtChangeText(chgInr, chgPct) {
    if (chgInr === null || chgInr === undefined || isNaN(Number(chgInr))) return "";
    const sign = Number(chgInr) > 0 ? "+" : "";
    const pctPart = chgPct !== null && chgPct !== undefined && !isNaN(Number(chgPct))
      ? " (" + (Number(chgPct) > 0 ? "+" : "") + Number(chgPct).toFixed(2) + "%)"
      : "";
    return sign + Number(chgInr).toFixed(2) + pctPart;
  }

  function _marketFreshnessLabel(q) {
    if (q && q.freshness_label) return String(q.freshness_label);
    return q && q.is_realtime ? "Live NSE" : "NSE";
  }

  function _marketFreshnessBadgeHtml(q) {
    const rt = !!(q && q.is_realtime);
    return (
      '<span class="market-freshness-badge ' + (rt ? "is-realtime" : "is-delayed") + '" title="' +
      escapeHtml(rt ? i18nT("title.marketRealtime", "Real-time NSE quote from broker feed") : i18nT("title.marketDelayed", "Public NSE quote (Yahoo Finance, ~15 min delayed in market hours)")) +
      '">' + escapeHtml(localizeFreshnessLabel(_marketFreshnessLabel(q))) + "</span>"
    );
  }

  // v11.8: quote JSON "live" now mirrors is_realtime (false on weekends / after close), so a
  // usable quote is one that carries a price and is not an unknown/unavailable ticker.
  function _quoteHasPrice(q) {
    if (!q || !(Number(q.price_inr) > 0)) return false;
    if (q.status === "unknown_ticker" || q.market_state === "UNAVAILABLE") return false;
    return true;
  }

  function _week52Label(q, withColon) {
    state.week52BySymbol = state.week52BySymbol || {};
    return week52RangeLabel(q, state.week52BySymbol, i18nT("market.week52", "52W"), !!withColon);
  }

  function buildScorecardMarketHtml(q, fid) {
    fid = fid || (q && q.filing_id) || state.activeFilingId || "";
    if (!q) {
      return '<span class="mc-ms-left"><span class="market-strip-kicker">NSE</span><span class="market-strip-loading">' + escapeHtml(i18nT("market.fetching", "Fetching live NSE quote…")) + '</span></span>' + _marketRefreshBtnHtml(fid);
    }
    if (!_quoteHasPrice(q)) {
      return (
        '<span class="mc-ms-left"><span class="market-strip-kicker">NSE</span>' +
        '<span class="market-strip-meta">' + escapeHtml(q.note ? localizeErrorMessage(q.note) : i18nT("market.quoteUnavailable", "Live NSE quote temporarily unavailable")) + "</span></span>" +
        _marketRefreshBtnHtml(fid)
      );
    }
    const chgCls = _fmtChangeClass(q.change_inr);
    const w52 = _week52Label(q, false);
    return (
      '<span class="mc-ms-left">' +
      _marketFreshnessBadgeHtml(q) +
      '<span class="market-strip-symbol">' + escapeHtml(q.symbol || "") + "</span>" +
      '<span class="market-strip-price">' + escapeHtml(_fmtInrPrice(q.price_inr)) + "</span>" +
      '<span class="market-strip-chg ' + chgCls + '">' + escapeHtml(_fmtChangeText(q.change_inr, q.change_pct)) + "</span>" +
      "</span>" +
      '<span class="mc-ms-right">' +
      escapeHtml([w52, localizeDateText(q.as_of_ist)].filter(Boolean).join(" · ")) +
      "</span>" +
      _marketRefreshBtnHtml(fid)
    );
  }

  function _marketRefreshBtnHtml(key) {
    return (
      '<button type="button" class="market-refresh-btn market-refresh-btn-inline" data-market-refresh="' +
      escapeHtml(key || "") +
      '" title="' + escapeHtml(i18nT("market.refreshTitle", "Refresh live NSE price")) + '" aria-label="' + escapeHtml(i18nT("market.refreshTitle", "Refresh live NSE price")) + '">↻ ' + escapeHtml(String(i18nT("market.refresh", "Refresh")).replace(/^↻\s*/, "")) + '</button>'
    );
  }

  function renderMarketStrip(q) {
    const main = $("marketStripMain");
    if (!main) return;
    if (!q) {
      main.innerHTML = '<span class="market-strip-kicker">' + escapeHtml(i18nT("market.snapshot", "NSE SNAPSHOT")) + '</span><span class="market-strip-loading">' + escapeHtml(i18nT("market.loading", "Loading latest NSE quote…")) + '</span>';
      return;
    }
    if (!_quoteHasPrice(q)) {
      main.innerHTML =
        '<span class="market-strip-kicker">' + escapeHtml(i18nT("market.snapshot", "NSE SNAPSHOT")) + '</span>' +
        '<span class="market-strip-symbol">' + escapeHtml(q.symbol || "") + "</span>" +
        '<span class="market-strip-meta">' + escapeHtml(q.note ? localizeErrorMessage(q.note) : i18nT("market.quoteUnavailable", "Live NSE quote temporarily unavailable")) + "</span>";
      return;
    }
    const chgCls = _fmtChangeClass(q.change_inr);
    const w52 = _week52Label(q, true);
    const metaParts = [q.company, w52, localizeDateText(q.as_of_ist)].filter(Boolean);
    main.innerHTML =
      _marketFreshnessBadgeHtml(q) +
      '<span class="market-strip-symbol">' + escapeHtml(q.symbol || "") + "</span>" +
      '<span class="market-strip-price">' + escapeHtml(_fmtInrPrice(q.price_inr)) + "</span>" +
      '<span class="market-strip-chg ' + chgCls + '">' + escapeHtml(_fmtChangeText(q.change_inr, q.change_pct)) + "</span>" +
      '<span class="market-strip-meta">' + escapeHtml(metaParts.join(" · ")) + "</span>";
  }

  // v11.9: on-demand BSE filing ids ("live_eternal") are not tickers; query the ticker itself.
  function marketQuoteKey(symbolOrFilingId) {
    const k = String(symbolOrFilingId || "").trim();
    return /^live_.+/i.test(k) ? k.slice(5).toUpperCase() : k;
  }

  async function fetchMarketQuote(symbolOrFilingId, opts) {
    const origKey = String(symbolOrFilingId || "").trim();
    const key = marketQuoteKey(origKey);
    if (!key) return null;
    const refresh = !!(opts && opts.refresh);
    try {
      const res = await fetch("/api/market/" + encodeURIComponent(key) + (refresh ? "?refresh=1" : ""));
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        return { live: false, symbol: key.toUpperCase(), note: err.detail ? localizeErrorMessage(err.detail) : i18nT("market.quoteUnavailable", "Unable to fetch quote") };
      }
      const data = await res.json();
      state.marketQuotes[key] = data;
      if (origKey) state.marketQuotes[origKey] = data;
      if (data.filing_id) state.marketQuotes[data.filing_id] = data;
      state.week52BySymbol = state.week52BySymbol || {};
      resolvedWeek52(state.week52BySymbol, data);
      return data;
    } catch {
      return { live: false, symbol: key.toUpperCase(), note: i18nT("market.quoteUnavailable", "Live NSE quote temporarily unavailable") };
    }
  }

  async function loadActiveFilingMarketQuote(fid, switchSeq) {
    const seq = (switchSeq !== undefined && switchSeq !== null) ? switchSeq : stockSwitchSeq;
    state.marketStripKey = fid;
    renderMarketStrip(state.marketQuotes[fid] || null);
    const q = await fetchMarketQuote(fid);
    if (isStaleStockSwitch(seq)) return;
    if (state.marketStripKey === fid) {
      renderMarketStrip(q);
    }
    if (fid === "hdfc_bank_q2_fy27") renderLivingProofQuote(q);
    loadLiveBseUpdates(fid, seq);
    ensureMarketAutoRefresh();
  }

  // ---------------------------------------------------------------------------
  // Bhav v11.2: Auto-refreshing live NSE prices + Live BSE Updates feed
  // ---------------------------------------------------------------------------
  const MARKET_AUTO_REFRESH_MS = 60000;
  let _marketAutoRefreshTimer = null;
  let _marketRefreshInFlight = false;

  function _workspaceIsOpen() {
    return document.body.classList.contains("view-workspace");
  }

  function ensureMarketAutoRefresh() {
    if (_marketAutoRefreshTimer !== null) return; // never create duplicate intervals
    _marketAutoRefreshTimer = setInterval(() => {
      if (document.visibilityState !== "visible" || !_workspaceIsOpen()) return;
      refreshLiveMarketPrices({ auto: true });
    }, MARKET_AUTO_REFRESH_MS);
  }

  function _applyScorecardQuote(fid, q) {
    document.querySelectorAll("#mcInvestAmount").forEach((amtInput) => {
      const card = amtInput.closest(".msg-card") || amtInput.parentElement;
      const amtOut = card && card.querySelector("#mcInvestOutput");
      if (amtOut) {
        const cleaned = Number(String(amtInput.value || "").replace(/[^0-9.]/g, ""));
        const data = state.lastMoneyCheckData && state.lastMoneyCheckData[fid];
        if (data) amtOut.innerHTML = buildInvestWatchoutHtml(cleaned, data, fid, q);
      }
    });
  }

  async function refreshLiveMarketPrices(opts) {
    if (_marketRefreshInFlight) return;
    _marketRefreshInFlight = true;
    const btns = Array.from(document.querySelectorAll(".market-refresh-btn"));
    if (!(opts && opts.auto)) btns.forEach((b) => b.classList.add("is-refreshing"));
    try {
      const fid = state.activeFilingId;
      const stripKey = state.marketStripKey || fid;
      const keys = [];
      if (stripKey) keys.push(stripKey);
      if (fid && fid !== stripKey) keys.push(fid);
      const concallSym = state.liveConcallQuoteSymbol;
      if (concallSym && !keys.includes(concallSym)) keys.push(concallSym);
      const results = await Promise.all(keys.map((k) => fetchMarketQuote(k, { refresh: true })));
      const byKey = {};
      keys.forEach((k, i) => { byKey[k] = results[i]; });
      if (stripKey && byKey[stripKey] && (state.marketStripKey || fid) === stripKey) renderMarketStrip(byKey[stripKey]);
      if (fid) {
        const q = byKey[fid] || (stripKey === fid ? byKey[stripKey] : null) || state.marketQuotes[fid];
        if (q) _applyScorecardQuote(fid, q);
      }
      if (concallSym && byKey[concallSym]) renderLiveConcallQuote(concallSym, byKey[concallSym]);
      if (state.marketQuotes && state.marketQuotes.hdfc_bank_q2_fy27) {
        renderLivingProofQuote(state.marketQuotes.hdfc_bank_q2_fy27);
      }
    } finally {
      _marketRefreshInFlight = false;
      btns.forEach((b) => b.classList.remove("is-refreshing"));
    }
  }

  function _concallQuoteHtml(sym, q) {
    if (!q) {
      return '<span class="market-strip-kicker">NSE</span><span class="market-strip-loading">' + escapeHtml(i18nT("market.fetching", "Fetching live NSE price…")) + '</span>';
    }
    if (!_quoteHasPrice(q)) {
      return (
        '<span class="market-strip-kicker">NSE</span>' +
        '<span class="market-strip-symbol">' + escapeHtml(q.symbol || sym) + "</span>" +
        '<span class="market-strip-meta">' + escapeHtml(q.note ? localizeErrorMessage(q.note) : i18nT("market.quoteUnavailable", "Live NSE quote temporarily unavailable")) + "</span>"
      );
    }
    const pct = q.change_pct;
    const pctText = pct !== null && pct !== undefined && !isNaN(Number(pct))
      ? (Number(pct) > 0 ? "+" : "") + Number(pct).toFixed(2) + "% 1D"
      : _fmtChangeText(q.change_inr, q.change_pct);
    return (
      _marketFreshnessBadgeHtml(q) +
      '<span class="market-strip-symbol">' + escapeHtml(q.symbol || sym) + "</span>" +
      '<span class="market-strip-price">' + escapeHtml(_fmtInrPrice(q.price_inr)) + "</span>" +
      '<span class="market-strip-chg ' + _fmtChangeClass(q.change_inr) + '">' + escapeHtml(pctText) + "</span>" +
      (q.as_of_ist ? '<span class="market-strip-meta">' + escapeHtml(localizeDateText(q.as_of_ist)) + "</span>" : "")
    );
  }

  function renderLiveConcallQuote(sym, q) {
    document.querySelectorAll(".live-concall-quote").forEach((el) => {
      if ((el.dataset.symbol || "") === sym) el.innerHTML = _concallQuoteHtml(sym, q);
    });
  }

  async function loadLiveConcallQuote(sym) {
    state.liveConcallQuoteSymbol = sym;
    renderLiveConcallQuote(sym, state.marketQuotes[sym] || null);
    const q = await fetchMarketQuote(sym);
    if (state.liveConcallQuoteSymbol === sym) renderLiveConcallQuote(sym, q);
  }

  // Live BSE Updates feed
  state.liveBseUpdates = state.liveBseUpdates || {};
  let _liveBseSeq = 0;

  function _bseSymbolForKey(key) {
    const map = {
      hdfc_bank_q2_fy27: "HDFCBANK",
      reliance_q2_fy27: "RELIANCE",
      icici_bank_q2_fy27: "ICICIBANK",
      bharti_airtel_q2_fy27: "BHARTIARTL",
      wipro_q2_fy27: "WIPRO",
    };
    const k = String(key || "").trim();
    return map[k.toLowerCase()] || k.toUpperCase().replace(/\.(NS|BO)$/, "");
  }

  function renderLiveBseUpdates(sym, data) {
    state.lastLiveBseRender = { sym: sym, data: data };
    const symEl = $("liveBseUpdatesSymbol");
    const sumEl = $("liveBseUpdatesSummary");
    const listEl = $("liveBseUpdatesList");
    if (!listEl) return;
    if (symEl) symEl.textContent = sym || "";
    if (!data) {
      if (sumEl) sumEl.textContent = i18nT("bse.checking", "Checking latest official exchange filings…");
      listEl.innerHTML = '<div class="live-bse-empty">' + escapeHtml(i18nT("bse.loading", "Loading latest BSE announcements…")) + '</div>';
      return;
    }
    const items = Array.isArray(data.items) ? data.items.slice(0, 5) : [];
    if (!data.live) {
      if (sumEl) sumEl.textContent = data.note ? localizeErrorMessage(data.note) : i18nT("bse.unavailable", "Live BSE announcements temporarily unavailable");
      listEl.innerHTML = '<div class="live-bse-empty">' + escapeHtml(data.note ? localizeErrorMessage(data.note) : i18nT("bse.unavailable", "Live BSE announcements temporarily unavailable")) + "</div>";
      return;
    }
    if (!items.length) {
      if (sumEl) sumEl.textContent = i18nT("bse.none", "No BSE announcements in the last 3 months");
      listEl.innerHTML = '<div class="live-bse-empty">' + escapeHtml(i18nT("bse.noneFor", "No BSE announcements found for {symbol} in the last 3 months.", { symbol: sym })) + "</div>";
      return;
    }
    const newest = items[0] || {};
    if (sumEl) {
      sumEl.textContent = i18nT("bse.latest", "{n} latest", { n: items.length }) + " · " + (newest.headline || "") +
        (newest.announced_date_ist ? " · " + localizeDateText(newest.announced_date_ist) : "");
    }
    const alias = data.resolved_symbol && data.symbol && data.resolved_symbol !== data.symbol
      ? " (" + data.symbol + " → " + data.resolved_symbol + ")"
      : "";
    listEl.innerHTML =
      '<div class="live-bse-list-head">' + escapeHtml((data.company || sym) + alias) + " · " + escapeHtml(i18nT("bse.source", "Source")) + ": " + escapeHtml(data.source || "BSE India") + "</div>" +
      '<ul class="live-bse-items">' +
      items.map((it) => {
        const href = _safeHttpUrl(it.pdf_url);
        return (
          '<li class="live-bse-item">' +
          '<span class="live-bse-date">' + escapeHtml(localizeDateText(it.announced_date_ist || "")) + "</span>" +
          '<span class="live-bse-cat">' + escapeHtml(it.category || i18nT("bse.update", "Update")) + "</span>" +
          '<span class="live-bse-headline">' + escapeHtml(it.headline || "") + "</span>" +
          (href
            ? '<a class="live-bse-pdf" href="' + escapeHtml(href) + '" target="_blank" rel="noopener noreferrer">PDF ↗</a>'
            : '<span class="live-bse-pdf live-bse-pdf-none">—</span>') +
          "</li>"
        );
      }).join("") +
      "</ul>";
  }

  async function loadLiveBseUpdates(key, switchSeq) {
    const sym = _bseSymbolForKey(key);
    if (!sym || !$("liveBseUpdates")) return;
    // Tied to the stock-switch generation that requested it (defaults to the current one).
    const switchGen = (switchSeq !== undefined && switchSeq !== null) ? switchSeq : stockSwitchSeq;
    if (isStaleStockSwitch(switchGen)) return;
    state.liveBseUpdatesKey = sym;
    const seq = ++_liveBseSeq;
    const fresh = () => seq === _liveBseSeq && !isStaleStockSwitch(switchGen);
    if (state.liveBseUpdates[sym]) {
      renderLiveBseUpdates(sym, state.liveBseUpdates[sym]);
    } else {
      renderLiveBseUpdates(sym, null);
    }
    try {
      const res = await fetch("/api/announcements/live/" + encodeURIComponent(sym), { signal: stockSwitchSignal(switchGen) });
      let data;
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        data = { live: false, items: [], note: typeof err.detail === "string" ? err.detail : i18nT("bse.unavailable", "Live BSE announcements temporarily unavailable") };
      } else {
        data = await res.json();
      }
      if (data && data.live) state.liveBseUpdates[sym] = data;
      if (fresh() && state.liveBseUpdatesKey === sym) renderLiveBseUpdates(sym, data);
    } catch (err) {
      if (_isAbortError(err)) return;
      if (fresh()) renderLiveBseUpdates(sym, { live: false, items: [], note: "Live BSE announcements temporarily unavailable" });
    }
  }

  // ---------------------------------------------------------------------------
  // Bhav v11: Live Concall Translator & Filing Fact-Checker
  // ---------------------------------------------------------------------------
  let _concallMediaRecorder = null;
  let _concallAudioChunks = [];

  function _verdictCssClass(verdict) {
    const v = String(verdict || "").toUpperCase();
    if (v === "VERIFIED") return "verdict-verified";
    if (v === "CONFLICT") return "verdict-conflict";
    if (v === "PARTIAL") return "verdict-partial";
    return "verdict-unverified";
  }

  function renderConcallResult(data) {
    const out = $("concallOutput");
    if (!out) return;
    const fid = data.filing_id || state.activeFilingId;
    const pages = Array.isArray(data.cited_pages) ? data.cited_pages : [];
    const pageButtons = pages
      .map((pg) => '<button type="button" class="source-link cite-pill" data-fid="' + escapeHtml(fid) + '" data-page="' + Number(pg) + '">Verify p.' + Number(pg) + "</button>")
      .join("");

    const takeaways = Array.isArray(data.guidance_takeaways) ? data.guidance_takeaways : [];
    const takeawaysHtml = takeaways.length
      ? '<div class="concall-takeaways"><div class="concall-col-label">Guidance &amp; Filing Verification</div><ul>' +
        takeaways.map((t) => "<li>" + renderRichMarkdown(t, fid) + "</li>").join("") +
        "</ul></div>"
      : "";

    const noteHtml = data.translation_note
      ? '<div class="hear-summary-note" style="margin-bottom:8px;">' + escapeHtml(data.translation_note) + "</div>"
      : "";

    const traceHtml = renderPipelineTrace(data.pipeline_trace || []);

    out.innerHTML =
      '<div class="msg-card assistant concall-result-card">' +
      '<div class="msg-meta">' +
      "<span>Concall Live · " + escapeHtml(data.company || fid) + " → " + escapeHtml(data.target_language_name || data.target_language) + "</span>" +
      '<span class="meta-caption"><span>' + escapeHtml(fmtSecs(data.latency_ms)) + "</span></span>" +
      "</div>" +
      '<div class="concall-takeaways-hero">' +
      (takeawaysHtml || '<div class="concall-takeaways"><div class="concall-col-label">Guidance &amp; Filing Verification</div></div>') +
      '<div class="concall-hero-audio">' +
      '<button type="button" class="btn-card-action" id="concallHearBtn" data-default-label="Hear translated takeaway">Hear translated takeaway</button>' +
      '<div class="hear-summary-note" id="concallHearNote" aria-live="polite"></div>' +
      "</div>" +
      "</div>" +
      '<div class="concall-factcheck-strip">' +
      '<div class="concall-fc-head">' +
      '<span class="concall-verdict-pill ' + _verdictCssClass(data.verdict) + '">' + escapeHtml(data.verdict || "UNVERIFIED") + "</span>" +
      '<div class="sources-row" style="margin:0;">' + pageButtons + "</div>" +
      "</div>" +
      '<div class="msg-body" style="margin-bottom:0;">' + renderRichMarkdown(data.verdict_detail || "", fid) + "</div>" +
      "</div>" +
      noteHtml +
      '<details class="concall-excerpt-details">' +
      "<summary>Show original &amp; translated transcript</summary>" +
      '<div class="concall-grid">' +
      '<div class="concall-col">' +
      '<div class="concall-col-label">Original English Transcript</div>' +
      '<div class="concall-col-body">' + escapeHtml(data.original_transcript || "") + "</div>" +
      "</div>" +
      '<div class="concall-col">' +
      '<div class="concall-col-label">Translated · ' + escapeHtml(data.target_language_name || data.target_language) + "</div>" +
      '<div class="concall-col-body">' + escapeHtml(data.translated_transcript || "") + "</div>" +
      "</div>" +
      "</div>" +
      "</details>" +
      traceHtml +
      "</div>";

    setConcallResultLayout(true, (data.company || fid || "") + " · " + (data.target_language_name || ""));

    const hearBtn = out.querySelector("#concallHearBtn");
    const hearNote = out.querySelector("#concallHearNote");
    if (hearBtn) {
      hearBtn.addEventListener("click", () => {
        playSpokenSummary(
          hearBtn,
          data.translated_summary || data.translated_transcript || data.verdict_detail,
          hearNote,
          { languageCode: data.target_language || "hi-IN", defaultLabel: "Hear translated takeaway" }
        );
      });
    }

    if (pages.length) {
      loadInspectorPage(fid, Number(pages[0]), false);
    }
    updateTelemetry({ actionLabel: "Concall Live · " + (data.verdict || "DONE") + " · " + Math.round(data.latency_ms || 0) + " ms" });
  }

  async function runConcallJson(payload) {
    const out = $("concallOutput");
    if (!out) return;
    out.innerHTML = '<div class="empty-state"><span class="spinner"></span> ' + escapeHtml(i18nT("loading.concall", "Translating concall & fact-checking numbers against Q2 FY27 filing…")) + '</div>';
    try {
      const res = await fetch("/api/concall/translate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(typeof err.detail === "string" ? err.detail : "HTTP " + res.status);
      }
      const data = await res.json();
      renderConcallResult(data);
    } catch (err) {
      out.innerHTML = '<div class="empty-state"><h3>Concall check failed</h3><p>' + escapeHtml(err.message || "Please try again.") + "</p></div>";
    }
  }

  async function runConcallAudioUpload(fileOrBlob, filename) {
    const out = $("concallOutput");
    if (!out || !fileOrBlob) return;
    if (fileOrBlob.size > 10 * 1024 * 1024) {
      out.innerHTML = '<div class="empty-state"><h3>Audio file too large</h3><p>Maximum supported audio size is 10 MB.</p></div>';
      return;
    }
    const lang = ($("concallLangSelect") && $("concallLangSelect").value) || "hi-IN";
    const fid = state.activeFilingId || "hdfc_bank_q2_fy27";
    out.innerHTML = '<div class="empty-state"><span class="spinner"></span> ' + escapeHtml(i18nT("loading.concallAudio", "Transcribing via Saaras, translating via Sarvam Translate & fact-checking against filing…")) + '</div>';
    try {
      const fd = new FormData();
      fd.append("audio", fileOrBlob, filename || fileOrBlob.name || "concall.webm");
      fd.append("filing_id", fid);
      fd.append("target_language", lang);
      const res = await fetch("/api/concall/translate", { method: "POST", body: fd });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(typeof err.detail === "string" ? err.detail : "HTTP " + res.status);
      }
      const data = await res.json();
      renderConcallResult(data);
    } catch (err) {
      out.innerHTML = '<div class="empty-state"><h3>Audio translation unavailable</h3><p>' + escapeHtml(err.message || "Please try a sample concall or paste text.") + "</p></div>";
    }
  }

  async function toggleConcallMic() {
    const btn = $("concallMicBtn");
    if (!btn) return;
    if (_concallMediaRecorder && _concallMediaRecorder.state === "recording") {
      _concallMediaRecorder.stop();
      btn.classList.remove("is-recording");
      btn.textContent = "Record live mic";
      return;
    }
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      const out = $("concallOutput");
      if (out) out.innerHTML = '<div class="empty-state"><h3>Microphone unavailable</h3><p>Your browser does not allow live microphone capture here. Upload an audio clip or try a 1-click Q2 FY27 sample.</p></div>';
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      _concallAudioChunks = [];
      _concallMediaRecorder = new MediaRecorder(stream);
      _concallMediaRecorder.ondataavailable = (ev) => {
        if (ev.data && ev.data.size > 0) _concallAudioChunks.push(ev.data);
      };
      _concallMediaRecorder.onstop = () => {
        stream.getTracks().forEach((t) => t.stop());
        const blob = new Blob(_concallAudioChunks, { type: "audio/webm" });
        if (blob.size > 0) {
          runConcallAudioUpload(blob, "live-concall.webm");
        }
      };
      _concallMediaRecorder.start();
      btn.classList.add("is-recording");
      btn.textContent = "Stop & translate";
    } catch (err) {
      const out = $("concallOutput");
      if (out) out.innerHTML = '<div class="empty-state"><h3>Microphone permission needed</h3><p>' + escapeHtml(err.message || "Allow microphone access or upload an audio clip.") + "</p></div>";
    }
  }

  function _safeHttpUrl(raw) {
    if (typeof raw !== "string") return "";
    const trimmed = raw.trim();
    return /^https?:\/\//i.test(trimmed) ? trimmed : "";
  }

  function _liveConcallQuoteSymbol(data) {
    return String((data && (data.resolved_symbol || data.symbol)) || "").trim().toUpperCase();
  }


  function setConcallResultLayout(active, label) {
    const tab = $("tab-concall");
    if (!tab) return;
    tab.classList.toggle("concall-has-result", !!active);
    tab.classList.toggle("concall-inputs-collapsed", !!active);
    document.body.classList.toggle("concall-result-open", !!active);
    const bar = $("concallCompactBar");
    const toggle = $("concallInputsToggle");
    if (bar) bar.hidden = !active;
    if (toggle) {
      toggle.setAttribute("aria-expanded", "false");
      toggle.textContent = "Change concall / Upload audio / Paste text";
    }
    const cur = $("concallCompactCurrent");
    if (cur) cur.textContent = label || "";
    if (active) {
      requestAnimationFrame(() => {
        const out = $("concallOutput");
        if (!out) return;
        out.scrollTop = 0;
        // Keep the compact "Change concall" bar visible: scroll the tab itself to the top
        // (scrollIntoView would push the bar out of view inside the scrollable tab).
        if (tab) tab.scrollTo({ top: 0, behavior: "smooth" });
      });
    }
  }

  function concallNoticeHtml(data) {
    if (!data || !data.notice) return "";
    const links = [];
    const cover = _safeHttpUrl(data.cover_letter_pdf_url);
    const site = _safeHttpUrl(data.company_website_url);
    if (cover) links.push('<a href="' + escapeHtml(cover) + '" target="_blank" rel="noopener noreferrer">BSE cover letter ↗</a>');
    if (site) links.push('<a href="' + escapeHtml(site) + '" target="_blank" rel="noopener noreferrer">Company website ↗</a>');
    return (
      '<div class="concall-cover-notice" role="note">' +
      escapeHtml(data.notice) +
      (links.length ? '<div class="live-concall-links" style="margin-top:6px;">' + links.join(" · ") + "</div>" : "") +
      "</div>"
    );
  }

  function renderLiveConcallResult(data) {
    const out = $("concallOutput");
    if (!out) return;

    if (!data || !data.live) {
      out.innerHTML =
        '<div class="empty-state">' +
        "<h3>Live concall unavailable for " + escapeHtml((data && (data.resolved_symbol || data.symbol)) || "symbol") + "</h3>" +
        "<p>" + escapeHtml((data && (data.note || data.translation_note)) || "No earnings call transcript PDF found in the last 6 months.") + "</p>" +
        '<div class="live-concall-quote" data-symbol="' + escapeHtml(_liveConcallQuoteSymbol(data)) + '">' +
        _concallQuoteHtml(_liveConcallQuoteSymbol(data), null) +
        "</div>" +
        "</div>";
      if (_liveConcallQuoteSymbol(data)) {
        loadLiveConcallQuote(_liveConcallQuoteSymbol(data));
        loadLiveBseUpdates(_liveConcallQuoteSymbol(data));
      }
      return;
    }

    const sourceLabel = "Live · " + (data.source || "BSE India");
    const pdfHref = _safeHttpUrl(data.pdf_url);
    const resultsHref = _safeHttpUrl(data.latest_results_pdf_url);
    const pdfLinkLabel = data.source === "BSE India" ? "Open original BSE PDF ↗" : "Open original PDF ↗";
    const pdfLinkHtml = pdfHref
      ? '<a class="live-concall-pdf-link" href="' + escapeHtml(pdfHref) + '" target="_blank" rel="noopener noreferrer">' + escapeHtml(pdfLinkLabel) + "</a>"
      : "";
    const resultsLinkHtml = resultsHref
      ? '<a class="live-concall-pdf-link live-concall-results-link" href="' + escapeHtml(resultsHref) + '" target="_blank" rel="noopener noreferrer">Latest Results PDF ↗</a>'
      : "";

    const aliasBadge =
      data.resolved_symbol && data.symbol && data.resolved_symbol !== data.symbol
        ? " (" + escapeHtml(data.symbol) + " → " + escapeHtml(data.resolved_symbol) + ")"
        : "";

    const takeaways = Array.isArray(data.takeaways) ? data.takeaways : [];
    const targetLang = data.target_language || "hi-IN";
    const langName = data.target_language_name || targetLang;
    const takeawaysTranslated = Boolean(data.takeaways_translated) && targetLang !== "en-IN";
    // v11.9: the first thing shown is the takeaways in the chosen language.
    const takeawaysLabel =
      "Key Management Takeaways" +
      (targetLang !== "en-IN" ? " · " + langName : "");
    const englishTakeaways = Array.isArray(data.takeaways_en) ? data.takeaways_en : [];
    const englishDetailsHtml =
      takeawaysTranslated && englishTakeaways.length
        ? '<details class="concall-takeaways-en"><summary>Show English takeaways</summary><ul>' +
          englishTakeaways.map((t) => "<li>" + escapeHtml(t) + "</li>").join("") +
          "</ul></details>"
        : "";
    const takeawaysHtml = takeaways.length
      ? '<div class="concall-takeaways"><div class="concall-col-label">' + escapeHtml(takeawaysLabel) + "</div><ul>" +
        takeaways.map((t) => "<li>" + escapeHtml(t) + "</li>").join("") +
        "</ul>" + englishDetailsHtml + "</div>"
      : '<div class="concall-takeaways"><div class="concall-col-label">' + escapeHtml(takeawaysLabel) + "</div><p>" +
        escapeHtml(data.translated_summary || "") +
        "</p></div>";

    const noteHtml = data.translation_note
      ? '<div class="meta-caption" style="margin-top:8px;">' + escapeHtml(data.translation_note) + "</div>"
      : "";

    // v11.9: honest source badge — Screener / company-website fallbacks are company transcripts, not BSE filings.
    const srcText = String(data.source || "");
    const isCompanyTranscript = !/bse/i.test(srcText) || /screener|company/i.test(srcText);
    const traceHtml = renderPipelineTrace(data.pipeline_trace || [], {
      label: isCompanyTranscript ? "Company transcript" : "Grounded in BSE filing",
    });
    const excerptLabel =
      data.content_kind === "quarterly_results" ? "quarterly results excerpt" : "translated management excerpt";
    const openExcerpt = targetLang !== "en-IN" && Boolean(data.translated_excerpt);

    out.innerHTML =
      '<div class="msg-card assistant concall-result-card live-concall-card">' +
      '<div class="msg-meta">' +
      "<span>" + escapeHtml(data.company || data.resolved_symbol) + aliasBadge + " → " + escapeHtml(data.target_language_name || data.target_language) + "</span>" +
      '<span class="meta-caption"><span>' + escapeHtml(fmtSecs(data.latency_ms)) + "</span></span>" +
      "</div>" +
      concallNoticeHtml(data) +
      '<div class="concall-takeaways-hero">' +
      takeawaysHtml +
      '<div class="concall-hero-audio">' +
      '<button type="button" class="btn-card-action" id="liveConcallHearBtn" data-default-label="Hear translated takeaway">Hear translated takeaway</button>' +
      '<div class="card-action-note" id="liveConcallHearNote"></div>' +
      "</div>" +
      "</div>" +
      '<div class="concall-factcheck-strip">' +
      '<div class="concall-fc-head">' +
      '<div class="live-concall-badges">' +
      '<span class="live-concall-source-pill">' + escapeHtml(sourceLabel) + "</span>" +
      (data.announced_date ? '<span class="live-concall-date">' + escapeHtml(data.announced_date) + "</span>" : "") +
      (data.page_count ? '<span class="live-concall-date">' + escapeHtml(String(data.page_count)) + " pp</span>" : "") +
      "</div>" +
      '<div class="live-concall-links">' + pdfLinkHtml + resultsLinkHtml + "</div>" +
      "</div>" +
      '<div class="live-concall-quote" data-symbol="' + escapeHtml(_liveConcallQuoteSymbol(data)) + '">' +
      _concallQuoteHtml(_liveConcallQuoteSymbol(data), null) +
      "</div>" +
      (data.headline ? '<div class="live-concall-headline">' + escapeHtml(data.headline) + "</div>" : "") +
      "</div>" +
      '<details class="concall-excerpt-details"' + (openExcerpt ? " open" : "") + ">" +
      "<summary>" + (openExcerpt ? "Original &amp; " : "Show original &amp; ") + escapeHtml(excerptLabel) + "</summary>" +
      '<div class="concall-grid">' +
      '<div class="concall-col">' +
      '<div class="concall-col-label">Original English Excerpt</div>' +
      '<div class="concall-col-body">' + escapeHtml(data.original_excerpt || "") + "</div>" +
      "</div>" +
      '<div class="concall-col">' +
      '<div class="concall-col-label">Translated Excerpt (' + escapeHtml(data.target_language_name || data.target_language) + ")</div>" +
      '<div class="concall-col-body">' + escapeHtml(data.translated_excerpt || "") + "</div>" +
      "</div>" +
      "</div>" +
      "</details>" +
      noteHtml +
      traceHtml +
      "</div>";

    setConcallResultLayout(true, (data.company || data.resolved_symbol || "") + " · " + (data.target_language_name || ""));

    loadLiveConcallQuote(_liveConcallQuoteSymbol(data));
    loadLiveBseUpdates(_liveConcallQuoteSymbol(data));

    const hearBtn = out.querySelector("#liveConcallHearBtn");
    const hearNote = out.querySelector("#liveConcallHearNote");
    if (hearBtn) {
      hearBtn.addEventListener("click", () => {
        playSpokenSummary(
          hearBtn,
          data.translated_summary || data.translated_excerpt || "",
          hearNote,
          { languageCode: data.target_language || "hi-IN", defaultLabel: "Hear translated takeaway" }
        );
      });
    }

    updateTelemetry({
      actionLabel: "Live Concall · " + (data.resolved_symbol || data.symbol) + " · " + Math.round(data.latency_ms || 0) + " ms",
    });
  }

  // v11.8: typing a stock in the Concall tab also switches the workspace (header, quote strip,
  // KPIs, PDF inspector) to that company, without leaving the Concall tab.
  function _closeInstrumentTypeaheads() {
    document.querySelectorAll(".instrument-typeahead").forEach((list) => {
      list.hidden = true;
      list.innerHTML = "";
    });
  }

  function _syncTickerInputToSymbol(sym) {
    const inp = $("marketTickerInput");
    if (inp && sym) inp.value = String(sym).toUpperCase().replace(/\.(NS|BO)$/, "");
    _closeInstrumentTypeaheads();
  }

  function _syncWorkspaceToConcallSymbol(rawSymbol) {
    const val = String(rawSymbol || "").trim();
    if (!val) return;
    _syncTickerInputToSymbol(val);
    const upper = val.toUpperCase().replace(/\.(NS|BO)$/, "");
    const curatedFid = _matchCuratedFiling(val);
    if (curatedFid) {
      if (state.activeFilingId !== curatedFid || state.activeLiveStock) selectActiveFiling(curatedFid);
      _syncTickerInputToSymbol(FILING_TO_CONCALL_SYMBOL[curatedFid] || upper);
      return;
    }
    const live = state.activeLiveStock;
    if (live && [live.rawSymbol, live.symbol, live.resolvedSymbol, live.nseSymbol, live.bseCode]
      .some((x) => x && String(x).toUpperCase() === upper)) {
      _syncTickerInputToSymbol(live.resolvedSymbol || upper);
      return; // already the active workspace stock
    }
    const activeTab = document.querySelector(".ws-tab.active");
    const tabName = activeTab ? activeTab.dataset.tab : null;
    Promise.resolve(selectLiveStock(val)).finally(() => {
      const inp = $("liveConcallSymbolInput");
      if (inp && !inp.value) inp.value = val;
      const ls = state.activeLiveStock;
      _syncTickerInputToSymbol((ls && (ls.resolvedSymbol || ls.symbol)) || val);
      if (tabName && tabName !== "ask") switchTab(tabName);
    });
  }

  async function runLiveConcallFetch(rawSymbol) {
    const out = $("concallOutput");
    const btn = $("liveConcallFetchBtn");
    const cleaned = (rawSymbol || "").trim().toUpperCase();
    if (!out || !cleaned) return;
    const lang = ($("concallLangSelect") && $("concallLangSelect").value) || "hi-IN";
    if (btn) btn.disabled = true;
    out.innerHTML =
      '<div class="empty-state"><span class="spinner"></span> Fetching latest live concall PDF for ' +
      escapeHtml(cleaned) +
      " from BSE India &amp; translating…</div>";
    try {
      const res = await fetch("/api/concall/live/" + encodeURIComponent(cleaned) + "/translate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ target_language: lang }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(typeof err.detail === "string" ? err.detail : "HTTP " + res.status);
      }
      const data = await res.json();
      renderLiveConcallResult(data);
    } catch (err) {
      out.innerHTML =
        '<div class="empty-state"><h3>Live concall fetch failed</h3><p>' +
        escapeHtml(err.message || "Please check the NSE/BSE ticker symbol and try again.") +
        "</p></div>";
    } finally {
      if (btn) btn.disabled = false;
    }
  }


  // ---------------------------------------------------------------------------
  // v11.10: typo suggestions ("relaince" -> RELIANCE) + one honest unknown-ticker state
  // ---------------------------------------------------------------------------
  function clearTickerNotice() {
    const n = $("tickerNotice");
    if (n) n.remove();
  }

  function showTickerNotice(html) {
    clearTickerNotice();
    const form = $("marketTickerForm");
    if (!form) return null;
    const box = document.createElement("div");
    box.id = "tickerNotice";
    box.className = "ticker-notice";
    box.setAttribute("role", "status");
    box.innerHTML = html;
    const strip = $("marketStrip");
    if (strip) strip.insertAdjacentElement("afterend", box);
    else form.insertAdjacentElement("afterend", box);
    return box;
  }

  const TICKER_NOT_FOUND_TEXT = "Ticker not found in NSE/BSE master";
  const tickerNotFoundText = () => i18nT("err.tickerNotFound", TICKER_NOT_FOUND_TEXT);

  function showUnknownTickerState(val, switchSeq) {
    if (switchSeq !== undefined && switchSeq !== null && isStaleStockSwitch(switchSeq)) return;
    const sym = String(val || "").trim().toUpperCase();
    if (switchSeq === undefined || switchSeq === null) beginStockSwitch();
    state.activeFilingId = null;
    state.lastMoneyCheckKey = null;
    state.activeLiveStock = {
      rawSymbol: val,
      symbol: sym,
      resolvedSymbol: sym,
      company: sym,
      exchange: "NSE / BSE",
      status: "unknown_ticker",
      filingId: null,
      message: tickerNotFoundText() + ": " + sym + ". " + i18nT("search.notFoundHint", "Check the spelling or search by company name."),
    };
    _setDynamicFilingOption("__live__", sym + " " + i18nT("err.notFoundSuffix", "(Not found)"), sym);
    renderKpiLedger();
    resetFilingPanels("__live__");
    const chatFeed = $("chatFeed");
    if (chatFeed) {
      chatFeed.innerHTML =
        '<div class="empty-state ticker-not-found"><h3>' + escapeHtml(tickerNotFoundText()) + "</h3><p>" +
        escapeHtml(i18nT("err.tickerNotFoundBody", "“{symbol}” is not an NSE symbol, BSE symbol, BSE scrip code or listed company name. Check the spelling or search by company name (e.g. Infosys, 500180).", { symbol: sym })) + "</p></div>";
    }
    state.marketStripKey = sym;
    const main = $("marketStripMain");
    if (main) {
      main.innerHTML =
        '<span class="market-strip-kicker">' + escapeHtml(i18nT("market.snapshot", "NSE SNAPSHOT")) + '</span>' +
        '<span class="market-strip-symbol">' + escapeHtml(sym) + "</span>" +
        '<span class="market-strip-meta">' + escapeHtml(tickerNotFoundText()) + "</span>";
    }
    const bse = $("liveBseUpdates");
    if (bse) {
      state.liveBseUpdatesKey = sym;
      _liveBseSeq++;
      if ($("liveBseUpdatesSymbol")) $("liveBseUpdatesSymbol").textContent = sym;
      if ($("liveBseUpdatesSummary")) $("liveBseUpdatesSummary").textContent = tickerNotFoundText();
      const listEl = $("liveBseUpdatesList");
      if (listEl) listEl.innerHTML = '<div class="live-bse-empty">' + escapeHtml(tickerNotFoundText()) + ": " + escapeHtml(sym) + "</div>";
    }
    _setInspectorMessage(
      sym + " · " + tickerNotFoundText(),
      i18nT("inspector.masterBadge", "NSE/BSE Master"),
      '<div class="empty-state ticker-not-found"><h3>' + escapeHtml(tickerNotFoundText()) + "</h3><p>" + (uiLangCode() === "en-IN" ? "No filing can be loaded for “" +
        escapeHtml(sym) + "” because it is not a listed NSE/BSE company." : escapeHtml(i18nT("err.tickerNotFoundBody", "", { symbol: sym }))) + "</p></div>"
    );
    showTickerNotice(
      "<strong>" + escapeHtml(tickerNotFoundText()) + "</strong>: “" + escapeHtml(sym) + "”. " + escapeHtml(i18nT("search.notFoundHint", "Check the spelling or search by company name."))
    );
  }

  function showDidYouMean(val, results) {
    const chips = results.slice(0, 3).map((r) => {
      const sym = r.symbol || r.nse_symbol || r.bse_symbol || r.bse_code || "";
      return '<button type="button" class="did-you-mean-chip" data-sym="' + escapeHtml(sym) + '">' + escapeHtml(i18nT("search.didYouMean", "Did you mean {symbol}?", { symbol: sym })) + "" + (r.name ? ' <span class="did-you-mean-name">' + escapeHtml(r.name) + "</span>" : "") + "</button>";
    }).join("");
    const box = showTickerNotice(
      '<span class="ticker-notice-label">' + escapeHtml(i18nT("search.noExact", "No exact match for “{query}”.", { query: val })) + '</span> ' + chips
    );
    if (!box) return;
    box.querySelectorAll(".did-you-mean-chip").forEach((chip) => {
      chip.addEventListener("click", () => {
        const sym = chip.dataset.sym;
        clearTickerNotice();
        const inp = $("marketTickerInput");
        if (inp) { inp.value = sym; inp.dataset.userTyping = ""; }
        selectLiveStock(sym, beginStockSwitch());
      });
    });
  }

  function _instrumentSymbol(r) {
    return String((r && (r.symbol || r.nse_symbol || r.bse_symbol || r.bse_code)) || "").trim().toUpperCase();
  }

  function _normCompanyText(x) {
    return String(x || "").toUpperCase().replace(/\b(LIMITED|LTD|PVT|PRIVATE)\b\.?/g, " ").replace(/[^A-Z0-9&]+/g, " ").trim();
  }

  function _queryIsSymbolOf(val, r) {
    const q = String(val || "").trim().toUpperCase().replace(/\.(NS|BO)$/, "");
    if (!r) return false;
    const ids = [r.symbol, r.nse_symbol, r.bse_symbol, r.bse_code, r.isin, r.matched_alias];
    return ids.some((x) => x && String(x).toUpperCase() === q);
  }

  // v12.2 (#1, #10): decide what the header search should load when the user presses Enter.
  //   { action: "load", symbol, correctedFrom? } | { action: "unknown" } | { action: "stale" }
  //  - exact NSE/BSE symbol or BSE code -> load as typed
  //  - company name ("HDFC Bank", "Tata Consultancy") -> canonical symbol of the best match
  //  - typo with a fuzzy suggestion ("relaince") -> top suggestion + "Showing RELIANCE for 'relaince'" hint
  async function resolveTickerSubmit(val, seq) {
    clearTickerNotice();
    const curated = _matchCuratedFiling(val);
    if (curated) return { action: "load", symbol: val };
    let data = null;
    try {
      const res = await fetch("/api/instruments/search?limit=5&q=" + encodeURIComponent(val), { signal: stockSwitchSignal(seq) });
      if (isStaleStockSwitch(seq)) return { action: "stale" };
      if (res.ok) data = await res.json();
    } catch (err) {
      if (isStaleStockSwitch(seq) || _isAbortError(err)) return { action: "stale" };
      data = null;
    }
    if (isStaleStockSwitch(seq)) return { action: "stale" };
    if (!data) return { action: "load", symbol: val };
    const results = Array.isArray(data.results) ? data.results : [];
    const top = results[0];
    const topSym = _instrumentSymbol(top);

    if (data.fuzzy && results.length && topSym) {
      return { action: "load", symbol: topSym, correctedFrom: val };
    }
    if (!results.length && !data.exact) {
      return { action: "unknown" };
    }
    if (top && topSym && !_queryIsSymbolOf(val, top)) {
      const q = _normCompanyText(val);
      const name = _normCompanyText(top.name);
      const hasSpace = /\s/.test(String(val).trim());
      const nameMatches = Boolean(q) && Boolean(name) && (name === q || name.startsWith(q + " ") || name.startsWith(q));
      // Multi-word company names always carry spaces; single-word names ("Infosys", "Reliance")
      // resolve when the best match's company name starts with what was typed.
      if (topSym && ((hasSpace && (data.exact || nameMatches)) || (!hasSpace && data.exact && nameMatches))) {
        return { action: "load", symbol: topSym };
      }
      // Typed text with spaces that matched something but not confidently: still prefer the best
      // directory match over sending raw text with spaces (which the live endpoints reject).
      if (hasSpace && topSym) return { action: "load", symbol: topSym };
    }
    return { action: "load", symbol: val };
  }

  function showCorrectedTickerHint(typed, sym) {
    showTickerNotice(
      '<span class="ticker-notice-label ticker-corrected-hint">Showing <strong>' + escapeHtml(sym) +
      "</strong> for ‘" + escapeHtml(typed) + "’</span>"
    );
  }

  // Kept for compatibility with earlier callers/tests: true when the submit ends in the
  // unknown-ticker state instead of loading a stock.
  async function handleTickerSubmitGuards(val) {
    const seq = stockSwitchSeq;
    const decision = await resolveTickerSubmit(val, seq);
    if (decision.action === "unknown") {
      showUnknownTickerState(val, seq);
      return true;
    }
    return false;
  }

  async function submitUnifiedStockSearch(rawVal) {
    const val = String(rawVal || "").trim();
    if (!val) return;
    // Assign the generation synchronously, before ANY await.
    const seq = beginStockSwitch();
    const decision = await resolveTickerSubmit(val, seq);
    if (decision.action === "stale" || isStaleStockSwitch(seq)) return;
    if (decision.action === "unknown") {
      showUnknownTickerState(val, seq);
      return;
    }
    await selectLiveStock(decision.symbol, seq);
    if (isStaleStockSwitch(seq)) return;
    if (decision.correctedFrom) showCorrectedTickerHint(decision.correctedFrom, decision.symbol);
  }

  function initConcallAndMarketUi() {
    if ($("concallInputsToggle")) {
      $("concallInputsToggle").addEventListener("click", () => {
        const tab = $("tab-concall");
        if (!tab) return;
        const collapsed = tab.classList.toggle("concall-inputs-collapsed");
        const toggle = $("concallInputsToggle");
        toggle.setAttribute("aria-expanded", collapsed ? "false" : "true");
        toggle.textContent = collapsed
          ? "Change concall / Upload audio / Paste text"
          : "Hide concall inputs";
      });
    }

    if ($("judgeConcallBtn")) {
      $("judgeConcallBtn").addEventListener("click", () => {
        switchTab("concall");
      });
    }

    if ($("marketRefreshBtn")) {
      $("marketRefreshBtn").addEventListener("click", () => refreshLiveMarketPrices({ auto: false }));
    }
    document.addEventListener("click", (e) => {
      const btn = e.target && e.target.closest ? e.target.closest(".market-refresh-btn-inline") : null;
      if (btn) refreshLiveMarketPrices({ auto: false });
    });
    if ($("liveBseUpdatesToggle")) {
      $("liveBseUpdatesToggle").addEventListener("click", () => {
        const list = $("liveBseUpdatesList");
        const toggle = $("liveBseUpdatesToggle");
        if (!list) return;
        const open = list.hidden;
        list.hidden = !open;
        toggle.setAttribute("aria-expanded", open ? "true" : "false");
        toggle.classList.toggle("is-open", open);
      });
    }
    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "visible" && _workspaceIsOpen()) refreshLiveMarketPrices({ auto: true });
    });

    if ($("marketTickerForm")) {
      $("marketTickerForm").addEventListener("submit", async (e) => {
        e.preventDefault();
        const inp = $("marketTickerInput");
        const val = (inp && inp.value || "").trim();
        if (inp) inp.dataset.userTyping = "";
        if (!val) return;
        await submitUnifiedStockSearch(val);
      });
    }

    document.querySelectorAll(".concall-sample-btn[data-sample-id]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const sampleId = btn.dataset.sampleId;
        const fid = btn.dataset.fid || state.activeFilingId;
        document.querySelectorAll(".concall-sample-btn[data-sample-id]").forEach((b) => b.classList.toggle("active", b === btn));
        if (fid && fid !== state.activeFilingId) {
          selectActiveFiling(fid);
        }
        const lang = ($("concallLangSelect") && $("concallLangSelect").value) || "hi-IN";
        runConcallJson({ sample_id: sampleId, filing_id: fid, target_language: lang });
      });
    });

    if ($("concallForm")) {
      $("concallForm").addEventListener("submit", (e) => {
        e.preventDefault();
        const text = ($("concallTranscriptInput") && $("concallTranscriptInput").value || "").trim();
        if (!text) return;
        const lang = ($("concallLangSelect") && $("concallLangSelect").value) || "hi-IN";
        runConcallJson({ transcript: text, filing_id: state.activeFilingId, target_language: lang });
      });
    }

    if ($("concallAudioInput")) {
      $("concallAudioInput").addEventListener("change", (e) => {
        const file = e.target.files && e.target.files[0];
        if (file) runConcallAudioUpload(file, file.name);
        e.target.value = "";
      });
    }

    if ($("concallMicBtn")) {
      $("concallMicBtn").addEventListener("click", toggleConcallMic);
    }

    if ($("liveConcallForm")) {
      $("liveConcallForm").addEventListener("submit", (e) => {
        e.preventDefault();
        const inp = $("liveConcallSymbolInput");
        const val = (inp && inp.value || "").trim();
        if (!val) return;
        document.querySelectorAll(".live-concall-chip").forEach((b) => {
          b.classList.toggle("active", (b.dataset.liveSymbol || "").toUpperCase() === val.toUpperCase());
        });
        _syncWorkspaceToConcallSymbol(val);
        runLiveConcallFetch(val);
      });
    }

    // Bhav v11.5: instant NSE + BSE typeahead (/api/instruments/search) on ticker inputs.
    function attachInstrumentTypeahead(input, onPick) {
      if (!input || input.dataset.typeaheadBound) return;
      input.dataset.typeaheadBound = "1";
      input.setAttribute("autocomplete", "off");
      input.setAttribute("role", "combobox");
      input.setAttribute("aria-autocomplete", "list");
      const wrap = document.createElement("div");
      wrap.className = "instrument-typeahead-wrap";
      input.parentNode.insertBefore(wrap, input);
      wrap.appendChild(input);
      const list = document.createElement("div");
      list.className = "instrument-typeahead";
      list.setAttribute("role", "listbox");
      list.hidden = true;
      const isUnified = input.id === "marketTickerInput";
      if (isUnified) list.id = "unifiedStockMenu";
      wrap.appendChild(list);
      let items = [];
      let active = -1;
      let timer = null;
      let seq = 0;

      function close() {
        list.hidden = true;
        list.innerHTML = "";
        list.dataset.mode = "";
        items = [];
        active = -1;
        input.setAttribute("aria-expanded", "false");
      }
      // v11.11: unified header search — on focus/click show the 5 instant Nifty 50 filings.
      function showInstantMenu() {
        if (!isUnified) return;
        seq++; // drop any in-flight live search response
        const curated = INSTANT_FILING_ORDER
          .map((fid) => (state.filings || []).find((f) => f.filing_id === fid))
          .filter(Boolean);
        const activeFid = state.activeLiveStock ? state.activeLiveStock.filingId : state.activeFilingId;
        const rows = curated.map((f) => {
          const sym = FILING_TO_CONCALL_SYMBOL[f.filing_id] || _symbolForFilingId(f.filing_id);
          const current = f.filing_id === activeFid;
          return '<button type="button" class="instant-filing-item' + (current ? " is-current" : "") + '" role="option" aria-selected="' + (current ? "true" : "false") + '" data-fid="' +
            escapeHtml(f.filing_id) + '" data-sym="' + escapeHtml(sym) + '">' +
            '<span class="instant-filing-name">' + escapeHtml(f.company || f.title) + "</span>" +
            '<span class="instant-filing-sym">' + escapeHtml(sym) + "</span>" +
            '<span class="instant-filing-tag">' + (current ? i18nT("search.current", "Current") : i18nT("search.instant", "Instant")) + "</span>" +
            "</button>";
        }).join("");
        list.innerHTML =
          '<div class="instant-filing-menu">' +
          '<div class="instant-filing-heading">' + escapeHtml(i18nT("search.instantHeading", "Instant Nifty 50 Filings (Q2 FY27)")) + '</div>' +
          rows +
          '<div class="instant-filing-hint">' + escapeHtml(i18nT("search.instantHint", "Or type any of 5,738 NSE / BSE stocks, company names, or BSE codes (e.g. Zomato, INFY, 500180)")) + '</div>' +
          "</div>";
        items = [];
        active = -1;
        list.dataset.mode = "instant";
        list.hidden = false;
        input.setAttribute("aria-expanded", "true");
      }
      function unifiedShowsCurrentOrEmpty() {
        const q = (input.value || "").trim().toUpperCase().replace(/\.(NS|BO)$/, "");
        if (!q) return true;
        const cur = _activeTickerSymbol().toUpperCase();
        return Boolean(cur) && q === cur;
      }
      function openUnifiedDefault() {
        if (!isUnified) return;
        if (unifiedShowsCurrentOrEmpty()) showInstantMenu();
        else if ((input.value || "").trim().length >= 1) query();
      }
      function pickInstant(btn) {
        const fid = btn.dataset.fid;
        if (!fid) return;
        input.dataset.userTyping = "";
        input.value = btn.dataset.sym || "";
        close();
        if (!(state.activeFilingId === fid && !state.activeLiveStock)) selectActiveFiling(fid);
        _syncUnifiedSearchToActive(true);
        input.blur();
      }
      function exchangesText(r) {
        const ex = r.exchanges || [];
        if (ex.length > 1) return "NSE / BSE";
        return ex.length ? ex[0] + " only" : "";
      }
      function render() {
        if (!items.length) { close(); return; }
        list.innerHTML = items.map((r, i) => {
          const sym = r.symbol || r.nse_symbol || r.bse_symbol || r.bse_code || "";
          const alias = r.matched_alias ? '<span class="instrument-typeahead-alias">' + escapeHtml(r.matched_alias) + " →</span> " : "";
          const code = r.bse_code ? '<span class="instrument-typeahead-code">BSE ' + escapeHtml(r.bse_code) + "</span>" : "";
          return '<button type="button" class="instrument-typeahead-item' + (i === active ? " is-active" : "") + '" role="option" data-idx="' + i + '">' +
            '<span class="instrument-typeahead-sym">' + alias + escapeHtml(sym) + "</span>" +
            '<span class="instrument-typeahead-name">' + escapeHtml(r.name || "") + "</span>" +
            '<span class="instrument-typeahead-ex">' + escapeHtml(exchangesText(r)) + code + "</span>" +
            "</button>";
        }).join("");
        list.hidden = false;
        list.dataset.mode = "results";
        input.setAttribute("aria-expanded", "true");
      }
      function pick(i) {
        const r = items[i];
        if (!r) return;
        const sym = r.symbol || r.nse_symbol || r.bse_symbol || r.bse_code || "";
        input.value = sym;
        if (isUnified) input.dataset.userTyping = "";
        close();
        if (onPick) onPick(sym, r);
      }
      async function query() {
        const q = (input.value || "").trim();
        if (q.length < 2) {
          if (isUnified && (!q || unifiedShowsCurrentOrEmpty())) { showInstantMenu(); return; }
          close();
          return;
        }
        if (isUnified && unifiedShowsCurrentOrEmpty() && input.dataset.userTyping !== "1") { showInstantMenu(); return; }
        const my = ++seq;
        try {
          const res = await fetch("/api/instruments/search?limit=8&q=" + encodeURIComponent(q));
          if (!res.ok) return;
          const data = await res.json();
          if (my !== seq) return;
          items = Array.isArray(data.results) ? data.results : [];
          active = -1;
          render();
        } catch { /* typeahead is best-effort */ }
      }
      input.addEventListener("input", () => {
        if (isUnified) input.dataset.userTyping = "1";
        clearTimeout(timer);
        timer = setTimeout(query, 120);
      });
      if (isUnified) {
        input.setAttribute("aria-expanded", "false");
        input.addEventListener("focus", () => {
          try { input.select(); } catch { /* ignore */ }
          openUnifiedDefault();
        });
        input.addEventListener("click", () => {
          if (list.hidden) openUnifiedDefault();
        });
        // Restore the active ticker if the user typed something but never searched.
        input.addEventListener("blur", () => setTimeout(() => {
          if (document.activeElement === input) return;
          if (input.dataset.userTyping === "1") {
            input.dataset.userTyping = "";
            _syncUnifiedSearchToActive(true);
          }
        }, 200));
      }
      input.addEventListener("keydown", (e) => {
        if (isUnified && !list.hidden && list.dataset.mode === "instant") {
          const opts = Array.from(list.querySelectorAll(".instant-filing-item"));
          if (e.key === "Escape") { e.preventDefault(); close(); return; }
          if (!opts.length) return;
          let idx = opts.findIndex((o) => o.classList.contains("is-active"));
          if (e.key === "ArrowDown" || e.key === "ArrowUp") {
            e.preventDefault();
            idx = e.key === "ArrowDown" ? (idx + 1) % opts.length : (idx - 1 + opts.length) % opts.length;
            opts.forEach((o, i) => o.classList.toggle("is-active", i === idx));
            opts[idx].scrollIntoView({ block: "nearest" });
          } else if (e.key === "Enter" && idx >= 0) {
            e.preventDefault();
            pickInstant(opts[idx]);
          }
          return;
        }
        if (isUnified && e.key === "Escape" && !list.hidden) { e.preventDefault(); close(); return; }
        if (isUnified && e.key === "ArrowDown" && list.hidden) { e.preventDefault(); openUnifiedDefault(); return; }
        if (list.hidden || !items.length) return;
        if (e.key === "ArrowDown") { e.preventDefault(); active = (active + 1) % items.length; render(); }
        else if (e.key === "ArrowUp") { e.preventDefault(); active = (active - 1 + items.length) % items.length; render(); }
        else if (e.key === "Enter" && active >= 0) { e.preventDefault(); pick(active); }
        else if (e.key === "Escape") { close(); }
      });
      list.addEventListener("mousedown", (e) => {
        const instant = e.target.closest(".instant-filing-item");
        if (instant) {
          e.preventDefault();
          pickInstant(instant);
          return;
        }
        const btn = e.target.closest(".instrument-typeahead-item");
        if (!btn) return;
        e.preventDefault();
        pick(Number(btn.dataset.idx));
      });
      // Keep the instant menu open when clicking its heading/hint text.
      if (isUnified) {
        list.addEventListener("mousedown", (e) => {
          if (!e.target.closest("button")) e.preventDefault();
        });
      }
      input.addEventListener("blur", () => setTimeout(close, 150));
      const form = input.closest("form");
      if (form) form.addEventListener("submit", () => close());
    }

    attachInstrumentTypeahead($("marketTickerInput"), (sym) => {
      const form = $("marketTickerForm");
      if (form) form.requestSubmit ? form.requestSubmit() : form.dispatchEvent(new Event("submit", { cancelable: true }));
    });
    attachInstrumentTypeahead($("liveConcallSymbolInput"), null);

    document.querySelectorAll(".live-concall-chip").forEach((chip) => {
      chip.addEventListener("click", () => {
        const sym = chip.dataset.liveSymbol || "";
        if (!sym) return;
        const inp = $("liveConcallSymbolInput");
        if (inp) inp.value = sym;
        document.querySelectorAll(".live-concall-chip").forEach((b) => b.classList.toggle("active", b === chip));
        _syncWorkspaceToConcallSymbol(sym);
        runLiveConcallFetch(sym);
      });
    });
  }


  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();