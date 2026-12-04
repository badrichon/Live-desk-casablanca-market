"""Offline: fake prices, fake news and a fake model. Checks the pipeline order (Neon -> Hydrogen -> Argon -> Carbon ->
Python rules -> order), the French BVC context and that a failing agent never stops the run."""
import json
import tempfile
from datetime import date, timedelta

from atlasdesk import data, desk, judge as judge_mod, news_ma
from atlasdesk.llm import Usage


def _tmp():
    return tempfile.mkdtemp(prefix="gd-test-")


LAWS_OK = {"p_win": 0.55, "thesis": "tendance intacte après le repli", "edge": "Les acheteurs défendent la MM50. Les vendeurs sont en retard.",
           "other_side": "vendeurs de momentum tardifs", "invalidation": "clôture sous la MM50", "paid_risks": ["tendance"], "unpaid_risks": [],
           "oos_end": "2026-11-20", "backtest_recent_return": 0.08, "backtest_older_return": 0.10, "embargo_bars": 60,
           "max_lookback_bars": 50, "horizon_bars": 20}

PLAN = {"direction": "long", "horizon": "4 semaines", "thesis": "tendance intacte", "invalidation": "clôture sous la MM50",
        "strategies": [{"name": "mm_20_50", "type": "sma_cross", "params": {"fast": 20, "slow": 50}, "rules": "investi si MM20 > MM50"}],
        "key_risks": ["résultats"]}

COMMITTEE = ("BULL (haussier) : tendance. BEAR (baissier) : valorisation tendue, RSI proche de 70, volumes en baisse les jours de hausse, "
             "un retour vers la MM50 coûterait 4 %. RISQUE : gap. PM DECISION : achat (long), taille petite")


class FakeLLM:
    def __init__(self, verdict, brain_ok=True):
        self.usage, self.verdict, self.brain_ok, self.calls = Usage(), verdict, brain_ok, []

    def ask(self, role, model, system, prompt, json_mode=False, schema=None):
        self.calls.append((role, model, prompt))
        if role == "brain":
            if not self.brain_ok:
                raise RuntimeError("Le modèle gemini-2.5-flash n'a pas de quota gratuit")
            return json.dumps(PLAN)
        if role == "hydrogen":
            return "Hydrogen : le croisement MM20/MM50 bat l'achat-conservation."
        if role == "committee":
            return COMMITTEE
        return json.dumps(self.verdict)


def _bars(n=300):
    d0 = date(2025, 9, 1)
    return [((d0 + timedelta(days=i)).isoformat(), 90 + i * .1, 91 + i * .1, 89 + i * .1, 90 + i * .1, 1e5) for i in range(n)]


def _patch(mp):
    mp.setenv("GD_MAX_DATA_AGE_DAYS", "100000")   # fake bars are old
    mp.setenv("GD_TIMESFM", "0")
    bars = _bars()
    mp.setattr(data, "daily_bars", lambda s, days=400: bars)
    mp.setattr(news_ma, "collect", lambda s, days=30, limit=12: (
        [{"date": "2026-11-20", "source": "Médias24", "titre": "Mutandis publie son chiffre d'affaires", "url": "https://x", "resume": ""}],
        ["Médias24 : 10 articles lus, 1 sur Mutandis"]))
    from atlasdesk import fundamentals
    mp.setattr(fundamentals, "latest", lambda s, as_of=None, n=2, max_chars=3000:
               "FONDAMENTAUX : derniers communiqués\n--- 2026-11-02 · Mutandis - indicateurs T3 2026 (https://x)\nCA +29 %")
    mp.setattr(judge_mod, "judge", lambda llm, sym, mt, st, mand, dry_run=False: (judge_mod.parse_json(llm.ask("judge", "gemini-2.5-pro", "", judge_mod._prompt(sym, mt, st, mand))), "fake"))
    mp.setattr(desk, "judge", judge_mod.judge)


def test_pipeline_order_and_go_smaller(monkeypatch):
    _patch(monkeypatch)
    llm = FakeLLM({"verdict": "GO", "decision": "long", "entry": 119.9, "stop": 114.9, "target": 132.4, "reasons": ["r"], **LAWS_OK})
    r = desk.run(llm, "MUT", _tmp(), capital=10_000)
    assert [c[0] for c in llm.calls] == ["brain", "hydrogen", "committee", "judge"]     # Neon first, Carbon last
    assert "Mutandis publie" in llm.calls[0][2] and "Bourse de Casablanca" in llm.calls[0][2]   # Neon sees French news + BVC context
    assert "sma_cross(fast=20, slow=50)" in llm.calls[1][2] and "0.65 % par ordre" in llm.calls[1][2]  # Hydrogen backtests Neon's plan
    judge_prompt = llm.calls[3][2]
    assert "le croisement MM20/MM50" in judge_prompt and "PM DECISION" in judge_prompt and "RÈGLES DURES" in judge_prompt
    assert "min_adv_mad" in judge_prompt and "MAD" in judge_prompt
    assert r["calc"]["risk_pct"] == 2.0                                     # calm fake prices: the 2 % ceiling
    assert r["rules"]["verdict"] == "GO SMALLER" and abs(r["calc"]["position_pct_capital"] - 20) < 1e-6
    assert r["final"] == "GO SMALLER" and r["order"]["side"] == "buy" and r["order"]["currency"] == "MAD"
    md = desk.report_md(r, llm.usage.table())
    assert "Bourse de Casablanca" in md and md.index("Thèse et plan de test de Neon") < md.index("Ce que chaque agent a dit")


def test_neon_fails_default_plan(monkeypatch):
    _patch(monkeypatch)
    llm = FakeLLM({"verdict": "NO-GO", "decision": "no trade", "reasons": ["r"]}, brain_ok=False)
    r = desk.run(llm, "MUT", _tmp(), capital=10_000)
    assert r["stages"][0]["status"].startswith("échec") and "quota" in r["stages"][0]["stderr"]
    assert "par défaut" in llm.calls[1][2]                                  # Hydrogen still runs, on the default plan
    assert r["final"] == "NO-GO" and r["judge_engine"] == "fake"


def test_rules_override_model(monkeypatch):
    _patch(monkeypatch)
    llm = FakeLLM({"verdict": "GO", "decision": "long", "entry": 119.9, "stop": 119.5, "target": 130, "reasons": ["r"], **LAWS_OK})
    r = desk.run(llm, "MUT", _tmp(), capital=10_000)
    assert r["final"] == "NO-GO" and r["order"] is None   # stop 0.4 away < 0.5 ATR: rules win over the model's GO


def test_thin_stock_is_blocked(monkeypatch):
    _patch(monkeypatch)
    thin = [b[:5] + (100.0,) for b in _bars()]               # 100 shares a day ~ 12 000 MAD
    monkeypatch.setattr(data, "daily_bars", lambda s, days=400: thin)
    llm = FakeLLM({"verdict": "GO", "decision": "long", "entry": 119.9, "stop": 114.9, "target": 132.4, "reasons": ["r"], **LAWS_OK})
    r = desk.run(llm, "MUT", _tmp(), capital=10_000)
    assert r["final"] == "NO-GO" and "liquidité" in r["rules"]["reasons"][0]


def test_target2_fallback_when_judge_gives_none():
    v = desk.add_targets({"decision": "long", "entry": 100.0, "stop": 96.0})
    assert v["target_1"] == 104.0 and v["target_2"] == 110.0 and v["target"] == 110.0   # 2.5R fallback


def test_tradingview_script_has_the_levels(monkeypatch):
    from atlasdesk import pine
    _patch(monkeypatch)
    llm = FakeLLM({"verdict": "GO", "decision": "long", "entry": 119.9, "stop": 114.9, "target": 132.4, "reasons": ["r"], **LAWS_OK})
    r = desk.run(llm, "MUT", _tmp(), capital=10_000)
    s = pine.write(r, _tmp(), "20260101-0000").read_text(encoding="utf-8")
    assert s.startswith("//@version=6")
    for v in ('input.float(119.9, "Entry")', 'input.float(114.9, "Stop")', 'input.float(124.9, "Target 1")', 'input.float(132.4, "Target 2")',
              'input.string("long", "Side"', 'input.string("GO SMALLER", "Verdict"'):
        assert v in s, v


def test_tradingview_template():
    from pathlib import Path
    from atlasdesk import pine
    assert (Path(pine.__file__).parent / "pine_template.pine").read_text(encoding="utf-8") == pine.generic()
