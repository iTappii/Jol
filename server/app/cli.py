"""Management commands.

    python -m app.cli create-staff admin@jol.kz --role admin
    python -m app.cli export-openapi ../openapi/openapi.json
"""

import argparse
import getpass
import json
import sys
from pathlib import Path

from sqlalchemy import select


def create_staff(email: str, role: str, password: str | None) -> None:
    from app.core.db import SessionLocal
    from app.core.security import hash_password
    from app.models import User
    from app.models.enums import Role

    password = password or getpass.getpass("Password: ")
    if len(password) < 10:
        sys.exit("Password must be at least 10 characters")
    email = email.strip().lower()
    with SessionLocal() as session:
        user = session.scalar(select(User).where(User.email == email))
        if user is None:
            user = User(email=email)
            session.add(user)
        user.role = Role(role)
        user.password_hash = hash_password(password)
        user.is_active = True
        session.commit()
    print(f"{role} {email} ready")


def export_openapi(path: str) -> None:
    from app.main import app

    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(app.openapi(), indent=2, ensure_ascii=False, sort_keys=True) + "\n")
    print(f"OpenAPI written to {out}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("create-staff", help="create or reset an admin / moderator / sponsor")
    p.add_argument("email")
    p.add_argument("--role", default="admin", choices=["admin", "moderator", "sponsor"])
    p.add_argument("--password", help="omit to be prompted")

    p = sub.add_parser("export-openapi", help="write the OpenAPI schema for the Swift client")
    p.add_argument("path")

    _register_phase_commands(sub)

    args = parser.parse_args(argv)
    if args.cmd == "create-staff":
        create_staff(args.email, args.role, args.password)
    elif args.cmd == "export-openapi":
        export_openapi(args.path)
    else:
        args.func(args)


def _register_phase_commands(sub: argparse._SubParsersAction) -> None:
    """Commands added by later phases register themselves here."""
    # Phase 1: places and dishes
    p = sub.add_parser("seed-dishes", help="upsert dishes from data/dishes.yaml")
    p.set_defaults(func=lambda _a: _seed_dishes())

    p = sub.add_parser("import-osm", help="import places from OSM via Overpass (needs network)")
    p.add_argument("mode", choices=["seed", "discover"])
    p.add_argument("--area", action="append", help="discover only these areas")
    p.set_defaults(func=_import_osm)

    p = sub.add_parser("places-report", help="editorial progress and budget-segment check")
    p.add_argument("--all", action="store_true", help="list complete places too")
    p.set_defaults(func=_places_report)

    # Phase 2: trips
    p = sub.add_parser("trip-funnel", help="trips generated vs saved per day, generation time")
    p.add_argument("--days", type=int, default=14)
    p.set_defaults(func=_trip_funnel)

    # Phase 4: weather
    p = sub.add_parser("weather-refresh", help="fetch forecasts now (all cells) and save them")
    p.add_argument("kind", choices=["current", "hourly", "daily"])
    p.set_defaults(func=_weather_refresh)

    p = sub.add_parser("weather-evaluate",
                       help="run the 21:00 job now: forecasts into trips, proposals, push")
    p.set_defaults(func=_weather_evaluate)

    p = sub.add_parser("proposal-stats", help="how many weather proposals were accepted")
    p.add_argument("--days", type=int, default=30)
    p.set_defaults(func=_proposal_stats)


def _seed_dishes() -> None:
    from app.core.db import SessionLocal
    from app.importers.osm import seed_dishes

    with SessionLocal() as session:
        print(f"dishes created: {seed_dishes(session)}")


def _import_osm(args: argparse.Namespace) -> None:
    import logging

    from app.core.config import get_settings
    from app.core.db import SessionLocal
    from app.importers.osm import OverpassClient, discover, import_seed

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    client = OverpassClient(get_settings().overpass_url)
    with SessionLocal() as session:
        if args.mode == "seed":
            report = import_seed(session, client)
        else:
            report = discover(session, client, args.area)
    print(report.summary())


def _places_report(args: argparse.Namespace) -> None:
    from app.core.db import SessionLocal
    from app.domain.segments import segment_mismatch
    from app.models import Place

    with SessionLocal() as session:
        places = list(session.scalars(select(Place).order_by(Place.is_published.desc(), Place.id)))
    complete = [p for p in places if not p.missing_fields()]
    published = [p for p in places if p.is_published]
    print(f"places: {len(places)}  published: {len(published)}  complete: {len(complete)}"
          f"  (target ~150 complete and published)\n")
    for p in places:
        missing = p.missing_fields()
        mismatch = segment_mismatch(p)
        if not missing and not mismatch and not args.all:
            continue
        flags = "P" if p.is_published else "-"
        line = f"[{flags}] {p.id:>5} {p.slug:<40}"
        if missing:
            line += f" missing: {', '.join(missing)}"
        if mismatch:
            line += f" | segment: {mismatch}"
        print(line)


def _trip_funnel(args: argparse.Namespace) -> None:
    """Server-side part of the onboarding funnel (SSOT §11): how many generated routes were saved
    and how long generation takes. Earlier funnel steps come from the app's analytics events."""
    from sqlalchemy import text

    from app.core.db import SessionLocal

    sql = text("""
        SELECT (created_at AT TIME ZONE 'Asia/Almaty')::date AS day,
               count(*) AS generated,
               count(user_id) AS saved,
               percentile_cont(0.5) WITHIN GROUP (ORDER BY generation_ms) AS p50,
               percentile_cont(0.95) WITHIN GROUP (ORDER BY generation_ms) AS p95
        FROM trips
        WHERE created_at > now() - make_interval(days => :days)
        GROUP BY 1 ORDER BY 1 DESC
    """)
    with SessionLocal() as session:
        rows = session.execute(sql, {"days": args.days}).all()
    print(f"{'day':<12}{'generated':>10}{'saved':>7}{'saved %':>9}{'p50 ms':>8}{'p95 ms':>8}")
    for day, generated, saved, p50, p95 in rows:
        pct = 100 * saved / generated if generated else 0
        print(f"{day!s:<12}{generated:>10}{saved:>7}{pct:>8.0f}%"
              f"{(p50 or 0):>8.0f}{(p95 or 0):>8.0f}")
    if not rows:
        print("no trips yet")
    visited = text("""
        SELECT (i.visited_at AT TIME ZONE 'Asia/Almaty')::date AS day,
               count(*) AS visited, count(DISTINCT d.trip_id) AS trips
        FROM plan_items i JOIN day_plans d ON d.id = i.day_plan_id
        WHERE i.visited_at > now() - make_interval(days => :days)
        GROUP BY 1 ORDER BY 1 DESC
    """)
    with SessionLocal() as session:
        marks = session.execute(visited, {"days": args.days}).all()
    print(f"\n{'day':<12}{'visited points':>15}{'trips':>7}")
    for day, count, trips in marks:
        print(f"{day!s:<12}{count:>15}{trips:>7}")
    print("\ntarget (SSOT §11): saved >= 40% of shown routes; generation about a minute at most")


def _weather_refresh(args: argparse.Namespace) -> None:
    import logging

    from app.services import weather_jobs

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if args.kind == "current":
        print(f"new 'indoor instead' suggestions: {weather_jobs.run_current()}")
    elif args.kind == "hourly":
        print("ok" if weather_jobs.run_hourly() else "provider failed for some cells")
    else:
        from app.core.config import get_settings
        from app.core.db import SessionLocal
        from app.domain.trip.config import get_route_config
        from app.models.enums import SnapshotKind
        from app.services import adapt, weather_store
        from app.services.open_meteo import build_weather_provider

        settings, cfg = get_settings(), get_route_config()
        now = adapt.now_almaty()
        with SessionLocal() as session:
            ok = weather_store.refresh(session, build_weather_provider(settings, cfg), cfg,
                                       SnapshotKind.daily, now.date(), now)
        print("ok" if ok else "provider failed for some cells")


def _weather_evaluate(_args: argparse.Namespace) -> None:
    import logging

    from app.services import weather_jobs

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    print(weather_jobs.run_daily())


def _proposal_stats(args: argparse.Namespace) -> None:
    """Share of weather proposals the tourists accepted (SSOT §11 / phase 4 target: >= 30%)."""
    from sqlalchemy import text

    from app.core.db import SessionLocal

    sql = text("""
        SELECT kind,
               count(*) AS made,
               count(*) FILTER (WHERE status = 'accepted') AS accepted,
               count(*) FILTER (WHERE status = 'declined') AS declined,
               count(*) FILTER (WHERE status = 'expired') AS expired,
               count(*) FILTER (WHERE status = 'proposed') AS open
        FROM plan_proposals
        WHERE created_at > now() - make_interval(days => :days)
        GROUP BY kind ORDER BY kind
    """)
    with SessionLocal() as session:
        rows = session.execute(sql, {"days": args.days}).all()
    print(f"{'kind':<22}{'made':>6}{'accepted':>10}{'declined':>10}{'expired':>9}{'open':>6}"
          f"{'accepted %':>12}")
    total = accepted = 0
    for kind, made, acc, dec, exp, opn in rows:
        answered = acc + dec + exp
        pct = 100 * acc / answered if answered else 0
        print(f"{kind:<22}{made:>6}{acc:>10}{dec:>10}{exp:>9}{opn:>6}{pct:>11.0f}%")
        total, accepted = total + answered, accepted + acc
    if not rows:
        print("no proposals yet")
    else:
        print(f"\nall kinds: {100 * accepted / total if total else 0:.0f}% of answered proposals "
              "accepted (an expired one counts as not accepted); target >= 30%")


if __name__ == "__main__":
    main()
