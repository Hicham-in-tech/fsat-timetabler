"""Correct the placeholder TP requirements of the pre-filled import workbook.

``build_templates.py`` counted every observed TP line as a weekly whole-promotion TP, although lines at
the same day and time are parallel group activities of ONE half-day block (e.g. BBE1 Monday 08:00:
chemistry for Gr1 and physics for Gr2). This inflated BBE1 to 28 slots for 24 possible.

Writes ``*_corrige.xlsx`` next to the original, which is left untouched. Only ``nb_par_semaine`` of the
"TP (à préciser)" rows changes: it becomes the number of distinct (day, start) blocks observed.

    python scripts/fix_tp_blocks.py [data_dir]
"""

import csv
import sys
from collections import defaultdict
from pathlib import Path

from openpyxl import load_workbook

data = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "data"
source = data / "templates" / "FSAT_import_donnees_reelles_2026_2027.xlsx"
target = source.with_name(source.stem + "_corrige.xlsx")

blocks: dict[tuple[str, int], set[tuple[str, str]]] = defaultdict(set)
observed = data / "emplois_fsat_2026_2027" / "seances_observees_2026_2027.csv"
with observed.open(encoding="utf-8") as handle:
    for row in csv.DictReader(handle):
        if row["type"] == "TPS" or (row["type"] == "TP" and not row["enseignant"]):
            blocks[(row["promotion"], int(row["nb_creneaux"]))].add((row["jour"], row["debut"]))

workbook = load_workbook(source)
sheet = workbook["Besoins_Seances"]
headers = [str(c.value).rstrip("*") for c in sheet[1]]
col = {name: headers.index(name) for name in ("promotion", "module", "nb_par_semaine", "duree_creneaux")}
for row in sheet.iter_rows(min_row=3):
    if row[col["module"]].value != "TP":
        continue
    key = (row[col["promotion"]].value, int(row[col["duree_creneaux"]].value))
    cell = row[col["nb_par_semaine"]]
    if key in blocks and cell.value != len(blocks[key]):
        print(f"{key[0]}: {cell.value} -> {len(blocks[key])} TP block(s) of {key[1]} slot(s)")
        cell.value = len(blocks[key])
workbook.save(target)
print(f"written {target}")
