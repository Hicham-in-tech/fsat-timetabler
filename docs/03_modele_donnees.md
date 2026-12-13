# 03 — Modèle de données

Base relationnelle (PostgreSQL, compatible SQLite). Clé primaire `id UUID`, plus un `code` naturel unique par établissement quand c'est pertinent. Toutes les tables métier ont `establishment_id`, `created_at`, `updated_at`.

## 1. Diagramme entité-association

```mermaid
erDiagram
    ESTABLISHMENT ||--o{ ACADEMIC_YEAR : has
    ESTABLISHMENT ||--o{ DEPARTMENT : has
    ESTABLISHMENT ||--o{ ROOM : uses
    ESTABLISHMENT ||--o{ TEACHER : employs
    ESTABLISHMENT ||--o{ TIME_GRID : defines
    TIME_GRID ||--|{ TIME_SLOT : contains
    ACADEMIC_YEAR ||--|{ TERM : "S impair / S pair"
    DEPARTMENT ||--o{ PROGRAM : owns
    PROGRAM ||--o{ PROMOTION : "a des promotions"
    TERM ||--o{ PROMOTION : "pour ce semestre"
    PROMOTION }o--|| TIME_GRID : "utilise"
    PROMOTION ||--|{ STUDENT_GROUP : "divisée en"
    PROMOTION ||--o{ PATHWAY_LINK : "précède"
    PROMOTION ||--o{ MODULE : "enseigne"
    MODULE ||--o{ SESSION_REQUIREMENT : "génère"
    SESSION_REQUIREMENT }o--o{ STUDENT_GROUP : "audience"
    SESSION_REQUIREMENT }o--o{ TEACHER : "assurée par"
    SESSION_REQUIREMENT }o--o{ ROOM_TYPE : "accepte"
    SESSION_REQUIREMENT ||--|{ SESSION : "instancie"
    ROOM }o--|| ROOM_TYPE : "est de type"
    ROOM ||--o{ ROOM_AVAILABILITY : "ouverte"
    ROOM ||--o{ EXTERNAL_RESERVATION : "bloquée par"
    TEACHER ||--o{ TEACHER_UNAVAILABILITY : "indispo"
    TEACHER ||--o{ TEACHER_PREFERENCE : "préfère"
    TERM ||--o{ TIMETABLE_VERSION : "versions"
    TIMETABLE_VERSION ||--o{ ASSIGNMENT : "contient"
    SESSION ||--o{ ASSIGNMENT : "placée"
    ROOM ||--o{ ASSIGNMENT : "accueille"
    TIMETABLE_VERSION ||--o{ SOLVER_JOB : "produite par"
    CONSTRAINT_PROFILE ||--|{ CONSTRAINT_CONFIG : "regroupe"
    SOLVER_JOB }o--|| CONSTRAINT_PROFILE : "utilise"
    TIMETABLE_VERSION ||--o{ VIOLATION_SNAPSHOT : "évaluée"
    USER ||--o{ AUDIT_LOG : "auteur"
    IMPORT_BATCH ||--o{ IMPORT_ISSUE : "rapporte"
```

## 2. Tables

### 2.1 Référentiel organisationnel
| Table | Colonnes principales | Notes |
|---|---|---|
| `establishment` | code (`FSAT`), name, logo_path, header_lines (JSON pour l'en-tête PDF) | |
| `academic_year` | code (`2026-2027`), start_date, end_date | |
| `term` | academic_year_id, parity (`ODD`/`EVEN`), start_date, end_date, holidays (JSON) | « S impair » = S1, S3, S5 |
| `department` | code, name | |
| `program` (filière) | department_id, code (`GI`), name, level (`LICENCE`/`MASTER`), color_hex | Couleur dans l'UI |
| `promotion` | program_id (nullable pour un tronc commun), term_id, code (`GI3`, `TC-PC1`), name, semester_number (1..6), headcount, time_grid_id, max_slots_per_day (null = défaut), is_common_core, attached_programs (JSON des programmes alimentés) | Le tronc commun est une promotion avec `is_common_core = true` |
| `student_group` | promotion_id, code (`G1`), name, headcount, is_whole_promotion | Un groupe « Promo » implicite par promotion |
| `pathway_link` | from_promotion_id, to_promotion_id, kind (`DEBT_CARRYOVER`) | Base de H13 |

### 2.2 Temps
| Table | Colonnes | Notes |
|---|---|---|
| `time_grid` | code (`LICENCE`, `MASTER_830`), name | |
| `time_slot` | time_grid_id, index, start_minute, end_minute, half_day (`AM`/`PM`), is_midday, label (`08H00-09H45`) | Licence : 480–585, 600–705, 720–825, 840–945, 960–1065. Master : 510–615, 630–735, 870–975, 990–1095 |
| `working_day` | establishment_id, day (`MON`..`SAT`), enabled, afternoon_enabled | |

### 2.3 Ressources
| Table | Colonnes | Notes |
|---|---|---|
| `room_type` | code (`AMPHI`, `SALLE_TD`, `SALLE_INFO`, `SALLE_TP_PHYSIQUE`, `SALLE_TP_CHIMIE`, `LABO`, `ATELIER`, `BIBLIOTHEQUE`), name, is_bookable | Une bibliothèque ou un atelier peut être non réservable |
| `room` | code, name, room_type_id, capacity, equipment (JSON : `["projector","pc:30","bench"]`), building, is_exam_room (« +DS »), shared_with_pole, active, notes | |
| `room_availability` | room_id, day, start_minute, end_minute, kind (`OPEN`/`CLOSED`) | Sans ligne : la salle est ouverte sur toute la plage de travail |
| `external_reservation` | room_id, term_id, day, start_minute, end_minute, owner_label (`CHAR1`, `MD1/LEA1`), source (`POLE_IMPORT`/`MANUAL`), import_batch_id | Créneaux pris par les autres facultés |
| `teacher` | code, title (`Pr.`, `Dr.`, `Mme`), first_name, last_name, email, department_id, seniority_years, priority (1..5, null = calculé), max_slots_per_day, max_slots_per_week, is_external (vacataire) | |
| `teacher_unavailability` | teacher_id, day, start_minute, end_minute, reason, recurrence (`WEEKLY`) | Dure (H07) |
| `teacher_preference` | teacher_id, kind (`PREFERRED_DAY`, `AVOID_DAY`, `PREFERRED_SLOT`, `AVOID_SLOT`), day, slot_index, weight_override, strict (bool) | Souple (S06) |

### 2.4 Pédagogie
| Table | Colonnes | Notes |
|---|---|---|
| `module` | promotion_id, code (`M232`), name, has_repeaters (bool), hours_cm, hours_td, hours_tp, coordinator_teacher_id | `has_repeaters` pilote `H13.scope = modules_with_debt` |
| `session_requirement` | module_id, kind (`CM`,`TD`,`TP`,`CM_TD`,`TD_TP`,`CM_TD_TP`), sessions_per_week, duration_slots, start_week, accepted_room_type_ids (M2M), required_equipment (JSON), fixed_room_id, preferred_room_id, is_rotation, rotation_groups (JSON), rotation_blocks_promo, sharing_key | `sharing_key` : les besoins de plusieurs promotions qui ont la même clé deviennent **une** séance mutualisée (ex. `ANGLAIS_S5_2026`) |
| `session_requirement_audience` | requirement_id, student_group_id | Audience (M2M) |
| `session_requirement_teacher` | requirement_id, teacher_id, role (`MAIN`/`CO`) | Plusieurs enseignants possibles (ex. Prs. ENS044 / ENS038) |
| `session` | requirement_id, occurrence_index, label, computed_headcount | Matérialisée par le service `SessionExpander` |

### 2.5 Emplois du temps
| Table | Colonnes | Notes |
|---|---|---|
| `timetable_version` | term_id, name, status (`DRAFT`,`SIMULATION`,`PUBLISHED`,`ARCHIVED`), parent_version_id, score_total, hard_violations, soft_penalty, created_by, published_at | Une seule version `PUBLISHED` par semestre |
| `assignment` | version_id, session_id, day, start_slot_id (ou start_minute), room_id, locked (bool), source (`SOLVER`/`MANUAL`/`IMPORT`) | Unicité (version_id, session_id) |
| `violation_snapshot` | version_id, constraint_code, severity, penalty, entities (JSON), message_fr | Recalculé après chaque modification |

### 2.6 Moteur et configuration
| Table | Colonnes |
|---|---|
| `constraint_profile` | name, is_default, description |
| `constraint_config` | profile_id, constraint_code, enabled, mode (`HARD`/`SOFT`), weight, params (JSON validé par le schéma de la contrainte) |
| `solver_settings` | profile_id, key, value |
| `solver_job` | version_id, profile_id, kind (`GENERATE`,`REOPTIMIZE`,`REPAIR`,`DIAGNOSE`), status (`QUEUED`,`RUNNING`,`SUCCEEDED`,`INFEASIBLE`,`FAILED`,`CANCELLED`), progress (JSON : best_score, bound, elapsed, solutions_found), log (texte), started_at, finished_at, result_summary (JSON) |

### 2.7 Transverse
| Table | Colonnes |
|---|---|
| `user` | email, password_hash, full_name, active |
| `role` / `user_role` | `SUPER_ADMIN`, `DEPT_HEAD`, `TEACHER`, `VIEWER` |
| `audit_log` | user_id, entity, entity_id, action, before (JSON), after (JSON), at |
| `import_batch` | kind (`TEMPLATE`, `POLE_DASHBOARD`, `OBSERVED_TIMETABLE`), filename, status, stats (JSON) |
| `import_issue` | batch_id, sheet, row, column, severity (`ERROR`/`WARNING`), message_fr |

## 3. Règles d'intégrité importantes
- `assignment.start + duration` reste dans la même demi-journée de la grille de la promotion (H10), vérifié par le service.
- `promotion.time_grid_id` est obligatoire. L'audience d'une séance mutualisée doit utiliser **une seule** grille, sinon erreur d'import.
- Supprimer un enseignant, une salle ou un module qui sert dans une version publiée est interdit : on passe `active = false`.
- Index : `assignment(version_id, day)`, `external_reservation(room_id, day)`, `teacher_unavailability(teacher_id, day)`.

## 4. Index en mémoire du validateur (`domain/validator.py`)
Construit au chargement d'une version, puis mis à jour de façon incrémentale :
```
by_teacher[teacher_id][day] -> IntervalTree(start,end -> assignment_id)
by_group[group_id][day]     -> IntervalTree
by_room[room_id][day]       -> IntervalTree (+ réservations externes)
by_promotion_day[promo][day] -> liste triée (pour H08, H09, S07, S08)
```
Un déplacement = suppression + insertion de O(|aud| + |T| + 1) intervalles. C'est ce qui permet une validation en moins de 150 ms.
