"""L'œil humain : annotations du superviseur, lues par les agents.

reports/live/human.json :
  news  : {url: {"tag": "important" | "bruit", "note": str, "symbol": str, "title": str, "time": iso}}
  notes : {TICKER: [{"time": iso, "text": str}]}
- Un article marqué « bruit » est retiré de ce que lisent les agents.
- Un article « important » et les notes libres sont placés en tête du dossier, sous « NOTES DU SUPERVISEUR HUMAIN ».
"""
import json
import threading
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PATH = ROOT / "reports" / "live" / "human.json"
_lock = threading.Lock()


def load():
    if PATH.exists():
        try:
            return json.loads(PATH.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    return {"news": {}, "notes": {}}


def save(d):
    PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(PATH)


def tag_news(url, tag=None, note="", symbol="", title=""):
    with _lock:
        d = load()
        if not tag and not note:
            d["news"].pop(url, None)
        else:
            d["news"][url] = {"tag": tag, "note": note.strip()[:600], "symbol": symbol.upper(), "title": title[:300],
                              "time": datetime.now().isoformat(timespec="seconds")}
        save(d)
        return d["news"].get(url)


def add_note(symbol, text):
    with _lock:
        d = load()
        item = {"time": datetime.now().isoformat(timespec="seconds"), "text": text.strip()[:800]}
        d["notes"].setdefault(symbol.upper(), []).append(item)
        d["notes"][symbol.upper()] = d["notes"][symbol.upper()][-20:]
        save(d)
        return item


def noise_urls():
    return {u for u, v in load()["news"].items() if v.get("tag") == "bruit"}


def context(symbol, limit=8):
    """Texte pour les agents, ou "" s'il n'y a aucune annotation pour cette valeur."""
    d, s = load(), symbol.upper()
    imp = [v for v in d["news"].values() if v.get("tag") == "important" and v.get("symbol") in (s, "")]
    notes = d["notes"].get(s, [])[-limit:]
    if not imp and not notes:
        return ""
    lines = ["NOTES DU SUPERVISEUR HUMAIN (à prendre en compte, sans remplacer les règles de risque) :"]
    lines += [f"- [{v['time'][:10]}] Article jugé important : {v['title']}" + (f" — {v['note']}" if v.get("note") else "")
              for v in imp[-limit:]]
    lines += [f"- [{n['time'][:16]}] {n['text']}" for n in notes]
    return "\n".join(lines)
