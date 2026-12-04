"""Construit les flux RSS qui manquent pour la presse financière marocaine.

Boursenews, LeBoursier et L'Économiste ne publient pas de flux RSS exploitable (constat du 28/11/2026). Ce module
en fabrique un par site, au format RSS 2.0, dans data/rss/<site>.xml, à partir de pages publiques que leur
robots.txt autorise :
  - Boursenews   : la page d'accueil (liste des derniers articles, avec leur date) ;
  - LeBoursier   : le sitemap (https://leboursier.ma/sitemap.xml, déclaré dans son robots.txt) ;
  - L'Économiste : les sitemaps WordPress les plus récents (articles et flash-infos). Sa recherche interne est
    interdite par son robots.txt : elle n'est jamais appelée.
Médias24 bloque les robots (protection Cloudflare) : il reste servi par Google News (news_ma.py).

Politesse : une requête par seconde au plus, un User-Agent qui s'annonce, et un cache (les flux ne sont reconstruits
que s'ils ont plus de GD_RSS_TTL_HOURS heures, 6 par défaut).
Pour les articles dont l'adresse cite une valeur de la watchlist, le vrai titre est lu sur la page (10 au plus par site).

Commande : atlasdesk rss   (ou automatiquement avant chaque analyse)
"""
import html
import os
import re
import time
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
from xml.sax.saxutils import escape

from . import bvc

ROOT = Path(__file__).resolve().parent.parent
RSS_DIR = Path(os.environ.get("GD_RSS_DIR", ROOT / "data" / "rss"))
DAYS = 45
MONTHS = {"janvier": 1, "fevrier": 2, "février": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7, "aout": 8,
          "août": 8, "septembre": 9, "octobre": 10, "novembre": 11, "decembre": 12, "décembre": 12}

_last = [0.0]


def _get(url, accept="text/html"):
    wait = 1.0 - (time.time() - _last[0])
    if wait > 0:
        time.sleep(wait)
    try:
        return bvc.http_get(url, timeout=25, accept=accept).decode("utf-8", "replace")
    finally:
        _last[0] = time.time()


def _clean(t):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", t or ""))).strip()


def _slug_title(url):
    s = url.rstrip("/").rsplit("/", 1)[-1]
    s = re.sub(r"\.html?$", "", s)
    s = re.sub(r"[-_]+", " ", re.sub(r"%[0-9A-Fa-f]{2}", " ", s)).strip()
    return s[:1].upper() + s[1:]


def _page_meta(url):
    """(vrai titre, date de publication) lus sur la page de l'article, ou (None, None)."""
    try:
        p = _get(url)
    except Exception:
        return None, None
    m = re.search(r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\']([^"\']+)', p, flags=re.I) or \
        re.search(r"<title[^>]*>(.*?)</title>", p, flags=re.I | re.S)
    title = None
    if m:
        title = re.split(r"\s[|–-]\s(?:L'?[ÉE]conomiste|LeBoursier|Le Boursier|Boursenews)", _clean(m.group(1)))[0].strip() or None
    d = re.search(r'(?:article:published_time|datePublished)["\']?\s*(?:content=|:)\s*["\']([0-9T:+\-.Z ]{10,})', p, flags=re.I)
    return title, (_iso(d.group(1)) if d else None)


def _keywords():
    kws = set()
    for s in bvc.WATCHLIST:
        kws |= {k.lower() for k in bvc.company(s)["keywords"] if len(k) > 3}
    return kws


def _mentions(text, kws):
    t = text.lower().replace("-", " ")
    return any(k in t for k in kws)


def _date_fr(text):
    m = re.search(r"(\d{1,2})\s+([A-Za-zéûÉÛ]+)\s+(20\d\d)", text)
    if m and m.group(2).lower() in MONTHS:
        return datetime(int(m.group(3)), MONTHS[m.group(2).lower()], int(m.group(1)), tzinfo=timezone.utc)
    m = re.search(r"(\d{2})/(\d{2})/(20\d\d)", text)
    if m:
        return datetime(int(m.group(3)), int(m.group(2)), int(m.group(1)), tzinfo=timezone.utc)
    return None


def _iso(s):
    try:
        d = datetime.fromisoformat(s.strip().replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def boursenews():
    base = "https://boursenews.ma"
    p = _get(base + "/")
    items, seen = [], set()
    for href, inner in re.findall(r'<a[^>]+href=["\'](/article/[^"\']+)["\'][^>]*>(.*?)</a>', p, flags=re.S | re.I):
        text = _clean(inner)
        if href in seen or len(text) < 20:
            continue
        seen.add(href)
        when = _date_fr(text)
        title = re.split(r"\s+(?:Lundi|Mardi|Mercredi|Jeudi|Vendredi|Samedi|Dimanche)\s+\d", text)[0]
        title = re.sub(r"^\d{2}/\d{2}/20\d\d\s+", "", title).strip()
        items.append({"title": title, "link": base + href, "date": when})
    return items


def _sitemap_items(urls_dates, kws, max_titles=10):
    """Articles d'un sitemap. Si plus de la moitié des <lastmod> tombent le même jour (sitemap régénéré d'un bloc),
    ces dates ne sont pas des dates de publication : on les ignore. Les articles qui citent la watchlist sont ouverts
    pour lire leur vrai titre et leur date ; un article sans date fiable est écarté."""
    from collections import Counter
    cutoff = datetime.now(timezone.utc) - timedelta(days=DAYS)
    days = Counter((lm or "")[:10] for _, lm in urls_dates)
    bulk = bool(urls_dates) and days.most_common(1)[0][1] > len(urls_dates) / 2
    items, fetched = [], 0
    for loc, lastmod in urls_dates:
        when = None if bulk else (_iso(lastmod) if lastmod else None)
        if when and when < cutoff:
            continue
        title = _slug_title(loc)
        if _mentions(loc, kws) and fetched < max_titles:
            real_title, published = _page_meta(loc)
            fetched += 1
            title, when = real_title or title, published or when
        if when is None or when < cutoff:
            continue
        items.append({"title": title, "link": loc, "date": when})
    return items


def leboursier(kws):
    x = _get("https://leboursier.ma/sitemap.xml", accept="application/xml")
    pairs = re.findall(r"<loc>([^<]+)</loc>\s*(?:<lastmod>([^<]+)</lastmod>)?", x)
    return _sitemap_items(pairs, kws)


def leconomiste(kws):
    idx = _get("https://www.leconomiste.com/sitemap_index.xml", accept="application/xml")
    locs = re.findall(r"<loc>([^<]+)</loc>", idx)

    def newest(kind):
        nums = [(int(m.group(1) or 1), u) for u in locs for m in [re.search(rf"/{kind}-sitemap(\d*)\.xml$", u)] if m]
        return [u for _, u in sorted(nums, reverse=True)[:1]]

    pairs = []
    for sm in newest("post") + newest("flash"):
        x = _get(sm, accept="application/xml")
        pairs += re.findall(r"<loc>([^<]+)</loc>\s*<lastmod>([^<]+)</lastmod>", x)
    return _sitemap_items(pairs, kws)


SITES = {
    "boursenews": ("Boursenews", "https://boursenews.ma/", lambda kws: boursenews()),
    "leboursier": ("LeBoursier", "https://leboursier.ma/", leboursier),
    "leconomiste": ("L'Économiste", "https://www.leconomiste.com/", leconomiste),
}


def to_rss(name, home, items):
    now = format_datetime(datetime.now(timezone.utc))
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '<rss version="2.0"><channel>',
           f"<title>{escape(name)} (flux reconstruit par atlasdesk)</title>", f"<link>{escape(home)}</link>",
           f"<description>Articles récents de {escape(name)}, reconstruits depuis des pages publiques.</description>",
           "<language>fr-MA</language>", f"<lastBuildDate>{now}</lastBuildDate>"]
    for it in items:
        out.append("<item>" + f"<title>{escape(it['title'])}</title><link>{escape(it['link'])}</link>"
                   f"<guid isPermaLink=\"true\">{escape(it['link'])}</guid>"
                   + (f"<pubDate>{format_datetime(it['date'])}</pubDate>" if it.get("date") else "") + "</item>")
    out.append("</channel></rss>")
    return "\n".join(out)


def path(key):
    return RSS_DIR / f"{key}.xml"


def build(force=False):
    """(re)construit les flux périmés. Renvoie {clé: message}."""
    ttl = float(os.environ.get("GD_RSS_TTL_HOURS", "6")) * 3600
    RSS_DIR.mkdir(parents=True, exist_ok=True)
    kws, report = _keywords(), {}
    for key, (name, home, fn) in SITES.items():
        p = path(key)
        if not force and p.exists() and time.time() - p.stat().st_mtime < ttl:
            report[key] = f"{name} : flux à jour ({p.name})"
            continue
        try:
            items = fn(kws)
            items.sort(key=lambda i: i["date"] or datetime(1970, 1, 1, tzinfo=timezone.utc), reverse=True)
            p.write_text(to_rss(name, home, items[:300]), encoding="utf-8")
            report[key] = f"{name} : {len(items)} articles -> {p.name}"
        except Exception as e:
            report[key] = f"{name} : échec ({str(e)[:100]})" + (" ; ancien flux conservé" if p.exists() else "")
    return report


def local_feeds():
    """(nom, chemin) des flux reconstruits disponibles."""
    return [(name, str(path(k))) for k, (name, _, _) in SITES.items() if path(k).exists()]
