"""Référence « règles seules », sans aucun modèle : sert à mesurer ce qu'apportent les agents IA.

Décision mécanique, calculée uniquement avec les indicateurs Python :
  - achat si le marché confirme (tendance : clôture > MM50 et MM20 >= MM50 ; volumes : relatif 5/20 j >= 1 et montant
    des jours de hausse >= jours de baisse) ET si la valeur bat le MASI sur 60 séances ; sinon aucune position ;
  - entrée au dernier cours, stop à 2 ATR, objectif 1 à 2 ATR (1R), objectif 2 à 4 ATR ;
  - puis les mêmes règles dures que le système (achat uniquement, liquidité, risque 1-2 %, plafond de position).
Les lois de trading (thèse, avantage, contrepartie…) ne s'appliquent pas : elles jugent un raisonnement écrit, que la
référence n'a pas. p_win est fixé à 0,5 (pas de prétention de calibration).
"""
from . import rules

STOP_ATR, T2_ATR = 2.0, 4.0


def decide(m, capital=100_000):
    """Renvoie un résultat au même format que desk.run (final, judge, calc, rules, order)."""
    from .desk import add_targets, sizing
    last, atr = m.get("last_close"), m.get("atr14")
    reasons = []
    excess = m.get("excess_60d")
    if not m.get("market_confirms"):
        reasons.append("le marché ne confirme pas (tendance et/ou volumes)")
    if excess is None or excess != excess or excess <= 0:
        reasons.append("ne bat pas le MASI sur 60 séances" if excess == excess and excess is not None else "MASI indisponible")
    if reasons or not atr or atr != atr:
        v = {"verdict": "NO-GO", "decision": "no trade", "reasons": reasons or ["ATR indisponible"], "p_win": 0.5}
        return {"final": "NO-GO", "judge": v, "calc": {}, "rules": {"verdict": "NO-GO", "reasons": v["reasons"], "size_factor": 0.0},
                "laws": {"verdict": "n/a", "results": [], "numbers": {}}, "order": None}
    v = {"verdict": "GO", "decision": "long", "entry": round(last, 2), "stop": round(last - STOP_ATR * atr, 2),
         "target": round(last + T2_ATR * atr, 2), "p_win": 0.5,
         "reasons": [f"marché confirme et surperformance de {excess:+.1%} contre le MASI sur 60 séances"]}
    v = add_targets(v)
    calc = sizing(v, m, capital)
    rv, rreasons, factor = rules.check(v, calc, capital, m=m)
    if calc and factor < 1:
        for k in ("quantity", "position_mad", "position_pct_capital"):
            calc[k] *= factor
    final = rules.combine(rv, "GO")
    order = None
    if final in ("GO", "GO SMALLER") and calc:
        order = {"symbol": "", "side": "buy", "qty": round(calc["quantity"], 6), "currency": "MAD", "entry": v["entry"],
                 "stop": v["stop"], "target_1": v["target_1"], "target_2": v["target_2"], "target": v["target_2"], "verdict": final}
    return {"final": final, "judge": v, "calc": calc, "rules": {"verdict": rv, "reasons": rreasons, "size_factor": factor},
            "laws": {"verdict": "n/a", "results": [], "numbers": {}}, "order": order}
