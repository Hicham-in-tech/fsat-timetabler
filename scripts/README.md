# Scripts de préparation des données

Exécution depuis la racine du dossier (Python 3.10+, `openpyxl`) :

```bash
python scripts/parse_pole.py data/reference/pole_reservations_2026_2027_global.csv data/reference/pole_occupations_long.csv data/reference/salles_pole.csv
python scripts/notes_to_csv.py data/emplois_fsat_2026_2027/raw_notes.txt data/emplois_fsat_2026_2027/seances_observees_2026_2027.csv
python scripts/analyse_existant.py data/emplois_fsat_2026_2027/seances_observees_2026_2027.csv > data/emplois_fsat_2026_2027/analyse_conflits_existant.txt
python scripts/build_templates.py data/templates
```

| Script | Rôle | À porter dans l'app |
|---|---|---|
| `parse_pole.py` | Tableau du pôle → salles + occupations (FSAT / EXTERNE) | `backend/app/importers/pole_dashboard.py` |
| `notes_to_csv.py` | Retranscription → CSV normalisé | (outil ponctuel) |
| `analyse_existant.py` | Contrôle de règles sur un emploi du temps observé | Prototype du validateur et du rapport |
| `build_templates.py` | Génère le modèle Excel vierge et le modèle pré-rempli | `GET /imports/template` |
