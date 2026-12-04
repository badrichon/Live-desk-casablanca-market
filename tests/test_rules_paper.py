"""Hard rules, sizing and local paper trading, offline."""
import os

from atlasdesk import desk, paper_local, rules

LIQUID = {"avg_value_mad_20d": 5_000_000, "zero_volume_days_20d": 0}


def plan(e=100, s=95, t=112.5, d="long"):
    return {"decision": d, "entry": e, "stop": s, "target": t}


def calc(qty=20, rr=2.5, atr=1.0, pos=20.0, gap=0.1):
    return {"quantity": qty, "reward_risk": rr, "stop_in_atr": atr, "position_pct_capital": pos, "entry_vs_last_pct": gap, "position_mad": 2000}


def test_rules():
    assert rules.check(plan(), calc(), 10_000, m=LIQUID)[0] == "GO"
    assert rules.check(plan(), calc(rr=1.2), 10_000)[0] == "NO-GO"
    assert rules.check(plan(s=105), calc(), 10_000)[0] == "NO-GO"              # stop above entry on a long
    v, why, f = rules.check(plan(), calc(pos=40), 10_000)
    assert v == "GO SMALLER" and abs(f - .5) < 1e-9
    assert rules.check(plan(), calc(atr=.2), 10_000)[0] == "NO-GO"
    assert rules.combine("GO", "NO-GO") == "NO-GO" and rules.combine("GO SMALLER", "GO") == "GO SMALLER"
    open("KILL", "w").close()
    try:
        assert rules.check(plan(), calc(), 10_000)[0] == "NO-GO"
    finally:
        os.remove("KILL")


def test_long_only_at_the_bvc():
    v, why, _ = rules.check(plan(e=100, s=105, t=90, d="short"), calc(), 10_000, m=LIQUID)
    assert v == "NO-GO" and "découvert" in why[0]


def test_liquidity_filter_blocks_thin_stocks():
    v, why, _ = rules.check(plan(), calc(), 10_000, m={"avg_value_mad_20d": 120_000, "zero_volume_days_20d": 0})
    assert v == "NO-GO" and "liquidité trop faible" in why[0]
    assert rules.check(plan(), calc(), 10_000, m={"avg_value_mad_20d": 5e6, "zero_volume_days_20d": 6})[0] == "NO-GO"


def test_risk_between_one_and_two_percent_by_volatility():
    assert rules.mandate()["max_risk_pct"] == 2.0 and rules.mandate()["max_position_pct"] == 20.0   # the defaults
    p = {"decision": "long", "entry": 100, "stop": 95, "target": 112.5}
    calm = desk.sizing(p, {"atr14": 2.0, "last_close": 100.0, "risk_pct": 2.0}, 100_000)
    wild = desk.sizing(p, {"atr14": 2.0, "last_close": 100.0, "risk_pct": 1.0}, 100_000)
    assert abs(calm["risk_mad"] - 2_000) < 1e-9 and abs(wild["risk_mad"] - 1_000) < 1e-9
    crazy = desk.sizing(p, {"atr14": 2.0, "last_close": 100.0, "risk_pct": 9.0}, 100_000)
    assert crazy["risk_pct"] == 2.0                                          # never above the ceiling
    tight = {"decision": "long", "entry": 100, "stop": 99, "target": 102.5}
    c = desk.sizing(tight, {"atr14": 2.0, "last_close": 100.0, "risk_pct": 1.0}, 10_000)   # 100 shares = 100 % of capital
    v, _, f = rules.check(tight, c, 10_000)
    assert v == "GO SMALLER" and abs(c["quantity"] * f * 100 / 10_000 - 0.20) < 1e-9


def test_risk_pct_follows_forecast_volatility():
    from atlasdesk import forecast
    assert forecast.risk_pct(0.10) == 2.0 and forecast.risk_pct(0.80) == 1.0
    assert abs(forecast.risk_pct(0.35) - 1.5) < 1e-9


def test_volatility_series_alignment(monkeypatch):
    from atlasdesk import forecast
    monkeypatch.setenv("GD_TIMESFM", "0")
    closes = [100 * (1.01 if i % 2 else 0.99) ** (i % 7) for i in range(200)]
    rv = forecast.rv_series(closes)
    assert len(rv) == len(closes) - forecast.WIN                  # rv[k] ends at price k + 20
    ew = forecast.ewma_path(closes)
    assert ew[-1] == forecast.ewma_vol(closes) and ew[19] != ew[19]  # nan before 21 prices
    sf = forecast.surface(closes, horizon=5)
    assert sf["model"].startswith("EWMA") and len(sf["z"]) == 5 and len(sf["z"][0]) == 9
    assert all(row == sorted(row) for row in sf["z"])              # quantiles increase


def test_local_paper_stop_and_targets(tmp_path):
    book = paper_local.load_book(tmp_path)
    o = {"symbol": "MUT", "side": "buy", "qty": 10, "entry": 100.0, "stop": 95.0, "target_1": 105.0, "target_2": 112.5, "target": 112.5}
    ok, _ = paper_local.open_position(book, o, today="2026-11-20")
    assert ok and abs(book["cash"] - (100_000 - 1_000 * 1.0065)) < 1e-6
    bars = {"MUT": [("2026-11-20", 100, 101, 99, 100, 1e4), ("2026-11-21", 101, 106, 100, 105, 1e4), ("2026-11-24", 104, 113, 103, 112, 1e4)]}
    ev = paper_local.mark(book, bars)
    assert len(ev) == 2 and "MUT" not in book["positions"]                     # half at T1, rest at T2
    assert book["cash"] > 100_000                                              # a winning round trip after fees
    paper_local.save_book(tmp_path, book)
    assert paper_local.load_book(tmp_path)["history"][-1]["action"].startswith("vente")
