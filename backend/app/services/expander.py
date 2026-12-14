"""Requirements -> weekly sessions, merging shared requirements (``sharing_key``, H14)."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m


def audience_label(req: m.SessionRequirement) -> str:
    """``PROMO`` or ``G1+G2``."""
    if any(g.is_whole_promotion for g in req.audience):
        return "PROMO"
    return "+".join(sorted(g.code for g in req.audience))


def _requirement_headcount(req: m.SessionRequirement, group_counts: dict[str, int]) -> int:
    promo = req.module.promotion
    if any(g.is_whole_promotion for g in req.audience):
        return promo.headcount
    share = promo.headcount // max(1, group_counts.get(promo.id, 1))
    return sum(g.headcount or share for g in req.audience)


def term_requirements(db: Session, term_id: str) -> list[list[m.SessionRequirement]]:
    """Requirements of a term, grouped by sharing key; the first of each group owns the sessions."""
    reqs = db.scalars(
        select(m.SessionRequirement)
        .join(m.Module)
        .join(m.Promotion)
        .where(m.Promotion.term_id == term_id)
        .order_by(m.Promotion.code, m.Module.code, m.SessionRequirement.kind, m.SessionRequirement.created_at,
                  m.SessionRequirement.id)
    ).unique()
    groups: dict[str, list[m.SessionRequirement]] = {}
    for req in reqs:
        groups.setdefault(req.sharing_key or req.id, []).append(req)
    return list(groups.values())


def expand_sessions(db: Session, term_id: str) -> int:
    """(Re)build the sessions of a term, keeping existing ids so that assignments survive."""
    existing = {(s.requirement_id, s.occurrence_index): s
                for s in db.scalars(select(m.Session).where(m.Session.term_id == term_id))}
    group_counts: dict[str, int] = {}
    for g in db.scalars(select(m.StudentGroup).where(m.StudentGroup.is_whole_promotion.is_(False))):
        group_counts[g.promotion_id] = group_counts.get(g.promotion_id, 0) + 1

    keep: set[tuple[str, int]] = set()
    for members in term_requirements(db, term_id):
        owner = members[0]
        headcount = sum(_requirement_headcount(r, group_counts) for r in members)
        promos = "/".join(dict.fromkeys(r.module.promotion.code for r in members))
        audience = audience_label(owner)
        suffix = "" if audience == "PROMO" or len(members) > 1 else f" {audience}"
        label = f"{owner.kind.replace('_', '/')} {owner.module.name} — {promos}{suffix}"
        for index in range(max(r.sessions_per_week for r in members)):
            key = (owner.id, index)
            keep.add(key)
            session = existing.get(key)
            if not session:
                session = m.Session(requirement_id=owner.id, requirement=owner, term_id=term_id,
                                    occurrence_index=index)
                db.add(session)
            session.label, session.computed_headcount = label[:300], headcount
    for key, session in existing.items():
        if key not in keep:
            db.delete(session)
    db.flush()
    return len(keep)
