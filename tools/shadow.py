"""Mesure rétrospective du tri, sans appeler Gemini ni modifier les journaux de décision."""
import json
from datetime import date
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from atlasdesk import bvc, data, desk
from tools.replay import read_details


def evaluate(directory):
    prices = {}
    counts = {}
    cases = reference = retained = skipped_buy = 0
    for row in read_details(directory / "replay_details.csv"):
        if row.get("dry_run") != "0" or row["final"] not in ("GO", "GO SMALLER", "NO-GO"):
            continue
        s, day = row["symbol"], row["as_of"]
        if s not in prices:
            prices[s] = bvc.daily_bars(s, 5000, adjust=False) if bvc.local_file(s) else []
        bars = [b for b in prices[s] if b[0] <= day][-500:]
        if len(bars) < 51:
            continue
        # Le tri utilise le montant échangé sur cours ajustés à la date du cas.
        bars = bvc.adjust_tuples(bars, s)
        m = {**data.confirmation(bars), "date": bars[-1][0],
             "avg_value_mad_20d": sum(b[4] * b[5] for b in bars[-20:]) / 20,
             "zero_volume_days_20d": sum(b[5] <= 0 for b in bars[-20:])}
        mode = desk.classify(m, date.fromisoformat(day))[0]
        counts[mode] = counts.get(mode, 0) + 1
        cases += 1
        calls = int(row.get("gemini_calls") or 0)
        reference += calls
        if mode == "comité":
            retained += calls
        elif row["final"].startswith("GO"):
            skipped_buy += 1
    return dict(cases=cases, routes=counts, reference_calls=reference, projected_calls=retained,
                skipped_buys=skipped_buy)


if __name__ == "__main__":
    print(json.dumps(evaluate(ROOT / "reports"), ensure_ascii=False, indent=2))
