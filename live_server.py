"""Atlas Desk · Live : interface en direct des agents IA sur la Bourse de Casablanca.

Lancer :  .venv\\Scripts\\python.exe live_server.py        puis ouvrir http://localhost:8600
Simulation uniquement (portefeuille fictif local, aucun ordre réel). Les cours sont ceux de la dernière séance.
Modèles : gemini-flash-latest pour les 4 agents (GD_LIVE_KEEP_MODELS=1 pour garder ceux de .env).
"""
import asyncio
import json
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from fastapi import Body, FastAPI, HTTPException  # noqa: E402
from fastapi.responses import FileResponse, StreamingResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402

from atlasdesk.cli import load_env  # noqa: E402

load_env(str(ROOT / ".env"))
if os.environ.get("GD_LIVE_KEEP_MODELS") != "1":
    for role in ("STRATEGIST", "COLLECTOR", "ANALYST", "JUDGE"):
        os.environ[f"GD_MODEL_{role}"] = "gemini-flash-latest"
from atlasdesk.certs import env as ca_env  # noqa: E402

for k, v in ca_env().items():
    os.environ.setdefault(k, v)

from atlasdesk import bvc, data, human, live, paper_local  # noqa: E402

ENGINE = live.Engine()


@asynccontextmanager
async def lifespan(app):
    if os.environ.get("GD_LIVE_NO_THREADS") != "1":
        from atlasdesk import lock
        lock.acquire("live_server")      # deux serveurs analyseraient deux fois et paieraient deux fois
        ENGINE.start()
    yield
    ENGINE.stop()


app = FastAPI(title="Atlas Desk Live", lifespan=lifespan)


ALLOWED_HOSTS = {"localhost", "127.0.0.1", "[::1]"}
SYMBOL = __import__("re").compile(r"^[A-Za-z0-9]{1,8}$")
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
       "connect-src 'self'; font-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")


@app.middleware("http")
async def security(request, call_next):
    """Le Live Desk ne sert que cette machine :
    - nom d'hôte obligatoirement localhost / 127.0.0.1 (bloque le détournement de DNS, « DNS rebinding ») ;
    - toute action (POST) doit porter l'en-tête X-Live-Desk et venir de la page elle-même : un site extérieur ouvert
      dans le navigateur ne peut ni valider un achat, ni couper l'arrêt d'urgence (pas de CORS, donc pas de pré-vol accepté) ;
    - en-têtes de sécurité (pas d'affichage dans un cadre, politique de contenu stricte) et aucun cache."""
    from fastapi.responses import JSONResponse
    host = (request.headers.get("host") or "").rsplit(":", 1)[0].lower()
    if host not in ALLOWED_HOSTS and os.environ.get("GD_LIVE_ALLOW_HOST") != host:
        return JSONResponse({"detail": "hôte refusé"}, status_code=400)
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        origin = request.headers.get("origin")
        if request.headers.get("x-live-desk") != "1" or (origin and origin.split("//")[-1].rsplit(":", 1)[0].lower() not in ALLOWED_HOSTS):
            return JSONResponse({"detail": "requête refusée (origine non autorisée)"}, status_code=403)
    resp = await call_next(request)
    resp.headers.update({"X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer",
                         "Content-Security-Policy": CSP, "Cross-Origin-Opener-Policy": "same-origin"})
    if not request.url.path.startswith("/vendor/"):
        resp.headers["Cache-Control"] = "no-store"
    return resp


def _sym(symbol):
    if not SYMBOL.match(symbol or ""):
        raise HTTPException(400, "ticker invalide")
    return symbol.upper()
WEB = ROOT / "live_web"
app.mount("/static", StaticFiles(directory=WEB), name="static")
PLOTLY = Path(__import__("plotly").__file__).parent / "package_data" / "plotly.min.js"


@app.get("/")
def index():
    return FileResponse(WEB / "index.html")


@app.get("/vendor/plotly.min.js")
def plotly_js():
    return FileResponse(PLOTLY, media_type="application/javascript")


@app.get("/api/state")
def state():
    return ENGINE.snapshot()


@app.get("/api/news")
def news(symbol: str = "", limit: int = 120):
    symbol = _sym(symbol) if symbol else ""
    limit = max(1, min(limit, 400))
    tags = human.load()["news"]
    items = [n for n in ENGINE.news if not symbol or n["symbol"] == symbol.upper()][:limit]
    return [{**n, "human": tags.get(n.get("url"))} for n in items]


@app.get("/api/bars/{symbol}")
def bars(symbol: str, n: int = 260):
    s = _sym(symbol)
    if not bvc.local_file(s):
        raise HTTPException(404, "aucun fichier de cours pour cette valeur")
    try:
        b = data.daily_bars(s, 600)
    except (Exception, SystemExit) as e:
        raise HTTPException(503, str(e).splitlines()[0])
    book = paper_local.load_book(ROOT / "reports")
    trades = [h for h in book["history"] if h["symbol"] == s]
    run = ROOT / "reports" / f"{s}-latest.run.json"
    order = json.loads(run.read_text(encoding="utf-8")).get("order") if run.exists() else None
    return {"symbol": s, "source": bvc.SOURCE.get(s, ""), "bars": b[-n:], "trades": trades, "order": order,
            "notes": human.load()["notes"].get(s, [])}


@app.get("/api/decision/{symbol}")
def decision(symbol: str):
    """Le dossier d'une valeur : verdict, fil de l'idée entre les agents, preuves et seuils de bascule.
    Lecture des fichiers d'analyse uniquement : aucun appel à Gemini."""
    from atlasdesk import explain
    symbol = _sym(symbol)
    directory = ROOT / "reports"

    def load(name):
        p = directory / name
        try:
            return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
        except (OSError, json.JSONDecodeError):
            return None
    run = load(f"{symbol}-latest.run.json")
    out = explain.decision(run, load(f"{symbol}-valid.run.json"), kill=ENGINE.kill_on())
    out["symbol"], out["name"] = symbol, out.get("name") or bvc.company(symbol)["name"]
    return out


def challenge_rows():
    import csv
    path = ROOT / "reports" / "replay_details.csv"
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as f:
        return [r for r in csv.DictReader(f) if r.get("dry_run") == "0" and r.get("fwd_20d")
                and r.get("final") in ("GO", "GO SMALLER", "NO-GO") and SYMBOL.fullmatch(r["symbol"])]


def _challenge_bars(symbol):
    return bvc.daily_bars(symbol, 5000, adjust=False) if bvc.local_file(symbol) else []


@app.get("/api/challenge")
def challenge(index: int = 0):
    """Un cas historique coupé à sa date : rien de ce qui suit cette date n'est envoyé avant le vote."""
    rows = challenge_rows()
    if not rows:
        return {"available": False}
    index %= len(rows)
    row = rows[index]
    s, day = row["symbol"], row["as_of"]
    bars = [b for b in _challenge_bars(s) if b[0] <= day]
    ctx = data.confirmation(bars) if len(bars) >= 51 else {}
    closes = [b[4] for b in bars]
    adv = sum(b[4] * b[5] for b in bars[-20:]) / 20 if len(bars) >= 20 else None
    return {"available": True, "id": f"{s}_{day}", "index": index, "total": len(rows), "symbol": s,
            "name": bvc.company(s)["name"], "date": day, "close": float(row["close"]),
            "trend": closes[-1] / closes[-21] - 1 if len(closes) >= 21 else None,
            "volume": bars[-1][5] if bars else None, "bars": [[b[0], b[4], b[5]] for b in bars[-60:]],
            "context": {"above_sma50": bool(ctx.get("confirm_trend")), "rel_volume": ctx.get("rel_volume_5_20"),
                        "updown": ctx.get("updown_value_20d") if ctx.get("updown_value_20d") != float("inf") else None,
                        "adv_mad": adv, "sma50": sum(closes[-50:]) / 50 if len(closes) >= 50 else None}}


@app.post("/api/challenge/reveal")
def reveal(body: dict = Body(...)):
    from atlasdesk import explain
    row = next((r for r in challenge_rows() if f"{r['symbol']}_{r['as_of']}" == body.get("id")), None)
    if row is None:
        raise HTTPException(404, "Cas indisponible")
    p = body.get("probability")
    if type(p) not in (int, float) or not 0 <= p <= 1 or body.get("choice") not in ("acheter", "attendre"):
        raise HTTPException(400, "Vote et probabilité requis")
    change = float(row["fwd_20d"])
    key = f"{row['symbol']}-{row['as_of'].replace('-', '')}-replay"
    archive = ROOT / "reports" / "replay" / f"{key}-committee.json"
    debate = json.loads(archive.read_text(encoding="utf-8")) if archive.exists() else {}
    future = [b for b in _challenge_bars(row["symbol"]) if b[0] > row["as_of"]][:20]
    committee_buys = row["final"] in ("GO", "GO SMALLER")
    masi = float(row["masi_fwd_20d"]) if row.get("masi_fwd_20d") not in (None, "") else None
    pw = row.get("p_win")
    return {"return": change, "verdict": row["final"], "reason": row.get("blocked_by"),
            "reasons": explain.blocked_by(row.get("blocked_by")), "masi": masi,
            "committee_p_win": float(pw) if pw not in (None, "") else None,
            "you_right": (body["choice"] == "acheter") == (change > 0),
            "committee_right": committee_buys == (change > 0),
            "future": [[b[0], b[4], b[5]] for b in future],
            "debate": debate.get("argument"), "brier": (p - int(change > 0)) ** 2,
            "memory_risk": row.get("memory_risk") == "1"}


@app.get("/api/events")
def events(since: int = 0):
    return ENGINE.since(since)


@app.get("/api/stream")
async def stream(since: int = 0):
    async def gen():
        last = since
        yield "retry: 3000\n\n"
        while True:
            evs = ENGINE.since(last)
            for e in evs:
                last = e["id"]
                yield f"id: {e['id']}\ndata: {json.dumps(e, ensure_ascii=False, default=str)}\n\n"
            if not evs:
                yield ": ping\n\n"
            await asyncio.sleep(1.0)
    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


@app.post("/api/analyze/{symbol}")
def analyze(symbol: str):
    symbol = _sym(symbol)
    if not bvc.local_file(symbol):
        raise HTTPException(404, "aucun fichier de cours pour cette valeur")
    ok, msg = ENGINE.request_analysis(symbol, "demandée par le superviseur")
    return {"ok": ok, "message": msg}


@app.post("/api/orders/{oid}/veto")
def veto(oid: str):
    ok, msg = ENGINE.veto(oid)
    return {"ok": ok, "message": msg}


@app.post("/api/orders/{oid}/approve")
def approve(oid: str):
    ok, msg = ENGINE.approve(oid)
    return {"ok": ok, "message": msg}


@app.post("/api/positions/{symbol}/close")
def close(symbol: str):
    s = _sym(symbol)
    book = paper_local.load_book(ROOT / "reports")
    if s not in book["positions"]:
        raise HTTPException(404, f"aucune position {s}")
    last = data.raw_bars(s, 5)[-1]
    ok, msg = paper_local.close_position(book, s, last[4], last[0])
    paper_local.save_book(ROOT / "reports", book)
    ENGINE.emit("position_event", message=msg)
    return {"ok": ok, "message": msg}


@app.post("/api/kill")
def kill(body: dict = Body(...)):
    ENGINE.set_kill(bool(body.get("on")))
    return {"kill": ENGINE.kill_on()}


@app.post("/api/settings")
def settings(body: dict = Body(...)):
    return ENGINE.update_settings(**body)


@app.post("/api/news/tag")
def tag(body: dict = Body(...)):
    item = human.tag_news(body.get("url", ""), body.get("tag"), body.get("note", ""), body.get("symbol", ""), body.get("title", ""))
    ENGINE.emit("human", message=f"Article {'marqué ' + item['tag'] if item and item.get('tag') else 'annoté' if item else 'remis à zéro'} : "
                                f"{body.get('title', '')[:90]}", symbol=body.get("symbol", ""))
    return {"ok": True, "item": item}


@app.post("/api/notes")
def note(body: dict = Body(...)):
    s, text = str(body.get("symbol", "")).upper(), str(body.get("text", "")).strip()
    if not SYMBOL.match(s) or not bvc.local_file(s) or not text:
        raise HTTPException(400, "valeur et texte requis")
    item = human.add_note(s, text)
    ENGINE.emit("human", message=f"Note sur {s} : {text[:120]}", symbol=s)
    return {"ok": True, "item": item}


_PROOF = {"t": 0.0, "data": None}


@app.get("/api/proof")
def proof(refresh: int = 0):
    """La preuve : rejeux (agents, règles seules, MASI), statistiques de blocage et suivi réel dans le futur."""
    import time as _t
    sys.path.insert(0, str(ROOT / "tools"))
    import compare
    from atlasdesk import score
    if refresh or not _PROOF["data"] or _t.time() - _PROOF["t"] > 600:
        res = compare.build()
        from tools.shadow import evaluate
        res["shadow"] = evaluate(ROOT / "reports")
        daily = ROOT / "reports" / "logs" / "comparaison.jsonl"
        forward_cases = {}
        if daily.exists():
            for line in daily.read_text(encoding="utf-8").splitlines():
                try:
                    row = json.loads(line)
                    forward_cases[(row["date"][:10], row["symbol"])] = row
                except (KeyError, ValueError):
                    continue
        matched = [r for r in forward_cases.values() if r.get("full")]
        from collections import Counter
        res["forward_modes"] = {"routes": dict(Counter(r.get("route") for r in forward_cases.values())), "cases": len(forward_cases), "paired": len(matched),
            "different": sum(r["full"].startswith("GO") != r["adaptive"].startswith("GO") for r in matched)}
        cs = score.resolve_all(ROOT / "reports" / "journal.csv", data.raw_bars)
        h = score.history(cs)
        first = min((c["date"] for c in cs), default=None)
        res["forward"] = {"calls": len(cs), **{k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in h.items()},
                          "since": first.isoformat() if first else None, "calibration": score.calibration(cs)}
        _PROOF.update(t=_t.time(), data=res)
    return _PROOF["data"]


_RADAR = {"busy": False}


@app.get("/api/radar")
def radar_get():
    p = ROOT / "reports" / "radar.json"
    d = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"rows": [], "candidates": []}
    return {**d, "busy": _RADAR["busy"]}


@app.post("/api/radar/refresh")
def radar_refresh():
    import threading
    from atlasdesk import radar
    if _RADAR["busy"]:
        return {"ok": False, "message": "radar déjà en cours"}

    def run():
        _RADAR["busy"] = True
        try:
            r = radar.scan()
            ENGINE.emit("system", message=f"Radar : {r['scanned']} valeurs au crible, {len(r['candidates'])} candidat(s) des règles seules")
        finally:
            _RADAR["busy"] = False
    threading.Thread(target=run, daemon=True).start()
    return {"ok": True, "message": "radar lancé"}


@app.post("/api/limit/{symbol}/cancel")
def cancel_limit(symbol: str):
    symbol = _sym(symbol)
    book = paper_local.load_book(ROOT / "reports")
    ok = paper_local.cancel_order(book, symbol)
    if ok:
        paper_local.save_book(ROOT / "reports", book)
        ENGINE.emit("order_vetoed", order_id="limite", symbol=symbol.upper(), reason="ordre limite annulé par le superviseur")
    return {"ok": ok, "message": f"ordre limite {symbol.upper()} annulé" if ok else "aucun ordre limite ouvert"}


@app.post("/api/news/refresh")
def refresh_news():
    ENGINE.last_news_check = 0.0
    return {"ok": True}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("GD_LIVE_PORT", 8600)), log_level="warning")
