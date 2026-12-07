// Atlas Desk · interface en direct. Données : /api/state (toutes les 5 s), /api/stream (événements), /api/decision (dossiers).
// Simulation uniquement. Seuls « Réveiller les agents » et le pilote automatique peuvent appeler Gemini.
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmt = (v, d = 2) => v == null || Number.isNaN(+v) ? "—" : Number(v).toLocaleString("fr-FR", { minimumFractionDigits: d, maximumFractionDigits: d });
const pct = v => v == null || Number.isNaN(+v) ? "—" : (v >= 0 ? "+" : "") + fmt(v * 100, 2) + " %";
const api = (u, o = {}) => fetch(u, { headers: { "Content-Type": "application/json", "X-Live-Desk": "1" }, ...o }).then(r => { if (!r.ok) throw new Error(r.status); return r.json(); });
const post = (u, body = {}) => api(u, { method: "POST", body: JSON.stringify(body) });
const calm = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
const DAYS = d => Math.round((new Date(new Date().toDateString()) - new Date(d + "T00:00:00")) / 864e5);
const longDate = d => d ? new Date(d + "T12:00:00").toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long" }) : "—";
const shortDate = d => d ? new Date(d.slice(0, 10) + "T12:00:00").toLocaleDateString("fr-FR", { day: "numeric", month: "short" }) : "—";
const ago = n => n <= 0 ? "aujourd’hui" : n === 1 ? "hier" : `il y a ${n} jours`;
const MAX_AGE = 4;   // laws.mandate()["max_data_age_days"] : au-delà, la loi « données » bloque tout achat

const S = { state: null, symbol: localStorage.getItem("atlas.symbol") || "MUT", decisions: {}, newsFilter: "", fresh: new Set(), lastId: 0, page: "aujourdhui" };
window.S = S;

/* ------------------------------------------------------------------ navigation */
const PAGES = ["aujourdhui", "dossier", "marche", "defi", "preuve", "pilotage"];
const LEGACY = { salle: "aujourdhui", actualites: "marche", radar: "marche/radar", atelier: "defi", controle: "pilotage" };
function route() {
  let [page, arg] = (location.hash || "#aujourdhui").slice(1).split("/");
  if (LEGACY[page]) { location.replace("#" + LEGACY[page]); return; }
  if (!PAGES.includes(page)) page = "aujourdhui";
  const changed = S.page !== page; S.page = page;
  $$(".page").forEach(p => p.classList.toggle("on", p.id === page));
  $$("#nav a").forEach(a => a.dataset.page === page ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current"));
  if (page === "dossier") { if (arg && /^[A-Z0-9]{1,8}$/.test(arg)) setSymbol(arg, false); openDossier(); }
  if (page === "marche") showMarketTab(arg === "radar" ? "radar" : "news");
  if (page === "defi") window.DEFI?.open();
  if (page === "preuve") loadProof();
  if (page === "aujourdhui") renderToday();
  if (page === "pilotage" && S.state) renderPilot(S.state);
  if (changed) { scrollTo({ top: 0, behavior: calm() ? "auto" : "smooth" }); document.title = `Atlas Desk · ${$(`#nav a[data-page="${page}"]`)?.textContent || ""}`; }
}
addEventListener("hashchange", route);
function setSymbol(s, push = true) {
  S.symbol = s; localStorage.setItem("atlas.symbol", s);
  if (push && S.page === "dossier") history.replaceState(null, "", "#dossier/" + s);
}

/* ------------------------------------------------------------------ toasts */
function toast(msg, kind = "info", link) {
  const t = document.createElement("div");
  t.className = `toast ${kind}`; t.innerHTML = esc(msg) + (link ? ` <a href="${link[1]}">${esc(link[0])}</a>` : "");
  $("#toasts").appendChild(t); setTimeout(() => t.remove(), 7000);
}

/* ------------------------------------------------------------------ état général */
async function refresh() {
  try { S.state = await api("/api/state"); S.fetchedAt = Date.now(); } catch { return; }
  const st = S.state;
  const dates = st.market.filter(m => m.date).map(m => m.date).sort();
  S.session = dates[dates.length - 1] || null;
  const age = S.session ? DAYS(S.session) : null;
  const fresh = $("#fresh");
  fresh.className = "fresh " + (age == null ? "" : age <= 1 ? "ok" : age <= MAX_AGE ? "old" : "stale");
  fresh.textContent = S.session ? `Cours du ${shortDate(S.session)}` : "Cours —";
  fresh.title = S.session ? `Dernière séance : ${longDate(S.session)} (${ago(age)})` + (age > MAX_AGE ? ". Achats bloqués : cours trop anciens." : "") : "";
  const cur = st.current;
  const council = $("#council");
  council.classList.toggle("busy", !!cur);
  council.textContent = cur ? `Le comité examine ${cur.symbol}` : st.queue.length ? `File : ${st.queue.join(", ")}` : "Comité au repos";
  council.href = cur ? `#dossier/${cur.symbol}` : "#dossier";
  if (window.TOPO) TOPO.energy = cur ? 0.9 : st.pending.length ? 0.35 : 0;
  renderPending(st.pending);
  if (S.page === "aujourdhui") renderToday();
  if (S.page === "pilotage") renderPilot(st);
  if (S.page === "dossier") renderPicker();
  if (!S.newsChips) renderNewsChips();
}

async function loadDecisions() {
  const syms = (S.state?.market || []).map(m => m.symbol);
  await Promise.all(syms.map(async s => { try { S.decisions[s] = await api(`/api/decision/${s}`); } catch { /* dossier absent */ } }));
}

/* ------------------------------------------------------------------ aujourd'hui */
function spark(arr, up) {
  if (!arr?.length) return "";
  const mn = Math.min(...arr), mx = Math.max(...arr), w = 90, h = 28;
  const pts = arr.map((v, i) => `${((i / (arr.length - 1)) * w).toFixed(1)},${(h - 2 - ((v - mn) / (mx - mn || 1)) * (h - 4)).toFixed(1)}`).join(" ");
  return `<svg viewBox="0 0 ${w} ${h}" aria-hidden="true"><polyline fill="none" stroke="${up ? "var(--mint)" : "var(--terra)"}" stroke-width="1.6" points="${pts}"/></svg>`;
}
function stateOf(m) {
  const d = S.decisions[m.symbol];
  if (d?.summary) return d.summary;
  const v = m.verdict || {};
  return v.state ? { state: v.state, label: v.label, cause: v.cause } : { state: "aucune", label: "Pas d’analyse" };
}
function dots(d) {
  const g = d?.gates || []; if (!g.length) return `<span class="dots">—</span>`;
  return `<span class="dots" aria-label="${d.gates_met} conditions minimales sur ${g.length}">${g.map(x => `<i class="${x.ok ? "ok" : ""}" title="${esc(x.label)}"></i>`).join("")}<em>${d.gates_met}/${g.length}</em></span>`;
}
function attentionItems() {
  const st = S.state, items = [];
  if (!st) return items;
  if (st.kill) items.push({ cls: "danger", ic: "■", t: "Arrêt d’urgence actif", d: "Aucun achat simulé ne peut être exécuté.", a: ["Pilotage", "#pilotage"] });
  for (const p of st.pending) items.push({ cls: "go", ic: "⏱", t: `Achat simulé ${p.order.symbol} en attente de ton veto`, d: `${Math.floor(p.order.qty)} titres à ${fmt(p.order.entry)} MAD · exécution dans ${p.seconds_left} s`, a: ["Dossier", "#dossier/" + p.order.symbol] });
  const age = S.session ? DAYS(S.session) : null;
  if (age != null && age > MAX_AGE) items.push({ cls: "danger", ic: "⌛", t: `Cours trop anciens (${ago(age)})`, d: "La loi « données » bloque tout achat tant qu’ils ne sont pas mis à jour.", a: ["Pilotage", "#pilotage"] });
  const pannes = st.market.filter(m => stateOf(m).state === "panne");
  if (pannes.length) {
    const causes = [...new Set(pannes.map(m => stateOf(m).cause).filter(Boolean))];
    items.push({ cls: "panne", ic: "⚠", t: `${pannes.length} dossier${pannes.length > 1 ? "s" : ""} en panne : ${pannes.map(m => m.symbol).join(", ")}`,
      d: (causes.join(" · ") || "Analyse interrompue") + ". Ce ne sont pas des NO-GO : aucun verdict n’a été rendu.", a: ["Voir", "#dossier/" + pannes[0].symbol] });
  }
  for (const m of st.market) { const s = stateOf(m); if (s.state === "achat" || s.state === "reduit") items.push({ cls: "go", ic: "▲", t: `${m.symbol} : ${s.label.toLowerCase()} proposé`, d: S.decisions[m.symbol]?.statement || "", a: ["Dossier", "#dossier/" + m.symbol] }); }
  // la valeur la plus proche de remplir les conditions minimales
  const near = st.market.map(m => ({ m, d: S.decisions[m.symbol] })).filter(x => x.d?.gates?.length && x.d.gates_met < x.d.gates.length)
    .sort((a, b) => (b.d.gates_met / b.d.gates.length) - (a.d.gates_met / a.d.gates.length))[0];
  if (near) {
    const miss = near.d.gates.filter(g => !g.ok);
    items.push({ cls: "near", ic: "◎", t: `${near.m.symbol} est la plus proche de basculer : ${near.d.gates_met} conditions sur ${near.d.gates.length}`,
      d: `Il manque : ${miss.map(g => g.label.toLowerCase()).join(", ")}. ${miss[0]?.need || ""}`, a: ["Comprendre", "#dossier/" + near.m.symbol] });
  }
  if (!items.length || items.every(i => i.cls === "near")) items.unshift({ cls: "calm", ic: "✓", t: "Rien ne presse", d: st.current ? `Le comité examine ${st.current.symbol}.` : "Le comité est au repos. Aucun ordre ni aucune panne." });
  return items;
}
function renderToday() {
  const st = S.state; if (!st) return;
  const age = S.session ? DAYS(S.session) : null;
  const items = attentionItems();
  const urgent = items.filter(i => !["calm", "near"].includes(i.cls)).length;
  $("#today-title").textContent = urgent ? `${urgent} point${urgent > 1 ? "s" : ""} mérite${urgent > 1 ? "nt" : ""} ton attention.` : "Rien ne presse.";
  $("#today-sub").innerHTML = S.session ? `Cours de la séance du <b>${esc(longDate(S.session))}</b>, ${ago(age)}. ` +
    (age > MAX_AGE ? `<span class="down">Achats bloqués tant que les cours ne sont pas mis à jour.</span>` : "Pas de cotation en continu : le desk travaille sur la dernière séance publiée.") : "Aucun cours disponible.";
  $("#attention").innerHTML = items.map(i => `<li class="att ${i.cls}"><span class="ic" aria-hidden="true">${i.ic}</span><div><b>${esc(i.t)}</b><span>${esc(i.d)}</span></div>${i.a ? `<a class="btn ghost small" href="${i.a[1]}">${esc(i.a[0])}</a>` : ""}</li>`).join("");
  // portefeuille : ce qui s'est réellement passé
  const pf = st.portfolio, unreal = pf.positions.reduce((a, p) => a + p.pnl, 0);
  const hist = pf.history.slice().reverse();
  $("#wallet").innerHTML = `<div class="wallet-big">${fmt(pf.equity)}<small>MAD</small> <span class="${pf.perf_pct >= 0 ? "up" : "down"}" style="font-size:18px">${pf.perf_pct >= 0 ? "+" : ""}${fmt(pf.perf_pct)} %</span></div>
    <dl class="kv"><dt>Capital de départ</dt><dd>${fmt(pf.initial, 0)} MAD</dd><dt>Liquidités disponibles</dt><dd>${fmt(pf.available ?? pf.cash)} MAD</dd>
    <dt>Positions ouvertes</dt><dd>${pf.positions.length}</dd><dt>Gain latent</dt><dd class="${unreal >= 0 ? "up" : "down"}">${fmt(unreal)} MAD</dd>
    <dt>Ordres limites ouverts</dt><dd>${(pf.orders || []).length}</dd></dl>
    <div class="truth"><h3>Ce qui s’est réellement passé</h3>${hist.length ? hist.slice(0, 5).map(h => `<div class="move"><span>${esc(shortDate(h.date))} · ${esc(h.action)} ${h.qty} ${esc(h.symbol)} à ${fmt(h.price)}</span>${h.pnl != null ? `<span class="${h.pnl >= 0 ? "up" : "down"}">${fmt(h.pnl)}</span>` : ""}</div>`).join("")
      : `<p class="h-note">Aucun ordre fictif exécuté depuis le départ. Le portefeuille est resté en liquidités.</p>`}
      ${pf.positions.map(p => `<div class="move"><span><b>${esc(p.symbol)}</b> · ${p.qty} titres · entrée ${fmt(p.entry)} · stop ${fmt(p.stop)}</span><span class="${p.pnl >= 0 ? "up" : "down"}">${fmt(p.pnl)}</span></div>`).join("")}</div>`;
  // watchlist
  $("#watch").innerHTML = st.market.map(m => {
    if (m.error) return `<div class="wrow"><span class="sym">${esc(m.symbol)}<span class="nm">${esc(m.error)}</span></span></div>`;
    const s = stateOf(m), d = S.decisions[m.symbol];
    return `<button type="button" class="wrow ${st.current?.symbol === m.symbol ? "busy" : ""}" data-s="${m.symbol}" aria-label="${esc(m.symbol)}, ${esc(m.name)}, ${fmt(m.last)} dirhams, ${esc(s.label)}">
      <span class="sym">${esc(m.symbol)}<span class="nm">${esc(m.name)}</span></span>
      <span class="px">${fmt(m.last)}<small class="${m.chg_1d >= 0 ? "up" : "down"}">${pct(m.chg_1d)}</small></span>
      ${spark(m.spark, m.chg_20d >= 0)}
      <span class="state ${s.state}" title="${esc(s.cause || "")}">${esc(s.label)}</span>${dots(d)}<span class="arrow" aria-hidden="true">→</span></button>`;
  }).join("");
  $$("#watch .wrow[data-s]").forEach(b => b.onclick = () => { setSymbol(b.dataset.s); location.hash = "#dossier/" + b.dataset.s; });
}

/* ------------------------------------------------------------------ dossier */
function renderPicker() {
  const st = S.state; if (!st) return;
  $("#picker").innerHTML = st.market.map(m => `<button type="button" role="tab" aria-selected="${m.symbol === S.symbol}" data-s="${m.symbol}" tabindex="${m.symbol === S.symbol ? 0 : -1}">
    <span class="pip ${stateOf(m).state}" aria-hidden="true"></span>${esc(m.symbol)}</button>`).join("");
  $$("#picker button").forEach((b, i, all) => {
    b.onclick = () => { setSymbol(b.dataset.s); openDossier(); };
    b.onkeydown = e => { const k = { ArrowRight: 1, ArrowLeft: -1 }[e.key]; if (!k) return; e.preventDefault(); const n = all[(i + k + all.length) % all.length]; n.focus(); n.click(); };
  });
}
async function openDossier() {
  renderPicker();
  const sym = S.symbol;
  if (FIL.busy && FIL.liveSymbol !== sym) FIL.end();
  let d = S.decisions[sym];
  try { d = await api(`/api/decision/${sym}`); S.decisions[sym] = d; } catch { /* hors ligne */ }
  if (sym !== S.symbol) return;
  renderDossier(d);
  drawChart();
  loadNotes();
}
function renderDossier(d) {
  const m = S.state?.market.find(x => x.symbol === S.symbol) || {};
  const s = d?.summary || { state: "aucune", label: "Pas d’analyse" };
  $("#dos-eyebrow").textContent = `${S.symbol} · ${d?.name || m.name || ""} · séance du ${shortDate(d?.session || m.date)}`;
  const pill = $("#dos-state"); pill.className = "state " + s.state; pill.textContent = s.label;
  $("#dos-meta").textContent = d?.generated ? `analyse du ${shortDate(d.generated)} à ${d.generated.slice(11, 16)} UTC` : "";
  const stmt = $("#statement"); stmt.textContent = d?.statement || "Aucune analyse enregistrée pour cette valeur."; stmt.classList.toggle("panne", s.state === "panne");
  const lv = $("#dos-lastvalid");
  lv.hidden = !(s.state === "panne" || s.state === "tri");
  lv.innerHTML = d?.last_valid ? `Dernier verdict valide : <b>${esc(d.last_valid.final)}</b> du ${esc(shortDate(d.last_valid.generated))}.` : "Aucun verdict valide antérieur n’est conservé pour cette valeur.";
  if (!FIL.busy) FIL.render(d?.path || []);
  // seuils de bascule
  const gs = d?.gates || [];
  $("#gates-note").textContent = d?.session ? `Conditions minimales d’un achat, mesurées à la séance du ${shortDate(d.session)}. Remplies, elles n’obligent pas le comité à acheter.` : "Conditions minimales d’un achat.";
  const val = g => g.unit === "MAD/séance" ? `${fmt(g.value, 0)} / ${fmt(g.threshold, 0)} MAD` : g.unit === "MAD" ? `clôture ${fmt(g.value)} · MM50 ${fmt(g.threshold)}` :
    g.unit === "jours" ? `${g.value} j · max ${fmt(g.threshold, 0)} j` : g.unit ? `${fmt(g.value)} · seuil ${fmt(g.threshold)}` : esc(g.value);
  $("#gates").innerHTML = gs.length ? gs.map(g => `<div class="gate ${g.ok ? "ok" : "ko"}"><span class="ic" aria-label="${g.ok ? "rempli" : "non rempli"}">${g.ok ? "✓" : "✕"}</span>
    <span class="gl">${esc(g.label)}<small>${val(g)}</small></span>
    ${g.ratio != null ? `<span class="track" aria-hidden="true"><i style="width:${Math.min(100, g.ratio * 66.6).toFixed(1)}%"></i><b></b></span>` : `<span></span>`}
    ${g.need ? `<span class="need">${esc(g.need)}</span>` : ""}</div>`).join("") + `<p class="gates-sum">${d.gates_met} condition${d.gates_met > 1 ? "s" : ""} sur ${gs.length} remplie${d.gates_met > 1 ? "s" : ""}. Le trait blanc marque le seuil.</p>`
    : `<p class="empty">Pas encore d’indicateurs pour cette valeur.</p>`;
  // sources et consommation
  $("#dos-sources").innerHTML = (d?.articles || []).length ? d.articles.slice(0, 12).map(a => `<a href="${esc(a.url)}" target="_blank" rel="noopener noreferrer">${esc(a.title)}<small>${esc(a.source || "")} ${a.date ? "· " + esc(a.date) : ""}</small></a>`).join("")
    : `<p class="h-note">Aucun article marocain lu lors de cette analyse.</p>`;
  const u = d?.usage;
  $("#dos-usage").innerHTML = u ? `<p class="tot">${esc(u.attempts)} tentative${u.attempts > 1 ? "s" : ""}</p>` + (u.events || []).map(e => `<p>${esc(e.role)} · ${esc(e.status)} · entrée ${esc(e.input ?? "n/d")} · sortie ${esc(e.output ?? "n/d")} · ${e.usd == null ? "coût inconnu" : "$" + fmt(e.usd, 4)}</p>`).join("")
    : `<p class="h-note">Consommation non enregistrée dans cette archive.</p>`;
  $("#btn-replay").disabled = !(d?.path || []).length;
}
$("#btn-replay").onclick = () => { if (!FIL.replay()) toast("Rien à rejouer pour l’instant.", "info"); };
$("#btn-wake").onclick = async () => {
  const left = S.state?.budget_left ?? 0;
  if (!confirm(`Réveiller les agents sur ${S.symbol} ?\n\nUne analyse complète utilise jusqu’à 4 appels Gemini (budget restant aujourd’hui : ${left}). Le résultat reste une simulation.`)) return;
  try { const r = await post(`/api/analyze/${S.symbol}`); toast(r.message, r.ok ? "good" : "info"); } catch { toast("Demande refusée par le serveur.", "bad"); }
};

/* graphique (Plotly, local) */
async function drawChart() {
  if (S.page !== "dossier" || !window.Plotly) return;
  let d; try { d = await api(`/api/bars/${S.symbol}?n=180`); } catch { $("#chart").innerHTML = `<p class="empty">Cours indisponibles.</p>`; return; }
  if (!d.bars) return;
  const b = d.bars, x = b.map(r => r[0]), cl = b.map(r => r[4]);
  const mm = n => cl.map((_, i) => i + 1 >= n ? cl.slice(i - n + 1, i + 1).reduce((a, c) => a + c, 0) / n : null);
  const mint = "#5ad6a6", terra = "#f0806a";
  const traces = [
    { type: "candlestick", x, open: b.map(r => r[1]), high: b.map(r => r[2]), low: b.map(r => r[3]), close: cl, name: S.symbol,
      increasing: { line: { color: mint, width: 1 }, fillcolor: mint }, decreasing: { line: { color: terra, width: 1 }, fillcolor: terra } },
    { type: "scatter", x, y: mm(20), name: "MM20", line: { color: "#55cdf2", width: 1.3 } },
    { type: "scatter", x, y: mm(50), name: "MM50", line: { color: "#b3abff", width: 1.3 } },
    { type: "bar", x, y: b.map(r => r[5]), yaxis: "y2", marker: { color: b.map(r => r[4] >= r[1] ? "rgba(90,214,166,.35)" : "rgba(240,128,106,.35)") }, showlegend: false, name: "volume" },
  ];
  for (const [kind, color, sym] of [["achat", mint, "triangle-up"], ["vente", terra, "triangle-down"]]) {
    const pts = (d.trades || []).filter(t => t.action.startsWith(kind) && t.date >= x[0]);
    if (pts.length) traces.push({ type: "scatter", mode: "markers", x: pts.map(t => t.date), y: pts.map(t => t.price), name: `${kind} simulé`, marker: { symbol: sym, size: 13, color, line: { color: "#fff", width: 1 } } });
  }
  const shapes = [], ann = [];
  if (d.order) for (const [lvl, lab, c] of [[d.order.entry, "entrée", "#eeedf7"], [d.order.stop, "stop", terra], [d.order.target_1, "obj. 1", mint]]) {
    if (lvl == null) continue;
    shapes.push({ type: "line", xref: "paper", x0: 0, x1: 1, y0: lvl, y1: lvl, line: { color: c, width: 1, dash: "dot" } });
    ann.push({ xref: "paper", x: 1, y: lvl, text: `${lab} ${fmt(lvl)}`, showarrow: false, font: { color: c, size: 10 }, xanchor: "right", yanchor: "bottom" });
  }
  $("#chart-note").textContent = `${d.source || ""}`;
  Plotly.react("chart", traces, {
    paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "rgba(0,0,0,0)", font: { color: "#b3b6cf", family: "Segoe UI, system-ui, sans-serif", size: 11 },
    margin: { l: 8, r: 52, t: 8, b: 26 }, dragmode: false,
    xaxis: { rangeslider: { visible: false }, gridcolor: "rgba(176,184,255,.07)", rangebreaks: [{ bounds: ["sat", "mon"] }] },
    yaxis: { side: "right", gridcolor: "rgba(176,184,255,.07)", domain: [0.24, 1] }, yaxis2: { domain: [0, 0.18], showgrid: false, side: "right", showticklabels: false },
    legend: { orientation: "h", x: 0, y: 1.08, font: { size: 11 } }, shapes, annotations: ann, hovermode: "x unified",
  }, { displayModeBar: false, responsive: true, locale: "fr" });
}

/* notes humaines */
async function loadNotes() {
  const d = await api(`/api/bars/${S.symbol}?n=2`).catch(() => ({ notes: [] }));
  $("#notes").innerHTML = (d.notes || []).slice().reverse().map(n => `<div class="n"><small>${esc(n.time.replace("T", " "))}</small>${esc(n.text)}</div>`).join("") || `<p class="h-note">Aucune note sur ${esc(S.symbol)}.</p>`;
}
$("#btn-note").onclick = async () => {
  const text = $("#note-text").value.trim(); if (!text) return $("#note-text").focus();
  try { await post("/api/notes", { symbol: S.symbol, text }); $("#note-text").value = ""; loadNotes(); toast(`Note transmise aux agents pour ${S.symbol}.`, "good"); }
  catch { toast("Note refusée.", "bad"); }
};

/* ------------------------------------------------------------------ ordres en attente : droit de veto toujours visible */
function renderPending(list) {
  const box = $("#pending-dock");
  if (!list?.length) { box.innerHTML = ""; return; }
  const tot = Math.max(1, S.state.settings.veto_seconds), C = 2 * Math.PI * 24;
  box.innerHTML = list.map(p => { const o = p.order, frac = p.seconds_left / tot;
    return `<div class="order" role="alertdialog" aria-label="Achat simulé ${esc(o.symbol)} en attente de veto">
      <svg class="ring" viewBox="0 0 58 58" aria-hidden="true"><circle cx="29" cy="29" r="24" stroke="rgba(255,255,255,.1)"/>
      <circle cx="29" cy="29" r="24" stroke="#f2b33d" stroke-dasharray="${C}" stroke-dashoffset="${C * (1 - frac)}" transform="rotate(-90 29 29)" stroke-linecap="round"/>
      <text x="29" y="33" text-anchor="middle" fill="#f2b33d" font-size="13">${p.seconds_left}s</text></svg>
      <div><b>Achat simulé · ${Math.floor(o.qty)} ${esc(o.symbol)}</b><span class="sub">${esc(p.verdict)} · entrée ${fmt(o.entry)} · stop ${fmt(o.stop)} MAD</span>
      <div class="row-btns"><button class="btn danger small" data-veto="${p.id}" type="button">Veto</button><button class="btn go small" data-ok="${p.id}" type="button">Exécuter</button><a class="btn ghost small" href="#dossier/${esc(o.symbol)}">Pourquoi ?</a></div></div></div>`; }).join("");
  $$("[data-veto]", box).forEach(b => b.onclick = async () => toast((await post(`/api/orders/${b.dataset.veto}/veto`)).message, "bad"));
  $$("[data-ok]", box).forEach(b => b.onclick = async () => toast((await post(`/api/orders/${b.dataset.ok}/approve`)).message, "good"));
}

/* ------------------------------------------------------------------ événements en direct */
const LABEL = { news: "ACTU", agent: "AGENT", verdict: "VERDICT", order_pending: "ORDRE", order_filled: "EXÉCUTÉ", order_vetoed: "VETO", order_refused: "REFUS",
  order_placed: "ORDRE LIMITE", error: "ERREUR", system: "SYSTÈME", queued: "FILE", analysis_start: "ANALYSE", human: "HUMAIN", kill: "ARRÊT", budget: "BUDGET",
  settings: "RÉGLAGES", position_event: "POSITION" };
function eventText(e) {
  switch (e.kind) {
    case "news": return `${e.item.symbol} · ${e.item.source} · ${e.item.titre}`;
    case "agent": return `${e.symbol} · ${e.agent} · ${e.status}`;
    case "verdict": return `${e.symbol} → ${e.final} (${e.calls} tentative(s) Gemini)`;
    case "order_pending": return `ACHAT ${Math.floor(e.order.qty)} ${e.order.symbol} à ${fmt(e.order.entry)} · veto possible ${e.veto_seconds} s`;
    case "order_vetoed": return `${e.symbol} annulé · ${e.reason}`;
    case "queued": case "analysis_start": return `${e.symbol} · ${e.reason}`;
    case "kill": return e.on ? "arrêt d’urgence ACTIVÉ" : "arrêt d’urgence levé";
    case "settings": return "réglages mis à jour";
    default: return e.message || "";
  }
}
function logEvent(e) {
  const el = $("#log");
  el.insertAdjacentHTML("afterbegin", `<div class="e"><span class="k">${esc(e.t.slice(5, 16).replace("T", " "))} ${LABEL[e.kind] || e.kind}</span>${esc(eventText(e))}</div>`);
  while (el.children.length > 250) el.lastChild.remove();
}
function onEvent(e, live) {
  S.lastId = Math.max(S.lastId, e.id);
  logEvent(e);
  if (!live) return;
  if (e.kind === "analysis_start") {
    if (S.page === "dossier" && S.symbol === e.symbol) FIL.live(e.symbol);
    else toast(`Le comité examine ${e.symbol}.`, "info", ["Suivre", "#dossier/" + e.symbol]);
    refresh();
  }
  if (e.kind === "agent") {
    if (S.page === "dossier" && S.symbol === e.symbol && !FIL.busy) FIL.live(e.symbol);
    if (FIL.liveSymbol === e.symbol) FIL.step(e.agent, e.status, e.text);
  }
  if (e.kind === "verdict") {
    FIL.end();
    api(`/api/decision/${e.symbol}`).then(d => {
      S.decisions[e.symbol] = d;
      if (S.page === "dossier" && S.symbol === e.symbol) { renderDossier(d); FIL.render(d.path, { force: true }); drawChart(); }
      if (S.page === "aujourdhui") renderToday();
      toast(`${e.symbol} : ${d.summary?.label || e.final}. ${d.statement || ""}`.slice(0, 220), d.summary?.state === "panne" ? "bad" : "info", ["Dossier", "#dossier/" + e.symbol]);
      if (["achat", "reduit"].includes(d.summary?.state)) notify(`${d.summary.label} proposé sur ${e.symbol}`, d.statement);
    }).catch(() => {});
    refresh();
  }
  if (e.kind === "order_pending") { notify(`Achat simulé en attente : ${e.order.symbol}`, `${Math.floor(e.order.qty)} titres à ${fmt(e.order.entry)} MAD · veto possible ${e.veto_seconds} s`); refresh(); }
  if (e.kind === "order_filled") { toast(e.message, "good"); notify("Ordre simulé exécuté", e.message); refresh(); }
  if (["order_placed", "order_refused"].includes(e.kind)) { toast(e.message, "info"); refresh(); }
  if (e.kind === "order_vetoed") { toast(`${e.symbol} : ordre annulé (${e.reason})`, "bad"); refresh(); }
  if (e.kind === "news") { S.fresh.add(e.item.url); if (S.page === "marche") loadNews(); }
  if (e.kind === "error") { toast(e.message, "bad"); FIL.end(); }
  if (["kill", "settings", "queued"].includes(e.kind)) refresh();
}
function connect() {
  const es = new EventSource(`/api/stream?since=${S.lastId}`);
  const c = $("#conn");
  es.onopen = () => { c.classList.add("live"); c.setAttribute("aria-label", "Connexion en direct : active"); };
  es.onmessage = m => onEvent(JSON.parse(m.data), true);
  es.onerror = () => { c.classList.remove("live"); c.setAttribute("aria-label", "Connexion en direct : coupée, nouvelle tentative"); es.close(); setTimeout(connect, 3000); };
}

/* ------------------------------------------------------------------ marché : actualités et radar */
function showMarketTab(which) {
  const news = which === "news";
  $("#tab-news").setAttribute("aria-selected", String(news)); $("#tab-radar").setAttribute("aria-selected", String(!news));
  $("#tab-news").tabIndex = news ? 0 : -1; $("#tab-radar").tabIndex = news ? -1 : 0;
  $("#panel-news").hidden = !news; $("#panel-radar").hidden = news;
  news ? loadNews() : loadRadar();
}
$("#tab-news").onclick = () => history.replaceState(null, "", "#marche") || showMarketTab("news");
$("#tab-radar").onclick = () => history.replaceState(null, "", "#marche/radar") || showMarketTab("radar");
$$(".tabs [role=tab]").forEach(t => t.onkeydown = e => { if (["ArrowLeft", "ArrowRight"].includes(e.key)) { e.preventDefault(); const o = t.id === "tab-news" ? $("#tab-radar") : $("#tab-news"); o.focus(); o.click(); } });
function renderNewsChips() {
  if (!S.state) return; S.newsChips = true;
  $("#news-chips").innerHTML = `<button type="button" class="chip" data-s="" aria-pressed="${!S.newsFilter}">Toutes</button>` +
    S.state.market.map(m => `<button type="button" class="chip" data-s="${m.symbol}" aria-pressed="${m.symbol === S.newsFilter}">${m.symbol}</button>`).join("");
  $$("#news-chips .chip").forEach(c => c.onclick = () => { S.newsFilter = c.dataset.s; renderNewsChips(); loadNews(); });
}
async function loadNews() {
  let items = []; try { items = await api(`/api/news?limit=150${S.newsFilter ? "&symbol=" + S.newsFilter : ""}`); } catch { /* hors ligne */ }
  $("#wall").innerHTML = items.length ? items.map(n => {
    const h = n.human || {};
    return `<article class="news ${S.fresh.has(n.url) ? "fresh" : ""} ${h.tag || ""}" data-url="${esc(n.url)}">
      <div class="h"><span>${esc(n.date || "")} · ${esc(n.source)}</span><a class="tag" href="#dossier/${esc(n.symbol)}">${esc(n.symbol)}</a></div>
      <h3 class="t"><a href="${esc(n.url)}" target="_blank" rel="noopener noreferrer">${esc(n.titre)}</a></h3>
      <div class="chips"><button type="button" class="chip" data-tag="important" aria-pressed="${h.tag === "important"}">★ important</button>
        <button type="button" class="chip" data-tag="bruit" aria-pressed="${h.tag === "bruit"}">✕ bruit</button></div>
      ${h.note ? `<div class="hn">« ${esc(h.note)} »</div>` : ""}</article>`;
  }).join("") : `<p class="empty">Aucune actualité pour l’instant. Le moteur relit les flux toutes les ${S.state?.settings.news_minutes ?? 15} minutes.</p>`;
  const byUrl = Object.fromEntries(items.map(n => [n.url, n]));
  $$("#wall .news").forEach(card => {
    const n = byUrl[card.dataset.url];
    $$("[data-tag]", card).forEach(b => b.onclick = async () => {
      const tag = n.human?.tag === b.dataset.tag ? null : b.dataset.tag;
      await post("/api/news/tag", { url: n.url, tag, note: n.human?.note || "", symbol: n.symbol, title: n.titre }); loadNews();
    });
  });
  setTimeout(() => S.fresh.clear(), 20000);
}
$("#btn-news-refresh").onclick = async () => { await post("/api/news/refresh"); toast("Lecture des flux relancée (sans IA).", "info"); };
S.radarFilter = "all";
async function loadRadar() {
  let d = { rows: [] }; try { d = await api("/api/radar"); } catch { /* hors ligne */ }
  $("#radar-meta").textContent = d.busy ? "radar en cours…" : `${d.scanned || 0} valeurs au crible · ${d.candidates?.length || 0} candidat(s) · ${d.generated || "jamais lancé"}`;
  const rows = (d.rows || []).filter(r => S.radarFilter === "all" || (S.radarFilter === "go" ? ["GO", "GO SMALLER"].includes(r.rules_only) : r.liquidity_ok && r.confirms));
  $("#radar-grid").innerHTML = rows.map(r => `<div class="rcard ${["GO", "GO SMALLER"].includes(r.rules_only) ? "go" : ""}">
    <div class="top"><span>${esc(r.symbol)}${r.in_watchlist ? " ★" : ""}</span><span class="${r.chg_20d >= 0 ? "up" : "down"}">${pct(r.chg_20d)}</span></div>
    <div class="n">${esc(r.name)}</div>
    <div class="row"><span>Cours</span><span>${fmt(r.last)}</span></div>
    <div class="row"><span>contre MASI, 60 j</span><span class="${r.excess_60d >= 0 ? "up" : "down"}">${pct(r.excess_60d)}</span></div>
    <div class="row"><span>MAD par séance</span><span>${fmt(r.adv_mad, 0)}</span></div>
    <div class="chips"><span class="tag">${r.liquidity_ok ? "liquide" : "peu liquide"}</span><span class="tag">${r.confirms ? "confirme" : "ne confirme pas"}</span>
      <span class="tag">règles : ${esc(r.rules_only)}</span>${r.stale ? `<span class="tag">cours anciens</span>` : ""}</div></div>`).join("") ||
    `<p class="empty">Aucune valeur. Lance le radar, ou télécharge des historiques (atlasdesk prices).</p>`;
  if (d.busy) setTimeout(loadRadar, 4000);
}
$$("[data-rf]").forEach(c => c.onclick = () => { S.radarFilter = c.dataset.rf; $$("[data-rf]").forEach(x => x.setAttribute("aria-pressed", String(x === c))); $$("[data-rf]").forEach(x => x.classList.toggle("on", x === c)); loadRadar(); });
$("#btn-radar").onclick = async () => { toast((await post("/api/radar/refresh")).message, "info"); setTimeout(loadRadar, 1500); };

/* ------------------------------------------------------------------ preuve */
async function loadProof(refresh = 0) {
  if (!window.Plotly) return setTimeout(() => loadProof(refresh), 200);
  $("#proof-verdict").textContent = "Calcul…";
  let d; try { d = await api(`/api/proof?refresh=${refresh}`); } catch { $("#proof-verdict").textContent = "Preuve indisponible."; return; }
  $("#proof-meta").textContent = `rejeux au ${d.generated}`;
  $("#proof-verdict").innerHTML = d.verdict.map(esc).join("<br>");
  const P = v => v == null ? "—" : (v >= 0 ? "+" : "") + fmt(v * 100, 2) + " %";
  const pr = d.paired;
  let txt = pr?.cases ? pr.cases + " cas communs · " + Object.entries(pr.engines).map(([k, v]) => `${k} : ${v.calls} appels, ${v.divergences} écarts d’achat, rendement net ${pct(v.portfolio?.net)}, baisse maximale ${pct(v.portfolio?.drawdown)}`).join(" · ")
    : "Comparaison appariée en attente de rejeux communs aux trois moteurs.";
  if (d.shadow?.cases) txt += ` Filtre historique : ${d.shadow.routes["comité"] || 0} comités sur ${d.shadow.cases} cas, appels projetés ${d.shadow.projected_calls} contre ${d.shadow.reference_calls}.`;
  $("#paired").textContent = txt;
  const E = d.engines;
  const card = e => `<div class="eng"><div class="l">${esc(e.label)}</div><div class="big ${(e.go_excess ?? 0) >= 0 ? "up" : "down"}">${P(e.go_excess)}</div>
    <p class="h-note">surperformance moyenne contre le MASI après un achat (t ${e.go_excess_t == null ? "—" : fmt(e.go_excess_t)})</p>
    <div class="row"><span>Analyses</span><span>${e.analyses ?? 0}</span></div><div class="row"><span>Achats (GO)</span><span>${e.go ?? 0}</span></div>
    <div class="row"><span>Rendement après GO</span><span>${P(e.go_fwd)}</span></div><div class="row"><span>Rendement après NO-GO</span><span>${P(e.nogo_fwd)}</span></div>
    <div class="row"><span>Objectif 1 avant stop</span><span>${e.resolved ? P(e.hit_rate).replace("+", "") + " (" + e.resolved + ")" : "—"}</span></div></div>`;
  $("#proof-engines").innerHTML = card(E.agents) + card(E.baseline) + Object.values(d.agents_by_version || {}).map(card).join("") +
    `<div class="eng"><div class="l">Acheter le MASI</div><div class="big">${P(d.masi_fwd)}</div><p class="h-note">rendement moyen du MASI sur 20 séances, toutes dates</p></div>`;
  const lay = extra => ({ paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "rgba(0,0,0,0)", font: { color: "#b3b6cf", size: 11 }, margin: { l: 10, r: 10, t: 10, b: 40 }, ...extra });
  Plotly.react("plot-blocks", [["Agents", E.agents.blocks, "rgba(123,109,255,.85)"], ["Règles seules", E.baseline.blocks, "rgba(242,179,61,.8)"]].map(([name, b, color]) => {
    const top = (b || []).slice(0, 8);
    return { type: "bar", orientation: "h", name, y: top.map(x => x.rule.replace(/^(règle|loi):/, "")), x: top.map(x => x.share * 100), marker: { color }, hovertemplate: "%{y} : %{x:.0f} %<extra>" + name + "</extra>" };
  }), lay({ barmode: "group", yaxis: { automargin: true }, legend: { orientation: "h", y: 1.12 }, xaxis: { title: { text: "% des analyses" }, gridcolor: "rgba(176,184,255,.07)" } }), { displayModeBar: false, responsive: true });
  const f = d.forward || {};
  $("#proof-forward").textContent = `Suivi réel dans le futur : ${f.calls || 0} décisions ${f.since ? "depuis le " + f.since : ""} · résolues ${f.resolved || 0}` +
    (f.resolved ? ` · objectif 1 avant stop ${fmt(f.hit_rate * 100, 0)} % pour ${fmt(f.mean_p * 100, 0)} % annoncé · Brier ${fmt(f.brier, 3)}` : " · il faut 20 à 30 décisions résolues avant de conclure.");
  const cal = (c, name, color) => { const pts = (c || []).filter(x => x.n); return { type: "scatter", mode: "markers+lines", name, x: pts.map(x => x.predicted), y: pts.map(x => x.observed), marker: { size: pts.map(x => 8 + x.n * 2), color }, line: { color } }; };
  Plotly.react("plot-calib", [{ type: "scatter", mode: "lines", x: [0, 1], y: [0, 1], name: "calibration parfaite", line: { color: "#5d6080", dash: "dot" } },
    cal(E.agents.calibration, "Agents (rejeu)", "#7b6dff"), cal(E.baseline.calibration, "Règles seules (rejeu)", "#f2b33d"), cal(f.calibration, "Suivi réel", "#5ad6a6")],
    lay({ legend: { orientation: "h", y: 1.12 }, xaxis: { range: [0, 1], title: { text: "probabilité annoncée" }, gridcolor: "rgba(176,184,255,.07)" }, yaxis: { range: [0, 1], title: { text: "réussite observée" }, gridcolor: "rgba(176,184,255,.07)" } }),
    { displayModeBar: false, responsive: true });
}
$("#btn-proof").onclick = () => loadProof(1);

/* ------------------------------------------------------------------ pilotage */
const notifOn = () => localStorage.getItem("notif") === "1" && "Notification" in window && Notification.permission === "granted";
function notify(title, body) { if (notifOn() && document.visibilityState !== "visible") new Notification(title, { body: String(body || "").slice(0, 240) }); }
function renderPilot(st) {
  const sw = (id, on) => $(id).setAttribute("aria-checked", String(!!on));
  sw("#sw-auto", st.settings.autopilot); sw("#sw-kill", st.kill); sw("#sw-prices", st.settings.auto_prices); sw("#sw-notif", notifOn());
  $("#notif-txt").textContent = (notifOn() ? "Actives sur cet ordinateur. " : "Alerte à chaque achat en attente de veto, exécution et verdict d’achat. ") +
    (st.notify_phone ? "Téléphone : configuré." : "Téléphone : non configuré (voir .env.example).");
  $$("[data-k]").forEach(i => { if (document.activeElement !== i) i.value = st.settings[i.dataset.k]; });
  const used = st.calls_today, max = st.settings.max_calls_day;
  $("#budget-box").innerHTML = `<div class="kpi-l">Tentatives Gemini aujourd’hui</div><div class="kpi-v">${used} / ${max}</div>
    <div class="gauge" role="img" aria-label="${used} sur ${max}"><i style="width:${Math.min(100, (used / Math.max(1, max)) * 100)}%"></i></div>
    <div class="line"><span>Analyse en cours</span><span>${st.current ? `${esc(st.current.symbol)} · ${esc(st.current.reason)}` : "—"}</span></div>
    <div class="line"><span>File d’attente</span><span>${esc(st.queue.join(", ") || "—")}</span></div>
    <div class="line"><span>Analyse du soir</span><span>${st.last_full_run === st.server_time.slice(0, 10) ? "faite aujourd’hui" : "à " + esc(st.settings.daily_at)}</span></div>`;
  $("#data-box").innerHTML = (st.stale.length ? `<div class="warnbox">Cours à mettre à jour : <b>${esc(st.stale.join(", "))}</b>. Au-delà de ${MAX_AGE} jours, la loi « données » bloque tout achat.</div>` : "") +
    `<div class="warnbox">Actualités, raisonnement des agents, ordres et portefeuille arrivent en direct. Les cours sont ceux de la <b>dernière séance publiée</b>.</div>` +
    st.market.filter(m => m.last).map(m => `<div class="line"><span>${esc(m.symbol)}</span><span>séance du ${esc(shortDate(m.date))}</span></div>`).join("");
}
$("#sw-prices").onclick = async () => { await post("/api/settings", { auto_prices: !S.state.settings.auto_prices }); refresh(); };
$("#sw-auto").onclick = async () => { await post("/api/settings", { autopilot: !S.state.settings.autopilot }); refresh(); };
$("#sw-kill").onclick = async () => {
  const on = !S.state.kill;
  if (on && !confirm("Activer l’arrêt d’urgence ? Tous les ordres en attente seront annulés et aucun achat simulé ne sera exécuté.")) return;
  await post("/api/kill", { on }); refresh();
};
$("#sw-notif").onclick = async () => {
  if (notifOn()) { localStorage.setItem("notif", "0"); return refresh(); }
  if (!("Notification" in window)) return toast("Ce navigateur ne gère pas les notifications.", "bad");
  const p = await Notification.requestPermission();
  localStorage.setItem("notif", p === "granted" ? "1" : "0"); toast(p === "granted" ? "Notifications activées." : "Notifications refusées par le navigateur.", p === "granted" ? "good" : "bad"); refresh();
};
$("#settings-form").onsubmit = async e => {
  e.preventDefault();
  const body = {}; $$("[data-k]").forEach(i => body[i.dataset.k] = i.type === "number" ? Number(i.value) : i.value);
  await post("/api/settings", body); toast("Réglages enregistrés.", "good"); refresh();
};

/* ------------------------------------------------------------------ démarrage */
(async function init() {
  if (location.hash.startsWith("#dossier/")) setSymbol(location.hash.split("/")[1], false);
  route();                       // la page s'affiche tout de suite ; les données arrivent ensuite
  await refresh();
  if (!S.state?.market?.find(m => m.symbol === S.symbol && m.last)) setSymbol(S.state?.market?.find(m => m.last)?.symbol || "MUT", false);
  await loadDecisions();
  S.page = null; route();
  try { (await api("/api/events?since=0")).slice(-120).forEach(e => onEvent(e, false)); } catch { /* hors ligne */ }
  connect();
  setInterval(refresh, 5000);
  setInterval(() => { if (S.state?.pending.length) { const el = Math.floor((Date.now() - S.fetchedAt) / 1000); renderPending(S.state.pending.map(p => ({ ...p, seconds_left: Math.max(0, p.seconds_left - el) }))); } }, 1000);
  setInterval(() => loadDecisions().then(() => S.page === "aujourdhui" && renderToday()), 60000);
})();
