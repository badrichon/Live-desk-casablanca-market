"""Règles de risque dures en Python. Elles passent après le juge Carbon et l'emportent sur lui :
le modèle peut durcir (veto, taille réduite) mais jamais assouplir une règle.

Adaptation Bourse de Casablanca :
- risque par trade entre GD_RISK_MIN_PCT (1 %) et GD_RISK_MAX_PCT (2 %) du capital, fixé par la volatilité prévue
  (forecast.py) ; max_risk_pct est le plafond ;
- positions acheteuses uniquement (pas de vente à découvert) ;
- filtre de liquidité : achat bloqué si le montant moyen échangé sur 20 séances est sous GD_MIN_ADV_MAD, ou si trop de
  séances sans échange.

Idée de kweinmeister/agentic-trading (Apache-2.0) et HKUDS/Vibe-Trading (MIT). Réimplémenté, aucun code copié.
"""
import os
from pathlib import Path

ORDER = {"NO-GO": 0, "GO SMALLER": 1, "GO": 2}


def mandate():
    f = lambda k, d: float(os.environ.get(k, d))
    return {
        "currency": "MAD",
        "min_risk_pct": f("GD_RISK_MIN_PCT", 1.0),         # perte au stop, % du capital, volatilité haute
        "max_risk_pct": f("GD_RISK_MAX_PCT", 2.0),         # plafond, volatilité basse
        "max_position_pct": f("GD_MAX_POSITION_PCT", 20.0),  # valeur de la position, % du capital
        "min_reward_risk": f("GD_MIN_REWARD_RISK", 1.5),
        "min_stop_atr": f("GD_MIN_STOP_ATR", 0.5),           # stop à au moins ce nombre d'ATR
        "max_entry_gap_pct": f("GD_MAX_ENTRY_GAP_PCT", 3.0),  # entrée à moins de ce % du dernier cours
        "max_daily_loss_pct": f("GD_MAX_DAILY_LOSS_PCT", 2.0),
        "fee_pct_per_order": f("GD_FEE_PCT_ORDER", 0.65),    # frais TTC par ordre (achat ou vente)
        "min_adv_mad": f("GD_MIN_ADV_MAD", 500_000.0),       # montant moyen échangé par séance sur 20 j, en MAD
        "max_zero_volume_days": f("GD_MAX_ZERO_VOLUME_DAYS", 3.0),  # séances sans échange tolérées sur 20
        "long_only": True,
        "kill_switch_file": os.environ.get("GD_KILL_SWITCH", "KILL"),
    }


def liquidity(m):
    """(ok, raison) pour le filtre de liquidité, à partir de data.metrics()."""
    k = mandate()
    adv = (m or {}).get("avg_value_mad_20d")
    if adv is None or adv != adv:
        return False, "pas de volume : liquidité impossible à vérifier"
    if adv < k["min_adv_mad"]:
        return False, f"liquidité trop faible : {adv:,.0f} MAD/jour en moyenne sur 20 séances < minimum {k['min_adv_mad']:,.0f} MAD".replace(",", " ")
    z = (m or {}).get("zero_volume_days_20d", 0)
    if z > k["max_zero_volume_days"]:
        return False, f"{z} séances sans échange sur 20 (max {k['max_zero_volume_days']:.0f})"
    return True, f"liquidité suffisante : {adv:,.0f} MAD/jour en moyenne sur 20 séances".replace(",", " ")


def check(plan, calc, capital, day_pnl_pct=0.0, m=None):
    """Renvoie (verdict, raisons, facteur_taille). facteur < 1 : réduire la position à cette fraction."""
    k = mandate()
    reasons, verdict, factor = [], "GO", 1.0
    if Path(k["kill_switch_file"]).exists():
        return "NO-GO", [f"fichier d'arrêt d'urgence '{k['kill_switch_file']}' présent : aucun nouveau trade"], 0.0
    if day_pnl_pct <= -k["max_daily_loss_pct"]:
        return "NO-GO", [f"perte du jour {day_pnl_pct:.2f} % : limite de {k['max_daily_loss_pct']} % atteinte"], 0.0
    if plan.get("decision") == "short":
        return "NO-GO", ["vente à découvert indisponible à la Bourse de Casablanca : positions acheteuses uniquement"], 0.0
    if plan.get("decision") != "long":
        return "NO-GO", ["le juge ne propose pas de trade"], 0.0
    if m is not None:
        ok, why = liquidity(m)
        if not ok:
            return "NO-GO", [why], 0.0
    if not calc:
        return "NO-GO", ["entrée, stop ou objectif manquant : risque incalculable"], 0.0
    e, s, t = float(plan["entry"]), float(plan["stop"]), float(plan["target"])
    if not (s < e < t):
        return "NO-GO", [f"niveaux incohérents pour un achat : entrée {e}, stop {s}, objectif {t}"], 0.0
    rr = calc.get("reward_risk") or 0
    if rr < k["min_reward_risk"]:
        verdict = "NO-GO"
        reasons.append(f"gain/risque {rr:.2f} < minimum {k['min_reward_risk']}")
    stp = calc.get("stop_in_atr")
    if stp is not None and stp < k["min_stop_atr"]:
        verdict = "NO-GO"
        reasons.append(f"stop à {stp:.2f} ATR seulement, dans le bruit normal (min {k['min_stop_atr']} ATR)")
    if abs(calc.get("entry_vs_last_pct", 0)) > k["max_entry_gap_pct"]:
        verdict = "NO-GO"
        reasons.append(f"entrée à {calc['entry_vs_last_pct']:+.2f} % du dernier cours (max {k['max_entry_gap_pct']} %)")
    rp = calc.get("risk_pct")
    if rp is not None and rp > k["max_risk_pct"] + 1e-9:
        verdict = "NO-GO"
        reasons.append(f"risque {rp:.2f} % > plafond {k['max_risk_pct']} %")
    pos = calc.get("position_pct_capital", 0)
    if pos > k["max_position_pct"]:
        factor = k["max_position_pct"] / pos
        if verdict == "GO":
            verdict = "GO SMALLER"
        reasons.append(f"position {pos:.1f} % du capital > plafond {k['max_position_pct']} % : taille ramenée à {factor:.0%}")
    if not reasons:
        reasons.append("toutes les règles dures sont respectées")
    return verdict, reasons, factor


def combine(rule_verdict, model_verdict):
    """Le verdict le plus strict l'emporte."""
    a, b = ORDER.get(rule_verdict, 0), ORDER.get(model_verdict, 0)
    return rule_verdict if a <= b else model_verdict
