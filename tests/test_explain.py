"""Lecture des délibérations pour l'interface (atlasdesk/explain.py) : une panne n'est jamais un NO-GO, le fil ne peut que
descendre après Carbon, l'argument décisif est bien l'étape qui fixe le niveau final. Aucun appel à Gemini."""
from datetime import date

from atlasdesk import explain

NEON_LONG = {"stage": "Neon (thèse)", "status": "ok", "output": '{"direction": "long", "thesis": "tendance intacte"}'}
HYDROGEN = {"stage": "Hydrogen (test)", "status": "ok", "output": "Synthèse\n--- Données brutes ---\nCAGR 8 %"}
ARGON = {"stage": "Argon (débat)", "status": "ok", "output": "**BULL** tendance **BEAR** valorisation tendue **RISQUE** gap"}


def _run(verdict="GO SMALLER", rules="GO", final=None, laws=None, **extra):
    run = {"stages": [NEON_LONG, HYDROGEN, ARGON], "judge_engine": "gemini",
           "judge": {"verdict": verdict, "reasons": ["valorisation tendue"], "conflicts": ["Argon contre Neon sur le RSI"]},
           "rules": {"verdict": rules, "reasons": []}, "final": final or verdict,
           "metrics": {"date": "2026-12-03", "last_close": 100.0, "sma20": 98.0, "sma50": 95.0,
                       "avg_value_mad_20d": 800_000, "rel_volume_5_20": 1.2, "updown_value_20d": 1.4}}
    if laws is not None:
        run["laws"] = {"results": laws}
    run.update(extra)
    return run


def _by_key(st):
    return {s["key"]: s for s in st}


def test_credit_failure_is_a_breakdown_not_a_nogo():
    run = {"stages": [{"stage": "Neon (thèse)", "status": "échec", "stderr": "402 RESOURCE_EXHAUSTED: credits are depleted"}],
           "judge_engine": "échec", "judge": {"verdict": "NO-GO", "reasons": ["402 credits are depleted"]}, "final": "NO-GO"}
    s = explain.summary(run)
    assert s["state"] == "panne" and s["final"] == "INDISPONIBLE"
    assert s["cause"] == "Crédits Gemini épuisés (erreur 402)"
    st = _by_key(explain.path(run))
    assert st["neon"]["status"] == "panne" and st["neon"]["decisive"]
    assert st["regles"]["status"] == "ignoré" and st["lois"]["status"] == "ignoré"
    assert st["verdict"]["status"] == "panne" and st["verdict"]["level"] == 0
    assert "Ce n'est pas un NO-GO" in explain.statement(run, list(st.values()), [])


def test_failure_causes_are_recognised():
    assert explain.failure_cause("429 quota exceeded") == "Quota Gemini dépassé (erreur 429)"
    assert explain.failure_cause("Read timed out") == "Délai dépassé"
    assert explain.failure_cause("", None) is None


def test_rules_and_laws_can_only_lower_the_thread():
    laws = [{"law": "fresh", "name": "Cours frais", "status": "fail", "detail": "10 jours"},
            {"law": "edge", "name": "Avantage", "status": "pass", "detail": "ok"}]
    st = _by_key(explain.path(_run(verdict="GO SMALLER", rules="GO", final="NO-GO", laws=laws)))
    assert st["neon"]["level"] == 3 and st["carbon"]["level"] == 2
    assert st["regles"]["level"] == 2          # GO des règles ne remonte pas au-dessus de Carbon
    assert st["lois"]["level"] == 1 and st["lois"]["decisive"]
    assert "Cours frais" in st["lois"]["stance"]
    assert st["verdict"]["level"] == 1
    assert sum(s["decisive"] for s in st.values()) == 1


def test_carbon_is_decisive_when_nothing_changes_after_it():
    st = _by_key(explain.path(_run(verdict="GO SMALLER", laws=[])))
    assert st["carbon"]["decisive"] and not st["lois"]["decisive"]
    assert any(p["label"] == "Désaccords tranchés" for p in st["carbon"]["proof"])


def test_old_archive_infers_a_law_block():
    st = _by_key(explain.path(_run(verdict="GO SMALLER", rules="GO", final="NO-GO")))
    assert st["lois"]["status"] == "absent" and st["lois"]["level"] == 1 and st["lois"]["decisive"]
    assert "archive" in st["lois"]["stance"]


def test_adaptive_route_makes_no_gemini_call():
    run = {"route": "veille", "final": "NO-GO", "stages": [], "rules": {"reasons": ["rien de neuf"]}}
    assert explain.summary(run)["state"] == "tri"
    st = _by_key(explain.path(run))
    assert all(st[k]["status"] == "ignoré" for k in ("neon", "hydrogen", "argon", "carbon"))
    assert st["tri"]["decisive"]


def test_gates_measure_distance_to_threshold():
    m = {"date": "2026-11-27", "last_close": 90.0, "sma20": 92.0, "sma50": 95.0, "avg_value_mad_20d": 300_000,
         "rel_volume_5_20": 1.3, "updown_value_20d": float("inf")}
    gs = {g["key"]: g for g in explain.gates(m, today=date(2026, 12, 7), kill=True,
                                             mandate={"min_adv_mad": 500_000}, law_mandate={"max_data_age_days": 4},
                                             thresholds={"rel_volume": 1.0, "updown": 1.0})}
    assert not gs["liquidite"]["ok"] and "200 000 MAD" in gs["liquidite"]["need"].replace(" ", " ")
    assert not gs["tendance"]["ok"] and "MM50" in gs["tendance"]["need"] and gs["tendance"]["need"][0].isupper()
    assert gs["volume"]["ok"] and gs["accumulation"]["ok"] and gs["accumulation"]["value"] == 99.0
    assert not gs["fraicheur"]["ok"] and gs["fraicheur"]["value"] == 10
    assert not gs["arret"]["ok"]


def test_french_number_format():
    assert explain.fr(1056.56) in ("1 056,56", "1 056,56")
    assert explain.fr(2_429_657, 0).replace(" ", " ") == "2 429 657"
