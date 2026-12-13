# 01 — Cahier des charges

## 1. Contexte

La FSAT (Faculté des Sciences Appliquées de Taroudant, Université Ibn Zohr) partage un **pôle universitaire** avec deux autres établissements. Les salles (amphis, salles TD, salles info, salles TP, labo) sont **communes**. Une partie de leurs créneaux est déjà réservée par les autres établissements (codes `MD`, `LEA`, `CHAR`, `GEMD`, `TC-G` dans le tableau du pôle).

La FSAT ne gère que **ses propres formations** et doit placer ses séances dans les créneaux de salles restés libres.

Formations 2026-2027 (source : annonce n° 62 du site fsat.uiz.ac.ma, publiée le 18/09/2026) :

| Type | Filière | Promotions (semestre impair) |
|---|---|---|
| Licence | GI — Génie Informatique | GI1 (S1), GI3 (S3), GI5 (S5) |
| Licence | BBE — Biosciences, Biotechnologie et Environnement | BBE1, BBE3, BBE5 |
| Licence | CACQ — Chimie Analytique et Contrôle Qualité | S1 = tronc commun TC-PC1, S3 = tronc commun TC-CH3, CACQ5 |
| Licence | SIE — Sciences et Ingénierie de l'Eau | S1 = TC-PC1, S3 = TC-CH3, SIE5 |
| Licence | EEIA — Efficacité Énergétique Industrielle et Agricole | S1 = TC-PC1, S3 = EEIA3 (« PC3 »), EEIA5 |
| Master | BDIA-TN — Big Data et Intelligence Artificielle | BDIA1, BDIA3 (+ variante « TAM » temps aménagé) |
| Master | MACQ-TN — Méthodes d'analyse et contrôle de qualité | MACQ1, MACQ3 |

Les **troncs communs** (TC-PC1 = SIE+CACQ+EEIA en S1 ; TC-CH3 = SIE+CACQ en S3) sont des promotions qui alimentent plusieurs filières. Le modèle de données doit les représenter comme des promotions à part entière, avec des **liens de parcours** vers les promotions suivantes.

## 2. Problème à résoudre

Aujourd'hui, les emplois du temps sont construits à la main dans Excel/Word. L'analyse de l'existant (`11_analyse_existant.md`) montre :
- des séances mutualisées entre filières (Anglais S5, Français S3, CMS S5…) qui ne sont modélisées nulle part ;
- un usage ponctuel du créneau 12h–14h et du samedi ;
- des règles métier implicites (S1/S3/S5, regroupement des séances d'un enseignant) qui ne sont pas vérifiées automatiquement ;
- aucune détection automatique des conflits de salle avec les autres établissements du pôle.

## 3. Vision

> Une application **fiable** : zéro conflit garanti par construction. Elle est **intelligente** : optimisation des préférences et explication des choix. Elle est **flexible** : contraintes paramétrables, données importables. Le super administrateur produit en quelques minutes un emploi du temps de qualité, le retouche à la main sans risque, puis exporte des documents prêts à partager.

## 4. Acteurs

| Acteur | Phase | Rôle |
|---|---|---|
| **Super administrateur** | v1 | Seul utilisateur. Importe les données, configure les contraintes, génère, simule, publie, exporte |
| Chef de département | v2 (prévu) | Consulte et propose des modifications pour ses filières |
| Enseignant | v2 (prévu) | Déclare ses indisponibilités et préférences, consulte son emploi du temps |
| Étudiant / public | v3 (prévu) | Consulte les emplois du temps publiés (lien public) |
| Solveur (système) | v1 | Acteur secondaire qui exécute les jobs de génération |

Le modèle d'autorisations (RBAC) est conçu dès la v1 (table `role`, `user_role`), mais seul `SUPER_ADMIN` est activé.

## 5. Exigences fonctionnelles

### EF-1 Données de référence
- EF-1.1 Importer depuis Excel : grilles horaires, départements, filières, promotions, groupes, liens de parcours, enseignants, indisponibilités, préférences, salles, disponibilités de salles, réservations externes, modules, besoins en séances.
- EF-1.2 Importer le **tableau des réservations du pôle** (format du fichier `Tableau_de_bord_2026_2027 … Global`). Les cellules des autres établissements deviennent des `ExternalReservation`. Les cellules FSAT peuvent servir de solution de référence.
- EF-1.3 Créer, modifier, supprimer chaque entité depuis l'UI (formulaires + tableaux éditables).
- EF-1.4 Gérer plusieurs années universitaires et les semestres impairs ou pairs (`S1/S3/S5` ou `S2/S4/S6`).

### EF-2 Configuration des contraintes
- EF-2.1 Lister toutes les contraintes du catalogue avec description, type (dure/souple), poids, paramètres.
- EF-2.2 Activer ou désactiver une contrainte, la basculer entre dure et souple (si autorisé), ajuster son poids avec un curseur.
- EF-2.3 Définir des profils de configuration (ex. « Standard », « Rentrée chargée ») réutilisables.

### EF-3 Génération
- EF-3.1 Lancer une génération complète ou partielle (sélection de promotions, verrouillage de séances).
- EF-3.2 Suivre la progression en direct : meilleure solution, score, temps écoulé, bornes.
- EF-3.3 Si le problème est impossible, obtenir un **diagnostic** : ensemble minimal de contraintes en conflit, formulé en français, avec des actions proposées.
- EF-3.4 Partir d'une version existante (*warm start*) et minimiser les changements (perturbation minimale).
- EF-3.5 Générer plusieurs propositions et les comparer (score, indicateurs).

### EF-4 Simulation et édition manuelle
- EF-4.1 Grille interactive par promotion, enseignant ou salle, avec glisser-déposer des séances.
- EF-4.2 Pendant le glisser, afficher une **carte de chaleur** des destinations : vert = valide, orange = valide mais dégrade le score, rouge = conflit dur.
- EF-4.3 Au dépôt : validation instantanée, liste des conflits ou avertissements, option « annuler » ou « réparer automatiquement ».
- EF-4.4 Changer la salle, l'enseignant ou le jour d'une séance via un panneau latéral avec suggestions classées.
- EF-4.5 Verrouiller (épingler) une séance pour que le solveur ne la déplace plus.
- EF-4.6 Historique annuler/rétablir illimité dans une session de simulation, puis « enregistrer comme brouillon ».

### EF-5 Publication et exports
- EF-5.1 Publier une version : elle devient la référence et passe en lecture seule.
- EF-5.2 Exporter en **PDF** ou **Excel**, au choix : par promotion (format officiel FSAT), par enseignant, par salle, toutes les promotions (un PDF multipage), le tableau d'occupation du pôle (format identique au fichier fourni), le calendrier semestriel de la filière.
- EF-5.3 Exports en lot dans un fichier ZIP.

### EF-6 Tableau de bord
- Indicateurs : nombre de séances placées ou non placées, conflits, score, taux d'occupation des salles, charge par enseignant, usage du 12h–14h et du samedi, respect des préférences.
- Alertes : salles saturées, enseignants surchargés, contraintes les plus pénalisantes.

## 6. Exigences non fonctionnelles

| ID | Exigence |
|---|---|
| ENF-1 | Fiabilité : aucune version publiée ne peut contenir de violation dure (vérifié au moment de la publication) |
| ENF-2 | Performance : validation d'un déplacement < 150 ms ; génération complète FSAT < 120 s |
| ENF-3 | Traçabilité : journal d'audit de toutes les modifications (qui, quoi, quand, avant/après) |
| ENF-4 | Évolutivité : nouvelle contrainte = 1 classe + 1 ligne de configuration |
| ENF-5 | Portabilité : même code pour le web (Postgres) et le desktop (SQLite) |
| ENF-6 | Sécurité : authentification JWT, mot de passe haché (argon2), HTTPS en production |
| ENF-7 | UX : interface en français, responsive ≥ 1280 px pour l'édition, mode sombre, accessible (WCAG AA) |
| ENF-8 | Sauvegarde : export et import complet de la base (fichier `.fsat.json` ou Excel) |

## 7. Glossaire

| Terme | Définition |
|---|---|
| **Promotion** | Cohorte d'une filière pour un semestre (ex. GI3 = Génie Informatique S3). Appelée aussi « filière » dans le langage courant |
| **Groupe** | Sous-ensemble d'une promotion (Gr1…Gr4) pour les TD et TP |
| **Audience** | Ensemble des groupes ou promotions qui assistent à une séance. Une séance mutualisée a plusieurs promotions dans son audience |
| **Module** | Unité d'enseignement (ex. M232 Programmation Web 1) avec ses volumes CM, TD et TP |
| **Besoin de séance** (`SessionRequirement`) | « Le module M de la promotion P demande k séances hebdomadaires de type T, de durée d, pour l'audience A, avec l'enseignant E, dans une salle de type R » |
| **Séance** (`Session`) | Une occurrence hebdomadaire à placer, générée à partir d'un besoin |
| **Affectation** (`Assignment`) | Jour + heure de début + salle donnés à une séance dans une version |
| **Créneau** (`TimeSlot`) | Plage d'une grille horaire (ex. Licence : 08:00–09:45) |
| **Réservation externe** | Créneau de salle occupé par un autre établissement du pôle |
| **Contrainte dure** | Doit être satisfaite, sinon la solution est invalide |
| **Contrainte souple** | Préférence pondérée : sa violation coûte des points de pénalité |
| **Lien de parcours** | Relation « la promotion A précède B » (GI1 → GI3 → GI5 ; TC-PC1 → TC-CH3 → CACQ5 / SIE5 ; TC-PC1 → EEIA3 → EEIA5) |
| **Rotation TP** | Séance de TP où chaque groupe passe à tour de rôle selon la semaine (Gr1 sem. 1, Gr2 sem. 2…) |
