/* ==========================================================================
   Bhav — Interactive 3D Financial Sculpture (Three.js WebGL)
   3 Beveled Brushed-Titanium & Frosted-Glass Filing Monoliths + Orbiting
   Champagne-Gold 3D Acoustic Waveform Ring + Studio Lighting + Canvas2D Fallback
   ========================================================================== */
(function () {
  "use strict";

  const MONOLITH_SPECS = [
    {
      id: "reliance_q2_fy27",
      ticker: "NSE: RELIANCE",
      company: "Reliance Industries",
      period: "Q2 FY27 · PAGE 01",
      headlineLabel: "CONSOLIDATED GROSS REVENUE",
      headlineValue: "₹362,268 Cr",
      delta: "+27.8% YoY",
      rows: [
        ["EBITDA", "₹62,409 Cr", "17.2%"],
        ["PAT", "₹29,550 Cr", "+33.8%"],
        ["RETAIL (RRVL)", "₹91,716 Cr", "p.2"],
      ],
      bars: [0.42, 0.56, 0.64, 0.72, 0.85, 0.96, 0.78, 0.88, 1.0],
      pos: [0.0, 0.15, 0.45],
      rot: [0.06, -0.34, 0.02],
      phase: 0.0,
    },
    {
      id: "hdfc_bank_q2_fy27",
      ticker: "NSE: HDFCBANK",
      company: "HDFC Bank",
      period: "Q2 FY27 · PAGE 04",
      headlineLabel: "NET INTEREST INCOME",
      headlineValue: "₹34,620 cr",
      delta: "+9.7% YoY",
      rows: [
        ["STANDALONE PAT", "₹19,510 cr", "+4.7%"],
        ["NIM (IEA)", "3.32%", "p.3"],
        ["GROSS NPA / CAR", "1.11%", "18.9%"],
      ],
      bars: [0.58, 0.62, 0.60, 0.69, 0.74, 0.79, 0.84, 0.88, 0.92],
      pos: [-1.85, -0.42, -0.82],
      rot: [0.09, -0.18, -0.04],
      phase: 2.1,
    },
    {
      id: "wipro_q2_fy27",
      ticker: "NSE: WIPRO",
      company: "Wipro",
      period: "Q2 FY27 · PAGE 01",
      headlineLabel: "GROSS REVENUE",
      headlineValue: "₹24,750 cr",
      delta: "+9.1% YoY",
      rows: [
        ["NET INCOME", "₹3,200 cr", "EPS ₹3.23"],
        ["IT MARGIN", "16.5%", "+50 bps"],
        ["BOOKINGS", "$2,595M", "p.1"],
      ],
      bars: [0.50, 0.48, 0.55, 0.61, 0.65, 0.70, 0.73, 0.79, 0.83],
      pos: [2.15, 0.62, -0.92],
      rot: [0.04, -0.48, 0.05],
      phase: 4.2,
    },
  ];

  function createEtchedPlateTexture(spec) {
    const w = 768;
    const h = 1024;
    const c = document.createElement("canvas");
    c.width = w;
    c.height = h;
    const ctx = c.getContext("2d");

    // Deep brushed titanium-obsidian base gradient
    const bg = ctx.createLinearGradient(0, 0, w, h);
    bg.addColorStop(0, "#191a22");
    bg.addColorStop(0.45, "#0e0f14");
    bg.addColorStop(1, "#09090d");
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, w, h);

    // Subtle specular diagonal glass sheen
    const sheen = ctx.createLinearGradient(0, 0, w * 0.85, h * 0.6);
    sheen.addColorStop(0, "rgba(255, 248, 232, 0.09)");
    sheen.addColorStop(0.32, "rgba(216, 179, 106, 0.04)");
    sheen.addColorStop(0.55, "rgba(255, 255, 255, 0.0)");
    ctx.fillStyle = sheen;
    ctx.fillRect(0, 0, w, h);

    // Architectural etched hairline grid
    ctx.strokeStyle = "rgba(255, 255, 255, 0.045)";
    ctx.lineWidth = 1;
    for (let x = 48; x < w; x += 64) {
      ctx.beginPath();
      ctx.moveTo(x, 0);
      ctx.lineTo(x, h);
      ctx.stroke();
    }
    for (let y = 48; y < h; y += 64) {
      ctx.beginPath();
      ctx.moveTo(0, y);
      ctx.lineTo(w, y);
      ctx.stroke();
    }

    // Outer inset champagne-gold architectural frame
    ctx.strokeStyle = "rgba(216, 179, 106, 0.55)";
    ctx.lineWidth = 2;
    ctx.strokeRect(24, 24, w - 48, h - 48);

    // Top corner registration marks
    ctx.fillStyle = "#d8b36a";
    ctx.fillRect(24, 24, 28, 3);
    ctx.fillRect(w - 52, 24, 28, 3);
    ctx.fillRect(24, h - 27, 28, 3);
    ctx.fillRect(w - 52, h - 27, 28, 3);

    // Header row: Ticker + Period
    ctx.font = "600 20px 'JetBrains Mono', monospace";
    ctx.fillStyle = "#d8b36a";
    ctx.fillText(spec.ticker, 56, 86);

    ctx.font = "500 18px 'JetBrains Mono', monospace";
    ctx.fillStyle = "#8e8c84";
    ctx.textAlign = "right";
    ctx.fillText(spec.period, w - 56, 86);
    ctx.textAlign = "left";

    // Horizontal rule
    ctx.strokeStyle = "rgba(255, 255, 255, 0.14)";
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.moveTo(56, 110);
    ctx.lineTo(w - 56, 110);
    ctx.stroke();

    // Company name in serif
    ctx.font = "400 54px 'Instrument Serif', Georgia, serif";
    ctx.fillStyle = "#f3f1ea";
    ctx.fillText(spec.company, 56, 182);

    // Headline KPI label
    ctx.font = "500 17px 'JetBrains Mono', monospace";
    ctx.fillStyle = "#8e8c84";
    ctx.fillText(spec.headlineLabel, 56, 256);

    // Headline KPI value
    ctx.font = "600 62px 'JetBrains Mono', monospace";
    ctx.fillStyle = "#f3f1ea";
    ctx.fillText(spec.headlineValue, 56, 330);

    // Delta tag
    ctx.font = "500 22px 'JetBrains Mono', monospace";
    ctx.fillStyle = "#7fa68a";
    ctx.fillText(spec.delta, 56, 372);

    // Etched micro bar chart
    const chartTop = 430;
    const chartH = 160;
    const chartW = w - 112;
    const barGap = 16;
    const barW = (chartW - barGap * (spec.bars.length - 1)) / spec.bars.length;

    ctx.strokeStyle = "rgba(255, 255, 255, 0.10)";
    ctx.beginPath();
    ctx.moveTo(56, chartTop + chartH);
    ctx.lineTo(w - 56, chartTop + chartH);
    ctx.stroke();

    spec.bars.forEach((amp, idx) => {
      const bh = Math.round(amp * (chartH - 18));
      const bx = 56 + idx * (barW + barGap);
      const by = chartTop + chartH - bh;
      const isLast = idx === spec.bars.length - 1;
      const barGrad = ctx.createLinearGradient(0, by, 0, chartTop + chartH);
      if (isLast) {
        barGrad.addColorStop(0, "#e7cb8f");
        barGrad.addColorStop(1, "rgba(216, 179, 106, 0.25)");
      } else {
        barGrad.addColorStop(0, "rgba(243, 241, 234, 0.42)");
        barGrad.addColorStop(1, "rgba(243, 241, 234, 0.08)");
      }
      ctx.fillStyle = barGrad;
      ctx.fillRect(bx, by, barW, bh);
    });

    // Ledger rows
    let rowY = 664;
    spec.rows.forEach((row) => {
      ctx.strokeStyle = "rgba(255, 255, 255, 0.10)";
      ctx.beginPath();
      ctx.moveTo(56, rowY - 34);
      ctx.lineTo(w - 56, rowY - 34);
      ctx.stroke();

      ctx.font = "500 18px 'JetBrains Mono', monospace";
      ctx.fillStyle = "#8e8c84";
      ctx.fillText(row[0], 56, rowY);

      ctx.font = "600 22px 'JetBrains Mono', monospace";
      ctx.fillStyle = "#f3f1ea";
      ctx.textAlign = "right";
      ctx.fillText(row[1], w - 180, rowY);

      ctx.font = "500 18px 'JetBrains Mono', monospace";
      ctx.fillStyle = "#d8b36a";
      ctx.fillText(row[2], w - 56, rowY);
      ctx.textAlign = "left";

      rowY += 74;
    });

    // Footer verification stamp
    ctx.strokeStyle = "rgba(216, 179, 106, 0.30)";
    ctx.beginPath();
    ctx.moveTo(56, h - 102);
    ctx.lineTo(w - 56, h - 102);
    ctx.stroke();

    ctx.font = "500 16px 'JetBrains Mono', monospace";
    ctx.fillStyle = "#d8b36a";
    ctx.fillText("SARVAM VISION · GROUNDED VERIFIED", 56, h - 62);

    return c;
  }

  function createRoundedPlateGeometry(THREE, width, height, radius, depth) {
    const x = -width / 2;
    const y = -height / 2;
    const shape = new THREE.Shape();
    shape.moveTo(x + radius, y);
    shape.lineTo(x + width - radius, y);
    shape.quadraticCurveTo(x + width, y, x + width, y + radius);
    shape.lineTo(x + width, y + height - radius);
    shape.quadraticCurveTo(x + width, y + height, x + width - radius, y + height);
    shape.lineTo(x + radius, y + height);
    shape.quadraticCurveTo(x, y + height, x, y + height - radius);
    shape.lineTo(x, y + radius);
    shape.quadraticCurveTo(x, y, x + radius, y);

    const geom = new THREE.ExtrudeGeometry(shape, {
      depth: depth,
      bevelEnabled: true,
      bevelThickness: 0.045,
      bevelSize: 0.035,
      bevelSegments: 4,
      curveSegments: 12,
    });
    geom.center();
    return geom;
  }

  function createSoftDotTexture(THREE) {
    const size = 64;
    const c = document.createElement("canvas");
    c.width = size;
    c.height = size;
    const ctx = c.getContext("2d");
    const g = ctx.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2);
    g.addColorStop(0, "rgba(255, 244, 214, 1)");
    g.addColorStop(0.35, "rgba(216, 179, 106, 0.7)");
    g.addColorStop(1, "rgba(216, 179, 106, 0)");
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, size, size);
    const tex = new THREE.CanvasTexture(c);
    return tex;
  }

  function startCanvas2DFallback(canvas) {
    const ctx = canvas.getContext("2d");
    let t = 0;
    let mx = 0;
    let my = 0;

    function resize() {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      canvas.width = canvas.clientWidth * dpr;
      canvas.height = canvas.clientHeight * dpr;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }
    resize();
    window.addEventListener("resize", resize);
    window.addEventListener("mousemove", (e) => {
      mx = (e.clientX / window.innerWidth - 0.5) * 24;
      my = (e.clientY / window.innerHeight - 0.5) * 16;
    });

    function draw() {
      t += 0.015;
      const w = canvas.clientWidth;
      const h = canvas.clientHeight;
      ctx.clearRect(0, 0, w, h);

      const cx = w > 800 ? w * 0.68 : w * 0.5;
      const cy = w > 800 ? h * 0.48 : h * 0.34;

      // Orbiting champagne-gold acoustic ellipse
      ctx.save();
      ctx.translate(cx + mx * 0.5, cy + my * 0.5);
      ctx.rotate(-0.26);
      ctx.strokeStyle = "rgba(216, 179, 106, 0.42)";
      ctx.lineWidth = 1.25;
      ctx.beginPath();
      ctx.ellipse(0, 0, 260, 88, 0, 0, Math.PI * 2);
      ctx.stroke();

      for (let i = 0; i < 64; i++) {
        const a = (i / 64) * Math.PI * 2 + t * 0.35;
        const px = Math.cos(a) * 260;
        const py = Math.sin(a) * 88;
        const bar = 10 + 18 * Math.abs(Math.sin(t * 2.2 + i * 0.45));
        ctx.strokeStyle = "rgba(231, 203, 143, 0.72)";
        ctx.beginPath();
        ctx.moveTo(px, py - bar / 2);
        ctx.lineTo(px, py + bar / 2);
        ctx.stroke();
      }
      ctx.restore();

      // Three isometric monolith plates
      [
        { dx: 115, dy: -36, title: "WIPRO", val: "₹24,750 cr" },
        { dx: -110, dy: 28, title: "HDFC BANK", val: "₹34,620 cr" },
        { dx: 0, dy: 0, title: "RELIANCE", val: "₹362,268 Cr" },
      ].forEach((p, idx) => {
        const floatY = Math.sin(t + idx * 1.9) * 8;
        ctx.save();
        ctx.translate(cx + p.dx + mx * (0.4 + idx * 0.2), cy + p.dy + floatY + my * 0.3);
        ctx.transform(1, -0.14, 0, 1, 0, 0);
        const grad = ctx.createLinearGradient(-85, -115, 85, 115);
        grad.addColorStop(0, "#1c1d26");
        grad.addColorStop(1, "#0b0c10");
        ctx.fillStyle = grad;
        ctx.fillRect(-85, -115, 170, 230);
        ctx.strokeStyle = idx === 2 ? "rgba(216,179,106,0.75)" : "rgba(255,255,255,0.2)";
        ctx.lineWidth = 1.5;
        ctx.strokeRect(-85, -115, 170, 230);
        ctx.fillStyle = "#d8b36a";
        ctx.font = "600 11px monospace";
        ctx.fillText(p.title, -68, -82);
        ctx.fillStyle = "#f3f1ea";
        ctx.font = "600 19px monospace";
        ctx.fillText(p.val, -68, -46);
        ctx.restore();
      });

      requestAnimationFrame(draw);
    }
    draw();
  }

  function initHero3D() {
    const canvas = document.getElementById("hero3dCanvas");
    if (!canvas) return;

    const THREE = window.THREE;
    if (!THREE) {
      startCanvas2DFallback(canvas);
      return;
    }

    let renderer;
    try {
      renderer = new THREE.WebGLRenderer({
        canvas,
        antialias: true,
        alpha: true,
        powerPreference: "high-performance",
      });
    } catch {
      startCanvas2DFallback(canvas);
      return;
    }

    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.25;
    renderer.outputEncoding = THREE.sRGBEncoding;

    const scene = new THREE.Scene();

    // Subtle studio reflection environment using PMREMGenerator
    const pmrem = new THREE.PMREMGenerator(renderer);
    const envScene = new THREE.Scene();
    envScene.background = new THREE.Color(0x0b0b10);
    const lightPanel1 = new THREE.Mesh(
      new THREE.PlaneGeometry(14, 14),
      new THREE.MeshBasicMaterial({ color: 0xffe8bc, side: THREE.DoubleSide })
    );
    lightPanel1.position.set(8, 7, 8);
    lightPanel1.lookAt(0, 0, 0);
    envScene.add(lightPanel1);

    const lightPanel2 = new THREE.Mesh(
      new THREE.PlaneGeometry(12, 12),
      new THREE.MeshBasicMaterial({ color: 0x9fb2cc, side: THREE.DoubleSide })
    );
    lightPanel2.position.set(-9, 3, -6);
    lightPanel2.lookAt(0, 0, 0);
    envScene.add(lightPanel2);

    const envRT = pmrem.fromScene(envScene, 0.04);
    scene.environment = envRT.texture;
    pmrem.dispose();

    const camera = new THREE.PerspectiveCamera(36, 1, 0.1, 100);
    camera.position.set(0, 0.35, 10.6);

    // Studio Lighting Rig
    const ambient = new THREE.AmbientLight(0xd8d5cc, 0.55);
    scene.add(ambient);

    const keyLight = new THREE.DirectionalLight(0xf6dfb0, 2.4);
    keyLight.position.set(6, 7, 7);
    scene.add(keyLight);

    const rimLight = new THREE.DirectionalLight(0xc2d3ea, 1.9);
    rimLight.position.set(-7, 4, -5);
    scene.add(rimLight);

    const goldBounce = new THREE.PointLight(0xd8b36a, 2.2, 18);
    goldBounce.position.set(2.2, -3.2, 4.0);
    scene.add(goldBounce);

    const topSpot = new THREE.PointLight(0xffffff, 1.1, 16);
    topSpot.position.set(-1.5, 5.2, 3.5);
    scene.add(topSpot);

    // Master sculpture group positioned to balance the left editorial column
    const sculpture = new THREE.Group();
    scene.add(sculpture);

    // Build the 3 Beveled Brushed-Titanium & Frosted-Glass Filing Monoliths
    const monolithGroups = [];
    const plateW = 2.05;
    const plateH = 2.75;
    const plateD = 0.12;
    const plateGeom = createRoundedPlateGeometry(THREE, plateW, plateH, 0.08, plateD);
    const edgeGeom = new THREE.EdgesGeometry(plateGeom, 24);

    MONOLITH_SPECS.forEach((spec, idx) => {
      const grp = new THREE.Group();
      grp.position.set(spec.pos[0], spec.pos[1], spec.pos[2]);
      grp.rotation.set(spec.rot[0], spec.rot[1], spec.rot[2]);

      // Machined dark titanium body
      const bodyMat = new THREE.MeshPhysicalMaterial({
        color: idx === 0 ? 0x1a1b24 : 0x14151c,
        metalness: 0.82,
        roughness: 0.22,
        clearcoat: 0.85,
        clearcoatRoughness: 0.14,
        reflectivity: 0.9,
      });
      const bodyMesh = new THREE.Mesh(plateGeom, bodyMat);
      grp.add(bodyMesh);

      // Etched financial ledger front glass face
      const texCanvas = createEtchedPlateTexture(spec);
      const tex = new THREE.CanvasTexture(texCanvas);
      tex.encoding = THREE.sRGBEncoding;
      tex.anisotropy = 4;

      const faceMat = new THREE.MeshPhysicalMaterial({
        map: tex,
        metalness: 0.28,
        roughness: 0.26,
        clearcoat: 0.9,
        clearcoatRoughness: 0.12,
        transparent: true,
        opacity: 0.96,
      });
      const faceMesh = new THREE.Mesh(new THREE.PlaneGeometry(plateW - 0.06, plateH - 0.06), faceMat);
      faceMesh.position.z = plateD / 2 + 0.048;
      grp.add(faceMesh);

      // Crisp brushed champagne-gold chamfer rim wireframe
      const rimMat = new THREE.LineBasicMaterial({
        color: idx === 0 ? 0xe7cb8f : 0x9b8252,
        transparent: true,
        opacity: idx === 0 ? 0.65 : 0.32,
      });
      const rimLines = new THREE.LineSegments(edgeGeom, rimMat);
      grp.add(rimLines);

      grp.userData = { baseY: spec.pos[1], baseRotY: spec.rot[1], phase: spec.phase };
      sculpture.add(grp);
      monolithGroups.push(grp);
    });

    // Orbiting 3D Precision Acoustic Waveform Ring & Gyroscope
    const gyroGroup = new THREE.Group();
    gyroGroup.rotation.set(0.32, -0.22, -0.18);
    sculpture.add(gyroGroup);

    const outerRingMat = new THREE.MeshStandardMaterial({
      color: 0xd8b36a,
      metalness: 0.92,
      roughness: 0.18,
    });
    const outerRing = new THREE.Mesh(new THREE.TorusGeometry(3.22, 0.015, 16, 128), outerRingMat);
    outerRing.rotation.x = Math.PI / 2;
    gyroGroup.add(outerRing);

    const innerRingMat = new THREE.MeshStandardMaterial({
      color: 0x9a9890,
      metalness: 0.88,
      roughness: 0.24,
      transparent: true,
      opacity: 0.55,
    });
    const innerRing = new THREE.Mesh(new THREE.TorusGeometry(2.92, 0.008, 12, 128), innerRingMat);
    innerRing.rotation.x = Math.PI / 2 + 0.28;
    gyroGroup.add(innerRing);

    // 72 Dynamic 3D Champagne-Gold Acoustic Waveform Bars around the torus orbit
    const BAR_COUNT = 72;
    const waveBars = [];
    const barGeom = new THREE.BoxGeometry(0.028, 1.0, 0.028);
    const barMatGold = new THREE.MeshStandardMaterial({
      color: 0xe7cb8f,
      emissive: 0x5c461e,
      emissiveIntensity: 0.55,
      metalness: 0.85,
      roughness: 0.2,
    });
    const barMatPlat = new THREE.MeshStandardMaterial({
      color: 0xc8c5bc,
      metalness: 0.85,
      roughness: 0.25,
    });

    const waveRingGroup = new THREE.Group();
    gyroGroup.add(waveRingGroup);

    for (let i = 0; i < BAR_COUNT; i++) {
      const angle = (i / BAR_COUNT) * Math.PI * 2;
      const radius = 3.22;
      const bar = new THREE.Mesh(barGeom, i % 3 === 0 ? barMatGold : barMatPlat);
      bar.position.set(Math.cos(angle) * radius, 0, Math.sin(angle) * radius);
      bar.userData = { angle, seed: i * 0.42 };
      waveRingGroup.add(bar);
      waveBars.push(bar);
    }

    // Backdrop: studio-lit obsidian radial gradient (CSS .hero-stage); no particle field.

    // Responsive sizing & composition offset
    let mobileComposition = false;
    let mobileLookY = 0.15;
    const BASE_CAM_Z = 10.6;
    const HALF_TAN = Math.tan(THREE.MathUtils.degToRad(36 / 2));

    // World-space bounds of the sculpture (3 monoliths + orbiting waveform ring + bars), relative to its origin
    const BOUND_X = 3.75;
    const BOUND_TOP = 2.35;
    const BOUND_BOTTOM = -2.45;

    function resize() {
      const w = canvas.clientWidth || window.innerWidth;
      const h = canvas.clientHeight || window.innerHeight;
      renderer.setSize(w, h, false);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      mobileComposition = false;

      if (w >= 1100) {
        sculpture.position.set(2.42, 0.18, 0);
        sculpture.scale.setScalar(0.94);
      } else if (w > 768) {
        sculpture.position.set(1.45, 0.2, -0.8);
        sculpture.scale.setScalar(0.82);
      } else {
        // Phone: fit all 3 monoliths + waveform ring inside the upper 3D stage,
        // strictly above the editorial eyebrow. Solved in screen space so it holds
        // for 360x800, 390x844 and short phones alike.
        mobileComposition = true;
        const navH = 58;
        const eyebrow = document.querySelector(".hero-eyebrow");
        const stage = canvas.parentElement;
        let eyebrowTop = h * 0.46;
        if (eyebrow && stage) {
          eyebrowTop = eyebrow.getBoundingClientRect().top - stage.getBoundingClientRect().top;
        }
        // v12.5 P1: the language picker sits above the eyebrow, and Indic labels
        // ("अपनी भाषा चुनें") overlapped the 3D cards. Keep the cards above the picker.
        const langPicker = document.querySelector(".home-lang-picker") || document.querySelector(".home-lang-label");
        if (langPicker && stage) {
          const pickerTop = langPicker.getBoundingClientRect().top - stage.getBoundingClientRect().top;
          if (pickerTop > 0 && pickerTop < eyebrowTop) eyebrowTop = pickerTop;
        }
        const topPx = navH + 14;
        const bottomPx = Math.max(topPx + 120, eyebrowTop - 22);
        const dist = BASE_CAM_Z + 1.2;
        const worldPerPx = (2 * dist * HALF_TAN) / h;
        const availW = (w - 20) * worldPerPx;
        const availH = (bottomPx - topPx) * worldPerPx;
        const scale = Math.min(0.62, availW / (BOUND_X * 2), availH / (BOUND_TOP - BOUND_BOTTOM));
        const centerPx = (topPx + bottomPx) / 2;
        // Screen centre offset (px, +down) -> world y at the sculpture depth
        const centerWorldY = -(centerPx - h / 2) * worldPerPx;
        const boundMid = (BOUND_TOP + BOUND_BOTTOM) / 2;
        sculpture.scale.setScalar(scale);
        sculpture.position.set(0.0, centerWorldY - boundMid * scale, -1.2);
        mobileLookY = 0.15;
      }
    }
    resize();
    window.addEventListener("resize", resize);
    window.addEventListener("bhav:languagechange", () => requestAnimationFrame(resize));
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(() => resize()).catch(() => {});

    // Smooth mouse-driven 3D camera parallax
    let targetMouseX = 0;
    let targetMouseY = 0;
    let curMouseX = 0;
    let curMouseY = 0;

    window.addEventListener("mousemove", (e) => {
      targetMouseX = (e.clientX / window.innerWidth - 0.5) * 2;
      targetMouseY = (e.clientY / window.innerHeight - 0.5) * 2;
    });

    // Touch / pen parallax: passive listeners so a thumb swipe tilts the sculpture
    // without ever blocking vertical page scroll.
    const applyPointer = (x, y) => {
      targetMouseX = (x / window.innerWidth - 0.5) * 2;
      targetMouseY = (y / window.innerHeight - 0.5) * 2;
    };
    const stageEl = canvas.parentElement || canvas;
    stageEl.addEventListener("touchstart", (e) => {
      if (e.touches && e.touches[0]) applyPointer(e.touches[0].clientX, e.touches[0].clientY);
    }, { passive: true });
    stageEl.addEventListener("touchmove", (e) => {
      if (e.touches && e.touches[0]) applyPointer(e.touches[0].clientX, e.touches[0].clientY);
    }, { passive: true });
    stageEl.addEventListener("pointermove", (e) => {
      if (e.pointerType && e.pointerType !== "mouse") applyPointer(e.clientX, e.clientY);
    }, { passive: true });

    const clock = new THREE.Clock();

    function animate() {
      requestAnimationFrame(animate);
      // Pause heavy rendering when workspace view is active
      if (document.body.classList.contains("view-workspace")) return;

      const t = clock.getElapsedTime();

      curMouseX += (targetMouseX - curMouseX) * 0.05;
      curMouseY += (targetMouseY - curMouseY) * 0.05;

      // Gentle camera parallax
      camera.position.x = curMouseX * 0.55;
      camera.position.y = 0.35 - curMouseY * 0.35;
      camera.lookAt(sculpture.position.x * 0.28, mobileComposition ? mobileLookY : 0.15, 0);

      // Subtle breathing & levitation of the 3 filing monoliths
      monolithGroups.forEach((grp, idx) => {
        const d = grp.userData;
        grp.position.y = d.baseY + Math.sin(t * 0.85 + d.phase) * 0.13;
        grp.rotation.y = d.baseRotY + Math.sin(t * 0.45 + d.phase) * 0.05 + curMouseX * (0.08 + idx * 0.02);
        grp.rotation.x = 0.05 + curMouseY * 0.05;
      });

      // Rotate orbiting waveform ring & undulate acoustic bars
      waveRingGroup.rotation.y = t * 0.16;
      innerRing.rotation.z = -t * 0.09;

      for (let i = 0; i < BAR_COUNT; i++) {
        const b = waveBars[i];
        const amp =
          0.16 +
          0.42 * Math.abs(Math.sin(t * 2.1 + b.userData.seed) * Math.cos(t * 0.9 - b.userData.seed * 0.5));
        b.scale.y = amp;
      }

      renderer.render(scene, camera);
    }

    animate();
  }

  // Lazy-load Three.js (~608 KB) only after the window has loaded and the browser
  // is idle, so it never blocks first paint. If it fails to load, the lightweight
  // Canvas2D fallback draws the hero instead.
  function loadThree() {
    if (window.THREE) {
      initHero3D();
      return;
    }
    const script = document.createElement("script");
    script.src = "/static/vendor/three.min.js";
    script.async = true;
    script.onload = function () { initHero3D(); };
    script.onerror = function () { initHero3D(); };
    document.head.appendChild(script);
  }

  function scheduleThree() {
    if (!document.getElementById("hero3dCanvas")) return;
    const idle = window.requestIdleCallback
      ? function (fn) { window.requestIdleCallback(fn, { timeout: 2000 }); }
      : function (fn) { window.setTimeout(fn, 300); };
    const afterPaint = function () {
      window.requestAnimationFrame(function () { idle(loadThree); });
    };
    if (document.readyState === "complete") afterPaint();
    else window.addEventListener("load", afterPaint, { once: true });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", scheduleThree);
  } else {
    scheduleThree();
  }
})();
