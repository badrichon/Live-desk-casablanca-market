"""Notifications sur téléphone pour les événements importants du Live Desk (ordre en attente de veto, ordre exécuté,
verdict GO, budget épuisé, erreur). DÉSACTIVÉ tant qu'aucun canal n'est configuré dans .env :

  ntfy (application ntfy sur Android / iOS, gratuite) :
    GD_NTFY_TOPIC=un-nom-long-et-imprevisible     # quiconque connaît ce nom peut lire les messages : choisissez-le long
    GD_NTFY_SERVER=https://ntfy.sh                # ou votre propre serveur ntfy
  Telegram (bot créé avec @BotFather) :
    GD_TELEGRAM_TOKEN=...   GD_TELEGRAM_CHAT_ID=...

Les messages contiennent seulement la valeur, la quantité, les prix et le verdict (simulation). Aucun envoi bloquant :
une erreur d'envoi est ignorée. Le veto lui-même se fait dans le Live Desk (http://localhost:8600), sur l'ordinateur.
"""
import json
import os
import threading
import urllib.parse
import urllib.request

from . import bvc

KINDS = {"order_pending", "order_placed", "order_filled", "verdict", "budget", "error", "kill"}


def configured():
    return bool(os.environ.get("GD_NTFY_TOPIC") or (os.environ.get("GD_TELEGRAM_TOKEN") and os.environ.get("GD_TELEGRAM_CHAT_ID")))


def text_for(ev):
    k = ev.get("kind")
    if k == "order_pending":
        o = ev["order"]
        return ("Achat simulé en attente", f"{o['symbol']} : achat {int(o['qty'])} à {o['entry']:.2f} MAD, stop {o['stop']:.2f}. "
                                           f"Veto possible {ev.get('veto_seconds')} s sur le Live Desk.")
    if k in ("order_placed", "order_filled"):
        return ("Ordre simulé " + ("placé" if k == "order_placed" else "exécuté"), ev.get("message", ""))
    if k == "verdict" and ev.get("final") in ("GO", "GO SMALLER"):
        return (f"Verdict {ev['final']} sur {ev['symbol']}", " · ".join(ev.get("reasons", [])[:2])[:300])
    if k == "kill":
        return ("Arrêt d'urgence", "activé" if ev.get("on") else "levé")
    if k in ("budget", "error"):
        return ("Live Desk : " + ("budget Gemini" if k == "budget" else "erreur"), ev.get("message", "")[:300])
    return None


def _post(url, data, headers):
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=15, context=bvc._ssl_ctx()) as r:
        r.read()


def send(title, body):
    def run():
        try:
            topic = os.environ.get("GD_NTFY_TOPIC")
            if topic:
                server = os.environ.get("GD_NTFY_SERVER", "https://ntfy.sh").rstrip("/")
                _post(f"{server}/{urllib.parse.quote(topic)}", body.encode("utf-8"),
                      {"Title": title.encode("utf-8").decode("latin-1", "ignore"), "Tags": "chart_with_upwards_trend"})
            tok, chat = os.environ.get("GD_TELEGRAM_TOKEN"), os.environ.get("GD_TELEGRAM_CHAT_ID")
            if tok and chat:
                _post(f"https://api.telegram.org/bot{tok}/sendMessage",
                      json.dumps({"chat_id": chat, "text": f"{title}\n{body}"}).encode("utf-8"), {"Content-Type": "application/json"})
        except Exception:
            pass
    threading.Thread(target=run, daemon=True).start()


def on_event(ev):
    if not configured() or ev.get("kind") not in KINDS:
        return
    msg = text_for(ev)
    if msg:
        send(*msg)
