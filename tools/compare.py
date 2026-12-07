"""La preuve : les agents IA font-ils mieux que des règles simples, et mieux que le MASI ?

Lit les rejeux historiques (tools/replay.py) :
  reports/replay_details.csv           les 4 agents IA (+ règles dures + lois de trading)
  reports/replay_details_baseline.csv  règles seules, sans modèle (atlasdesk/baseline.py)
et écrit reports/preuve.md (lisible) et reports/preuve.json (affiché dans le Live Desk).

Pour chaque moteur : nombre de GO, rendement réel des 20 séances suivantes après un GO, rendement du MASI sur les
mêmes 20 séances (la surperformance est l'écart), part des GO gagnants, taux d'objectif 1 atteint avant le stop
(score.py) et score de Brier. Référence « acheter le MASI » : rendement moyen du MASI à 20 séances sur toutes les dates.
Statistiques de blocage : quelles règles et lois disent non, et à quelle fréquence.
Usage : .venv\\Scripts\\python.exe tools\\compare.py
"""
import csv
import json
import math
import sys
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
OUT = ROOT / "reports"
ENGINES = {"agents": ("Agents IA", "replay_details.csv", "journal_replay.csv"),
           "baseline": ("Règles seules", "replay_details_baseline.csv", "journal_replay_baseline.csv")}


def _f(x):
    try:
        v = float(x)
        return v if math.isfinite(v) else None
    except (TypeError, ValueError):
        return None


def _rows(name):
    p = OUT / name
    if not p.exists():
        return []
    with p.open(encoding="utf-8") as fh:
        return [r for r in csv.DictReader(fh) if r.get("dry_run") != "1"]


def mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def tstat(xs):
    """t de Student de la moyenne (indicatif : les fenêtres de 20 séances se chevauchent un peu)."""
    xs = [x for x in xs if x is not None]
    if len(xs) < 3:
        return None
    m = sum(xs) / len(xs)
    sd = math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))
    return m / (sd / math.sqrt(len(xs))) if sd > 0 else None


def engine_stats(rows, journal):
    from atlasdesk import data, score
    go = [r for r in rows if r["final"] in ("GO", "GO SMALLER")]
    nogo = [r for r in rows if r["final"] == "NO-GO"]
    excess = [(_f(r["fwd_20d"]) - _f(r["masi_fwd_20d"])) for r in go if _f(r["fwd_20d"]) is not None and _f(r["masi_fwd_20d"]) is not None]
    cs = score.resolve_all(OUT / journal, data.raw_bars) if (OUT / journal).exists() else []
    h = score.history(cs) if cs else {"resolved": 0}
    blocks = Counter()
    for r in rows:
        for b in filter(None, (r.get("blocked_by") or "").split(" | ")):
            blocks[b.split("=")[0]] += 1
    return {
        "analyses": len(rows), "go": len(go), "go_rate": len(go) / len(rows) if rows else None,
        "go_fwd": mean(_f(r["fwd_20d"]) for r in go), "go_masi": mean(_f(r["masi_fwd_20d"]) for r in go),
        "go_excess": mean(excess), "go_excess_t": tstat(excess), "go_win": mean((1.0 if _f(r["fwd_20d"]) > 0 else 0.0) for r in go if _f(r["fwd_20d"]) is not None),
        "nogo_fwd": mean(_f(r["fwd_20d"]) for r in nogo), "with_horizon": sum(1 for r in go if _f(r["fwd_20d"]) is not None),
        "resolved": h.get("resolved", 0), "hit_rate": h.get("hit_rate"), "brier": h.get("brier"), "mean_p": h.get("mean_p"),
        "calibration": score.calibration(cs) if cs else [],
        "blocks": [{"rule": k, "count": v, "share": v / len(rows)} for k, v in blocks.most_common(15)] if rows else [],
        "pipelines": sorted({r.get("pipeline") or "?" for r in rows}),
        "memory_risk": sum(1 for r in rows if r.get("memory_risk") == "1"),
    }


def paired_portfolio(rows):
    """Simule les limites sur les séances suivant les décisions, y compris frais et spread."""
    from atlasdesk import data, paper_local
    if not rows:
        return None
    signals = [r for r in rows if r["final"].startswith("GO")]
    if any(not all(_f(r.get(k)) for k in ("qty", "entry", "stop", "target_2")) for r in signals):
        return None  # archives anciennes sans taille ni objectif 2
    book = dict(initial_capital=100_000, cash=100_000, positions={}, orders=[], history=[])
    if not signals:
        return {"net": 0.0, "drawdown": 0.0}
    start, end = min(r["as_of"] for r in rows), max(r["as_of"] for r in rows)
    sessions = {}
    for symbol in sorted({r["symbol"] for r in signals}):
        bars = data.raw_bars(symbol, 5000)
        if not bars or bars[-1][0] < end:
            return None
        for bar in bars:
            if start <= bar[0] <= end:
                sessions.setdefault(bar[0], {})[symbol] = [bar]
    orders = {}
    for r in signals:
        orders.setdefault(r["as_of"], []).append(r)
    peak, dd, eq = 100_000, 0.0, 100_000
    for day in sorted(sessions.keys() | orders.keys()):
        today = sessions.get(day, {})
        paper_local.mark(book, today)
        eq = paper_local.equity(book, {s: b[0][4] for s, b in today.items()})
        peak = max(peak, eq)
        dd = min(dd, eq / peak - 1)
        for r in orders.get(day, []):
            paper_local.place_order(book, dict(symbol=r["symbol"], side="buy", qty=_f(r["qty"]),
                entry=_f(r["entry"]), stop=_f(r["stop"]), target_1=_f(r.get("target_1")),
                target=_f(r["target_2"])), today=day)
    return {"net": eq / 100_000 - 1, "drawdown": dd}


def build():
    res = {"generated": date.today().isoformat(), "engines": {}}
    all_masi = []
    for key, (label, details, journal) in ENGINES.items():
        rows = _rows(details)
        res["engines"][key] = {"label": label, **engine_stats(rows, journal)} if rows else {"label": label, "analyses": 0}
        all_masi += [_f(r.get("masi_fwd_20d")) for r in rows]
        if key == "agents":   # le code de décision évolue : chaque version est aussi mesurée à part
            versions = {}
            for r in rows:
                versions.setdefault(r.get("pipeline") or "?", []).append(r)
            res["agents_by_version"] = {v: {"label": f"Agents · version {v}", **engine_stats(rs, journal)}
                                        for v, rs in versions.items()} if len(versions) > 1 else {}
    modes = {k: {(r["as_of"], r["symbol"]): r for r in _rows(file)}
             for k, file in (("agents", "replay_details.csv"), ("adaptatif", "replay_details_adaptatif.csv"),
                             ("baseline", "replay_details_baseline.csv"))}
    matched = set.intersection(*(set(rows) for rows in modes.values()))
    res["paired"] = {"cases": len(matched), "engines": {}}
    for mode, rows in modes.items():
        subset = [rows[k] for k in sorted(matched)]
        res["paired"]["engines"][mode] = {
            "portfolio": paired_portfolio(subset),
            "tokens": sum(int(r["tokens"]) for r in subset) if subset and all(r.get("tokens") for r in subset) else None,
            "seconds": mean(_f(r.get("seconds")) for r in subset),
            "calls": sum(int(r.get("gemini_calls") or 0) for r in subset),
            "go": sum(r["final"].startswith("GO") for r in subset),
            "divergences": sum(r["final"].startswith("GO") != modes["agents"][k]["final"].startswith("GO")
                               for k, r in zip(sorted(matched), subset)),
        }
    res["masi_fwd"] = mean(all_masi)
    a, b = res["engines"]["agents"], res["engines"]["baseline"]
    verdict = []
    if a.get("with_horizon", 0) < 30:
        verdict.append(f"Pas encore de conclusion : {a.get('with_horizon', 0)} GO des agents mesurables à 20 séances (il en faut au moins 30).")
    else:
        verdict.append("Les agents " + ("BATTENT" if (a["go_excess"] or 0) > (b.get("go_excess") or 0) else "NE BATTENT PAS")
                       + " les règles seules en surperformance contre le MASI après un GO.")
        if a.get("go_excess_t") is not None and abs(a["go_excess_t"]) < 2:
            verdict.append("Écart statistiquement fragile (t < 2) : à confirmer par le suivi futur.")
    res["verdict"] = verdict
    (OUT / "preuve.json").write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    (OUT / "preuve.md").write_text(markdown(res), encoding="utf-8")
    return res


def markdown(res):
    pct = lambda v: "n/d" if v is None else f"{v * 100:+.2f} %"
    num = lambda v, d=2: "n/d" if v is None else f"{v:.{d}f}"
    lines = ["# La preuve · agents IA contre règles seules contre MASI", "",
             f"Généré le {res['generated']} à partir des rejeux historiques (cours coupés à chaque date, sans actualités).",
             "Recherche uniquement : ce n'est pas un conseil en investissement.", "", "## Verdict", ""] + [f"- {v}" for v in res["verdict"]]
    lines += ["", "## Résultats après un GO (20 séances suivantes, rendement total)", "",
              "| | Analyses | GO | Part de GO | Rendement après GO | MASI mêmes dates | Surperformance | t | GO gagnants | Objectif 1 avant stop | Brier | Rendement après NO-GO |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for e in res["engines"].values():
        if not e.get("analyses"):
            lines.append(f"| {e['label']} | 0 | | | | | | | | | | |")
            continue
        lines.append(f"| {e['label']} | {e['analyses']} | {e['go']} | {pct(e['go_rate']).lstrip('+')} | {pct(e['go_fwd'])} | {pct(e['go_masi'])} | "
                     f"{pct(e['go_excess'])} | {num(e['go_excess_t'])} | {pct(e['go_win']).lstrip('+')} | "
                     f"{pct(e['hit_rate']).lstrip('+') if e['resolved'] else 'n/d'} ({e['resolved']}) | {num(e['brier'], 3)} | {pct(e['nogo_fwd'])} |")
    for e in res.get("agents_by_version", {}).values():
        lines.append(f"| {e['label']} | {e['analyses']} | {e['go']} | {pct(e['go_rate']).lstrip('+')} | {pct(e['go_fwd'])} | {pct(e['go_masi'])} | "
                     f"{pct(e['go_excess'])} | {num(e['go_excess_t'])} | {pct(e['go_win']).lstrip('+')} | "
                     f"{pct(e['hit_rate']).lstrip('+') if e['resolved'] else 'n/d'} ({e['resolved']}) | {num(e['brier'], 3)} | {pct(e['nogo_fwd'])} |")
    lines.append(f"| Acheter le MASI | | | | {pct(res['masi_fwd'])} | | 0 | | | | | |")
    lines += ["", "Lecture : la colonne qui compte est la surperformance (rendement après GO moins MASI sur les mêmes 20 séances). "
              "Le t indique si l'écart dépasse le hasard (|t| > 2). Si « Rendement après NO-GO » vaut autant que « après GO », le filtre "
              "ne trie rien.", "", "## Qui dit non ? (statistiques de blocage)", ""]
    for e in res["engines"].values():
        if not e.get("blocks"):
            continue
        lines += [f"### {e['label']}", "", "| Règle ou loi | Analyses concernées | Part |", "|---|---|---|"]
        lines += [f"| {b['rule']} | {b['count']} | {b['share'] * 100:.0f} % |" for b in e["blocks"]]
        lines.append("")
    a = res["engines"]["agents"]
    if a.get("analyses"):
        lines += ["## Limites", "",
                  f"- {a['memory_risk']} analyses des agents sont antérieures à la coupure supposée du modèle : il a pu « se souvenir » de la suite.",
                  f"- Versions du code de décision mélangées dans ce rejeu : {', '.join(a['pipelines'])}.",
                  "- Les règles seules n'ont pas les lois de trading (elles jugent un raisonnement écrit) : la comparaison mesure "
                  "« agents + lois » contre « règles mécaniques simples ».",
                  "- Seule une longue période de suivi dans le futur (journal.csv) donne une preuve sans risque de mémoire."]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    r = build()
    print("\n".join(r["verdict"]))
    print(f"Rapport : {OUT / 'preuve.md'}")
