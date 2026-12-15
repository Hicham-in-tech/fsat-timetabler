"""Imports: report with suggestions, transactional commit, pole table and observed timetable."""

import io

import pytest
from openpyxl import load_workbook

API = "/api/v1"


def upload(api, ok, content: bytes, name: str, **data):
    return ok(api.post(f"{API}/imports", files={"file": (name, content)}, data=data)).json()


def workbook_bytes(book) -> bytes:
    stream = io.BytesIO()
    book.save(stream)
    return stream.getvalue()


def test_demo_workbook_imports_without_blocking_error(api, ok, data_dir) -> None:
    content = (data_dir / "templates" / "FSAT_import_donnees_reelles_2026_2027_corrige.xlsx").read_bytes()
    batch = upload(api, ok, content, "reel.xlsx")
    assert (batch["status"], batch["stats"]["errors"]) == ("READY", 0)
    assert ok(api.get(f"{API}/imports/{batch['id']}")).json()["id"] == batch["id"]
    assert ok(api.get(f"{API}/imports/{batch['id']}/diff")).json()
    assert ok(api.post(f"{API}/imports/{batch['id']}/commit", json={"mode": "MERGE"})).json()["status"] == "COMMITTED"
    assert api.post(f"{API}/imports/{batch['id']}/commit", json={}).status_code >= 400


def test_blank_template_downloads(api, ok) -> None:
    book = load_workbook(io.BytesIO(ok(api.get(f"{API}/imports/template")).content))
    assert len(book.sheetnames) > 3


def test_errors_are_located_and_suggest_a_fix(api, ok, data_dir) -> None:
    book = load_workbook(data_dir / "templates" / "FSAT_import_donnees_reelles_2026_2027_corrige.xlsx")
    target = None
    for sheet in book.worksheets:
        headers = [str(c.value or "").rstrip("*") for c in sheet[1]]
        for index, header in enumerate(headers):
            if header.startswith("code_promotion") or header == "promotion":
                for row in sheet.iter_rows(min_row=3):
                    if row[index].value == "BBE1":
                        row[index].value = "BBE!"
                        target = sheet.title
                        break
            if target:
                break
        if target:
            break
    assert target, "no promotion column found"
    batch = upload(api, ok, workbook_bytes(book), "bad.xlsx")
    assert batch["status"] == "INVALID"
    issues = ok(api.get(f"{API}/imports/{batch['id']}/issues")).json()
    error = next(i for i in issues if i["severity"] == "ERROR")
    assert error["sheet"] and error["row"] and error["message_fr"]
    assert any(i["suggestion"] for i in issues)
    # Transactional: an invalid batch cannot be applied.
    assert api.post(f"{API}/imports/{batch['id']}/commit", json={}).status_code >= 400
    ok(api.delete(f"{API}/imports/{batch['id']}"), 204)


def test_unreadable_file_is_rejected(api) -> None:
    response = api.post(f"{API}/imports", files={"file": ("x.xlsx", b"not a workbook")})
    assert response.status_code >= 400 or response.json()["status"] == "INVALID"


def test_pole_table_round_trip(api, ok, generated) -> None:
    created = ok(api.post(f"{API}/exports", json={"version_id": generated, "format": "XLSX",
                                                 "scope": "POLE_TABLE"})).json()
    content = ok(api.get(f"{API}/exports/{created['export_id']}/download")).content
    batch = upload(api, ok, content, "pole.xlsx", kind="POLE_DASHBOARD")
    assert batch["status"] == "READY"
    done = ok(api.post(f"{API}/imports/{batch['id']}/commit", json={})).json()
    assert done["status"] == "COMMITTED"
    assert ok(api.get(f"{API}/external-reservations?size=1")).json()["total"] == 75


def test_observed_timetable_becomes_a_draft(api, ok, data_dir) -> None:
    source = data_dir / "emplois_fsat_2026_2027" / "seances_observees_2026_2027.csv"
    if not source.exists():
        pytest.skip("the faculty's real timetable is not published with the code")
    content = source.read_bytes()
    batch = upload(api, ok, content, "obs.csv", kind="OBSERVED_TIMETABLE")
    done = ok(api.post(f"{API}/imports/{batch['id']}/commit", json={})).json()
    assert done["status"] == "COMMITTED" and done["stats"]["result"]


def test_unknown_teacher_is_reported_with_sheet_row_and_suggestion(api, ok, data_dir) -> None:
    """Acceptance criterion of milestone 1."""
    book = load_workbook(data_dir / "templates" / "FSAT_import_donnees_reelles_2026_2027_corrige.xlsx")
    sheet = book["Besoins_Seances"]
    column = [str(c.value).rstrip("*") for c in sheet[1]].index("enseignants") + 1
    known = str(sheet.cell(3, column).value).split(";")[0].strip()
    sheet.cell(3, column).value = known + "X"
    batch = upload(api, ok, workbook_bytes(book), "teacher.xlsx")
    issues = ok(api.get(f"{API}/imports/{batch['id']}/issues")).json()
    found = [i for i in issues if i["sheet"] == "Besoins_Seances" and i["row"] == 3 and known + "X" in i["message_fr"]]
    assert batch["status"] == "INVALID" and found, issues[:5]
    assert found[0]["suggestion"]
