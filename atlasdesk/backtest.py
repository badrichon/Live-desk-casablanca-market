"""Backtest local (Hydrogen) sur les cours BVC, en Python, sans modèle.

- Positions acheteuses uniquement (pas de vente à découvert à la BVC pour un particulier).
- Le signal est calculé sur la clôture de la séance t ; l'ordre est exécuté à l'ouverture de t+1.
- Frais : GD_FEE_PCT_ORDER (0,65 % TTC par défaut) à chaque achat et à chaque vente.
- Fenêtres successives (walk-forward) avec des paramètres fixés à l'avance (aucune optimisation, donc pas de
  fuite d'entraînement) ; les `lookback` premières séances de chaque fenêtre servent d'embargo (pas de trade).

Stratégies disponibles (Neon choisit parmi elles) :
  buy_and_hold            acheter et conserver
  sma_cross(fast, slow)   long quand MM(fast) > MM(slow)
  breakout(n)             achat si clôture > plus haut des n séances précédentes ; sortie sous le plus bas des n/2
  rsi_reversion(n, low, high)  achat si RSI(n) < low ; sortie si RSI(n) > high
"""
import math
import os
import re

CATALOG = {
    "buy_and_hold": {},
    "sma_cross": {"fast": 20, "slow": 50},
    "breakout": {"n": 20},
    "rsi_reversion": {"n": 14, "low": 30, "high": 55},
}
ANN = 252


def fee():
    return float(os.environ.get("GD_FEE_PCT_ORDER", "0.65")) / 100


def _sma(xs, i, n):
    return sum(xs[i - n + 1:i + 1]) / n if i + 1 >= n else None


def _rsi(xs, i, n):
    if i < n:
        return None
    g = l = 0.0
    for a, b in zip(xs[i - n:i], xs[i - n + 1:i + 1]):
        d = b - a
        g += max(d, 0)
        l += max(-d, 0)
    return 100.0 if l == 0 else 100 - 100 / (1 + g / l)


def lookback(kind, p):
    return {"buy_and_hold": 1, "sma_cross": int(p.get("slow", 50)), "breakout": int(p.get("n", 20)) + 1,
            "rsi_reversion": int(p.get("n", 14)) + 1}[kind]


def signals(kind, p, bars):
    """want[i] = True si l'on veut être investi après la clôture de la séance i."""
    c = [b[4] for b in bars]
    h = [b[2] for b in bars]
    lo = [b[3] for b in bars]
    want, inpos = [], False
    for i in range(len(bars)):
        if kind == "buy_and_hold":
            inpos = True
        elif kind == "sma_cross":
            f, s = _sma(c, i, int(p["fast"])), _sma(c, i, int(p["slow"]))
            inpos = f is not None and s is not None and f > s
        elif kind == "breakout":
            n = int(p["n"])
            if i >= n:
                if not inpos and c[i] > max(h[i - n:i]):
                    inpos = True
                elif inpos and c[i] < min(lo[i - max(2, n // 2):i]):
                    inpos = False
        elif kind == "rsi_reversion":
            r = _rsi(c, i, int(p["n"]))
            if r is not None:
                if not inpos and r < float(p["low"]):
                    inpos = True
                elif inpos and r > float(p["high"]):
                    inpos = False
        want.append(inpos)
    return want


def simulate(bars, want, start=0, end=None):
    """Équité (1.0 au départ) et trades, entre start et end ; exécution à l'ouverture suivante, frais à chaque ordre."""
    end = len(bars) if end is None else end
    fr = fee()
    eq, cash_mult, inpos, entry_px = [1.0], 1.0, False, None
    trades = []
    for i in range(start + 1, end):
        o, c, pc = bars[i][1], bars[i][4], bars[i - 1][4]
        sig = want[i - 1]
        if sig and not inpos:
            inpos, entry_px = True, o
            cash_mult *= (1 - fr)
            cash_mult *= c / o
        elif not sig and inpos:
            cash_mult *= (o / pc) * (1 - fr)
            trades.append(o * (1 - fr) / (entry_px / (1 - fr)) - 1)
            inpos = False
        elif inpos:
            cash_mult *= c / pc
        eq.append(cash_mult)
    if inpos and end - 1 > start:
        trades.append(bars[end - 1][4] * (1 - fr) / (entry_px / (1 - fr)) - 1)  # position encore ouverte, valorisée à la clôture
    return eq, trades


def stats(eq, trades):
    n = len(eq) - 1
    tot = eq[-1] / eq[0] - 1 if n > 0 else 0.0
    rets = [b / a - 1 for a, b in zip(eq, eq[1:])]
    mu = sum(rets) / len(rets) if rets else 0.0
    sd = math.sqrt(sum((x - mu) ** 2 for x in rets) / len(rets)) if rets else 0.0
    peak, mdd = eq[0], 0.0
    for v in eq:
        peak = max(peak, v)
        mdd = min(mdd, v / peak - 1)
    cagr = (eq[-1] / eq[0]) ** (ANN / n) - 1 if n > 0 and eq[-1] > 0 else float("nan")
    return {"rendement": tot, "cagr": cagr, "sharpe": (mu / sd * math.sqrt(ANN)) if sd > 0 else float("nan"), "max_dd": mdd,
            "trades": len(trades), "gagnants": (sum(t > 0 for t in trades) / len(trades)) if trades else float("nan")}


def from_plan(plan):
    """Stratégies du plan de Neon reconnues dans le catalogue, plus les deux références (achat-conservation, MM 20/50)."""
    out, notes = [("buy_and_hold", {})], []
    for s in (plan or {}).get("strategies", [])[:3]:
        txt = f"{s.get('type', '')} {s.get('name', '')} {s.get('rules', '')}".lower()
        kind = next((k for k in CATALOG if k in txt), None)
        if not kind:
            kind = "sma_cross" if re.search(r"\b(sma|mm|moyenne)", txt) else "breakout" if "cassure" in txt or "break" in txt \
                else "rsi_reversion" if "rsi" in txt else None
        if not kind:
            notes.append(f"stratégie « {s.get('name')} » non reconnue : non testée")
            continue
        p = dict(CATALOG[kind])
        given = s.get("params") if isinstance(s.get("params"), dict) else {}
        for k in p:
            try:
                p[k] = float(given[k]) if k in given else p[k]
            except (TypeError, ValueError):
                pass
        if kind == "sma_cross" and p["fast"] >= p["slow"]:
            p = dict(CATALOG["sma_cross"])
        if (kind, p) not in out:
            out.append((kind, p))
    if ("sma_cross", CATALOG["sma_cross"]) not in out:
        out.append(("sma_cross", dict(CATALOG["sma_cross"])))
    return out[:5], notes


def bench_row(bars, bench, lb, windows):
    """Achat-conservation du MASI sur les mêmes séances (indice, sans frais) : la référence à battre."""
    px, last, series = {b[0]: b[4] for b in bench}, None, []
    for b in bars:
        last = px.get(b[0], last)
        series.append(last)
    if None in series[lb:] or len(series) - lb < 20:
        return None
    s = series

    def seg(a, b):
        eq = [v / s[a] for v in s[a:b]]
        return stats(eq, [])

    mid = lb + (len(bars) - lb) // 2
    size = (len(bars) - lb) // windows
    wf = [seg(lb + w * size, len(bars) if w == windows - 1 else lb + (w + 1) * size + 1)["rendement"] for w in range(windows)]
    return {"strategie": "MASI (indice, sans frais)", **seg(lb, len(bars)), "moitie_ancienne": seg(lb, mid + 1)["rendement"],
            "moitie_recente": seg(mid, len(bars))["rendement"], "walk_forward": wf, "fenetres_positives": sum(x > 0 for x in wf),
            "lookback": lb, "reference": True}


def run(bars, plan=None, windows=4, horizon=20, bench=None):
    """Résultats chiffrés + texte pour les agents. Tous les nombres viennent d'ici.
    bench : cours du MASI sur la même période (data.benchmark_bars), ajoutés comme référence."""
    strats, notes = from_plan(plan)
    if len(bars) < 120:
        return {"ok": False, "text": f"Backtest impossible : {len(bars)} séances seulement (minimum 120).", "rows": []}
    rows, max_lb = [], 1
    for kind, p in strats:
        lb = lookback(kind, p)
        max_lb = max(max_lb, lb)
        want = signals(kind, p, bars)
        eq, tr = simulate(bars, want, start=lb)
        st = stats(eq, tr)
        mid = lb + (len(bars) - lb) // 2
        old = stats(*simulate(bars, want, lb, mid + 1))["rendement"]
        rec = stats(*simulate(bars, want, mid, len(bars)))["rendement"]
        size = (len(bars) - lb) // windows
        wf = []
        for w in range(windows):
            a = lb + w * size
            b = len(bars) if w == windows - 1 else a + size + 1
            s0 = max(a, lb)
            wf.append(stats(*simulate(bars, want, s0, b))["rendement"])
        label = kind + ("" if not p else "(" + ", ".join(f"{k}={v:g}" for k, v in p.items()) + ")")
        rows.append({"strategie": label, **st, "moitie_ancienne": old, "moitie_recente": rec, "walk_forward": wf,
                     "fenetres_positives": sum(x > 0 for x in wf), "lookback": lb})
    ref = bench_row(bars, bench, max_lb, windows) if bench else None
    if ref:
        rows.append(ref)
    pct = lambda v: "n/d" if v != v else f"{v * 100:+.1f} %"
    lines = [f"Backtest local BVC du {bars[0][0]} au {bars[-1][0]} ({len(bars)} séances), positions acheteuses uniquement, "
             f"exécution à l'ouverture suivante, frais {fee() * 100:.2f} % par ordre.",
             f"Walk-forward : {windows} fenêtres successives, paramètres fixés à l'avance (aucune optimisation).",
             "| Stratégie | Rendement | CAGR | Sharpe | Max DD | Trades | % gagnants | Moitié ancienne | Moitié récente | Fenêtres > 0 |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        sh = "n/d" if r["sharpe"] != r["sharpe"] else f"{r['sharpe']:.2f}"
        wr = "n/d" if r["gagnants"] != r["gagnants"] else f"{r['gagnants'] * 100:.0f} %"
        lines.append(f"| {r['strategie']} | {pct(r['rendement'])} | {pct(r['cagr'])} | {sh} | {pct(r['max_dd'])} | {r['trades']} | {wr} | "
                     f"{pct(r['moitie_ancienne'])} | {pct(r['moitie_recente'])} | {r['fenetres_positives']}/{windows} |")
    lines.append(f"Dernière date hors échantillon (oos_end) : {bars[-1][0]} ; embargo_bars : {max_lb} ; max_lookback_bars : {max_lb} ; "
                 f"horizon_bars : {horizon}.")
    lines.append("Rappel : moins de 30 trades n'est pas une preuve statistique."
                 + (" Une stratégie qui ne bat pas la ligne MASI n'apporte rien par rapport à l'indice." if ref else
                    " (MASI absent : ajoutez data/bvc/MASI.csv pour comparer à l'indice.)"))
    lines += [f"Note : {n}" for n in notes]
    return {"ok": True, "text": "\n".join(lines), "rows": rows, "oos_end": bars[-1][0], "embargo_bars": max_lb,
            "max_lookback_bars": max_lb, "horizon_bars": horizon}
