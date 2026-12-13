# 09 — Plan de développement

Développement incrémental : chaque jalon donne une application **utilisable**. Ne passe au jalon suivant que lorsque ses critères d'acceptation sont remplis.

## Jalon 0 — Socle (fondations)
- Monorepo, `Makefile`, `docker-compose.yml` (postgres), `pyproject.toml` (uv ou poetry), Vite + Tailwind + shadcn initialisés.
- FastAPI : app factory, configuration (pydantic-settings), logging JSON, gestion d'erreurs RFC 7807, CORS.
- SQLAlchemy + Alembic, utilisateur super admin créé par `make seed`, authentification JWT.
- Frontend : layout (barre latérale, en-tête, ⌘K), page de connexion, thème clair/sombre, i18n FR.
- CI locale : `make lint test`.
**Acceptation** : connexion OK ; `/api/v1/auth/me` ; tests verts.

## Jalon 1 — Référentiel et import
- Tous les modèles de `03_modele_donnees.md` + migrations.
- CRUD API + pages `/data` (DataTable éditables, formulaires dans un Sheet latéral).
- Importeur Excel (modèle) avec le processus en 4 étapes + génération du modèle vierge (`GET /imports/template`).
- Importeur du tableau du pôle (porter `scripts/parse_pole.py`).
- Seed : `data/templates/FSAT_import_donnees_reelles_2026_2027.xlsx`.
**Acceptation** : le classeur réel s'importe (0 erreur bloquante) ; une erreur volontaire (enseignant inconnu) est signalée avec feuille, ligne et suggestion.

## Jalon 2 — Domaine : grilles, séances, validateur
- `time_grid.py` (conversion minutes ↔ créneaux, chevauchements entre grilles).
- `SessionExpander` (besoins → séances, mutualisations par `sharing_key`, rotations).
- `ConstraintRegistry` + toutes les contraintes **H** (check) + S01–S08 (check).
- `IncrementalValidator` (index par intervalles) + `ScoreReport`.
- Import de l'emploi du temps observé comme version DRAFT ; rapport de violations.
**Acceptation** : en important `seances_observees_2026_2027.csv`, le rapport retrouve les constats de `11_analyse_existant.md` (les chevauchements S1↔S3, l'usage du 12–14…) ; test de propriétés appliquer/annuler.

## Jalon 3 — Solveur v1
- `ProblemBuilder`, pré-contrôles, phase A + phase B, `post()` de H01–H13 et S01–S10.
- `SolverJob` + ProcessPool + SSE + annulation.
- Page `/generate` avec suivi en direct.
**Acceptation** : génération FSAT complète avec 0 violation dure en moins de 120 s ; test différentiel solveur ↔ validateur sur 50 graines.

## Jalon 4 — Simulateur
- Grille dnd-kit (vues promotion, enseignant, salle, multi-promotions), heatmap, validate/apply, annuler/rétablir, verrouillage, inspecteur avec suggestions de salles.
- Réparation à perturbation minimale (`repair.py`) + UI de diff.
**Acceptation** : validation < 150 ms (p95) ; déplacer un TD sur un créneau en conflit propose une réparation qui touche au plus 5 séances.

## Jalon 5 — Optimisation avancée et diagnostic
- Phase C LNS, S11–S16, profils de contraintes, comparaison de versions.
- Diagnostic d'infaisabilité (assumptions + filtre de suppression) avec messages et actions.
**Acceptation** : le cas « H13 dur sur GI1→GI3 » donne un diagnostic clair ; le score s'améliore d'au moins 15 % par rapport à la phase A seule sur le jeu FSAT.

## Jalon 6 — Exports et tableau de bord
- PDF (WeasyPrint) et Excel (openpyxl) pour tous les périmètres, format officiel FSAT, ZIP.
- Export du tableau du pôle dans le format d'origine ; calendrier semestriel.
- Tableau de bord complet.
**Acceptation** : le PDF GI3 ressemble à l'original (en-tête, grille, couleurs) ; le tableau du pôle exporté se réimporte à l'identique (aller-retour).

## Jalon 7 — Durcissement
- Audit log, sauvegarde/restauration, gestion des rôles (désactivés sauf super admin), tests E2E Playwright des parcours principaux, documentation utilisateur intégrée (bouton « ? »).

## 6. Évolution desktop (après validation web)
- **Tauri 2** : la WebView charge le build du frontend ; le backend FastAPI est empaqueté avec **PyInstaller** en binaire *sidecar* lancé sur un port local aléatoire. **SQLite** est stockée dans le dossier de données de l'application.
- Variables : `DATABASE_URL=sqlite:///…`, `APP_MODE=desktop` (pas d'authentification multi-utilisateur, un profil local).
- Mise à jour automatique Tauri ; installateurs `.msi`, `.dmg`, `.AppImage`.
- Licence ou activation (si commercialisation) : à concevoir ensuite, prévoir le point d'extension `core/licensing.py`.

## 7. Risques et parades
| Risque | Parade |
|---|---|
| Données incomplètes (salles TP non nommées, capacités manquantes) | Import tolérant + avertissements + valeurs par défaut par type de salle |
| H13 trop strict, donc infaisable | Défaut souple, contrôle de borne, diagnostic |
| Modèle CP-SAT trop gros | Réduction de domaines, décomposition A/B, LNS |
| Écarts validateur ↔ solveur | Tests différentiels obligatoires |
| Rendu PDF différent selon l'OS | Polices embarquées, tests de snapshot (PDF → PNG) |
