"""Sheets and columns of the import workbook, and generation of the blank template."""

from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

# (header, description). A trailing * marks a mandatory column.
SHEETS: dict[str, list[tuple[str, str]]] = {
    "Parametres": [("cle*", "Clé du paramètre"), ("valeur*", "Valeur")],
    "Grilles": [("code_grille*", "LICENCE, MASTER_830…"), ("index*", "1..n"), ("debut*", "HH:MM"),
                ("fin*", "HH:MM"), ("demi_journee*", "AM/PM"), ("est_midi", "OUI/NON")],
    "Departements": [("code*", "Code"), ("nom*", "Nom")],
    "Filieres": [("code*", "GI, BBE…"), ("nom*", "Intitulé"), ("niveau*", "LICENCE/MASTER"),
                 ("departement*", "Code département"), ("couleur", "#RRGGBB")],
    "Promotions": [("code*", "GI3, TC-PC1…"), ("nom*", "Intitulé"), ("filiere", "Vide si tronc commun"),
                   ("semestre*", "1..6"), ("effectif", "Recommandé (défaut 60 + avertissement)"),
                   ("grille*", "Code grille"), ("tronc_commun", "OUI/NON"),
                   ("filieres_alimentees", "Codes séparés par ;"), ("max_creneaux_jour", "Défaut 4")],
    "Groupes": [("promotion*", "Code promotion"), ("code*", "G1, G2…"), ("effectif", "Recommandé")],
    "Liens_Parcours": [("de_promotion*", "Ex. GI1"), ("vers_promotion*", "Ex. GI3"), ("type", "DETTE")],
    "Enseignants": [("code*", "Identifiant unique"), ("titre", "Pr., Dr., Mme…"), ("nom*", "Nom"),
                    ("prenom", "Prénom / initiale"), ("email", "Email"), ("departement", "Code"),
                    ("anciennete_annees", "Années"), ("priorite", "1..5 (vide = calculée)"),
                    ("max_creneaux_jour", "Optionnel"), ("max_creneaux_semaine", "Optionnel"),
                    ("vacataire", "OUI/NON")],
    "Indisponibilites": [("enseignant*", "Code enseignant"), ("jour*", "LUN..SAM"), ("debut*", "HH:MM"),
                         ("fin*", "HH:MM"), ("motif", "Texte")],
    "Preferences": [("enseignant*", "Code"),
                    ("type*", "JOUR_PREFERE / JOUR_A_EVITER / CRENEAU_PREFERE / CRENEAU_A_EVITER"),
                    ("jour", "LUN..SAM"), ("creneau_index", "1..5"), ("strict", "OUI/NON")],
    "Salles": [("code*", "Identifiant"), ("nom*", "Nom affiché"),
               ("type*", "AMPHI, SALLE_TD, SALLE_INFO, SALLE_TP_PHYSIQUE, SALLE_TP_CHIMIE, LABO, ATELIER"),
               ("capacite", "Recommandé (défaut par type)"), ("equipements", "Séparés par ;"),
               ("salle_examen", "OUI/NON (+DS)"), ("partagee_pole", "OUI/NON"), ("active", "OUI/NON")],
    "Dispo_Salles": [("salle*", "Code"), ("jour*", "LUN..SAM"), ("debut*", "HH:MM"), ("fin*", "HH:MM"),
                     ("statut*", "OUVERTE/FERMEE")],
    "Reservations_Externes": [("salle*", "Code"), ("jour*", "LUN..SAM"), ("debut*", "HH:MM"),
                              ("fin*", "HH:MM"), ("occupant*", "Ex. CHAR1")],
    "Modules": [("promotion*", "Code"), ("code*", "M232…"), ("intitule*", "Intitulé"), ("h_cm", "Heures"),
                ("h_td", "Heures"), ("h_tp", "Heures"), ("redoublants", "OUI/NON"),
                ("coordinateur", "Code enseignant")],
    "Besoins_Seances": [
        ("promotion*", "Code"), ("module*", "Code module"), ("type*", "CM/TD/TP/CM_TD/CM_TP/TD_TP/CM_TD_TP"),
        ("audience*", "PROMO ou G1+G2"), ("enseignants*", "Codes séparés par ;"), ("nb_par_semaine*", "Entier"),
        ("duree_creneaux*", "1 ou 2"), ("types_salle_acceptes*", "Séparés par ;"),
        ("equipements_requis", "Séparés par ;"), ("salle_imposee", "Code salle"), ("salle_preferee", "Code salle"),
        ("rotation", "OUI/NON"), ("groupes_rotation", "G1;G2;G3;G4"),
        ("cle_mutualisation", "Même clé = séance unique"), ("semaine_debut", "1 par défaut")],
    "Seances_Verrouillees": [("promotion*", "Code"), ("module*", "Code"), ("type*", "CM/TD/TP…"),
                             ("audience*", "PROMO / G1+G2"), ("jour*", "LUN..SAM"), ("debut*", "HH:MM"),
                             ("salle", "Code salle")],
}

HEADER_ALIASES = {"enseignant": "enseignant", "prof": "enseignant", "professeur": "enseignant"}

README_LINES = [
    "FSAT Timetabler — modèle d'import",
    "",
    "Ligne 1 : noms techniques des colonnes (NE PAS MODIFIER). Ligne 2 : description (ignorée). "
    "Données à partir de la ligne 3.",
    "Les colonnes marquées * sont obligatoires.",
    "Ordre conseillé : Grilles → Salles → Enseignants → Filieres → Promotions → Groupes → Liens_Parcours → "
    "Modules → Besoins_Seances.",
    "Séance mutualisée : une ligne par promotion dans Besoins_Seances avec la même cle_mutualisation.",
    "TD par demi-promotion : une ligne audience G1+G2, une autre G3+G4.",
    "TP de 4 h : duree_creneaux = 2. TP en rotation : rotation = OUI et groupes_rotation = G1;G2;G3;G4.",
    "Indisponibilités = contraintes dures. Préférences = contraintes souples pondérées par la priorité.",
    "Jours : LUN, MAR, MER, JEU, VEN, SAM. Heures : HH:MM.",
]

_YES_NO = ("tronc_commun", "vacataire", "salle_examen", "partagee_pole", "active", "redoublants", "rotation",
           "strict", "est_midi")


def blank_template() -> bytes:
    wb = Workbook()
    readme = wb.active
    readme.title = "LISEZ-MOI"
    for i, line in enumerate(README_LINES, 1):
        readme.cell(i, 1, line).font = Font(bold=i == 1, size=14 if i == 1 else 10)
    readme.column_dimensions["A"].width = 120
    for name, columns in SHEETS.items():
        ws = wb.create_sheet(name)
        for j, (header, description) in enumerate(columns, 1):
            head = ws.cell(1, j, header)
            head.font = Font(bold=True, color="FFFFFF")
            head.fill = PatternFill("solid", fgColor="4F46E5")
            desc = ws.cell(2, j, description)
            desc.font = Font(italic=True, color="6B7280", size=9)
            desc.fill = PatternFill("solid", fgColor="EEF2FF")
            desc.alignment = Alignment(wrap_text=True, vertical="top")
            ws.column_dimensions[head.column_letter].width = max(14, min(40, len(description) + 4))
        ws.freeze_panes = "A3"
        headers = [h.rstrip("*") for h, _ in columns]
        lists: dict[str, list[str]] = {c: ["OUI", "NON"] for c in _YES_NO}
        lists |= {"jour": ["LUN", "MAR", "MER", "JEU", "VEN", "SAM"], "niveau": ["LICENCE", "MASTER"],
                  "demi_journee": ["AM", "PM"], "statut": ["OUVERTE", "FERMEE"]}
        if name in ("Besoins_Seances", "Seances_Verrouillees"):
            lists["type"] = ["CM", "TD", "TP", "CM_TD", "CM_TP", "TD_TP", "CM_TD_TP"]
        elif name == "Preferences":
            lists["type"] = ["JOUR_PREFERE", "JOUR_A_EVITER", "CRENEAU_PREFERE", "CRENEAU_A_EVITER"]
        elif name == "Salles":
            lists["type"] = ["AMPHI", "SALLE_TD", "SALLE_INFO", "SALLE_TP_PHYSIQUE", "SALLE_TP_CHIMIE", "LABO",
                             "ATELIER", "BIBLIOTHEQUE"]
        for column, values in lists.items():
            if column in headers:
                letter = ws.cell(1, headers.index(column) + 1).column_letter
                dv = DataValidation(type="list", formula1='"' + ",".join(values) + '"', allow_blank=True)
                ws.add_data_validation(dv)
                dv.add(f"{letter}3:{letter}2000")
    buffer = BytesIO()
    wb.save(buffer)
    return buffer.getvalue()
