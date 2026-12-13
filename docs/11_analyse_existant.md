# 11 — Analyse de l'existant (emplois du temps réels 2026-2027)

Sources :
- **Annonce n° 62** du site FSAT (18/09/2026) : 19 liens Google Drive (PDF) pour 7 filières. Ils ont été lus un par un et retranscrits dans `data/emplois_fsat_2026_2027/raw_notes.txt`, puis normalisés dans `seances_observees_2026_2027.csv` (247 lignes, 16 promotions distinctes).
- **Tableau du pôle** `Tableau_de_bord_2026_2027 … Global` : `data/reference/`.

> ⚠️ La transcription a été faite à la lecture des PDF. Les noms propres (orthographe) et quelques salles de TP ne sont pas précisés dans les originaux. Relisez le CSV avant de l'utiliser comme données de production.

## 1. Correspondance fichiers ↔ promotions
| Lien annonce | Promotion réelle | Remarque |
|---|---|---|
| GI S1 / S3 / S5 | GI1, GI3, GI5 | |
| BBE S1 / S3 / S5 | BBE1, BBE3, BBE5 | |
| CACQ S1 = SIE S1 = EEIA S1 | **TC-PC1** (tronc commun SIE+CACQ+EEIA) | 3 liens, même emploi du temps |
| CACQ S3 = SIE S3 | **TC-CH3** (tronc commun chimie SIE+CACQ) | Le même fichier Drive est lié deux fois |
| EEIA S3 | **EEIA3** (« PC3 = EEIA ») | |
| CACQ S5, SIE S5, EEIA S5 | CACQ5, SIE5, EEIA5 | CACQ5 est marqué « provisoire » |
| BDIA S1 / S3 | BDIA1-TN, BDIA3 | Le CSV du pôle mentionne aussi une variante « TAM » (temps aménagé, samedi) |
| MACQ S1 / S3 | MACQ1, MACQ3-TN | **Autre grille horaire** : 8h30–10h15, 10h30–12h15, 14h30–16h15, 16h30–18h15 |

## 2. Constats qui orientent la conception

1. **Deux grilles horaires coexistent** (Licence et Master). Les conflits de salle doivent se calculer en minutes réelles → `time_grid` + intervalles (CLAUDE.md, principe 3).
2. **Les séances mutualisées sont fréquentes** : Anglais (5 promotions S5, Amphi 4, vendredi 14h), CMS (4 promotions S5, vendredi 16h), Français S3 (BBE3 + TC-CH3 + EEIA3), Mécanique et Thermodynamique (GI1 + TC-PC1, Amphi 2), Méthodologie du travail universitaire (BBE1 + TC-PC1), Chimie organique et Magnétisme (TC-CH3 + EEIA3), Télédétection (SIE5 + EEIA5). Le CSV du pôle les note aussi : `BBE3/TC-CH3/EEIA3`, `GI5/BBE5/CACQ 5/SIE5/EEIA5`. → `sharing_key` (H14).
3. **TD en demi-promotions en parallèle** (GI1 : Gr1+Gr2 en TD12 et Gr3+Gr4 en TD13 au même créneau, avec deux enseignants qui échangent au créneau suivant). → audiences par groupes atomiques (H03).
4. **Le regroupement enseignant/module est déjà pratiqué** : Pr. ENS007 donne TD Algèbre 2 lundi 8h et 10h ; Pr. ENS046 donne CM Algèbre 1 à 12h puis TD à 14h et 16h. → S04.
5. **Motif CM puis TD consécutifs** très fréquent (GI3 : chaque module a son CM 8–10 puis son TD 10–12). → S09.
6. **Rotation des TP** : GI1 TP Physique lundi 14h–18h (Gr1 à Gr4, semaines 1 à 4). → H15.
7. **TP de 4 h** (8h–12h ou 14h–18h, cases fusionnées). → `duration_slots = 2` (H10).
8. **Début différé** des TD et TP (« 2 à 3 semaines plus tard », « après avancement des cours magistraux »). → `start_week` (S17, calendrier).
9. **Salles non référencées dans le tableau du pôle** : « salle TP chimie », « salle 12 TP physique », « Salle Informatique 7 », TD 17 et TD 20 (Masters). → l'import doit signaler les salles inconnues et proposer de les créer.
10. **Réservations externes** : 75 cellules du tableau du pôle (codes `MD`, `LEA`, `CHAR`, `GEMD`, `TC-G`) bloquent des salles. Ce sont des données d'entrée dures (H04).

## 3. Contrôle automatique des règles sur l'existant
Script : `scripts/analyse_existant.py`. Résultat complet : `data/emplois_fsat_2026_2027/analyse_conflits_existant.txt`.

### 3.1 Chevauchements enseignant et salle
32 chevauchements « enseignant » et 32 « salle » détectés. Après analyse, la **quasi-totalité correspond à des séances mutualisées** (même module, même salle, même enseignant). Ce n'est pas une erreur, mais cela prouve qu'il faut modéliser la mutualisation explicitement. Cas qui méritent une vérification humaine :
- **Pr. ENS046** : TD Algèbre 1 GI1 mardi 14h et 16h *et* Technologie microbienne MACQ3 mardi 14h30–18h15. C'est probablement **deux enseignants homonymes** (A. ENS046 mathématiques, A. ENS046 biologie). → identifiant enseignant unique, jamais le nom seul.
- **Pr. ENS038** : TD Techniques d'analyse BBE3 mardi 8h *et* CM Métiers des laboratoires CACQ5 mardi 8h : **conflit réel** ou co-enseignant différent.
- **Pr. ENS035** : TD/TP Vision BDIA1 jeudi 14h–18h *et* Machine Learning 2 BDIA3 jeudi 14h et 16h : **conflit réel** probable (ou co-enseignant M. ENS024).
- **Salle Info 7 (GI5 jeudi 14h et 16h)** : deux TP de groupes différents dans la même salle au même créneau, à vérifier (alternance par semaine ?).
- **Amphi 4 mardi 10h** : TD Thermo BBE1 et CM Français TC-CH3, **conflit de salle réel**.

### 3.2 Règle S1↔S3 / S3↔S5 (H13)
| Lien | Paires de séances qui se chevauchent |
|---|---|
| GI1 ↔ GI3 | 12 |
| GI3 ↔ GI5 | 14 |
| BBE1 ↔ BBE3 | 20 |
| BBE3 ↔ BBE5 | 16 |
| TC-PC1 ↔ TC-CH3 | 16 |
| TC-PC1 ↔ EEIA3 | 18 |
| TC-CH3 ↔ CACQ5 | 17 |
| TC-CH3 ↔ SIE5 | 17 |
| EEIA3 ↔ EEIA5 | 17 |

**Conclusion** : la règle n'est pas respectée aujourd'hui, et elle **ne peut pas l'être en version stricte sur toutes les séances**. GI1 occupe 19 créneaux distincts et GI3 14, soit 33 > 30 créneaux par semaine. BBE1 et BBE3 occupent 20 créneaux chacun. D'où les choix suivants : H13 **souple par défaut**, portée paramétrable (`modules_with_debt`), et contrôle de borne avant de passer en dur.

### 3.3 Charge et créneaux sensibles
| Promotion | Créneaux occupés/sem. | 12–14 | Samedi matin | Samedi après-midi | Max créneaux/jour |
|---|---|---|---|---|---|
| GI1 | 19 | 3 | 1 | 1 | 4 |
| TC-PC1 | 24 | 3 | 1 | 1 | **5** |
| EEIA5 | 19 | 1 | 0 | 0 | **5** |
| BBE1 | 20 | 0 | 0 | 1 | 4 |
| BBE3 / EEIA3 / BDIA1 | 20 / 20 / 13 | 0 | 2 | 0 | 4 |
| Autres | 14–20 | 0 | 0–1 | 0 | 4 |

→ TC-PC1 et EEIA5 dépassent le maximum de 8 h par jour souhaité (5 créneaux, soit environ 10 h) : H08 l'aurait empêché. Le créneau 12–14 est utilisé 7 fois et le samedi après-midi 3 fois. S01 et S03 les réduiront.

## 4. Fichiers produits
| Fichier | Contenu |
|---|---|
| `raw_notes.txt` | Retranscription lisible des 19 PDF, promotion par promotion |
| `seances_observees_2026_2027.csv` | 247 séances normalisées (jour, début, fin, type, module, audience, salle, enseignant) |
| `liens_sources.csv` | URL Google Drive de chaque PDF |
| `analyse_conflits_existant.txt` | Rapport brut du contrôle automatique |
| `../reference/salles_pole.csv` | 35 salles du pôle (type déduit, salle d'examen) |
| `../reference/pole_occupations_long.csv` | 239 occupations normalisées (FSAT / EXTERNE) |
