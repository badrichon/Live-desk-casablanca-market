"""Carbon : le juge final, construit avec l'Agent Development Kit de Google (google/adk-python, Apache-2.0).

Il lit les sorties de Neon, Hydrogen et Argon, les indicateurs calculés en Python et les règles dures, et propose une
seule position cible (achat uniquement à la BVC) ou aucun trade. Les règles Python (rules.py, laws.py) passent ensuite
et ne peuvent que durcir sa décision, dont le filtre de liquidité.
Si google-adk n'est pas installé, le même prompt passe par atlasdesk.llm (HTTPS simple).
"""
import asyncio
import json

from . import bvc
from .llm import parse_json
from .roles import model_for

SCHEMA = {"type": "OBJECT", "properties": {
    "verdict": {"type": "STRING", "enum": ["GO", "NO-GO", "GO SMALLER"]},
    "decision": {"type": "STRING", "enum": ["long", "no trade"]},
    "entry": {"type": "NUMBER", "nullable": True}, "stop": {"type": "NUMBER", "nullable": True}, "target": {"type": "NUMBER", "nullable": True},
    "reasons": {"type": "ARRAY", "items": {"type": "STRING"}}, "conflicts": {"type": "ARRAY", "items": {"type": "STRING"}},
    "fixes": {"type": "ARRAY", "items": {"type": "STRING"}},
    "p_win": {"type": "NUMBER", "nullable": True}, "thesis": {"type": "STRING"}, "edge": {"type": "STRING"},
    "other_side": {"type": "STRING"}, "invalidation": {"type": "STRING"},
    "thesis_basis": {"type": "STRING", "enum": ["fondamental", "technique", "mixte"]},
    "paid_risks": {"type": "ARRAY", "items": {"type": "STRING"}}, "unpaid_risks": {"type": "ARRAY", "items": {"type": "STRING"}},
    "confidence": {"type": "STRING", "enum": ["low", "medium", "high"]},
    "oos_end": {"type": "STRING", "nullable": True}, "backtest_recent_return": {"type": "NUMBER", "nullable": True},
    "backtest_older_return": {"type": "NUMBER", "nullable": True}, "embargo_bars": {"type": "NUMBER", "nullable": True},
    "max_lookback_bars": {"type": "NUMBER", "nullable": True}, "horizon_bars": {"type": "NUMBER", "nullable": True}},
    "required": ["verdict", "decision", "reasons", "p_win", "thesis", "edge", "other_side", "invalidation", "unpaid_risks",
                 "thesis_basis"]}

INSTRUCTION = """Tu es le gestionnaire des risques et le juge final d'un desk de recherche actions sur la Bourse de
Casablanca (BVC). Tout est en dirhams (MAD). Trois agents ont étudié la même valeur : Neon (thèse et plan de test),
Hydrogen (backtest local sur les cours BVC et actualités marocaines) et Argon (comité haussier / baissier / risque).
Tu reçois aussi des indicateurs calculés en Python (dont la volatilité prévue et le risque autorisé) et les règles dures.
Décide UNE position cible ou aucun trade. Règles :
- Marché BVC : seules les positions acheteuses sont possibles (decision = "long" ou "no trade"). Frais d'environ
  0,65 % TTC par ordre, soit environ 1,3 % aller-retour : un objectif trop proche est mangé par les frais.
- Filtre de liquidité : si le montant moyen échangé sur 20 séances est inférieur au minimum des règles dures
  (min_adv_mad), ou s'il y a trop de séances sans échange, la réponse est NO-GO / no trade, sans exception.
- Confirmation par le marché (règle impérative) : ne parie JAMAIS uniquement sur la qualité d'une information
  fondamentale (résultats, chiffre d'affaires, dividende, annonce) si le volume et la tendance montrent que les autres
  investisseurs ne l'ont pas encore intégrée. Lis la ligne « Confirmation par le marché » des indicateurs : si elle dit
  « NE CONFIRME PAS » et que la thèse repose sur du fondamental, la réponse est NO-GO / no trade. Indique dans
  `thesis_basis` si la thèse est « fondamental », « technique » ou « mixte » (Python revérifie).
- N'utilise que les nombres présents dans les entrées. N'invente jamais un cours ni un résultat.
- Si les agents se contredisent, dis où dans `conflicts` et retiens la lecture la plus prudente.
- Un backtest qui échoue en walk-forward (fenêtres négatives, moitié récente nettement moins bonne) est un motif de NO-GO.
- Ne sois pas prudent par défaut (mesuré sur le rejeu : le juge refusait même quand toutes les conditions étaient
  réunies, et ces valeurs ont ensuite monté). Quand le marché CONFIRME, que la liquidité suffit et que la valeur bat le
  MASI, un backtest statistiquement faible (peu de trades) n'est PAS à lui seul un motif de NO-GO : propose alors
  GO SMALLER, stop au-delà de 1,5 ATR et objectif (target) à au moins 3 ATR de l'entrée, pour que le gain espéré couvre
  les 1,3 % de frais aller-retour. Garde NO-GO pour un risque précis et nommé (résultats imminents, chute non expliquée,
  marché qui ne confirme pas, liquidité insuffisante).
- Le stop doit être au-delà du bruit normal (compare avec l'ATR14) et le rapport gain/risque doit atteindre le minimum.
- Le risque par trade est fixé par Python entre 1 % et 2 % du capital selon la volatilité prévue : tu ne le changes pas.
- Les règles dures sont impératives : tu peux être plus strict, jamais plus souple.
Lois de trading (revérifiées en Python après toi ; un champ manquant vaut NO-GO) :
- `thesis` en une ou deux phrases et `invalidation`, le cours ou l'événement qui prouve que l'on a tort.
- `edge` en cinq phrases au plus. Un backtest ou un modèle n'est pas un avantage : dis pourquoi le marché se trompe.
- `other_side` : qui nous vend et pourquoi. Si la réponse est « quelqu'un de mieux informé », pas de trade.
- `p_win` : probabilité calibrée (0-1) d'atteindre l'objectif 1 avant le stop. La plupart des vrais avantages sont
  entre 0,40 et 0,60. Python retire une marge d'humilité et exige une espérance positive après frais.
- `paid_risks` : les risques rémunérés ; `unpaid_risks` : le reste (publication de résultats, assemblée, détachement
  de dividende, risque de gap, seuils de variation, faible liquidité). Chaque risque non rémunéré divise la taille par deux.
- Discipline des données : moins de 30 trades, pas de frais, pas de période hors échantillon : ce n'est pas une preuve.
  Dis-le dans `reasons`.
- Recopie depuis le backtest, ou null s'il n'y figure pas (jamais d'invention) : `oos_end` (AAAA-MM-JJ),
  `backtest_recent_return` et `backtest_older_return` (moitié récente / ancienne, en décimales), `embargo_bars`,
  `max_lookback_bars`, `horizon_bars`.
- Les limites sont gelées : tu ne proposes ni de changer les limites de risque ni de désactiver l'arrêt d'urgence.
Réponds en JSON (noms de champs en anglais, textes en français) : verdict, decision, entry, stop, target, p_win, thesis,
thesis_basis, edge, other_side, invalidation, paid_risks, unpaid_risks, confidence, oos_end, backtest_recent_return,
backtest_older_return, embargo_bars, max_lookback_bars, horizon_bars, reasons (3 à 6, chacune citant un nombre et
l'agent source), conflicts, fixes. Prix en MAD."""


def _prompt(sym, metrics_txt, stages, mandate):
    c = bvc.company(sym)
    parts = [f"VALEUR {c['name']} ({sym}), Bourse de Casablanca", f"CONTEXTE DE MARCHÉ\n{bvc.MARKET_CONTEXT}",
             f"INDICATEURS (Python)\n{metrics_txt}", f"RÈGLES DURES\n{json.dumps(mandate, indent=1, ensure_ascii=False)}"]
    for s in stages:
        body = s["output"] or f"(pas de sortie : {s['status']} ; {s.get('stderr', '')[:300]})"
        parts.append(f"=== {s['stage']} ({s.get('model', '')}) statut={s['status']} ===\n{body}")
    return "\n\n".join(parts)


async def _adk(model, prompt):
    import os
    # AI Studio key, not Vertex AI
    os.environ.setdefault("GOOGLE_GENAI_USE_VERTEXAI", "FALSE")
    if not os.environ.get("GOOGLE_API_KEY") and os.environ.get("GEMINI_API_KEY"):
        os.environ["GOOGLE_API_KEY"] = os.environ["GEMINI_API_KEY"]
    from google.adk.agents import LlmAgent
    from google.adk.runners import InMemoryRunner
    from google.genai import types

    agent = LlmAgent(name="carbon_judge", model=model, instruction=INSTRUCTION, output_schema=SCHEMA)
    runner = InMemoryRunner(agent=agent, app_name="atlasdesk")
    session = await runner.session_service.create_session(app_name="atlasdesk", user_id="desk")
    text = ""
    async for ev in runner.run_async(user_id="desk", session_id=session.id,
                                     new_message=types.Content(role="user", parts=[types.Part(text=prompt)])):
        if ev.is_final_response() and ev.content and ev.content.parts:
            text = "".join(p.text or "" for p in ev.content.parts)
    return text


def judge(llm, sym, metrics_txt, stages, mandate, dry_run=False):
    """Returns (verdict dict, engine name)."""
    model = model_for("judge")
    prompt = _prompt(sym, metrics_txt, stages, mandate)
    if dry_run:
        return parse_json(llm.ask("judge", model, INSTRUCTION, prompt, schema=SCHEMA)), "dry-run"
    try:
        import google.adk  # noqa: F401
    except ImportError:
        return parse_json(llm.ask("judge", model, INSTRUCTION, prompt, schema=SCHEMA)), "atlasdesk.llm (google-adk not installed)"
    text = asyncio.run(_adk(model, prompt))
    llm.usage.add("judge (ADK; tokens in ADK logs)", model, 0, 0, 0.0)
    return parse_json(text), "google-adk LlmAgent"
