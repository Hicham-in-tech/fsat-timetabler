# 10 — Guide d'utilisation (Super administrateur)

## 1. Premier démarrage
1. Connectez-vous avec le compte créé à l'installation.
2. **Paramètres → Établissement** : nom, logo, lignes d'en-tête des PDF (arabe, tifinagh, français).
3. **Paramètres → Années** : créez `2026-2027` et ses semestres (impair : S1/S3/S5 ; pair : S2/S4/S6), avec les dates et les vacances.
4. **Paramètres → Grilles** : vérifiez la grille *Licence* (08:00, 10:00, 12:00, 14:00, 16:00 ; 1h45) et la grille *Master 8h30* (08:30, 10:30, 14:30, 16:30).

## 2. Préparer les données
1. **Import → Télécharger le modèle** (`FSAT_import_modele_vierge.xlsx`), ou partez du fichier pré-rempli `FSAT_import_donnees_reelles_2026_2027.xlsx`.
2. Complétez les feuilles. Ordre conseillé : Salles → Enseignants → Filières → Promotions → Groupes → Liens_Parcours → Modules → Besoins_Seances.
3. Les points importants :
   - **Séance mutualisée** (ex. Anglais pour GI5, BBE5, CACQ5, SIE5, EEIA5) : une ligne par promotion dans `Besoins_Seances`, avec la **même** `cle_mutualisation` (ex. `ANGLAIS_S5`). L'application en fait une seule séance.
   - **TD en demi-promotion** : audience `G1+G2` sur une ligne et `G3+G4` sur une autre, avec le même enseignant. La contrainte S04 les regroupera le même jour, de préférence l'un après l'autre.
   - **TP de 4 h** : `duree_creneaux = 2`. **TP en rotation** : `rotation = OUI`, `groupes_rotation = G1;G2;G3;G4`.
   - **Ancienneté et priorité** : remplissez `anciennete_annees` ; la priorité est calculée (ou forcez `priorite = 5`). Indiquez les jours souhaités dans `Preferences` (`JOUR_PREFERE`).
   - **Indisponibilités** : ce sont des contraintes dures. Ne les utilisez que pour une vraie impossibilité.
4. **Import → Déposer le fichier**. Corrigez les erreurs rouges (feuille, ligne et colonne sont indiquées), relisez les avertissements orange, contrôlez l'aperçu, puis **Valider**.
5. **Import → Tableau du pôle** : déposez le fichier de réservations du pôle. Les créneaux des autres facultés deviennent des indisponibilités de salles.

## 3. Régler les contraintes
**Contraintes** : profil « Standard » par défaut.
- Créneau 12h–14h : souple (exceptionnel).
- Samedi après-midi : fortement pénalisé ; passez en « Interdit » si vous préférez.
- **S1↔S3 / S3↔S5** (H13) : souple par défaut. Avant de la passer en *dur*, lisez l'avertissement affiché : avec tous les modules concernés, c'est souvent impossible. Utilisez plutôt la portée « modules avec redoublants » et cochez `redoublants = OUI` sur les modules concernés.
- Dupliquez un profil pour tester des variantes sans perdre le réglage de référence.

## 4. Générer
**Génération** : choisissez le semestre, le profil et le temps (90 s suffisent en général), puis **Lancer**. La courbe montre le score qui baisse. Vous pouvez arrêter à tout moment : la meilleure solution est conservée.
- Si l'application annonce « Impossible », lisez le **diagnostic** : il indique quelles contraintes se contredisent et propose des actions.

## 5. Ajuster à la main (Simulateur)
1. Ouvrez la version → **Simulateur**.
2. Choisissez une vue (promotion, enseignant, salle, ou multi-promotions pour voir GI1 | GI3 | GI5 côte à côte).
3. Saisissez une séance : les cases se colorent (🟩 libre, 🟨 possible mais moins bon, 🟥 conflit, ⬛ impossible). Survolez une case rouge pour connaître la raison.
4. Déposez la séance. En cas de conflit : *Annuler*, *Réparer automatiquement* (l'application déplace un minimum d'autres séances et vous montre lesquelles) ou *Forcer*.
5. Changez de salle dans l'inspecteur : les salles libres sont classées.
6. 🔒 Verrouillez les séances qui ne doivent plus bouger avant une nouvelle génération.
7. **Enregistrer comme brouillon**.

## 6. Publier et partager
**Versions → Publier** : refusé s'il reste un conflit dur. La version publiée devient la référence, en lecture seule.
**Exports** : choisissez PDF ou Excel, puis le périmètre (toutes les promotions, une promotion, enseignants, salles, tableau du pôle, calendrier). Téléchargez un fichier unique ou un ZIP. Les brouillons portent le filigrane « BROUILLON ».

## 7. Bonnes pratiques
- Une version par grande étape (« v1 générée », « v2 après réunion des chefs de département »).
- Exportez le **tableau du pôle** après publication et transmettez-le à l'administration du pôle, pour que les autres facultés voient vos salles occupées.
- Sauvegarde : **Paramètres → Sauvegarde** avant chaque import en mode *remplacement*.
