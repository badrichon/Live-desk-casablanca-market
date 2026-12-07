// Atlas Desk · Live — interface en direct. Données : /api/state (toutes les 4 s) et /api/stream (événements en direct).
const $ = (s, r = document) => r.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmt = (v, d = 2) => v == null || Number.isNaN(v) ? "—" : Number(v).toLocaleString("fr-FR", { minimumFractionDigits: d, maximumFractionDigits: d });
const pct = v => v == null || Number.isNaN(v) ? "—" : (v >= 0 ? "+" : "") + fmt(v * 100, 2) + " %";
const api = (u, o = {}) => fetch(u, { headers: { "Content-Type": "application/json", "X-Live-Desk": "1" }, ...o }).then(r => r.json());
const post = (u, body = {}) => api(u, { method: "POST", body: JSON.stringify(body) });

const AGENTS = {
  Neon: { color: "#e05cff", rgb: "224,92,255", role: "thèse" },
  Hydrogen: { color: "#33d1ff", rgb: "51,209,255", role: "backtest" },
  Argon: { color: "#ffb547", rgb: "255,181,71", role: "débat" },
  Carbon: { color: "#f4f06a", rgb: "244,240,106", role: "décision" },
};
const NEXT = { Python: "Neon", "Actualités": "Neon", Superviseur: "Neon", Fondamentaux: "Neon", Neon: "Hydrogen", Hydrogen: "Argon", Argon: "Carbon" };
const S = { state: null, symbol: "MUT", newsFilter: "", thinking: null, analysing: null, fresh: new Set(), lastId: 0 };

/* ------------------------------------------------------------------ navigation */
function route() {
  const page = (location.hash || "#salle").slice(1);
  document.querySelectorAll(".page").forEach(p => p.classList.toggle("on", p.id === page));
  document.querySelectorAll("nav a").forEach(a => a.classList.toggle("on", a.dataset.page === page));
  if (page === "actualites") loadNews();
  if (page === "radar") loadRadar();
  if (page === "atelier") loadChallenge();
  if (page === "preuve") loadProof();
  if (page === "salle") { loadDecision(S.symbol); setTimeout(drawChart, 50); }
}
addEventListener("hashchange", route);

/* ------------------------------------------------------------------ notifications */
function toast(msg, kind = "info") {
  const t = document.createElement("div");
  t.className = `toast ${kind}`; t.innerHTML = msg; $("#toasts").appendChild(t);
  setTimeout(() => t.remove(), 6500);
}

/* ------------------------------------------------------------------ organisme des agents */
const ORG = { blobs: {}, t0: performance.now() };
function buildOrganism() {
  const box = $("#organism"); const w = box.clientWidth || 300, h = box.clientHeight || 230;
  const cx = w / 2, cy = h / 2 - 8, R = Math.min(w, h) * 0.32;
  const names = Object.keys(AGENTS);
  let svg = `<svg viewBox="0 0 ${w} ${h}"><defs>`;
  for (const n of names) svg += `<radialGradient id="g-${n}"><stop offset="0" stop-color="#fff" stop-opacity=".95"/><stop offset=".35" stop-color="${AGENTS[n].color}" stop-opacity=".9"/><stop offset="1" stop-color="${AGENTS[n].color}" stop-opacity="0"/></radialGradient>`;
  svg += `<radialGradient id="g-core"><stop offset="0" stop-color="#fff"/><stop offset=".3" stop-color="#2de2c5"/><stop offset="1" stop-color="#9b7bff" stop-opacity="0"/></radialGradient></defs>`;
  names.forEach((n, i) => {
    const a = -Math.PI / 2 + i * Math.PI / 2, x = cx + Math.cos(a) * R, y = cy + Math.sin(a) * R;
    ORG.blobs[n] = { x, y, cx, cy, i };
    svg += `<path id="tendril-${n}" fill="none" stroke="${AGENTS[n].color}" stroke-opacity=".25" stroke-width="1.5"/>`;
    svg += `<path id="blob-${n}" fill="url(#g-${n})"/>`;
  });
  svg += `<path id="core" fill="url(#g-core)"/></svg>`;
  box.innerHTML = svg + names.map(n => {
    const b = ORG.blobs[n];
    const lx = b.x, ly = b.y + 22;   // étiquette sous chaque forme (les formes sont assez espacées)
    return `<div class="agent-label" id="lab-${n}" style="left:${lx}px;top:${ly}px;color:${AGENTS[n].color}"><b>${n}</b>${AGENTS[n].role}</div>`;
  }).join("");
}
function blobPath(x, y, r, t, seed, amp) {
  let d = "";
  for (let k = 0; k <= 48; k++) {
    const a = (k / 48) * Math.PI * 2;
    const rr = r * (1 + amp * (Math.sin(a * 3 + t * 1.7 + seed) * 0.5 + Math.sin(a * 5 - t * 1.1 + seed * 2) * 0.3 + Math.sin(a * 2 + t * 0.6) * 0.2));
    d += (k ? "L" : "M") + (x + Math.cos(a) * rr).toFixed(1) + " " + (y + Math.sin(a) * rr).toFixed(1);
  }
  return d + "Z";
}
function animateOrganism(now) {
  const t = (now - ORG.t0) / 1000;
  for (const [n, b] of Object.entries(ORG.blobs)) {
    const active = S.thinking === n;
    const r = active ? 30 + Math.sin(t * 6) * 3 : 19;
    const el = document.getElementById("blob-" + n);
    if (!el) continue;
    el.setAttribute("d", blobPath(b.x, b.y, r, t * (active ? 2.2 : 0.8), b.i * 1.7, active ? 0.22 : 0.12));
    el.style.opacity = S.analysing ? (active ? 1 : 0.45) : 0.75;
    const mx = (b.x + b.cx) / 2 + Math.sin(t * 1.3 + b.i) * 18, my = (b.y + b.cy) / 2 + Math.cos(t * 1.1 + b.i) * 18;
    const td = document.getElementById("tendril-" + n);
    td.setAttribute("d", `M${b.x} ${b.y} Q${mx} ${my} ${b.cx} ${b.cy}`);
    td.setAttribute("stroke-opacity", active ? 0.85 : 0.18);
    td.setAttribute("stroke-width", active ? 2.6 : 1.2);
    document.getElementById("lab-" + n)?.classList.toggle("speaking", active);
  }
  const core = document.getElementById("core");
  if (core) { const b = Object.values(ORG.blobs)[0]; core.setAttribute("d", blobPath(b.cx, b.cy, S.analysing ? 24 : 17, t * 1.4, 9, S.analysing ? 0.25 : 0.12)); }
  requestAnimationFrame(animateOrganism);
}

/* ------------------------------------------------------------------ état général */
async function refresh() {
  try { S.state = await api("/api/state"); S.fetchedAt = Date.now(); } catch { return; }
  const st = S.state;
  $("#pill-auto").innerHTML = `Pilote <b class="${st.settings.autopilot ? "up" : "down"}">${st.settings.autopilot ? "actif" : "coupé"}</b>`;
  $("#pill-budget").innerHTML = `IA <b>${st.calls_today}</b>/${st.settings.max_calls_day} appels`;
  $("#pill-kill").hidden = !st.kill; $("#pill-kill").className = "pill kill";
  S.analysing = st.current?.symbol || null;
  if (!S.analysing) S.thinking = null;
  $("#org-line").textContent = S.analysing ? `analyse de ${S.analysing} · ${st.current.reason}` : (st.queue.length ? `file : ${st.queue.join(", ")}` : "en veille · à l'écoute des actualités");
  window.FIELD && (window.FIELD.energy = S.analysing ? 0.85 : st.pending.length ? 0.5 : 0.15);
  renderTape(st.market); renderCards(st.market); renderPending(st.pending); renderPortfolio(st.portfolio); renderControl(st);
  renderHud();
}

function spark(arr, up) {
  if (!arr?.length) return "";
  const mn = Math.min(...arr), mx = Math.max(...arr), w = 70, h = 20;
  const pts = arr.map((v, i) => `${(i / (arr.length - 1)) * w},${h - ((v - mn) / (mx - mn || 1)) * h}`).join(" ");
  return `<svg viewBox="0 0 ${w} ${h}"><polyline fill="none" stroke="${up ? "#2de2a0" : "#ff5c7a"}" stroke-width="1.4" points="${pts}"/></svg>`;
}
function renderTape(market) {
  const one = market.filter(m => m.last).map(m => `<div class="tk" data-s="${m.symbol}"><span class="s">${m.symbol}</span><span class="n">${esc(m.name)}</span>
    <span>${fmt(m.last)}</span><span class="${m.chg_1d >= 0 ? "up" : "down"}">${pct(m.chg_1d)}</span>${spark(m.spark, m.chg_20d >= 0)}</div>`).join("");
  const tape = $("#tape");
  if (tape.dataset.v !== one) { tape.dataset.v = one; tape.innerHTML = one + one; }
  tape.querySelectorAll(".tk").forEach(el => el.onclick = () => selectSymbol(el.dataset.s));
}
function verdictTag(v) {
  if (!v?.final) return `<span class="tag">pas d'analyse</span>`;
  const c = v.final === "GO" ? "go" : v.final === "GO SMALLER" ? "small" : "nogo";
  return `<span class="tag ${c}">${v.final}</span>`;
}
function renderCards(market) {
  $("#cards").innerHTML = market.map(m => m.error ? `<div class="card"><div class="s">${m.symbol}</div><div class="f">${esc(m.error)}</div></div>` :
    `<div class="card ${m.symbol === S.symbol ? "on" : ""} ${m.symbol === S.analysing ? "busy" : ""}" data-s="${m.symbol}">
      <div class="s">${m.symbol}</div><div class="p">${fmt(m.last)} <span class="${m.chg_1d >= 0 ? "up" : "down"}" style="font-size:12px">${pct(m.chg_1d)}</span></div>
      <div class="f">${verdictTag(m.verdict)}<span class="tag ${m.confirms ? "ok" : "warn"}">${m.confirms ? "marché confirme" : "pas de confirmation"}</span>
      <span class="tag ${m.liquidity_ok ? "ok" : "warn"}">${m.liquidity_ok ? "liquide" : "peu liquide"}</span></div></div>`).join("");
  $("#cards").querySelectorAll(".card[data-s]").forEach(el => el.onclick = () => selectSymbol(el.dataset.s));
  $("#chips").innerHTML = market.map(m => `<span class="chip ${m.symbol === S.symbol ? "on" : ""}" data-s="${m.symbol}">${m.symbol}</span>`).join(" ");
  $("#chips").querySelectorAll(".chip").forEach(el => el.onclick = () => selectSymbol(el.dataset.s));
  $("#news-chips").innerHTML = `<span class="chip ${!S.newsFilter ? "on" : ""}" data-s="">Toutes</span> ` +
    market.map(m => `<span class="chip ${m.symbol === S.newsFilter ? "on" : ""}" data-s="${m.symbol}">${m.symbol}</span>`).join(" ");
  $("#news-chips").querySelectorAll(".chip").forEach(el => el.onclick = () => { S.newsFilter = el.dataset.s; if (el.dataset.s) S.symbol = el.dataset.s; loadNews(); renderCards(S.state.market); });
}
function renderHud() {
  const m = S.state?.market.find(x => x.symbol === S.symbol); if (!m || !m.last) return;
  const v = m.verdict?.final || "—", col = v === "GO" ? "var(--up)" : v === "GO SMALLER" ? "var(--amber)" : v === "NO-GO" ? "var(--down)" : "var(--dim)";
  $("#hud").innerHTML = `<div>CARBON <span class="v" style="color:${col}">${v}</span></div>
    <div>Risque autorisé ${fmt(m.risk_pct)} % · vol. ${fmt(m.vol * 100, 1)} % (${esc(m.vol_model.split(" (")[0])})</div>
    <div>Liquidité ${fmt(m.adv_mad, 0)} MAD/séance · ${m.confirms ? "le marché confirme" : "le marché ne confirme pas"}</div>
    <div style="color:var(--faint)">${esc(m.verdict?.generated || "aucune analyse")} · séance du ${m.date}</div>
    <div style="color:var(--faint);font-size:10.5px">${esc(S.source || "")}</div>`;
}

/* ------------------------------------------------------------------ graphique */
async function drawChart() {
  if (!$("#salle").classList.contains("on")) return;
  let d; try { d = await api(`/api/bars/${S.symbol}?n=260`); } catch { return; }
  if (!d.bars) return;
  const b = d.bars, x = b.map(r => r[0]), cl = b.map(r => r[4]);
  const mm = n => cl.map((_, i) => i + 1 >= n ? cl.slice(i - n + 1, i + 1).reduce((a, c) => a + c, 0) / n : null);
  const traces = [
    { type: "candlestick", x, open: b.map(r => r[1]), high: b.map(r => r[2]), low: b.map(r => r[3]), close: cl, name: S.symbol,
      increasing: { line: { color: "#2de2a0" }, fillcolor: "#2de2a0" }, decreasing: { line: { color: "#ff5c7a" }, fillcolor: "#ff5c7a" } },
    { type: "scatter", x, y: mm(20), name: "MM20", line: { color: "#33d1ff", width: 1.3 } },
    { type: "scatter", x, y: mm(50), name: "MM50", line: { color: "#9b7bff", width: 1.3 } },
    { type: "bar", x, y: b.map(r => r[5]), yaxis: "y2", marker: { color: b.map(r => r[4] >= r[1] ? "rgba(45,226,160,.35)" : "rgba(255,92,122,.35)") }, showlegend: false },
  ];
  for (const [kind, color, sym] of [["achat", "#2de2a0", "triangle-up"], ["vente", "#ff5c7a", "triangle-down"]]) {
    const pts = d.trades.filter(t => t.action.startsWith(kind) && t.date >= x[0]);
    if (pts.length) traces.push({ type: "scatter", mode: "markers", x: pts.map(t => t.date), y: pts.map(t => t.price), name: `${kind} simulé`,
      marker: { symbol: sym, size: 14, color, line: { color: "#fff", width: 1 } } });
  }
  const shapes = [], ann = [];
  if (d.order) for (const [lvl, lab, c] of [[d.order.entry, "entrée", "#dfe7f5"], [d.order.stop, "stop", "#ff5c7a"], [d.order.target_1, "obj. 1", "#2de2a0"], [d.order.target_2, "obj. 2", "#2de2a0"]]) {
    shapes.push({ type: "line", xref: "paper", x0: 0, x1: 1, y0: lvl, y1: lvl, line: { color: c, width: 1, dash: "dot" } });
    ann.push({ xref: "paper", x: 1, y: lvl, text: `${lab} ${fmt(lvl)}`, showarrow: false, font: { color: c, size: 10 }, xanchor: "right", yanchor: "bottom" });
  }
  Plotly.react("chart", traces, {
    paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "rgba(0,0,0,0)", font: { color: "#9aa7c0", family: "Segoe UI" }, margin: { l: 10, r: 56, t: 10, b: 24 },
    xaxis: { rangeslider: { visible: false }, gridcolor: "rgba(120,160,255,.07)", rangebreaks: [{ bounds: ["sat", "mon"] }] },
    yaxis: { side: "right", gridcolor: "rgba(120,160,255,.07)", domain: [0.22, 1], title: { text: "MAD", font: { size: 10 } } },
    yaxis2: { domain: [0, 0.18], showgrid: false, side: "right" }, legend: { orientation: "h", x: 0.4, y: 1.06, font: { size: 11 } },
    shapes, annotations: ann, hovermode: "x unified",
  }, { displayModeBar: false, responsive: true });
  S.source = d.source; renderHud();
}
function selectSymbol(s) {
  S.symbol = s; loadDecision(s); $("#notes-sym").textContent = s;
  renderCards(S.state?.market || []); renderHud(); drawChart(); loadNotes();
}

/* ------------------------------------------------------------------ ordres / portefeuille */
function renderPending(list) {
  const box = $("#pending");
  if (!list.length) { box.innerHTML = `<div class="empty">Aucun achat en attente. Les agents décident seuls ; vous gardez le dernier mot pendant le délai de veto.</div>`; return; }
  box.innerHTML = list.map(p => {
    const tot = Math.max(1, S.state.settings.veto_seconds), frac = p.seconds_left / tot, C = 2 * Math.PI * 24;
    const o = p.order;
    return `<div class="order"><svg class="ring" viewBox="0 0 58 58"><circle cx="29" cy="29" r="24" stroke="rgba(255,255,255,.08)"/>
      <circle cx="29" cy="29" r="24" stroke="#ffb547" stroke-dasharray="${C}" stroke-dashoffset="${C * (1 - frac)}" transform="rotate(-90 29 29)" stroke-linecap="round"/>
      <text x="29" y="33" text-anchor="middle" fill="#ffb547" font-size="13" font-family="Consolas">${p.seconds_left}s</text></svg>
      <div><div class="ttl">ACHAT ${Math.floor(o.qty)} ${o.symbol} <span class="tag small">${esc(p.verdict)}</span></div>
      <div class="sub">entrée ${fmt(o.entry)} · stop ${fmt(o.stop)} · obj. ${fmt(o.target_1)} / ${fmt(o.target_2)} MAD</div>
      <div class="acts"><button class="btn danger" data-veto="${p.id}">✕ Veto</button><button class="btn" data-ok="${p.id}">✓ Exécuter</button></div></div></div>`;
  }).join("");
  box.querySelectorAll("[data-veto]").forEach(b => b.onclick = async () => toast((await post(`/api/orders/${b.dataset.veto}/veto`)).message, "bad"));
  box.querySelectorAll("[data-ok]").forEach(b => b.onclick = async () => toast((await post(`/api/orders/${b.dataset.ok}/approve`)).message, "good"));
}
function renderPortfolio(pf) {
  const perfClass = pf.perf_pct >= 0 ? "up" : "down";
  $("#perf").innerHTML = `<span class="${perfClass}">${pf.perf_pct >= 0 ? "+" : ""}${fmt(pf.perf_pct)} %</span>`;
  const unreal = pf.positions.reduce((a, p) => a + p.pnl, 0);
  $("#kpis").innerHTML = [["Valeur", fmt(pf.equity) + " MAD"], ["Liquidités", fmt(pf.cash) + " MAD"], ["Capital initial", fmt(pf.initial, 0) + " MAD"],
    ["P&L latent", `<span class="${unreal >= 0 ? "up" : "down"}">${fmt(unreal)} MAD</span>`]].map(([l, v]) => `<div class="kpi"><div class="l">${l}</div><div class="v">${v}</div></div>`).join("");
  const pos = pf.positions.map(p => `<div class="pos"><div><b>${p.symbol}</b> · ${p.qty} actions<div class="m">entrée ${fmt(p.entry)} · dernier ${fmt(p.last)} · stop ${fmt(p.stop)}</div></div>
    <div style="text-align:right"><div class="${p.pnl >= 0 ? "up" : "down"}">${fmt(p.pnl)} MAD</div><button class="btn ghost" data-close="${p.symbol}">Vendre</button></div></div>`).join("");
  const hist = pf.history.slice(-6).reverse().map(h => `<div class="pos"><div class="m">${h.date} · ${esc(h.action)} ${h.qty} ${h.symbol} à ${fmt(h.price)}</div>${h.pnl != null ? `<div class="${h.pnl >= 0 ? "up" : "down"}">${fmt(h.pnl)}</div>` : ""}</div>`).join("");
  const lim = (pf.orders || []).map(o => `<div class="pos"><div><b>${o.symbol}</b> · ordre limite<div class="m">${o.remaining}/${o.qty} titres à ${fmt(o.limit)} max · ${o.sessions_left} séance(s)</div></div>
    <button class="btn ghost" data-cancel="${o.symbol}">Annuler</button></div>`).join("");
  $("#positions").innerHTML = (lim ? `<h3 style="margin:0 0 4px">Ordres limites ouverts</h3>${lim}` : "") + (pos || `<div class="empty">Aucune position ouverte.</div>`) + (hist ? `<h3 style="margin:14px 0 4px">Derniers mouvements</h3>${hist}` : "");
  $("#positions").querySelectorAll("[data-cancel]").forEach(b => b.onclick = async () => toast((await post(`/api/limit/${b.dataset.cancel}/cancel`)).message, "info"));
  $("#positions").querySelectorAll("[data-close]").forEach(b => b.onclick = async () => {
    if (!confirm(`Vendre toute la position fictive ${b.dataset.close} au dernier cours ?`)) return;
    toast((await post(`/api/positions/${b.dataset.close}/close`)).message, "info");
  });
}

/* ------------------------------------------------------------------ journal / pensées en direct */
const LABEL = { news: "ACTU", agent: "AGENT", verdict: "VERDICT", order_pending: "ORDRE", order_filled: "EXÉCUTÉ", order_vetoed: "VETO",
  order_refused: "REFUS", order_placed: "ORDRE LIMITE", error: "ERREUR", system: "SYSTÈME", queued: "FILE", analysis_start: "ANALYSE", human: "HUMAIN", kill: "ARRÊT",
  budget: "BUDGET", settings: "RÉGLAGES", position_event: "POSITION" };
function eventText(e) {
  switch (e.kind) {
    case "news": return `${e.item.symbol} · ${e.item.source} · ${e.item.titre}`;
    case "agent": return `${e.symbol} · ${e.agent} · ${e.status}`;
    case "verdict": return `${e.symbol} → ${e.final} (${e.calls} appels IA)`;
    case "order_pending": return `ACHAT ${Math.floor(e.order.qty)} ${e.order.symbol} à ${fmt(e.order.entry)} · veto possible ${e.veto_seconds}s`;
    case "order_filled": case "order_refused": case "order_placed": return e.message;
    case "order_vetoed": return `${e.symbol} annulé · ${e.reason}`;
    case "queued": return `${e.symbol} · ${e.reason}`;
    case "analysis_start": return `${e.symbol} · ${e.reason}`;
    case "kill": return e.on ? "arrêt d'urgence ACTIVÉ" : "arrêt d'urgence levé";
    case "settings": return "réglages mis à jour";
    default: return e.message || "";
  }
}
function logEvent(e) {
  const line = `<div class="e"><span class="k">${e.t.slice(11, 19)} ${LABEL[e.kind] || e.kind}</span>${esc(eventText(e))}</div>`;
  for (const id of ["#log", "#log2"]) { const el = $(id); el.insertAdjacentHTML("afterbegin", line); while (el.children.length > 200) el.lastChild.remove(); }
}
function addThought(e) {
  const a = AGENTS[e.agent], color = a?.color || "#7c8aa5";
  const el = document.createElement("div"); el.className = "t"; el.style.borderLeftColor = color;
  el.innerHTML = `<div class="who" style="color:${color}">${esc(e.agent)} · ${esc(e.symbol || "")}</div><div class="txt">${esc(e.text)}</div><div class="meta">${e.t.slice(11, 19)} · ${esc(e.status)}</div>`;
  const box = $("#thoughts"); box.prepend(el); while (box.children.length > 40) box.lastChild.remove();
}
function onEvent(e, live) {
  S.lastId = Math.max(S.lastId, e.id);
  logEvent(e);
  if (e.kind === "agent") {
    addThought(e);
    if (live) window.THEATRE?.step(e.agent, e.status, e.text);
    if (live) { S.thinking = NEXT[e.agent] || null; const a = AGENTS[e.agent]; a && window.FIELD?.pulse(a.rgb); }
  }
  if (!live) return;
  if (e.kind === "analysis_start") { S.thinking = "Neon"; S.analysing = e.symbol; window.THEATRE?.open(e.symbol, nameOf(e.symbol), e.reason); }
  if (e.kind === "verdict") { S.thinking = null; window.THEATRE?.verdict(e.final, [...(e.reasons || []), ...(e.laws || []).slice(0, 2)]);
    if (!window.THEATRE?.isOpen) toast(`<b>${e.symbol}</b> · Desk : <b>${e.final}</b>`, e.final === "NO-GO" ? "info" : "good");
    if (e.symbol === S.symbol) { drawChart(); loadDecision(e.symbol); } if (["GO", "GO SMALLER"].includes(e.final)) notify(`Verdict ${e.final} sur ${e.symbol}`, (e.reasons || []).join(" · ")); }
  if (e.kind === "order_pending") { window.FIELD?.pulse("255,181,71"); toast(`Ordre simulé en attente : <b>achat ${Math.floor(e.order.qty)} ${e.order.symbol}</b>. Veto possible ${e.veto_seconds} s.`, "info");
    notify(`Achat simulé en attente : ${e.order.symbol}`, `${Math.floor(e.order.qty)} titres à ${fmt(e.order.entry)} MAD · veto possible ${e.veto_seconds} s`); }
  if (e.kind === "order_placed") { toast(esc(e.message), "info"); notify("Ordre limite placé (simulation)", e.message); }
  if (e.kind === "order_filled") { window.FIELD?.pulse("45,226,160"); toast(esc(e.message), "good"); drawChart(); notify("Ordre simulé exécuté", e.message); }
  if (e.kind === "order_vetoed") toast(`${e.symbol} : ordre annulé (${esc(e.reason)})`, "bad");
  if (e.kind === "news") { S.fresh.add(e.item.url); window.FIELD?.pulse("155,123,255", innerWidth * 0.2, 120); if (location.hash === "#actualites") loadNews(); }
  if (e.kind === "error") toast(esc(e.message), "bad");
  if (["order_pending", "order_filled", "order_placed", "order_vetoed", "verdict", "kill", "settings", "queued", "analysis_start"].includes(e.kind)) refresh();
}
function connect() {
  const es = new EventSource(`/api/stream?since=${S.lastId}`);
  es.onopen = () => $("#conn").classList.add("live");
  es.onmessage = m => onEvent(JSON.parse(m.data), true);
  es.onerror = () => { $("#conn").classList.remove("live"); es.close(); setTimeout(connect, 3000); };
}

/* ------------------------------------------------------------------ actualités */
async function loadNews() {
  const items = await api(`/api/news?limit=150${S.newsFilter ? "&symbol=" + S.newsFilter : ""}`);
  $("#wall").innerHTML = items.length ? items.map(n => {
    const h = n.human || {}, cls = [S.fresh.has(n.url) ? "fresh" : "", h.tag || ""].join(" ");
    return `<article class="news ${cls}" data-url="${esc(n.url)}">
      <div class="h"><span>${esc(n.date || "")} · ${esc(n.source)}</span><span class="tag">${n.symbol}</span></div>
      <div class="ttl"><a href="${esc(n.url)}" target="_blank" rel="noopener">${esc(n.titre)}</a></div>
      <div class="acts"><button class="chip ${h.tag === "important" ? "on" : ""}" data-tag="important">★ important</button>
        <button class="chip ${h.tag === "bruit" ? "on" : ""}" data-tag="bruit">✕ bruit</button>
        <button class="chip" data-note>✎ note</button></div>
      ${h.note ? `<div class="hn">« ${esc(h.note)} »</div>` : ""}</article>`;
  }).join("") : `<div class="empty">Aucune actualité encore. Le moteur relit les flux toutes les ${S.state?.settings.news_minutes ?? 15} minutes.</div>`;
  const byUrl = Object.fromEntries(items.map(n => [n.url, n]));
  $("#wall").querySelectorAll(".news").forEach(card => {
    const n = byUrl[card.dataset.url];
    card.querySelectorAll("[data-tag]").forEach(b => b.onclick = async () => {
      const tag = (n.human?.tag === b.dataset.tag) ? null : b.dataset.tag;
      await post("/api/news/tag", { url: n.url, tag, note: n.human?.note || "", symbol: n.symbol, title: n.titre });
      loadNews();
    });
    card.querySelector("[data-note]").onclick = () => {
      if (card.querySelector("textarea")) return;
      card.insertAdjacentHTML("beforeend", `<textarea rows="3" placeholder="Votre lecture de cet article…">${esc(n.human?.note || "")}</textarea><button class="btn" style="margin-top:6px">Enregistrer</button>`);
      card.querySelector("button.btn").onclick = async () => {
        await post("/api/news/tag", { url: n.url, tag: n.human?.tag || "important", note: card.querySelector("textarea").value, symbol: n.symbol, title: n.titre });
        toast("Note transmise aux agents", "good"); loadNews();
      };
    };
  });
  setTimeout(() => S.fresh.clear(), 20000);
}
async function loadNotes() {
  const d = await api(`/api/bars/${S.symbol}?n=2`).catch(() => ({ notes: [] }));
  $("#notes-sym").textContent = S.symbol;
  $("#notes").innerHTML = (d.notes || []).slice().reverse().map(n => `<div class="n"><div class="d">${esc(n.time.replace("T", " "))}</div>${esc(n.text)}</div>`).join("") ||
    `<div class="empty">Aucune note sur ${S.symbol}.</div>`;
}
async function sendNote(wake) {
  const text = $("#note-text").value.trim(); if (!text) return;
  const r = await post("/api/notes", { symbol: S.symbol, text }); if (!r.ok) return toast("Note refusée", "bad");
  $("#note-text").value = ""; loadNotes(); toast(`Note transmise aux agents sur ${S.symbol}`, "good");
  if (wake) toast((await post(`/api/analyze/${S.symbol}`)).message, "info");
}

/* ------------------------------------------------------------------ contrôle */
function renderControl(st) {
  $("#sw-auto").classList.toggle("on", st.settings.autopilot);
  $("#sw-kill").classList.toggle("on", st.kill);
  $("#sw-prices").classList.toggle("on", !!st.settings.auto_prices);
  $("#sw-notif").classList.toggle("on", notifOn());
  $("#notif-txt").textContent = (notifOn() ? "Actives sur cet ordinateur. " : "Alerte à chaque achat en attente de veto, exécution et verdict GO. ") +
    (st.notify_phone ? "Téléphone : configuré (ntfy / Telegram)." : "Téléphone : non configuré (GD_NTFY_TOPIC ou Telegram dans .env).");
  document.querySelectorAll("[data-k]").forEach(i => { if (document.activeElement !== i) i.value = st.settings[i.dataset.k]; });
  const used = st.calls_today, max = st.settings.max_calls_day;
  $("#budget-box").innerHTML = `<div class="kpi"><div class="l">Appels IA aujourd'hui</div><div class="v">${used} / ${max}</div></div>
    <div class="gauge"><i style="width:${Math.min(100, (used / Math.max(1, max)) * 100)}%"></i></div>
    <div class="chart-meta">≈ ${Math.floor(st.budget_left / 4)} analyses restantes · 4 appels par analyse · gemini-flash-latest</div>
    <div class="pos"><div>Analyse en cours</div><div>${st.current ? `<b>${st.current.symbol}</b> · ${esc(st.current.reason)}` : "—"}</div></div>
    <div class="pos"><div>File d'attente</div><div>${st.queue.join(", ") || "—"}</div></div>
    <div class="pos"><div>Analyse du soir</div><div>${st.last_full_run === st.server_time.slice(0, 10) ? "faite aujourd'hui" : "à " + st.settings.daily_at}</div></div>`;
  const stale = st.stale.length ? `<div class="warnbox">Cours à mettre à jour : <b>${st.stale.join(", ")}</b>. Les fichiers data/bvc/ datent de plus de 4 jours : la loi « données » bloque tout achat.
    Téléchargez l'historique sur casablanca-bourse.com (Market Data &gt; Cours &gt; Télécharger les données).</div>` : "";
  $("#data-box").innerHTML = stale + `<div class="warnbox" style="margin-top:10px">Temps réel : actualités, raisonnement des agents, ordres et portefeuille arrivent en direct.
    Les cours sont ceux de la <b>dernière séance</b> (pas de flux de cotation gratuit de la Bourse de Casablanca).</div>` +
    st.market.filter(m => m.last).map(m => `<div class="pos"><div><b>${m.symbol}</b></div><div class="m">séance du ${m.date}</div></div>`).join("");
}
$("#sw-prices").onclick = async () => { await post("/api/settings", { auto_prices: !S.state.settings.auto_prices }); refresh(); };
$("#sw-notif").onclick = async () => {
  if (notifOn()) { localStorage.setItem("notif", "0"); return refresh(); }
  if (!("Notification" in window)) return toast("Ce navigateur ne gère pas les notifications", "bad");
  const p = await Notification.requestPermission();
  localStorage.setItem("notif", p === "granted" ? "1" : "0");
  toast(p === "granted" ? "Notifications activées" : "Notifications refusées par le navigateur", p === "granted" ? "good" : "bad"); refresh();
};
$("#sw-auto").onclick = async () => { await post("/api/settings", { autopilot: !S.state.settings.autopilot }); refresh(); };
$("#sw-kill").onclick = async () => {
  const on = !S.state.kill;
  if (on && !confirm("Activer l'arrêt d'urgence ? Tous les ordres en attente seront annulés et aucun achat ne sera exécuté.")) return;
  await post("/api/kill", { on }); refresh();
};
$("#btn-save").onclick = async () => {
  const body = {}; document.querySelectorAll("[data-k]").forEach(i => body[i.dataset.k] = i.type === "number" ? Number(i.value) : i.value);
  await post("/api/settings", body); toast("Réglages enregistrés", "good"); refresh();
};
$("#btn-analyze").onclick = async () => toast((await post(`/api/analyze/${S.symbol}`)).message, "info");
$("#btn-news-refresh").onclick = async () => { await post("/api/news/refresh"); toast("Lecture des flux relancée", "info"); };
$("#btn-note").onclick = () => sendNote(false);
$("#btn-note-analyze").onclick = () => sendNote(true);

/* ------------------------------------------------------------------ notifications de l'ordinateur */
const notifOn = () => localStorage.getItem("notif") === "1" && "Notification" in window && Notification.permission === "granted";
function notify(title, body) { if (notifOn() && document.visibilityState !== "visible") new Notification(title, { body: String(body || "").slice(0, 240) }); }
const NAMES = {"AFM": "AFMA", "AFI": "Afric Industries", "GAZ": "Afriquia Gaz", "AGM": "AGMA", "AKT": "Akdital", "ADI": "Alliances", "ALM": "Aluminium du Maroc", "ARD": "Aradei Capital", "ATL": "AtlantaSanad", "ATW": "Attijariwafa Bank", "ATH": "Auto Hall", "NEJ": "Auto Nejma", "BAL": "Balima", "BOA": "Bank of Africa", "BCP": "BCP", "BCI": "BMCI", "CRS": "Cartier Saada", "CAP": "Cash Plus", "CDM": "CDM", "CFG": "CFG Bank", "CIH": "CIH", "CMA": "Ciments du Maroc", "CMG": "CMGP Group", "COL": "Colorado", "CSR": "Cosumar", "CTM": "CTM", "DRI": "Dari Couspate", "DLM": "Delattre Levivier Maroc", "DHO": "Delta Holding", "DIS": "Diac Salaf", "DYT": "Disty Technologies", "DWY": "Disway", "ADH": "Douja Prom Addoha", "NKL": "Ennakl", "EQD": "Eqdom", "FBR": "Fenie Brossette", "LHM": "Holcim Maroc", "HPS": "HPS", "IBC": "IB Maroc.com", "IMO": "Immorente Invest", "INV": "Involys", "IAM": "Maroc Telecom", "JET": "Jet Contractors", "NRJ": "Jet Energy", "LBV": "Label Vie", "LPH": "Laprophan", "LES": "Lesieur Cristal", "M2M": "M2M Group", "MOX": "Maghreb Oxygene", "MAB": "Maghrebail", "MNG": "Managem", "MLE": "Maroc Leasing", "MDP": "Med Paper", "MIC": "Microdata", "CMT": "Minière Touissit", "MUT": "Mutandis", "OUL": "Oulmès", "PRO": "Promopharm", "SRM": "Réalisations Mécaniques", "REB": "Rebab Company", "RDS": "Résidences Dar Saada", "RIS": "Risma", "S2M": "S.M Monétique", "SLF": "Salafin", "SAM": "Samir", "SAH": "Sanlam Maroc", "GTM": "SGTM", "SMI": "SMI", "SNP": "SNEP", "SBM": "Société des Boissons du Maroc", "MSA": "Marsa Maroc", "SID": "Sonasid", "SOT": "Sothema", "SNA": "Stokvis Nord Afrique", "STR": "Stroc Industrie", "T2S": "T2S Group Holding", "TQM": "Taqa Morocco", "TGC": "TGCC", "TMA": "TotalEnergies Marketing Maroc", "UMR": "Unimer", "VCN": "Vicenne", "WAA": "Wafa Assurance", "ZDJ": "Zellidja"};
const nameOf = s => S.state?.market.find(m => m.symbol === s)?.name || NAMES[s] || "";

/* ------------------------------------------------------------------ radar */
S.radarFilter = "all";
async function loadRadar() {
  const d = await api("/api/radar"); S.radar = d;
  $("#radar-meta").textContent = d.busy ? "radar en cours…" :
    `${d.scanned || 0} valeurs au crible sur ${d.universe || 83} · ${d.candidates?.length || 0} candidat(s) · ${d.generated || "jamais lancé"}`;
  const rows = (d.rows || []).filter(r => S.radarFilter === "all" ||
    (S.radarFilter === "go" ? ["GO", "GO SMALLER"].includes(r.rules_only) : r.liquidity_ok && r.confirms));
  $("#radar-grid").innerHTML = rows.map(r => `<div class="rcard ${["GO", "GO SMALLER"].includes(r.rules_only) ? "go" : ""}">
    <div class="top"><b>${r.symbol}${r.in_watchlist ? " ★" : ""}</b><span class="${r.chg_20d >= 0 ? "up" : "down"}">${pct(r.chg_20d)}</span></div>
    <div class="n">${esc(r.name)}</div>
    <div class="row"><span>Cours</span><span>${fmt(r.last)}</span></div>
    <div class="row"><span>vs MASI 60 j</span><span class="${r.excess_60d >= 0 ? "up" : "down"}">${pct(r.excess_60d)}</span></div>
    <div class="row"><span>MAD / séance</span><span>${fmt(r.adv_mad, 0)}</span></div>
    <div style="display:flex;gap:6px;flex-wrap:wrap;margin:8px 0">
      <span class="tag ${r.liquidity_ok ? "ok" : "warn"}">${r.liquidity_ok ? "liquide" : "peu liquide"}</span>
      <span class="tag ${r.confirms ? "ok" : "warn"}">${r.confirms ? "confirme" : "ne confirme pas"}</span>
      <span class="tag ${r.rules_only === "NO-GO" ? "nogo" : "go"}">règles : ${r.rules_only}</span>${r.stale ? '<span class="tag warn">cours anciens</span>' : ""}</div>
    <button class="btn violet" data-wake="${r.symbol}" style="width:100%">Réveiller les agents</button></div>`).join("") ||
    `<div class="empty">Aucune valeur. Lancez le radar, ou téléchargez des historiques (atlasdesk prices).</div>`;
  $("#radar-grid").querySelectorAll("[data-wake]").forEach(b => b.onclick = async () => toast((await post(`/api/analyze/${b.dataset.wake}`)).message, "info"));
  if (d.busy) setTimeout(loadRadar, 4000);
}
document.querySelectorAll("[data-rf]").forEach(c => c.onclick = () => {
  S.radarFilter = c.dataset.rf; document.querySelectorAll("[data-rf]").forEach(x => x.classList.toggle("on", x === c)); loadRadar();
});
$("#btn-radar").onclick = async () => { toast((await post("/api/radar/refresh")).message, "info"); setTimeout(loadRadar, 1500); };

/* ------------------------------------------------------------------ preuve */
async function loadProof(refresh = 0) {
  $("#proof-verdict").textContent = "Calcul…";
  const d = await api(`/api/proof?refresh=${refresh}`);
  $("#proof-meta").textContent = `rejeux au ${d.generated}`;
  $("#proof-verdict").innerHTML = d.verdict.map(esc).join("<br>");
  const P = v => v == null ? "—" : (v >= 0 ? "+" : "") + fmt(v * 100, 2) + " %";
  const paired = d.paired;
  $("#paired").textContent = paired?.cases ? paired.cases + " cas communs · " + Object.entries(paired.engines).map(([k,v]) => k + " : " + v.calls + " appels, " + v.divergences + " écarts d’achat · " + fmt(v.tokens, 0) + " tokens · " + fmt(v.seconds) + " s/cas · rendement net " + pct(v.portfolio?.net) + " · baisse maximale " + pct(v.portfolio?.drawdown)).join(" · ") : "Comparaison appariée en attente de rejeux communs aux trois moteurs.";
  if (d.shadow?.cases) $("#paired").textContent += " Filtre historique : " + (d.shadow.routes["comité"] || 0) +
    " comités sur " + d.shadow.cases + " cas, " + d.shadow.skipped_buys + " anciens achats écartés. Appels projetés : " +
    d.shadow.projected_calls + " contre " + d.shadow.reference_calls + " enregistrés.";
  if (d.forward_modes?.cases) $("#paired").textContent += " Suivi quotidien : " + d.forward_modes.paired + " comparaisons complètes, " +
    d.forward_modes.different + " écarts d’achat sur " + d.forward_modes.cases + " observations. " + Object.entries(d.forward_modes.routes || {}).map(([route,n]) => route + " : " + n).join(" · ");
  const E = d.engines;
  const card = e => `<div class="eng"><div class="l">${esc(e.label)}</div>
    <div class="big ${(e.go_excess ?? 0) >= 0 ? "up" : "down"}">${P(e.go_excess)}</div>
    <div class="chart-meta">surperformance moyenne contre le MASI après un GO (t ${e.go_excess_t == null ? "—" : fmt(e.go_excess_t)})</div>
    <div class="row"><span>Analyses</span><span>${e.analyses ?? 0}</span></div>
    <div class="row"><span>GO</span><span>${e.go ?? 0} (${P(e.go_rate).replace("+", "")})</span></div>
    <div class="row"><span>Rendement après GO</span><span>${P(e.go_fwd)}</span></div>
    <div class="row"><span>Rendement après NO-GO</span><span>${P(e.nogo_fwd)}</span></div>
    <div class="row"><span>Objectif 1 avant stop</span><span>${e.resolved ? P(e.hit_rate).replace("+", "") + " (" + e.resolved + ")" : "—"}</span></div></div>`;
  $("#proof-engines").innerHTML = card(E.agents) + card(E.baseline) + Object.values(d.agents_by_version || {}).map(card).join("") +
    `<div class="eng"><div class="l">Acheter le MASI</div><div class="big">${P(d.masi_fwd)}</div>
     <div class="chart-meta">rendement moyen du MASI sur 20 séances, toutes dates</div>
     <div class="row"><span>Référence</span><span>0 de surperformance</span></div></div>`;
  const lay = (extra = {}) => ({ paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "rgba(0,0,0,0)", font: { color: "#9aa7c0", size: 11 },
    margin: { l: 10, r: 10, t: 10, b: 36 }, ...extra });
  const blocks = [["Agents", E.agents.blocks, "rgba(155,123,255,.8)"], ["Règles seules", E.baseline.blocks, "rgba(45,226,197,.7)"]];
  Plotly.react("plot-blocks", blocks.map(([name, b, color]) => {
    const top = (b || []).slice(0, 8);
    return { type: "bar", orientation: "h", name, y: top.map(x => x.rule.replace(/^(règle|loi):/, "")), x: top.map(x => x.share * 100),
      marker: { color }, hovertemplate: "%{y} : %{x:.0f} % des analyses<extra>" + name + "</extra>" };
  }), lay({ barmode: "group", yaxis: { automargin: true }, legend: { orientation: "h", y: 1.12 },
    xaxis: { title: { text: "% des analyses bloquées ou réduites" }, gridcolor: "rgba(120,160,255,.07)" } }), { displayModeBar: false, responsive: true });
  const f = d.forward || {};
  $("#proof-forward").innerHTML = `Suivi réel dans le futur (journal.csv) : <b>${f.calls || 0}</b> GO ${f.since ? "depuis le " + f.since : ""} · résolus ${f.resolved || 0}` +
    (f.resolved ? ` · objectif 1 avant stop ${fmt(f.hit_rate * 100, 0)} % pour ${fmt(f.mean_p * 100, 0)} % annoncé · Brier ${fmt(f.brier, 3)}`
                : " · il faut 20 à 30 décisions résolues avant de conclure.");
  const cal = (c, name, color) => { const pts = (c || []).filter(x => x.n);
    return { type: "scatter", mode: "markers+lines", name, x: pts.map(x => x.predicted), y: pts.map(x => x.observed), text: pts.map(x => "n=" + x.n),
      marker: { size: pts.map(x => 8 + x.n * 2), color }, line: { color } }; };
  Plotly.react("plot-calib", [{ type: "scatter", mode: "lines", x: [0, 1], y: [0, 1], name: "calibration parfaite", line: { color: "#5d606b", dash: "dot" } },
    cal(E.agents.calibration, "Agents (rejeu)", "#9b7bff"), cal(E.baseline.calibration, "Règles seules (rejeu)", "#2de2c5"), cal(f.calibration, "Suivi réel", "#ffb547")],
    lay({ legend: { orientation: "h", y: 1.12 }, xaxis: { range: [0, 1], title: { text: "probabilité annoncée" }, gridcolor: "rgba(120,160,255,.07)" },
          yaxis: { range: [0, 1], title: { text: "réussite observée" }, gridcolor: "rgba(120,160,255,.07)" } }), { displayModeBar: false, responsive: true });
}
$("#btn-proof").onclick = () => loadProof(1);

/* ------------------------------------------------------------------ démarrage */
setInterval(() => { $("#clock").textContent = new Date().toLocaleTimeString("fr-FR"); }, 1000);
(async function init() {
  buildOrganism(); requestAnimationFrame(animateOrganism);
  new ResizeObserver(() => { const c = $("#chart"); if (c.data) Plotly.Plots.resize(c); }).observe($(".chartwrap"));
  addEventListener("resize", () => { buildOrganism(); });
  route();
  await refresh();
  if (!S.state?.market?.find(m => m.symbol === S.symbol && m.last)) S.symbol = S.state?.market?.find(m => m.last)?.symbol || "MUT";
  selectSymbol(S.symbol);
  (await api("/api/events?since=0")).slice(-80).forEach(e => onEvent(e, false));
  connect();
  if (S.state?.current) window.THEATRE?.open(S.state.current.symbol, nameOf(S.state.current.symbol), S.state.current.reason);
  setInterval(refresh, 4000);
  setInterval(() => { if (S.state?.pending.length) { const el = Math.floor((Date.now() - S.fetchedAt) / 1000); renderPending(S.state.pending.map(p => ({ ...p, seconds_left: Math.max(0, p.seconds_left - el) }))); } }, 1000);
})();

/* ------------------------------------------------------------------ revoir la dernière réflexion (sans appel à l'IA) */
async function replayLast() {
  const evs = await api("/api/events?since=0");
  let start = -1;
  for (let i = evs.length - 1; i >= 0; i--) if (evs[i].kind === "analysis_start" && evs[i].symbol === S.symbol && evs.slice(i).some(e => e.kind === "verdict" && e.symbol === evs[i].symbol)) { start = i; break; }
  if (start < 0) return toast("Aucune réflexion complète enregistrée pour l'instant", "info");
  const seq = [], sym = evs[start].symbol;
  for (const e of evs.slice(start)) { if (["analysis_start", "agent", "verdict"].includes(e.kind) && e.symbol === sym) seq.push(e); if (e.kind === "verdict" && e.symbol === sym) break; }
  window.THEATRE.open(sym, nameOf(sym), "rejeu de la réflexion du " + seq[0].t.replace("T", " ").slice(0, 16));
  let delay = 1400;
  for (const e of seq.slice(1)) {
    setTimeout(() => e.kind === "agent" ? window.THEATRE.step(e.agent, e.status, e.text) : window.THEATRE.verdict(e.final, [...(e.reasons || []), ...(e.laws || []).slice(0, 2)]), delay);
    delay += e.kind === "agent" && ["Neon", "Hydrogen", "Argon"].includes(e.agent) ? 5200 : 1200;
  }
}
document.getElementById("btn-replay").onclick = replayLast;
