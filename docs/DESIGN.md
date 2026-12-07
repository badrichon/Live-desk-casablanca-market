# Atlas Desk · refonte « carte vivante »

## Parti pris

Une carte de relief de l'Atlas, la nuit. Le fond est fait de courbes de niveau (bleu Majorelle, safran) qui restent
immobiles tant que personne ne travaille et ondulent doucement quand le comité délibère. Chaque agent a sa couleur :
Neon rose, Hydrogen cyan, Argon ambre, Carbon ivoire. Le vert menthe signifie achat, la terre cuite attente. Une
**panne** n'emprunte jamais la couleur d'un verdict : elle est hachurée, grise et porte un ⚠. Ce n'est pas un NO-GO.

## L'interaction signature : le fil de l'idée

Une idée est un fil qui traverse Données → Neon → Hydrogen → Argon → Carbon → Règles → Lois → Verdict. Sa hauteur est
la conviction d'achat (Achat, Achat réduit, Attente). Les règles et les lois ne peuvent que le faire descendre. Une
panne le **rompt** : il retombe à plat. L'étape où le fil atteint son niveau final porte un nœud safran,
« argument décisif ». Un clic (ou les flèches du clavier) ouvre ce que l'agent a dit et sa preuve : désaccords tranchés,
corrections, lois en cause, message d'erreur. « Rejouer la délibération » refait le trajet à partir de l'archive, sans
appel Gemini. Pendant une analyse réelle, le fil se construit en direct à partir des événements du moteur.

Sous le fil, « Ce qui ferait basculer » mesure chaque condition minimale d'achat et sa distance au seuil : liquidité,
tendance, volume, acheteurs contre vendeurs, fraîcheur des cours, arrêt d'urgence.

## Les trois situations du cahier des charges

| Situation | Où | Ce qu'on voit |
| --- | --- | --- |
| Coup d'œil de 30 s | Aujourd'hui | Ce qui mérite l'attention, l'âge des cours, le portefeuille fictif et ce qui s'y est réellement passé |
| Un NO-GO | Dossier | La phrase-raison, le nœud décisif et sa preuve, les conditions à remplir pour basculer. Une panne est nommée avec sa cause |
| 5 min d'apprentissage | Défi | Un cas historique coupé à la clôture : tu choisis, tu annonces ta confiance, puis tu découvres le comité, le marché et ton score |

Contraintes respectées :

- La navigation, les animations, les preuves, le rejeu et le défi ne font **aucun appel Gemini**. Seul « Réveiller les
  agents » en déclenche, après une confirmation qui annonce le coût.
- Les règles de risque et le moteur sont inchangés : l'interface lit les archives `reports/*.run.json`
  (`atlasdesk/explain.py`).
- `prefers-reduced-motion` est respecté : relief figé, fil sans animation. Le clavier permet de tout parcourir.
- Le fil passe à la verticale sous 620 px de large.

## Captures (données de démonstration, simulation)

| Bureau | Mobile |
| --- | --- |
| ![Aujourd'hui](captures/bureau-aujourdhui.jpg) | ![Aujourd'hui](captures/mobile-aujourdhui.jpg) |
| ![Dossier SID, NO-GO par une loi](captures/bureau-dossier-SID.jpg) | ![Dossier SID](captures/mobile-dossier-SID.jpg) |
| ![Dossier MUT, panne](captures/bureau-dossier-MUT.jpg) | ![Dossier MUT, panne](captures/mobile-dossier-MUT.jpg) |
| ![Défi avant le vote](captures/bureau-defi.jpg) | ![Défi](captures/mobile-defi.jpg) |
| ![Défi révélé](captures/bureau-defi-revele.jpg) | ![Défi révélé](captures/mobile-defi-revele.jpg) |

Les captures mobiles sont faites avec « réduire les animations » activé.
