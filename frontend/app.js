/* ==========================================================================
   Bhav — Application Controller
   Seamless 3D Homepage <-> Institutional Research Workspace
   ========================================================================== */
(function () {
  "use strict";

  const state = {
    filings: [],
    activeFilingId: "wipro_q2_fy27",
    inspectorFilingId: "wipro_q2_fy27",
    inspectorPage: 1,
    inspectorNumPages: 1,
    inspectorView: "pdf",
    inspectorData: null,
    tableFilingId: null,
    zoomPct: 100,
    mediaRecorder: null,
    recordedChunks: [],
    recTimer: null,
    recSeconds: 0,
    selectedUploadFile: null,
    chatHistoryByFiling: {},
  };

  const RESOLUTION_PROMPT = {
    label: "2027 Resolution: Pre-Buy Check",
    q: "Run a 2027 Pre-Buy Investing Resolution check on this filing: (1) headline revenue and profit growth, (2) operating margin or NIM trend with exact direction, (3) debt, cash, or asset quality strength, and (4) the single biggest financial watch-out — cite exact [Page N] for every figure.",
    resolution: true,
  };

  const SAMPLE_PROMPTS = {
    wipro_q2_fy27: [
      { label: "Revenue & YoY Growth", q: "What was Wipro's gross revenue in ₹ billion and YoY growth percentage in Q2 FY27?" },
      { label: "Hinglish: Margin & Bookings", q: "Wipro ka Q2 FY27 IT operating margin aur total bookings kitna tha?" },
      { label: "Q3 Outlook & Attrition", q: "What is Wipro's Q3 FY27 IT Services revenue outlook and TTM voluntary attrition?" },
      { label: "Adversarial: Infosys Check", q: "What was Infosys's Q2 FY27 revenue and operating margin?" },
    ],
    reliance_q2_fy27: [
      { label: "Revenue, EBITDA & PAT", q: "What were Reliance Industries' consolidated gross revenue, EBITDA, and PAT in Q2 FY27?" },
      { label: "Hinglish: Debt & Cash", q: "Q2 FY27 mein Reliance ka outstanding debt, cash aur net debt kitna tha?" },
      { label: "Tamil: Retail (RRVL)", q: "Q2 FY27-ல் ரிலையன்ஸ் ரீடெய்ல் (RRVL) வருவாய் மற்றும் EBITDA எவ்வளவு?" },
      { label: "Adversarial: Q4 FY27 ARPU", q: "What was Reliance Jio's exact ARPU in Q4 FY27?" },
    ],
    hdfc_bank_q2_fy27: [
      { label: "NII & Standalone PAT", q: "What were HDFC Bank's standalone Net Interest Income and Profit After Tax in Q2 FY27?" },
      { label: "NIM, GNPA & CAR", q: "What were HDFC Bank's Net Interest Margin, Gross NPA, and Capital Adequacy Ratio in Q2 FY27?" },
      { label: "Hinglish: Deposits & Advances", q: "September 2026 tak HDFC Bank ke standalone Deposits aur Net Advances kitne the?" },
      { label: "Adversarial: Jio Subs Check", q: "What was Reliance Jio's total subscriber count in Q2 FY27?" },
    ],
  };

  const $ = (id) => document.getElementById(id);

  function escapeHtml(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function switchView(mode) {
    if (mode === "workspace") {
      document.body.classList.remove("view-home");
      document.body.classList.add("view-workspace");
      window.scrollTo(0, 0);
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
    "hi-IN": "Hindi/Hinglish",
    "ta-IN": "Tamil",
    "te-IN": "Telugu",
    "kn-IN": "Kannada",
    "bn-IN": "Bengali",
    "mr-IN": "Marathi",
    "gu-IN": "Gujarati",
    "ml-IN": "Malayalam",
    "pa-IN": "Punjabi",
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

  function setMobilePane(pane) {
    const inspector = pane === "inspector";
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
    }
  }

  function updatePanePageLabel() {
    const el = $("paneInspectorPage");
    if (el) el.textContent = String(state.inspectorPage || 1);
  }

  function switchTab(tabName) {
    document.querySelectorAll(".ws-tab").forEach((b) => {
      b.classList.toggle("active", b.dataset.tab === tabName);
    });
    document.querySelectorAll(".tab-panel").forEach((p) => {
      p.classList.toggle("active", p.id === "tab-" + tabName);
    });
  }

  function resolveFilingIdFromCompany(companyLabel) {
    const lower = (companyLabel || "").toLowerCase();
    for (const f of state.filings) {
      if (
        f.filing_id.toLowerCase() === lower ||
        (f.company && f.company.toLowerCase().includes(lower)) ||
        (lower.includes("wipro") && f.filing_id.includes("wipro")) ||
        (lower.includes("reliance") && f.filing_id.includes("reliance")) ||
        (lower.includes("hdfc") && f.filing_id.includes("hdfc"))
      ) {
        return f.filing_id;
      }
    }
    return state.activeFilingId;
  }

  const MULTI_PAGE_CITE_RE = /\[Pages?\s+\d+(?:\s*(?:,|&|and)\s*(?:Pages?\s+)?\d+)+\]/gi;
  function multiPageCiteButtons(match, filingId) {
    const fid = escapeHtml(filingId);
    return (match.match(/\d+/g) || [])
      .map((pg) => '<button type="button" class="inline-cite" data-fid="' + fid + '" data-page="' + pg + '">p.' + pg + "</button>")
      .join(" ");
  }

  function renderRichMarkdown(mdText, defaultFilingId) {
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
      const headingMatch = line.match(/^(#{1,4})\s+(.*)$/);
      if (headingMatch) {
        html += '<div class="md-heading">' + escapeHtml(headingMatch[2]).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>") + "</div>";
        i++;
        continue;
      }
      const formatted = escapeHtml(line)
        .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
        .replace(/\[([^\],]+),\s*Page\s+(\d+)\]/gi, (_, comp, pg) => {
          const fid = resolveFilingIdFromCompany(comp.trim());
          return '<button type="button" class="inline-cite" data-fid="' + escapeHtml(fid) + '" data-page="' + pg + '">' + escapeHtml(comp.trim()) + " · p." + pg + "</button>";
        })
        .replace(MULTI_PAGE_CITE_RE, (m) => multiPageCiteButtons(m, defaultFilingId || state.activeFilingId))
        .replace(/\[Page\s+(\d+)\]/gi, (_, pg) => {
          return '<button type="button" class="inline-cite" data-fid="' + escapeHtml(defaultFilingId || state.activeFilingId) + '" data-page="' + pg + '">p.' + pg + "</button>";
        });
      html += "<p>" + formatted + "</p>";
      i++;
    }
    return html;
  }

  function renderMarkdownTable(lines) {
    const linkCell = (c, colFilingId) =>
      escapeHtml(c.trim())
        .replace(/\[([^\],]+),\s*Page\s+(\d+)\]/gi, (_, comp, pg) => {
          const fid = resolveFilingIdFromCompany(comp.trim());
          return '<button type="button" class="inline-cite" data-fid="' + escapeHtml(fid) + '" data-page="' + pg + '">' + escapeHtml(comp.trim()) + " · p." + pg + "</button>";
        })
        .replace(MULTI_PAGE_CITE_RE, (m) =>
          multiPageCiteButtons(m, colFilingId || state.tableFilingId || state.activeFilingId)
        )
        .replace(/\[Page\s+(\d+)\]/gi, (_, pg) => {
          return '<button type="button" class="inline-cite" data-fid="' + escapeHtml(colFilingId || state.tableFilingId || state.activeFilingId) + '" data-page="' + pg + '">p.' + pg + "</button>";
        });

    const rawCells = (r) => r.replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());
    const rawHeaders = rawCells(lines[0]);
    const columnFiling = (idx) => {
      const h = (rawHeaders[idx] || "").toLowerCase();
      const hit = (state.filings || []).find(
        (f) =>
          (f.company && h.includes(f.company.toLowerCase())) ||
          (h.includes("wipro") && f.filing_id.includes("wipro")) ||
          (h.includes("reliance") && f.filing_id.includes("reliance")) ||
          (h.includes("hdfc") && f.filing_id.includes("hdfc"))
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

  function updateTelemetry(opts) {
    const { llmMs, sttMs, ttsMs, parser, actionLabel } = opts || {};
    if (parser) {
      $("telVisionVal").textContent = parser === "sarvam-vision" ? "ACTIVE" : parser;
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

    wrap.innerHTML =
      '<div class="audio-deck-label"><span>Audio · 24 kHz WAV</span></div>' +
      '<div class="audio-controls-row">' +
      '<button type="button" class="play-btn" title="Play / Pause">▶</button>' +
      '<canvas class="wave-canvas" width="420" height="36"></canvas>' +
      '<span class="audio-time">0:00 / 0:00</span>' +
      "</div>" +
      '<div class="audio-tools-row">' +
      '<div class="speed-group"><span style="margin-right:4px;">SPEED</span>' +
      '<button type="button" class="speed-btn active" data-rate="1">1.0x</button>' +
      '<button type="button" class="speed-btn" data-rate="1.25">1.25x</button>' +
      '<button type="button" class="speed-btn" data-rate="1.5">1.5x</button></div>' +
      '<a class="dl-btn" href="' + srcUrl + '" download="' + escapeHtml(filenameStem || "bhav_brief") + '.wav">↓ Export .wav</a>' +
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
    state.filings.slice(0, 3).forEach((f) => {
      const card = document.createElement("div");
      card.className = "filing-ledger-card";
      const kpis = (f.kpis || []).slice(0, 3);
      const metricsHtml = kpis.map((k) =>
        '<div class="flc-metric-row">' +
        '<span class="flc-metric-label">' + escapeHtml(k.label) + "</span>" +
        '<span><span class="flc-metric-val">' + escapeHtml(k.value) + '</span><span class="flc-metric-delta">' + escapeHtml(k.delta || "") + "</span></span>" +
        "</div>"
      ).join("");
      card.innerHTML =
        "<div>" +
        '<div class="flc-top"><span class="flc-ticker">' + escapeHtml(f.ticker || "NSE") + '</span><span class="flc-period">' + escapeHtml(f.period || "Q2 FY27") + "</span></div>" +
        '<div class="flc-company">' + escapeHtml(f.company || f.title) + "</div>" +
        '<div class="flc-sector">' + escapeHtml(f.sector || "Corporate Filing") + "</div>" +
        '<div class="flc-metrics">' + metricsHtml + "</div>" +
        "</div>" +
        '<div class="flc-footer"><span>' + (f.num_pages ? (f.num_pages + " PAGES") : (f.size_kb ? (Math.round(f.size_kb) + " KB PDF") : "INDEXED")) + " · SARVAM VISION</span><span>OPEN FILING →</span></div>";
      card.addEventListener("click", () => {
        selectActiveFiling(f.filing_id);
        switchView("workspace");
      });
      grid.appendChild(card);
    });
  }

  function renderKpiLedger() {
    const strip = $("kpiLedger");
    const filing = state.filings.find((f) => f.filing_id === state.activeFilingId);
    if (!strip || !filing) return;
    const kpis = (filing.kpis || []).slice(0, 5);
    let html =
      '<div class="kpi-entity-cell">' +
      '<span class="kpi-entity-ticker">' + escapeHtml(filing.ticker || "FILING") + " · " + escapeHtml(filing.period || "Q2 FY27") + "</span>" +
      '<span class="kpi-entity-name">' + escapeHtml(filing.company || filing.title) + "</span>" +
      '<span class="kpi-entity-sub">' + escapeHtml(filing.sector || "") + "</span>" +
      "</div>";
    kpis.forEach((k) => {
      html +=
        '<button type="button" class="kpi-cell" data-fid="' + escapeHtml(filing.filing_id) + '" data-page="' + (k.page || 1) + '">' +
        '<div class="kpi-cell-top"><span class="kpi-cell-label">' + escapeHtml(k.label) + '</span><span class="kpi-cell-page">p.' + (k.page || 1) + "</span></div>" +
        '<div class="kpi-cell-value">' + escapeHtml(k.value) + "</div>" +
        '<div class="kpi-cell-delta ' + escapeHtml(k.tone || "neutral") + '">' + escapeHtml(k.delta || "") + "</div>" +
        "</button>";
    });
    strip.innerHTML = html;
  }

  function renderSamplePrompts() {
    const container = $("samplePrompts");
    if (!container) return;
    const basePrompts = SAMPLE_PROMPTS[state.activeFilingId] || [
      { label: "Revenue & Profit Summary", q: "Summarize headline revenue, profit, and margins in this filing with exact page citations." },
      { label: "Key Risks & Outlook", q: "What are the main financial watch-outs or management outlook disclosures in this filing?" },
    ];
    const prompts = [RESOLUTION_PROMPT].concat(basePrompts);
    container.innerHTML = prompts
      .map((p) => '<button type="button" class="prompt-chip' + (p.resolution ? " resolution-chip" : "") + '" data-q="' + escapeHtml(p.q) + '">' + escapeHtml(p.label) + "</button>")
      .join("");
    container.querySelectorAll(".prompt-chip").forEach((btn) => {
      btn.addEventListener("click", () => {
        $("questionInput").value = btn.dataset.q;
        submitQuestion(btn.dataset.q);
      });
    });
  }

  function renderCompareCheckboxes() {
    const box = $("compareCheckboxes");
    if (!box) return;
    box.innerHTML = "";
    state.filings.forEach((f, idx) => {
      const lbl = document.createElement("label");
      lbl.className = "check-pill";
      lbl.innerHTML = '<input type="checkbox" value="' + escapeHtml(f.filing_id) + '" ' + (idx < 3 ? "checked" : "") + " /> <span>" + escapeHtml(f.company || f.title) + "</span>";
      box.appendChild(lbl);
    });
  }

  function selectActiveFiling(filingId) {
    state.activeFilingId = filingId;
    const sel = $("filingSelect");
    if (sel) sel.value = filingId;
    renderKpiLedger();
    renderSamplePrompts();
    loadInspectorPage(filingId, 1, false);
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
      countEl.textContent = "Q2 FY27 · " + state.filings.length + " Nifty 50 filings";
    }
    renderHomeFilings();
    renderCompareCheckboxes();
    const found = state.filings.find((f) => f.filing_id === preferredId);
    const target = found ? found.filing_id : (state.filings[0] && state.filings[0].filing_id);
    if (target) selectActiveFiling(target);
  }

  async function loadInspectorPage(filingId, pageNum, flash) {
    state.inspectorFilingId = filingId;
    state.inspectorPage = Math.max(1, Number(pageNum) || 1);
    const body = $("inspectorBody");
    body.innerHTML = '<div class="empty-state"><span class="spinner"></span> Rendering page…</div>';
    try {
      const res = await fetch("/api/filings/" + encodeURIComponent(filingId) + "/page/" + state.inspectorPage);
      if (!res.ok) { const errBody = await res.json().catch(() => ({})); throw new Error(typeof errBody.detail === "string" ? errBody.detail : "HTTP " + res.status); }
      const data = await res.json();
      state.inspectorData = data;
      state.inspectorNumPages = data.num_pages || 1;
      $("inspectorTitle").textContent = data.title + " · Page " + data.page;
      $("inspectorParser").textContent = data.parser === "sarvam-vision" ? "Sarvam Vision" : data.parser;
      $("pageCounter").textContent = isMobileWorkspace()
        ? data.page + "/" + state.inspectorNumPages
        : "Page " + data.page + " / " + state.inspectorNumPages;
      updatePanePageLabel();
      $("prevPageBtn").disabled = data.page <= 1;
      $("nextPageBtn").disabled = data.page >= state.inspectorNumPages;
      updateTelemetry({ parser: data.parser });
      renderInspectorView();
      if (flash) {
        const hdr = $("inspectorHeader");
        hdr.classList.add("flash");
        setTimeout(() => hdr.classList.remove("flash"), 500);
      }
    } catch (err) {
      body.innerHTML = '<div class="empty-state"><h3>Could not load page</h3><p>' + escapeHtml(err.message) + "</p></div>";
    }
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
      const img = document.createElement("img");
      img.src = data.image_url;
      img.alt = data.title + " Page " + data.page;
      img.style.width = state.zoomPct + "%";
      stage.appendChild(img);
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
        '<h4 style="margin-top:' + (tablesHtml ? "14px" : "0") + '">Sarvam Vision Page Text · Page ' + data.page + "</h4>" +
        '<div class="vision-text">' + escapeHtml(data.text || "No text extracted on this page.") + "</div>";
      return panel;
    };

    if (effectiveView === "pdf") {
      body.appendChild(renderPdfStage());
    } else if (effectiveView === "markdown") {
      body.appendChild(renderVisionPanel());
    } else {
      body.appendChild(renderPdfStage());
      body.appendChild(renderVisionPanel());
    }
    $("zoomLabel").textContent = state.zoomPct + "%";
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
      parts.push('<span class="meta-note">Not in this filing</span>');
    } else if (grounding && grounding.hallucination_free) {
      const n = grounding.checked_count || 0;
      parts.push('<span class="meta-verified">✓ Verified' + (n && !opts.hideCount ? " · " + n + (n === 1 ? " figure" : " figures") : "") + "</span>");
    } else if (grounding) {
      parts.push('<span class="meta-note">Check figures</span>');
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
      '<div class="sources-row"><span class="sources-label">Sources</span>' +
      items
        .map((it) => '<button type="button" class="source-link cite-pill" data-fid="' + escapeHtml(it.fid) + '" data-page="' + it.page + '">' + escapeHtml(it.label) + "</button>")
        .join("") +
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
      card.innerHTML =
        '<div class="msg-meta"><span>' + (meta.isVoice ? "Voice question" : "Question") + '</span><span class="mono msg-lang">' + escapeHtml(meta.lang || "") + "</span></div>" +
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
        if (!inlineKeys.has("page:" + pg)) missing.push({ fid: state.activeFilingId, page: pg, label: "p." + pg });
      });

      card.innerHTML =
        '<div class="msg-meta"><span>Answer</span>' + caption + "</div>" +
        '<div class="msg-body">' + contentHtml + "</div>" +
        sourcesRow(missing);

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

  async function submitQuestion(qText) {
    const q = (qText || "").trim();
    if (!q) return;
    const lang = $("langSelect").value;
    const fid = state.activeFilingId;
    $("questionInput").value = "";
    appendChatMessage("user", q, { lang });
    const loading = appendChatMessage("assistant", '<span class="spinner"></span> Querying Sarvam Vision index &amp; Sarvam 105B…');
    const priorHistory = (state.chatHistoryByFiling[fid] || []).slice(-6);
    try {
      const res = await fetch("/api/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ filing_id: fid, question: q, language_code: lang, top_k: 4, history: priorHistory }),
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
      appendChatMessage("assistant", renderRichMarkdown(data.answer, fid), {
        grounding: data.grounding,
        latencyMs: data.latency_ms,
        model: data.model,
        citations: data.citations,
        abstained: data.abstained,
      });
      updateTelemetry({ llmMs: data.latency_ms, actionLabel: "Q&A (" + lang + ") · " + Math.round(data.latency_ms) + " ms" });
      if (data.citations && data.citations.length) {
        loadInspectorPage(fid, data.citations[0].page, true);
      }
    } catch (err) {
      loading.remove();
      appendChatMessage("assistant", '<span style="color:var(--tone-danger)">Query failed: ' + escapeHtml(err.message) + "</span>");
    }
  }

  async function toggleMicRecording() {
    const micBtn = $("micBtn");
    if (state.mediaRecorder && state.mediaRecorder.state === "recording") {
      state.mediaRecorder.stop();
      clearInterval(state.recTimer);
      micBtn.classList.remove("recording");
      micBtn.textContent = "Voice";
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      state.recordedChunks = [];
      state.mediaRecorder = new MediaRecorder(stream);
      state.mediaRecorder.ondataavailable = (e) => {
        if (e.data.size > 0) state.recordedChunks.push(e.data);
      };
      state.mediaRecorder.onstop = () => {
        stream.getTracks().forEach((t) => t.stop());
        const blob = new Blob(state.recordedChunks, { type: "audio/webm" });
        sendVoiceAudio(blob);
      };
      state.mediaRecorder.start();
      state.recSeconds = 0;
      micBtn.classList.add("recording");
      micBtn.textContent = "■ Stop 0s";
      state.recTimer = setInterval(() => {
        state.recSeconds += 1;
        micBtn.textContent = "■ Stop " + state.recSeconds + "s";
      }, 1000);
    } catch (err) {
      appendChatMessage("assistant", '<span style="color:var(--tone-danger)">Microphone unavailable: ' + escapeHtml(err.message) + "</span>");
    }
  }

  async function sendVoiceAudio(blob) {
    const lang = $("langSelect").value;
    const fid = state.activeFilingId;
    const loadingCard = appendChatMessage("assistant", '<span class="spinner"></span> Transcribing via Saaras v4 → Sarvam 105B → Bulbul TTS…');
    try {
      const fd = new FormData();
      fd.append("audio", blob, "query.webm");
      fd.append("filing_id", fid);
      fd.append("language_code", lang);
      const res = await fetch("/api/voice-ask", { method: "POST", body: fd });
      if (!res.ok) {
        const errBody = await res.json().catch(() => ({}));
        throw new Error(errBody.detail || "HTTP " + res.status);
      }
      const data = await res.json();
      loadingCard.remove();
      appendChatMessage("user", data.transcript, { isVoice: true, lang: data.detected_language || lang });
      const qa = data.qa;
      const brk = data.latency_breakdown_ms || {};
      appendChatMessage("assistant", renderRichMarkdown(qa.answer, fid), {
        grounding: qa.grounding,
        latencyMs: brk.total_ms || qa.latency_ms,
        model: "Saaras + " + qa.model + " + Bulbul",
        citations: qa.citations,
        abstained: qa.abstained,
        audioBase64: data.audio_base64,
        audioMimeType: data.audio_mime_type,
      });
      updateTelemetry({
        sttMs: brk.stt_ms,
        llmMs: brk.rag_llm_ms,
        ttsMs: brk.tts_ms,
        actionLabel: "Voice Round-Trip · " + Math.round(brk.total_ms || 0) + " ms",
      });
      if (qa.citations && qa.citations.length) {
        loadInspectorPage(fid, qa.citations[0].page, true);
      }
    } catch (err) {
      loadingCard.remove();
      appendChatMessage("assistant", '<span style="color:var(--tone-danger)">Voice error: ' + escapeHtml(err.message) + "</span>");
    }
  }

  async function generateAudioBrief() {
    const fid = state.activeFilingId;
    const lang = $("langSelect").value;
    const out = $("briefOutput");
    $("genBriefBtn").disabled = true;
    out.innerHTML = '<div class="empty-state"><span class="spinner"></span> Synthesizing 60-second vernacular Earnings Brief via Sarvam 105B + Bulbul…</div>';
    try {
      const res = await fetch("/api/audio-brief", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ filing_id: fid, language_code: lang }),
      });
      if (!res.ok) { const errBody = await res.json().catch(() => ({})); throw new Error(typeof errBody.detail === "string" ? errBody.detail : "HTTP " + res.status); }
      const data = await res.json();
      const qa = data.brief;
      out.innerHTML = "";

      const card = document.createElement("div");
      card.className = "msg-card";
      const caption = metaCaption(qa.grounding, [
        typeof qa.latency_ms === "number" ? fmtSecs(qa.latency_ms) : "",
        data.tts_latency_ms ? "voice " + fmtSecs(data.tts_latency_ms) : "",
      ]);
      const bodyHtml = renderRichMarkdown(qa.answer, fid);
      const inlineKeys = inlineCitedKeys(bodyHtml);
      const missing = [];
      const seenPages = new Set();
      (qa.citations || []).forEach((c) => {
        if (seenPages.has(c.page)) return;
        seenPages.add(c.page);
        if (!inlineKeys.has("page:" + c.page)) missing.push({ fid: fid, page: c.page, label: "p." + c.page });
      });

      card.innerHTML =
        '<div class="msg-meta"><span>60s Audio Brief · ' + escapeHtml(lang) + "</span>" + caption + "</div>" +
        '<div class="spoken-script-box"><strong>Spoken script</strong>' + escapeHtml(data.spoken_text || qa.spoken_summary) + "</div>" +
        '<div class="msg-body">' + bodyHtml + "</div>" +
        sourcesRow(missing);
      if (data.audio_base64) {
        card.insertBefore(createAudioStudio(data.audio_base64, data.audio_mime_type, fid + "_" + lang + "_brief"), card.children[1]);
      }
      out.appendChild(card);
      updateTelemetry({
        llmMs: qa.latency_ms,
        ttsMs: data.tts_latency_ms,
        actionLabel: "Audio Brief (" + lang + ") · " + Math.round(qa.latency_ms) + " ms",
      });
    } catch (err) {
      out.innerHTML = '<div class="empty-state"><h3>Brief failed</h3><p>' + escapeHtml(err.message) + "</p></div>";
    } finally {
      $("genBriefBtn").disabled = false;
    }
  }

  async function runRedFlagsScan() {
    const fid = state.activeFilingId;
    const lang = $("langSelect").value;
    const out = $("flagsOutput");
    $("scanFlagsBtn").disabled = true;
    out.innerHTML = '<div class="empty-state"><span class="spinner"></span> Scanning filing for red flags, margin shifts &amp; guidance risks…</div>';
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
        '<div class="msg-meta"><span>Summary</span>' +
        metaCaption(data.grounding, [typeof data.latency_ms === "number" ? fmtSecs(data.latency_ms) : ""], { hideCount: true }) +
        "</div>" +
        '<div class="msg-body">' + renderRichMarkdown(safeSummary, fid) + "</div>";
      out.appendChild(summary);

      (data.flags || []).forEach((flag) => {
        const sev = (flag.severity || "watch").toLowerCase();
        const sevLabel = sev === "high" ? "High risk" : sev === "medium" ? "Medium" : sev === "low" ? "Low" : "Watch";
        const card = document.createElement("div");
        card.className = "flag-card " + sev;
        const detailHtml = renderRichMarkdown(flag.detail, fid);
        const detailKeys = inlineCitedKeys(detailHtml);
        const flagSources = flag.page && !detailKeys.has("page:" + flag.page)
          ? sourcesRow([{ fid: fid, page: flag.page, label: "p." + flag.page }])
          : "";
        card.innerHTML =
          '<div class="flag-header"><span class="flag-title">' + escapeHtml(flag.title) + '</span><span class="sev-tag ' + escapeHtml(sev) + '"><i aria-hidden="true"></i>' + sevLabel + "</span></div>" +
          (flag.metric ? '<div class="flag-metric">' + escapeHtml(flag.metric) + "</div>" : "") +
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

  async function runCompare(e) {
    if (e) e.preventDefault();
    const selected = Array.from(document.querySelectorAll("#compareCheckboxes input:checked")).map((i) => i.value);
    const q = ($("compareInput").value || "").trim();
    const out = $("compareOutput");
    if (selected.length < 2) {
      out.innerHTML = '<div class="empty-state"><h3>Select at least 2 filings</h3><p>Check 2 or 3 Nifty 50 filings above to compare side by side.</p></div>';
      return;
    }
    if (!q) return;
    const lang = $("langSelect").value;
    $("runCompareBtn").disabled = true;
    out.innerHTML = '<div class="empty-state"><span class="spinner"></span> Running multi-filing comparison via Sarvam 105B…</div>';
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
        citePills.push({ fid: c.filing_id, page: c.page, label: (c.company || c.filing_id) + " · p." + c.page });
      });

      card.innerHTML =
        '<div class="msg-meta"><span>Comparison · ' + selected.length + " filings</span>" +
        metaCaption(data.grounding, [typeof data.latency_ms === "number" ? fmtSecs(data.latency_ms) : ""]) +
        "</div>" +
        '<div class="msg-body">' + answerHtml + "</div>" +
        sourcesRow(citePills);
      out.appendChild(card);
      updateTelemetry({ llmMs: data.latency_ms, actionLabel: "Compare (" + selected.length + " filings) · " + Math.round(data.latency_ms) + " ms" });
      if (pillSources.length) {
        loadInspectorPage(pillSources[0].filing_id, pillSources[0].page, true);
      }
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
    $("uploadStatus").innerHTML = '<span class="spinner"></span> Ingesting via Sarvam Vision…';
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
      $("uploadStatus").textContent = "Upload failed: " + err.message;
      $("submitUploadBtn").disabled = false;
    }
  }

  document.addEventListener("click", (e) => {
    const btn = e.target.closest(".inline-cite, .cite-pill, .kpi-cell");
    if (!btn) return;
    const fid = btn.dataset.fid || state.activeFilingId;
    const pg = Number(btn.dataset.page) || 1;
    loadInspectorPage(fid, pg, true);
    // On phones the inspector is its own pane — bring the cited page straight into view.
    if (isMobileWorkspace()) setMobilePane("inspector");
  });

  async function init() {
    $("navOpenTerminalBtn").addEventListener("click", () => switchView("workspace"));
    $("heroEnterTerminalBtn").addEventListener("click", () => switchView("workspace"));
    $("wsBackHomeBtn").addEventListener("click", () => switchView("home"));

    $("heroHdfcDemoBtn").addEventListener("click", () => {
      selectActiveFiling("hdfc_bank_q2_fy27");
      $("langSelect").value = "hi-IN";
      switchTab("ask");
      switchView("workspace");
      submitQuestion("Q2 FY27 mein HDFC Bank ka standalone Net Interest Income aur PAT kitna tha?");
    });

    document.querySelectorAll(".ws-tab").forEach((btn) => {
      btn.addEventListener("click", () => switchTab(btn.dataset.tab));
    });
    $("filingSelect").addEventListener("change", (e) => selectActiveFiling(e.target.value));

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
          : "Page " + state.inspectorData.page + " / " + state.inspectorNumPages;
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
    $("micBtn").addEventListener("click", toggleMicRecording);
    $("genBriefBtn").addEventListener("click", generateAudioBrief);
    $("scanFlagsBtn").addEventListener("click", runRedFlagsScan);
    $("compareForm").addEventListener("submit", runCompare);

    document.querySelectorAll(".cmp-preset").forEach((btn) => {
      btn.addEventListener("click", () => {
        $("compareInput").value = btn.dataset.q;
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

    try {
      const h = await (await fetch("/health")).json();
      const live = Boolean(h.sarvam_api_configured);
      $("apiStatusText").textContent = live ? "Sarvam connected" : "Offline mode";
    } catch {
      $("apiStatusText").textContent = "Offline";
    }

    await refreshFilings("wipro_q2_fy27");
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();