# 08 — API REST (v1)

Base : `/api/v1`. JSON. Authentification `Authorization: Bearer <JWT>`. Erreurs au format RFC 7807 (`application/problem+json`) avec `detail` en français. Pagination : `?page=&size=`. Tri : `?sort=field,-field`. Filtres : `?q=`.

## Authentification
| Méthode | Route | Description |
|---|---|---|
| POST | `/auth/login` | email + mot de passe → access token (15 min) + refresh token (cookie httpOnly) |
| POST | `/auth/refresh` | nouveau jeton d'accès |
| GET | `/auth/me` | utilisateur courant + rôles |

## Référentiel (CRUD standard : `GET` liste, `POST`, `GET /{id}`, `PATCH /{id}`, `DELETE /{id}`)
`/establishments`, `/academic-years`, `/terms`, `/time-grids`, `/departments`, `/programs`, `/promotions`, `/promotions/{id}/groups`, `/pathway-links`, `/teachers`, `/teachers/{id}/unavailabilities`, `/teachers/{id}/preferences`, `/room-types`, `/rooms`, `/rooms/{id}/availabilities`, `/external-reservations`, `/modules`, `/session-requirements`.

| Méthode | Route | Description |
|---|---|---|
| POST | `/session-requirements/expand?term_id=` | (Re)génère les `session` à partir des besoins (mutualisations comprises) |
| GET | `/terms/{id}/precheck` | Pré-contrôles de faisabilité : `[{code, severity, message_fr, entities}]` |

## Import
| Méthode | Route | Description |
|---|---|---|
| GET | `/imports/template` | Télécharge le modèle Excel vierge |
| POST | `/imports` (multipart, `kind`=TEMPLATE\|POLE_DASHBOARD\|OBSERVED_TIMETABLE) | Crée un batch et lance l'analyse |
| GET | `/imports/{batch_id}` | Statut + statistiques |
| GET | `/imports/{batch_id}/issues` | Erreurs et avertissements |
| GET | `/imports/{batch_id}/diff` | Aperçu des changements |
| POST | `/imports/{batch_id}/commit` | `{mode: MERGE\|REPLACE}` : application transactionnelle |
| DELETE | `/imports/{batch_id}` | Abandon |

## Contraintes
| Méthode | Route | Description |
|---|---|---|
| GET | `/constraints/catalog` | Toutes les contraintes enregistrées : code, nom, description, modes autorisés, poids par défaut, `params_schema` (JSON Schema) |
| GET/POST | `/constraint-profiles` | Profils |
| GET/PUT | `/constraint-profiles/{id}/configs` | Configuration de toutes les contraintes du profil |
| POST | `/constraint-profiles/{id}/duplicate` | Copier un profil |

## Solveur
| Méthode | Route | Description |
|---|---|---|
| POST | `/solver/jobs` | `{kind: GENERATE\|REOPTIMIZE\|REPAIR\|DIAGNOSE, term_id, profile_id, promotion_ids?, base_version_id?, time_limit_s?, lock_pinned: bool}` → `202 {job_id}` |
| GET | `/solver/jobs/{id}` | Statut, progression, résumé |
| GET | `/solver/jobs/{id}/events` | **SSE** : `progress` `{phase, objective, bound, elapsed, solutions}`, `log`, `done` `{version_id}`, `infeasible` `{core:[…]}` |
| POST | `/solver/jobs/{id}/cancel` | Arrête le job et garde la meilleure solution |

## Versions et affectations
| Méthode | Route | Description |
|---|---|---|
| GET | `/versions?term_id=` | Liste |
| GET | `/versions/{id}` | Métadonnées + score |
| GET | `/versions/{id}/assignments?promotion_id=&teacher_id=&room_id=` | Affectations filtrées (pour la grille) |
| POST | `/versions/{id}/clone` | `{name, status: DRAFT\|SIMULATION}` |
| POST | `/versions/{id}/publish` | Refusé (409) s'il reste une violation dure |
| GET | `/versions/{id}/report` | Score détaillé par contrainte et par entité |
| GET | `/versions/compare?a=&b=` | Diff : séances déplacées, salles changées, delta de score |

## ★ Simulateur (mouvements)
| Méthode | Route | Corps / Réponse |
|---|---|---|
| GET | `/versions/{id}/moves/heatmap?session_id=` | `[{day, slot_index, status: OK\|DEGRADE\|HARD\|OUT, delta, reasons_fr:[…], best_room_id}]`, cible < 120 ms |
| POST | `/versions/{id}/moves/validate` | `{session_id, day, slot_index, room_id?}` → `{hard:[Violation], soft:[Violation], delta, suggested_rooms:[{room_id, score}]}` |
| POST | `/versions/{id}/moves/apply` | Même corps + `force: bool` → affectation mise à jour + nouveau résumé |
| POST | `/versions/{id}/moves/undo` / `redo` | Pile côté serveur par session de simulation |
| POST | `/versions/{id}/moves/repair` | `{session_id, day, slot_index, room_id?, radius?: 1..3}` → `{diff:[{session_id, from, to}], delta}` (non appliqué) |
| POST | `/versions/{id}/moves/repair/accept` | Applique le diff proposé |
| POST | `/versions/{id}/assignments/{aid}/lock` | `{locked: bool}` |

Schéma `Violation` :
```json
{ "code": "H02", "severity": "HARD", "penalty": 0,
  "message_fr": "Pr. ENS070 a déjà CM Informatique 1 (GI1) mercredi 12:00–13:45.",
  "entities": [{"type":"teacher","id":"…","label":"Pr. A. ENS070"},{"type":"session","id":"…"}],
  "suggestion_fr": "Essayer mercredi 14:00 (libre pour tous)." }
```

## Exports
| Méthode | Route | Description |
|---|---|---|
| POST | `/exports` | `{version_id, format: PDF\|XLSX, scope: PROMOTION\|ALL_PROMOTIONS\|TEACHER\|ROOM\|POLE_TABLE\|CALENDAR\|QUALITY_REPORT, ids?:[…], zip: bool}` → `202 {export_id}` |
| GET | `/exports/{id}` | Statut |
| GET | `/exports/{id}/download` | Fichier |

## Tableau de bord
| GET | `/dashboard?version_id=` | KPI, occupation salles × créneaux, charge enseignants, top pénalités |

## Audit et sauvegarde
| GET | `/audit?entity=&from=&to=` | Journal |
| GET | `/backup` · POST `/restore` | Export et import complet `.fsat.json` |
