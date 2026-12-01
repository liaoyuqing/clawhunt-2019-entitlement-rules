"""建库 + 迁移 + 结构自检：python scripts/prepare_db.py。"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import psycopg  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from sqlalchemy import create_engine, inspect  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402

from app.config import get_settings  # noqa: E402

REQUIRED_TABLES = (
    "academy_entitlement_rule",
    "academy_entitlement_rule_audit",
    "academy_entitlement_deduction",
)


def ensure_database() -> None:
    settings = get_settings()
    url = make_url(settings.database_url)
    admin_url = url.set(drivername="postgresql", database=settings.admin_database)
    with psycopg.connect(
        admin_url.render_as_string(hide_password=False), autocommit=True, connect_timeout=10
    ) as conn:
        exists = conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (url.database,)).fetchone()
        if exists:
            print(f"database: {url.database} already exists")
            return
        conn.execute(f'CREATE DATABASE "{url.database}"')
        print(f"database: {url.database} created")


def run_migrations() -> None:
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "alembic"))
    command.upgrade(config, "head")
    print("migration: head applied")


def verify() -> int:
    engine = create_engine(get_settings().database_url)
    inspector = inspect(engine)
    tables = sorted(inspector.get_table_names())
    for table in REQUIRED_TABLES:
        status = "ok" if table in tables else "MISSING"
        print(f"table: {table} [{status}]")
    indexes = {index["name"] for index in inspector.get_indexes("academy_entitlement_rule")}
    print("index: uq_acad_entitlement_rule_active_level", "ok" if "uq_acad_entitlement_rule_active_level" in indexes else "MISSING")
    engine.dispose()
    if not all(table in tables for table in REQUIRED_TABLES):
        return 1
    print("READY")
    return 0


def main() -> int:
    ensure_database()
    run_migrations()
    return verify()


if __name__ == "__main__":
    sys.exit(main())
