"""Moteur live, hors ligne : veto, exécution simulée, arrêt d'urgence, budget, annotations humaines."""
import time

import pytest

from atlasdesk import human, live, paper_local

ORDER = {"symbol": "MUT", "side": "buy", "qty": 20.4, "entry": 220.0, "stop": 210.0, "target_1": 230.0, "target_2": 245.0,
         "target": 245.0, "verdict": "GO", "currency": "MAD"}


@pytest.fixture
def eng(tmp_path, monkeypatch):
    monkeypatch.setattr(live, "OUT", tmp_path)
    monkeypatch.setattr(live, "LIVE", tmp_path / "live")
    monkeypatch.setattr(live, "ROOT", tmp_path)
    monkeypatch.setattr(human, "PATH", tmp_path / "live" / "human.json")
    monkeypatch.setenv("GD_KILL_SWITCH", str(tmp_path / "KILL"))
    return live.Engine()


def test_veto_cancels_and_approve_fills(eng, tmp_path):
    eng._add_pending({"order": ORDER, "final": "GO"})
    oid = next(iter(eng.pending))
    ok, _ = eng.veto(oid)
    assert ok and not eng.pending and eng.events[-1]["kind"] == "order_vetoed"
    assert paper_local.load_book(tmp_path)["positions"] == {}
    eng._add_pending({"order": ORDER, "final": "GO"})
    ok, msg = eng.approve(next(iter(eng.pending)))
    book = paper_local.load_book(tmp_path)
    assert ok and book["orders"][0]["symbol"] == "MUT" and book["orders"][0]["qty"] == 20 and not book["positions"]   # ordre limite, pas encore exécuté


def test_autopilot_fills_after_veto_delay_but_not_under_kill(eng, tmp_path):
    eng.update_settings(veto_seconds=0)
    eng._add_pending({"order": ORDER, "final": "GO"})
    waiting = dict(eng.pending)
    eng.set_kill(True)
    assert not eng.pending                                    # l'arrêt d'urgence annule les ordres en attente…
    eng._add_pending({"order": ORDER, "final": "GO"})
    assert not eng.pending                                    # …refuse les nouveaux…
    ok, msg = eng._fill(next(iter(waiting.values())), "test")  # …et bloque toute exécution
    assert not ok and "arrêt" in msg
    eng.set_kill(False)
    eng._add_pending({"order": ORDER, "final": "GO"})
    p = eng.pending.popitem()[1]
    assert eng._fill(p, "auto")[0] and paper_local.load_book(tmp_path)["orders"][0]["symbol"] == "MUT"


def test_budget_blocks_new_analyses(eng):
    eng.update_settings(max_calls_day=3)
    ok, msg = eng.request_analysis("MUT", "test")
    assert not ok and "budget" in msg
    eng.update_settings(max_calls_day=40)
    assert eng.request_analysis("MUT", "test")[0] and not eng.request_analysis("MUT", "doublon")[0]


def test_human_notes_reach_agents_and_noise_is_hidden(eng):
    human.tag_news("https://x/a", "bruit", symbol="MUT", title="Rumeur")
    human.tag_news("https://x/b", "important", note="Résultats solides", symbol="MUT", title="CA +29 %")
    human.add_note("MUT", "Attendre une cassure de 235 MAD avec volumes.")
    assert human.noise_urls() == {"https://x/a"}
    ctx = human.context("MUT")
    assert "SUPERVISEUR HUMAIN" in ctx and "CA +29 %" in ctx and "Résultats solides" in ctx and "235 MAD" in ctx
    assert human.context("IAM") == ""


def test_close_position_by_supervisor(tmp_path):
    book = paper_local.load_book(tmp_path)
    paper_local.open_position(book, ORDER, today="2026-11-20")
    ok, msg = paper_local.close_position(book, "MUT", 225.0, "2026-11-27")
    assert ok and "MUT" not in book["positions"] and book["history"][-1]["action"].startswith("vente")
    assert not paper_local.close_position(book, "MUT", 225.0)[0]


def test_limit_order_fills_only_when_touched_partially_with_spread(tmp_path, monkeypatch):
    monkeypatch.setenv("GD_SPREAD_BPS", "20")
    book = paper_local.load_book(tmp_path)
    ok, _ = paper_local.place_order(book, {**ORDER, "qty": 80}, today="2026-11-20")      # 80 x 220 = 17 600 MAD < plafond de 20 %
    assert ok and book["orders"][0]["remaining"] == 80 and paper_local.available_cash(book) < book["cash"]
    bars = {"MUT": [("2026-11-23", 225, 226, 221, 224, 5000),     # plus bas 221 > limite 220 : rien
                    ("2026-11-24", 219, 222, 218, 221, 400),      # touché, mais 10 % de 400 titres = 40 seulement
                    ("2026-11-25", 221, 223, 219.5, 222, 5000)]}  # le reste : 40 titres à 220 (limite)
    ev = paper_local.process_orders(book, bars)
    pos = book["positions"]["MUT"]
    assert pos["qty"] == 80 and not book["orders"] and any("partiel" in e for e in ev)
    first = [h for h in book["history"] if h["action"] == "achat (ordre limite)"][0]
    assert abs(first["price"] - 219 * 1.002) < 1e-9                  # meilleur prix (ouverture 219) + écart 0,2 %
    assert abs(pos["entry"] - (40 * 219 * 1.002 + 40 * 220 * 1.002) / 80) < 1e-9


def test_limit_order_expires(tmp_path):
    book = paper_local.load_book(tmp_path)
    paper_local.place_order(book, ORDER, today="2026-11-20")
    bars = {"MUT": [(f"2026-11-2{i}", 230, 231, 229, 230, 9000) for i in range(3, 7)]}
    ev = paper_local.process_orders(book, bars)
    assert not book["orders"] and not book["positions"] and any("expiré" in e for e in ev)
    assert paper_local.available_cash(book) == book["cash"] == 100_000       # liquidités libérées


def test_notifications_off_by_default_and_texts(monkeypatch):
    from atlasdesk import notify
    for k in ("GD_NTFY_TOPIC", "GD_TELEGRAM_TOKEN", "GD_TELEGRAM_CHAT_ID"):
        monkeypatch.delenv(k, raising=False)
    assert not notify.configured()
    sent = []
    monkeypatch.setattr(notify, "send", lambda t, b: sent.append((t, b)))
    notify.on_event({"kind": "order_pending", "order": ORDER, "veto_seconds": 120})
    assert sent == []                                            # rien sans canal configuré
    monkeypatch.setenv("GD_NTFY_TOPIC", "test-topic")
    notify.on_event({"kind": "order_pending", "order": ORDER, "veto_seconds": 120})
    notify.on_event({"kind": "verdict", "symbol": "MUT", "final": "NO-GO", "reasons": []})   # un NO-GO ne réveille personne
    assert len(sent) == 1 and "MUT" in sent[0][1] and "Veto" in sent[0][1]


def test_pending_orders_survive_a_restart(eng, tmp_path):
    eng._add_pending({"order": ORDER, "final": "GO"})
    oid = next(iter(eng.pending))
    again = live.Engine()                                         # redémarrage du serveur
    assert oid in again.pending and again.pending[oid]["deadline"] >= time.time() + 100   # délai de veto complet
    again.veto(oid)
    assert live.Engine().pending == {}


def test_lock_blocks_a_second_owner_and_recovers_from_dead_ones(tmp_path, monkeypatch):
    from atlasdesk import lock
    monkeypatch.setattr(lock, "DIR", tmp_path)
    lock.acquire("replay")
    assert lock.owner("replay") == __import__("os").getpid()
    (tmp_path / "other.lock").write_text("999999\n")               # processus mort : verrou repris
    lock.acquire("other")
    import subprocess, sys
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        (tmp_path / "busy.lock").write_text(f"{child.pid}\n")      # processus vivant : refus
        with pytest.raises(lock.Busy):
            lock.acquire("busy")
        assert child.poll() is None                                  # la vérification n'a PAS tué le processus
    finally:
        child.kill()
    lock.release("replay")
    assert not (tmp_path / "replay.lock").exists()


def test_events_rotate_by_month(tmp_path, monkeypatch):
    import json as _json
    from datetime import date as _date
    monkeypatch.setattr(live, "LIVE", tmp_path)
    lines = [{"id": 1, "t": "2026-10-30T10:00:00", "kind": "news"}, {"id": 2, "t": "2026-11-02T09:00:00", "kind": "verdict"}]
    (tmp_path / "events.jsonl").write_text("\n".join(_json.dumps(x) for x in lines) + "\n", encoding="utf-8")
    assert live.rotate_events(_date(2026, 11, 29)) == 1
    assert '"id": 2' in (tmp_path / "events.jsonl").read_text(encoding="utf-8")
    assert '"id": 1' in (tmp_path / "archive" / "events-2026-10.jsonl").read_text(encoding="utf-8")
    assert live.rotate_events(_date(2026, 11, 29)) == 0                     # rien de plus à archiver
