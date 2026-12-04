# Historiques de cours BVC

Déposez ici un fichier par valeur, nommé d'après le ticker : `MUT.csv`, `MNG.csv`, `TQM.csv`, `HPS.csv`, `AKT.csv`, `IAM.csv`
(`.xlsx` accepté aussi).

Où les trouver : sur casablanca-bourse.com, ouvrez la page de l'instrument, onglet historique, choisissez la période
(au moins 1 an, idéalement 2) et exportez.

Colonnes reconnues (français ou anglais, l'ordre n'importe pas) :

| Standard | Exemples d'en-têtes acceptés |
|---|---|
| Date | Date, Séance |
| Open | Ouverture, Open |
| High | Plus haut, High |
| Low | Plus bas, Low |
| Close | Cours de clôture, Dernier cours, Clôture, Close |
| Volume | Nombre de titres échangés, Quantité échangée, Volume |

Si seul le montant échangé en MAD est fourni (« Volume des titres échangés », « Capitaux »), le nombre de titres est
déduit en divisant par le cours. Séparateur `;` ou `,`, virgule décimale et espaces de milliers acceptés.

Sans fichier, le programme essaie Yahoo Finance (`MUT.CS`), dont la couverture de la BVC n'est pas garantie.
Mettez les fichiers à jour avant chaque analyse : au-delà de 4 jours sans séance récente, la règle « données
douteuses » bloque tout achat (GD_MAX_DATA_AGE_DAYS).
