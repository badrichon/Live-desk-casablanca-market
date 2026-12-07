import json
from datetime import date

from atlasdesk import desk, llm
from test_desk import _bars, _patch, FakeLLM


def test_stale_data_skips_all_agents(monkeypatch, tmp_path):
    _patch(monkeypatch)
    monkeypatch.setenv("GD_MAX_DATA_AGE_DAYS", "1")
    client = llm.Gemini(dry_run=True)
    r = desk.run(client, "MUT", tmp_path, bars=_bars(), as_of=date(2026, 12, 1),
                 adaptive=True, use_news=False, use_fundamentals=False)
    assert r["route"] == "données périmées" and r["order"] is None
    assert client.usage.events == []


def test_failed_judge_never_replaces_valid_snapshot(monkeypatch, tmp_path):
    _patch(monkeypatch)
    client = FakeLLM({"verdict": "NO-GO", "decision": "no trade"})
    previous = desk.run(client, "MUT", tmp_path)
    desk.save_run(previous, tmp_path)

    def fail(*args):
        raise RuntimeError("hors ligne")

    monkeypatch.setattr(desk, "judge", fail)
    failed = desk.run(client, "MUT", tmp_path)
    desk.save_run(failed, tmp_path)
    assert failed["final"] == "INDISPONIBLE" and failed["order"] is None
    assert json.loads((tmp_path / "MUT-valid.run.json").read_text(encoding="utf-8"))["final"] == "NO-GO"


def test_api_budget_counts_failed_attempts(monkeypatch):
    from urllib.error import URLError
    import pytest
    client = llm.Gemini(api_key="test", max_calls=1, use_cache=False)
    def offline(*args, **kwargs):
        raise URLError("hors ligne")
    monkeypatch.setattr(llm.urllib.request, "urlopen", offline)
    with pytest.raises(URLError):
        client.ask("test", "flash", "", "")
    with pytest.raises(llm.GeminiError, match="Budget"):
        client.ask("test", "flash", "", "")
    assert client.usage.attempts == 1
    assert client.usage.events[0]["input"] is None


def test_challenge_hides_future_and_scores_vote(monkeypatch):
    import live_server as server
    monkeypatch.setattr(server, "challenge_rows", lambda: [
        dict(symbol="MUT", as_of="2024-12-09", close="42", fwd_20d=".03", final="NO-GO")])
    monkeypatch.setattr(server.bvc, "local_file", lambda s: None)
    case = server.challenge()
    assert "verdict" not in case and "return" not in case and "fwd_20d" not in case
    result = server.reveal(dict(id=case["id"], choice="attendre", probability=.5))
    assert result["brier"] == .25 and result["return"] == .03


def test_news_reading_is_single_call_and_cannot_order(monkeypatch, tmp_path):
    _patch(monkeypatch)
    original = desk.data.metrics
    monkeypatch.setattr(desk.data, "metrics", lambda bars: {**original(bars), "market_confirms": False})
    client = FakeLLM({"verdict": "GO"})
    r = desk.run(client, "MUT", tmp_path, adaptive=True, news_trigger=True)
    assert [c[0] for c in client.calls] == ["lecture"]
    assert r["route"] == "lecture" and r["order"] is None
    desk.save_run(r, tmp_path)
    again = desk.run(client, "MUT", tmp_path, adaptive=True, news_trigger=True)
    assert again["route"] == "inchangé" and len(client.calls) == 1
