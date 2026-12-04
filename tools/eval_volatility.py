"""Compare TimesFM 3, EWMA et la prévision naïve pour la volatilité des 20 prochaines séances, hors échantillon.

Usage : .venv\\Scripts\\python.exe tools\\eval_volatility.py MUT [IAM ...]
À chaque date t (toutes les 5 séances), chaque modèle ne voit que les cours jusqu'à t et prévoit la volatilité réalisée
des séances t+1..t+20 ; l'erreur est mesurée contre la réalité (MAE et RMSE, en points de volatilité annualisée).
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from atlasdesk import bvc, forecast  # noqa: E402

for sym in sys.argv[1:] or ["MUT"]:
    closes = [b[4] for b in bvc.daily_bars(sym, 1000)]
    t0 = time.time()
    res = forecast.evaluate(closes)
    print(f"\n{sym} ({len(closes)} séances, {time.time() - t0:.0f} s) - erreur de prévision de la volatilité à 20 séances")
    for name, r in sorted(res.items(), key=lambda kv: kv[1]["mae"]):
        print(f"  {name:22s} MAE {r['mae'] * 100:5.2f} pts   RMSE {r['rmse'] * 100:5.2f} pts   ({r['n']} prévisions)")
