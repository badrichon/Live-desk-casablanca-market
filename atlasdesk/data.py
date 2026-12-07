"""Données de marché de la Bourse de Casablanca, en MAD. Chaque nombre du rapport est calculé ici, jamais par un modèle.

Les cours viennent de bvc.py (fichier local exporté de casablanca-bourse.com, sinon Yahoo .CS).
La volatilité prévue (EWMA ou TimesFM) vient de forecast.py.
"""
import math
import statistics as st

from . import bvc, forecast

LAST_NAME = {}  # symbole -> nom de la société


def daily_bars(symbol, days=400, adjust=True):
    """Liste de (date, open, high, low, close, volume), du plus ancien au plus récent. Volume = titres échangés.
    adjust=True : ajustés des dividendes (analyse) ; False : cours bruts réels (score, portefeuille fictif)."""
    bars = bvc.daily_bars(symbol, days, adjust)
    LAST_NAME[symbol.upper()] = bvc.company(symbol)["name"]
    return bars


def _sma(xs, n):
    return sum(xs[-n:]) / n if len(xs) >= n else float("nan")


def _rsi(closes, n=14):
    if len(closes) <= n:
        return float("nan")
    gains, losses = [], []
    for a, b in zip(closes[-n - 1:-1], closes[-n:]):
        d = b - a
        gains.append(max(d, 0))
        losses.append(max(-d, 0))
    ag, al = sum(gains) / n, sum(losses) / n
    return 100.0 if al == 0 else 100 - 100 / (1 + ag / al)


def _atr(bars, n=14):
    trs = []
    for (_, _, h, l, c, _), (_, _, _, _, pc, _) in zip(bars[-n:], bars[-n - 1:-1]):
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
    return sum(trs) / len(trs) if trs else float("nan")


def metrics(bars):
    """Indicateurs techniques, liquidité en MAD et volatilité prévue, calculés en Python."""
    closes = [b[4] for b in bars]
    rets = [math.log(b / a) for a, b in zip(closes, closes[1:])]
    ann = 252
    peak, mdd = closes[0], 0.0
    for c in closes:
        peak = max(peak, c)
        mdd = min(mdd, c / peak - 1)
    last = closes[-1]

    def chg(n):
        return last / closes[-n - 1] - 1 if len(closes) > n else float("nan")

    vol20 = st.pstdev(rets[-20:]) * math.sqrt(ann) if len(rets) >= 20 else float("nan")
    vol250 = st.pstdev(rets[-250:]) * math.sqrt(ann) if len(rets) >= 60 else float("nan")
    hi52, lo52 = max(b[2] for b in bars[-252:]), min(b[3] for b in bars[-252:])
    last20 = bars[-20:]
    fvol, fmodel, fnote = forecast.volatility(closes)
    zero_days = sum(1 for b in last20 if b[5] <= 0)
    rel = relative(bars, benchmark_bars(bars))
    conf = confirmation(bars)
    return {**rel, **conf,
        "last_close": last, "date": bars[-1][0], "bars": len(bars),
        "chg_1d": chg(1), "chg_5d": chg(5), "chg_20d": chg(20), "chg_60d": chg(60), "chg_250d": chg(250),
        "sma20": _sma(closes, 20), "sma50": _sma(closes, 50), "sma200": _sma(closes, 200),
        "rsi14": _rsi(closes), "atr14": _atr(bars), "vol20_ann": vol20, "vol250_ann": vol250,
        "max_drawdown": mdd, "high_52w": hi52, "low_52w": lo52,
        "avg_volume_20d": sum(b[5] for b in last20) / len(last20),
        "avg_value_mad_20d": sum(b[5] * b[4] for b in last20) / len(last20),
        "zero_volume_days_20d": zero_days,
        "vol_forecast_ann": fvol, "vol_model": fmodel, "vol_note": fnote,
        "risk_pct": forecast.risk_pct(fvol),
    }


def confirm_thresholds():
    """Seuils de confirmation par le marché (partagés avec l'explication affichée dans le Live Desk)."""
    import os
    return {"rel_volume": float(os.environ.get("GD_CONFIRM_REL_VOLUME", 1.0)), "updown": float(os.environ.get("GD_CONFIRM_UPDOWN", 1.0))}


def confirmation(bars):
    """Le marché marocain a-t-il commencé à intégrer l'information ? (règle de l'utilisateur : ne jamais acheter sur
    une seule information fondamentale si le volume et la tendance ne le montrent pas).
    - tendance : clôture > MM50 et MM20 >= MM50 ;
    - volume relatif : montant échangé moyen sur 5 séances / 20 séances >= GD_CONFIRM_REL_VOLUME (1,0) ;
    - accumulation : sur 20 séances, montant échangé les jours de hausse / jours de baisse >= GD_CONFIRM_UPDOWN (1,0)."""
    if len(bars) < 51:
        return {"confirm_trend": False, "confirm_volume": False, "market_confirms": False}
    closes = [b[4] for b in bars]
    val = [b[4] * b[5] for b in bars]
    sma20, sma50 = sum(closes[-20:]) / 20, sum(closes[-50:]) / 50
    trend = closes[-1] > sma50 and sma20 >= sma50
    v20 = sum(val[-20:]) / 20
    rel = (sum(val[-5:]) / 5) / v20 if v20 > 0 else 0.0
    up = sum(v for v, a, b in zip(val[-20:], closes[-21:-1], closes[-20:]) if b > a)
    down = sum(v for v, a, b in zip(val[-20:], closes[-21:-1], closes[-20:]) if b < a)
    updown = up / down if down > 0 else (float("inf") if up > 0 else 0.0)
    th = confirm_thresholds()
    vol_ok = rel >= th["rel_volume"] and updown >= th["updown"]
    return {"confirm_trend": trend, "confirm_volume": vol_ok, "rel_volume_5_20": rel, "updown_value_20d": updown,
            "market_confirms": trend and vol_ok}


def raw_bars(symbol, days=5000):
    """Cours bruts réels (sans ajustement de dividendes) : pour noter les décisions et suivre le portefeuille fictif,
    dont l'entrée et le stop sont des prix réels."""
    return daily_bars(symbol, days, adjust=False)


def benchmark_bars(bars):
    """Cours du MASI sur la même période que `bars` (jamais au-delà de la dernière séance : sûr pour le rejeu), ou []."""
    try:
        idx = bvc.daily_bars(bvc.BENCHMARK, 5000)
    except (Exception, SystemExit):
        return []
    first, last = bars[0][0], bars[-1][0]
    return [b for b in idx if first <= b[0] <= last]


def relative(bars, bench):
    """Performance de la valeur contre le MASI : variations 20/60/250 séances, écart, bêta sur 250 séances."""
    if len(bench) < 30:
        return {}
    px = {b[0]: b[4] for b in bars}
    common = [(b[0], px[b[0]], b[4]) for b in bench if b[0] in px]
    if len(common) < 30:
        return {}
    out = {"bench_date": common[-1][0]}
    for n in (20, 60, 250):
        if len(common) > n:
            s, i = common[-1][1] / common[-n - 1][1] - 1, common[-1][2] / common[-n - 1][2] - 1
            out[f"masi_chg_{n}d"], out[f"excess_{n}d"] = i, s - i
    rs = [math.log(b[1] / a[1]) for a, b in zip(common, common[1:])][-250:]
    ri = [math.log(b[2] / a[2]) for a, b in zip(common, common[1:])][-250:]
    if len(ri) > 30 and st.pvariance(ri) > 0:
        mi, ms = sum(ri) / len(ri), sum(rs) / len(rs)
        out["beta_250d"] = sum((a - ms) * (b - mi) for a, b in zip(rs, ri)) / len(ri) / st.pvariance(ri)
    return out


def fmt_metrics(m):
    fr = lambda s: s.replace(",", " ").replace(".", ",")      # 1,234.50 -> 1 234,50
    pct = lambda v: "n/d" if v != v else fr(f"{v * 100:+.2f}") + " %"
    ab = lambda v: "n/d" if v != v else fr(f"{v * 100:.2f}") + " %"
    num = lambda v: "n/d" if v != v else fr(f"{v:,.2f}")
    risk = fr(f"{m['risk_pct']:.2f}")
    bench = (f"Contre le MASI : indice 20 j {pct(m['masi_chg_20d'])}, 60 j {pct(m.get('masi_chg_60d', float('nan')))}, "
             f"250 j {pct(m.get('masi_chg_250d', float('nan')))} ; surperformance de la valeur 20 j {pct(m['excess_20d'])}, "
             f"60 j {pct(m.get('excess_60d', float('nan')))}, 250 j {pct(m.get('excess_250d', float('nan')))} ; "
             f"bêta 250 j {num(m.get('beta_250d', float('nan')))}") if "masi_chg_20d" in m else \
        "Contre le MASI : historique de l'indice absent (data/bvc/MASI.csv)"
    return "\n".join([
        f"Dernier cours : {num(m['last_close'])} MAD le {m['date']} ({m['bars']} séances)",
        f"Variation : 1 j {pct(m['chg_1d'])}, 5 j {pct(m['chg_5d'])}, 20 j {pct(m['chg_20d'])}, 60 j {pct(m['chg_60d'])}, 250 j {pct(m['chg_250d'])}",
        f"MM20 {num(m['sma20'])}, MM50 {num(m['sma50'])}, MM200 {num(m['sma200'])} MAD",
        f"RSI14 {num(m['rsi14'])}, ATR14 {num(m['atr14'])} MAD",
        f"Volatilité annualisée : 20 j {ab(m['vol20_ann'])}, 1 an {ab(m['vol250_ann'])} ; prévue {ab(m['vol_forecast_ann'])} ({m['vol_model']})",
        f"Risque autorisé par trade (piloté par la volatilité prévue) : {risk} % du capital",
        f"Baisse maximale sur la fenêtre : {pct(m['max_drawdown'])} ; plus haut 52 sem. {num(m['high_52w'])}, plus bas {num(m['low_52w'])} MAD",
        f"Liquidité 20 j : {num(m['avg_volume_20d'])} titres/jour, soit {num(m['avg_value_mad_20d'])} MAD/jour ; "
        f"{m['zero_volume_days_20d']} séance(s) sans échange",
        f"Confirmation par le marché : tendance {'oui' if m.get('confirm_trend') else 'non'} (clôture > MM50 et MM20 >= MM50) ; "
        f"volume {'oui' if m.get('confirm_volume') else 'non'} (volume relatif 5/20 j {num(m.get('rel_volume_5_20', float('nan')))}, "
        f"montant jours de hausse / jours de baisse sur 20 j {num(min(m.get('updown_value_20d', float('nan')), 99.0))}) -> "
        f"{'le marché CONFIRME' if m.get('market_confirms') else 'le marché NE CONFIRME PAS encore'}",
        bench,
    ])
