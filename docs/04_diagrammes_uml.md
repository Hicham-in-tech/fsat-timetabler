# 04 — Diagrammes UML

Tous les diagrammes sont en **Mermaid** : ils s'affichent dans GitHub, GitLab, VS Code (extension Markdown Preview Mermaid) et Claude Code.

## 1. Cas d'utilisation

```mermaid
flowchart LR
    SA([👤 Super administrateur])
    DH([👤 Chef de département<br/><i>v2</i>])
    T([👤 Enseignant<br/><i>v2</i>])
    V([👤 Étudiant / Public<br/><i>v3</i>])
    SOLV([⚙️ Solveur CP-SAT])

    subgraph APP[FSAT Timetabler]
        UC1((S'authentifier))
        UC2((Importer les données Excel))
        UC3((Importer le tableau du pôle))
        UC4((Gérer le référentiel<br/>filières, promotions, groupes,<br/>enseignants, salles, modules))
        UC5((Configurer les contraintes<br/>et profils))
        UC6((Générer un emploi du temps))
        UC7((Suivre la génération))
        UC8((Diagnostiquer une infaisabilité))
        UC9((Simuler / glisser-déposer))
        UC10((Valider un déplacement<br/>en temps réel))
        UC11((Réparer automatiquement))
        UC12((Comparer des versions))
        UC13((Publier une version))
        UC14((Exporter PDF / Excel))
        UC15((Consulter le tableau de bord))
        UC16((Déclarer indisponibilités<br/>et préférences))
        UC17((Consulter son emploi du temps))
    end

    SA --> UC1 & UC2 & UC3 & UC4 & UC5 & UC6 & UC9 & UC12 & UC13 & UC14 & UC15
    UC6 -. include .-> UC7
    UC6 -. extend .-> UC8
    UC9 -. include .-> UC10
    UC9 -. extend .-> UC11
    UC6 --> SOLV
    UC11 --> SOLV
    UC8 --> SOLV
    DH --> UC1 & UC9 & UC15 & UC14
    T --> UC1 & UC16 & UC17
    V --> UC17
```

### Fiches détaillées (les principales)

**UC6 — Générer un emploi du temps**
- *Préconditions* : données importées sans erreur bloquante ; un profil de contraintes est sélectionné.
- *Scénario nominal* : 1) l'administrateur choisit le semestre, le périmètre (toutes les promotions ou une sélection), le profil, le temps limite ; 2) le système vérifie la faisabilité « évidente » (bornes de capacité, H13) et affiche les avertissements ; 3) il crée un `SolverJob` ; 4) il diffuse la progression (SSE) ; 5) il enregistre la meilleure solution comme `TimetableVersion(DRAFT)` ; 6) il affiche le rapport de score.
- *Alternatives* : 3a) INFEASIBLE → UC8 ; 4a) l'administrateur annule → la meilleure solution trouvée est conservée.

**UC9/UC10 — Simuler et valider un déplacement**
- 1) L'administrateur ouvre une version en mode simulation (copie de travail) ; 2) il saisit une séance ; 3) le frontend demande `GET /moves/heatmap` et colore les cellules ; 4) au dépôt, `POST /moves/validate` renvoie les violations dures et souples et le delta de score ; 5) s'il n'y a pas de violation dure, le déplacement est appliqué ; sinon l'interface propose *Annuler*, *Forcer (marquer en conflit)* ou *Réparer* (UC11) ; 6) annuler/rétablir disponible.

**UC11 — Réparer automatiquement**
- Le système fige la séance déplacée (H12) et relance CP-SAT avec S14 (perturbation minimale) sur un voisinage limité : mêmes promotions, enseignants et salles impliqués. Il propose le résultat sous forme de différences (« 3 séances déplacées ») à accepter ou refuser.

## 2. Diagramme de classes (domaine)

```mermaid
classDiagram
    direction LR
    class Establishment { +code +name }
    class TimeGrid { +code +slots: TimeSlot[] +overlaps(a,b) bool }
    class TimeSlot { +index +startMin +endMin +halfDay +isMidday }
    class Program { +code +name +level +color }
    class Promotion { +code +semester +headcount +isCommonCore +maxSlotsPerDay +atomicGroups() }
    class StudentGroup { +code +headcount +isWhole }
    class PathwayLink { +from: Promotion +to: Promotion +kind }
    class Teacher { +code +fullName +seniorityYears +priority +effectivePriority() }
    class TeacherUnavailability { +day +start +end }
    class TeacherPreference { +kind +day +slot +strict }
    class Room { +code +capacity +equipment +isExamRoom }
    class RoomType { +code +bookable }
    class ExternalReservation { +day +start +end +ownerLabel }
    class Module { +code +name +hasRepeaters }
    class SessionRequirement { +kind +perWeek +durationSlots +isRotation +sharingKey +startWeek }
    class Session { +id +label +headcount +audienceGroups() +teachers() }
    class TimetableVersion { +status +score +publish() +clone() }
    class Assignment { +day +startSlot +room +locked }
    class Interval { +day +startMin +endMin +overlaps(o) bool }

    class BaseConstraint {
        <<abstract>>
        +code +nameFr +mode +weight +params
        +check(index, session) Violation[]
        +post(ctx: ModelContext)
    }
    class ConstraintRegistry { +all() +get(code) +configured(profile) }
    class Violation { +code +severity +penalty +entities +messageFr +suggestion }
    class IncrementalValidator { +load(version) +validateMove(move) MoveResult +heatmap(session) Cell[] +apply(move) }
    class SolverProblem {
        <<immutable>>
        +sessions
        +rooms
        +domains
        +config
    }
    class CpSatModelBuilder { +build(problem) Model }
    class SolverOrchestrator { +generate() +repair(move) +diagnose() }
    class ScoreReport { +total +byConstraint +byEntity }

    Establishment "1" o-- "*" Program
    Program "1" o-- "*" Promotion
    Promotion "1" *-- "1..*" StudentGroup
    Promotion --> TimeGrid
    TimeGrid "1" *-- "*" TimeSlot
    Promotion "1" o-- "*" PathwayLink
    Promotion "1" o-- "*" Module
    Module "1" *-- "*" SessionRequirement
    SessionRequirement "*" --> "1..*" StudentGroup : audience
    SessionRequirement "*" --> "1..*" Teacher
    SessionRequirement "*" --> "1..*" RoomType : accepte
    SessionRequirement "1" *-- "1..*" Session
    Room --> RoomType
    Room "1" o-- "*" ExternalReservation
    Teacher "1" *-- "*" TeacherUnavailability
    Teacher "1" *-- "*" TeacherPreference
    TimetableVersion "1" *-- "*" Assignment
    Assignment --> Session
    Assignment --> Room
    Assignment ..> Interval

    BaseConstraint <|-- H02_TeacherNoOverlap
    BaseConstraint <|-- H03_AudienceNoOverlap
    BaseConstraint <|-- H04_RoomNoOverlap
    BaseConstraint <|-- H13_PathwayNoOverlap
    BaseConstraint <|-- S04_TeacherModuleClustering
    BaseConstraint <|-- S06_TeacherPreferences
    ConstraintRegistry o-- BaseConstraint
    BaseConstraint ..> Violation
    IncrementalValidator --> ConstraintRegistry
    SolverOrchestrator --> CpSatModelBuilder
    CpSatModelBuilder --> ConstraintRegistry
    CpSatModelBuilder ..> SolverProblem
    SolverOrchestrator ..> ScoreReport
    SolverOrchestrator ..> TimetableVersion
```

## 3. Séquence — Génération

```mermaid
sequenceDiagram
    autonumber
    actor SA as Super admin
    participant UI as Frontend
    participant API as FastAPI
    participant JS as JobService
    participant PB as ProblemBuilder
    participant SO as SolverOrchestrator
    participant CP as CP-SAT
    participant DB as Base

    SA->>UI: Générer (S impair, profil Standard)
    UI->>API: POST /solver/jobs {kind: GENERATE}
    API->>JS: create_job()
    JS->>DB: INSERT solver_job(QUEUED)
    API-->>UI: 202 {job_id}
    UI->>API: GET /solver/jobs/{id}/events (SSE)
    JS->>PB: build(term, profile)
    PB->>DB: lecture du référentiel
    PB-->>JS: SolverProblem + pré-contrôles
    JS->>SO: run(problem)
    SO->>CP: Phase A (temps + capacité agrégée)
    CP-->>SO: solution callback (score, borne)
    SO-->>UI: event: progress
    SO->>CP: Phase B (affectation des salles)
    SO->>CP: Phase C (LNS amélioration)
    CP-->>SO: meilleure solution
    SO->>DB: INSERT timetable_version(DRAFT) + assignments
    SO->>DB: violation_snapshot (score détaillé)
    SO-->>UI: event: done {version_id, score}
    UI-->>SA: Grille + rapport
```

## 4. Séquence — Glisser-déposer validé en temps réel

```mermaid
sequenceDiagram
    actor SA as Super admin
    participant G as Grille (dnd-kit)
    participant C as Cache client
    participant API as /moves
    participant V as IncrementalValidator
    SA->>G: saisit « TD Algèbre 2 GI1 »
    G->>API: GET /versions/{v}/moves/heatmap?session=…
    API->>V: heatmap(session)
    V-->>API: [{day,slot,status,delta,reasons}]
    API-->>G: cellules colorées
    SA->>G: dépose sur Mardi 10:00
    G->>C: pré-contrôle local (conflits évidents)
    G->>API: POST /moves/validate {session, day, slot, room?}
    API->>V: validate_move()
    V-->>API: {hard:[], soft:[S04 +200], delta:+180, suggestedRooms:[…]}
    API-->>G: résultat (< 150 ms)
    alt aucune violation dure
        G->>API: POST /moves/apply
        API->>V: apply() + audit
    else conflit dur
        G-->>SA: Popover : Annuler · Réparer · Forcer
    end
```

## 5. États d'une version

```mermaid
stateDiagram-v2
    [*] --> DRAFT : génération / clone / import
    DRAFT --> SIMULATION : ouvrir en simulation
    SIMULATION --> DRAFT : enregistrer
    SIMULATION --> [*] : abandonner
    DRAFT --> PUBLISHED : publier (0 violation dure)
    PUBLISHED --> ARCHIVED : nouvelle publication
    PUBLISHED --> DRAFT : cloner pour modifier
    ARCHIVED --> [*]
```

## 6. États d'un job solveur

```mermaid
stateDiagram-v2
    [*] --> QUEUED
    QUEUED --> RUNNING
    RUNNING --> SUCCEEDED : solution trouvée
    RUNNING --> INFEASIBLE : prouvé impossible
    RUNNING --> FAILED : erreur
    RUNNING --> CANCELLED : annulation (meilleure solution conservée)
    INFEASIBLE --> [*]
    SUCCEEDED --> [*]
```

## 7. Composants

```mermaid
flowchart TB
    subgraph FE[Frontend React]
        P1[Pages : Dashboard · Données · Contraintes · Génération · Simulateur · Exports]
        DND[Grille dnd-kit + heatmap]
        Q[TanStack Query]
    end
    subgraph BE[Backend FastAPI]
        R[Routers /api/v1]
        S[Services applicatifs]
        DOM[Domaine : contraintes, validateur, grilles]
        SOL[Solveur : builder, phases, repair, diagnosis]
        IMP[Importers Excel / Pôle]
        EXP[Exporters Excel / PDF]
        JOB[JobRunner ProcessPool + SSE]
    end
    DB[(PostgreSQL / SQLite)]
    FE -- REST + SSE --> R
    R --> S --> DOM
    S --> JOB --> SOL --> DOM
    S --> IMP & EXP
    S --> DB
```

## 8. Déploiement

```mermaid
flowchart LR
    subgraph Web[Phase 1 — Web]
        N[Nginx / Caddy HTTPS] --> FEB[Frontend statique]
        N --> API2[Uvicorn FastAPI x2 workers]
        API2 --> PG[(PostgreSQL)]
    end
    subgraph Desk[Phase 2 — Desktop]
        TA[Tauri 2 shell] --> WV[WebView : même frontend]
        TA --> SC[Sidecar : backend PyInstaller]
        SC --> SQ[(SQLite fichier local)]
    end
```
