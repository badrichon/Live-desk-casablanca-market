"""Mise à jour automatique des cours BVC depuis l'export officiel de casablanca-bourse.com.

Un vrai navigateur (Playwright, Chromium sans fenêtre) ouvre Market Data > Cours, choisit la valeur, la période
(1 mois par défaut) et clique « Télécharger les données (Excel) », comme un utilisateur. Le fichier obtenu est fusionné
avec data/bvc/<TICKER>.csv (une ligne par séance, les séances déjà présentes sont mises à jour). Le MASI passe par
Market Data > Indices > Historique des indices > Exporter en Excel.

Conditions d'utilisation du site (article 9, mentions légales consultées le 29/11/2026) : la reproduction des données
est autorisée « aux fins exclusives d'information pour un usage personnel et privé » ; tout usage commercial est
interdit. Ce module est donc DÉSACTIVÉ par défaut pour les mises à jour automatiques : activez-le avec
GD_AUTO_PRICES=1 (une seule passe par jour, après la clôture, quelques secondes entre deux valeurs).
Commande manuelle : atlasdesk prices [--period "1 mois"|"3 mois"|"1 an"|"3 ans"] [TICKER ...]
"""
import csv
import io
import os
import time
from datetime import date, datetime
from pathlib import Path

from . import bvc

BASE = "https://www.casablanca-bourse.com"
PERIODS = ["1 mois", "3 mois", "6 mois", "1 an", "2 ans", "3 ans"]


def enabled():
    return os.environ.get("GD_AUTO_PRICES", "0") == "1"


def _read_rows(text):
    rows = [[c.strip() for c in r] for r in csv.reader(io.StringIO(text), delimiter=";")]
    if rows and rows[0]:
        rows[0][0] = rows[0][0].lstrip("﻿")
    return (rows[0], rows[1:]) if rows else ([], [])


def merge(path, new_text):
    """Fusionne un export officiel dans le fichier existant. Renvoie le nombre de séances ajoutées."""
    head_new, new = _read_rows(new_text)
    if not head_new or not new:
        return 0
    if path.exists():
        raw = path.read_bytes()
        txt = next((raw.decode(e) for e in ("utf-8-sig", "cp1252") if _decodes(raw, e)), raw.decode("latin-1"))
        head_old, old = _read_rows(txt)
        if head_old and [h.strip() for h in head_old] != [h.strip() for h in head_new]:
            raise ValueError(f"colonnes différentes entre {path.name} et l'export : fusion refusée")
    else:
        old = []
    key = lambda r: datetime.strptime(r[0].strip(), "%d/%m/%Y").date() if r and "/" in r[0] else date.min
    by_day = {r[0].strip(): r for r in old if r}
    before = len(by_day)
    for r in new:
        if r and r[0].strip():
            by_day[r[0].strip()] = r
    rows = sorted(by_day.values(), key=key, reverse=True)   # même ordre que l'export : la plus récente en tête
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(head_new)
        w.writerows(rows)
    tmp.replace(path)
    return len(by_day) - before


def _decodes(raw, enc):
    try:
        raw.decode(enc)
        return True
    except UnicodeDecodeError:
        return False


def _download(page, click_selector):
    with page.expect_download(timeout=60_000) as dl:
        page.click(click_selector)
    p = dl.value.path()
    raw = Path(p).read_bytes()
    return raw.decode("utf-8-sig") if _decodes(raw, "utf-8-sig") else raw.decode("cp1252")


def update(symbols=None, period="1 mois", log=print, pause=4.0):
    """Met à jour les fichiers de cours. Renvoie {ticker: message}."""
    from playwright.sync_api import sync_playwright
    from . import lock
    with lock.hold("prices"):
        return _update(symbols, period, log, pause, sync_playwright)


def _update(symbols, period, log, pause, sync_playwright):
    if period not in PERIODS:
        raise ValueError(f"période inconnue : {period}")
    symbols = [s.upper() for s in (symbols or bvc.WATCHLIST + [bvc.BENCHMARK])]
    out = {}
    bvc.DATA_DIR.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page(accept_downloads=True, locale="fr-FR")
        page.set_default_timeout(45_000)   # aucune action ne peut bloquer indéfiniment
        stocks = [s for s in symbols if s != bvc.BENCHMARK]
        if stocks:
            page.goto(f"{BASE}/market-data/cours", wait_until="networkidle", timeout=90_000)
            for s in stocks:
                try:
                    sel = page.locator("select").filter(has=page.locator("option", has_text="Sélectionner")).first
                    values = sel.locator("option").evaluate_all("os => os.map(o => [o.value, o.textContent.trim()])")
                    value = next((v for v, _ in values if v.strip().upper() == s), None)
                    if not value:
                        out[s] = "ticker absent de la liste officielle"
                        continue
                    sel.select_option(value=value)
                    page.get_by_role("button", name="Par période").click()
                    page.locator("select").filter(has=page.locator("option", has_text="3 ans")).first.select_option(label=period)
                    page.get_by_role("button", name="Rechercher", exact=True).last.click()   # le 1er est la recherche du site
                    page.wait_for_selector("text=Télécharger les données", timeout=60_000)
                    page.wait_for_timeout(1500)
                    text = _download(page, "text=Télécharger les données")
                    n = merge(bvc.DATA_DIR / f"{s}.csv", text)
                    out[s] = f"{n} séance(s) ajoutée(s)"
                except Exception as e:
                    out[s] = f"échec : {str(e).splitlines()[0][:140]}"
                    try:   # page dans un état incertain : on repart d'une page propre pour la valeur suivante
                        page.goto(f"{BASE}/market-data/cours", wait_until="networkidle", timeout=90_000)
                    except Exception:
                        pass
                log(f"  {s} : {out[s]}")
                time.sleep(pause)
        if bvc.BENCHMARK in symbols:
            try:
                page.goto(f"{BASE}/market-data/indices", wait_until="networkidle", timeout=90_000)
                page.get_by_role("button", name="Historique des indices").click()
                idx = page.locator("select").filter(has=page.locator("option", has_text="MASI 20")).first
                idx.select_option(value="MASI")
                page.locator("select").filter(has=page.locator("option", has_text="Choisir une période")).first.select_option(label=period)
                page.get_by_role("button", name="Appliquer").click()
                page.wait_for_timeout(3000)
                text = _download(page, "text=Exporter en Excel")
                n = merge(bvc.DATA_DIR / f"{bvc.BENCHMARK}.csv", text)
                out[bvc.BENCHMARK] = f"{n} séance(s) ajoutée(s)"
            except Exception as e:
                out[bvc.BENCHMARK] = f"échec : {str(e).splitlines()[0][:140]}"
            log(f"  {bvc.BENCHMARK} : {out[bvc.BENCHMARK]}")
        browser.close()
    return out
