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


if __name__ == "__main__":
    main()
