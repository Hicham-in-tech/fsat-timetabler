# 06 — Import et export

## 1. Modèle d'import Excel (`FSAT_import_modele_vierge.xlsx`)

Un seul classeur, **une feuille par entité**. Ligne 1 : en-têtes techniques (ne pas modifier). Ligne 2 : description en français, ignorée à la lecture. Données à partir de la ligne 3. Les colonnes marquées `*` sont obligatoires. Les listes déroulantes (validation de données Excel) sont générées dans le modèle.

| Feuille | Colonnes | Règles de validation |
|---|---|---|
| `LISEZ-MOI` | Mode d'emploi | — |
| `Parametres` | cle*, valeur* | `annee` (2026-2027), `semestre_parite` (IMPAIR/PAIR), `date_debut`, `date_fin` |
| `Grilles` | code_grille*, index*, debut* (HH:MM), fin*, demi_journee* (AM/PM), est_midi (OUI/NON) | Pas de chevauchement dans une grille |
| `Departements` | code*, nom* | |
| `Filieres` | code*, nom*, niveau* (LICENCE/MASTER), departement*, couleur | `departement` existe |
| `Promotions` | code*, nom*, filiere (vide si tronc commun), semestre* (1..6), effectif (recommandé : défaut 60 + avertissement), grille*, tronc_commun (OUI/NON), filieres_alimentees (codes séparés par `;`), max_creneaux_jour | `grille` existe ; effectif > 0 s'il est renseigné |
| `Groupes` | promotion*, code*, effectif* | Σ effectifs ≈ effectif de la promotion (±10 %, sinon avertissement) |
| `Liens_Parcours` | de_promotion*, vers_promotion*, type (DETTE) | Pas de cycle |
| `Enseignants` | code*, titre, nom*, prenom, email, departement, anciennete_annees, priorite (1..5), max_creneaux_jour, max_creneaux_semaine, vacataire (OUI/NON) | `code` unique ; email valide |
| `Indisponibilites` | enseignant*, jour* (LUN..SAM), debut*, fin*, motif | debut < fin |
| `Preferences` | enseignant*, type* (JOUR_PREFERE, JOUR_A_EVITER, CRENEAU_PREFERE, CRENEAU_A_EVITER), jour, creneau_index, strict (OUI/NON) | |
| `Salles` | code*, nom*, type*, capacite (recommandée : défaut par type + avertissement), equipements (`;`), salle_examen (OUI/NON), partagee_pole (OUI/NON), active | `type` ∈ types connus |
| `Dispo_Salles` | salle*, jour*, debut*, fin*, statut* (OUVERTE/FERMEE) | |
| `Reservations_Externes` | salle*, jour*, debut*, fin*, occupant* (ex. CHAR1) | Rempli automatiquement par l'import du tableau du pôle |
| `Modules` | promotion*, code*, intitule*, h_cm, h_td, h_tp, redoublants (OUI/NON), coordinateur | (promotion, code) unique |
| `Besoins_Seances` | promotion*, module*, type* (CM/TD/TP/CM_TD/TD_TP/CM_TD_TP), audience* (`PROMO` ou `G1+G2`), enseignants* (`;`), nb_par_semaine*, duree_creneaux* (1 ou 2), types_salle_acceptes* (`;`), equipements_requis, salle_imposee, salle_preferee, rotation (OUI/NON), groupes_rotation, cle_mutualisation, semaine_debut | Les enseignants et salles existent ; l'audience correspond aux groupes de la promotion ; deux lignes avec la même `cle_mutualisation` doivent avoir le même type, le même enseignant, la même durée et la même grille |
| `Seances_Verrouillees` | promotion*, module*, type*, audience*, jour*, debut*, salle | Optionnel : pré-placements (H12) |

### Processus d'import (service `importers/excel_template.py`)
1. **Upload** : enregistrement d'un `ImportBatch(PENDING)`.
2. **Analyse** : lecture avec openpyxl (`data_only=True`), normalisation (trim, majuscules des codes, jours FR → `MON..SAT`, heures `8H`, `08:00`, `8h00` → minutes).
3. **Validation en 3 passes** :
   - structure (feuilles et colonnes présentes) ;
   - ligne par ligne (types, obligatoires, formats) ;
   - cohérence globale (références croisées, doublons, cycles, mutualisations incohérentes, capacité suffisante).
4. **Rapport** : tableau des `ImportIssue` (feuille, ligne, colonne, gravité, message, valeur trouvée, suggestion par distance de Levenshtein, ex. « Enseignant `ENS999` introuvable. Vouliez-vous dire `ENS007` ? »).
5. **Aperçu des différences** : création, modification, suppression par entité. Mode `fusion` (upsert par code) ou `remplacement` (pour le semestre).
6. **Validation** : une seule transaction. En cas d'erreur, rien n'est écrit.
7. Les erreurs bloquantes empêchent la validation. Les avertissements sont acceptables.

> Tolérance : accepter aussi les fichiers `.csv` (une feuille par fichier, même en-tête) et les variantes d'en-tête usuelles (`Enseignant`, `Prof`, `Professeur`).

## 2. Import du tableau des réservations du pôle

Format source : le fichier `Tableau_de_bord_2026_2027 … Global` (voir `data/reference/pole_reservations_2026_2027_global.csv`).
- Deux blocs : **Matin** (lignes 1 à 8) et **Après-midi** (lignes 10 à 17).
- Ligne 1 du bloc : noms de salles sur des cellules fusionnées. Ligne 2 : sous-colonnes horaires (`8H-10H`, `10H-12H`, `12H_14H` / `14H-16H`, `16H-18H`). Lignes suivantes : `LUN`…`SAM`.
- Normalisation des salles : `S TD 2+DS` → `Salle TD 2` (salle d'examen = OUI) ; `Salle info 1 Vide` → `Salle info 1`.
- Une cellule peut contenir plusieurs occupants séparés par `/` (`MD1/LEA1`, `BBE3/TC-CH3/EEIA3`).
- **Classification** par une table de correspondance paramétrable (`pole_owner_mapping`) : un préfixe FSAT (`GI`, `BBE`, `CACQ`, `SIE`, `EEIA`, `BDIA`, `TC-PC`, `TC-CH`, `MACQ`) donne une occupation FSAT, utilisable comme solution de référence ; sinon c'est une **réservation externe** (`MD`, `LEA`, `CHAR`, `GEMD`, `TC-G`…).
- Les créneaux du pôle (8–10, 10–12…) sont des intervalles horaires réels : `8H-10H` → [480, 600).

Le script de référence fonctionne déjà : `scripts/parse_pole.py`. Il produit `salles_pole.csv` (35 salles) et `pole_occupations_long.csv` (239 occupations : 164 FSAT, 75 externes).

## 3. Import d'un emploi du temps observé (optionnel)
Le fichier `data/emplois_fsat_2026_2027/seances_observees_2026_2027.csv` (colonnes promotion, grille, jour, debut, fin, nb_creneaux, type, code_module, intitule, audience, salle, enseignant, remarque) peut être importé comme `TimetableVersion(DRAFT, source=IMPORT)`. Utilités : comparer « manuel vs solveur », servir de *warm start*, et **générer automatiquement** les feuilles `Modules` et `Besoins_Seances` (rétro-ingénierie des besoins).

## 4. Exports

L'utilisateur choisit le **format** (PDF ou Excel) et le **périmètre**.

| Export | Contenu | PDF | Excel |
|---|---|---|---|
| Emploi du temps par promotion | Format officiel FSAT : bandeau (code promotion à gauche, logo et nom de la faculté au centre, « Année universitaire 2026-2027 / SEMESTRE n » à droite), titre « EMPLOI DU TEMPS », grille jours × créneaux. Chaque cellule : `CM-M232 : Programmation Web 1` / salle / enseignant. Couleur : CM vert clair, TD gris clair, TP beige. Le créneau 12h–14h en rouge dans l'en-tête | A4 paysage, 1 page | 1 feuille par promotion, cellules fusionnées pour les séances de 2 créneaux |
| Toutes les promotions | Un document regroupé | PDF multipage avec sommaire | Classeur multi-feuilles |
| Par enseignant | Grille hebdomadaire + total d'heures CM/TD/TP | ✓ | ✓ |
| Par salle | Occupation FSAT + externe (grisée, « Réservé — CHAR1 ») | ✓ | ✓ |
| Tableau du pôle | **Même structure** que le fichier fourni (Matin/Après-midi × salles × sous-créneaux), à renvoyer à l'administration du pôle | — | ✓ |
| Calendrier semestriel de la filière | Semaines datées du semestre, jours fériés et vacances (`term.holidays`), semaine de début des TD/TP (`start_week`), périodes d'examens | ✓ | ✓ |
| Rapport de qualité | Score, violations souples, indicateurs | ✓ | ✓ |
| Lot | ZIP de tous les PDF ou Excel ci-dessus | ZIP | ZIP |

Implémentation :
- PDF : `exporters/templates/promotion.html.j2` + CSS d'impression (`@page { size: A4 landscape; margin: 10mm }`) → WeasyPrint. Les polices (Inter, Noto Sans Arabic pour l'en-tête arabe) sont embarquées.
- Excel : `exporters/excel.py` avec openpyxl : styles nommés, bordures, `merge_cells`, largeur des colonnes, en-tête d'impression, orientation paysage, ajustement à 1 page.
- Le nom des fichiers est normalisé : `EDT_GI3_S3_2026-2027_v12.pdf`.
- L'exporteur prend une `version_id`. Une version non publiée porte un filigrane « BROUILLON ».
