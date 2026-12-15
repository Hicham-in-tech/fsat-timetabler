"""Command line: ``python -m app.cli seed|solve-demo``."""

import argparse
import sys
from pathlib import Path

from app.core.config import BACKEND_DIR, get_settings
from app.db.session import get_sessionmaker


def migrate() -> None:
    from alembic import command
    from alembic.config import Config

    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(Path(__file__).parent / "db" / "migrations"))
    command.upgrade(config, "head")


def seed_command(demo: bool) -> None:
    from app.services.seed import seed

    migrate()
    with get_sessionmaker()() as db:
        seed(db, demo)
    print(f"Base prête : {get_settings().database_url}")


def solve_demo(time_limit: float) -> int:
    from sqlalchemy import select

    from app import models as m
    from app.domain.constraints.registry import ConstraintSet
    from app.services.seed import seed
    from app.solver.engine import Engine, SolverOptions
    from app.solver.prechecks import run_prechecks
    from app.solver.problem_builder import build_problem

    migrate()
    with get_sessionmaker()() as db:
        seed(db)
        term_id = db.scalar(select(m.Term.id))
        problem = build_problem(db, str(term_id))
    constraints = ConstraintSet()
    print(f"{len(problem.sessions)} séances, {len(problem.rooms)} salles, {len(problem.teachers)} enseignants, "
          f"{len(problem.promotions)} promotions, {len(problem.cohorts)} cohortes")
    for finding in run_prechecks(problem, constraints):
        print(f"  [{finding.severity}] {finding.message_fr}")
    engine = Engine(problem, constraints, SolverOptions(time_limit_seconds=time_limit),
                    progress=lambda p: print("  ", p))
    result = engine.solve()
    print(f"\n{result.status} en {result.elapsed:.1f} s — {result.message}")
    if result.report:
        r = result.report
        print(f"Conflits durs : {r.hard_count} ; pénalité : {r.soft_penalty} "
              f"(phases A+B : {result.phase_a_score}, {result.lns_improvements} améliorations LNS)")
        for code, row in sorted(r.by_constraint().items()):
            print(f"  {code}: {row['count']:4d} violations, pénalité {row['penalty']}")
        for v in [v for v in r.violations if v.severity == "HARD"][:10]:
            print("  !", v.code, v.message_fr)
    return 0 if result.report and result.report.hard_count == 0 else 1


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    parser = argparse.ArgumentParser(prog="fsat")
    sub = parser.add_subparsers(dest="command", required=True)
    p_seed = sub.add_parser("seed", help="migrate and load the initial data")
    p_seed.add_argument("--no-demo", action="store_true")
    p_solve = sub.add_parser("solve-demo", help="generate the real 2026-2027 timetable")
    p_solve.add_argument("--time-limit", type=float, default=90)
    args = parser.parse_args()
    if args.command == "seed":
        seed_command(not args.no_demo)
    else:
        sys.exit(solve_demo(args.time_limit))


if __name__ == "__main__":
    main()
