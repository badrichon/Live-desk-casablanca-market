"""Moteur live : pilote automatique des agents, flux d'événements, ordres simulés avec droit de veto humain.

Tout reste en SIMULATION (portefeuille fictif local, aucun courtier, aucun ordre réel).

Boucle (toutes les 20 s) :
  - toutes les `news_minutes` : reconstruit les flux RSS et collecte les actualités de la watchlist ; chaque nouvel
    article est publié en direct ; un article sur une valeur (non marqué « bruit ») déclenche une nouvelle analyse
    de cette valeur si `cooldown_hours` est écoulé et qu'il reste du budget d'appels Gemini ;
  - chaque jour de semaine après `daily_at` (16:30) : analyse complète de la watchlist (une fois par jour) ;
  - les ordres GO validés passent « en attente » pendant `veto_seconds` : le superviseur peut les annuler ou les
    exécuter tout de suite ; à l'échéance, ils sont exécutés dans le portefeuille fictif (si le pilote est actif et
    sans arrêt d'urgence) ;
  - le portefeuille est valorisé et ses stops / objectifs appliqués avec les derniers cours bruts.
Budget : `max_calls_day` appels Gemini par jour (4 par analyse). État persistant dans reports/live/.
Les cours BVC sont ceux de la dernière séance (fichiers data/bvc/) : il n'y a pas de cours en temps réel gratuit.
"""
import json
import os
import threading
import time
import traceback
import uuid
from collections import deque
from datetime import date, datetime, timedelta
from pathlib import Path

from . import bvc, data, human, paper_local, rules

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "reports"
LIVE = OUT / "live"
DEFAULTS = {"autopilot": True, "veto_seconds": 120, "max_calls_day": 40, "news_minutes": 15, "cooldown_hours": 6,
            "daily_at": "16:30", "news_triggers": True, "auto_prices": False}
CALLS_PER_RUN = 4


def rotate_events(today=None):
    """Déplace les événements des mois précédents dans reports/live/archive/events-AAAA-MM.jsonl (rien n'est supprimé).
    Le journal actif ne garde que le mois en cours. Renvoie le nombre de lignes archivées."""
    path = LIVE / "events.jsonl"
    if not path.exists():
        return 0
    month = (today or date.today()).strftime("%Y-%m")
    keep, moved = [], {}
    for ln in path.read_text(encoding="utf-8").splitlines():
        try:
            m = json.loads(ln).get("t", "")[:7]
        except ValueError:
            m = month
        (keep if m >= month else moved.setdefault(m, [])).append(ln)
    if not moved:
        return 0
    arch = LIVE / "archive"
    arch.mkdir(parents=True, exist_ok=True)
    for m, lines in moved.items():
        with (arch / f"events-{m}.jsonl").open("a", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
    tmp = path.with_suffix(".tmp")
    tmp.write_text("\n".join(keep) + ("\n" if keep else ""), encoding="utf-8")
    tmp.replace(path)
    return sum(len(v) for v in moved.values())


class Engine:
    def __init__(self):
        LIVE.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.events = deque(maxlen=800)
        self.seq = 0
        rotate_events()
        try:   # l'historique survit aux redémarrages (journal des agents, rejeu de la dernière réflexion)
            lines = (LIVE / "events.jsonl").read_text(encoding="utf-8").splitlines()[-800:]
            for ln in lines:
                ev = json.loads(ln)
                self.events.append(ev)
                self.seq = max(self.seq, int(ev.get("id", 0)))
        except (OSError, ValueError):
            pass
        self.settings = {**DEFAULTS, **self._read("settings.json", {})}
        self.state = self._read("state.json", {"calls": {}, "last_analysis": {}, "last_full_run": "", "seen_news": []})
        from .news_ma import _key
        keys, self.news = set(), []
        for it in self._read("news.json", []):     # dédoublonnage par titre (même article via deux liens)
            k = _key(it.get("titre", ""))
            if k not in keys:
                keys.add(k)
                self.news.append(it)
        self.pending = {}           # id -> ordre en attente de veto (persisté dans pending.json)
        for oid, p in self._read("pending.json", {}).items():
            # après un redémarrage, le superviseur retrouve un délai de veto complet
            p["deadline"] = max(p.get("deadline", 0), time.time() + int(self.settings["veto_seconds"]))
            self.pending[oid] = p
        self.queue = deque()        # valeurs à analyser
        self.current = None         # analyse en cours
        self.verdicts = self._load_verdicts()
        self.metrics_cache = {}
        self.last_news_check = 0.0
        self.stop_flag = threading.Event()
        self.threads = []

    # ------------------------------------------------------------------ persistance / événements
    def _read(self, name, default):
        p = LIVE / name
        try:
            return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default
        except json.JSONDecodeError:
            return default

    def _write(self, name, obj):
        p = LIVE / name
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(obj, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
        tmp.replace(p)

    def emit(self, kind, **payload):
        with self.lock:
            self.seq += 1
            ev = {"id": self.seq, "t": datetime.now().isoformat(timespec="seconds"), "kind": kind, **payload}
            self.events.append(ev)
        with (LIVE / "events.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(ev, ensure_ascii=False, default=str) + "\n")
        from . import notify
        notify.on_event(ev)          # téléphone (ntfy / Telegram), seulement si configuré dans .env
        return ev

    def since(self, last_id):
        with self.lock:
            return [e for e in self.events if e["id"] > last_id]

    @staticmethod
    def _verdict(r):
        """Verdict compact de la watchlist. Une panne n'est jamais affichée comme un NO-GO."""
        from . import explain
        sm = explain.summary(r)
        return {"final": sm["final"], "state": sm["state"], "label": sm["label"], "cause": sm["cause"],
                "generated": r.get("generated"), "decision": (r.get("judge") or {}).get("decision"), "session": (r.get("metrics") or {}).get("date")}

    def _load_verdicts(self):
        out = {}
        for s in bvc.WATCHLIST:
            p = OUT / f"{s}-latest.run.json"
            if p.exists():
                try:
                    r = json.loads(p.read_text(encoding="utf-8"))
                    out[s] = self._verdict(r)
                except json.JSONDecodeError:
                    pass
        return out

    # ------------------------------------------------------------------ réglages / budget
    def update_settings(self, **kw):
        with self.lock:
            for k, v in kw.items():
                if k in DEFAULTS and v is not None:
                    self.settings[k] = type(DEFAULTS[k])(v)
            self._write("settings.json", self.settings)
        self.emit("settings", settings=self.settings)
        return self.settings

    def calls_today(self):
        return int(self.state["calls"].get(date.today().isoformat(), 0))

    def budget_left(self):
        return self.settings["max_calls_day"] - self.calls_today()

    def kill_on(self):
        return Path(rules.mandate()["kill_switch_file"]).exists()

    def set_kill(self, on):
        p = ROOT / rules.mandate()["kill_switch_file"]
        if on:
            p.write_text("arrêt d'urgence activé depuis l'interface live\n", encoding="utf-8")
            for oid in list(self.pending):
                self.veto(oid, "arrêt d'urgence")
        else:
            p.unlink(missing_ok=True)
        self.emit("kill", on=bool(on))

    # ------------------------------------------------------------------ analyses
    def request_analysis(self, symbol, reason):
        s = symbol.upper()
        with self.lock:
            if any(q[0] == s for q in self.queue) or (self.current and self.current["symbol"] == s):
                return False, f"{s} est déjà en file d'analyse"
            if self.budget_left() < CALLS_PER_RUN and reason not in ("nouvelle actualité", "analyse du soir"):
                self.emit("budget", message=f"Budget Gemini du jour épuisé ({self.calls_today()} appels) : analyse de {s} reportée")
                return False, "budget du jour épuisé"
            self.queue.append((s, reason))
        self.emit("queued", symbol=s, reason=reason)
        return True, f"{s} ajoutée à la file ({reason})"

    def _run_analysis(self, s, reason):
        from .cli import analyze
        self.current = {"symbol": s, "reason": reason, "started": datetime.now().isoformat(timespec="seconds")}
        self.emit("analysis_start", symbol=s, reason=reason)

        def on_step(agent, status, text):
            self.emit("agent", symbol=s, agent=agent, status=str(status), text=str(text or "")[:2500])

        try:
            import contextlib
            import io
            with contextlib.redirect_stderr(io.StringIO()):
                r, llm, path, _ = analyze(s, OUT, paper_local.load_book(OUT)["initial_capital"], False, on_step=on_step,
                    adaptive=reason in ("nouvelle actualité", "analyse du soir"), news_trigger=reason == "nouvelle actualité", max_calls=max(0, self.budget_left()))
            n = llm.usage.attempts
            with self.lock:
                d = date.today().isoformat()
                self.state["calls"][d] = self.calls_today() + n
                self.state["last_analysis"][s] = datetime.now().isoformat(timespec="seconds")
                self._write("state.json", self.state)
                self.verdicts[s] = self._verdict(r)
            self.emit("verdict", symbol=s, final=r["final"], calls=n, report=path.name,
                      reasons=[str(x) for x in ((r["judge"] or {}).get("reasons") or r["rules"]["reasons"])[:4]],
                      laws=[f"{x['name']} : {x['detail']}" for x in (r.get("laws") or {}).get("results", []) if x["status"] != "pass"][:5])
            if r.get("order"):
                self._add_pending(r)
        except (Exception, SystemExit) as e:
            self.emit("error", symbol=s, message=str(e).splitlines()[0][:300] if str(e) else type(e).__name__)
            traceback.print_exc()
        finally:
            self.current = None
            self.metrics_cache.pop(s, None)

    def _add_pending(self, r):
        o = dict(r["order"])
        oid = uuid.uuid4().hex[:8]
        if self.kill_on():
            self.emit("order_vetoed", order_id=oid, symbol=o["symbol"], reason="arrêt d'urgence actif")
            return
        deadline = time.time() + max(0, int(self.settings["veto_seconds"]))
        with self.lock:
            self.pending[oid] = {"id": oid, "order": o, "deadline": deadline, "created": datetime.now().isoformat(timespec="seconds"),
                                 "verdict": r["final"], "symbol": o["symbol"]}
        self._save_pending()
        self.emit("order_pending", order_id=oid, order=o, veto_seconds=self.settings["veto_seconds"])

    def _save_pending(self):
        self._write("pending.json", self.pending)

    def veto(self, oid, why="veto du superviseur"):
        with self.lock:
            p = self.pending.pop(oid, None)
            self._save_pending()
        if not p:
            return False, "ordre introuvable ou déjà traité"
        self.emit("order_vetoed", order_id=oid, symbol=p["symbol"], reason=why)
        return True, f"ordre {p['symbol']} annulé ({why})"

    def approve(self, oid):
        with self.lock:
            p = self.pending.pop(oid, None)
            self._save_pending()
        if not p:
            return False, "ordre introuvable ou déjà traité"
        return self._fill(p, "validé par le superviseur")

    def _fill(self, p, how):
        if self.kill_on():
            self.emit("order_vetoed", order_id=p["id"], symbol=p["symbol"], reason="arrêt d'urgence actif")
            return False, "arrêt d'urgence actif"
        book = paper_local.load_book(OUT)
        ok, msg = paper_local.place_order(book, p["order"])
        if ok:
            paper_local.save_book(OUT, book)
        self.emit("order_placed" if ok else "order_refused", order_id=p["id"], symbol=p["symbol"], message=msg, how=how)
        return ok, msg

    # ------------------------------------------------------------------ actualités
    def check_news(self):
        from . import news_ma, rss_builder
        os.environ.setdefault("GD_RSS_TTL_HOURS", str(max(0.25, self.settings["news_minutes"] / 60)))
        try:
            rss_builder.build()
        except Exception as e:
            self.emit("error", message=f"flux RSS : {str(e)[:200]}")
        seen = set(self.state.get("seen_news", []))
        fresh = []
        for s in bvc.WATCHLIST:
            try:
                items, _ = news_ma.collect(s, days=10, limit=20, build=False)
            except Exception as e:
                self.emit("error", message=f"actualités {s} : {str(e)[:160]}")
                continue
            for it in items:
                key = it["url"] or it["titre"]
                tkey = "t:" + news_ma._key(it["titre"])   # même article via deux liens différents
                if key in seen or tkey in seen:
                    continue
                seen.update((key, tkey))
                item = {**it, "symbol": s, "seen": datetime.now().isoformat(timespec="seconds")}
                fresh.append(item)
        first_run = not self.state.get("seen_news")
        with self.lock:
            merged, keys = [], set()
            for it in fresh + self.news:
                k = news_ma._key(it["titre"])
                if k not in keys:
                    keys.add(k)
                    merged.append(it)
            self.news = sorted(merged, key=lambda x: (x.get("date") or "", x.get("seen")), reverse=True)[:400]
            self.state["seen_news"] = list(seen)[-3000:]
            self._write("news.json", self.news)
            self._write("state.json", self.state)
        for it in sorted(fresh, key=lambda x: x.get("date") or ""):
            self.emit("news", item=it)
        if first_run or not self.settings["news_triggers"]:
            return
        tagged_noise = human.noise_urls()
        cool = timedelta(hours=float(self.settings["cooldown_hours"]))
        for s in sorted({it["symbol"] for it in fresh if it["url"] not in tagged_noise}):
            last = self.state["last_analysis"].get(s)
            if last and datetime.now() - datetime.fromisoformat(last) < cool:
                continue
            self.request_analysis(s, "nouvelle actualité")

    # ------------------------------------------------------------------ portefeuille / marché
    def refresh_book(self):
        book = paper_local.load_book(OUT)
        bars = {}
        for s in sorted(set(book["positions"]) | {o["symbol"] for o in book.get("orders", [])}):
            try:
                bars[s] = data.raw_bars(s, 400)
            except (Exception, SystemExit):
                pass
        for ev in paper_local.mark(book, bars):
            self.emit("order_filled" if "ORDRE EXÉCUTÉ" in ev else "position_event", message=ev)
        for s, b in bars.items():
            if s in book["positions"] and b:
                book["positions"][s]["last"] = b[-1][4]
        paper_local.save_book(OUT, book)
        return book

    def market(self):
        out = []
        for s in bvc.WATCHLIST:
            try:
                f = bvc.local_file(s)
                key = (s, f.stat().st_mtime if f else 0)
                if self.metrics_cache.get(s, (None,))[0] != key:
                    bars = data.daily_bars(s, 500)
                    m = data.metrics(bars)
                    self.metrics_cache[s] = (key, {
                        "symbol": s, "name": bvc.company(s)["name"], "date": m["date"], "last": m["last_close"],
                        "chg_1d": m["chg_1d"], "chg_20d": m["chg_20d"], "vol": m["vol_forecast_ann"], "vol_model": m["vol_model"],
                        "risk_pct": m["risk_pct"], "adv_mad": m["avg_value_mad_20d"], "liquidity_ok": rules.liquidity(m)[0],
                        "confirms": bool(m.get("market_confirms")), "excess_20d": m.get("excess_20d"),
                        "spark": [round(b[4], 2) for b in bars[-60:]]})
                out.append({**self.metrics_cache[s][1], "verdict": self.verdicts.get(s, {})})
            except (Exception, SystemExit) as e:
                out.append({"symbol": s, "name": bvc.company(s)["name"], "error": str(e).splitlines()[0][:120]})
        return out

    def snapshot(self):
        book = paper_local.load_book(OUT)
        allm = self.market()
        mk = {m["symbol"]: m for m in allm if "last" in m}
        pos = []
        for s, p in book["positions"].items():
            last = mk.get(s, {}).get("last", p["last"])
            pos.append({**p, "symbol": s, "last": last, "pnl": p["qty"] * (last - p["entry"]),
                        "pnl_pct": (last / p["entry"] - 1) * 100})
        equity = book["cash"] + sum(x["qty"] * x["last"] for x in pos)
        stale = [m["symbol"] for m in mk.values() if (date.today() - date.fromisoformat(m["date"])).days > 4]
        now = time.time()
        return {
            "settings": self.settings, "kill": self.kill_on(), "calls_today": self.calls_today(), "budget_left": self.budget_left(),
            "queue": [q[0] for q in self.queue], "current": self.current, "last_full_run": self.state.get("last_full_run"),
            "pending": [{**p, "seconds_left": max(0, int(p["deadline"] - now))} for p in self.pending.values()],
            "portfolio": {"cash": book["cash"], "initial": book["initial_capital"], "equity": equity,
                          "perf_pct": (equity / book["initial_capital"] - 1) * 100, "positions": pos, "orders": book.get("orders", []),
                          "available": paper_local.available_cash(book),
                          "history": book["history"][-30:]},
            "market": allm, "stale": stale,
            "server_time": datetime.now().isoformat(timespec="seconds"), "notify_phone": __import__("atlasdesk.notify", fromlist=["x"]).configured(),
        }

    # ------------------------------------------------------------------ boucles
    def _daily_task_done(self):
        """La tâche planifiée (tools/daily.py) a-t-elle déjà fait l'analyse du soir aujourd'hui ? (pas de double coût)"""
        p = OUT / "logs" / "last_daily.json"
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            return d.get("date") == date.today().isoformat() and not d.get("dry_run") and bool(d.get("analyses"))
        except (OSError, json.JSONDecodeError):
            return False

    def _loop(self):
        self.emit("system", message="Moteur live démarré · simulation uniquement · cours de fin de séance")
        while not self.stop_flag.is_set():
            try:
                now = datetime.now()
                if time.time() - self.last_news_check > self.settings["news_minutes"] * 60:
                    self.last_news_check = time.time()
                    self.check_news()
                    self.refresh_book()
                hh, mm = map(int, self.settings["daily_at"].split(":"))
                if (self.settings["autopilot"] and now.weekday() < 5 and (now.hour, now.minute) >= (hh, mm)
                        and self.state.get("last_full_run") != date.today().isoformat() and not self._daily_task_done()):
                    self.state["last_full_run"] = date.today().isoformat()
                    self._write("state.json", self.state)
                    if self.settings.get("auto_prices") or os.environ.get("GD_AUTO_PRICES") == "1":
                        self.emit("system", message="Mise à jour des cours depuis l'export officiel")
                        try:
                            from . import prices
                            res = prices.update(log=lambda m: None)
                            self.emit("system", message="Cours : " + " · ".join(f"{k} {v}" for k, v in res.items()))
                            self.metrics_cache.clear()
                            self.refresh_book()
                        except Exception as e:
                            self.emit("error", message=f"mise à jour des cours : {str(e)[:200]}")
                    self.emit("system", message="Analyse complète du soir de la watchlist")
                    for s in bvc.WATCHLIST:
                        if bvc.local_file(s):
                            self.request_analysis(s, "analyse du soir")
                for oid, p in list(self.pending.items()):
                    if time.time() >= p["deadline"]:
                        with self.lock:
                            p = self.pending.pop(oid, None)
                            self._save_pending()
                        if p:
                            if self.settings["autopilot"]:
                                self._fill(p, "exécution automatique (délai de veto écoulé)")
                            else:
                                self.emit("order_vetoed", order_id=oid, symbol=p["symbol"], reason="pilote automatique coupé")
            except Exception as e:
                self.emit("error", message=f"boucle : {str(e)[:200]}")
                traceback.print_exc()
            self.stop_flag.wait(5)

    def _worker(self):
        while not self.stop_flag.is_set():
            s = reason = None
            with self.lock:
                if self.queue and not self.current:
                    s, reason = self.queue.popleft()
            if s:
                if self.budget_left() < CALLS_PER_RUN and reason not in ("nouvelle actualité", "analyse du soir"):
                    self.emit("budget", message=f"Budget Gemini du jour épuisé : analyse de {s} annulée")
                else:
                    self._run_analysis(s, reason)
            self.stop_flag.wait(1)

    def start(self):
        for fn in (self._loop, self._worker):
            t = threading.Thread(target=fn, daemon=True)
            t.start()
            self.threads.append(t)

    def stop(self):
        self.stop_flag.set()
