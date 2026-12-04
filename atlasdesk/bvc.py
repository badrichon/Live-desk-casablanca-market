"""Cours de la Bourse de Casablanca (BVC), en dirhams (MAD).

Sources, dans cet ordre :
1. Fichier local data/bvc/<TICKER>.csv (ou .xlsx) : l'historique exporté depuis casablanca-bourse.com
   (page de l'instrument > Historique > Exporter), ou tout CSV avec des colonnes date / ouverture / plus haut /
   plus bas / clôture / volume. Les en-têtes français ou anglais, la virgule décimale et les espaces de milliers
   sont reconnus.
2. Yahoo Finance, suffixe .CS (MUT.CS). Couverture de la BVC non garantie et limitée en nombre de requêtes.

BVCscrap n'est plus utilisé : l'API Medias24 qu'il interroge est derrière une protection anti-robots.

Sortie : un DataFrame standardisé Date, Open, High, Low, Close, Volume (Volume = nombre de titres échangés),
trié du plus ancien au plus récent. daily_bars() renvoie les mêmes données en tuples pour le reste du code.
"""
import json
import os
import re
import ssl
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("GD_BVC_DATA_DIR", ROOT / "data" / "bvc"))
COLUMNS = ["Date", "Open", "High", "Low", "Close", "Volume"]

# Watchlist par défaut. keywords sert au filtrage des actualités.
COMPANIES = {
    "MUT": {"name": "Mutandis", "keywords": ["mutandis"]},
    "MNG": {"name": "Managem", "keywords": ["managem"]},
    "TQM": {"name": "Taqa Morocco", "keywords": ["taqa morocco", "taqa maroc", "taqa"]},
    "HPS": {"name": "HPS (Hightech Payment Systems)", "keywords": ["hps", "hightech payment"]},
    "AKT": {"name": "Akdital", "keywords": ["akdital"]},
    "IAM": {"name": "Maroc Telecom", "keywords": ["maroc telecom", "itissalat al-maghrib", "iam"]},
    "MASI": {"name": "MASI (indice de la Bourse de Casablanca)", "keywords": ["masi"]},
}
BENCHMARK = "MASI"   # data/bvc/MASI.csv : Market Data > Indices > Historique des indices > Exporter en Excel
WATCHLIST = [s.strip().upper() for s in os.environ.get("GD_WATCHLIST", "MUT,MNG,TQM,HPS,AKT,IAM").split(",") if s.strip()]

# Contexte de marché transmis aux agents
MARKET_CONTEXT = (
    "Marché : Bourse de Casablanca (BVC, Maroc). Devise : dirham marocain (MAD). Séance en continu du lundi au vendredi, "
    "09h30-15h30 heure de Casablanca (fixing de clôture ensuite) ; seuils de variation journaliers par valeur. "
    "Frais : environ 0,65 % TTC par ordre (courtage, commission Bourse, dépositaire, TVA), soit environ 1,3 % aller-retour. "
    "Vente à découvert non disponible pour un particulier : seules les positions acheteuses (long) sont possibles. "
    "Liquidité souvent faible sur une partie de la cote : le volume moyen quotidien en MAD compte autant que le signal. "
    "Fiscalité indicative : plus-values sur actions cotées et dividendes soumis à retenue à la source ; à vérifier selon "
    "la situation de l'investisseur.")


def company(symbol):
    s = symbol.upper()
    if s in COMPANIES:
        return COMPANIES[s]
    from .universe import UNIVERSE
    n = UNIVERSE.get(s, s)
    return {"name": n, "keywords": [n.lower()] + ([s.lower()] if len(s) > 2 else [])}


def _norm(s):
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


# en-tête normalisé -> colonne standard (le premier qui correspond gagne)
HEADER_MAP = [
    ("Date", ["date", "seance", "date seance", "jour"]),
    ("Open", ["open", "ouverture", "cours d ouverture", "premier cours"]),
    ("High", ["high", "plus haut", "haut", "max", "cours le plus haut"]),
    ("Low", ["low", "plus bas", "bas", "min", "cours le plus bas"]),
    ("Close", ["close", "cloture", "cours de cloture", "dernier cours", "cours", "dernier", "value", "adj close",
               "valeur indice", "valeur"]),
    ("Volume", ["volume", "nombre de titres echanges", "titres echanges", "quantite echangee", "nb titres", "quantite"]),
]
VALUE_HEADERS = ["volume des titres echanges", "volume mad", "capitaux", "montant", "volume en mad", "volume echange"]


def _num(x):
    if x is None:
        return float("nan")
    if isinstance(x, (int, float)):
        return float(x)
    t = str(x).strip().replace(" ", "").replace(" ", "").replace(" ", "").replace("MAD", "").replace("%", "")
    if not t or t in ("-", "--"):
        return float("nan")
    if "," in t and "." in t:
        t = t.replace(".", "").replace(",", ".") if t.rfind(",") > t.rfind(".") else t.replace(",", "")
    else:
        t = t.replace(",", ".")
    try:
        return float(t)
    except ValueError:
        return float("nan")


def _date(x):
    if hasattr(x, "date") and not isinstance(x, str):
        return x.date().isoformat() if hasattr(x, "hour") else x.isoformat()
    t = str(x).strip()[:19]
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y/%m/%d", "%Y-%m-%d %H:%M:%S", "%d/%m/%Y %H:%M:%S", "%d/%m/%y"):
        try:
            return datetime.strptime(t, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def standardize(df):
    """Any price table -> Date, Open, High, Low, Close, Volume (floats, ISO dates, oldest first, no duplicates)."""
    import pandas as pd
    cols = {c: _norm(c) for c in df.columns}
    pick = {}
    for std, names in HEADER_MAP:
        for c, n in cols.items():
            if c in pick.values():
                continue
            if std == "Volume" and n in VALUE_HEADERS:
                continue
            if n in names:
                pick[std] = c
                break
    if "Date" not in pick or "Close" not in pick:
        raise ValueError(f"colonnes date/clôture introuvables parmi {list(df.columns)}")
    out = pd.DataFrame({"Date": df[pick["Date"]].map(_date), "Close": df[pick["Close"]].map(_num)})
    for k in ("Open", "High", "Low"):
        out[k] = df[pick[k]].map(_num) if k in pick else out["Close"]
    if "Volume" in pick:
        out["Volume"] = df[pick["Volume"]].map(_num)
    else:
        val = next((c for c, n in cols.items() if n in VALUE_HEADERS), None)
        out["Volume"] = (df[val].map(_num) / out["Close"]) if val else float("nan")   # montant MAD -> nombre de titres
    out = out.dropna(subset=["Date", "Close"])
    for k in ("Open", "High", "Low"):
        out[k] = out[k].fillna(out["Close"])
    out["High"] = out[["High", "Open", "Close"]].max(axis=1)
    out["Low"] = out[["Low", "Open", "Close"]].min(axis=1)
    out["Volume"] = out["Volume"].fillna(0.0)
    out = out[out["Close"] > 0].drop_duplicates("Date", keep="last").sort_values("Date").reset_index(drop=True)
    return out[COLUMNS]


def _read_file(path):
    import pandas as pd
    if path.suffix.lower() in (".xlsx", ".xls"):
        return pd.read_excel(path)
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            txt = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    first = txt.splitlines()[0] if txt else ""
    sep = ";" if first.count(";") > first.count(",") else ("\t" if "\t" in first else ",")
    import io
    return pd.read_csv(io.StringIO(txt), sep=sep, dtype=str)


def local_file(symbol):
    for ext in (".csv", ".xlsx", ".xls"):
        p = DATA_DIR / f"{symbol.upper()}{ext}"
        if p.exists():
            return p
    return None


def _ssl_ctx():
    try:
        import truststore
        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except ImportError:
        return ssl.create_default_context()


def http_get(url, timeout=30, accept="*/*"):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (atlasdesk BVC research tool)", "Accept": accept})
    with urllib.request.urlopen(req, timeout=timeout, context=_ssl_ctx()) as r:
        return r.read()


def _yahoo(symbol, rng="2y"):
    import pandas as pd
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(symbol.upper() + '.CS')}?range={rng}&interval=1d"
    last = None
    for attempt in range(3):
        try:
            raw = json.loads(http_get(url, accept="application/json"))
            break
        except urllib.error.HTTPError as e:
            last = e
            if e.code == 429 and attempt < 2:
                time.sleep(3 * (attempt + 1))
                continue
            raise
    else:
        raise last
    res = (raw.get("chart") or {}).get("result")
    if not res:
        raise ValueError(f"Yahoo ne connaît pas {symbol}.CS")
    res = res[0]
    q = res["indicators"]["quote"][0]
    rows = [{"Date": datetime.fromtimestamp(ts, timezone.utc).date().isoformat(), "Open": q["open"][i], "High": q["high"][i],
             "Low": q["low"][i], "Close": q["close"][i], "Volume": q["volume"][i]} for i, ts in enumerate(res.get("timestamp") or [])]
    df = pd.DataFrame(rows, columns=COLUMNS).dropna(subset=["Close"])
    if df.empty:
        raise ValueError(f"Yahoo n'a renvoyé aucun cours pour {symbol}.CS")
    return standardize(df)


SOURCE = {}  # symbol -> description of the source actually used


def dividends(symbol):
    """[(date de détachement ISO, montant MAD)] de data/bvc/dividendes.csv (calendrier financier officiel :
    casablanca-bourse.com > Émetteurs > Calendrier financier > Calendrier des dividendes)."""
    import pandas as pd
    p = DATA_DIR / "dividendes.csv"
    if not p.exists():
        return []
    df = pd.read_csv(p, sep=";", dtype=str)
    df = df[df["Ticker"].str.strip().str.upper() == symbol.upper()]
    return sorted((d, a) for d, a in ((_date(x), _num(y)) for x, y in zip(df["Date de detachement"], df["Montant"])) if d and a == a and a > 0)


def adjust_dividends(df, divs):
    """Ajustement rétroactif (méthode usuelle) : pour chaque détachement à la date d, les cours des séances
    antérieures à d sont multipliés par (1 - dividende / clôture de la veille). Les rendements ne montrent plus la
    baisse mécanique du jour de détachement ; les cours postérieurs au dernier détachement restent les cours réels.
    Les volumes (nombre de titres) ne changent pas. Renvoie (df ajusté, nombre de dividendes appliqués)."""
    n = 0
    df = df.copy()
    for d, amount in divs:
        before = df["Date"] < d
        if not before.any() or before.all():
            continue
        prev_close = float(df.loc[before, "Close"].iloc[-1])
        if prev_close <= amount:
            continue
        f = 1 - amount / prev_close
        for k in ("Open", "High", "Low", "Close"):
            df.loc[before, k] = df.loc[before, k] * f
        n += 1
    return df, n


def split_events(raw):
    """Divisions (ou regroupements) de nominal repérées dans un export officiel brut : le nombre d'actions implicite
    (Capitalisation / cours) est multiplié par r ET le cours divisé par environ r le même jour (une augmentation de
    capital change le nombre d'actions sans faire chuter le cours : elle n'est pas retenue). Renvoie [(date, r)]."""
    import pandas as pd
    cols = {_norm(c): c for c in raw.columns}
    cap = cols.get("capitalisation")
    date_col = next((cols[n] for n in ("seance", "date") if n in cols), None)
    close_col = next((cols[n] for n in ("dernier cours", "cours de cloture", "cloture", "close") if n in cols), None)
    if not (cap and date_col and close_col):
        return []
    df = pd.DataFrame({"Date": raw[date_col].map(_date), "Close": raw[close_col].map(_num), "Cap": raw[cap].map(_num)})
    df = df.dropna().query("Close > 0 and Cap > 0").drop_duplicates("Date").sort_values("Date").reset_index(drop=True)
    out = []
    for i in range(1, len(df)):
        r = (df.Cap[i] / df.Close[i]) / (df.Cap[i - 1] / df.Close[i - 1])
        px = df.Close[i] / df.Close[i - 1]
        if (r >= 1.5 or r <= 1 / 1.5) and abs(px * r - 1) < 0.25:
            out.append((df.Date[i], round(r, 4)))
    return out


def adjust_splits(df, splits):
    """Cours antérieurs divisés par r, volumes (titres) multipliés par r : la série devient continue."""
    df = df.copy()
    for d, r in splits:
        before = df["Date"] < d
        for k in ("Open", "High", "Low", "Close"):
            df.loc[before, k] = df.loc[before, k] / r
        df.loc[before, "Volume"] = df.loc[before, "Volume"] * r
    return df


def adjust_tuples(bars, symbol):
    """Même ajustement sur une liste de tuples déjà coupée (rejeu) : seuls les dividendes détachés à l'intérieur de la
    période comptent, donc aucun dividende futur n'influence les cours vus à la date de coupure."""
    import pandas as pd
    if not bars or os.environ.get("GD_ADJUST_DIVIDENDS", "1") == "0":
        return bars
    df, _ = adjust_dividends(pd.DataFrame(bars, columns=COLUMNS), dividends(symbol))
    return [(r.Date, float(r.Open), float(r.High), float(r.Low), float(r.Close), float(r.Volume)) for r in df.itertuples(index=False)]


def load(symbol, days=500, adjust=True):
    """DataFrame Date/Open/High/Low/Close/Volume en MAD pour un ticker BVC (MUT, IAM...).
    adjust=True : cours ajustés des dividendes (analyse). adjust=False : cours bruts (portefeuille fictif, score)."""
    s = symbol.upper()
    errors = []
    f = local_file(s)
    if f:
        try:
            raw = _read_file(f)
            df = standardize(raw)
            if len(df):
                adj = ""
                if adjust and os.environ.get("GD_ADJUST_DIVIDENDS", "1") != "0":   # dividendes d'abord, en cours d'origine
                    df, n = adjust_dividends(df, dividends(s))
                    adj = f", ajusté de {n} dividende(s)" if n else ""
                splits = split_events(raw)   # divisions de nominal : toujours corrigées (aucun effet économique)
                if splits:
                    df = adjust_splits(df, splits)
                    adj += ", division(s) de nominal : " + ", ".join(f"{d} x{r:g}" for d, r in splits)
                SOURCE[s] = f"fichier local {f.relative_to(ROOT) if f.is_relative_to(ROOT) else f} (dernière séance {df['Date'].iloc[-1]}{adj})"
                return df.tail(days).reset_index(drop=True)
            errors.append(f"{f.name} : aucune ligne exploitable")
        except Exception as e:
            errors.append(f"{f.name} : {e}")
    else:
        errors.append(f"pas de fichier {DATA_DIR / (s + '.csv')}")
    if os.environ.get("GD_BVC_YAHOO", "1") != "0":
        try:
            df = _yahoo(s)
            SOURCE[s] = f"Yahoo Finance {s}.CS (dernière séance {df['Date'].iloc[-1]})"
            return df.tail(days).reset_index(drop=True)
        except Exception as e:
            errors.append(f"Yahoo {s}.CS : {str(e)[:160]}")
    raise SystemExit(
        f"Aucun cours BVC pour {s}.\n  - " + "\n  - ".join(errors) +
        f"\nTéléchargez l'historique de {company(s)['name']} sur casablanca-bourse.com (page de l'instrument > Historique)"
        f" et enregistrez-le sous {DATA_DIR / (s + '.csv')}.")


def daily_bars(symbol, days=400, adjust=True):
    """Même données que load(), en tuples (date, open, high, low, close, volume) pour le reste du code."""
    df = load(symbol, days, adjust)
    return [(r.Date, float(r.Open), float(r.High), float(r.Low), float(r.Close), float(r.Volume)) for r in df.itertuples(index=False)]
