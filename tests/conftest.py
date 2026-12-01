"""测试夹具：真 PG16 库、迁移、逐例清表、会话级应用与客户端。"""
from __future__ import annotations

import sys
import uuid
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

ORG_ID = uuid.UUID("11111111-1111-4111-8111-111111111111")
SITE_ID = uuid.UUID("22222222-2222-4222-8222-222222222222")
OTHER_ORG_ID = uuid.UUID("33333333-3333-4333-8333-333333333333")
OTHER_SITE_ID = uuid.UUID("44444444-4444-4444-8444-444444444444")

TABLES = (
    "academy_entitlement_rule",
    "academy_entitlement_rule_audit",
    "academy_entitlement_deduction",
)


def auth_headers(
    roles: str = "academy_director",
    user: str = "u-ops-director",
    org: uuid.UUID = ORG_ID,
    site: uuid.UUID = SITE_ID,
) -> dict[str, str]:
    return {
        "X-User-Id": user,
        "X-Roles": roles,
        "X-Org-Id": str(org),
        "X-Site-Id": str(site),
    }


DIRECTOR = auth_headers("academy_director", "u-ops-director")
SPECIALIST = auth_headers("academy_specialist", "u-ops-specialist")


@pytest.fixture(scope="session")
def engine():
    from app.config import get_settings

    eng = create_engine(get_settings().database_url, pool_pre_ping=True)
    yield eng
    eng.dispose()


@pytest.fixture(scope="session", autouse=True)
def migrated():
    from alembic import command
    from alembic.config import Config

    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "alembic"))
    command.upgrade(config, "head")
    yield


@pytest.fixture(autouse=True)
def clean_db(migrated):
    from app.config import get_settings

    eng = create_engine(get_settings().database_url)
    tables = ", ".join(TABLES)
    with eng.begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    eng.dispose()
    yield


@pytest.fixture(scope="session")
def client(migrated):
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


@pytest.fixture()
def session(clean_db):
    from app.db import build_engine, build_session_factory

    engine = build_engine()
    factory = build_session_factory(engine)
    db_session = factory()
    yield db_session
    db_session.close()
    engine.dispose()

