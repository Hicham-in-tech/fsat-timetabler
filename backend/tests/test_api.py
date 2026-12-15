"""Every endpoint, on the real 2026-2027 data."""

import io

import pytest
from openpyxl import load_workbook

API = "/api/v1"
RESOURCES = ["establishments", "academic-years", "terms", "time-grids", "working-days", "departments", "programs",
             "promotions", "student-groups", "pathway-links", "teachers", "teacher-unavailabilities",
             "teacher-preferences", "room-types", "rooms", "room-availabilities", "external-reservations",
             "modules", "session-requirements"]


def test_authentication(api, ok) -> None:
    bad = api.post(f"{API}/auth/login", json={"email": "admin@fsat.ma", "password": "nope"})
    assert bad.status_code == 401
    assert api.get(f"{API}/terms", headers={"Authorization": "Bearer x"}).status_code == 401
    login = ok(api.post(f"{API}/auth/login", json={"email": "admin@fsat.ma", "password": "admin123!"}))
    assert "fsat_refresh" in login.headers.get("set-cookie", "")
    assert ok(api.post(f"{API}/auth/refresh")).json()["access_token"]
    assert ok(api.get(f"{API}/auth/me")).json()["email"] == "admin@fsat.ma"
    wrong = api.post(f"{API}/auth/password", json={"current_password": "bad", "new_password": "longenough1"})
    assert wrong.status_code >= 400
    ok(api.post(f"{API}/auth/password", json={"current_password": "admin123!", "new_password": "admin123!"}))
    ok(api.post(f"{API}/auth/logout"))


@pytest.mark.parametrize("resource", RESOURCES)
def test_reference_list_and_read(api, ok, resource) -> None:
    page = ok(api.get(f"{API}/{resource}?size=3")).json()
    assert page["total"] >= len(page["items"])
    if page["items"]:
        item = page["items"][0]
        assert ok(api.get(f"{API}/{resource}/{item['id']}")).json()["id"] == item["id"]
    assert api.get(f"{API}/{resource}/00000000-0000-0000-0000-00000000ffff").status_code == 404


def test_real_data_is_loaded(api, ok) -> None:
    total = lambda r: ok(api.get(f"{API}/{r}?size=1")).json()["total"]  # noqa: E731
    assert (total("promotions"), total("teachers"), total("rooms")) == (16, 73, 37)
    assert total("external-reservations") == 75


def test_crud_cycle(api, ok) -> None:
    made = ok(api.post(f"{API}/departments", json={"code": "TEST", "name": "Essai"})).json()
    assert ok(api.patch(f"{API}/departments/{made['id']}", json={"name": "Essai 2"})).json()["name"] == "Essai 2"
    assert api.post(f"{API}/departments", json={"code": "TEST", "name": "Doublon"}).status_code == 409
    assert api.post(f"{API}/departments", json={"code": "X", "name": "Y", "oops": 1}).status_code == 422
    assert api.patch(f"{API}/departments/{made['id']}", json={"name": None}).status_code >= 400
    ok(api.delete(f"{API}/departments/{made['id']}"), 204)
    assert api.get(f"{API}/departments/{made['id']}").status_code == 404
    found = ok(api.get(f"{API}/teachers?q=ENS054")).json()
    assert found["total"] >= 1


def test_grid_slots_cannot_overlap(api, ok) -> None:
    grid = ok(api.get(f"{API}/time-grids")).json()["items"][0]
    slots = [{**s} for s in grid["slots"]]
    slots[1]["start_minute"] = slots[0]["start_minute"]
    assert api.patch(f"{API}/time-grids/{grid['id']}", json={"slots": slots}).status_code >= 400


def test_term_tools(api, ok, term_id) -> None:
    findings = ok(api.get(f"{API}/terms/{term_id}/precheck")).json()
    assert findings and all(f["severity"] == "WARNING" for f in findings)
    promotion = ok(api.get(f"{API}/promotions")).json()["items"][0]
    assert ok(api.get(f"{API}/promotions/{promotion['id']}/groups")).json()
    expanded = ok(api.post(f"{API}/session-requirements/expand?term_id={term_id}")).json()
    assert expanded
    ok(api.put(f"{API}/settings/establishment", json={"name": "FSAT", "header_lines": ["a", "b"]}))


def test_profiles(api, ok, term_id) -> None:
    catalog = ok(api.get(f"{API}/constraints/catalog")).json()
    assert len(catalog) == 32
    default = next(p for p in ok(api.get(f"{API}/constraint-profiles")).json() if p["is_default"])
    config = ok(api.get(f"{API}/constraint-profiles/{default['id']}/configs")).json()
    ok(api.put(f"{API}/constraint-profiles/{default['id']}/configs",
               json={"configs": config["configs"], "settings": config["settings"]}))
    copy = ok(api.post(f"{API}/constraint-profiles/{default['id']}/duplicate", json={"name": "Copie"})).json()
    other = ok(api.post(f"{API}/constraint-profiles", json={"name": "Vide"})).json()
    ok(api.delete(f"{API}/constraint-profiles/{copy['id']}"), 204)
    ok(api.delete(f"{API}/constraint-profiles/{other['id']}"), 204)
    assert api.delete(f"{API}/constraint-profiles/{default['id']}").status_code >= 400


def test_jobs(api, ok, term_id, generated) -> None:
    jobs = ok(api.get(f"{API}/solver/jobs?term_id={term_id}")).json()
    job = jobs[-1]
    assert ok(api.get(f"{API}/solver/jobs/{job['id']}")).json()["result_summary"]["hard_violations"] == 0
    events = ok(api.get(f"{API}/solver/jobs/{job['id']}/events")).text
    assert "event: done" in events
    assert api.post(f"{API}/solver/jobs/{job['id']}/cancel").status_code < 500
    diagnose = ok(api.post(f"{API}/solver/jobs", json={"kind": "DIAGNOSE", "term_id": term_id,
                                                      "time_limit_s": 10})).json()["job_id"]
    assert ok(api.get(f"{API}/solver/jobs/{diagnose}")).json()["status"] in ("SUCCEEDED", "INFEASIBLE")


def test_reoptimize_keeps_most_sessions(api, ok, term_id, generated) -> None:
    job = ok(api.post(f"{API}/solver/jobs", json={"kind": "REOPTIMIZE", "term_id": term_id, "time_limit_s": 10,
                                                 "base_version_id": generated})).json()["job_id"]
    result = ok(api.get(f"{API}/solver/jobs/{job}")).json()
    assert result["status"] == "SUCCEEDED", result
    diff = ok(api.get(f"{API}/versions/compare?a={generated}&b={result['version_id']}")).json()
    assert len(diff["moved"]) < 227 / 2


def test_version_views_and_dashboard(api, ok, term_id, generated) -> None:
    listed = ok(api.get(f"{API}/versions?term_id={term_id}")).json()
    assert any(v["id"] == generated for v in listed)
    version = ok(api.get(f"{API}/versions/{generated}")).json()
    assert version["hard_violations"] == 0 and version["unplaced"] == 0
    assert version["created_at"].endswith("+00:00")
    grid = ok(api.get(f"{API}/versions/{generated}/assignments")).json()
    assert len(grid["assignments"]) == 227 and not grid["unplaced"]
    one = grid["assignments"][0]
    for query in (f"promotion_id={one['promotion_ids'][0]}", f"teacher_id={one['teacher_ids'][0]}",
                  f"room_id={one['room_id']}"):
        assert ok(api.get(f"{API}/versions/{generated}/assignments?{query}")).json()["assignments"]
    assert ok(api.get(f"{API}/versions/{generated}/report")).json()["hard_count"] == 0
    dashboard = ok(api.get(f"{API}/dashboard?version_id={generated}")).json()
    assert dashboard["kpis"]["placed"] == 227 and len(dashboard["promotions"]) == 16
    assert ok(api.get(f"{API}/audit")).json()


def test_simulator(api, ok, generated) -> None:
    base = f"{API}/versions/{ok(api.post(f'{API}/versions/{generated}/clone', json={'name': 'simu'})).json()['id']}"
    sessions = ok(api.get(f"{base}/assignments")).json()["assignments"]
    moved = next(s for s in sessions if s["kind"] == "TD")
    cells = ok(api.get(f"{base}/moves/heatmap?session_id={moved['session_id']}")).json()
    hard = next(c for c in cells if c["status"] == "HARD")
    target = {"session_id": moved["session_id"], "day": hard["day"], "slot_index": hard["slot_index"]}
    check = ok(api.post(f"{base}/moves/validate", json=target)).json()
    assert check["hard"] and check["rooms"]
    assert api.post(f"{base}/moves/validate", json=target | {"day": "SUN"}).status_code >= 400
    assert api.post(f"{base}/moves/apply", json=target).status_code == 409

    proposal = ok(api.post(f"{base}/moves/repair", json=target)).json()
    assert proposal["ok"], proposal
    changes = [{"session_id": d["session_id"], **{k: d["to"][k] for k in ("day", "slot_index", "room_id")}}
               for d in proposal["diff"]]
    assert ok(api.post(f"{base}/moves/repair/accept", json={"changes": changes})).json()["hard_violations"] == 0
    assert ok(api.post(f"{base}/moves/undo")).json()["history"]["redo"] == 1
    ok(api.post(f"{base}/moves/redo"))
    assert api.post(f"{base}/moves/redo").status_code == 409

    cells = ok(api.get(f"{base}/moves/heatmap?session_id={moved['session_id']}")).json()
    hard = next(c for c in cells if c["status"] == "HARD")
    target = {"session_id": moved["session_id"], "day": hard["day"], "slot_index": hard["slot_index"]}
    forced = ok(api.post(f"{base}/moves/apply", json=target | {"force": True})).json()
    assert forced["hard_violations"] > 0
    assert api.post(f"{base}/publish").status_code == 409
    ok(api.post(f"{base}/moves/undo"))
    removed = ok(api.post(f"{base}/moves/apply", json={"session_id": moved["session_id"], "day": None})).json()
    assert removed["unplaced"] == 1
    ok(api.post(f"{base}/moves/undo"))

    current = next(s for s in ok(api.get(f"{base}/assignments")).json()["assignments"]
                   if s["session_id"] == moved["session_id"])
    lock = f"{base}/assignments/{current['assignment_id']}/lock"
    assert ok(api.post(lock, json={"locked": True})).json()["locked"]
    assert api.post(f"{base}/moves/apply", json=target | {"force": True}).status_code == 409
    ok(api.post(lock, json={"locked": False}))


def test_version_lifecycle(api, ok, term_id, generated) -> None:
    empty = ok(api.post(f"{API}/versions", json={"term_id": term_id, "name": "vide"}), 201).json()
    assert empty["unplaced"] == 227
    assert api.post(f"{API}/versions/{empty['id']}/publish").status_code == 409
    ok(api.delete(f"{API}/versions/{empty['id']}"), 204)
    copy = ok(api.post(f"{API}/versions/{generated}/clone", json={"name": "à publier"})).json()
    ok(api.patch(f"{API}/versions/{copy['id']}", json={"name": "Officielle"}))
    assert ok(api.post(f"{API}/versions/{copy['id']}/publish")).json()["status"] == "PUBLISHED"
    assert api.post(f"{API}/versions/{copy['id']}/moves/undo").status_code == 409
    assert api.delete(f"{API}/versions/{copy['id']}").status_code == 409
    assert api.patch(f"{API}/versions/{copy['id']}", json={"status": "DRAFT"}).status_code == 409
    ok(api.patch(f"{API}/versions/{copy['id']}", json={"status": "ARCHIVED"}))


@pytest.mark.parametrize("scope", ["PROMOTION", "ALL_PROMOTIONS", "TEACHER", "ROOM", "POLE_TABLE", "CALENDAR",
                                   "QUALITY_REPORT"])
def test_excel_exports(api, ok, generated, scope) -> None:
    created = ok(api.post(f"{API}/exports", json={"version_id": generated, "format": "XLSX", "scope": scope})).json()
    assert ok(api.get(f"{API}/exports/{created['export_id']}")).json()["filename"].endswith((".xlsx", ".zip"))
    content = ok(api.get(f"{API}/exports/{created['export_id']}/download")).content
    assert load_workbook(io.BytesIO(content)).sheetnames


def test_pdf_export_and_zip(api, ok, generated) -> None:
    from app.exporters.pdf import engine_name

    promotion = ok(api.get(f"{API}/promotions")).json()["items"][0]
    archive = ok(api.post(f"{API}/exports", json={"version_id": generated, "format": "XLSX", "scope": "PROMOTION",
                                                 "ids": [promotion["id"]], "zip": True})).json()
    assert ok(api.get(f"{API}/exports/{archive['export_id']}/download")).content[:2] == b"PK"
    if not engine_name():
        pytest.skip("no PDF engine on this machine")
    pdf = ok(api.post(f"{API}/exports", json={"version_id": generated, "format": "PDF", "scope": "PROMOTION",
                                             "ids": [promotion["id"]]})).json()
    assert ok(api.get(f"{API}/exports/{pdf['export_id']}/download")).content.startswith(b"%PDF")


def test_backup_and_restore(api, ok) -> None:
    backup = ok(api.get(f"{API}/backup")).content
    assert b"fsat-backup/1" in backup
    assert api.post(f"{API}/restore", files={"file": ("x.json", b"{}")}).status_code >= 400
    ok(api.post(f"{API}/restore", files={"file": ("backup.json", backup)}))
