// Salle de réflexion : visualisation plein écran pendant que les agents analysent une valeur.
// API : THEATRE.open(symbole, nom, raison) · THEATRE.step(agent, statut, texte) · THEATRE.verdict(final, raisons) · THEATRE.close()
(() => {
  const AG = {
    Neon: { c: [224, 92, 255], role: "Thèse" }, Hydrogen: { c: [51, 209, 255], role: "Backtest" },
    Argon: { c: [255, 181, 71], role: "Débat" }, Carbon: { c: [244, 240, 106], role: "Décision" },
  };
  const SOURCES = [
    { k: "Python", label: "Cours BVC", c: [45, 226, 197] }, { k: "Actualités", label: "Actualités", c: [155, 123, 255] },
    { k: "Fondamentaux", label: "Fondamentaux", c: [120, 200, 255] }, { k: "MASI", label: "MASI", c: [45, 226, 160] },
    { k: "Superviseur", label: "Œil humain", c: [255, 140, 180] },
  ];
  const STAGES = ["Données", "Neon", "Hydrogen", "Argon", "Carbon"];
  const NEXT = { Python: "Neon", "Actualités": "Neon", Fondamentaux: "Neon", Superviseur: "Neon", Neon: "Hydrogen", Hydrogen: "Argon", Argon: "Carbon" };
  const rgba = (c, a) => `rgba(${c[0]},${c[1]},${c[2]},${a})`;

  const root = document.createElement("div");
  root.id = "theatre";
  root.innerHTML = `<canvas></canvas>
    <div class="th-top"><div class="th-kicker">Salle de réflexion</div><div class="th-title"></div><div class="th-reason"></div></div>
    <button class="th-close" title="Réduire (Échap)">✕</button>
    <div class="th-thought"><div class="th-who"></div><div class="th-text"></div></div>
    <div class="th-verdict"><div class="th-v"></div><ul class="th-reasons"></ul></div>
    <div class="th-stages">${STAGES.map(s => `<button type="button" class="th-stage" data-s="${s}"><i></i><span>${s}</span></button>`).join("")}</div>`;
  const pill = document.createElement("button");
  pill.id = "theatre-pill"; pill.hidden = true;
  document.body.append(root, pill);
  const cv = root.querySelector("canvas"), cx = cv.getContext("2d");
  const $ = s => root.querySelector(s);

  const S = { open: false, t0: 0, active: null, done: new Set(), sourcesLit: new Set(), pulses: [], sparks: [], stars: [],
              typeTarget: "", typed: 0, verdict: null, shock: [], symbol: "", hideTimer: null };
  let W, H, CX, CY, R, DPR;

  function layout() {
    DPR = devicePixelRatio || 1;
    W = cv.width = innerWidth * DPR; H = cv.height = innerHeight * DPR;
    CX = W / 2; CY = H * 0.46; R = Math.min(W, H) * 0.25;
    S.stars = Array.from({ length: 260 }, () => ({ x: Math.random() * W, y: Math.random() * H, z: Math.random(), tw: Math.random() * 6 }));
  }
  const agentPos = (i, t) => {   // ellipse lentement tournante
    const a = -Math.PI / 2 + i * Math.PI / 2 + Math.sin(t * 0.07) * 0.12;
    return [CX + Math.cos(a) * R * 1.25, CY + Math.sin(a) * R * 0.92];
  };
  const sourcePos = (i, t) => {
    const a = Math.PI * 0.62 + (i / (SOURCES.length - 1)) * Math.PI * 0.76 + Math.sin(t * 0.05 + i) * 0.02;
    return [CX + Math.cos(a) * R * 2.05, CY + Math.sin(a) * R * 1.55];
  };
  function ctrl(x1, y1, x2, y2, t, k) {
    const mx = (x1 + x2) / 2, my = (y1 + y2) / 2, dx = y2 - y1, dy = x1 - x2;
    const w = Math.sin(t * 0.8 + k) * 0.22 + 0.18;
    return [mx + dx * w, my + dy * w];
  }
  function bez(p0, p1, p2, u) {
    const v = 1 - u;
    return [v * v * p0[0] + 2 * v * u * p1[0] + u * u * p2[0], v * v * p0[1] + 2 * v * u * p1[1] + u * u * p2[1]];
  }
  function glow(x, y, r, c, a) {
    const g = cx.createRadialGradient(x, y, 0, x, y, r);
    g.addColorStop(0, rgba([255, 255, 255], a)); g.addColorStop(0.18, rgba(c, a * 0.9)); g.addColorStop(1, rgba(c, 0));
    cx.fillStyle = g; cx.beginPath(); cx.arc(x, y, r, 0, Math.PI * 2); cx.fill();
  }
  function nebula(x, y, r, c, t, seed, energy) {
    for (let layer = 0; layer < 4; layer++) {
      cx.beginPath();
      for (let k = 0; k <= 64; k++) {
        const a = (k / 64) * Math.PI * 2;
        const n = Math.sin(a * 3 + t * (1.2 + layer * 0.3) + seed) * 0.5 + Math.sin(a * 5 - t * 0.9 + seed * 2 + layer) * 0.3 + Math.sin(a * 7 + t * 0.4) * 0.2;
        const rr = r * (1 - layer * 0.18) * (1 + n * (0.14 + energy * 0.12));
        const px = x + Math.cos(a) * rr, py = y + Math.sin(a) * rr;
        k ? cx.lineTo(px, py) : cx.moveTo(px, py);
      }
      cx.closePath();
      cx.fillStyle = rgba(c, (0.05 + energy * 0.06) * (layer + 1));
      cx.fill();
    }
    glow(x, y, r * (0.9 + energy * 0.6), c, 0.25 + energy * 0.5);
  }

  function frame(now) {
    if (!S.open) return;
    const t = (now - S.t0) / 1000;
    // fond : nébuleuse profonde + étoiles scintillantes
    const bg = cx.createRadialGradient(CX, CY, 0, CX, CY, Math.max(W, H) * 0.75);
    bg.addColorStop(0, "#0b1226"); bg.addColorStop(0.5, "#050914"); bg.addColorStop(1, "#010205");
    cx.globalCompositeOperation = "source-over"; cx.fillStyle = bg; cx.fillRect(0, 0, W, H);
    for (const s of S.stars) {
      const a = 0.15 + 0.35 * s.z * (0.5 + 0.5 * Math.sin(t * 1.4 + s.tw));
      cx.fillStyle = `rgba(190,210,255,${a})`; cx.fillRect(s.x, s.y + Math.sin(t * 0.1 + s.tw) * 2, 1.3 * DPR * s.z + 0.4, 1.3 * DPR * s.z + 0.4);
    }
    cx.globalCompositeOperation = "lighter";
    const names = Object.keys(AG);
    const act = S.active;
    // filaments sources -> noyau
    SOURCES.forEach((src, i) => {
      const p = sourcePos(i, t), c1 = ctrl(p[0], p[1], CX, CY, t, i + 7), lit = S.sourcesLit.has(src.k);
      cx.strokeStyle = rgba(src.c, lit ? 0.32 : 0.08); cx.lineWidth = (lit ? 1.6 : 0.8) * DPR;
      cx.beginPath(); cx.moveTo(p[0], p[1]); cx.quadraticCurveTo(c1[0], c1[1], CX, CY); cx.stroke();
      glow(p[0], p[1], (lit ? 26 : 14) * DPR, src.c, lit ? 0.75 : 0.25);
      if (lit && Math.random() < 0.06) S.pulses.push({ p0: p, p1: c1, p2: [CX, CY], u: 0, sp: 0.012 + Math.random() * 0.01, c: src.c });
    });
    // filaments noyau <-> agents
    names.forEach((n, i) => {
      const p = agentPos(i, t), c1 = ctrl(CX, CY, p[0], p[1], t, i), on = act === n, done = S.done.has(n);
      cx.strokeStyle = rgba(AG[n].c, on ? 0.55 : done ? 0.22 : 0.07); cx.lineWidth = (on ? 2.4 : 1) * DPR;
      cx.beginPath(); cx.moveTo(CX, CY); cx.quadraticCurveTo(c1[0], c1[1], p[0], p[1]); cx.stroke();
      if (on && Math.random() < 0.22) {
        const out = Math.random() < 0.5;
        S.pulses.push(out ? { p0: [CX, CY], p1: c1, p2: p, u: 0, sp: 0.016 + Math.random() * 0.012, c: AG[n].c }
                          : { p0: p, p1: c1, p2: [CX, CY], u: 0, sp: 0.014 + Math.random() * 0.01, c: AG[n].c });
      }
    });
    // impulsions lumineuses avec traînée
    S.pulses = S.pulses.filter(q => q.u < 1);
    for (const q of S.pulses) {
      q.u += q.sp;
      for (let k = 0; k < 6; k++) {
        const u = Math.max(0, q.u - k * 0.018), [x, y] = bez(q.p0, q.p1, q.p2, u);
        glow(x, y, (7 - k) * DPR * 1.3, q.c, 0.5 * (1 - k / 6));
      }
    }
    // noyau
    const coreE = act ? 0.7 + 0.3 * Math.sin(t * 5) : 0.35;
    const vcol = S.verdict ? (S.verdict === "GO" ? [45, 226, 160] : S.verdict === "GO SMALLER" ? [255, 181, 71] : [255, 92, 122]) : [45, 226, 197];
    nebula(CX, CY, R * 0.32, vcol, t * 1.3, 3, coreE);
    glow(CX, CY, R * 0.5, [155, 123, 255], 0.18 + coreE * 0.1);
    // agents
    names.forEach((n, i) => {
      const [x, y] = agentPos(i, t), on = act === n, done = S.done.has(n);
      nebula(x, y, R * (on ? 0.24 : 0.16), AG[n].c, t * (on ? 2.2 : 0.8), i * 1.9, on ? 1 : done ? 0.45 : 0.15);
      if (on && Math.random() < 0.5) S.sparks.push({ x, y, vx: (Math.random() - 0.5) * 3 * DPR, vy: (Math.random() - 0.5) * 3 * DPR, life: 1, c: AG[n].c });
      cx.globalCompositeOperation = "source-over";
      cx.font = `${600} ${12 * DPR}px "Segoe UI", sans-serif`; cx.textAlign = "center";
      cx.fillStyle = rgba(AG[n].c, on ? 1 : done ? 0.75 : 0.4);
      cx.fillText(n.toUpperCase(), x, y + R * 0.3 + 10 * DPR);
      cx.font = `${11 * DPR}px "Segoe UI", sans-serif`; cx.fillStyle = `rgba(170,185,215,${on ? 0.9 : 0.45})`;
      cx.fillText(AG[n].role + (done && !on ? " ✓" : ""), x, y + R * 0.3 + 26 * DPR);
      cx.globalCompositeOperation = "lighter";
    });
    SOURCES.forEach((src, i) => {
      const [x, y] = sourcePos(i, t);
      cx.globalCompositeOperation = "source-over"; cx.font = `${11 * DPR}px "Segoe UI", sans-serif`; cx.textAlign = "center";
      cx.fillStyle = rgba(src.c, S.sourcesLit.has(src.k) ? 0.95 : 0.4); cx.fillText(src.label, x, y + 30 * DPR);
      cx.globalCompositeOperation = "lighter";
    });
    // étincelles
    S.sparks = S.sparks.filter(s => s.life > 0);
    for (const s of S.sparks) { s.x += s.vx; s.y += s.vy; s.life -= 0.02; glow(s.x, s.y, 4 * DPR, s.c, s.life * 0.6); }
    // ondes de choc du verdict
    S.shock = S.shock.filter(q => q.r < q.max);
    for (const q of S.shock) {
      q.r += q.v; cx.strokeStyle = rgba(q.c, 0.7 * (1 - q.r / q.max)); cx.lineWidth = q.w * DPR;
      cx.beginPath(); cx.arc(CX, CY, q.r, 0, Math.PI * 2); cx.stroke();
    }
    cx.globalCompositeOperation = "source-over";
    // machine à écrire
    if (S.typed < S.typeTarget.length) {
      S.typed = Math.min(S.typeTarget.length, S.typed + 2 + Math.floor(S.typeTarget.length / 900));
      $(".th-text").textContent = S.typeTarget.slice(0, S.typed);
      $(".th-text").scrollTop = $(".th-text").scrollHeight;
    }
    requestAnimationFrame(frame);
  }

  function setStages() {
    root.querySelectorAll(".th-stage").forEach(el => {
      const s = el.dataset.s, cur = s === "Données" ? (!S.active || S.active === "Données") && !S.done.has("Données") : S.active === s;
      el.classList.toggle("on", cur);
      el.classList.toggle("done", S.done.has(s));
    });
  }
  function show() {
    if (S.hideTimer) clearTimeout(S.hideTimer);
    pill.hidden = true; root.classList.add("open");
    if (!S.open) { S.open = true; S.t0 = performance.now(); layout(); requestAnimationFrame(frame); }
  }
  function minimize() {
    root.classList.remove("open"); S.open = false;
    if (S.symbol) { pill.hidden = false; pill.innerHTML = `<i></i> Réflexion ${S.symbol}${S.verdict ? " · " + S.verdict : " en cours…"}`; }
  }
  function type(agent, text) {
    const a = AG[agent];
    $(".th-who").textContent = agent; $(".th-who").style.color = a ? rgba(a.c, 1) : "#9aa7c0";
    S.typeTarget = String(text || "").replace(/\*\*/g, "").trim(); S.typed = 0;
  }

  window.THEATRE = {
    open(symbol, name, reason) {
      S.proofs = {};
      root.querySelectorAll(".th-stage").forEach(button => { button.disabled = true; });
      Object.assign(S, { active: "Données", done: new Set(), sourcesLit: new Set(), verdict: null, shock: [], symbol });
      $(".th-title").textContent = `${symbol} · ${name || ""}`; $(".th-reason").textContent = reason || "";
      $(".th-verdict").classList.remove("show"); $(".th-reasons").innerHTML = "";
      type("Données", "Lecture des cours BVC, de la volatilité prévue, des actualités marocaines et des communiqués officiels…");
      setStages(); show();
    },
    step(agent, status, text) {
      if (!S.symbol) return;
      const stage = AG[agent] ? agent : "Données";
      const proof = agent + " · " + status + "\n" + (text || "Aucun élément disponible.");
      S.proofs[stage] = stage === "Données" && S.proofs[stage] ? S.proofs[stage] + "\n\n" + proof : proof;
      root.querySelector('.th-stage[data-s="' + stage + '"]').disabled = false;
      if (["Python", "Actualités", "Fondamentaux", "Superviseur"].includes(agent)) {
        S.sourcesLit.add(agent); if (agent === "Python") S.sourcesLit.add("MASI");
        S.active = "Neon"; S.done.add("Données");
      } else if (AG[agent]) {
        S.done.add(agent); S.active = NEXT[agent] || null;
        type(agent, text);
      }
      setStages();
    },
    verdict(final, reasons) {
      S.verdict = final; S.active = null; setStages();
      const c = final === "GO" ? [45, 226, 160] : final === "GO SMALLER" ? [255, 181, 71] : [255, 92, 122];
      for (let k = 0; k < 4; k++) S.shock.push({ r: R * 0.2 - k * 40 * DPR, max: Math.max(W, H), v: (9 + k * 3) * DPR, w: 3 - k * 0.5, c });
      const v = $(".th-v"); v.textContent = final; v.style.color = rgba(c, 1); v.style.textShadow = `0 0 40px ${rgba(c, 0.8)}`;
      $(".th-reasons").innerHTML = (reasons || []).slice(0, 4).map((r, i) => `<li style="animation-delay:${0.4 + i * 0.25}s">${String(r).replace(/[<>&]/g, "")}</li>`).join("");
      $(".th-verdict").classList.add("show");
      if (S.open) { S.hideTimer = setTimeout(minimize, 14000); } else { pill.hidden = false; pill.innerHTML = `<i></i> Réflexion ${S.symbol} · ${final}`; }
    },
    close: minimize,
    get isOpen() { return S.open; },
  };
  root.querySelectorAll(".th-stage").forEach(button => {
    button.onclick = () => {
      clearTimeout(S.hideTimer);
      const stage = button.dataset.s;
      if (S.proofs?.[stage]) type(stage, S.proofs[stage]);
    };
  });
  $(".th-close").onclick = minimize;
  pill.onclick = show;
  addEventListener("keydown", e => { if (e.key === "Escape" && S.open) minimize(); });
  addEventListener("resize", () => S.open && layout());
})();
