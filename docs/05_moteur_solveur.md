# 05 — Moteur de résolution (CSP / COP)

## 1. Choix de l'approche

L'emploi du temps universitaire (*University Course Timetabling*) est un problème **NP-difficile**. On le modélise en **CSP** (satisfaire les contraintes dures) étendu en **COP** (minimiser une somme pondérée de pénalités souples).

| Approche | Forces | Faiblesses | Verdict |
|---|---|---|---|
| Heuristiques manuelles / gloutonnes | Simples | Aucune garantie, se bloquent vite | ❌ |
| Métaheuristiques seules (recuit simulé, tabou, génétique) | Rapides sur des instances énormes | Pas de preuve d'infaisabilité, réglages délicats | Complément |
| Timefold Solver (ex-OptaPlanner) | Très bon en recherche locale, *constraint streams* | Java/Kotlin. La version Python est nettement plus lente que Java (doc officielle) | Alternative crédible si le backend passe en Java |
| MIP (Gurobi/HiGHS) | Exact, très utilisé en recherche ITC-2019 | Modèle linéaire lourd pour les « OU » logiques | Possible |
| MaxSAT | Excellent sur les instances ITC | Encodage bas niveau, peu d'outillage Python | Possible |
| **CP-SAT (OR-Tools)** | Combine SAT, propagation CP et LNS ; parallèle ; gratuit ; Python natif ; preuve d'optimalité ou d'infaisabilité ; noyau d'infaisabilité via les *assumptions* | Mémoire si le modèle est mal réduit | ✅ **Retenu** |

Le vainqueur de l'ITC-2019 utilisait une matheuristique MIP de type *fix-and-optimize*. Le principe retenu ici est le même : **résoudre exactement des sous-problèmes et améliorer par voisinages (LNS)**, avec CP-SAT comme moteur.

Taille FSAT : environ 250 séances, 30 créneaux, 35 à 40 salles. Après réduction des domaines (types de salle, indisponibilités, réservations externes), chaque séance garde au plus 30 positions temporelles et 3 à 15 salles. C'est une taille confortable pour CP-SAT.

## 2. Pipeline

```
ProblemBuilder ──► Pré-contrôles ──► Phase A (temps) ──► Phase B (salles) ──► Phase C (LNS global) ──► Rapport
                         │                  │ infaisable
                         ▼                  ▼
                   Avertissements      Diagnostic (noyau minimal)
```

### 2.1 ProblemBuilder
Charge la BDD et produit un `SolverProblem` immuable (dataclasses gelées) :
- **expansion des séances** : besoins × `sessions_per_week`, puis fusion par `sharing_key` en séances mutualisées ;
- **groupes atomiques** et audiences en bitsets (entiers Python) pour tester les recoupements en O(1) ;
- **domaine temporel** `Dt(s)` = créneaux de début valides (H07, H10, H11, jours ouverts, grille de la promotion) ;
- **domaine salle** `Dr(s)` (H05, H06) ;
- **occupation externe** `ext[r]` = intervalles bloqués.

### 2.2 Pré-contrôles (rapides, explicables)
1. `Dt(s) = ∅` ou `Dr(s) = ∅` → erreur « Séance X impossible : aucun créneau / aucune salle ».
2. **Capacité par type de salle** : pour chaque type et créneau, `nb séances exigeant ce type ≤ nb salles libres de ce type`, en borne agrégée sur la semaine.
3. **Charge enseignant** : `Σ dur(s) ≤ créneaux disponibles`.
4. **Charge promotion** : `Σ dur(s) ≤ jours × max_slots_per_day`.
5. **H13 en dur** : `slots(P) + slots(Q) ≤ créneaux disponibles` (voir l'avertissement dans le catalogue).

### 2.3 Phase A — affectation temporelle (CP-SAT)
Variables : `x[s,d,k]` booléennes pour `(d,k) ∈ Dt(s)`, avec `AddExactlyOne`.
Contraintes dures :
- H02, H03 : `AddAtMostOne` sur les `occ` de chaque (enseignant | groupe atomique, d, k). On utilise des littéraux `occ` réutilisés (`occ[s,d,k]` = OR des départs couvrants) ;
- H04 agrégé : pour chaque **classe de salles** (type + seuil de capacité), `Σ_s∈classe occ(s,d,k) ≤ salles_libres(classe,d,k)`. Les classes sont **emboîtées** (une salle de 60 places sert aussi les séances de 30) pour respecter la condition de Hall et garantir que la phase B trouve une solution ;
- H08, H09, H13, H11, H12 ;
- les séances avec `fixed_room` réservent directement leur salle (contrainte exacte).

Objectif : toutes les pénalités souples **temporelles** (S01–S10, S13, S15, S16).

### 2.4 Phase B — affectation des salles
Les horaires sont fixés. Pour chaque créneau `(d,k)`, c'est un problème d'affectation biparti séances ↔ salles libres. On le résout avec CP-SAT : `y[s,r]`, `AddExactlyOne`, `AddAtMostOne` par salle et par créneau, plus les variables de séances multi-créneaux. Objectif : S11 (stabilité), S12 (taille).
Si la phase B échoue (rare, à cause de l'emboîtement imparfait), on ajoute une coupe « no-good » à la phase A et on itère (max. 5 fois).

### 2.5 Phase C — amélioration LNS globale
Le modèle complet `x` + `y` est construit sur un **voisinage** à chaque tour :
- *voisinage promotion* : libérer 1 à 3 promotions liées (même parcours) ;
- *voisinage enseignant* : libérer toutes les séances de 2 à 4 enseignants ;
- *voisinage jour* : libérer 2 jours entiers ;
- *voisinage pire contrainte* : libérer les séances impliquées dans les plus fortes pénalités.

Les variables hors voisinage sont fixées, on donne un *hint* = solution courante, on accepte si le score s'améliore. Arrêt après `lns_rounds` tours ou à la limite de temps.

### 2.6 Mode monolithique
Si le nombre de séances est inférieur à 120 ou si l'option `monolithic = true` est active, on construit directement le modèle complet `x[s,d,k]`, `y[s,r]` avec les littéraux de conjonction `z[s,d,k,r]` limités aux paires valides. Utile pour vérifier la qualité de la décomposition dans les tests.

## 3. Réparation à perturbation minimale (simulateur)
Entrée : version courante V et déplacement forcé m (la séance s va en (d,k,r)).
1. Fixer `s` sur (d,k,r) (H12).
2. Voisinage = séances en conflit avec m + séances des mêmes enseignants, groupes et salles le même jour + séances liées par H13. On l'élargit par anneaux (1, 2, 3) si c'est infaisable.
3. Objectif = S14 (déplacements ×500, changements de salle ×50) + pénalités souples normales.
4. Limite : 5 s. Le résultat est présenté sous forme de **diff** à accepter.

## 4. Diagnostic d'infaisabilité
1. Chaque famille de contraintes dures « assouplissable » (H08 par promotion, H13 par lien, H07 par enseignant, H04-externe par salle, H11…) est conditionnée par un littéral `assume_i` (`OnlyEnforceIf`).
2. `model.AddAssumptions([...])`, puis résolution. Si c'est INFEASIBLE, `solver.SufficientAssumptionsForInfeasibility()` donne un sous-ensemble de familles en conflit.
3. Minimisation (*deletion filter*) pour obtenir un noyau minimal.
4. Traduction en français, par exemple : « Impossible : GI1 et GI3 (lien S1→S3, mode dur) demandent 33 créneaux distincts pour 30 disponibles. Actions : passer H13 en souple, limiter H13 aux modules avec redoublants, ou autoriser le samedi après-midi. »

## 5. Rapport de score
Pour chaque contrainte : nombre de violations, pénalité totale, top 10 des entités concernées, avec un lien « Afficher dans la grille ». Ce sont les mêmes fonctions `check()` que le validateur, donc le rapport est **identique** à ce que montre le simulateur.

## 6. Squelette de code (indicatif)

```python
# solver/cpsat_model.py
from ortools.sat.python import cp_model

class ModelContext:
    def __init__(self, problem: SolverProblem, config: ConstraintConfigSet):
        self.p, self.cfg = problem, config
        self.m = cp_model.CpModel()
        self.x = {}            # (s,d,k) -> BoolVar
        self.occ = {}          # (s,d,k) -> BoolVar  (occupe le créneau)
        self.penalties = []    # list[(LinearExpr, weight, constraint_code)]

    def build_time_vars(self):
        for s in self.p.sessions:
            starts = []
            for (d, k) in self.p.time_domain[s.id]:
                v = self.m.NewBoolVar(f"x_{s.id}_{d}_{k}")
                self.x[s.id, d, k] = v
                starts.append(v)
            self.m.AddExactlyOne(starts)
        # occ = OR des départs couvrant (d,k)
        for s in self.p.sessions:
            for d, k in self.p.covered_slots(s):
                covering = [self.x[s.id, d, k0] for k0 in self.p.starts_covering(s, d, k)]
                o = self.m.NewBoolVar(f"occ_{s.id}_{d}_{k}")
                self.m.AddMaxEquality(o, covering)  # exactement 1 départ actif, donc OR = somme
                self.occ[s.id, d, k] = o

    def add_penalty(self, expr, weight: int, code: str):
        self.penalties.append((expr, weight, code))

    def objective(self):
        self.m.Minimize(sum(w * e for e, w, _ in self.penalties))

# domain/constraints/h02_teacher_no_overlap.py
@register_constraint
class H02TeacherNoOverlap(BaseConstraint):
    code, name_fr, default_mode = "H02", "Pas de chevauchement enseignant", Mode.HARD
    def post(self, ctx: ModelContext):
        for t, sessions in ctx.p.sessions_by_teacher.items():
            for d, k in ctx.p.all_slots:
                lits = [ctx.occ[s, d, k] for s in sessions if (s, d, k) in ctx.occ]
                if len(lits) > 1:
                    ctx.m.AddAtMostOne(lits)
    def check(self, idx, a) -> list[Violation]:
        return [Violation.hard("H02", f"{t.display} a déjà {o.label} {o.when_fr}.", entities=[...])
                for t in a.teachers for o in idx.by_teacher[t.id][a.day].overlapping(a.interval)
                if o.session_id != a.session_id]
```

Callback de progression : sous-classe de `cp_model.CpSolverSolutionCallback` qui publie `{objective, best_bound, wall_time, solutions}` dans la file du job (lue par l'endpoint SSE), avec une limite de 1 évènement toutes les 0,5 s.

## 7. Tests du moteur
- **Instances jouets** (3 promotions, 5 salles), avec un optimum connu à la main.
- **Différentiel** : pour 50 graines aléatoires, toute solution du solveur passe le validateur avec 0 violation dure.
- **Propriétés (hypothesis)** : appliquer puis annuler un déplacement revient exactement à l'état initial du validateur.
- **Régression FSAT** : le jeu réel 2026-2027 donne 0 violation dure en moins de 120 s. On suit le score dans `benchmarks/` pour éviter les régressions.
- **Infaisabilité** : le cas GI1 + GI3 avec H13 dur doit renvoyer le noyau {H13(GI1→GI3)}.
