"""Fondamentaux : derniers communiqués financiers officiels publiés sur casablanca-bourse.com.

Source : À propos > Publications > Émetteurs (https://www.casablanca-bourse.com/apropos/publications/emetteurs),
filtrée par nom de société (paramètre title, page autorisée par le robots.txt du site). On garde les communiqués
financiers (indicateurs trimestriels, résultats, comptes), on télécharge le PDF une fois (data/fondamentaux/<TICKER>/),
on en extrait le texte (pypdf) et on transmet un extrait aux agents. Une requête par seconde au plus ; liste en cache
GD_FUNDAMENTALS_TTL_HOURS heures (24 par défaut).

Rejeu historique : as_of limite aux communiqués publiés avant la date (aucune information future).
"""
import html
import json
import os
import re
import time
import urllib.parse
from datetime import date
from pathlib import Path

from . import bvc

ROOT = Path(__file__).resolve().parent.parent
DIR = Path(os.environ.get("GD_FUNDAMENTALS_DIR", ROOT / "data" / "fondamentaux"))
BASE = "https://www.casablanca-bourse.com"
SEARCH = {"MUT": ["Mutandis"], "MNG": ["Managem"], "TQM": ["Taqa"], "HPS": ["HPS", "Hightech"], "AKT": ["Akdital"],
          "IAM": ["Maroc Telecom", "Itissalat"]}
FINANCIAL = re.compile(r"indicateur|r[ée]sultat|comptes|chiffre d.affaires|trimestre|semestre|annuel|financi|activit[ée]", re.I)
_last = [0.0]


def _get(url, accept="text/html"):
    wait = 1.0 - (time.time() - _last[0])
    if wait > 0:
        time.sleep(wait)
    try:
        return bvc.http_get(url, timeout=40, accept=accept)
    finally:
        _last[0] = time.time()


def parse_cards(page):
    """[{date, title, url}] des cartes de publication d'une page HTML."""
    out = []
    for card in re.findall(r'<article[^>]*class="[^"]*pub-card[^"]*"[^>]*>(.*?)</article>', page, flags=re.S):
        d = re.search(r'class="pub-date">.*?(20\d\d-\d\d-\d\d)', card, flags=re.S)
        t = re.search(r'class="pub-title">(.*?)</h3>', card, flags=re.S)
        u = re.search(r'class="btn-download"[^>]*?href="([^"]+\.pdf)"', card, flags=re.S)
        if d and t and u:
            out.append({"date": d.group(1), "title": html.unescape(re.sub(r"\s+", " ", t.group(1))).strip(),
                        "url": urllib.parse.urljoin(BASE, u.group(1))})
    return out


def communiques(symbol, refresh=False):
    """Communiqués financiers de la société, du plus récent au plus ancien (liste en cache)."""
    s = symbol.upper()
    d = DIR / s
    d.mkdir(parents=True, exist_ok=True)
    idx = d / "index.json"
    ttl = float(os.environ.get("GD_FUNDAMENTALS_TTL_HOURS", "24")) * 3600
    if idx.exists() and not refresh and time.time() - idx.stat().st_mtime < ttl:
        return json.loads(idx.read_text(encoding="utf-8"))
    names = SEARCH.get(s, [bvc.company(s)["name"]])
    kws = [n.lower() for n in names] + [k for k in bvc.company(s)["keywords"] if len(k) > 3]
    items, seen = [], set()
    for name in names:
        page = _get(f"{BASE}/apropos/publications/emetteurs?" + urllib.parse.urlencode({"title": name})).decode("utf-8", "replace")
        for c in parse_cards(page):
            low = c["title"].lower()
            if c["url"] in seen or not any(k in low for k in kws) or not FINANCIAL.search(low):
                continue
            seen.add(c["url"])
            items.append(c)
    items.sort(key=lambda c: c["date"], reverse=True)
    idx.write_text(json.dumps(items, indent=1, ensure_ascii=False), encoding="utf-8")
    return items


def pdf_text(item, symbol):
    """Texte du PDF (téléchargé une seule fois, puis lu depuis le cache)."""
    d = DIR / symbol.upper()
    name = re.sub(r"[^A-Za-z0-9._-]", "_", item["url"].rsplit("/", 1)[-1])
    pdf, txt = d / name, d / (name + ".txt")
    if txt.exists():
        return txt.read_text(encoding="utf-8")
    if not pdf.exists():
        pdf.write_bytes(_get(item["url"], accept="application/pdf"))
    from pypdf import PdfReader
    text = "\n".join((p.extract_text() or "") for p in PdfReader(str(pdf)).pages[:6])
    text = re.sub(r"[ \t]+", " ", re.sub(r"\n{3,}", "\n\n", text)).strip()
    txt.write_text(text, encoding="utf-8")
    return text


KPI_SCHEMA = {"type": "OBJECT", "properties": {
    "periode": {"type": "STRING"}, "annuel": {"type": "BOOLEAN"},
    "chiffre_affaires_mdh": {"type": "NUMBER", "nullable": True}, "croissance_ca_pct": {"type": "NUMBER", "nullable": True},
    "resultat_net_mdh": {"type": "NUMBER", "nullable": True}, "croissance_rn_pct": {"type": "NUMBER", "nullable": True},
    "ebitda_mdh": {"type": "NUMBER", "nullable": True}, "endettement_net_mdh": {"type": "NUMBER", "nullable": True},
    "faits_marquants": {"type": "ARRAY", "items": {"type": "STRING"}}},
    "required": ["periode", "annuel", "faits_marquants"]}
KPI_PROMPT = """Extrait les chiffres clés de ce communiqué financier d'une société cotée à la Bourse de Casablanca.
Montants en millions de dirhams (MDH ou Mdh). Recopie les chiffres tels qu'écrits ; null si un chiffre est absent.
Ne calcule rien, n'invente rien. periode : la période couverte (ex. « T3 2026 », « S1 2026 », « exercice 2025 »).
annuel : true seulement pour des comptes annuels complets. faits_marquants : 3 phrases courtes au plus.

COMMUNIQUÉ
{text}"""


def kpis(symbol, item):
    """Chiffres clés extraits du communiqué (un appel Gemini flash, mis en cache). None si indisponible."""
    d = DIR / symbol.upper()
    name = re.sub(r"[^A-Za-z0-9._-]", "_", item["url"].rsplit("/", 1)[-1])
    cache = d / (name + ".kpis.json")
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8"))
    if os.environ.get("GD_FUNDAMENTALS_KPIS", "1") == "0" or not (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")):
        return None
    try:
        from .llm import Gemini, parse_json
        from .roles import model_for
        text = pdf_text(item, symbol)[:7000]
        out = parse_json(Gemini().ask("fondamentaux", model_for("collector"), "Tu extrais des chiffres financiers sans rien inventer.",
                                      KPI_PROMPT.format(text=text), schema=KPI_SCHEMA))
        if "periode" not in out:
            return None
        cache.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
        return out
    except Exception:
        return None


def valuation(symbol, as_of=None):
    """Capitalisation (export officiel), rendement du dividende sur 12 mois. Calculés en Python."""
    try:
        f = bvc.local_file(symbol)
        raw = bvc._read_file(f)
        cols = {bvc._norm(c): c for c in raw.columns}
        df = raw[[cols["seance"], cols["dernier cours"], cols["capitalisation"]]].copy()
        df.columns = ["d", "c", "cap"]
        df["d"] = df["d"].map(bvc._date)
        df = df.dropna().sort_values("d")
        if as_of:
            df = df[df["d"] <= as_of.isoformat()]
        last = df.iloc[-1]
        cap, close = bvc._num(last["cap"]), bvc._num(last["c"])
        ref = date.fromisoformat(last["d"])
        divs = sum(a for d, a in bvc.dividends(symbol) if 0 <= (ref - date.fromisoformat(d)).days <= 365)
        return {"date": last["d"], "cap_mdh": cap / 1e6 if cap == cap else None, "dividend_yield": divs / close if close else None,
                "dividends_12m": divs}
    except Exception:
        return None


def latest(symbol, as_of=None, n=2, max_chars=3000):
    """Texte pour les agents : les n derniers communiqués financiers publiés (avant as_of en rejeu)."""
    try:
        items = communiques(symbol)
    except Exception as e:
        return f"Fondamentaux : communiqués officiels indisponibles ({str(e)[:120]})."
    if as_of:
        items = [i for i in items if i["date"] < as_of.isoformat()]
    if not items:
        return "Fondamentaux : aucun communiqué financier officiel trouvé" + (f" avant le {as_of}" if as_of else "") + "."
    parts = [f"FONDAMENTAUX : derniers communiqués financiers officiels ({bvc.company(symbol)['name']}, source "
             "casablanca-bourse.com > Publications émetteurs). Chiffres publiés par la société : cite-les avec leur date."]
    val = valuation(symbol, as_of)
    fig = lambda v: "n/d" if v is None else f"{v:,.1f}".replace(",", " ")
    ann = None
    for it in items[:n]:
        k = kpis(symbol, it)
        if not k:
            continue
        g = lambda key: k.get(key)
        ca_g, rn_g = g("croissance_ca_pct"), g("croissance_rn_pct")
        ca_txt = "" if ca_g is None else f" ({ca_g:+.1f} %)"
        rn_txt = "" if rn_g is None else f" ({rn_g:+.1f} %)"
        parts.append(f"Chiffres clés {it['date']} ({k.get('periode')}) : CA {fig(g('chiffre_affaires_mdh'))} MDH{ca_txt}, "
                     f"résultat net {fig(g('resultat_net_mdh'))} MDH{rn_txt}, EBITDA {fig(g('ebitda_mdh'))} MDH, "
                     f"endettement net {fig(g('endettement_net_mdh'))} MDH. " + " ".join(k.get("faits_marquants", [])[:3]))
        if k.get("annuel") and g("resultat_net_mdh") and not ann:
            ann = g("resultat_net_mdh")
    if val:
        per = f" ; PER {val['cap_mdh'] / ann:.1f} (capitalisation / dernier résultat net annuel publié)" if ann and val.get("cap_mdh") else ""
        parts.append(f"Valorisation (Python, séance du {val['date']}) : capitalisation {fig(val['cap_mdh'])} MDH ; "
                     f"rendement du dividende sur 12 mois {fig((val['dividend_yield'] or 0) * 100)} %{per}")
    budget = max_chars
    for it in items[:n]:
        try:
            body = pdf_text(it, symbol)
        except Exception as e:
            body = f"(PDF illisible : {str(e)[:100]})"
        chunk = body[:max(400, budget)]
        budget -= len(chunk)
        parts.append(f"--- {it['date']} · {it['title']} ({it['url']})\n{chunk}")
        if budget <= 400:
            break
    return "\n".join(parts)
