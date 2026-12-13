# 02 — Catalogue des contraintes

Ce fichier définit **toutes** les contraintes. Chacune a un identifiant stable (`H..` pour dure, `S..` pour souple), une description métier, une formalisation, des paramètres et une valeur par défaut. Les valeurs par défaut sont chargées en base par le seed (`constraint_config`) et restent modifiables depuis l'UI.

## 0. Notations

- `S` : ensemble des séances à placer. Pour `s ∈ S` : `dur(s)` en nombre de créneaux, `aud(s)` = ensemble de groupes atomiques, `T(s)` = enseignants, `R(s)` = salles compatibles, `mod(s)` = module, `kind(s)` ∈ {CM, TD, TP, CM/TD, …}.
- `D` = {MON…SAT}. Une grille `g` a des créneaux `k = 1..K_g` ; `start(g,k)` et `end(g,k)` sont en minutes.
- `x[s,d,k] ∈ {0,1}` : la séance `s` commence au créneau `k` du jour `d`.
- `y[s,r] ∈ {0,1}` : la séance `s` a la salle `r`.
- `occ(s,d,k)` : la séance occupe-t-elle le créneau `(d,k)` ? = somme de `x[s,d,k']` pour `k' ∈ [k-dur(s)+1, k]`.
- **Groupe atomique** : un groupe qu'on ne subdivise plus. L'audience « Promo GI1 » se développe en {GI1-G1, GI1-G2, GI1-G3, GI1-G4}. Deux audiences sont en conflit si leurs ensembles de groupes atomiques se recoupent.
- **Pénalité** : chaque contrainte souple `c` ajoute `w_c × Σ violations_c` à l'objectif à minimiser. Les poids sont des entiers.

Priorités recommandées : les poids sont échelonnés par **paliers** (×10). Une violation de palier élevé n'est jamais « compensée » par des gains de palier bas.

| Palier | Poids typique | Usage |
|---|---|---|
| P1 critique | 10 000 | Contraintes dures assouplies en mode « secours » |
| P2 forte | 1 000 | Règles pédagogiques fortes (S1↔S3, samedi après-midi) |
| P3 importante | 100 | Confort enseignants (regroupement, jours préférés anciens) |
| P4 confort | 10 | Trous, stabilité des salles |
| P5 fine | 1 | Départage |

---

## 1. Contraintes DURES

### H01 — Chaque séance est placée exactement une fois
`Σ_{d,k} x[s,d,k] = 1` et `Σ_r y[s,r] = 1` pour toute séance active.
*Paramètre* : `allow_unassigned` (faux par défaut). En mode secours, une séance peut rester non placée avec une pénalité P1, ce qui permet de livrer une solution partielle et d'expliquer ce qui manque.

### H02 — Pas de chevauchement enseignant
Un enseignant ne fait qu'une séance à la fois : `Σ_{s : e ∈ T(s)} occ(s,d,k) ≤ 1`.
**Exception : la séance mutualisée.** Une seule séance a plusieurs promotions dans son audience. Elle n'est pas en conflit avec elle-même. C'est le modèle (une séance, une audience multiple) qui gère ce cas, pas une exception à la règle.

### H03 — Pas de chevauchement d'audience
Pour tout groupe atomique `a` : `Σ_{s : a ∈ aud(s)} occ(s,d,k) ≤ 1`.
Conséquence : un CM de promotion bloque tous ses groupes. Deux TD sur des groupes disjoints (Gr1+Gr2 et Gr3+Gr4) peuvent être simultanés.

### H04 — Pas de chevauchement de salle (FSAT + pôle)
Pour toute salle `r` : `Σ_s occ(s,d,k)·y[s,r] ≤ 1 − ext(r,d,k)`, où `ext(r,d,k) = 1` si une `ExternalReservation` couvre ce créneau.
Le calcul se fait en **minutes réelles** : une séance Master 8h30–10h15 entre en conflit avec une séance Licence 10h00–11h45 dans la même salle.

### H05 — Disponibilité des salles
Une salle peut n'être disponible que sur certains jours ou plages (`RoomAvailability`). En dehors, le placement est interdit.

### H06 — Compatibilité salle ↔ séance
`y[s,r] = 0` si l'une de ces conditions est vraie :
- le type de salle ne fait pas partie des types acceptés par le besoin (ex. TP info → `SALLE_INFO`) ;
- la capacité est inférieure à l'effectif de l'audience × (1 − `tolérance_capacité`, 0 % par défaut) ;
- un équipement requis manque (vidéoprojecteur, paillasses, PC…) ;
- une salle est imposée (`fixed_room`) et ce n'est pas celle-ci.

Cette contrainte se traite par **réduction de domaine** avant la résolution, pas par contrainte.

### H07 — Indisponibilités des enseignants
`x[s,d,k] = 0` si un enseignant de `T(s)` est indisponible sur une partie de l'intervalle. C'est aussi une réduction de domaine. Les indisponibilités sont dures. Les préférences relèvent de S06.

### H08 — Charge journalière maximale d'une promotion
Pour tout groupe atomique `a` et jour `d` : `Σ_k occ_a(d,k) ≤ max_slots_per_day` (**4 par défaut**, soit environ 8 h).
*Paramètre* : `max_slots_per_day` (4), surchargeable par promotion.

### H09 — Pause obligatoire
Pas plus de `max_consecutive_slots` créneaux consécutifs pour un groupe (**3 par défaut**). Avec la grille Licence, 8-10, 10-12, 12-14 puis 14-16 serait refusé : la journée « 8h à 18h sans pause » est interdite.

### H10 — Séances multi-créneaux contiguës
Une séance de durée `dur(s) > 1` (ex. TP 4 h = 2 créneaux) occupe des créneaux consécutifs d'**une même demi-journée** : on ne traverse pas 12h–14h si ce créneau est désactivé, ni la coupure matin/après-midi. C'est une réduction de domaine sur les créneaux de début autorisés.

### H11 — Créneaux interdits globaux
Liste paramétrable de créneaux bloqués pour tout ou partie de l'établissement : réunions, prière du vendredi, et samedi après-midi **si** l'option `saturday_afternoon_mode = forbidden` est choisie (par défaut : `penalized`, voir S03).

### H12 — Séances verrouillées
`x[s,d*,k*] = 1` et `y[s,r*] = 1` pour toute séance épinglée dans la version de travail.

### H13 — Non-chevauchement des promotions liées (S1↔S3, S3↔S5, S2↔S4, S4↔S6)
**Règle métier FSAT.** Des étudiants de S3 doivent encore valider des modules de S1 (et ceux de S5 des modules de S3). Pour qu'ils puissent assister aux deux, les séances de deux promotions **consécutives d'un même parcours** ne se chevauchent pas. S1 et S5 peuvent être simultanés (pas de lien direct). Même logique pour S2/S4/S6.

Formalisation : pour tout lien de parcours `(P → Q)` et tout créneau `(d,k)` : `busy_P(d,k) + busy_Q(d,k) ≤ 1`, où `busy_P(d,k) = max_{s ∈ P} occ(s,d,k)`.

Les liens viennent de la table `PathwayLink` (GI1→GI3, GI3→GI5, BBE1→BBE3, BBE3→BBE5, TC-PC1→TC-CH3, TC-PC1→EEIA3, TC-CH3→CACQ5, TC-CH3→SIE5, EEIA3→EEIA5, et l'équivalent pour les semestres pairs).

**Paramètres :**
- `mode` : `hard` | `soft` (**`soft` avec poids P2 par défaut**, voir l'avertissement ci-dessous) ;
- `scope` : `all_sessions` | `cm_only` | `modules_with_debt` (seuls les modules marqués « avec étudiants en dette », champ `Module.has_repeaters`). Par défaut : `all_sessions` ;
- `pairs` : dérivé automatiquement de `PathwayLink`, ou saisi à la main.

> ⚠️ **Contrôle de faisabilité obligatoire avant de passer en `hard`.** La grille Licence offre 6 jours × 5 créneaux = 30 créneaux, dont 26 « confortables » (sans 12–14 ni samedi après-midi). Dans l'existant, GI1 occupe 19 créneaux distincts et GI3 14, soit 33 > 30. BBE1 + BBE3 = 40. En `all_sessions + hard`, le problème est **mathématiquement impossible**. L'application doit calculer cette borne (`occupied_slots(P) + occupied_slots(Q) ≤ available_slots`) et **avertir** dans l'écran de configuration. Les options réalistes sont : `soft` avec un poids fort, ou `hard` avec `scope = modules_with_debt`.

### H14 — Séances mutualisées
Une séance dont l'audience contient plusieurs promotions est **une seule** séance : même créneau, même salle, même enseignant. Ce n'est pas une contrainte à poster : c'est garanti par la structure. On le documente ici pour que personne ne modélise l'Anglais S5 comme 5 séances séparées.

### H15 — Rotation des TP
Une séance de rotation (Gr1 semaine 1, Gr2 semaine 2…) est une seule séance hebdomadaire.
- `rotation_blocks_promo = true` (par défaut) : l'audience est la promotion entière, qui reste bloquée pendant le créneau. C'est le cas observé pour GI1 TP Physique le lundi de 14h à 18h.
- `false` : seuls les groupes du cycle sont bloqués à tour de rôle. Option avancée, l'audience change selon la semaine.

### H16 — Ordre minimal CM avant TD *(désactivée par défaut)*
Si elle est activée en mode dur : la séance CM d'un module a lieu, dans la semaine, avant ses TD et TP.

---

## 2. Contraintes SOUPLES

### S01 — Éviter le créneau 12h–14h
Pénalité par séance placée sur ce créneau : `w = 300` (P3). Pénalité supplémentaire si une promotion l'utilise plus de `max_midday_per_week` fois (1 par défaut) : `w_excess = 2000` par usage excédentaire.
*Le créneau reste autorisé, mais il est exceptionnel.*

### S02 — Samedi matin
Pénalité par séance le samedi matin : `w = 150`.

### S03 — Samedi après-midi
`saturday_afternoon_mode` ∈ {`allowed`, `penalized` (défaut), `forbidden`}. En mode `penalized` : `w = 3000` par séance (P2, au-dessus de S01).

### S04 — Regroupement des séances d'un même module pour un enseignant ★
**Règle FSAT.** Quand un enseignant donne **le même module** à plusieurs audiences (ex. TD Algèbre 2 Gr1+Gr2 puis Gr3+Gr4, ou CMS pour GI5/CACQ5/SIE5/EEIA5 si ce n'est pas mutualisé), ses séances de ce module sont :
1. le **même jour** (pénalité `w_day = 200` par jour supplémentaire au-delà du minimum nécessaire) ;
2. **consécutives** (8-10 puis 10-12, ou 14-16 puis 16-18). Bonus, c'est-à-dire pénalité négative compensée, pour chaque paire consécutive ; pénalité `w_gap = 80` par trou entre deux séances du même module dans la journée ;
3. à défaut, sur **2 jours maximum** (`max_days_per_teacher_module = 2`, pénalité `w_extra_day = 500` au-delà).

Formalisation : pour chaque couple (enseignant `e`, module `m`), `dayUsed[e,m,d] = OR_s x[s,d,·]` ; pénalité `Σ_d dayUsed − ⌈n_séances / max_par_jour⌉`. Les variables `consec[s1,s2,d,k]` sont créées seulement pour les paires (e,m) concernées, pour limiter la taille du modèle.

### S05 — Compacité de l'enseignant (jours de présence)
Minimiser le nombre de jours où l'enseignant vient : `w = 60 × jours_présents`. Pénaliser les trous dans sa journée : `w = 20` par créneau vide entre deux séances.

### S06 — Préférences et priorités des enseignants ★
Chaque enseignant a un **niveau de priorité** `priority ∈ {1..5}`. Il est calculé par défaut à partir de l'**ancienneté** (`seniority_years`) et peut être fixé à la main. Il peut déclarer :
- des **jours préférés** (ex. « vendredi et samedi uniquement si possible ») ;
- des **créneaux préférés ou à éviter**.

Pénalité = `w_base (40) × multiplicateur(priority)` pour chaque séance placée hors préférence. Multiplicateurs : 1 → ×1, 2 → ×2, 3 → ×4, 4 → ×8, 5 → ×16.
Un enseignant de priorité 5 avec « jours souhaités : vendredi, samedi » est donc servi en premier, sans rendre ce souhait dur.
*Option* : `preferred_days_strict = true`, qui transforme la préférence en indisponibilité (H07) pour cet enseignant.

### S07 — Trous dans la journée d'une promotion
Pénalité `w = 50` par créneau vide encadré par deux séances le même jour (en ignorant le 12–14 s'il sert de pause).

### S08 — Demi-journées pleines et pas de séance isolée
Pénalité `w = 40` pour une demi-journée qui ne contient qu'une seule séance. Un étudiant ne doit pas venir pour 1h45.

### S09 — CM et TD du même module enchaînés
Bonus si le CM et un TD du même module sont le même jour et consécutifs (ex. CM 8-10 puis TD 10-12, motif très fréquent dans l'existant). Pénalité `w = 30` sinon.

### S10 — Répartition hebdomadaire d'un module
Pas plus de `max_sessions_per_module_per_day` (2) séances du même module par jour pour une audience : `w = 100` par excès. Équilibre la semaine.

### S11 — Stabilité des salles
Une promotion utilise peu de salles différentes (`w = 15` par salle distincte au-delà de 3). Les séances d'un même module ont lieu dans la même salle (`w = 10`).

### S12 — Adéquation de la taille de salle
Pénalité proportionnelle à la capacité gaspillée : `w = 1 × ⌊(cap − effectif)/10⌋`. Un TD de 30 étudiants ne doit pas occuper un amphi si une salle TD est libre.

### S13 — Équilibre de charge sur la semaine
Pénalité `w = 25 × (max_jour − min_jour_actif)` sur le nombre de créneaux par jour, pour chaque promotion.

### S14 — Perturbation minimale (réparation / ré-optimisation)
Quand on part d'une version de référence : pénalité `w_move = 500` par séance qui change de jour ou d'heure, `w_room = 50` par changement de salle. Active seulement en mode « réparer » ou « ré-optimiser ».

### S15 — Enseignant : pas plus de 3 séances consécutives
`w = 100` par séance au-delà de 3 consécutives.

### S16 — Fin de journée pour le S1 *(désactivée par défaut)*
Légère pénalité (`w = 5`) pour le créneau 16h–18h des promotions S1.

### S17 — Date de début différée *(informative)*
Les TD et TP qui commencent en semaine N (ex. « les TD commencent 2 à 3 semaines plus tard ») n'influencent pas le placement hebdomadaire. On les stocke (`start_week`) pour le calendrier et l'export.

---

## 3. Paramètres globaux (table `solver_settings`)

| Clé | Défaut | Description |
|---|---|---|
| `time_limit_seconds` | 90 | Temps maximal de résolution |
| `num_workers` | 8 | Threads CP-SAT |
| `random_seed` | 42 | Reproductibilité |
| `optimality_gap` | 0.01 | Arrêt si l'écart relatif est sous ce seuil |
| `lns_rounds` | 20 | Nombre de tours d'amélioration LNS (phase C) |
| `relax_mode` | `none` | `none` \| `unassigned_allowed` (secours) |
| `saturday_afternoon_mode` | `penalized` | voir S03 |
| `midday_slot_enabled` | `true` | Créneau 12–14 activé (sinon c'est une pause, H10) |

## 4. Messages de violation (exemples à reproduire)

| Code | Message |
|---|---|
| H02 | « Pr. ENS007 a déjà *CM Algèbre 2 (GI1)* le vendredi 08:00–09:45. » |
| H03 | « Le groupe GI1-Gr3 a déjà *TD Analyse 1* sur ce créneau. » |
| H04 | « Amphi 2 est réservé par un autre établissement du pôle (CHAR1) le lundi 08:00–10:00. » |
| H13 | « GI3 a cours sur ce créneau : des étudiants de GI3 qui doivent encore des modules de GI1 ne pourraient pas assister aux deux. » |
| S04 | « Pr. ENS007 donne *Algèbre 2* sur 3 jours ; on pourrait regrouper sur le lundi (08:00 et 10:00). » |

## 5. Ajouter une contrainte

1. Créer `backend/app/domain/constraints/s18_my_rule.py` qui hérite de `BaseConstraint` (`code`, `name_fr`, `description_fr`, `default_mode`, `default_weight`, `params_schema` Pydantic, `check()`, `post()`).
2. L'enregistrer avec le décorateur `@register_constraint`.
3. Ajouter la ligne de seed et 3 tests minimum (+ test différentiel validateur ↔ solveur).
4. Elle apparaît automatiquement dans l'écran « Contraintes ».
