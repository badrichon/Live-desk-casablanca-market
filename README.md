# Atlas Desk

**Un desk de recherche boursière autonome pour le marché actions de Casablanca : quatre agents IA raisonnent, des
règles strictes protègent, un humain supervise. En dirhams (MAD), en français, en simulation uniquement.**

> Recherche et simulation uniquement. Atlas Desk n'envoie jamais d'ordre réel et n'a aucune connexion à un courtier.
> Ce n'est pas un conseil en investissement.

## Pourquoi

Une question simple : **une équipe d'agents IA, encadrée par des règles de risque qu'elle ne peut pas contourner, prend-elle
de meilleures décisions qu'une règle mécanique simple, ou que l'indice MASI ?** Atlas Desk sert à le mesurer honnêtement,
sans engager d'argent, avec des décisions écrites, chiffrées et traçables.

## Décision, consommation et défi historique

Dans la Salle des marchés, sélectionnez une valeur pour ouvrir sa décision, la date des cours, la règle déterminante et les preuves des agents.
Une analyse indisponible conserve le dernier verdict valide lorsqu’il existe. La consultation et le défi historique se déroulent localement.
Dans le défi, le vote et la probabilité de hausse précèdent la révélation du rendement à vingt séances. Le navigateur conserve la progression.

Le suivi automatique trie les dossiers avant Gemini. Un blocage ou une veille consomment zéro appel. Une lecture d’actualité utilise au maximum une tentative.
Un dossier confirmé passe devant les quatre agents. Les tentatives supplémentaires en cas d’erreur entrent dans le plafond. La demande manuelle permet une analyse approfondie.
Les coûts sans tarif connu et les compteurs absents restent indiqués comme inconnus.

- `atlasdesk MUT --fast` applique le tri à la demande.
- `python tools/shadow.py` applique le filtre aux décisions historiques enregistrées et projette le nombre d’appels conservés.
- `python tools/replay.py --engine adaptatif --dry-run` vérifie le parcours historique. Les résultats du moteur adaptatif restent dans des journaux séparés.
- `python tools/daily.py --compare --max-calls 30` collecte aussi des verdicts témoins dans le budget indiqué. Seules les décisions principales alimentent le portefeuille fictif.

La page **Preuve** présente les comparaisons sur les couples date/valeur communs. Les portefeuilles historiques utilisent les frais, le spread et les limites du simulateur.
Les anciennes archives dépourvues de tailles de position, de débats ou de compteurs affichent les données disponibles.

## Philosophie

1. **L'IA propose, les règles disposent** : le code peut seulement durcir une décision, jamais l'assouplir.
2. **Aucun chiffre inventé** : cours, indicateurs, volatilité et backtests sont calculés en Python ; les agents citent leurs sources.
3. **Prudence** : achats uniquement, 1 à 2 % du capital risqués par position, frais réels (0,65 % par ordre), filtre de liquidité.
4. **Confirmation par le marché** : jamais d'achat sur une seule bonne nouvelle si la tendance et les volumes ne montrent
   pas que les autres investisseurs l'intègrent.
5. **L'humain garde la main** : veto sur chaque achat, arrêt d'urgence, notes transmises aux agents.
6. **Se mesurer sans complaisance** : chaque décision est notée et comparée à une règle simple et au MASI.

## Fonctionnement

1. **Données** : cours officiels (export de la place de Casablanca, ajustés des dividendes et des divisions de nominal),
   indice MASI, presse financière marocaine en français, communiqués financiers officiels (chiffres clés extraits).
2. **Déclenchement** : une nouvelle actualité, l'analyse du soir (16h30), ou un clic.
3. **Les quatre agents** : **Neon** (thèse) → **Hydrogen** (backtest) → **Argon** (débat haussier / baissier / risque) →
   **Carbon** (verdict : GO, GO SMALLER ou NO-GO, avec entrée, stop et objectifs).
4. **Règles et lois en Python** : liquidité, frais, confirmation, espérance après frais, taille (quart de Kelly), gap, etc.
5. **Veto humain** : 120 s pour annuler.
6. **Exécution simulée** : ordre à cours limité réaliste (exécution partielle selon les volumes, écart achat/vente,
   expiration) dans un portefeuille fictif de 100 000 MAD.
7. **Mesure** : score des décisions, rejeu historique, comparaison avec les règles seules et le MASI.

## Interface (Atlas Desk Live)

```
.venv\Scripts\python.exe live_server.py        puis http://localhost:8600
```

- **Salle des marchés** : les agents en organisme vivant, leur raisonnement en direct, graphique, portefeuille, ordres
  en attente avec droit de veto.
- **Salle de réflexion** : plein écran animé pendant que les agents pensent ; « Revoir la dernière réflexion ».
- **Actualités Maroc** : mur en direct, annotations ★ important / ✕ bruit / notes lues par les agents.
- **Radar** : toute la cote passée au crible sans IA.
- **Preuve** : agents contre règles seules contre MASI, statistiques de blocage, calibration.
- **Contrôle** : pilote automatique, arrêt d'urgence, budget d'appels, cours automatiques, notifications.

Le serveur n'écoute que sur la machine locale et refuse les requêtes venues d'un autre site.

## Installation

```
powershell -ExecutionPolicy Bypass -File .\install.ps1            # Windows (-Prices pour les cours automatiques)
sh install.sh                                                     # macOS / Linux
```

Puis :
1. Mettez votre clé d'API Gemini dans `.env` (modèle : `.env.example`). Les agents utilisent `gemini-flash-latest`
   par défaut pour limiter le coût.
2. Téléchargez l'historique des valeurs dans `data/bvc/` (voir `data/bvc/LISEZMOI.md`), ou `atlasdesk prices`.
3. Vérifiez : `atlasdesk doctor` (ou `.venv\Scripts\python.exe -m atlasdesk doctor`).

## Commandes

Sous Windows, si une stratégie de sécurité (Smart App Control) bloque `atlasdesk.exe`, utilisez
`.venv\Scripts\python.exe -m atlasdesk` à la place de `atlasdesk` : c'est la même commande.

```
atlasdesk MUT                 analyse complète d'une valeur
atlasdesk --dry-run MUT       données réelles, aucun appel d'IA
atlasdesk watchlist           cours et liquidité de la watchlist
atlasdesk radar               toute la cote au crible, sans IA
atlasdesk prices              mise à jour des cours (usage personnel)
atlasdesk rss                 reconstruit les flux d'actualités
atlasdesk paper               met à jour le portefeuille fictif
atlasdesk score               score des décisions passées
```

Outils : `tools\replay.py` (rejeu historique, `--engine baseline` pour les règles seules), `tools\compare.py` (la preuve),
`tools\daily.py` + `tools\schedule_daily.ps1` (suivi du soir), `tools\schedule_live.ps1` (démarrage automatique),
`tools\eval_volatility.py` (TimesFM contre EWMA). Tous les réglages : `.env.example`.

## Données et usage

- Les cours proviennent de l'export public de la place de Casablanca : leurs conditions autorisent la reproduction
  « pour un usage personnel et privé » et interdisent l'usage commercial. Ce dépôt ne contient aucune donnée de cours.
- Les actualités sont lues via des flux publics ; seuls les titres et liens sont utilisés.
- Aucune donnée personnelle n'est suivie par git (`.env`, portefeuille, journaux, annotations restent locaux).

## Ce projet a été possible grâce à

- **[Gemini-TradingAgents](https://github.com/51bodila/Gemini-TradingAgents)** (licence MIT), le projet d'origine dont
  Atlas Desk est un dérivé profondément remanié : l'idée des quatre agents (Neon, Hydrogen, Argon, Carbon), les règles
  de risque dures et les lois de trading. Sa licence et sa mention de copyright sont conservées dans `LICENSE`.
- **Google** : l'API Gemini (les modèles des agents), [google-adk](https://github.com/google/adk-python) (Apache-2.0, première intégration du juge Carbon) et [TimesFM](https://github.com/google-research/timesfm) (Apache-2.0, prévision de volatilité).
- Les projets dont s'inspirait le projet d'origine : [TradingAgents](https://github.com/TauricResearch/TradingAgents)
  (Tauric Research, Apache-2.0), [Vibe-Trading](https://github.com/HKUDS/Vibe-Trading) (HKUDS, MIT) et
  [ai-hedge-fund](https://github.com/virattt/ai-hedge-fund) (virattt, MIT).
- Les idées de discipline de trading paraphrasées de *The Laws of Trading* (Agustin Lebron, Wiley, 2019) et du matériel
  public de Jane Street ; idées (sans code) de voyager67/JaneStreet-Agentic-Skills, EnriqueKhai/JaneStreetETC22,
  RasmusCodes/figgie-bot et des solutions Kaggle Jane Street (walk-forward purgé avec embargo).
- Les bibliothèques libres : FastAPI, Uvicorn, Plotly, pandas, feedparser, pypdf, Playwright, PyTorch, truststore.
- Les données publiques de la place de Casablanca et la presse financière marocaine (Médias24, L'Économiste,
  Boursenews, LeBoursier).

Atlas Desk est un projet indépendant. Il n'est affilié ni à Google, ni à la Bourse de Casablanca, ni aux auteurs des
projets cités, et n'est approuvé par aucun d'eux.
