"""Actualités financières marocaines en français (flux RSS lus avec feedparser).

Sources, dans cet ordre (les doublons sont retirés, la première source gagne) :
1. Flux RSS reconstruits par rss_builder.py pour Boursenews, LeBoursier et L'Économiste (ces sites n'en publient
   pas) : liens directs vers les articles.
2. Google News restreint à chaque site (site:medias24.com, etc.) : seule voie pour Médias24, qui bloque les robots,
   et complément pour les articles plus anciens que la page d'accueil de Boursenews.
3. Google News général ciblé Maroc (hl=fr&gl=MA&ceid=MA:fr).
Les articles sont filtrés par nom de société / ticker. Une source en panne est notée, elle ne bloque jamais l'analyse.

Ajouter des flux RSS directs : GD_NEWS_FEEDS="nom|url_du_flux;nom2|url2" dans .env.
"""
import html
import os
import re
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import bvc

GOOGLE_SITES = [("Médias24", "medias24.com"), ("L'Économiste", "leconomiste.com"), ("Boursenews", "boursenews.ma"), ("LeBoursier", "leboursier.ma")]


def _gnews(q):
    return "https://news.google.com/rss/search?" + urllib.parse.urlencode({"q": q, "hl": "fr", "gl": "MA", "ceid": "MA:fr"})


def feeds(symbol, build=False):
    """[(nom, url ou chemin local)] dans l'ordre de priorité."""
    from . import rss_builder
    out = []
    if build:
        try:
            rss_builder.build()
        except Exception:
            pass
    out += [(f"{name} (flux reconstruit)", p) for name, p in rss_builder.local_feeds()]
    name = bvc.company(symbol)["name"].split(" (")[0]
    out += [(f"{label} (via Google News)", _gnews(f'"{name}" site:{dom}')) for label, dom in GOOGLE_SITES]
    for part in os.environ.get("GD_NEWS_FEEDS", "").split(";"):
        bits = [b.strip() for b in part.split("|")]
        if len(bits) >= 2 and bits[1]:
            out.append((bits[0], bits[1]))
    out.append(("Google News (Maroc, fr)", google_news_url(symbol)))
    return out


def google_news_url(symbol):
    return _gnews(f'"{bvc.company(symbol)["name"].split(" (")[0]}" Maroc')


def _parse(src):
    import feedparser
    if not src.startswith("http"):
        raw = Path(src).read_bytes()
    else:
        raw = bvc.http_get(src, timeout=25, accept="application/rss+xml, application/atom+xml, application/xml, text/xml")
    d = feedparser.parse(raw)
    if not d.entries and d.bozo:
        raise ValueError(f"flux illisible ({type(d.bozo_exception).__name__})")
    return d.entries


def _when(e):
    for k in ("published_parsed", "updated_parsed"):
        t = e.get(k)
        if t:
            return datetime(*t[:6], tzinfo=timezone.utc)
    return None


def _matches(text, keywords, symbol):
    t = " " + re.sub(r"\s+", " ", text.lower()) + " "
    pats = [re.escape(k.lower()) for k in keywords] + [re.escape(symbol.lower())]
    return any(re.search(r"(?<![a-z0-9])" + p + r"(?![a-z0-9])", t) for p in pats)


def _key(title):
    t = html.unescape(title).lower()
    t = t.translate(str.maketrans("àâäéèêëîïôöùûüç’", "aaaeeeeiioouuuc'"))
    return re.sub(r"[^a-z0-9]+", "", t)[:70]


def collect(symbol, days=30, limit=12, build=True):
    """(liste d'articles {date, source, titre, url}, liste de notes sur les sources)."""
    c = bvc.company(symbol)
    since = datetime.now(timezone.utc) - timedelta(days=days)
    items, notes, seen = [], [], set()
    from . import human
    noise = human.noise_urls()          # articles que le superviseur a marqués « bruit »
    for name, src in feeds(symbol, build=build):
        try:
            entries = _parse(src)
        except Exception as e:
            notes.append(f"{name} : indisponible ({str(e)[:80]})")
            continue
        kept = 0
        for e in entries:
            title = html.unescape(re.sub(r"<[^>]+>", " ", e.get("title", ""))).strip()
            summary = html.unescape(re.sub(r"<[^>]+>", " ", e.get("summary", "")))
            when = _when(e)
            if when and when < since:
                continue
            if not _matches(title + " " + summary + " " + e.get("link", "").replace("-", " "), c["keywords"], symbol):
                continue
            label = name.replace(" (flux reconstruit)", "").replace(" (via Google News)", "")
            if "news.google.com" in src and " - " in title:      # Google News titles end with " - <media>"
                title, media = title.rsplit(" - ", 1)
                if name.startswith("Google"):
                    label = f"{media.strip()} (Google News)"
            k = _key(title)
            if not title or k in seen or e.get("link", "") in noise:
                continue
            seen.add(k)
            items.append({"date": when.date().isoformat() if when else "", "source": label, "titre": title,
                          "url": e.get("link", ""), "resume": re.sub(r"\s+", " ", summary).strip()[:240]})
            kept += 1
        notes.append(f"{name} : {len(entries)} articles lus, {kept} retenus sur {c['name']}")
    items.sort(key=lambda x: x["date"], reverse=True)
    return items[:limit], notes


def as_text(symbol, items, notes):
    c = bvc.company(symbol)
    lines = [f"Actualités {c['name']} ({symbol}), 30 derniers jours, sources marocaines francophones :"]
    if items:
        lines += [f"- {i['date'] or 'date ?'} · {i['source']} · {i['titre']} ({i['url']})" for i in items]
    else:
        lines.append("- aucune actualité trouvée sur la période")
    lines.append("Sources : " + " ; ".join(notes))
    return "\n".join(lines)
