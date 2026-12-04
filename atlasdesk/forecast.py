"""Volatilité prévue, quantiles de prévision et risque par trade (1 % à 2 % du capital).

Série prévue : la volatilité réalisée sur 20 séances (RV20, annualisée sur 252 séances), une valeur par séance.
La prévision à J+20 est donc la volatilité des 20 prochaines séances, directement comparable à la réalité.

Modèles :
- TimesFM 3 (google/timesfm-3.0-pytorch, CPU) s'il est installé : prévision zéro-shot de la série RV20, avec 9
  quantiles (0,1 à 0,9) pour chaque horizon J+1 à J+30. Installation : pip install "timesfm[torch]" (PyTorch CPU
  conseillé : pip install torch --index-url https://download.pytorch.org/whl/cpu). Poids téléchargés une fois
  depuis Hugging Face.
- EWMA (RiskMetrics, lambda 0,94) sinon, ou si GD_TIMESFM=0. Ses « quantiles » viennent de la distribution historique
  du rapport RV20 future / EWMA à chaque horizon (approximation empirique, pas un modèle probabiliste).
En cas d'erreur de TimesFM, l'EWMA est utilisée et la raison est notée.

Risque : volatilité basse -> GD_RISK_MAX_PCT (2 %), volatilité haute -> GD_RISK_MIN_PCT (1 %), linéaire entre
GD_VOL_LOW (20 %/an) et GD_VOL_HIGH (50 %/an).
"""
import math
import os

ANN = 252
WIN = 20
HORIZON = 30
RISK_HORIZON = 20
QUANTILES = [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9]


def _f(k, d):
    return float(os.environ.get(k, d))


def log_returns(closes):
    return [math.log(b / a) for a, b in zip(closes, closes[1:]) if a > 0 and b > 0]


def rv_series(closes, win=WIN):
    """Volatilité réalisée glissante (annualisée) : rv[i] = écart-type des rendements i-win+1..i."""
    r = log_returns(closes)
    out = []
    for i in range(win - 1, len(r)):
        w = r[i - win + 1:i + 1]
        m = sum(w) / win
        out.append(math.sqrt(sum((x - m) ** 2 for x in w) / win) * math.sqrt(ANN))
    return out


def ewma_path(closes, lam=0.94):
    """ewma[t] = volatilité EWMA connue à la clôture t (nan avant 21 prix)."""
    r = log_returns(closes)
    out = [float("nan")] * len(closes)
    if len(r) < 20:
        return out
    var = sum(x * x for x in r[:20]) / 20
    out[20] = math.sqrt(var * ANN)
    for k, x in enumerate(r[20:], start=21):
        var = lam * var + (1 - lam) * x * x
        out[k] = math.sqrt(var * ANN)
    return out


def ewma_vol(closes, lam=0.94):
    return ewma_path(closes, lam)[-1] if len(closes) > 20 else float("nan")


_TFM = {}


def timesfm_available():
    if os.environ.get("GD_TIMESFM", "auto") == "0":
        return False
    try:
        import timesfm3  # noqa: F401
        return True
    except ImportError:
        return False


def _model():
    if "m" not in _TFM:
        from timesfm3 import TimesFM3Forecaster
        _TFM["m"] = TimesFM3Forecaster.from_pretrained("google/timesfm-3.0-pytorch", device="cpu")
    return _TFM["m"]


def timesfm_quantiles(series, horizon=HORIZON):
    """(médiane[h], quantiles[h][9]) prévus par TimesFM 3 pour une série positive."""
    import numpy as np
    ctx = np.asarray(series[-1024:], dtype=np.float32)
    out = _model().predict(ctx, horizon=horizon, return_quantiles=True, make_positive=True)
    med = np.asarray(out.forecast, dtype=float).reshape(-1)[:horizon]
    q = np.asarray(out.quantiles, dtype=float).reshape(horizon, -1)
    return med.tolist(), q.tolist()


def ewma_quantiles(closes, horizon=HORIZON):
    """Quantiles empiriques : distribution historique de RV20(t+h) / EWMA(t), multipliée par l'EWMA du jour."""
    rv = rv_series(closes)       # rv[k] se termine au prix d'index k + WIN
    ew = ewma_path(closes)
    now = ew[-1]
    rows = []
    for h in range(1, horizon + 1):
        ratios = []
        for t in range(WIN + 40, len(closes) - h):
            j = t + h - WIN
            e = ew[t]
            if 0 <= j < len(rv) and e and e == e:
                ratios.append(rv[j] / e)
        ratios.sort()
        if not ratios:
            rows.append([now] * len(QUANTILES))
            continue
        rows.append([now * ratios[min(len(ratios) - 1, int(q * len(ratios)))] for q in QUANTILES])
    return [r[4] for r in rows], rows


def surface(closes, horizon=HORIZON):
    """Prévision complète pour le tableau de bord : {model, horizons, quantiles, z (h x q), median, note}."""
    note = ""
    if timesfm_available() and len(closes) > WIN + 64:
        try:
            med, q = timesfm_quantiles(rv_series(closes), horizon)
            return {"model": "TimesFM 3 (RV20)", "horizons": list(range(1, horizon + 1)), "quantiles": QUANTILES,
                    "z": q, "median": med, "note": ""}
        except Exception as e:
            note = f"TimesFM en échec : {str(e)[:160]}"
    med, q = ewma_quantiles(closes, horizon)
    return {"model": "EWMA (quantiles empiriques)", "horizons": list(range(1, horizon + 1)), "quantiles": QUANTILES,
            "z": q, "median": med, "note": note or ("TimesFM non installé" if not timesfm_available() else "")}


def volatility(closes):
    """(volatilité annualisée prévue sur les 20 prochaines séances, nom du modèle, note)."""
    ew = ewma_vol(closes)
    if timesfm_available() and len(closes) > WIN + 64:
        try:
            med, _ = timesfm_quantiles(rv_series(closes), RISK_HORIZON)
            v = float(med[RISK_HORIZON - 1])
            if math.isfinite(v) and v > 0:
                return v, "TimesFM 3 (RV20 à J+20)", f"EWMA de contrôle {ew:.1%}"
        except Exception as e:
            return ew, "EWMA (lambda 0,94)", f"TimesFM en échec : {str(e)[:120]}"
    return ew, "EWMA (lambda 0,94)", "" if timesfm_available() else "TimesFM non installé"


def risk_pct(vol):
    lo, hi = _f("GD_RISK_MIN_PCT", 1.0), _f("GD_RISK_MAX_PCT", 2.0)
    vlo, vhi = _f("GD_VOL_LOW", 0.20), _f("GD_VOL_HIGH", 0.50)
    if vol is None or not math.isfinite(vol):
        return lo
    if vol <= vlo:
        return hi
    if vol >= vhi:
        return lo
    return hi - (hi - lo) * (vol - vlo) / (vhi - vlo)


def evaluate(closes, start=200, step=5, h=RISK_HORIZON):
    """Comparaison hors échantillon : à chaque date t, prévision de la RV20 des 20 séances suivantes.
    Renvoie {modèle: {"mae", "rmse", "n"}} pour EWMA, naïf (RV20 du jour) et TimesFM s'il est disponible."""
    rv = rv_series(closes)
    ew = ewma_path(closes)
    errs = {"EWMA": [], "Naïf (RV20 du jour)": []}
    tfm = timesfm_available()
    if tfm:
        errs["TimesFM 3"] = []
    for t in range(start, len(closes) - h, step):
        j_now, j_fut = t - WIN, t + h - WIN
        if j_now < 64 or j_fut >= len(rv):
            continue
        actual = rv[j_fut]
        errs["EWMA"].append(ew[t] - actual)
        errs["Naïf (RV20 du jour)"].append(rv[j_now] - actual)
        if tfm:
            med, _ = timesfm_quantiles(rv[:j_now + 1], h)
            errs["TimesFM 3"].append(med[h - 1] - actual)
    return {k: {"mae": sum(abs(e) for e in v) / len(v), "rmse": math.sqrt(sum(e * e for e in v) / len(v)), "n": len(v)}
            for k, v in errs.items() if v}
