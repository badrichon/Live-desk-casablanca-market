"""Neon passe en premier : le cerveau. À partir des indicateurs BVC calculés en Python et des actualités marocaines,
il écrit la thèse et le plan de test que Hydrogen backteste et que le comité Argon débat.
TradingAgents (outil US) n'est plus utilisé : la question part directement à Gemini.
Si Neon échoue, un plan par défaut permet à l'analyse de continuer.
"""
import json

from . import bvc
from .llm import parse_json
from .roles import model_for

PLAN_SCHEMA = {"type": "OBJECT", "properties": {
    "direction": {"type": "STRING", "enum": ["long", "neutral"]},
    "horizon": {"type": "STRING"},
    "thesis": {"type": "STRING"},
    "edge": {"type": "STRING"},
    "other_side": {"type": "STRING"},
    "strategies": {"type": "ARRAY", "items": {"type": "OBJECT", "properties": {
        "name": {"type": "STRING"},
        "type": {"type": "STRING", "enum": ["buy_and_hold", "sma_cross", "breakout", "rsi_reversion"]},
        "params": {"type": "OBJECT", "properties": {"fast": {"type": "NUMBER"}, "slow": {"type": "NUMBER"}, "n": {"type": "NUMBER"},
                                                    "low": {"type": "NUMBER"}, "high": {"type": "NUMBER"}}},
        "rules": {"type": "STRING"}}}},
    "key_risks": {"type": "ARRAY", "items": {"type": "STRING"}},
    "invalidation": {"type": "STRING"}},
    "required": ["direction", "thesis", "strategies", "invalidation"]}

DEFAULT_PLAN = {"direction": "neutral", "horizon": "2 à 6 semaines", "source": "par défaut (Neon indisponible)",
                "thesis": "Pas de thèse de Neon : on teste un simple suivi de tendance contre l'achat-conservation.",
                "strategies": [{"name": "buy_and_hold", "type": "buy_and_hold", "params": {}, "rules": "acheter au début, conserver"},
                               {"name": "sma_20_50", "type": "sma_cross", "params": {"fast": 20, "slow": 50},
                                "rules": "investi quand MM20 > MM50, liquide sinon"}],
                "key_risks": [], "invalidation": "n/d"}

SYSTEM = "Tu es l'analyste principal d'un desk de recherche actions spécialisé sur la Bourse de Casablanca. Tu réponds en français."

ASK = """Valeur : {name} ({sym}), cotée à la Bourse de Casablanca.
{context}

INDICATEURS CALCULÉS EN PYTHON (source : {source})
{snapshot}

ACTUALITÉS RÉCENTES (presse marocaine francophone)
{news}

Rédige la thèse de travail du desk pour les 2 à 6 prochaines semaines et un PLAN DE TEST qu'un backtesteur exécutera
sur données journalières. Dis d'abord POURQUOI trader et quel est l'avantage (edge), en cinq phrases au plus, et qui
serait en face (qui vend quand nous achetons, et pourquoi). Seules les positions acheteuses sont possibles : si aucune
opportunité d'achat ne se justifie, direction = "neutral".
Choisis 2 ou 3 stratégies mécaniques UNIQUEMENT parmi ce catalogue (champ type) avec leurs paramètres :
- buy_and_hold (aucun paramètre)
- sma_cross (fast, slow) : investi quand MM(fast) > MM(slow)
- breakout (n) : achat sur cassure du plus haut de n séances, sortie sous le plus bas de n/2 séances
- rsi_reversion (n, low, high) : achat si RSI(n) < low, sortie si RSI(n) > high
Tiens compte des frais (0,65 % par ordre, donc évite les stratégies qui tradent trop souvent) et de la liquidité.
Règle du desk : ne parie jamais uniquement sur la qualité d'une information fondamentale si le volume et la tendance
(ligne « Confirmation par le marché ») montrent que les autres investisseurs ne l'ont pas encore intégrée. Dans ce cas,
direction = "neutral" et dis quel signal de marché (cassure, hausse des volumes) déclencherait l'achat.
Nomme les principaux risques et ce qui invaliderait la thèse. N'utilise que les chiffres ci-dessus ; n'invente aucun cours.
Réponds en JSON avec les clés : direction (long|neutral), horizon, thesis, edge, other_side,
strategies (liste de {{name, type, params, rules}}), key_risks (liste), invalidation. Textes en français."""


def think(llm, sym, snapshot, dry_run=False, news="(aucune)", source="cours BVC"):
    """Renvoie (plan, étape pour le rapport)."""
    model = model_for("strategist")
    c = bvc.company(sym)
    q = ASK.format(sym=sym, name=c["name"], context=bvc.MARKET_CONTEXT, snapshot=snapshot, news=news[:6000], source=source)
    stage = {"stage": "Neon (thèse)", "model": model, "command": "", "stderr": ""}
    try:
        text = llm.ask("brain", model, SYSTEM, q, schema=PLAN_SCHEMA)
        plan = parse_json(text)
        if "strategies" in plan and not plan.get("dry_run"):
            if plan.get("direction") not in ("long", "neutral"):
                plan["direction"] = "neutral"
            plan["source"] = "Gemini (" + model + ")"
            return plan, {**stage, "status": "ok", "output": json.dumps(plan, indent=1, ensure_ascii=False)}
        if plan.get("dry_run"):
            return dict(DEFAULT_PLAN), {**stage, "status": "dry-run", "output": ""}
        raise ValueError("pas de plan dans la réponse")
    except Exception as e:
        return dict(DEFAULT_PLAN), {**stage, "status": "échec : plan par défaut utilisé", "output": "", "stderr": str(e)[:600]}


def plan_text(plan):
    lines = [f"Direction : {plan.get('direction')} · horizon {plan.get('horizon', 'n/d')} · source : {plan.get('source', 'n/d')}",
             f"Thèse : {plan.get('thesis', '')}"]
    if plan.get("edge"):
        lines.append(f"Avantage : {plan['edge']}")
    if plan.get("other_side"):
        lines.append(f"En face : {plan['other_side']}")
    lines.append("Stratégies à backtester :")
    for s in plan.get("strategies", [])[:3]:
        p = s.get("params") or {}
        ps = ", ".join(f"{k}={v:g}" if isinstance(v, (int, float)) else f"{k}={v}" for k, v in p.items())
        lines.append(f"- {s.get('name', '?')} [{s.get('type', '?')}{'(' + ps + ')' if ps else ''}] : {s.get('rules', '')}")
    if plan.get("key_risks"):
        lines.append("Risques clés : " + " ; ".join(plan["key_risks"][:5]))
    lines.append(f"Invalidation : {plan.get('invalidation', 'n/d')}")
    return "\n".join(lines)
