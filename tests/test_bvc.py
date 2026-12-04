"""BVC data parsing, local backtest and French news filtering, offline."""
import pandas as pd

from atlasdesk import backtest, bvc, news_ma


def test_french_bvc_export_is_standardized(tmp_path, monkeypatch):
    csv = ("Séance;Instrument;Ouverture;Dernier cours;Plus haut;Plus bas;Nombre de titres échangés;Volume des titres échangés\n"
           "21/11/2026;MUTANDIS;251,00;255,50;256,00;250,10;1 234;315 287,00\n"
           "20/11/2026;MUTANDIS;249,00;251,00;252,00;248,00;980;246 000,00\n")
    (tmp_path / "MUT.csv").write_text(csv, encoding="cp1252")
    monkeypatch.setattr(bvc, "DATA_DIR", tmp_path)
    df = bvc.load("MUT")
    assert list(df.columns) == bvc.COLUMNS and list(df["Date"]) == ["2026-11-20", "2026-11-21"]     # oldest first
    assert df["Close"].iloc[-1] == 255.5 and df["Volume"].iloc[-1] == 1234 and df["High"].iloc[-1] == 256.0
    assert "fichier local" in bvc.SOURCE["MUT"]
    assert bvc.daily_bars("MUT")[-1] == ("2026-11-21", 251.0, 256.0, 250.1, 255.5, 1234.0)


def test_split_is_detected_but_not_a_capital_increase(tmp_path, monkeypatch):
    rows = ["Séance;Ticker;Instrument;Ouverture;Dernier Cours;Plus Haut;Plus Bas;Volume (MAD);Titres Échangés;Nb Transactions;Capitalisation"]
    px = [12000, 12100, 1215, 1220]            # division par 10 le 3e jour
    shares = [10_000, 10_000, 100_000, 100_000]
    for i, (p, sh) in enumerate(zip(px, shares)):
        rows.append(f"0{i + 1}/07/2026;MNG;MANAGEM;{p};{p};{p};{p};0;10;1;{p * sh}")
    rows.append("05/07/2026;MNG;MANAGEM;1220;1220;1220;1220;0;10;1;" + str(1220 * 120_000))   # augmentation de capital : pas de chute
    (tmp_path / "MNG.csv").write_text("\n".join(rows), encoding="utf-8")
    monkeypatch.setattr(bvc, "DATA_DIR", tmp_path)
    assert bvc.split_events(bvc._read_file(tmp_path / "MNG.csv")) == [("2026-07-03", 10.0)]
    df = bvc.load("MNG", adjust=False)
    assert list(df["Close"]) == [1200, 1210, 1215, 1220, 1220] and df["Volume"].iloc[0] == 100   # continu, volumes x10
    assert "division" in bvc.SOURCE["MNG"]


def test_value_only_export_gives_share_volume():
    df = bvc.standardize(pd.DataFrame({"Date": ["2026-11-21"], "Cours de clôture": ["100,00"], "Capitaux": ["50 000"]}))
    assert df["Volume"].iloc[0] == 500 and df["Open"].iloc[0] == 100


def _bars(closes):
    return [(f"2026-{1 + i // 28:02d}-{1 + i % 28:02d}", c, c * 1.01, c * 0.99, c, 1e4) for i, c in enumerate(closes)]


def test_backtest_fees_and_next_open_execution():
    flat = _bars([100.0] * 200)
    r = backtest.run(flat, {"strategies": []})
    bh = r["rows"][0]
    assert bh["strategie"] == "buy_and_hold" and bh["trades"] == 1
    assert abs(bh["rendement"] - (1 - 0.0065) + 1) < 1e-9       # flat prices: buy-and-hold loses exactly the buy fee
    assert "oos_end" in r["text"] and r["embargo_bars"] >= 50


def test_backtest_maps_neon_strategies():
    strats, notes = backtest.from_plan({"strategies": [{"name": "cassure 30 séances", "type": "breakout", "params": {"n": 30}},
                                                       {"name": "magie", "rules": "lune"}]})
    assert ("breakout", {"n": 30.0}) in strats and ("sma_cross", {"fast": 20, "slow": 50}) in strats
    assert any("magie" in n for n in notes)


def test_news_filter_uses_word_boundaries():
    assert news_ma._matches("Maroc Telecom relève ses objectifs", ["maroc telecom"], "IAM")
    assert news_ma._matches("Résultats : IAM en hausse", ["maroc telecom"], "IAM")
    assert not news_ma._matches("William Shakespeare", ["maroc telecom"], "IAM")
    assert "gl=MA" in news_ma.google_news_url("MUT") and "hl=fr" in news_ma.google_news_url("MUT")
    urls = " ".join(u for _, u in news_ma.feeds("MUT"))
    for dom in ("medias24.com", "leconomiste.com", "boursenews.ma", "leboursier.ma"):
        assert "site%3A" + dom in urls


def test_rebuilt_rss_is_valid_and_read_first(tmp_path, monkeypatch):
    import feedparser
    from datetime import datetime, timezone
    from atlasdesk import rss_builder
    monkeypatch.setattr(rss_builder, "RSS_DIR", tmp_path)
    now = datetime.now(timezone.utc)
    xml = rss_builder.to_rss("Boursenews", "https://boursenews.ma/", [
        {"title": "Mutandis : le chiffre d'affaires progresse de 29% & plus", "link": "https://boursenews.ma/article/a", "date": now},
        {"title": "Sans date", "link": "https://boursenews.ma/article/b", "date": None}])
    d = feedparser.parse(xml.encode())
    assert not d.bozo and len(d.entries) == 2 and d.entries[0].title.endswith("& plus")
    rss_builder.path("boursenews").write_text(xml, encoding="utf-8")
    assert news_ma.feeds("MUT")[0] == ("Boursenews (flux reconstruit)", str(tmp_path / "boursenews.xml"))
    assert len(news_ma._parse(str(tmp_path / "boursenews.xml"))) == 2


def test_rss_builder_parses_french_dates_and_slugs():
    from atlasdesk import rss_builder
    assert rss_builder._date_fr("Casanet ... Samedi 28 Novembre 2026 - par bourse news").day == 28
    assert rss_builder._date_fr("23/11/2026 Flash Momentum").month == 11
    assert rss_builder._slug_title("https://leboursier.ma/mutandis-agr-maintient-sa-recommandation.html/") == "Mutandis agr maintient sa recommandation"
    assert rss_builder._mentions("https://x/taqa-morocco-resultats/", {"taqa morocco"})


def test_price_merge_adds_new_sessions_and_keeps_history(tmp_path):
    from atlasdesk import prices
    head = "Séance;Ticker;Instrument;Ouverture;Dernier Cours;Plus Haut;Plus Bas;Volume (MAD);Titres Échangés;Nb Transactions;Capitalisation"
    old = "\n".join([head, "20/11/2026;MUT  ;MUTANDIS SCA;220;221;222;219;1000;5;1;100", "19/11/2026;MUT;MUTANDIS SCA;219;220;221;218;1000;5;1;100"])
    (tmp_path / "MUT.csv").write_text("﻿" + old, encoding="utf-8")
    new = "\n".join([head, "21/11/2026;MUT;MUTANDIS SCA;221;223;224;220;2000;9;2;100", "20/11/2026;MUT;MUTANDIS SCA;220;221.5;222;219;1000;5;1;100"])
    assert prices.merge(tmp_path / "MUT.csv", new) == 1                     # une séance nouvelle, l'autre mise à jour
    lines = (tmp_path / "MUT.csv").read_text(encoding="utf-8").splitlines()
    assert [l.split(";")[0] for l in lines[1:]] == ["21/11/2026", "20/11/2026", "19/11/2026"]   # plus récente en tête
    assert lines[2].split(";")[4] == "221.5" and lines[2].split(";")[1] == "MUT"
    with __import__("pytest").raises(ValueError):
        prices.merge(tmp_path / "MUT.csv", "Date;Close\n21/11/2026;1")       # colonnes différentes : refus
