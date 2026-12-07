// Le fil de l'idée : l'interaction signature d'Atlas Desk.
// Une idée d'achat traverse Neon (thèse), Hydrogen (test), Argon (contestation), Carbon (décision), puis les règles et
// les lois. La hauteur du fil est sa conviction : achat, achat réduit, attente. Une panne rompt le fil.
// Chaque étape est un bouton : on retrouve ce qu'a dit l'agent et la preuve qui l'appuie. Aucun appel à l'IA.
// API : FIL.render(étapes, {select}) · FIL.live(symbole) · FIL.step(agent, statut, texte) · FIL.replay() · FIL.busy
(() => {
  const COLORS = { donnees: "--donnees", tri: "--majorelle-ink", neon: "--neon", hydrogen: "--hydrogen", argon: "--argon",
                   carbon: "--carbon", regles: "--garde", lois: "--garde" };
  const LVL_COLOR = { 3: "--mint", 2: "--saffron", 1: "--terra", 0: "--panne" };
  const LEVEL_LABEL = { 3: "Achat", 2: "Achat réduit", 1: "Attente", 0: "Panne" };
  const SKELETON = [
    ["donnees", "Données", "Cours, MASI, actualités"], ["neon", "Neon", "Thèse"], ["hydrogen", "Hydrogen", "Test"],
    ["argon", "Argon", "Contestation"], ["carbon", "Carbon", "Décision"], ["regles", "Règles", "Risque 1-2 %, liquidité"],
    ["lois", "Lois", "Lois de trading"], ["verdict", "Verdict", "Décision finale"]];
  const css = v => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
  const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const calm = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
  const box = () => document.getElementById("fil"), detail = () => document.getElementById("fil-detail");

  const F = { stations: [], selected: null, live: null, replaying: false, timers: [], lengths: [] };

  function colorOf(s) {
    if (s.key === "verdict") return css(LVL_COLOR[s.level ?? 1] || "--garde");
    return css(COLORS[s.key] || "--garde");
  }
  // conviction portée par chaque étape (une étape qui ne décide pas garde le niveau précédent)
  function levels(st) {
    let cur = null, broke = false;
    return st.map(s => {
      if (broke) return { y: 0, carried: true, broken: true };          // après une rupture, le fil ne remonte plus
      if (s.status === "panne") { broke = true; return { y: 0, carried: false, broken: true }; }
      if (s.level != null) { cur = s.level; return { y: s.level, carried: false }; }
      return { y: cur, carried: true };
    });
  }

  function layout(st) {
    const el = box(), w = el.clientWidth || 600, vertical = w < 620;
    const n = st.length, pad = vertical ? 34 : 112;
    const H = vertical ? Math.max(380, n * 78) : 270;
    el.style.height = H + "px";
    const lv = levels(st);
    // niveaux : 3 en haut (achat), 1 en bas (attente), 0 tout en bas (rupture) · départ neutre au milieu
    const lvlPos = y => y == null ? 0.5 : ({ 3: 0.18, 2: 0.4, 1: 0.62, 0: 0.86 })[y];
    const pts = st.map((s, i) => {
      const t = n === 1 ? 0.5 : i / (n - 1), l = lvlPos(lv[i].y);
      return vertical ? { x: 24 + l * (w - 120), y: pad + t * (H - 2 * pad) } : { x: pad + t * (w - pad - 52), y: 20 + l * (H - 80) };
    });
    return { w, H, vertical, pts, lv, lvlPos };
  }

  function smooth(points, vertical) {
    if (!points.length) return "";
    let d = `M${points[0].x.toFixed(1)} ${points[0].y.toFixed(1)}`;
    for (let i = 1; i < points.length; i++) {
      const a = points[i - 1], b = points[i];
      if (vertical) { const my = (a.y + b.y) / 2; d += ` C${a.x.toFixed(1)} ${my.toFixed(1)} ${b.x.toFixed(1)} ${my.toFixed(1)} ${b.x.toFixed(1)} ${b.y.toFixed(1)}`; }
      else { const mx = (a.x + b.x) / 2; d += ` C${mx.toFixed(1)} ${a.y.toFixed(1)} ${mx.toFixed(1)} ${b.y.toFixed(1)} ${b.x.toFixed(1)} ${b.y.toFixed(1)}`; }
    }
    return d;
  }

  function draw(reveal = null) {
    const st = F.stations, el = box();
    if (!el || !st.length) { if (el) el.innerHTML = `<p class="empty">Aucune délibération enregistrée pour cette valeur.</p>`; return; }
    const L = layout(st);
    const firstBreak = st.findIndex(s => s.status === "panne");
    const lastLive = st.reduce((k, s, i) => (s.status !== "pending" && s.status !== "ignoré" && (firstBreak < 0 || i <= firstBreak)) ? i : k, -1);
    const onThread = L.pts.slice(0, lastLive + 1);
    // dégradé : le fil prend la couleur de chaque agent qu'il traverse
    const stops = st.map((s, i) => `<stop offset="${(L.vertical ? (L.pts[i].y / L.H) : (L.pts[i].x / L.w)).toFixed(3)}" stop-color="${colorOf(s)}"/>`).join("");
    const lanes = L.vertical ? [3, 2, 1].map(y => {
      const xx = 24 + L.lvlPos(y) * (L.w - 120);
      return `<line class="lane" x1="${xx}" x2="${xx}" y1="22" y2="${L.H}"/>${y === 2 ? "" : `<text class="lane-l" x="${xx}" y="12" text-anchor="middle">${LEVEL_LABEL[y]}</text>`}`;
    }).join("") : [3, 2, 1].map(y => {
      const yy = 20 + L.lvlPos(y) * (L.H - 80);
      return `<line class="lane" x1="0" x2="${L.w}" y1="${yy}" y2="${yy}"/><text class="lane-l" x="0" y="${yy - 6}">${LEVEL_LABEL[y]}</text>`;
    }).join("");
    const ghost = smooth(L.pts.slice(Math.max(0, lastLive)), L.vertical);
    const broken = firstBreak >= 0 ? L.pts.slice(firstBreak).map(p => ({ x: p.x, y: L.vertical ? p.y : L.pts[firstBreak].y })) : [];
    el.innerHTML = `<svg viewBox="0 0 ${L.w} ${L.H}" aria-hidden="true">
      <defs><linearGradient id="fil-grad" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="${L.vertical ? 0 : L.w}" y2="${L.vertical ? L.H : 0}">${stops}</linearGradient></defs>
      ${lanes}<path class="ghost" d="${ghost}"/>
      ${broken.length > 1 ? `<path class="broken" d="${smooth(broken, L.vertical)}"/>` : ""}
      <path class="thread" d="${smooth(onThread, L.vertical)}"/></svg>` +
      st.map((s, i) => {
        const p = L.pts[i], c = colorOf(s);
        const flag = s.decisive ? `<span class="flag">${s.status === "panne" ? "rupture" : "argument décisif"}</span>` : "";
        const pos = L.vertical ? `left:${p.x}px;top:${p.y}px;width:auto;grid-auto-flow:column;align-items:center;justify-items:start;transform:translate(-11px,-50%)` : `left:${p.x}px;top:${p.y}px;transform:translate(-50%,-11px)`;
        const state = s.active ? "active" : s.status;
        const lvlTxt = L.lv[i].y != null ? `, niveau ${LEVEL_LABEL[L.lv[i].y]}` : "";
        return `<button type="button" class="node ${state}${s.decisive ? " decisive" : ""}${L.vertical ? "" : " h"}" data-i="${i}" style="--c:${c};${pos}"
          aria-pressed="${F.selected === i}" aria-label="${esc(s.who)}, ${esc(s.role)}${lvlTxt}. ${esc(s.stance || "")}${s.decisive ? " Argument décisif." : ""}">
          <span class="dot">${L.vertical ? "" : ""}</span>${flag}<span class="lbl">${esc(s.who)}<small>${esc(s.role)}</small></span></button>`;
      }).join("");
    if (L.vertical) el.querySelectorAll(".node .flag").forEach(f => { f.style.position = "static"; });
    el.querySelectorAll(".node").forEach(b => {
      b.onclick = () => select(+b.dataset.i, true);
      b.onkeydown = e => {
        const k = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
        const nodes = [...el.querySelectorAll(".node")];
        let j = null;
        if (k) j = (+b.dataset.i + k + nodes.length) % nodes.length;
        if (e.key === "Home") j = 0;
        if (e.key === "End") j = nodes.length - 1;
        if (j != null) { e.preventDefault(); select(j, true); nodes[j].focus(); }
      };
    });
    // révélation progressive (rejeu ou direct)
    const path = el.querySelector(".thread");
    if (path && reveal != null) {
      const prefix = k => { const p = document.createElementNS("http://www.w3.org/2000/svg", "path"); p.setAttribute("d", smooth(L.pts.slice(0, k + 1), L.vertical)); return p; };
      const total = path.getTotalLength();
      const tmp = prefix(Math.min(reveal, lastLive)); el.querySelector("svg").append(tmp);
      const upto = tmp.getTotalLength(); tmp.remove();
      const prev = F.revealed ?? 0;
      path.style.strokeDasharray = `${total}`;
      path.style.strokeDashoffset = `${total - prev}`;
      requestAnimationFrame(() => { path.classList.add("draw"); path.style.strokeDashoffset = `${total - upto}`; });
      F.revealed = upto;
      el.querySelectorAll(".node").forEach((n, i) => { if (i > reveal) n.classList.add("pending"); });
    }
  }

  function shiftText(i) {
    const lv = levels(F.stations);
    const before = lv.slice(0, i).reverse().find(x => x.y != null)?.y;
    const now = lv[i].y;
    if (F.stations[i].status === "panne") return `Le fil <b>se rompt</b> ici.`;
    if (before == null || now == null || lv[i].carried) return "";
    if (now === before) return `Le fil reste à <b>${LEVEL_LABEL[now]}</b>.`;
    return `Le fil passe de ${LEVEL_LABEL[before]} à <b>${LEVEL_LABEL[now]}</b>.`;
  }

  function select(i, user) {
    const s = F.stations[i]; if (!s) return;
    F.selected = i;
    box().querySelectorAll(".node").forEach((b, k) => b.setAttribute("aria-pressed", String(k === i)));
    const c = colorOf(s);
    const shifted = /passe de/.test(shiftText(i));
    const opened = (p, k) => (k === 0 && s.decisive) || (shifted && /Désaccords|Corrections/.test(p.label));
    const proofs = (s.proof || []).filter(p => p.text).map((p, k) => `<details class="proof"${opened(p, k) ? " open" : ""}><summary>${esc(p.label)}</summary><pre>${esc(p.text)}</pre></details>`).join("");
    detail().style.setProperty("--c", c);
    detail().innerHTML = `<div class="fd-head"><span class="fd-who">${esc(s.who)}</span><span class="fd-role">${esc(s.role)}${s.decisive ? " · argument décisif" : ""}</span>
      <span class="fd-shift">${shiftText(i)}</span></div>
      <p class="fd-stance">${esc(s.stance || "")}</p>${s.says ? `<blockquote class="fd-says">${esc(s.says)}</blockquote>` : ""}${proofs ||
      (s.status === "ignoré" ? "" : `<p class="h-note">Aucune preuve détaillée pour cette étape.</p>`)}`;
    if (user && F.replaying) stopReplay();
  }

  function stopReplay() { F.timers.forEach(clearTimeout); F.timers = []; F.replaying = false; F.revealed = null; draw(); if (F.selected != null) select(F.selected); }

  window.FIL = {
    render(stations, opts = {}) {
      if (F.live && !opts.force) return;          // une délibération en direct reste à l'écran
      F.live = null; F.timers.forEach(clearTimeout); F.timers = []; F.replaying = false; F.revealed = null;
      F.stations = (stations || []).map(s => ({ ...s }));
      const dec = F.stations.findIndex(s => s.decisive);
      F.selected = opts.select ?? (dec >= 0 ? dec : F.stations.length - 1);
      draw();
      if (F.stations.length) select(F.selected); else detail().innerHTML = "";
    },
    replay() {
      if (!F.stations.length || F.live) return false;
      F.timers.forEach(clearTimeout); F.timers = []; F.replaying = true; F.revealed = 0;
      const n = F.stations.length, dec = F.stations.findIndex(s => s.decisive);
      if (calm()) { F.replaying = false; draw(); select(dec >= 0 ? dec : n - 1); return true; }
      const pace = i => ["neon", "hydrogen", "argon", "carbon"].includes(F.stations[i].key) ? 2300 : 1300;
      let t = 0;
      for (let i = 0; i < n; i++) {
        F.timers.push(setTimeout(() => { draw(i); select(i); }, t));
        t += pace(i);
      }
      F.timers.push(setTimeout(() => { F.replaying = false; F.revealed = null; draw(); select(dec >= 0 ? dec : n - 1); }, t + 400));
      return true;
    },
    live(symbol) {
      F.timers.forEach(clearTimeout); F.timers = []; F.replaying = false; F.revealed = null;
      F.live = symbol;
      F.stations = SKELETON.map(([key, who, role]) => ({ key, who, role, status: "pending", level: null, stance: "En attente…", says: "", proof: [] }));
      F.stations[0].active = true; F.stations[0].stance = "Lecture des cours, du MASI, des actualités et des communiqués…";
      F.selected = 0; draw(0); select(0);
    },
    step(agent, status, text) {
      if (!F.live) return;
      const st = F.stations, at = k => st.find(s => s.key === k);
      const activate = k => { st.forEach(s => s.active = false); const s = at(k); if (s) { s.active = true; s.stance = "Au travail…"; } };
      const failed = /^échec|indisponible/i.test(status || "");
      const say = (k, stance, lvl) => {
        const s = at(k); if (!s) return;
        Object.assign(s, { status: failed ? "panne" : /sans synthèse/.test(status) ? "partiel" : "ok", stance, says: String(text || "").slice(0, 1200), active: false,
                           proof: [{ label: "Sortie en direct", text: String(text || "") }] });
        if (lvl !== undefined) s.level = failed ? 0 : lvl;
        const i = st.indexOf(s); F.selected = i; draw(i); select(i);
      };
      if (["Python", "Actualités", "Fondamentaux", "Superviseur"].includes(agent)) {
        const d = at("donnees"); d.status = "ok"; d.says = (d.says ? d.says + "\n" : "") + agent + " · " + String(text || "").slice(0, 300);
        d.stance = "Données lues."; d.active = false; activate("neon"); draw(1); select(0);
      } else if (agent === "Radar") {
        st.forEach(s => { s.active = false; if (["neon", "hydrogen", "argon", "carbon", "regles", "lois"].includes(s.key)) { s.status = "ignoré"; s.stance = "Non sollicité : aucun appel Gemini."; } });
        Object.assign(at("donnees"), { status: "ok", active: false });
        Object.assign(at("verdict"), { status: "ok", level: 1, stance: `Tri : ${status} · ${text || ""}` });
        draw(); select(st.length - 1);
      } else if (agent === "Neon") {
        let dir = null; try { dir = JSON.parse(String(text).slice(String(text).indexOf("{"), String(text).lastIndexOf("}") + 1)).direction; } catch { /* texte libre */ }
        say("neon", failed ? "N'a pas pu formuler de thèse." : dir === "long" ? "Propose une idée d'achat." : "Ne voit pas d'idée d'achat.", dir === "long" ? 3 : 1);
        activate("hydrogen"); draw(2);
      } else if (agent === "Hydrogen") { say("hydrogen", failed ? "Test impossible." : "A testé la thèse sur l'historique."); activate("argon"); draw(3); }
      else if (agent === "Argon") { say("argon", failed ? "Débat impossible." : "A opposé les arguments haussiers, baissiers et de risque."); activate("carbon"); draw(4); }
      else if (agent === "Carbon") {
        const m = /Verdict (GO SMALLER|GO|NO-GO|INDISPONIBLE)/.exec(text || ""), v = m ? m[1] : null;
        const lvl = { GO: 3, "GO SMALLER": 2, "NO-GO": 1, INDISPONIBLE: 0 }[v];
        say("carbon", v === "INDISPONIBLE" || failed ? "Aucun verdict valide." : `Verdict après règles et lois : ${v || "?"}.`, lvl);
        ["regles", "lois"].forEach(k => { at(k).stance = "Vérification…"; });
      }
    },
    end() { F.live = null; },
    get busy() { return !!F.live; },
    get liveSymbol() { return F.live; },
    redraw() { if (F.stations.length) { draw(); if (F.selected != null) select(F.selected); } },
  };
  let rz; addEventListener("resize", () => { clearTimeout(rz); rz = setTimeout(() => window.FIL.redraw(), 150); });
})();
