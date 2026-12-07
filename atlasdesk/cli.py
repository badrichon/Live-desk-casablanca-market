"""atlasdesk : Bourse de Casablanca (BVC), en MAD et en français.

  atlasdesk MUT                      analyse complète (Neon, Hydrogen, Argon, Carbon) et rapport
  atlasdesk MUT --only hydrogen      seulement certaines étapes (brain, hydrogen, committee) ; Carbon juge toujours
  atlasdesk --dry-run MUT            cours + actualités + backtest réels, aucun appel Gemini
  atlasdesk MUT --paper              simulation locale : ouvre la position cible validée (100 000 MAD virtuels)
  atlasdesk paper                    met à jour le portefeuille fictif avec les derniers cours
  atlasdesk watchlist                cours et liquidité de la watchlist (MUT, MNG, TQM, HPS, AKT, IAM)
  atlasdesk rss                      reconstruit les flux RSS manquants (Boursenews, LeBoursier, L'Économiste)
  atlasdesk prices [TICKER ...]      met à jour data/bvc/ depuis l'export officiel (usage personnel)
  atlasdesk doctor                   ce qui est installé, quelles clés sont définies
  atlasdesk models                   quel modèle fait quel travail
  atlasdesk audit strategy.py --report backtest.txt
Aucun ordre réel n'est jamais envoyé : aucun connecteur de courtier n'est utilisé.
"""
import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path

from .llm import Gemini
from .roles import AGENT, PRICES, ROLES, model_for

JOBS = {"strategist": "Neon : thèse et plan de test", "collector": "Hydrogen : synthèse du backtest et des actualités",
        "analyst": "Argon : comité haussier / baissier / risque", "judge": "Carbon (ADK) : verdict final et position cible"}


def load_env(path=".env"):
    for p in (Path(path), Path(__file__).resolve().parent.parent / ".env"):
        if p.exists():
            for line in p.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    if v.strip():
                        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
            return


def doctor():
    from . import bvc
    print("Outils :")
    for mod, label in (("google.adk", "google-adk (Carbon)"), ("feedparser", "feedparser (actualités)"), ("pandas", "pandas"),
                       ("truststore", "truststore (certificats Windows)"), ("timesfm", "TimesFM (optionnel)")):
        try:
            m = __import__(mod, fromlist=["_"])
            print(f"  {label:34s} {getattr(m, '__version__', 'installé')}")
        except ImportError:
            print(f"  {label:34s} absent" + (" (EWMA utilisée)" if mod == "timesfm" else ""))
    print(f"Données BVC : dossier {bvc.DATA_DIR}")
    for s in bvc.WATCHLIST:
        f = bvc.local_file(s)
        print(f"  {s:5s} {bvc.company(s)['name']:32s} {'fichier ' + f.name if f else 'pas de fichier (Yahoo ' + s + '.CS en secours)'}")
    print("Clés (définie ou non, valeurs jamais affichées) :")
    for k in ["GEMINI_API_KEY"]:
        print(f"  {k:28s} {'définie' if os.environ.get(k) else '-'}")
    print("Courtier : aucun (simulation locale uniquement)")
    return 0


def watchlist():
    from . import bvc, data
    print(f"{'Ticker':6s} {'Société':32s} {'Date':10s} {'Cours':>10s} {'20 j':>8s} {'MAD/jour (20 j)':>16s}  Source")
    for s in bvc.WATCHLIST:
        try:
            bars = data.daily_bars(s, 300)
            m = data.metrics(bars)
            print(f"{s:6s} {bvc.company(s)['name']:32s} {m['date']:10s} {m['last_close']:10,.2f} {m['chg_20d'] * 100:+7.1f}% "
                  f"{m['avg_value_mad_20d']:16,.0f}  {bvc.SOURCE.get(s, '')}".replace(",", " "))
        except (Exception, SystemExit) as e:
            print(f"{s:6s} {bvc.company(s)['name']:32s} indisponible : {str(e).splitlines()[0][:90]}")
    return 0


def analyze(symbol, out, capital=100_000, dry_run=False, only=None, on_step=None, adaptive=False, news_trigger=False, max_calls=None):
    """Analyse complète + fichiers (rapport, dernière analyse, position cible, journal, script Pine).
    Renvoie (résultat, client Gemini, chemin du rapport, chemin du script Pine)."""
    from . import rules
    from .desk import report_md, run, save_run
    from .laws import journal
    from .pine import write as write_pine
    out = Path(out)
    out.mkdir(exist_ok=True)
    llm = Gemini(dry_run=dry_run, max_calls=max_calls)
    r = run(llm, symbol, out, capital, dry_run, only, on_step=on_step, adaptive=adaptive, news_trigger=news_trigger)
    r["usage"] = {"attempts": llm.usage.attempts, "events": llm.usage.events}
    stamp = datetime.now().strftime("%Y%m%d-%H%M") + ("-dryrun" if dry_run else "")
    path = out / f"{r['symbol']}-{stamp}.md"
    path.write_text(report_md(r, llm.usage.table()), encoding="utf-8")
    save_run(r, out, dry_run)
    (out / f"{r['symbol']}-latest{'-dryrun' if dry_run else ''}.order.json").write_text(json.dumps(
        {"order": r["order"], "final": r["final"], "generated": r["generated"], "dry_run": dry_run,
         "capital": capital, "currency": "MAD", "max_position_pct": rules.mandate()["max_position_pct"]},
        indent=1, ensure_ascii=False), encoding="utf-8")
    if not dry_run:
        journal(out / "journal.csv", r)
    return r, llm, path, write_pine(r, out, stamp)


def main(argv=None):
    load_env()
    from .certs import env as ca_env
    for k, v in ca_env().items():  # même correctif de certificats pour google-adk / httpx dans ce processus
        os.environ.setdefault(k, v)
    argv = list(sys.argv[1:] if argv is None else argv)
    ap = argparse.ArgumentParser(prog="atlasdesk",
                                 description="Bourse de Casablanca : quatre agents IA, un verdict, simulation locale en MAD.")
    ap.add_argument("--dry-run", action="store_true", help="données réelles, aucun appel Gemini (aucune clé nécessaire)")
    ap.add_argument("--out", default="reports")
    cmds = {"audit", "doctor", "models", "score", "paper", "watchlist", "rss", "prices", "radar"}
    takes_value = {"--out", "--only", "--capital", "--report"}
    first = next((a for i, a in enumerate(argv) if not a.startswith("-") and (i == 0 or argv[i - 1] not in takes_value)), None)
    if first and first not in cmds:
        ap.add_argument("symbol")
        ap.add_argument("--only", help="étapes séparées par des virgules : brain, hydrogen, committee")
        ap.add_argument("--capital", type=float, default=float(os.environ.get("GD_PAPER_CAPITAL", 100_000)), help="capital en MAD")
        ap.add_argument("--deep", action="store_true", help="conservé pour compatibilité (sans effet)")
        ap.add_argument("--fast", action="store_true", help="tri adaptatif avant le comité")
        ap.add_argument("--paper", action="store_true", help="ouvrir la position cible validée dans la simulation locale")
        args = ap.parse_args(argv)
        out = Path(args.out)
        out.mkdir(exist_ok=True)
        if args.paper:
            from . import data, paper_local
            return paper_local.paper(args.symbol, out, data.raw_bars)
        r, llm, path, pine_path = analyze(args.symbol, out, args.capital, args.dry_run, args.only.split(",") if args.only else None, adaptive=args.fast)
        print(f"{r.get('name')} ({r['symbol']}) · cours : {r.get('source')}")
        for s in r["stages"]:
            print(f"{s['stage']:34s} {s.get('model', ''):18s} {s['status']}")
            if s["status"] not in ("ok", "dry-run") and s.get("stderr"):
                print("    " + s["stderr"].splitlines()[0][:220])
        print(f"{'Carbon (juge)':34s} {model_for('judge'):18s} {r['judge_engine']}")
        print(f"Actualités trouvées : {len(r.get('news') or [])}")
        print(f"Verdict : {r['final']}")
        o = r["order"]
        if o:
            print(f"ACHAT {o['qty']:.0f} {o['symbol']} · entrée {o['entry']} · stop {o['stop']} · objectif 1 {o['target_1']} · objectif 2 {o['target_2']} MAD")
        print(f"Rapport : {path}")
        print(f"TradingView : Pine Editor, collez {pine_path}, puis « Add to chart »")
        return 0
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("audit", help="second avis sur le code et le rapport de backtest d'une stratégie")
    a.add_argument("code", nargs="+")
    a.add_argument("--report")
    sub.add_parser("doctor")
    sub.add_parser("models")
    sub.add_parser("watchlist")
    sub.add_parser("paper", help="met à jour le portefeuille fictif")
    sub.add_parser("rss", help="reconstruit les flux RSS de Boursenews, LeBoursier et L'Économiste (data/rss)")
    sub.add_parser("radar", help="toute la cote au crible, sans modèle (reports/radar.md)")
    pr = sub.add_parser("prices", help="télécharge les derniers cours depuis l'export officiel (usage personnel, voir prices.py)")
    pr.add_argument("tickers", nargs="*")
    pr.add_argument("--period", default="1 mois")
    sub.add_parser("score", help="taux de réussite, score de Brier et calibration des GO passés (reports/journal.csv)")
    args = ap.parse_args(argv)
    if args.cmd == "score":
        from . import data, score
        print(score.report(Path(args.out) / "journal.csv", data.raw_bars))
        return 0
    if args.cmd == "doctor":
        return doctor()
    if args.cmd == "watchlist":
        return watchlist()
    if args.cmd == "radar":
        from . import radar
        r = radar.scan()
        print(f"{r['scanned']} valeurs passées au crible, {len(r['candidates'])} candidat(s) des règles seules")
        for c in r["candidates"][:10]:
            print(f"  {c['symbol']:5s} {c['name'][:30]:30s} vs MASI 60 j {c['excess_60d'] * 100:+.1f} %")
        return 0
    if args.cmd == "prices":
        from . import prices
        prices.update(args.tickers or None, period=args.period)
        return 0
    if args.cmd == "rss":
        from . import rss_builder
        for msg in rss_builder.build(force=True).values():
            print(msg)
        return 0
    if args.cmd == "paper":
        from . import data, paper_local
        return paper_local.paper(None, Path(args.out), data.raw_bars)
    if args.cmd == "models":
        for role in ROLES:
            m = model_for(role)
            pin, pout = PRICES.get(m, ("?", "?"))
            print(f"{AGENT[role]:9s} {m:20s} ${pin}/{pout} par 1M jetons  {JOBS[role]}")
        return 0
    from .audit import audit, audit_md
    llm = Gemini(dry_run=args.dry_run)
    findings, v = audit(llm, args.code, args.report)
    out = Path(args.out)
    out.mkdir(exist_ok=True)
    path = out / f"audit-{datetime.now().strftime('%Y%m%d-%H%M')}{'-dryrun' if args.dry_run else ''}.md"
    path.write_text(audit_md(findings, v, llm.usage.table()), encoding="utf-8")
    print(f"Verdict : {v.get('verdict', 'n/d')}\nRapport : {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
