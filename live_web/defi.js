// Défi historique : une vraie date du passé, coupée à la clôture. Tu votes, tu annonces ta confiance, puis le rideau
// se lève : ce qu'a décidé le comité, ce qu'a fait le marché sur 20 séances, et ton score. Aucun appel à l'IA.
(() => {
  const KEY = "atlasdesk.challenge.v1";
  const D = { c: null, index: +(localStorage.getItem("atlas.defi.index") || 0), req: 0 };
  const votes = () => { try { return JSON.parse(localStorage.getItem(KEY)) || {}; } catch { return {}; } };
  const WORDS = [[10, "Quasi sûr d’une baisse."], [30, "Plutôt une baisse."], [45, "Léger doute vers la baisse."], [55, "Pile ou face."],
                 [70, "Plutôt une hausse."], [90, "Convaincu d’une hausse."], [101, "Quasi sûr d’une hausse."]];
  const word = p => WORDS.find(([m]) => p < m)[1];
  const right = v => v.result.you_right ?? ((v.choice === "acheter") === (v.result.return > 0));
  const commRight = v => v.result.committee_right ?? ((["GO", "GO SMALLER"].includes(v.result.verdict)) === (v.result.return > 0));

  function score() {
    const vs = Object.values(votes());
    const box = $("#defi-score");
    if (!vs.length) { box.innerHTML = `<span class="score-pill">Ton premier cas t’attend. Ta progression reste dans ce navigateur.</span>`; return; }
    const me = vs.filter(right).length, them = vs.filter(commRight).length;
    const brier = vs.reduce((a, v) => a + v.result.brier, 0) / vs.length;
    box.innerHTML = `<span class="score-pill"><b>${me}/${vs.length}</b> décisions justes</span><span class="score-pill"><b>${them}/${vs.length}</b> pour le comité</span>
      <span class="score-pill"><b>${fmt(brier, 3)}</b> ton Brier moyen (0 = parfait, 0,25 = pile ou face)</span>`;
  }

  function chart(bars, future, ret) {
    const el = $("#defi-chart");
    if (!bars?.length) { el.innerHTML = `<p class="empty">Historique indisponible pour ce cas.</p>`; return; }
    const W = el.clientWidth || 600, H = el.clientHeight || 280, padR = 46, padB = 22;
    const all = bars.concat(future || []), n = bars.length + 20;
    const vals = all.map(b => b[1]), mn = Math.min(...vals) * .985, mx = Math.max(...vals) * 1.015;
    const X = i => (i / (n - 1)) * (W - padR), Y = v => 8 + (1 - (v - mn) / (mx - mn || 1)) * (H - padB - 8);
    const line = (arr, off) => arr.map((b, i) => `${i ? "L" : "M"}${X(i + off).toFixed(1)} ${Y(b[1]).toFixed(1)}`).join(" ");
    const cut = X(bars.length - 1), last = bars[bars.length - 1][1];
    const past = line(bars, 0);
    const area = past + ` L${cut} ${H - padB} L0 ${H - padB} Z`;
    const fut = future?.length ? `M${cut} ${Y(last)} ` + line(future, bars.length).replace(/^M/, "L") : "";
    const col = ret == null ? "var(--saffron)" : ret > 0 ? "var(--mint)" : "var(--terra)";
    el.innerHTML = `<svg viewBox="0 0 ${W} ${H}">
      <defs><linearGradient id="defi-area" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="rgba(123,109,255,.35)"/><stop offset="1" stop-color="rgba(123,109,255,0)"/></linearGradient>
      <linearGradient id="curtain" x1="0" x2="1"><stop offset="0" stop-color="rgba(242,179,61,.16)"/><stop offset="1" stop-color="rgba(242,179,61,.02)"/></linearGradient></defs>
      <path class="area" d="${area}"/><path class="past" d="${past}"/>
      <line class="cut" x1="${cut}" x2="${cut}" y1="0" y2="${H - padB}"/>
      <line x1="${cut}" x2="${W - padR}" y1="${Y(last)}" y2="${Y(last)}" stroke="rgba(176,184,255,.25)" stroke-dasharray="2 5"/>
      ${fut ? `<path class="future show" d="${fut}" stroke="${col}"/>` : `<rect class="curtain" x="${cut + 1}" y="0" width="${W - padR - cut - 1}" height="${H - padB}"/><text class="q" x="${(cut + W - padR) / 2}" y="${H / 2}" text-anchor="middle">?</text>`}
      <text x="${W - padR + 6}" y="${Y(last) + 4}">${fmt(last)}</text>
      <text x="0" y="${H - 4}">${esc(bars[0][0])}</text><text x="${cut - 4}" y="${H - 4}" text-anchor="end">${esc(D.c.date)}</text>
      <text x="${W - padR}" y="${H - 4}" text-anchor="end">+20 séances</text></svg>`;
    const f = el.querySelector(".future"); if (f) { const L = f.getTotalLength(); f.style.setProperty("--len", L); }
  }

  function facts(c) {
    const x = c.context || {};
    $("#defi-facts").innerHTML = [
      ["Clôture", `${fmt(c.close)} MAD`, ""],
      ["Sur 20 séances", pct(c.trend), "variation avant la date"],
      ["Tendance", x.above_sma50 ? "confirmée" : "non confirmée", x.sma50 ? `MM50 à ${fmt(x.sma50)}` : ""],
      ["Volume récent", x.rel_volume != null ? fmt(x.rel_volume) + "×" : "—", "5 séances / 20 séances"],
      ["Liquidité", x.adv_mad != null ? fmt(x.adv_mad / 1000, 0) + " k MAD" : "—", "par séance, minimum 500 k"],
    ].map(([t, v, s]) => `<div><dt>${t}</dt><dd>${v}${s ? `<small>${s}</small>` : ""}</dd></div>`).join("");
  }

  function reveal(v) {
    const r = v.result, c = D.c;
    chart(c.bars, r.future, r.return);
    const buys = ["GO", "GO SMALLER"].includes(r.verdict);
    const me = right(v), them = commRight(v);
    $("#defi-form").hidden = true;
    const box = $("#defi-reveal"); box.hidden = false;
    box.innerHTML = `
      <div class="act"><h3>1 · Le comité</h3><div class="big">${buys ? "Achat" : "Attente"} <span class="h-note">(${esc(r.verdict)})</span></div>
        <p>${(r.reasons || []).length ? r.reasons.map(esc).join("<br>") : "Raison détaillée non enregistrée dans ce rejeu."}</p>${r.committee_p_win != null ? `<p>Carbon annonçait ${fmt(r.committee_p_win * 100, 0)} % de chances d’atteindre son objectif avant le stop.</p>` : ""}</div>
      <div class="act"><h3>2 · Le marché</h3><div class="big ${r.return > 0 ? "up" : "down"}">${pct(r.return)}</div>
        <p>sur les 20 séances suivantes, dividendes compris${r.masi != null ? `, contre ${pct(r.masi)} pour le MASI` : ""}.</p></div>
      <div class="act ${me ? "right" : "wrong"}"><h3>3 · Toi</h3><div class="big">${me ? "Décision juste" : "Décision contredite"}</div>
        <p>Tu as choisi « ${esc(v.choice)} » avec ${fmt(v.probability * 100, 0)} % de confiance dans une hausse, indice : ${esc(v.clue)}.
        Le comité ${them ? "avait vu juste" : "s’est trompé"} sur ce cas. Brier : ${fmt(r.brier, 3)}.</p></div>
      ${r.debate || r.memory_risk ? `<div class="act"><h3>4 · Pour aller plus loin</h3>${r.memory_risk ? `<p>Date antérieure à la coupure supposée du modèle : il a pu « se souvenir » de la suite.</p>` : ""}
        ${r.debate ? `<details class="proof"><summary>Débat enregistré d’Argon</summary><pre>${esc(r.debate)}</pre></details>` : ""}</div>` : ""}`;
    score();
    $("#defi-next").focus({ preventScroll: true });
  }

  async function load() {
    const req = ++D.req;
    $("#defi-reveal").hidden = true; $("#defi-error").textContent = "";
    let c; try { c = await api("/api/challenge?index=" + D.index); } catch { $("#case-h").textContent = "Cas historique indisponible."; return; }
    if (req !== D.req) return;
    if (!c.available) { $("#case-h").textContent = "Aucun rejeu résolu à 20 séances."; $("#defi-form").hidden = true; $("#defi-chart").innerHTML = `<p class="empty">Lance un rejeu (tools/replay.py) pour alimenter le défi.</p>`; return; }
    D.c = c; D.index = c.index; localStorage.setItem("atlas.defi.index", c.index);
    $("#case-h").textContent = `${c.symbol} · ${c.name || ""}`;
    $("#case-sub").textContent = `Clôture du ${new Date(c.date + "T12:00:00").toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long", year: "numeric" })} · cas ${c.index + 1} sur ${c.total}`;
    facts(c);
    const v = votes()[c.id];
    if (v) { reveal(v); return; }
    chart(c.bars);
    const f = $("#defi-form"); f.reset(); f.hidden = false; updateP();
    score();
  }
  function updateP() { const p = +$("#defi-p").value; $("#defi-p-out").textContent = p + " %"; $("#defi-p-word").textContent = word(p); }
  $("#defi-p").oninput = updateP;
  $("#defi-form").onsubmit = async e => {
    e.preventDefault();
    const c = D.c; if (!c) return;
    const choice = $("#defi-form").elements.choice.value, clue = $("#defi-form").elements.clue.value, probability = +$("#defi-p").value / 100;
    if (!choice) { $("#defi-error").textContent = "Choisis d’abord : acheter ou attendre."; $("#c-buy").focus(); return; }
    const btn = $("#defi-lock"); btn.disabled = true;
    try {
      const result = await post("/api/challenge/reveal", { id: c.id, choice, probability });
      const all = votes(); all[c.id] = { choice, clue, probability, result }; localStorage.setItem(KEY, JSON.stringify(all));
      if (D.c?.id === c.id) reveal(all[c.id]);
    } catch { $("#defi-error").textContent = "Vote non enregistré. Réessaie."; }
    finally { btn.disabled = false; }
  };
  $("#defi-next").onclick = () => { D.index++; load(); };
  $("#defi-random").onclick = () => { D.index = Math.floor(Math.random() * (D.c?.total || 50)); load(); };
  addEventListener("resize", () => { if (S.page === "defi" && D.c) { const v = votes()[D.c.id]; chart(D.c.bars, v?.result.future, v?.result.return); } });
  window.DEFI = { open: () => { if (!D.c) load(); else score(); } };
})();
