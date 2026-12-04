"""Simulation locale (paper trading) en MAD. Aucun courtier, aucun réseau, aucun ordre réel : tout reste dans un
fichier JSON (reports/paper_portfolio.json).

- Capital virtuel initial : GD_PAPER_CAPITAL (100 000 MAD par défaut).
- `--paper` lit la dernière position cible validée (reports/<TICKER>-latest.order.json) et ouvre la position fictive :
  achat d'un nombre entier d'actions au cours d'entrée, frais de 0,65 % TTC, stop et deux objectifs.
- `paper` (sans ticker) met à jour le portefeuille avec les derniers cours BVC : une position dont le plus bas touche
  le stop est vendue au stop (au cours d'ouverture si l'ouverture est déjà sous le stop) ; la moitié est vendue à
  l'objectif 1, le reste à l'objectif 2. Frais à chaque vente.
Garde-fous : une seule position par valeur, achat uniquement, plafond de position (% de la valeur du portefeuille),
liquidités suffisantes.

Exécution réaliste (place_order) : un achat validé devient un ORDRE À COURS LIMITÉ au prix d'entrée, valable
GD_ORDER_SESSIONS séances (3). Il n'est exécuté que si le plus bas d'une séance suivante atteint la limite, au meilleur
de l'ouverture et de la limite, en payant l'écart achat/vente GD_SPREAD_BPS (20 points de base), et pour au plus
GD_MAX_PARTICIPATION (10 %) des titres échangés ce jour-là : un ordre peut être rempli en plusieurs fois, et le reste
est annulé à l'échéance. Les liquidités sont réservées tant que l'ordre est ouvert. Les ventes (stop, objectifs)
paient aussi l'écart achat/vente.
"""
import json
import math
import os
from datetime import datetime, timezone
from pathlib import Path

from . import rules


def _f(k, d):
    return float(os.environ.get(k, d))


def book_path(out_dir):
    return Path(out_dir) / "paper_portfolio.json"


def load_book(out_dir):
    p = book_path(out_dir)
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    cap = _f("GD_PAPER_CAPITAL", 100_000)
    return {"currency": "MAD", "initial_capital": cap, "cash": cap, "positions": {}, "history": [], "orders": [],
            "created": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")}


def save_book(out_dir, book):
    p = book_path(out_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(book, indent=1, ensure_ascii=False), encoding="utf-8")


def equity(book, prices=None):
    prices = prices or {}
    return book["cash"] + sum(pos["qty"] * prices.get(s, pos["last"]) for s, pos in book["positions"].items())


def available_cash(book):
    return book["cash"] - sum(o["reserved"] for o in book.get("orders", []))


def place_order(book, o, today=None):
    """Place un ordre d'achat à cours limité (simulation). Renvoie (ok, message)."""
    import uuid
    fee = _f("GD_FEE_PCT_ORDER", 0.65) / 100
    spread = _f("GD_SPREAD_BPS", 20) / 10_000
    s = o["symbol"].upper()
    book.setdefault("orders", [])
    if o.get("side") != "buy":
        return False, "refusé : achat uniquement à la Bourse de Casablanca"
    if s in book["positions"] or any(x["symbol"] == s for x in book["orders"]):
        return False, f"refusé : {s} a déjà une position ou un ordre ouvert (un seul par valeur)"
    qty, limit = math.floor(o["qty"]), float(o["entry"])
    if qty < 1:
        return False, f"quantité calculée {o['qty']:.4f} < 1 action : aucun ordre"
    cap_pct = rules.mandate()["max_position_pct"]
    eq = equity(book)
    qty = min(qty, math.floor(eq * cap_pct / 100 / limit))
    unit = limit * (1 + spread) * (1 + fee)
    qty = min(qty, math.floor(available_cash(book) / unit))
    if qty < 1:
        return False, "refusé : plafond de position ou liquidités disponibles insuffisants"
    order = {"id": uuid.uuid4().hex[:8], "symbol": s, "qty": qty, "remaining": qty, "limit": limit, "stop": float(o["stop"]),
             "target_1": o.get("target_1"), "target_2": float(o.get("target_2", o["target"])),
             "placed": today or datetime.now(timezone.utc).date().isoformat(),
             "sessions_left": int(_f("GD_ORDER_SESSIONS", 3)), "reserved": round(qty * unit, 2)}
    book["orders"].append(order)
    book["history"].append({"date": order["placed"], "symbol": s, "action": "ordre placé", "qty": qty, "price": limit, "fees": 0})
    return True, (f"Ordre d'achat à cours limité placé (simulation) : {qty} {s} à {limit:,.2f} MAD max, valable "
                  f"{order['sessions_left']} séance(s), stop {o['stop']}, objectifs {o.get('target_1')} / {o.get('target_2')}")


def _fill_order(book, order, bar, events):
    """Exécution (éventuellement partielle) d'un ordre limite sur une séance."""
    d, op, hi, lo, cl, vol = bar
    fee, spread = _f("GD_FEE_PCT_ORDER", 0.65) / 100, _f("GD_SPREAD_BPS", 20) / 10_000
    if lo > order["limit"]:
        return
    cap_qty = math.floor(_f("GD_MAX_PARTICIPATION", 10) / 100 * vol)
    q = min(order["remaining"], cap_qty)
    if q < 1:
        events.append(f"{d} {order['symbol']} : limite atteinte mais volume trop faible ({vol:.0f} titres échangés) : rien d'exécuté")
        return
    px = min(op, order["limit"]) * (1 + spread)
    cost = q * px * (1 + fee)
    s = order["symbol"]
    book["cash"] -= cost
    order["remaining"] -= q
    order["reserved"] = round(max(0.0, order["reserved"] - cost), 2) if order["remaining"] else 0.0
    pos = book["positions"].get(s)
    if pos:
        tot = pos["qty"] + q
        pos["entry"] = (pos["entry"] * pos["qty"] + px * q) / tot
        pos["qty"], pos["fees"] = tot, pos["fees"] + q * px * fee
    else:
        pos = book["positions"][s] = {"qty": q, "entry": px, "stop": order["stop"], "target_1": order["target_1"],
                                      "target_2": order["target_2"], "opened": d, "last": cl, "fees": q * px * fee}
    pos["qty_t1"] = pos["qty"] // 2 if pos["qty"] > 1 and pos.get("target_1") is not None else 0
    book["history"].append({"date": d, "symbol": s, "action": "achat (ordre limite)", "qty": q, "price": round(px, 4), "fees": round(q * px * fee, 2)})
    events.append(f"{d} {s} : ORDRE EXÉCUTÉ {q} titres à {px:,.2f} MAD" + (f" (partiel, reste {order['remaining']})" if order["remaining"] else ""))


def process_orders(book, bars_by_symbol):
    """Applique les ordres limites ouverts aux séances postérieures à leur placement. Renvoie les événements."""
    events, keep = [], []
    for order in book.get("orders", []):
        for bar in bars_by_symbol.get(order["symbol"], []):
            if bar[0] <= order.get("last_session", order["placed"]) or order["remaining"] <= 0 or order["sessions_left"] <= 0:
                continue
            order["last_session"] = bar[0]
            order["sessions_left"] -= 1
            _fill_order(book, order, bar, events)
        if order["remaining"] > 0 and order["sessions_left"] <= 0:
            events.append(f"{order['symbol']} : ordre expiré, {order['remaining']} titre(s) non exécuté(s) annulé(s)")
            book["history"].append({"date": order.get("last_session", order["placed"]), "symbol": order["symbol"],
                                    "action": "ordre expiré", "qty": order["remaining"], "price": order["limit"], "fees": 0})
        elif order["remaining"] > 0:
            keep.append(order)
    book["orders"] = keep
    return events


def cancel_order(book, symbol):
    s = symbol.upper()
    before = len(book.get("orders", []))
    book["orders"] = [o for o in book.get("orders", []) if o["symbol"] != s]
    return before != len(book["orders"])


def open_position(book, o, today=None):
    """Ouvre la position fictive décrite par l'ordre validé. Renvoie (ok, message)."""
    fee = _f("GD_FEE_PCT_ORDER", 0.65) / 100
    s = o["symbol"].upper()
    if o.get("side") != "buy":
        return False, "refusé : achat uniquement à la Bourse de Casablanca"
    if s in book["positions"]:
        return False, f"refusé : une position {s} est déjà ouverte (une seule position par valeur)"
    qty = math.floor(o["qty"])
    if qty < 1:
        return False, f"quantité calculée {o['qty']:.4f} < 1 action : aucun ordre"
    entry = float(o["entry"])
    cap_pct = rules.mandate()["max_position_pct"]
    eq = equity(book)
    if qty * entry > eq * cap_pct / 100 + 1e-6:
        qty = math.floor(eq * cap_pct / 100 / entry)
        if qty < 1:
            return False, f"refusé : même 1 action dépasse le plafond de {cap_pct:.0f} % du portefeuille"
    cost = qty * entry * (1 + fee)
    if cost > book["cash"] + 1e-6:
        qty = math.floor(book["cash"] / (entry * (1 + fee)))
        if qty < 1:
            return False, f"refusé : liquidités insuffisantes ({book['cash']:,.2f} MAD)"
        cost = qty * entry * (1 + fee)
    q1 = qty // 2 if qty > 1 and o.get("target_1") is not None else 0
    book["cash"] -= cost
    book["positions"][s] = {"qty": qty, "qty_t1": q1, "entry": entry, "stop": float(o["stop"]),
                            "target_1": o.get("target_1"), "target_2": float(o.get("target_2", o["target"])),
                            "opened": today or datetime.now(timezone.utc).date().isoformat(), "last": entry, "fees": qty * entry * fee}
    book["history"].append({"date": book["positions"][s]["opened"], "symbol": s, "action": "achat", "qty": qty, "price": entry,
                            "fees": round(qty * entry * fee, 2)})
    return True, f"Achat fictif de {qty} {s} à {entry:,.2f} MAD (frais {qty * entry * fee:,.2f} MAD), stop {o['stop']}, objectifs {o.get('target_1')} / {o.get('target_2')}"


def _sell(book, s, qty, price, date, why, fee):
    pos = book["positions"][s]
    price = price * (1 - _f("GD_SPREAD_BPS", 20) / 10_000)   # écart achat/vente payé à la vente
    proceeds = qty * price * (1 - fee)
    book["cash"] += proceeds
    pos["qty"] -= qty
    book["history"].append({"date": date, "symbol": s, "action": f"vente ({why})", "qty": qty, "price": price,
                            "fees": round(qty * price * fee, 2), "pnl": round(proceeds - qty * pos["entry"] * (1 + _f("GD_FEE_PCT_ORDER", 0.65) / 100), 2)})


def close_position(book, symbol, price, when=None, why="clôture par le superviseur"):
    """Vente fictive de toute la position au prix donné (dernier cours connu). Renvoie (ok, message)."""
    s = symbol.upper()
    if s not in book["positions"]:
        return False, f"aucune position {s} ouverte"
    fee = _f("GD_FEE_PCT_ORDER", 0.65) / 100
    qty = book["positions"][s]["qty"]
    _sell(book, s, qty, float(price), when or datetime.now(timezone.utc).date().isoformat(), why, fee)
    del book["positions"][s]
    return True, f"Vente fictive de {qty} {s} à {float(price):,.2f} MAD ({why})"


def mark(book, bars_by_symbol):
    """Applique stops et objectifs sur les séances postérieures à l'ouverture. Renvoie la liste des événements."""
    fee = _f("GD_FEE_PCT_ORDER", 0.65) / 100
    events = process_orders(book, bars_by_symbol)
    for s in list(book["positions"]):
        pos = book["positions"][s]
        for d, o, h, lo, c, v in bars_by_symbol.get(s, []):
            if d <= pos["opened"] or pos["qty"] <= 0:
                continue
            pos["last"] = c
            if lo <= pos["stop"]:
                px = min(o, pos["stop"])
                events.append(f"{d} {s} : stop touché, vente de {pos['qty']} à {px:,.2f}")
                _sell(book, s, pos["qty"], px, d, "stop", fee)
                break
            if pos.get("qty_t1") and pos.get("target_1") is not None and h >= pos["target_1"]:
                px = max(o, pos["target_1"])
                events.append(f"{d} {s} : objectif 1 atteint, vente de {pos['qty_t1']} à {px:,.2f}")
                _sell(book, s, pos["qty_t1"], px, d, "objectif 1", fee)
                pos["qty_t1"] = 0
                pos["stop"] = max(pos["stop"], pos["entry"])  # stop remonté au prix d'entrée
            if pos["qty"] > 0 and h >= pos["target_2"]:
                px = max(o, pos["target_2"])
                events.append(f"{d} {s} : objectif 2 atteint, vente de {pos['qty']} à {px:,.2f}")
                _sell(book, s, pos["qty"], px, d, "objectif 2", fee)
                break
        if pos["qty"] <= 0:
            del book["positions"][s]
    return events


def summary(book):
    eq = equity(book)
    lines = [f"Portefeuille fictif (MAD) : liquidités {book['cash']:,.2f} · valeur totale {eq:,.2f} · "
             f"performance {(eq / book['initial_capital'] - 1) * 100:+.2f} % depuis {book['created']}"]
    for s, p in book["positions"].items():
        lines.append(f"- {s} : {p['qty']} actions, entrée {p['entry']:,.2f}, dernier {p['last']:,.2f}, stop {p['stop']:,.2f}, "
                     f"objectifs {p.get('target_1')} / {p['target_2']} (ouverte le {p['opened']})")
    if not book["positions"]:
        lines.append("- aucune position ouverte")
    for o in book.get("orders", []):
        lines.append(f"- ordre limite {o['symbol']} : {o['remaining']}/{o['qty']} titres à {o['limit']:,.2f} max, "
                     f"{o['sessions_left']} séance(s) restante(s)")
    return "\n".join(lines).replace(",", " ")


def paper(symbol, out_dir, bars_fn):
    """--paper : ouvre la position cible de la dernière analyse (si validée), puis met le portefeuille à jour."""
    out_dir = Path(out_dir)
    book = load_book(out_dir)
    if symbol:
        s = symbol.upper()
        f = out_dir / f"{s}-latest.order.json"
        if not f.exists():
            print(f"Aucune analyse pour {s}. Lancez d'abord : atlasdesk {s}")
            return 1
        saved = json.loads(f.read_text(encoding="utf-8"))
        if saved.get("dry_run"):
            print(f"La dernière analyse de {s} était un --dry-run (verdict {saved.get('final')}) : lancez une vraie analyse.")
            return 1
        o = saved.get("order")
        if not o:
            print(f"Dernier verdict pour {s} ({saved.get('generated')}) : {saved.get('final')}. Aucun ordre.")
        else:
            ok, msg = place_order(book, o)
            print(msg)
    syms = sorted(set(book["positions"]) | {o["symbol"] for o in book.get("orders", [])})
    bars = {}
    for s in syms:
        try:
            bars[s] = bars_fn(s)
        except (Exception, SystemExit) as e:
            print(f"{s} : cours indisponibles, position non mise à jour ({str(e).splitlines()[0][:120]})")
    for ev in mark(book, bars):
        print(ev)
    save_book(out_dir, book)
    print(summary(book))
    print(f"Fichier : {book_path(out_dir)}")
    return 0
