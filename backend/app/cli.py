"""Operations CLI.

    python -m app.cli migrate                      # alembic upgrade head
    python -m app.cli bootstrap [--retrain] [--force]
    python -m app.cli create-user EMAIL --role analyst   (password read from FRAUDNET_NEW_PASSWORD)
"""

from __future__ import annotations

import argparse
import json
import logging
import os
from pathlib import Path

from alembic import command
from alembic.config import Config

from app.db import SessionLocal
from app.models import User
from app.security import hash_password

BACKEND = Path(__file__).resolve().parent.parent


def migrate() -> None:
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    command.upgrade(cfg, "head")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    ap = argparse.ArgumentParser(prog="python -m app.cli")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("migrate")
    b = sub.add_parser("bootstrap")
    b.add_argument("--retrain", action="store_true", help="retrain models even if artifacts exist")
    b.add_argument("--force", action="store_true", help="drop and reload all data")
    u = sub.add_parser("create-user")
    u.add_argument("email")
    u.add_argument("--name", default="New User")
    u.add_argument("--role", choices=["admin", "analyst", "viewer"], default="analyst")
    args = ap.parse_args()

    if args.cmd == "migrate":
        migrate()
    elif args.cmd == "bootstrap":
        from app.bootstrap import bootstrap

        migrate()
        with SessionLocal() as db:
            print(json.dumps(bootstrap(db, retrain=args.retrain, force=args.force), indent=2))
    elif args.cmd == "create-user":
        pw = os.environ.get("FRAUDNET_NEW_PASSWORD")
        if not pw or len(pw) < 10:
            raise SystemExit("Set FRAUDNET_NEW_PASSWORD (min 10 characters) in the environment")
        with SessionLocal() as db:
            db.add(User(email=args.email.lower(), full_name=args.name, hashed_password=hash_password(pw), role=args.role))
            db.commit()
        print(f"created {args.email} ({args.role})")


if __name__ == "__main__":
    main()
