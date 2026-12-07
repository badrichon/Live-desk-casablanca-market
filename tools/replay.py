"""Rejeu historique : rejoue l'analyse complète à des dates passées pour mesurer le système.

Pour chaque valeur de la watchlist qui a un fichier dans data/bvc/, et pour un lundi sur deux :
  - les cours sont coupés à la date (aucune séance postérieure n'est visible, TimesFM compris) ;
  - pas d'actualités : les flux ne contiennent que des articles récents, qui révéleraient le futur ;
  - les lois de trading et l'historique des décisions sont évalués à la date (journal du rejeu uniquement) ;
  - la décision est écrite dans reports/journal_replay.csv, puis notée par score.py avec les séances suivantes.
Le rapport (reports/replay-report.md) donne aussi le rendement réel des 20 séances suivantes pour CHAQUE verdict,
NO-GO compris, et signale le risque de mémoire du modèle.

Coût : environ 4 appels Gemini par analyse (Neon, Hydrogen, Argon, Carbon). Les réponses déjà obtenues sont en cache
(.gd_cache) : relancer le rejeu ne les repaye pas, et les analyses déjà faites sont sautées (reprise possible).

Usage :
  .venv\\Scripts\\python.exe tools\\replay.py --dry-run                 tout le pipeline, aucun appel Gemini
  .venv\\Scripts\\python.exe tools\\replay.py --max-calls 40            au plus 40 appels Gemini, puis arrêt propre
  .venv\\Scripts\\python.exe tools\\replay.py --symbols MUT --start 2026-01-01
  .venv\\Scripts\\python.exe tools\\replay.py --reset                   repart d'un journal vide
Modèles : gemini-flash-latest pour les 4 agents (sauf --keep-models, qui garde ceux de .env).
"""
import argparse
import csv
import json
import os
import sys
import time
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

CALLS_PER_RUN = 4
FLASH = "gemini-flash-latest"
DETAIL_COLS = ["as_of", "symbol", "final", "judge", "decision", "p_win", "entry", "stop", "target_1", "close", "fwd_20d",
               "model_cutoff", "memory_risk", "gemini_calls", "dry_run", "masi_fwd_20d", "blocked_by", "engine", "pipeline", "tokens", "seconds", "qty", "target_2"]


def pipeline_version():
    """Empreinte du code de décision : deux rejeux ne se mélangent que s'ils ont la même version."""
    import hashlib
    h = hashlib.sha1()
    for f in sorted((ROOT / "atlasdesk").glob("*.py")):
        h.update(f.read_bytes())
    return h.hexdigest()[:8]


def blocked_by(r):
    """Règles dures et lois qui ont bloqué ou réduit la décision (pour les statistiques de blocage)."""
    out = []
    rv = r.get("rules") or {}
    if rv.get("verdict") == "NO-GO" or r.get("route") not in (None, "comité"):
        out += ["règle:" + x.split(" :")[0].split(" (")[0][:40] for x in rv.get("reasons", [])]
    for x in (r.get("laws") or {}).get("results", []):
        if x["status"] != "pass":
            out.append(f"loi:{x['law']}={x['status']}")
    return " | ".join(out)


def biweekly_mondays(first, last):
    d = first + timedelta(days=(7 - first.weekday()) % 7)
    out = []
    while d <= last:
        out.append(d)
        d += timedelta(days=14)
    return out


def read_details(p):
    if not p.exists():
        return []
    with p.open(encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def append_detail(p, row):
    if p.exists():   # ancien en-tête (colonnes ajoutées depuis) : migration sans perte
        with p.open(encoding="utf-8") as fh:
            head = fh.readline().strip().split(",")
        if head != DETAIL_COLS:
            rows = read_details(p)
            with p.open("w", newline="", encoding="utf-8") as fh:
                w = csv.DictWriter(fh, fieldnames=DETAIL_COLS, extrasaction="ignore")
                w.writeheader()
                w.writerows(rows)
    new = not p.exists()
    with p.open("a", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=DETAIL_COLS)
        if new:
            w.writeheader()
        w.writerow(row)


def real_calls(usage_rows):
    return sum(1 for r in usage_rows if "cached" not in r[0] and "dry-run" not in r[0])


def report(out, details, journal, all_bars, cutoff, used, limit_hit, name="replay-report.md"):
    from atlasdesk import score
    cs = score.resolve_all(journal, lambda s: all_bars[s])
    h = score.history(cs)
    pct = lambda v: "n/d" if v is None else f"{v * 100:+.2f} %"
    lines = ["# Rejeu historique · Bourse de Casablanca", "",
             f"Généré le {date.today().isoformat()}. {len(details)} analyses rejouées sur "
             f"{len({d['symbol'] for d in details})} valeur(s), du {min(d['as_of'] for d in details)} au "
             f"{max(d['as_of'] for d in details)}. Appels Gemini réels pendant cette exécution : {used}"
             + (" (limite atteinte, rejeu incomplet : relancez pour continuer)." if limit_hit else "."), "",
             "Méthode : cours coupés à chaque date, pas d'actualités, lois et historique évalués à la date. "
             "Recherche uniquement : ce n'est pas un conseil en investissement.", ""]
    dry = [d for d in details if d.get("dry_run") == "1"]
    if dry:
        lines += [f"> {len(dry)} analyse(s) en --dry-run : les agents n'ont pas été appelés, leurs verdicts (NO-GO) "
                  "ne mesurent rien. Seuls les rejeux réels comptent pour le score.", ""]
    lines += ["## Score des décisions GO (score.py)", "```", score.report(journal, lambda s: all_bars[s]), "```", ""]
    lines += ["## Rendement réel des 20 séances suivantes, par verdict", "",
              "| Verdict | Analyses | Avec recul de 20 séances | Rendement moyen | Médian | Part > 0 |", "|---|---|---|---|---|---|"]
    for v in dict.fromkeys(["GO", "GO SMALLER", "NO-GO", *(d["final"] for d in details)]):
        g = [d for d in details if d["final"] == v]
        f = sorted(float(d["fwd_20d"]) for d in g if d["fwd_20d"] not in ("", None))
        if not g:
            continue
        lines.append(f"| {v} | {len(g)} | {len(f)} | {pct(sum(f) / len(f) if f else None)} | "
                     f"{pct(f[len(f) // 2] if f else None)} | {(sum(x > 0 for x in f) / len(f) * 100):.0f} % |" if f else
                     f"| {v} | {len(g)} | 0 | n/d | n/d | n/d |")
    lines += ["", "Lecture : si les NO-GO ont un rendement moyen proche ou supérieur aux GO, le filtre n'apporte rien.", ""]
    before = [d for d in details if d["memory_risk"] == "1"]
    lines += ["## Risque de mémoire du modèle", "",
              f"Date de coupure supposée des connaissances du modèle : **{cutoff}** (réglage GD_JS_MODEL_CUTOFF, à vérifier : "
              "Google ne publie pas toujours la date exacte pour les alias « latest »).",
              f"{len(before)} analyse(s) sur {len(details)} portent sur une date ANTÉRIEURE à cette coupure. Pour celles-ci, "
              "le modèle a pu lire dans ses données d'entraînement ce qui s'est passé ensuite (cours, résultats, "
              "actualités de la société) : leurs bons résultats peuvent venir de la mémoire et non du raisonnement.",
              "Seules les analyses postérieures à la coupure mesurent vraiment le système. La loi « memory » réduit déjà "
              "la taille des positions dans ce cas.", ""]
    for label, grp in (("avant la coupure", before), ("après la coupure", [d for d in details if d["memory_risk"] != "1"])):
        f = [float(d["fwd_20d"]) for d in grp if d["fwd_20d"] not in ("", None)]
        go = [d for d in grp if d["final"] in ("GO", "GO SMALLER")]
        lines.append(f"- {label} : {len(grp)} analyses, {len(go)} GO, rendement moyen à 20 séances de toutes les analyses "
                     f"{pct(sum(f) / len(f) if f else None)}")
    lines += ["", "## Détail", "", "| Date | Valeur | Verdict | Décision | p_win | Cours | 20 séances après | Mémoire ? |",
              "|---|---|---|---|---|---|---|---|"]
    for d in sorted(details, key=lambda d: (d["as_of"], d["symbol"])):
        fwd = pct(float(d["fwd_20d"])) if d["fwd_20d"] not in ("", None) else "en cours"
        lines.append(f"| {d['as_of']} | {d['symbol']} | {d['final']} | {d['decision'] or '-'} | {d['p_win'] or '-'} | "
                     f"{float(d['close']):.2f} | {fwd} | {'oui' if d['memory_risk'] == '1' else 'non'} |")
    (out / name).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return h


def main(argv=None):
    ap = argparse.ArgumentParser(description="Rejeu historique de l'analyse sur la watchlist BVC.")
    ap.add_argument("--symbols", help="tickers séparés par des virgules (défaut : watchlist avec un fichier de cours)")
    ap.add_argument("--start", type=date.fromisoformat, help="première date (AAAA-MM-JJ)")
    ap.add_argument("--end", type=date.fromisoformat, help="dernière date (AAAA-MM-JJ)")
    ap.add_argument("--min-bars", type=int, default=250, help="séances d'historique minimum avant la première date")
    ap.add_argument("--max-calls", type=int, default=60, help="plafond d'appels Gemini réels pour cette exécution")
    ap.add_argument("--dry-run", action="store_true", help="aucun appel Gemini (vérifie le pipeline)")
    ap.add_argument("--reset", action="store_true", help="efface le journal et le détail du rejeu avant de commencer")
    ap.add_argument("--keep-models", action="store_true", help="garde les modèles de .env au lieu de gemini-flash-latest")
    ap.add_argument("--engine", choices=["agents", "baseline", "adaptatif"], default="agents",
                    help="agents : les 4 agents IA ; baseline : règles seules, sans modèle (gratuit)")
    args = ap.parse_args(argv)

    from atlasdesk import lock
    try:
        lock.acquire(f"replay-{args.engine}{'-dryrun' if args.dry_run else ''}")
    except lock.Busy as e:
        raise SystemExit(str(e))
    from atlasdesk.cli import load_env
    load_env(str(ROOT / ".env"))
    if not args.keep_models:
        for role in ("STRATEGIST", "COLLECTOR", "ANALYST", "JUDGE"):
            os.environ[f"GD_MODEL_{role}"] = FLASH
    from atlasdesk import baseline, bvc, data, desk, laws
    from atlasdesk.certs import env as ca_env
    from atlasdesk.llm import Gemini
    for k, v in ca_env().items():
        os.environ.setdefault(k, v)

    out = ROOT / "reports"
    rdir = out / ("replay_adaptatif" if args.engine == "adaptatif" else "replay")
    if args.dry_run and args.engine != "baseline":
        rdir = rdir.with_name(rdir.name + "_dryrun")
    rdir.mkdir(parents=True, exist_ok=True)
    sfx = "_dryrun" if args.dry_run else ""   # un dry-run ne doit jamais compter comme une analyse faite
    if args.engine == "adaptatif":
        sfx = "_adaptatif" + sfx
    if args.engine == "baseline":
        sfx, args.dry_run = "_baseline", False
    journal, detail = out / f"journal_replay{sfx}.csv", out / f"replay_details{sfx}.csv"
    if args.reset:
        for p in (journal, detail):
            p.unlink(missing_ok=True)
    syms = [s.strip().upper() for s in args.symbols.split(",")] if args.symbols else [s for s in bvc.WATCHLIST if bvc.local_file(s)]
    if not syms:
        raise SystemExit("Aucun fichier de cours dans data/bvc/ : rien à rejouer.")
    all_bars = {s: bvc.daily_bars(s, 5000, adjust=False) for s in syms}   # bruts : coupure, puis ajustement à la date
    adj_bars = {s: bvc.daily_bars(s, 5000, adjust=True) for s in syms}    # ajustés : rendement total à 20 séances
    cutoff = date.fromisoformat(laws.mandate()["model_cutoff"])
    masi = bvc.daily_bars("MASI", 5000) if bvc.local_file("MASI") else []
    masi_idx = {b[0]: k for k, b in enumerate(masi)}
    version = pipeline_version()
    done = {(d["as_of"], d["symbol"]) for d in read_details(detail)}

    # calendrier : un lundi sur deux, ordre chronologique toutes valeurs confondues (l'historique se construit comme en vrai)
    jobs = []
    for s, bars in all_bars.items():
        if len(bars) <= args.min_bars:
            print(f"{s} : {len(bars)} séances seulement (< {args.min_bars}), ignorée")
            continue
        first = max(date.fromisoformat(bars[args.min_bars][0]), args.start or date.min)
        last = min(date.fromisoformat(bars[-1][0]), args.end or date.max)
        jobs += [(d, s) for d in biweekly_mondays(first, last) if (d.isoformat(), s) not in done]
    jobs.sort()
    print(f"{len(jobs)} analyses à rejouer ({len(done)} déjà faites) · {', '.join(syms)} · "
          f"{'DRY-RUN' if args.dry_run else f'max {args.max_calls} appels Gemini'} · ~{CALLS_PER_RUN} appels par analyse")

    used, limit_hit, t0 = 0, False, time.time()
    for i, (d, s) in enumerate(jobs, 1):
        if args.engine == "agents" and not args.dry_run and used + CALLS_PER_RUN > args.max_calls:
            limit_hit = True
            print(f"Limite de {args.max_calls} appels atteinte ({used} utilisés) : arrêt. Relancez pour continuer.")
            break
        analysis_started = time.monotonic()
        tokens = 0
        bars = all_bars[s]
        cut = [b for b in bars if b[0] <= d.isoformat()]
        seen = bvc.adjust_tuples(cut, s)      # seuls les dividendes déjà détachés à la date sont appliqués
        if args.engine == "baseline":
            r = baseline.decide(data.metrics(seen))
            r.update(symbol=s, generated=f"{d.isoformat()} 15:30 UTC")
            if r["order"]:
                r["order"]["symbol"] = s
            n = 0
        else:
            llm = Gemini(dry_run=args.dry_run, max_calls=args.max_calls - used)
            try:
                r = desk.run(llm, s, rdir, capital=100_000, dry_run=args.dry_run, bars=seen, as_of=d, use_news=False, journal=journal, adaptive=args.engine == "adaptatif")
            except (Exception, SystemExit) as e:
                print(f"[{i}/{len(jobs)}] {d} {s} : échec ({str(e)[:120]})")
                continue
            if r.get("route") == "budget épuisé":
                print(f"{d} {s} : comité reporté, budget insuffisant")
                limit_hit = True
                continue
            bad = [st["stage"] for st in r["stages"] if str(st["status"]).startswith(("échec", "quota"))]
            if (bad or r["judge_engine"] == "échec") and not args.dry_run:
                why = next((st.get("stderr", "") for st in r["stages"] if st["stage"] in bad), "") or str((r["judge"] or {}).get("reasons"))
                print(f"[{i}/{len(jobs)}] {d} {s} : un agent a échoué ({', '.join(bad) or 'Carbon'} : {why[:160]}). "
                      "Arrêt sans rien enregistrer (une panne n'est pas un NO-GO). Relancez plus tard.")
                used += llm.usage.attempts
                limit_hit = True
                break
            n = llm.usage.attempts
            events = llm.usage.events
            tokens = (sum(e["input"] + e["output"] for e in events)
                      if all(e["input"] is not None and e["output"] is not None for e in events) else "")
        if args.engine != "baseline" and not args.dry_run:
            debate = next((st["output"] for st in r["stages"] if st["stage"].startswith("Argon")), "")
            (rdir / f"{s}-{d:%Y%m%d}-replay-committee.json").write_text(json.dumps({"argument": debate}, ensure_ascii=False), encoding="utf-8")
        used += n
        laws.journal(journal, r)
        k = len(cut) - 1
        ab = adj_bars[s]   # rendement total (dividendes compris) des 20 séances suivantes
        fwd = ab[k + 20][4] / ab[k][4] - 1 if k + 20 < len(ab) and ab[k][0] == cut[-1][0] else None
        mk = masi_idx.get(cut[-1][0])
        mfwd = masi[mk + 20][4] / masi[mk][4] - 1 if mk is not None and mk + 20 < len(masi) else None
        j = r["judge"]
        append_detail(detail, {"as_of": d.isoformat(), "symbol": s, "final": r["final"], "judge": j.get("verdict"),
                               "decision": j.get("decision"), "p_win": j.get("p_win"), "entry": j.get("entry"),
                               "stop": j.get("stop"), "target_1": j.get("target_1"), "close": cut[-1][4],
                               "fwd_20d": "" if fwd is None else f"{fwd:.5f}", "model_cutoff": cutoff.isoformat(),
                               "memory_risk": "1" if d < cutoff else "0", "gemini_calls": n, "dry_run": "1" if args.dry_run else "0",
                               "masi_fwd_20d": "" if mfwd is None else f"{mfwd:.5f}", "blocked_by": blocked_by(r),
                               "engine": args.engine, "pipeline": version, "tokens": tokens,
                               "seconds": round(time.monotonic() - analysis_started, 2),
                               "qty": (r.get("order") or {}).get("qty"), "target_2": j.get("target_2")})
        print(f"[{i}/{len(jobs)}] {d} {s} : {r['final']:10s} appels {n} (total {used}) · {time.time() - t0:.0f} s")

    details = read_details(detail)
    if details:
        report(out, details, journal, all_bars, cutoff, used, limit_hit, name=f"replay-report{sfx.replace('_', '-')}.md")
        print(f"Rapport : {out / ('replay-report' + sfx.replace('_', '-') + '.md')}  ·  journal : {journal}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
