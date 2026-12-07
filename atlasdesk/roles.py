"""Quel modèle Gemini fait quel travail. Chaque rôle se remplace dans .env, ex. GD_MODEL_JUDGE=gemini-flash-latest.

  Neon     (strategist) thèse et plan de test           -> rapide  : gemini-flash-latest
  Hydrogen (collector)  synthèse backtest + actualités  -> rapide  : gemini-flash-latest
  Argon    (analyst)    débat haussier / baissier       -> rapide  : gemini-flash-latest
  Carbon   (judge)      décision finale et risque       -> rapide  : gemini-flash-latest

gemini-2.5-pro / gemini-2.5-flash ne sont plus ouverts aux nouveaux comptes (404 constaté le 28/11/2026) : on utilise
les alias « latest », qui suivent la dernière version pro / flash. Les modèles pro n'ont pas de quota gratuit :
sans facturation Google, mettez GD_MODEL_ANALYST et GD_MODEL_JUDGE à gemini-flash-latest.
"""
import os

# Prix indicatifs du palier payant, USD par million de jetons (entrée, sortie). Les alias « latest » n'ont pas de prix
# fixe ici (coût affiché 0) : vérifiez sur ai.google.dev/pricing.
PRICES = {
    "gemini-4-hydrogen": (1.50, 7.50),
    "gemini-4-argon": (4.00, 20.00),
    "gemini-4-neon": (3.00, 15.00),
    "gemini-4-carbon": (4.00, 20.00),
    "gemini-3.8-flash": (0.75, 3.75),
}

ROLES = {
    "collector": "gemini-flash-latest",
    "analyst": "gemini-flash-latest",
    "strategist": "gemini-flash-latest",
    "judge": "gemini-flash-latest",
}

AGENT = {"strategist": "Neon", "collector": "Hydrogen", "analyst": "Argon", "judge": "Carbon"}


def model_for(role):
    return os.environ.get(f"GD_MODEL_{role.upper()}", ROLES[role])
