"""Radar : toute la cote au crible, sans modèle (gratuit), pour repérer les candidats à confier aux agents.

Pour chaque valeur de l'univers qui a un fichier data/bvc/<TICKER>.csv : indicateurs Python (volatilité EWMA, rapide),
liquidité, confirmation par le marché (tendance + volumes), surperformance contre le MASI, et décision des règles
seules (baseline.py). Classement : d'abord les GO des règles seules, puis par surperformance sur 60 séances.
Écrit reports/radar.json et reports/radar.md. Commande : atlasdesk radar
"""
import json
import os
from datetime import date
from pathlib import Path

from . import baseline, bvc, data, rules
from .universe import UNIVERSE

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "reports"


def scan(symbols=None):
    old = os.environ.get("GD_TIMESFM")
    os.environ["GD_TIMESFM"] = "0"          # EWMA : le radar doit rester rapide sur 80 valeurs
    rows = []
    try:
        for s in symbols or sorted(UNIVERSE):
            if not bvc.local_file(s):
                continue
            try:
                bars = data.daily_bars(s, 400)
                if len(bars) < 60:
                    continue
                m = data.metrics(bars)
                b = baseline.decide(m)
                liq_ok, _ = rules.liquidity(m)
                rows.append({"symbol": s, "name": UNIVERSE.get(s, s), "date": m["date"], "last": m["last_close"],
                             "chg_20d": m["chg_20d"], "excess_60d": m.get("excess_60d"), "adv_mad": m["avg_value_mad_20d"],
                             "liquidity_ok": liq_ok, "confirms": bool(m.get("market_confirms")), "rules_only": b["final"],
                             "vol": m["vol_forecast_ann"], "in_watchlist": s in bvc.WATCHLIST,
                             "stale": (date.today() - date.fromisoformat(m["date"])).days > 4})
            except (Exception, SystemExit) as e:
                rows.append({"symbol": s, "name": UNIVERSE.get(s, s), "error": str(e).splitlines()[0][:120]})
    finally:
        if old is None:
            os.environ.pop("GD_TIMESFM", None)
        else:
            os.environ["GD_TIMESFM"] = old
    ok = [r for r in rows if "error" not in r]
    ok.sort(key=lambda r: (r["rules_only"] not in ("GO", "GO SMALLER"), not (r["liquidity_ok"] and r["confirms"]),
                           -(r["excess_60d"] if r["excess_60d"] == r["excess_60d"] and r["excess_60d"] is not None else -9)))
    res = {"generated": date.today().isoformat(), "universe": len(UNIVERSE), "scanned": len(ok),
           "candidates": [r for r in ok if r["rules_only"] in ("GO", "GO SMALLER")], "rows": ok,
           "errors": [r for r in rows if "error" in r]}
    OUT.mkdir(exist_ok=True)
    (OUT / "radar.json").write_text(json.dumps(res, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    pct = lambda v: "n/d" if v is None or v != v else f"{v * 100:+.1f} %"
    md = [f"# Radar BVC · {res['generated']}", "", f"{res['scanned']} valeurs passées au crible sur {res['universe']} "
          f"(les autres n'ont pas de fichier de cours). Sans modèle : liquidité, confirmation, MASI, règles seules.", "",
          "| Valeur | Nom | Cours | 20 j | vs MASI 60 j | MAD/séance | Liquide | Confirme | Règles seules |", "|---|---|---|---|---|---|---|---|---|"]
    for r in ok[:40]:
        md.append(f"| {r['symbol']}{' ★' if r['in_watchlist'] else ''} | {r['name']} | {r['last']:,.2f} | {pct(r['chg_20d'])} | "
                  f"{pct(r['excess_60d'])} | {r['adv_mad']:,.0f} | {'oui' if r['liquidity_ok'] else 'non'} | "
                  f"{'oui' if r['confirms'] else 'non'} | {r['rules_only']} |".replace(",", " "))
    (OUT / "radar.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return res
