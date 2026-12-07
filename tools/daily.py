"""Suivi quotidien automatique (à lancer chaque soir de semaine après la clôture de la BVC).

Étapes, toutes notées dans reports/logs/daily-AAAA-MM-JJ.log :
  1. reconstruit les flux RSS (Boursenews, LeBoursier, L'Économiste) ;
  2. vérifie la fraîcheur des fichiers de cours data/bvc/<TICKER>.csv (téléchargement manuel : voir README) ;
  3. analyse chaque valeur de la watchlist qui a un fichier de cours (4 agents, gemini-flash-latest) ;
  4. ouvre dans le portefeuille fictif les positions GO validées (simulation, aucun ordre réel), puis le met à jour ;
  5. calcule le score des décisions (score.py).
Le nombre d'appels Gemini réels est compté et plafonné (--max-calls, 30 par défaut).

Usage : .venv\\Scripts\\python.exe tools\\daily.py [--dry-run] [--max-calls 30] [--no-open]
Programmation : tools\\schedule_daily.ps1 (Planificateur de tâches Windows, lundi-vendredi 16h30).
"""
import argparse
import contextlib
import io
import json
import os
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
FLASH = "gemini-flash-latest"
CALLS_PER_RUN = 4


class Tee:
    def __init__(self, *streams):
        self.streams = streams

    def write(self, s):
        for st in self.streams:
            st.write(s)
            st.flush()
        return len(s)

    def flush(self):
        for st in self.streams:
            st.flush()


def last_weekday(d):
    d -= timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


def main(argv=None):
    ap = argparse.ArgumentParser(description="Suivi quotidien de la watchlist BVC.")
    ap.add_argument("--dry-run", action="store_true", help="aucun appel Gemini")
    ap.add_argument("--max-calls", type=int, default=30, help="plafond d'appels Gemini réels pour la journée")
    ap.add_argument("--no-open", action="store_true", help="ne pas ouvrir de position fictive, seulement mettre à jour")
    ap.add_argument("--compare", action="store_true", help="comparer aussi au comité complet dans la limite du budget journalier")
    ap.add_argument("--keep-models", action="store_true", help="garder les modèles de .env au lieu de gemini-flash-latest")
    args = ap.parse_args(argv)

    os.chdir(ROOT)
    from atlasdesk import lock
    try:
        lock.acquire("daily")
    except lock.Busy as e:
        raise SystemExit(str(e))
    out = ROOT / "reports"
    logs = out / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    log = (logs / f"daily-{date.today().isoformat()}.log").open("a", encoding="utf-8")
    sys.stdout = Tee(sys.__stdout__, log)
    sys.stderr = Tee(sys.__stderr__, log)
    t0 = time.time()
    print(f"\n===== Suivi quotidien BVC · {datetime.now():%Y-%m-%d %H:%M:%S} · {'DRY-RUN' if args.dry_run else f'max {args.max_calls} appels Gemini'} =====")

    from atlasdesk.cli import analyze, load_env
    load_env(str(ROOT / ".env"))
    if not args.keep_models:
        for role in ("STRATEGIST", "COLLECTOR", "ANALYST", "JUDGE"):
            os.environ[f"GD_MODEL_{role}"] = FLASH
    from atlasdesk import bvc, data, paper_local, rss_builder, score
    from atlasdesk.certs import env as ca_env
    for k, v in ca_env().items():
        os.environ.setdefault(k, v)

    print("[1] Flux RSS")
    for msg in rss_builder.build().values():
        print("    " + msg)

    from atlasdesk import prices
    if prices.enabled():
        print("[1b] Mise à jour automatique des cours (GD_AUTO_PRICES=1, usage personnel)")
        try:
            prices.update(log=lambda m: print("  " + m))
        except Exception as e:
            print(f"    échec de la mise à jour des cours : {str(e)[:160]}")
    print("[2] Fraîcheur des cours")
    expected = last_weekday(date.today() + timedelta(days=1)) if datetime.now().hour >= 16 else last_weekday(date.today())
    syms = []
    for s in bvc.WATCHLIST:
        f = bvc.local_file(s)
        if not f:
            print(f"    {s} : pas de fichier data/bvc/{s}.csv, ignorée")
            continue
        try:
            last = data.daily_bars(s, 5)[-1][0]
        except (Exception, SystemExit) as e:
            print(f"    {s} : illisible ({str(e).splitlines()[0][:100]}), ignorée")
            continue
        stale = date.fromisoformat(last) < expected
        print(f"    {s} : dernière séance {last}" + (f"  ATTENTION : fichier pas à jour (séance attendue {expected}) : "
                                                    "la loi « données » bloquera tout achat au-delà de 4 jours" if stale else ""))
        syms.append(s)

    live_state = out / "live" / "state.json"
    if live_state.exists() and json.loads(live_state.read_text(encoding="utf-8")).get("last_full_run") == date.today().isoformat():
        print("    le moteur live a déjà lancé l'analyse du soir aujourd'hui : analyses sautées (pas de double coût)")
        syms = []
    print(f"[3] Analyses ({len(syms)} valeur(s), ~{CALLS_PER_RUN} appels chacune)")
    used, summary = 0, []
    for s in syms:
        try:
            with contextlib.redirect_stderr(io.StringIO()):   # traces verbeuses de google-adk
                r, llm, path, _ = analyze(s, out, paper_local.load_book(out)["initial_capital"], args.dry_run, adaptive=True, max_calls=args.max_calls - used)
        except (Exception, SystemExit) as e:
            print(f"    {s} : échec ({str(e).splitlines()[0][:160]})")
            continue
        n = llm.usage.attempts
        used += n
        bad = [f"{x['stage'].split(' ')[0]}={x['status']}" for x in r["stages"] if not str(x["status"]).startswith(("ok", "dry-run"))]
        print(f"    {s} : {r['final']:10s} ({n} appels) {'· ' + ', '.join(bad) if bad else ''} · {path.name}")
        summary.append((s, r))
        if not args.dry_run:
            from atlasdesk import baseline
            reference = r["final"] if r.get("route") == "comité" else None
            if args.compare and reference is None and args.max_calls - used >= CALLS_PER_RUN:
                shadow = out / "comparaison"
                shadow.mkdir(exist_ok=True)
                probe, meter, _, _ = analyze(s, shadow, paper_local.load_book(out)["initial_capital"],
                                             max_calls=args.max_calls - used)
                used += meter.usage.attempts
                if probe.get("fingerprint") == r.get("fingerprint") and probe.get("route") == "comité":
                    reference = probe["final"]
            record = {"date": r["generated"], "symbol": s, "route": r["route"], "adaptive": r["final"],
                      "full": reference, "baseline": baseline.decide(r["metrics"])["final"],
                      "calls": n, "events": llm.usage.events}
            with (logs / "comparaison.jsonl").open("a", encoding="utf-8") as file:
                file.write(json.dumps(record, ensure_ascii=False) + "\n")

    print("[4] Portefeuille fictif")
    book = paper_local.load_book(out)
    if not args.no_open and not args.dry_run:
        for s, r in summary:
            if r.get("order"):
                ok, msg = paper_local.place_order(book, r["order"])
                print("    " + msg)
    bars = {}
    for s in sorted(set(book["positions"]) | {o["symbol"] for o in book.get("orders", [])}):
        try:
            bars[s] = data.raw_bars(s, 400)   # prix réels : l'entrée et le stop de la position sont réels
        except (Exception, SystemExit):
            print(f"    {s} : cours indisponibles, position non mise à jour")
    for ev in paper_local.mark(book, bars):
        print("    " + ev)
    paper_local.save_book(out, book)
    print("    " + paper_local.summary(book).replace("\n", "\n    "))

    print("[5] Score")
    print("    " + score.report(out / "journal.csv", data.raw_bars).replace("\n", "\n    "))

    status = {"date": date.today().isoformat(), "finished": datetime.now().isoformat(timespec="seconds"),
              "gemini_calls": used, "dry_run": args.dry_run, "analyses": {s: r["final"] for s, r in summary},
              "seconds": round(time.time() - t0)}
    (logs / "last_daily.json").write_text(json.dumps(status, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"===== Terminé en {time.time() - t0:.0f} s · {used} appels Gemini réels =====")
    return 0


if __name__ == "__main__":
    sys.exit(main())
