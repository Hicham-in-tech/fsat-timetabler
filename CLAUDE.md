# CLAUDE.md — Instructions pour Claude Code

Tu développes **FSAT Timetabler**. C'est une application web (puis desktop) qui génère des emplois du temps universitaires **sans conflit**, avec un solveur de contraintes (Google OR-Tools **CP-SAT**). Elle permet aussi de les modifier à la main dans un **simulateur glisser-déposer** qui détecte les conflits en temps réel.

Lis **tous** les fichiers de `docs/` avant d'écrire du code. En cas de contradiction, l'ordre de priorité est : `docs/02_catalogue_contraintes.md` > `docs/03_modele_donnees.md` > le reste.

---

## 1. Stack imposée

| Couche | Choix | Raison |
|---|---|---|
| Solveur | **OR-Tools CP-SAT** (Python, `ortools>=9.10`) | Solveur de contraintes de référence, gratuit, multi-thread, gère bien les problèmes booléens de grande taille |
| Backend | **Python 3.12**, **FastAPI**, **Pydantic v2**, **SQLAlchemy 2.0** (typed ORM), **Alembic** | Même langage que le solveur ; API typée, documentation OpenAPI automatique |
| Base de données | **PostgreSQL 16** (web) — le code doit rester **compatible SQLite** (desktop futur) | Pas de types spécifiques à Postgres dans les modèles (JSON générique, pas d'ARRAY) |
| Tâches longues | Exécuteur de jobs **dans le processus** (`concurrent.futures.ProcessPoolExecutor`) + table `solver_job` + progression via **SSE** | Pas de Redis/Celery : l'app doit pouvoir tourner en desktop |
| Import Excel | `openpyxl` + `pandas` | |
| Export Excel | `openpyxl` (mise en forme, couleurs, fusion de cellules) | |
| Export PDF | Gabarits HTML **Jinja2** → **WeasyPrint** | Rendu fidèle, A4 paysage, polices embarquées |
| Frontend | **React 18 + TypeScript + Vite**, **TailwindCSS**, **shadcn/ui**, **TanStack Query**, **TanStack Table**, **dnd-kit** (glisser-déposer), **Recharts**, **Zustand**, **react-router** | |
| Tests | `pytest`, `hypothesis` (tests de propriétés sur le validateur), `vitest`, `playwright` (E2E) | |
| Qualité | `ruff`, `mypy --strict` (backend) ; `eslint`, `prettier`, `tsc --noEmit` (frontend) | |
| Desktop (plus tard) | **Tauri 2** qui embarque le frontend + backend Python empaqueté (PyInstaller) en *sidecar*, SQLite | Voir `docs/09_plan_developpement.md` §6 |

## 2. Arborescence cible

```
fsat-timetabler/
├── backend/
│   ├── app/
│   │   ├── main.py                  # FastAPI app factory
│   │   ├── core/                    # config, sécurité (JWT), logging
│   │   ├── db/                      # session, base, migrations alembic
│   │   ├── models/                  # SQLAlchemy (1 fichier par agrégat)
│   │   ├── schemas/                 # Pydantic DTO
│   │   ├── api/v1/                  # routers REST
│   │   ├── services/                # logique applicative
│   │   ├── domain/
│   │   │   ├── time_grid.py         # grilles horaires, conversion créneau <-> minutes
│   │   │   ├── validator.py         # ★ validateur incrémental (temps réel)
│   │   │   └── constraints/         # 1 classe par contrainte (registre, cf. §4)
│   │   ├── solver/
│   │   │   ├── problem_builder.py   # BDD -> SolverProblem (dataclasses immuables)
│   │   │   ├── cpsat_model.py       # SolverProblem -> modèle CP-SAT
│   │   │   ├── phases.py            # phase temps / phase salles / LNS
│   │   │   ├── repair.py            # réparation à perturbation minimale
│   │   │   ├── diagnosis.py         # explication de l'infaisabilité
│   │   │   └── report.py            # score détaillé par contrainte
│   │   ├── importers/               # excel_template.py, pole_dashboard.py
│   │   └── exporters/               # excel.py, pdf.py, templates/*.html
│   └── tests/
├── frontend/
│   └── src/{app,pages,components,features,lib,api,stores}
├── data/        # copié depuis ce dossier (jeux de test réels)
└── docs/
```

## 3. Principes d'architecture (non négociables)

1. **Le domaine ne dépend pas du solveur.** Une contrainte est définie **une seule fois** dans `domain/constraints/`. Chaque classe expose :
   - `check(assignment_index, session) -> list[Violation]`, utilisé par le **validateur temps réel** ;
   - `post(model_ctx)`, qui ajoute les contraintes ou pénalités au modèle CP-SAT.

   Les deux implémentations sont testées l'une contre l'autre (*differential testing*) : toute solution du solveur doit avoir 0 violation dure selon le validateur.
2. **Contraintes = données.** Le code s'appuie sur un registre (`ConstraintRegistry`). L'activation, le caractère dur/souple, le poids et les paramètres de chaque contrainte sont stockés en BDD (`constraint_config`) et modifiables depuis l'UI **sans redéploiement**. Ajouter une contrainte = ajouter une classe + une ligne de seed.
3. **Le temps est réel, pas un index.** Une séance occupe un intervalle `[début, fin)` en minutes dans un jour. Deux grilles horaires coexistent (Licence 8h00–9h45… ; Master 8h30–10h15…). Les chevauchements se calculent en minutes, jamais en indice de créneau.
4. **Versionnage.** Un emploi du temps est une `TimetableVersion` (brouillon, simulation, publiée, archivée). Toute modification se fait sur un brouillon ou une simulation. La version publiée est en lecture seule.
5. **Tout est explicable.** Chaque violation renvoie un message en **français**, la contrainte concernée, les entités impliquées et une suggestion. Le score d'une solution se décompose par contrainte.
6. **Import robuste.** Un import ne modifie jamais la base directement : *upload → analyse → rapport d'erreurs (feuille/ligne/colonne) → aperçu des différences → validation*. C'est transactionnel : tout ou rien.
7. **Mono-faculté, multi-établissement plus tard.** Toutes les tables métier portent `establishment_id` (une seule valeur, FSAT, au départ). Les autres facultés du pôle n'apparaissent que sous forme de `ExternalReservation`, c'est-à-dire de créneaux de salle indisponibles.

## 4. Ordre de construction

Suis `docs/09_plan_developpement.md`. À chaque jalon : code, tests verts, migration Alembic, données de démo chargées depuis `data/templates/FSAT_import_donnees_reelles_2026_2027.xlsx`, puis mise à jour du `CHANGELOG.md`.

## 5. Conventions

- Code (identifiants, commentaires) en **anglais**. Interface et messages utilisateur en **français** (fichiers i18n `fr.json` ; prévoir `ar.json` plus tard, l'interface doit supporter le RTL).
- Jours : `MON..SAT` en base ; affichage `Lundi..Samedi`.
- Codes métier stables (ex. `GI3`, `M232`, `SALLE_TD_12`) : clés naturelles uniques en plus des UUID.
- Ne jamais coder en dur une salle, une filière ou un enseignant : tout vient des données.
- Chaque endpoint a un test ; chaque contrainte a au moins 3 tests (satisfaite, violée, cas limite).
- Commandes : `make dev`, `make test`, `make lint`, `make seed`, `make solve-demo`.

## 6. Définition de « terminé » (Definition of Done)

- [ ] `make test` vert, couverture ≥ 85 % sur `domain/` et `solver/`.
- [ ] Le jeu de données réel 2026-2027 s'importe sans erreur bloquante.
- [ ] La génération complète (16 promotions, environ 250 séances) aboutit à **0 conflit dur en moins de 120 s** sur un portable 4 cœurs.
- [ ] Le simulateur affiche le résultat de validation d'un déplacement en **moins de 150 ms**.
- [ ] Les exports PDF et Excel par promotion, par enseignant, par salle et le calendrier sont conformes à `docs/06_import_export.md`.
