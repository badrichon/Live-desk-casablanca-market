let workshopCase = null;
let workshopIndex = 0;
let workshopRequest = 0;
const votesKey = "atlasdesk.challenge.v1";

function workshopVotes() {
  try { return JSON.parse(localStorage.getItem(votesKey)) || {}; }
  catch { return {}; }
}

async function loadDecision(symbol) {
  const box = $("#decision-card");
  box.textContent = "Chargement…";
  try {
    const d = await api("/api/decision/" + encodeURIComponent(symbol));
    if (symbol !== S.symbol) return;
    if (!d.title) throw new Error();
    const evidence = (d.evidence || []).map(e => '<details><summary>' + esc(e.name) + ' · ' + esc(e.status) +
      '</summary><pre>' + esc(e.text) + '</pre></details>').join("");
    const usage = d.usage;
    const cost = usage ? '<details><summary>Consommation · ' + esc(usage.attempts) +
      ' tentative(s)</summary>' + usage.events.map(e => '<p>' + esc(e.role) + ' · ' + esc(e.status) + ' · ' +
      esc(e.model) + ' · entrée ' + esc(e.input ?? "n/d") + ' · sortie ' + esc(e.output ?? "n/d") +
      ' dont réflexion ' + esc(e.thoughts ?? "n/d") + ' · ' + esc(e.seconds) + ' s</p>').join("") + '</details>' : "";
    const line = v => v ? '<p>' + esc(v) + '</p>' : '';
    box.innerHTML = '<strong>' + esc(symbol + " · " + d.title) + '</strong>' + line(d.reason) +
      line(d.date && "Analyse du " + d.date) + line(d.session && "Dernière séance : " + d.session) +
      line(d.date && (d.submitted ? "Position fictive proposée" : "Aucun nouvel achat proposé")) +
      line(d.liquidity) + line(d.invalidation && "À réexaminer si : " + d.invalidation) +
      line(d.last_valid && d.last_valid !== d.date && "Dernier verdict valide : " + d.last_verdict + " · " + d.last_valid) +
      evidence + (d.articles?.length ? '<details><summary>Sources marocaines · ' + d.articles.length + '</summary>' +
        d.articles.map(a => '<p><a target="_blank" rel="noopener noreferrer" href="' + esc(a.url) + '">' +
          esc(a.title) + '</a> · ' + esc(a.source) + '</p>').join("") + '</details>' : '') + cost;
  } catch { if (symbol === S.symbol) box.textContent = "Dossier temporairement indisponible."; }
}

function showWorkshopVote(vote, votes) {
  const r = vote.result;
  const scores = Object.values(votes).map(v => v.result.brier);
  $("#challenge-result").innerHTML = '<strong>' + esc(vote.choice + " · " + vote.clue) + '</strong><p>Comité : ' +
    esc(r.verdict) + ' · Rendement à vingt séances : ' + pct(r.return) + '</p><p>' + esc(r.reason || "") +
    '</p><details><summary>Débat enregistré</summary><pre>' + esc(r.debate || "Débat détaillé absent de cette archive.") +
    '</pre></details><p>Brier personnel : ' + fmt(r.brier, 3) + ' · moyenne ' +
    fmt(scores.reduce((a,b) => a+b, 0) / scores.length, 3) + ' sur ' + scores.length +
    ' cas. Plus le score est proche de zéro, plus ta probabilité était précise.</p>' +
    (r.memory_risk ? '<p>Cette date présente un risque de mémoire pour le modèle.</p>' : '');
}

async function loadChallenge() {
  const request = ++workshopRequest;
  const box = $("#challenge-facts"), form = $("#challenge-form");
  form.hidden = true;
  workshopCase = null;
  $("#challenge-result").textContent = "";
  try {
    const c = await api("/api/challenge?index=" + workshopIndex);
    if (request !== workshopRequest) return;
    if (!c.available) { box.textContent = "Aucun rejeu résolu à vingt séances."; return; }
    workshopCase = c; workshopIndex = c.index;
    box.innerHTML = '<strong>' + esc(c.symbol + " · " + c.date) + '</strong><p>Clôture : ' + fmt(c.close) +
      ' MAD · Variation brute sur les vingt séances précédentes : ' + pct(c.trend) + ' · Volume : ' + fmt(c.volume,0) + ' titres</p>';
    const votes = workshopVotes();
    if (votes[c.id]) showWorkshopVote(votes[c.id], votes);
    else { form.reset(); form.hidden = false; }
  } catch { box.textContent = "Cas historique temporairement indisponible."; }
}

document.getElementById("challenge-next").onclick = () => { workshopIndex++; loadChallenge(); };
document.getElementById("challenge-form").onsubmit = async event => {
  event.preventDefault();
  const c = workshopCase;
  if (!c) return;
  const choice = $("#challenge-choice").value, clue = $("#challenge-clue").value;
  const probability = Number($("#challenge-p").value) / 100;
  const button = event.target.querySelector("button");
  button.disabled = true;
  try {
    const result = await post("/api/challenge/reveal", {id:c.id, choice, probability});
    if (result.brier == null) throw new Error();
    const votes = workshopVotes();
    votes[c.id] = {choice, clue, probability, result};
    localStorage.setItem(votesKey, JSON.stringify(votes));
    if (workshopCase?.id === c.id) { $("#challenge-form").hidden = true; showWorkshopVote(votes[c.id], votes); }
  } catch { $("#challenge-result").textContent = "Vote non enregistré. Réessaie."; }
  finally { button.disabled = false; }
};
