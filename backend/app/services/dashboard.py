from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m
from app.domain.time_grid import overlaps
from app.services import versions


def dashboard(db: Session, version: m.TimetableVersion) -> dict[str, Any]:
    validator = versions.load_validator(db, version)
    problem = validator.problem
    placements = validator.state.assignments
    report = validator.report()
    grid = problem.grids.get("LICENCE") or next(iter(problem.grids.values()))

    midday = saturday = 0
    for sid, p in placements.items():
        covered = problem.grid_of(sid).span(p.slot, problem.sessions[sid].duration)
        midday += any(s.is_midday for s in covered)
        saturday += p.day == "SAT"

    occupancy, used, capacity = [], 0, 0
    for room in sorted(problem.rooms.values(), key=lambda r: (r.type_code, r.code)):
        if not room.active or not room.bookable:
            continue
        cells = []
        for day in problem.days:
            for slot in grid.slots:
                mine = any(overlaps(slot.start, slot.end, *validator.state.interval(sid))
                           for sid in validator.state.by_room.get((room.id, day), ()))
                external = room.external_owner(day, slot.start, slot.end)
                cells.append("F" if mine else "E" if external else "")
                used += mine
                capacity += not external and room.closed_reason(day, slot.start, slot.end) is None
        occupancy.append({"room_id": room.id, "room": room.name, "type": room.type_code, "cells": cells})

    loads = []
    for tid, sids in problem.sessions_of_teacher.items():
        hours = {"CM": 0.0, "TD": 0.0, "TP": 0.0}
        total = 0
        for sid in sids:
            s = problem.sessions[sid]
            total += s.duration
            start, end = problem.grids[s.grid_code].interval(problem.grids[s.grid_code].slots[0].index, s.duration)
            hours[s.kind.split("_")[0]] = hours.get(s.kind.split("_")[0], 0) + (end - start) / 60
        loads.append({"teacher_id": tid, "teacher": problem.teachers[tid].name, "slots": total,
                      "hours": {k: round(v, 2) for k, v in hours.items()}})
    loads.sort(key=lambda x: (-int(str(x["slots"])), str(x["teacher"])))

    names = {c.code: c.name_fr for c in validator.constraints}
    top = sorted(report.by_constraint().items(), key=lambda kv: (-kv[1]["hard"], -kv[1]["penalty"]))[:5]

    weeks = []
    for pid, promo in sorted(problem.promotions.items(), key=lambda kv: kv[1].code):
        sids = problem.sessions_of_promotion.get(pid, ())
        if not sids:
            continue
        per_day = []
        for day in problem.days:
            slots = {s.index for sid in sids if sid in placements and placements[sid].day == day
                     for s in problem.grid_of(sid).span(placements[sid].slot, problem.sessions[sid].duration)}
            per_day.append(len(slots))
        weeks.append({"promotion_id": pid, "promotion": promo.code, "color": promo.color, "per_day": per_day,
                      "placed": sum(s in placements for s in sids), "total": len(sids)})

    return {
        "version": versions.summary(version),
        "kpis": {
            "placed": len(placements), "total": len(problem.sessions), "hard": report.hard_count,
            "soft_penalty": report.soft_penalty, "room_occupancy": round(used / capacity, 3) if capacity else 0,
            "midday": midday, "saturday": saturday,
        },
        "days": list(problem.days),
        "slots": [{"index": s.index, "label": s.label} for s in grid.slots],
        "occupancy": occupancy,
        "teacher_loads": loads,
        "top_penalties": [{"code": c, "name_fr": names.get(c, c), **row} for c, row in top],
        "promotions": weeks,
        "activity": [{"at": a.at.isoformat(), "user": a.user_email, "entity": a.entity, "action": a.action}
                     for a in db.scalars(select(m.AuditLog).order_by(m.AuditLog.at.desc()).limit(10))],
    }
