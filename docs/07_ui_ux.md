# 07 — Interface et expérience utilisateur

## 1. Direction artistique
Inspiration : les tableaux de bord SaaS modernes (Linear, Vercel, Notion Calendar, Cron). L'interface est **dense mais aérée**, précise, sans décoration gratuite.

| Élément | Choix |
|---|---|
| Typographie | **Inter** (UI), **JetBrains Mono** (codes, heures) ; **Noto Sans Arabic** pour l'arabe (RTL prévu) |
| Fond | Clair : `#FAFAF9` ; sombre : `#0B0D12`. Cartes : blanc / `#12151C`, bordure 1 px `#E7E5E4` / `#1F2430` |
| Couleur primaire | Indigo `#4F46E5` (actions) |
| Sémantique | Valide `#16A34A`, Avertissement `#F59E0B`, Conflit `#DC2626`, Info `#0EA5E9` |
| Couleur par filière | GI indigo, BBE vert, CACQ ambre, SIE cyan, EEIA orange, BDIA violet, MACQ rose, tronc commun ardoise. Paramétrable (`program.color_hex`) |
| Type de séance | CM : aplat de la couleur filière à 15 %. TD : bordure gauche 3 px. TP : motif hachuré léger |
| Rayon / ombres | 10 px ; ombre très douce sur les éléments en survol ou saisis |
| Animations | Framer Motion, 150–200 ms, pas de rebond |
| Composants | shadcn/ui (Dialog, Sheet, Command, Tabs, Toast, Tooltip, DataTable) |

Palette de commandes **⌘K** : rechercher une promotion, un enseignant ou une salle, aller à une page, lancer une génération.

## 2. Plan des pages

```
/login
/                      Tableau de bord
/data                  Référentiel (onglets : Filières · Promotions · Groupes · Enseignants · Salles · Modules · Besoins · Réservations pôle)
/import                Assistant d'import (4 étapes)
/constraints           Contraintes & profils
/generate              Génération (configuration + suivi en direct + historique des jobs)
/versions              Versions (liste, comparer, publier, cloner)
/simulator/:versionId  ★ Simulateur
/exports               Centre d'export
/settings              Établissement, années, grilles, utilisateurs
```

### 2.1 Tableau de bord
- Rangée de **KPI** : séances placées / total ; conflits durs (pastille rouge si > 0) ; score souple ; taux d'occupation FSAT des salles ; créneaux 12–14 utilisés ; séances le samedi.
- **Carte de chaleur d'occupation** salles × (jour, créneau), avec FSAT et externe dans des teintes distinctes.
- **Charge enseignants** : barres horizontales triées, avec ligne de seuil.
- **Top 5 des pénalités** (contrainte → nombre, cliquable vers le simulateur filtré).
- **Statut des promotions** : petite grille miniature par promotion (sparkline de la semaine).
- Activité récente (audit) et derniers jobs.

### 2.2 Assistant d'import
Étape 1 : déposer le fichier (zone glisser-déposer, ou télécharger le modèle). Étape 2 : analyse (barre de progression). Étape 3 : rapport, avec un tableau filtrable des erreurs et avertissements, une cellule fautive en surbrillance et une suggestion. Étape 4 : aperçu des différences (+ / ~ / − par entité) puis validation.

### 2.3 Contraintes
Liste en cartes, groupées *Dures* / *Souples*. Chaque carte : code, nom, description, interrupteur actif, sélecteur Dur/Souple (si autorisé), curseur de poids **logarithmique** (1 → 10 000) avec le palier P1…P5 affiché, et les paramètres sous forme de formulaire généré depuis le JSON Schema. Une alerte en ligne s'affiche si un pré-contrôle détecte une impossibilité (ex. H13 dur).

### 2.4 Génération
Formulaire : semestre, promotions (multi-sélection), profil, temps limite, partir de la version X (warm start), verrouiller les séances épinglées. Suivi en direct : courbe score/borne en fonction du temps (Recharts), compteur de solutions, phase en cours (A/B/C), bouton *Arrêter et garder la meilleure*. À la fin : carte résultat avec les actions *Ouvrir dans le simulateur* et *Comparer*.

### 2.5 ★ Simulateur (page centrale)

Disposition sur 3 colonnes :
```
┌───────────────┬──────────────────────────────────────────────┬──────────────────┐
│ Explorateur   │  Barre : [Vue: Promotion ▾] [GI3 ▾] [Sem.]   │ Inspecteur       │
│ ─ Promotions  │  Annuler ↶  Rétablir ↷  Score 1 240 (−60)    │ Séance sélection.│
│ ─ Enseignants │ ┌────┬────────┬────────┬──────┬───────┬─────┐│ ─ Module, type   │
│ ─ Salles      │ │    │08–09:45│10–11:45│12–14 │14–15:45│16–… ││ ─ Audience       │
│ Non placées(3)│ │Lun │ [CM…]  │ [TD…]  │░░░░░░│        │     ││ ─ Enseignant(s)  │
│  ▢ TD M233    │ │Mar │        │        │      │        │     ││ ─ Salle ▾ (suggestions)
│               │ │…   │        │        │      │        │     ││ ─ 🔒 Verrouiller │
│ Conflits (0)  │ └────┴────────┴────────┴──────┴───────┴─────┘│ Violations       │
│ Avertiss. (7) │  Légende · vue superposée « promotions liées »│ Suggestions top 5│
└───────────────┴──────────────────────────────────────────────┴──────────────────┘
```
Fonctions clés :
1. **Vues** : par promotion, par enseignant, par salle, et **multi-promotions** (colonnes côte à côte, ex. GI1 | GI3 | GI5 pour voir H13).
2. **Pendant le glisser** (dnd-kit `onDragStart`) : appel `heatmap` (avec cache) qui colore chaque cellule de destination :
   - 🟩 vert : aucune violation, delta ≤ 0 ;
   - 🟨 orange : valide mais dégrade (delta affiché en badge `+120`) ;
   - 🟥 rouge : conflit dur. L'infobulle indique la raison (« Pr. ENS070 occupé », « Amphi 5 réservé CHAR3 ») ;
   - ⬛ gris : hors domaine (enseignant indisponible, grille différente).
3. **Au dépôt** : animation de placement, toast résumé (« Déplacé — score +40 : S04 regroupement »). En cas de conflit dur : popover *Annuler* · *Réparer automatiquement* · *Forcer (conserver en conflit)*. Une séance forcée a une bordure rouge pulsante et bloque la publication.
4. **Changement de salle** : la liste déroulante trie les salles libres par adéquation (capacité, stabilité) et grise les salles occupées avec la raison.
5. **Déplacer de ±2 h ou changer de jour au clavier** : flèches sur la séance sélectionnée (↑ ↓ = créneau, ← → = jour). La validation reste la même.
6. **Réparation** : panneau de diff (« 3 séances déplacées : … ») avec *Accepter* / *Refuser*.
7. **Annuler/rétablir** illimité (pile de commandes côté client, synchronisée avec le serveur).
8. **Comparer** : superposer la version de référence en fantôme (contours en pointillés).
9. Indicateur permanent dans la barre : `0 conflit · 7 avertissements · score 1 240`.

### 2.6 Versions
Tableau : nom, statut (badge), score, conflits, auteur, date. Actions : ouvrir, cloner, comparer (sélection de 2 versions, puis vue diff par promotion), publier (vérification bloquante), archiver.

### 2.7 Centre d'export
Étape 1 : choisir le format (PDF / Excel, cartes visuelles). Étape 2 : choisir le périmètre (promotions, enseignants, salles, tableau du pôle, calendrier, rapport ; cases à cocher avec « tout sélectionner »). Étape 3 : version source. Aperçu de la 1re page, puis *Télécharger* (fichier unique ou ZIP).

## 3. Règles d'ergonomie
- Toute action destructrice : confirmation par dialogue, puis toast avec *Annuler* pendant 8 s.
- États vides illustrés, avec l'action suivante (« Aucune donnée — Importer un fichier Excel »).
- Squelettes de chargement, jamais d'écran blanc.
- Raccourcis : `⌘K`, `⌘Z`, `⇧⌘Z`, `G` (générer), `E` (exporter), `/` (rechercher).
- Accessibilité : contrastes AA, focus visibles, ne jamais coder une information par la couleur seule (icône + texte).
