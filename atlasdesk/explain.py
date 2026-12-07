"""Explication d'une analyse pour l'interface : le « fil » de l'idée et les seuils de bascule.

Tout est déduit du fichier d'analyse enregistré (reports/<TICKER>-latest.run.json) et des seuils du moteur
(rules.mandate, laws.mandate, data.confirm_thresholds). Rien n'est inventé ni recalculé par l'IA : aucune fonction
de ce module n'appelle Gemini. L'interface peut donc consulter et rejouer une délibération gratuitement.

Niveaux de conviction du fil : 3 achat plein · 2 achat réduit · 1 attente · 0 panne (le fil se rompt).
"""
import json
import re
from datetime import date

LEVEL = {"GO": 3, "GO SMALLER": 2, "NO-GO": 1}
LEVEL_LABEL = {3: "Achat", 2: "Achat réduit", 1: "Attente", 0: "Panne"}
ROUTES = {   # tri adaptatif : les agents ne sont pas sollicités
    "veille": "Veille : le marché ne confirme pas, les agents ne sont pas sollicités.",
    "bloqué": "Bloqué avant les agents.",
    "données périmées": "Cours trop anciens : les agents ne sont pas sollicités.",
    "inchangé": "Dossier identique à la dernière évaluation : le verdict précédent tient.",
    "lecture": "Lecture d'actualité seule : aucun achat possible sans le comité.",
    "budget épuisé": "Budget d'appels Gemini insuffisant pour cette analyse.",
}


def failure_cause(*texts):
    """Cause lisible d'une panne à partir des messages d'erreur enregistrés, ou None."""
    t = " ".join(str(x or "") for x in texts)
    if not t.strip():
        return None
    rules = [(r"\b402\b|RESOURCE_EXHAUSTED.*prepay|credits are depleted", "Crédits Gemini épuisés (erreur 402)"),
             (r"\b429\b|quota", "Quota Gemini dépassé (erreur 429)"),
             (r"\b404\b|not found", "Modèle Gemini introuvable (erreur 404)"),
             (r"\b40[13]\b|API key|PERMISSION", "Clé Gemini refusée"),
             (r"\b50[0-4]\b|UNAVAILABLE|overloaded", "Service Gemini indisponible"),
             (r"timed? ?out|Timeout|délai", "Délai dépassé"),
             (r"Connection|getaddrinfo|SSL|réseau", "Réseau inaccessible"),
             (r"incompl", "Réponse de Carbon incomplète"),
             (r"échou|failed|error|erreur", "Erreur pendant l'analyse")]
    for pattern, label in rules:
        if re.search(pattern, t, re.I):
            return label
    return None


def is_failure(run):
    return (run or {}).get("judge_engine") == "échec" or (run or {}).get("route") == "indisponible"


def summary(run):
    """Résumé compact pour la watchlist : état, libellé et cause éventuelle."""
    run = run or {}
    route = run.get("route")
    if is_failure(run):
        j = run.get("judge") or {}
        cause = failure_cause(*(j.get("reasons") or []), *(s.get("stderr") for s in run.get("stages", [])))
        return {"state": "panne", "label": "Panne", "final": "INDISPONIBLE", "cause": cause or "Analyse interrompue"}
    if route and route not in ("comité", "indisponible"):
        return {"state": "tri", "label": route.capitalize(), "final": run.get("final"), "cause": ROUTES.get(route, "")}
    final = run.get("final")
    state = {"GO": "achat", "GO SMALLER": "reduit", "NO-GO": "attente"}.get(final, "aucune")
    return {"state": state, "label": {"achat": "Achat", "reduit": "Achat réduit", "attente": "Attente"}.get(state, "Pas d'analyse"),
            "final": final, "cause": None}


def _neon(stage):
    out = (stage or {}).get("output") or ""
    try:
        d = json.loads(out[out.index("{"): out.rindex("}") + 1])
    except ValueError:
        d = {}
    return d, out


def _argon_sections(text):
    parts = re.split(r"\*\*\s*([A-ZÉÈÀ][A-ZÉÈÀ /'’-]{2,40})\s*\*\*", text or "")
    if len(parts) < 3:
        return [{"title": "Débat", "text": (text or "").strip()}] if text else []
    return [{"title": parts[i].strip().capitalize(), "text": parts[i + 1].strip()} for i in range(1, len(parts) - 1, 2)]


def fr(x, d=2):
    """Nombre au format français : 1 056,56."""
    return f"{x:,.{d}f}".replace(",", " ").replace(".", ",")


def _cap(s):
    return s[:1].upper() + s[1:]


def _clip(s, n=600):
    s = re.sub(r"\*\*", "", str(s or "")).strip()
    return s if len(s) <= n else s[: n - 1].rsplit(" ", 1)[0] + " …"


def _stage(run, prefix):
    return next((s for s in run.get("stages", []) if str(s.get("stage", "")).startswith(prefix)), None)


def _stage_failed(stage):
    st = str((stage or {}).get("status", ""))
    return st.startswith("échec") or st == "indisponible"


def path(run, laws_names=None):
    """Les étapes du fil, dans l'ordre : Données, Neon, Hydrogen, Argon, Carbon, Règles, Lois, Verdict.
    Chaque étape : key, who, role, status (ok · panne · partiel · absent · ignoré), level (0-3 ou None),
    stance (une phrase), says (extrait), proof (liste {label, text}), decisive (bool)."""
    run = run or {}
    m = run.get("metrics") or {}
    st = []

    def add(key, who, role, status, level, stance, says="", proof=None):
        st.append({"key": key, "who": who, "role": role, "status": status, "level": level, "stance": stance,
                   "says": _clip(says, 900), "proof": [p for p in (proof or []) if p.get("text")]})

    data_proof = [{"label": "Indicateurs calculés en Python", "text": run.get("metrics_txt") or ""},
                  {"label": "Liquidité", "text": run.get("liquidity") or ""},
                  {"label": "Actualités lues", "text": "\n".join(f"{a.get('date', '')} · {a.get('source', '')} · {a.get('titre', '')}"
                                                                for a in (run.get("news") or [])[:12])}]
    add("donnees", "Données", "Cours, MASI, actualités", "ok", None,
        f"Séance du {m.get('date', '?')} · le marché {'confirme' if m.get('market_confirms') else 'ne confirme pas'} (tendance et volume).",
        run.get("liquidity") or "", data_proof)

    route = run.get("route")
    if route and route not in ("comité", "indisponible"):
        add("tri", "Tri", "Avant Gemini", "ok", 1, ROUTES.get(route, route), (run.get("rules") or {}).get("reasons", [""])[0],
            [{"label": "Étape enregistrée", "text": s.get("output", "")} for s in run.get("stages", [])])
        for key, who, role in (("neon", "Neon", "Thèse"), ("hydrogen", "Hydrogen", "Test"), ("argon", "Argon", "Contestation"),
                               ("carbon", "Carbon", "Décision")):
            add(key, who, role, "ignoré", None, "Non sollicité : aucun appel Gemini.")
        add("verdict", "Verdict", "Décision finale", "ok", 1, summary(run)["label"] + " · " + ROUTES.get(route, ""))
        _mark_decisive(st, key="tri")
        return st

    # Neon : la thèse
    neon = _stage(run, "Neon")
    nd, nout = _neon(neon)
    if neon is None:
        add("neon", "Neon", "Thèse", "absent", None, "Étape absente de cette archive.")
    elif _stage_failed(neon):
        add("neon", "Neon", "Thèse", "panne", 0, "N'a pas pu formuler de thèse : " + (failure_cause(neon.get("stderr"), neon.get("status")) or "échec") + ".",
            "", [{"label": "Message d'erreur", "text": neon.get("stderr", "")}])
    else:
        long = nd.get("direction") == "long"
        add("neon", "Neon", "Thèse", "ok", 3 if long else 1,
            "Propose une idée d'achat." if long else "Ne voit pas d'idée d'achat.",
            nd.get("thesis") or nout, [{"label": "Thèse et plan de test", "text": nout}])

    # Hydrogen : le test
    hy = _stage(run, "Hydrogen")
    if hy is None:
        add("hydrogen", "Hydrogen", "Test", "absent", None, "Étape absente de cette archive.")
    else:
        synth, _, raw = (hy.get("output") or "").partition("--- Données brutes ---")
        partial = not str(hy.get("status", "")).startswith("ok") or hy.get("status") == "ok (sans synthèse)"
        status = "panne" if _stage_failed(hy) else "partiel" if partial else "ok"
        stance = ("Backtest calculé, mais sans synthèse : " + (failure_cause(hy.get("stderr")) or "IA indisponible") + "."
                  if status == "partiel" else "Teste la thèse sur l'historique de la Bourse de Casablanca.")
        add("hydrogen", "Hydrogen", "Test", status, None, stance, synth if status == "ok" else (raw or synth),
            [{"label": "Backtest local (Python)", "text": (raw or synth).strip()}, {"label": "Synthèse d'Hydrogen", "text": synth.strip() if status == "ok" else ""},
             {"label": "Message d'erreur", "text": hy.get("stderr", "") if status != "ok" else ""}])

    # Argon : la contestation
    ar = _stage(run, "Argon")
    if ar is None:
        add("argon", "Argon", "Contestation", "absent", None, "Étape absente de cette archive.")
    elif _stage_failed(ar) or not ar.get("output"):
        add("argon", "Argon", "Contestation", "panne", 0, "Débat impossible : " + (failure_cause(ar.get("stderr"), ar.get("status")) or "échec") + ".",
            "", [{"label": "Message d'erreur", "text": ar.get("stderr", "")}])
    else:
        sec = _argon_sections(ar["output"])
        bear = next((s for s in sec if s["title"].lower().startswith(("bear", "baiss", "contre"))), None)
        add("argon", "Argon", "Contestation", "ok", None, "Oppose les arguments haussiers, baissiers et de risque.",
            (bear or (sec[0] if sec else {})).get("text", ""), [{"label": s["title"], "text": s["text"]} for s in sec])

    # Carbon : la décision
    j = run.get("judge") or {}
    if is_failure(run) and run.get("judge_engine") == "échec":
        add("carbon", "Carbon", "Décision", "panne", 0,
            "Aucun verdict : " + (failure_cause(*(j.get("reasons") or [])) or "réponse inutilisable") + ".",
            "", [{"label": "Message d'erreur", "text": "\n".join(map(str, j.get("reasons") or []))}])
    elif not j:
        add("carbon", "Carbon", "Décision", "absent", None, "Aucun verdict enregistré.")
    else:
        v = j.get("verdict")
        lvl = LEVEL.get(v, 1)
        stance = {"GO": "Tranche : achat.", "GO SMALLER": "Tranche : achat réduit.", "NO-GO": "Tranche : pas d'achat."}.get(v, "Verdict : " + str(v))
        if j.get("p_win") not in (None, ""):
            stance += f" Probabilité annoncée d'atteindre l'objectif avant le stop : {float(j['p_win']) * 100:.0f} %."
        proof = [{"label": "Raisons", "text": "\n".join("· " + str(x) for x in j.get("reasons") or [])},
                 {"label": "Désaccords tranchés", "text": "\n".join("· " + str(x) for x in j.get("conflicts") or [])},
                 {"label": "Corrections apportées au plan", "text": "\n".join("· " + str(x) for x in j.get("fixes") or [])},
                 {"label": "Qui vend en face ?", "text": j.get("other_side") or ""},
                 {"label": "Avantage revendiqué", "text": j.get("edge") or ""},
                 {"label": "Invalidation", "text": j.get("invalidation") or ""}]
        add("carbon", "Carbon", "Décision", "ok", lvl, stance, j.get("thesis") or (j.get("reasons") or [""])[0], proof)

    failed = any(s["status"] == "panne" for s in st if s["key"] in ("neon", "argon", "carbon"))
    # Règles dures (ne peuvent que durcir)
    rl = run.get("rules") or {}
    if failed:
        add("regles", "Règles", "Risque 1-2 %, liquidité", "ignoré", None, "Sans verdict valide, les règles n'ont rien à vérifier.")
        add("lois", "Lois", "Lois de trading", "ignoré", None, "Sans verdict valide, les lois n'ont rien à vérifier.")
    else:
        rv = rl.get("verdict")
        prev = next((x["level"] for x in reversed(st) if x["level"] is not None), 3)
        add("regles", "Règles", "Risque 1-2 %, liquidité", "ok", min(prev, LEVEL.get(rv, 1)),
            "Toutes les règles dures sont respectées." if rv == "GO" else "Les règles dures réduisent la position." if rv == "GO SMALLER"
            else "Les règles dures interdisent l'achat.", "\n".join(rl.get("reasons") or []),
            [{"label": "Raisons des règles", "text": "\n".join("· " + str(x) for x in rl.get("reasons") or [])}])
        lw = run.get("laws")
        if lw and lw.get("results") is not None:
            res = lw["results"]
            bad = [x for x in res if x.get("status") == "fail"]
            cut = [x for x in res if x.get("status") == "cut"]
            lvl = min(1 if bad else 2 if cut else 3, next((x["level"] for x in reversed(st) if x["level"] is not None), 3))
            hit = bad or cut
            add("lois", "Lois", "Lois de trading", "ok", lvl,
                ("Bloquent : " if bad else "Réduisent : " if cut else "Aucune loi ne s'oppose.") + ", ".join(x.get("name", x.get("law", "")) for x in hit),
                "\n".join(f"{x.get('name')} : {x.get('detail')}" for x in hit),
                [{"label": "Toutes les lois", "text": "\n".join(f"{'✕' if x.get('status') == 'fail' else '◐' if x.get('status') == 'cut' else '✓'} "
                                                                 f"{x.get('name')} : {x.get('detail')}" for x in res)}])
        else:   # archive ancienne : seules les lois peuvent expliquer un verdict plus dur que règles + juge
            before = min([x for x in (LEVEL.get(rl.get("verdict")), LEVEL.get(j.get("verdict"))) if x] or [1])
            after = LEVEL.get(run.get("final"), 1)
            add("lois", "Lois", "Lois de trading", "absent", after if after < before else None,
                "Une loi de trading a bloqué ou réduit l'achat (détail non conservé dans cette archive)." if after < before
                else "Détail des lois non conservé dans cette archive.")

    # Verdict final
    if failed:
        s = summary(run)
        add("verdict", "Verdict", "Décision finale", "panne", 0, "Panne : " + s["cause"] + ". Ce n'est pas un verdict de marché.")
    else:
        fl = LEVEL.get(run.get("final"), 1)
        o = run.get("order") or {}
        stance = LEVEL_LABEL[fl] + (f" · {fr(o['qty'], 0)} titres, entrée {fr(o['entry'])}, stop {fr(o['stop'])} MAD" if o.get("qty") else "")
        add("verdict", "Verdict", "Décision finale", "ok", fl, stance)
    _mark_decisive(st)
    return st


def _mark_decisive(st, key=None):
    """L'argument décisif : l'étape où le fil atteint son niveau final (dernier changement), ou la première panne."""
    for s in st:
        s["decisive"] = False
    if key:
        next(s for s in st if s["key"] == key)["decisive"] = True
        return
    panne = next((s for s in st if s["status"] == "panne"), None)
    if panne:
        panne["decisive"] = True
        return
    lvl, last = None, None
    for s in st:
        if s["key"] == "verdict" or s["level"] is None:
            continue
        if s["level"] != lvl:
            lvl, last = s["level"], s
    if last:
        last["decisive"] = True


def gates(m, today=None, kill=False, mandate=None, law_mandate=None, thresholds=None):
    """Conditions minimales d'un achat, avec la distance au seuil. Calculées sur les indicateurs de l'analyse.
    Remplies, elles ne garantissent pas un achat : le comité peut encore refuser."""
    from . import data, laws, rules
    k, lk = mandate or rules.mandate(), law_mandate or laws.mandate()
    th = thresholds or data.confirm_thresholds()
    m = m or {}
    out = []

    def g(key, label, ok, value, threshold, unit, need, ratio=None):
        out.append({"key": key, "label": label, "ok": bool(ok), "value": value, "threshold": threshold, "unit": unit,
                    "need": "" if ok else need, "ratio": None if ratio is None else max(0.0, min(1.5, ratio))})

    adv = m.get("avg_value_mad_20d")
    if adv is not None:
        g("liquidite", "Liquidité", adv >= k["min_adv_mad"], adv, k["min_adv_mad"], "MAD/séance",
          f"Il manque {fr(k['min_adv_mad'] - adv, 0)} MAD échangés par séance en moyenne sur 20 séances.",
          adv / k["min_adv_mad"])
    close, s20, s50 = m.get("last_close"), m.get("sma20"), m.get("sma50")
    if None not in (close, s20, s50):
        ok = close > s50 and s20 >= s50
        need = []
        if close <= s50:
            need.append(f"la clôture doit repasser au-dessus de la MM50 ({fr(s50)} MAD, soit +{fr((s50 / close - 1) * 100, 1)} %)")
        if s20 < s50:
            need.append(f"la MM20 ({fr(s20)}) doit repasser au-dessus de la MM50 ({fr(s50)})")
        g("tendance", "Tendance", ok, close, s50, "MAD", _cap(" et ".join(need)) + ".", close / s50)
    rel = m.get("rel_volume_5_20")
    if rel is not None:
        g("volume", "Volume récent", rel >= th["rel_volume"], rel, th["rel_volume"], "× la moyenne",
          f"Les 5 dernières séances doivent échanger au moins autant que la moyenne de 20 séances (aujourd'hui {fr(rel)}×).",
          rel / th["rel_volume"])
    ud = m.get("updown_value_20d")
    if ud is not None:
        ud = 99.0 if ud == float("inf") else ud
        g("accumulation", "Acheteurs contre vendeurs", ud >= th["updown"], ud, th["updown"], "×",
          f"Les montants échangés les jours de hausse doivent dépasser ceux des jours de baisse (aujourd'hui {fr(ud)}×).",
          ud / th["updown"])
    if m.get("date"):
        age = ((today or date.today()) - date.fromisoformat(m["date"])).days
        g("fraicheur", "Fraîcheur des cours", 0 <= age <= lk["max_data_age_days"], age, lk["max_data_age_days"], "jours",
          f"Les cours datent de {age} jours (maximum {fr(lk['max_data_age_days'], 0)}) : mettre à jour les cours.",
          (lk["max_data_age_days"] / age) if age > 0 else 1.0)
    g("arret", "Arrêt d'urgence", not kill, "actif" if kill else "levé", "levé", "", "Lever l'arrêt d'urgence (Pilotage).")
    return out


def statement(run, st, gs):
    """La phrase qui résume la décision, telle qu'un humain la dirait."""
    s = summary(run)
    dec = next((x for x in st if x["decisive"]), None)
    if s["state"] == "panne":
        return f"Panne : {s['cause']}. Ce n'est pas un NO-GO : aucun verdict n'a pu être rendu."
    if s["state"] == "tri":
        return f"{s['label']} : {s['cause']}"
    if s["state"] in ("achat", "reduit"):
        o = run.get("order") or {}
        return (f"{s['label']} fictif proposé" + (f" : {fr(o['qty'], 0)} titres, entrée {fr(o['entry'])}, stop {fr(o['stop'])} MAD." if o.get("qty") else ".")
                + " Vous gardez un droit de veto.")
    if s["state"] == "attente":
        why = dec["stance"] if dec else ""
        miss = [g["label"].lower() for g in gs if not g["ok"]]
        return f"Attendre. {dec['who']} : {why}" if dec else "Attendre." + (f" Conditions non remplies : {', '.join(miss)}." if miss else "")
    return "Aucune analyse enregistrée pour cette valeur."


def decision(run, valid=None, today=None, kill=False):
    """Charge utile complète de /api/decision : résumé, phrase, fil, seuils de bascule, sources, consommation."""
    if not run:
        return {"summary": summary(None), "statement": "Aucune analyse enregistrée pour cette valeur.", "path": [], "gates": [],
                "articles": [], "title": "En attente de la première analyse", "evidence": []}
    st = path(run)
    gs = gates(run.get("metrics"), today=today, kill=kill)
    s = summary(run)
    j = run.get("judge") or {}
    articles = [{"title": a.get("titre"), "source": a.get("source"), "url": a.get("url"), "date": a.get("date")}
                for a in run.get("news", []) if isinstance(a.get("url"), str) and a["url"].startswith(("https://", "http://"))]
    last = valid if valid and valid.get("generated") != run.get("generated") else None
    return {
        "symbol": run.get("symbol"), "name": run.get("name"), "summary": s, "statement": statement(run, st, gs),
        "generated": run.get("generated"), "session": (run.get("metrics") or {}).get("date"), "path": st, "gates": gs,
        "gates_met": sum(1 for g in gs if g["ok"]), "invalidation": j.get("invalidation"), "order": run.get("order"),
        "last_valid": {"final": last.get("final"), "generated": last.get("generated")} if last else None,
        "articles": articles, "usage": run.get("usage"), "liquidity": run.get("liquidity"),
        # champs historiques (compatibilité)
        "title": "Analyse indisponible" if s["state"] == "panne" else run.get("final"), "date": run.get("generated"),
        "reason": statement(run, st, gs), "submitted": bool(run.get("order")),
        "evidence": [{"name": x["who"], "status": x["status"], "text": x["says"]} for x in st],
    }


def blocked_by(text):
    """« règle:… | loi:why=fail » (rejeux) en phrases lisibles."""
    from .laws import LAWS
    names = {k: n for k, n, _ in LAWS}
    out = []
    for part in filter(None, (p.strip() for p in str(text or "").split("|"))):
        kind, _, rest = part.partition(":")
        if kind == "loi":
            key, _, status = rest.partition("=")
            out.append(f"Loi « {names.get(key, key)} » : {'bloque' if status == 'fail' else 'réduit'}")
        else:
            out.append(("Règle : " if kind == "règle" else "") + (rest or part))
    return out
