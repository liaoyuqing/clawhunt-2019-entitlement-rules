"""库层结构：三张表、部分唯一索引、CHECK 与只追加触发器。"""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from tests.conftest import ORG_ID, SITE_ID

INSERT_RULE = text(
    """
    INSERT INTO academy_entitlement_rule
        (org_id, site_id, membership_level, courses_per_term, applies_to_categories,
         effective_from, status)
    VALUES (CAST(:org AS uuid), CAST(:site AS uuid), :level, :qty,
            CAST(:cats AS jsonb), CURRENT_DATE, :status)
    RETURNING id
    """
)


def insert_rule(conn, *, level="vip", qty=10, cats='["企业管理"]', status="inactive", org=ORG_ID, site=SITE_ID):
    return conn.execute(
        INSERT_RULE,
        {
            "org": str(org),
            "site": str(site),
            "level": level,
            "qty": qty,
            "cats": cats,
            "status": status,
        },
    ).scalar_one()


def test_three_tables_exist(engine, clean_db):
    names = set(inspect(engine).get_table_names())
    assert {
        "academy_entitlement_rule",
        "academy_entitlement_rule_audit",
        "academy_entitlement_deduction",
    } <= names


def test_rule_table_has_seven_standard_columns(engine, clean_db):
    columns = {column["name"] for column in inspect(engine).get_columns("academy_entitlement_rule")}
    assert {
        "id",
        "org_id",
        "site_id",
        "created_at",
        "created_by",
        "updated_at",
        "deleted_at",
        "membership_level",
        "courses_per_term",
        "applies_to_categories",
        "effective_from",
        "status",
    } <= columns


def test_partial_unique_index_is_conditional(engine, clean_db):
    with engine.connect() as conn:
        indexdef = conn.execute(
            text("SELECT indexdef FROM pg_indexes WHERE indexname = 'uq_acad_entitlement_rule_active_level'")
        ).scalar_one()
    assert "UNIQUE INDEX" in indexdef
    assert "WHERE" in indexdef and "status" in indexdef and "deleted_at" in indexdef


def test_second_active_rule_for_same_level_is_rejected(engine, clean_db):
    with engine.begin() as conn:
        insert_rule(conn, level="vip", status="active")
        with pytest.raises(IntegrityError):
            insert_rule(conn, level="vip", status="active")


def test_inactive_rules_are_unlimited(engine, clean_db):
    with engine.begin() as conn:
        insert_rule(conn, level="vip", status="inactive")
        insert_rule(conn, level="vip", status="inactive")
        total = conn.execute(text("SELECT count(*) FROM academy_entitlement_rule")).scalar_one()
    assert total == 2


@pytest.mark.parametrize("qty", [-1, 51, 99])
def test_courses_per_term_range_enforced_by_check(engine, clean_db, qty):
    with engine.begin() as conn:
        with pytest.raises(IntegrityError):
            insert_rule(conn, qty=qty)


@pytest.mark.parametrize("cats", ["[]", '{"a": 1}', "null"])
def test_categories_must_be_non_empty_array(engine, clean_db, cats):
    with engine.begin() as conn:
        with pytest.raises(IntegrityError):
            insert_rule(conn, cats=cats)


def test_status_check_rejects_unknown_state(engine, clean_db):
    with engine.begin() as conn:
        with pytest.raises(IntegrityError):
            insert_rule(conn, status="archived")


def test_id_defaults_to_uuid(engine, clean_db):
    with engine.begin() as conn:
        rule_id = insert_rule(conn)
    assert isinstance(rule_id, uuid.UUID)


def test_deduction_is_append_only(engine, clean_db):
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO academy_entitlement_deduction
                    (org_id, site_id, membership_level, deduct_count, quota_snapshot, term)
                VALUES (CAST(:org AS uuid), CAST(:site AS uuid), 'vip', 2, 12, '2026Q4')
                """
            ),
            {"org": str(ORG_ID), "site": str(SITE_ID)},
        )
    with engine.connect() as conn:
        with pytest.raises(DBAPIError) as update_error:
            conn.execute(text("UPDATE academy_entitlement_deduction SET deduct_count = 5"))
        conn.rollback()
        assert "append-only" in str(update_error.value)
        with pytest.raises(DBAPIError) as delete_error:
            conn.execute(text("DELETE FROM academy_entitlement_deduction"))
        conn.rollback()
        assert "append-only" in str(delete_error.value)

