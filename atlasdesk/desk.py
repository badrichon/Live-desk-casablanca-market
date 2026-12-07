"""Une commande, quatre agents IA, un verdict, pour une valeur de la Bourse de Casablanca.

atlasdesk MUT :
  0. Python : cours BVC (MAD), indicateurs, volatilité prévue (EWMA / TimesFM), actualités marocaines en français
  1. Neon (thèse + plan de test)   2. Hydrogen (backtest local + synthèse)   3. Argon (débat)   4. Carbon (juge, ADK)
  puis règles dures Python (risque 1-2 %, achat uniquement, liquidité), lois de trading, et position cible pour la
  simulation locale (--paper). Aucun ordre réel n'est jamais envoyé.
"""
import hashlib
import json
from datetime import date, datetime, timezone
from pathlib import Path

from . import backtest, brain, bvc, data, laws, news_ma, rules
from .judge import SCHEMA as JUDGE_SCHEMA, judge
from .roles import model_for


def add_targets(v, fallback_rr=2.5):
    """Deux objectifs à partir des niveaux du juge : objectif 1 à 1R, objectif 2 = objectif du juge (ou 2,5R)."""
    try:
        e, s = float(v["entry"]), float(v["stop"])
    except (KeyError, TypeError, ValueError):
        return v
    if v.get("decision") not in ("long", "short") or e == s:
        return v
    sg, r = (1 if v["decision"] == "long" else -1), abs(e - s)
    try:
        t2 = float(v["target"])
    except (KeyError, TypeError, ValueError):
        t2 = e + sg * fallback_rr * r
    v["target_1"], v["target_2"], v["target"] = round(e + sg * r, 6), t2, t2
    return v


def sizing(plan, m, capital):
    """Taille de position et gain/risque calculés en Python. Risque = m['risk_pct'] (1-2 % selon la volatilité)."""
    try:
        e, s, t = float(plan["entry"]), float(plan["stop"]), float(plan["target"])
    except (KeyError, TypeError, ValueError):
        return {}
    k = rules.mandate()
    risk_pct = min(max(float(m.get("risk_pct", k["min_risk_pct"])), k["min_risk_pct"]), k["max_risk_pct"])
    risk_mad = capital * risk_pct / 100
    per_unit = abs(e - s)
    if not per_unit:
        return {}
    qty = risk_mad / per_unit
    return {"risk_pct": risk_pct, "risk_mad": risk_mad, "risk_per_unit": per_unit, "quantity": qty, "position_mad": qty * e,
            "position_pct_capital": qty * e / capital * 100, "reward_risk": abs(t - e) / per_unit,
            "stop_in_atr": per_unit / m["atr14"] if m.get("atr14") else None, "entry_vs_last_pct": (e / m["last_close"] - 1) * 100}


def data_pack(sym, mtxt, hydro, out_dir, stamp, plan_txt="", news_txt=""):
    """Un dossier commun à toutes les étapes, enregistré en JSON et en Markdown."""
    pack = {"symbol": sym, "neon_plan": plan_txt, "python_metrics": {"source": bvc.SOURCE.get(sym, "BVC"), "text": mtxt},
            "news": news_txt, "hydrogen": {"model": hydro.get("model"), "status": hydro["status"], "output": hydro["output"]}}
    md = (f"# Dossier {sym}\n\n## Plan de Neon\n{plan_txt}\n\n## Indicateurs Python ({bvc.SOURCE.get(sym, 'BVC')})\n```\n{mtxt}\n```\n\n"
          f"## Actualités\n{news_txt}\n\n## Hydrogen ({hydro.get('model')}, {hydro['status']})\n{hydro['output'] or '(pas de sortie)'}\n")
    out = Path(out_dir)
    (out / f"{sym}-{stamp}-datapack.json").write_text(json.dumps(pack, indent=1, ensure_ascii=False), encoding="utf-8")
    (out / f"{sym}-{stamp}-datapack.md").write_text(md, encoding="utf-8")
    return md


HYDROGEN = """Tu es Hydrogen, l'analyste quantitatif du desk (Bourse de Casablanca, MAD). Voici le backtest calculé en Python
sur les cours BVC de {name} ({sym}) et les actualités marocaines récentes. Rédige en français, en moins de 300 mots :
1) ce que disent les résultats (rendement, Sharpe, baisse maximale, nombre de trades, fenêtres walk-forward, moitié
récente contre moitié ancienne) pour chaque stratégie, comparée à l'achat-conservation et à la ligne MASI (l'indice) ;
2) si le plan de Neon est validé, fragile ou réfuté, et pourquoi ;
3) les 3 actualités les plus importantes pour le trade, avec leur date.
Recopie les chiffres tels quels ; n'en invente aucun. Rappelle les limites (peu de trades, frais de 0,65 % par ordre).

PLAN DE NEON
{plan}

BACKTEST (Python)
{bt}

{news}"""


def hydrogen(llm, sym, bars, plan, plan_txt, news_txt, dry_run=False):
    model = model_for("collector")
    bt = backtest.run(bars, plan, bench=data.benchmark_bars(bars))
    raw = bt["text"] + "\n\n" + news_txt
    stage = {"stage": "Hydrogen (backtest + actualités)", "model": model, "command": "", "stderr": "", "backtest": bt}
    if not bt.get("ok"):
        return {**stage, "status": "données insuffisantes", "output": raw}
    try:
        txt = llm.ask("hydrogen", model, "Tu es un analyste quantitatif. Tu réponds en français.",
                      HYDROGEN.format(sym=sym, name=bvc.company(sym)["name"], plan=plan_txt, bt=bt["text"], news=news_txt))
        return {**stage, "status": "dry-run" if dry_run else "ok", "evidence": txt + "\n" + bt["text"], "output": f"{txt}\n\n--- Données brutes ---\n{raw}"}
    except Exception as e:
        return {**stage, "status": "ok (sans synthèse)", "output": raw, "stderr": str(e)[:600]}


DEBATE = """Tu es Argon, un comité d'investissement en un seul passage pour la Bourse de Casablanca (MAD) : un avocat
haussier, un avocat baissier, un responsable des risques et un gérant. Valeur : {name} ({sym}).
{context}
Débattez la thèse de Neon à partir du dossier. N'utilisez que les chiffres du dossier.
Écris, en français :
BULL (haussier) : 3 arguments
BEAR (baissier) : 3 arguments
RISQUE : 3 points chiffrés. Le responsable des risques répond : qui est en face de ce trade et pourquoi, quels risques
sont rémunérés et lesquels ne le sont pas, la liquidité (montant échangé par séance en MAD) suffit-elle, et que se
passe-t-il si le cours ouvre en gap sous le stop. Il vérifie aussi la règle du desk : jamais d'achat sur la seule
qualité d'une information fondamentale si le volume et la tendance (ligne « Confirmation par le marché » du dossier)
montrent que le marché ne l'a pas encore intégrée.
PM DECISION : achat (long) ou aucune position (no trade) — la vente à découvert est impossible — taille petite / normale /
nulle, et pourquoi. Moins de 400 mots.

PLAN DE NEON
{plan}

DOSSIER
{pack}"""


def argon_debate(llm, sym, plan_txt, pack, dry_run=False):
    model = model_for("analyst")
    stage = {"stage": "Argon (comité)", "model": model, "command": ""}
    try:
        text = llm.ask("committee", model, "Tu animes un comité d'investissement. Tu réponds en français.",
                       DEBATE.format(sym=sym, name=bvc.company(sym)["name"], context=bvc.MARKET_CONTEXT, plan=plan_txt, pack=pack))
        return {**stage, "status": "dry-run" if dry_run else "ok", "output": text, "stderr": ""}
    except Exception as e:
        return {**stage, "status": "échec", "output": "", "stderr": str(e)[:600]}


def classify(m, as_of=None, unchanged=False, news_trigger=False):
    """Sélection du travail à effectuer, à partir des seules données disponibles à la date."""
    liquid, liq_txt = rules.liquidity(m)
    age = ((as_of or date.today()) - date.fromisoformat(m["date"])).days
    reason, route = "", "comité"
    if not as_of and Path(rules.mandate()["kill_switch_file"]).exists():
        reason, route = "Arrêt d’urgence actif", "bloqué"
    elif age > laws.mandate()["max_data_age_days"] or age < 0:
        reason, route = f"Cours du {m['date']} · âge {age} jours", "données périmées"
    elif not liquid:
        reason, route = liq_txt, "bloqué"
    elif unchanged:
        reason, route = "Même dossier que lors de la dernière évaluation.", "inchangé"
    elif not m.get("market_confirms"):
        route = "lecture" if news_trigger else "veille"
        reason = "La tendance et le volume ne confirment pas ensemble."
    return route, reason, liq_txt


def run(llm, sym, out_dir, capital=100_000, dry_run=False, only=None, deep=False, fast=False, on_step=None,
        bars=None, as_of=None, use_news=True, journal=None, use_fundamentals=True, adaptive=False, news_trigger=False):
    """on_step(agent, statut, texte) est appelé après chaque étape (console du tableau de bord).
    Rejeu historique : bars = cours coupés à la date as_of (date), use_news=False, journal = journal du rejeu.
    Les lois de trading et l'historique des décisions sont alors évalués à as_of, sans voir le futur."""
    step = on_step or (lambda *a: None)
    sym = sym.upper()
    stamp = as_of.strftime("%Y%m%d") + "-replay" if as_of else datetime.now().strftime("%Y%m%d-%H%M")
    bars = bars if bars is not None else data.daily_bars(sym, days=500)
    bars = bars[-500:]
    m = data.metrics(bars)
    mtxt = data.fmt_metrics(m)
    step("Python", "ok", f"{len(bars)} séances BVC ({bvc.SOURCE.get(sym, '')}) ; volatilité prévue {m['vol_forecast_ann']:.1%} "
                         f"({m['vol_model']}) ; risque {m['risk_pct']:.2f} %")
    if use_news:
        try:
            items, notes = news_ma.collect(sym)
            news_txt = news_ma.as_text(sym, items, notes)
        except Exception as e:
            items, news_txt = [], f"Actualités indisponibles : {str(e)[:200]}"
    else:
        items, news_txt = [], ("Actualités désactivées pour ce rejeu historique (les flux ne contiennent que des articles "
                               "récents, qui révéleraient le futur). Analyse sur les cours seulement.")
    step("Actualités", "ok", f"{len(items)} articles retenus")
    if not as_of:   # l'œil humain : annotations du superviseur (jamais en rejeu, elles datent d'aujourd'hui)
        from . import human
        hc = human.context(sym)
        if hc:
            news_txt = hc + "\n\n" + news_txt
            step("Superviseur", "ok", hc[:300])
    if use_fundamentals:
        from . import fundamentals
        fund_txt = fundamentals.latest(sym, as_of=as_of)   # en rejeu : seulement les communiqués publiés avant as_of
        news_txt = fund_txt + "\n\n" + news_txt
        step("Fondamentaux", "ok", fund_txt.split("\n")[1][:200] if "\n---" in fund_txt else fund_txt[:200])
    fingerprint = hashlib.sha256(json.dumps([bars, news_txt, rules.mandate(), laws.mandate(), capital],
                                              default=str, ensure_ascii=False).encode()).hexdigest()
    generated = f"{as_of.isoformat()} 15:30 UTC" if as_of else datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    common = dict(symbol=sym, name=bvc.company(sym)["name"], source=bvc.SOURCE.get(sym, ""), generated=generated,
                  metrics=m, metrics_txt=mtxt, news=items, fingerprint=fingerprint)
    previous = Path(out_dir) / f"{sym}-latest.run.json"
    prior = json.loads(previous.read_text(encoding="utf-8")) if adaptive and not as_of and previous.exists() else {}
    unchanged = prior.get("fingerprint") == fingerprint and prior.get("route") not in (
        "indisponible", "bloqué", "données périmées", "budget épuisé")
    previous_urls = {item.get("url") for item in prior.get("news", [])}
    new_article = bool(prior) and any(item.get("url") and item["url"] not in previous_urls for item in items)
    route, reason, liq_txt = classify(m, as_of, unchanged, bool(items) and (news_trigger or new_article))
    budget = getattr(llm, "max_calls", None)
    if adaptive and route in ("lecture", "comité") and budget is not None and budget < (1 if route == "lecture" else 4):
        reason, route = "Budget Gemini insuffisant pour cette analyse.", "budget épuisé"
    if adaptive and route != "comité":
        stages = []
        if route == "lecture":
            try:
                brief = llm.ask("lecture", model_for("collector"), "Résume en français les faits datés et leur incertitude. Cite les sources. 80 mots maximum.",
                                f"{sym} · {news_txt[:3500]}")
                stages.append(dict(stage="Lecture des actualités", status="ok", model=model_for("collector"), output=brief))
            except Exception:
                route, reason = "indisponible", "La lecture Gemini a échoué."
        step("Radar", route, reason)
        return {**common, "route": route, "proposed_route": route, "final": route.upper(), "order": None, "calc": {}, "judge": {},
                "judge_engine": "non sollicité", "liquidity": liq_txt, "stages": stages, "plan_txt": reason,
                "rules": {"verdict": route, "reasons": [reason]}, "laws": {"results": []}}
    todo = [("hydrogen" if x == "vibe" else x) for x in (only or ["brain", "hydrogen", "committee"])]
    st = []
    # 1. Neon : thèse + plan de test
    if "brain" in todo:
        plan, brain_stage = brain.think(llm, sym, mtxt, dry_run, news=news_txt, source=bvc.SOURCE.get(sym, "BVC"))
        st.append(brain_stage)
        step("Neon", brain_stage["status"], brain.plan_text(plan) if brain_stage["status"] == "ok" else brain_stage.get("stderr", ""))
    else:
        plan = dict(brain.DEFAULT_PLAN)
    ptxt = brain.plan_text(plan)
    # 2. Hydrogen : backtest local du plan + synthèse
    hydro = hydrogen(llm, sym, bars, plan, ptxt, news_txt, dry_run) if "hydrogen" in todo else \
        {"stage": "Hydrogen", "status": "non lancé", "output": "", "model": "", "backtest": {}}
    if "hydrogen" in todo:
        st.append({k: v for k, v in hydro.items() if k != "backtest"})
        step("Hydrogen", hydro["status"], hydro["output"])
    data_pack(sym, mtxt, hydro, out_dir, stamp, ptxt, news_txt)
    # 3. Argon : débat
    evidence = "\n\n".join((mtxt, hydro.get("backtest", {}).get("text", ""), news_txt,
                            hydro.get("output", "").partition("\n\n--- Données brutes ---")[0] if hydro["status"] == "ok" else ""))
    com = argon_debate(llm, sym, ptxt, evidence, dry_run) if "committee" in todo else None
    if com:
        st.append(com)
        step("Argon", com["status"], com["output"] or com.get("stderr", ""))
    # 4. Carbon : juge
    mand = rules.mandate()
    try:
        verdict, engine = judge(llm, sym, mtxt, st, mand, dry_run)
    except Exception as e:
        verdict, engine = {"verdict": "NO-GO", "decision": "no trade", "reasons": [f"le juge a échoué : {str(e)[:300]}"]}, "échec"
    verdict = {k: x for k, x in verdict.items() if k in JUDGE_SCHEMA["properties"]}  # limites gelées
    verdict = add_targets(verdict)
    calc = sizing(verdict, m, capital)
    rv, rreasons, factor = rules.check(verdict, calc, capital, m=m)
    if calc and factor < 1:
        for k in ("quantity", "position_mad", "position_pct_capital"):
            calc[k] *= factor
    final = rules.combine(rv, verdict.get("verdict", "NO-GO"))
    com_txt = com["output"] if com and com["status"] == "ok" and com.get("output") else None
    hist = None
    jpath = Path(journal) if journal else Path(out_dir) / "journal.csv"
    try:
        from . import score
        if jpath.exists():
            # décisions notées sur les cours BRUTS (l'entrée et le stop du journal sont des prix réels)
            if as_of:   # rejeu : seules les décisions et les séances antérieures à as_of comptent
                cut = lambda s: [b for b in data.raw_bars(s) if b[0] <= as_of.isoformat()]
                cs = [c for c in score.resolve_all(jpath, cut) if c["date"] < as_of]
            else:
                cs = score.resolve_all(jpath, data.raw_bars)
            hist = score.history(cs)
    except Exception:
        hist = None
    lv, lres, lfactor, lnums = laws.check(verdict, calc, m, capital, sym, today=as_of, committee_text=com_txt,
                                          plan_direction=plan.get("direction"), backtest_text=hydro.get("output", ""), history=hist)
    if calc and lfactor < 1:
        for k in ("quantity", "position_mad", "position_pct_capital"):
            calc[k] *= lfactor
    final = laws.combine(final, lv)
    liq_ok, liq_txt = rules.liquidity(m)
    step("Carbon", engine, f"Verdict {final} ({verdict.get('decision', 'n/d')}) ; filtre de liquidité : {liq_txt} ; "
                           + " | ".join(str(x) for x in (verdict.get("reasons") or [])[:4]))
    order = None
    if final in ("GO", "GO SMALLER") and calc and verdict.get("decision") == "long":
        order = {"symbol": sym, "side": "buy", "qty": round(calc["quantity"], 6), "currency": "MAD",
                 "entry": float(verdict["entry"]), "stop": float(verdict["stop"]), "target_1": verdict["target_1"],
                 "target_2": verdict["target_2"], "target": verdict["target_2"], "verdict": final}
    if not dry_run and order and (len(st) != 3 or any(s["status"] != "ok" for s in st)):
        engine = "échec"
        verdict["reasons"] = ["Comité incomplet : aucune position proposée."]
    if engine == "échec":
        final, order = "INDISPONIBLE", None
    return {**common, "route": "indisponible" if engine == "échec" else "comité", "proposed_route": route, "plan_txt": ptxt, "symbol": sym, "name": bvc.company(sym)["name"], "source": bvc.SOURCE.get(sym, ""), "liquidity": liq_txt,
            "generated": f"{as_of.isoformat()} 15:30 UTC" if as_of else datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "as_of": as_of.isoformat() if as_of else None, "metrics_txt": mtxt, "metrics": m,
            "news": items, "stages": st, "judge": verdict, "judge_engine": engine, "calc": calc,
            "rules": {"verdict": rv, "reasons": rreasons, "size_factor": factor},
            "laws": {"verdict": lv, "results": lres, "size_factor": lfactor, "numbers": lnums}, "final": final, "order": order}


def save_run(r, out_dir, dry_run=False):
    """Dernière analyse en JSON (reports/<TICKER>-latest.run.json), lue par le tableau de bord."""
    keep = {k: r.get(k) for k in ("symbol", "name", "source", "generated", "final", "judge", "judge_engine", "calc", "order",
                                  "rules", "laws", "route", "proposed_route", "fingerprint", "usage", "plan_txt", "news", "liquidity", "metrics_txt")}
    keep["stages"] = [{k: s.get(k) for k in ("stage", "model", "status", "output", "stderr")} for s in r.get("stages", [])]
    keep["metrics"] = {k: v for k, v in (r.get("metrics") or {}).items() if isinstance(v, (int, float, str))}
    keep["dry_run"] = dry_run
    p = Path(out_dir) / f"{r['symbol']}-latest{'-dryrun' if dry_run else ''}.run.json"   # un dry-run n'écrase pas l'analyse réelle
    serialized = json.dumps(keep, indent=1, ensure_ascii=False, default=str)
    def write_snapshot(path):
        from tempfile import NamedTemporaryFile
        with NamedTemporaryFile("w", dir=path.parent, delete=False, encoding="utf-8") as tmp:
            tmp.write(serialized)
        Path(tmp.name).replace(path)
    valid = Path(out_dir) / f"{r['symbol']}-valid.run.json"
    if not dry_run and p.exists() and not valid.exists():
        prior = json.loads(p.read_text(encoding="utf-8"))
        if prior.get("judge_engine") not in (None, "échec", "non sollicité") and prior.get("judge", {}).get("decision"):
            valid.write_text(json.dumps(prior, ensure_ascii=False), encoding="utf-8")
    if not dry_run and r.get("route") == "comité":
        write_snapshot(valid)
    write_snapshot(p)
    return p


def laws_table(r):
    rows = (r.get("laws") or {}).get("results") or []
    if not rows:
        return "- (non vérifié)"
    icon = {"pass": "OK", "cut": "TAILLE RÉDUITE", "fail": "ÉCHEC"}
    return "\n".join(f"- {icon[x['status']]} · {x['name']} : {x['detail']} ({x['source']})" for x in rows)


CALC_LABELS = {"risk_pct": "risque (% du capital)", "risk_mad": "risque (MAD)", "risk_per_unit": "risque par action (MAD)",
               "quantity": "quantité (actions)", "position_mad": "position (MAD)", "position_pct_capital": "position (% du capital)",
               "reward_risk": "gain/risque (objectif 2)", "stop_in_atr": "distance du stop (ATR)", "entry_vs_last_pct": "entrée vs dernier cours (%)"}


def report_md(r, usage_table):
    b = lambda xs: "\n".join(f"- {x}" for x in (xs or [])) or "- (aucun)"
    j = r["judge"]
    fmt = lambda v: f"{v:,.2f}".replace(",", " ")
    calc = "\n".join(f"- {CALC_LABELS.get(k, k)} : {fmt(v)}" for k, v in r["calc"].items() if isinstance(v, (int, float))) or "- niveaux incomplets"
    sec = []
    for s in r["stages"]:
        sec.append(f"""### {s['stage']} · {s.get('model', '')} · {s['status']}

```
{(s['output'] or s.get('stderr') or '(pas de sortie)')[:8000]}
```""")
    return f"""# {r.get('name', r['symbol'])} ({r['symbol']}) · Bourse de Casablanca · atlasdesk

{r['generated']}. Recherche et simulation uniquement, en MAD. Ce n'est pas un conseil en investissement. Aucun ordre réel.
Source des cours : {r.get('source') or 'n/d'}.

## Verdict final : **{r['final']}**
Règles dures (Python) : **{r['rules']['verdict']}**
{b(r['rules']['reasons'])}

Lois de trading (Python) : **{(r.get('laws') or {}).get('verdict', 'n/d')}**
{laws_table(r)}

Juge Carbon ({model_for('judge')}, {r['judge_engine']}) : **{j.get('verdict', 'n/d')}**, {j.get('decision', 'n/d')} · entrée {j.get('entry')} · stop {j.get('stop')} · objectif 1 {j.get('target_1')} · objectif 2 {j.get('target_2')} MAD
{b(j.get('reasons'))}

Désaccords entre agents :
{b(j.get('conflicts'))}

Calculé en Python :
{calc}

## Position cible (entrée de `--paper`, simulation locale)
```
{json.dumps(r['order'], indent=1, ensure_ascii=False) if r['order'] else 'aucune : verdict ' + r['final']}
```

## Thèse et plan de test de Neon
{r['plan_txt']}

## Ce que chaque agent a dit (dans l'ordre)
""" + "\n\n".join(sec) + f"""

## Indicateurs (Python)
```
{r['metrics_txt']}
```

## Coût des appels Gemini
{usage_table}

Prix indicatifs par million de jetons (voir roles.py) : estimation seulement, à vérifier sur ai.google.dev/pricing.
"""
