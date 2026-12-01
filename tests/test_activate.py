"""AC1：启用新规则后同等级只剩一条 active；事务、审计与重复启用。"""
from __future__ import annotations

import uuid

from sqlalchemy import text

from app.services import entitlements
from tests.conftest import DIRECTOR, ORG_ID, SITE_ID
from tests.helpers import RULES, activate, create_rule, deactivate, fetch_rule


def active_count(session, level: str) -> int:
    return session.execute(
        text(
            """
            SELECT count(*) FROM academy_entitlement_rule
            WHERE org_id = CAST(:org AS uuid) AND site_id = CAST(:site AS uuid)
              AND membership_level = :level AND status = 'active' AND deleted_at IS NULL
            """
        ),
        {"org": str(ORG_ID), "site": str(SITE_ID), "level": level},
    ).scalar_one()


def test_ac1_second_activation_leaves_single_active_rule(client, session):
    first = create_rule(client, DIRECTOR, courses_per_term=8)
    assert activate(client, DIRECTOR, first["id"]).status_code == 200
    second = create_rule(client, DIRECTOR, courses_per_term=16)
    response = activate(client, DIRECTOR, second["id"])
    assert response.status_code == 200
    assert response.json()["status"] == "active"
    assert active_count(session, "vip") == 1
    assert fetch_rule(client, DIRECTOR, first["id"])["status"] == "inactive"
    group = client.get(RULES, headers=DIRECTOR).json()[0]
    assert group["active_rule"]["id"] == second["id"]
    assert group["active_count"] == 1


def test_activation_writes_before_after_audit(client, session):
    first = create_rule(client, DIRECTOR)
    activate(client, DIRECTOR, first["id"])
    rows = session.execute(
        text(
            """
            SELECT action, before_state, after_state FROM academy_entitlement_rule_audit
            WHERE rule_id = CAST(:rid AS uuid) ORDER BY created_at
            """
        ),
        {"rid": first["id"]},
    ).all()
    actions = [row.action for row in rows]
    assert actions == ["create", "activate"]
    assert rows[0].before_state is None
    assert rows[1].before_state["status"] == "inactive"
    assert rows[1].after_state["status"] == "active"


def test_cascade_audits_the_deactivated_previous_rule(client, session):
    first = create_rule(client, DIRECTOR)
    activate(client, DIRECTOR, first["id"])
    second = create_rule(client, DIRECTOR, courses_per_term=20)
    activate(client, DIRECTOR, second["id"])
    old_rows = session.execute(
        text(
            """
            SELECT action, before_state, after_state FROM academy_entitlement_rule_audit
            WHERE rule_id = CAST(:rid AS uuid) AND action = 'deactivate'
            """
        ),
        {"rid": first["id"]},
    ).all()
    assert len(old_rows) == 1
    assert old_rows[0].before_state["status"] == "active"
    assert old_rows[0].after_state["status"] == "inactive"


def test_activating_twice_returns_409(client):
    rule = create_rule(client, DIRECTOR)
    assert activate(client, DIRECTOR, rule["id"]).status_code == 200
    response = activate(client, DIRECTOR, rule["id"])
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "rule_already_active"


def test_activation_of_unknown_rule_returns_404(client):
    response = activate(client, DIRECTOR, str(uuid.uuid4()))
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "rule_not_found"


def test_activation_failure_rolls_back_the_previous_rule(client, session, monkeypatch):
    first = create_rule(client, DIRECTOR)
    activate(client, DIRECTOR, first["id"])
    second = create_rule(client, DIRECTOR, courses_per_term=18)
    original = entitlements._write_audit

    def boom(session_, principal, rule, action, before, after):
        if action == "activate":
            raise RuntimeError("注入的写入失败")
        return original(session_, principal, rule, action, before, after)

    monkeypatch.setattr(entitlements, "_write_audit", boom)
    response = activate(client, DIRECTOR, second["id"])
    assert response.status_code == 500
    monkeypatch.setattr(entitlements, "_write_audit", original)
    assert fetch_rule(client, DIRECTOR, first["id"])["status"] == "active"
    assert fetch_rule(client, DIRECTOR, second["id"])["status"] == "inactive"
    assert active_count(session, "vip") == 1


def test_activation_of_one_level_does_not_touch_another(client, session):
    vip = create_rule(client, DIRECTOR, membership_level="vip")
    premium = create_rule(client, DIRECTOR, membership_level="premium")
    activate(client, DIRECTOR, vip["id"])
    activate(client, DIRECTOR, premium["id"])
    assert active_count(session, "vip") == 1
    assert active_count(session, "premium") == 1


def test_deactivate_then_activate_again(client):
    rule = create_rule(client, DIRECTOR)
    activate(client, DIRECTOR, rule["id"])
    response = deactivate(client, DIRECTOR, rule["id"])
    assert response.status_code == 200
    assert response.json()["status"] == "inactive"
    again = deactivate(client, DIRECTOR, rule["id"])
    assert again.status_code == 409
    assert again.json()["detail"]["code"] == "rule_already_inactive"
    assert activate(client, DIRECTOR, rule["id"]).status_code == 200


def test_concurrent_unique_violation_maps_to_409(client, monkeypatch):
    """并发启用撞上部分唯一索引时，接口回 409 而不是 500，且旧规则保持生效。"""
    from sqlalchemy.exc import IntegrityError

    from app.services import entitlements

    first = create_rule(client, DIRECTOR)
    activate(client, DIRECTOR, first["id"])
    second = create_rule(client, DIRECTOR, courses_per_term=7)
    original = entitlements._write_audit

    def boom(session_, principal, rule, action, before, after):
        if action == "activate":
            raise IntegrityError(
                "UPDATE academy_entitlement_rule",
                {},
                Exception("duplicate key value violates unique constraint uq_acad_entitlement_rule_active_level"),
            )
        return original(session_, principal, rule, action, before, after)

    monkeypatch.setattr(entitlements, "_write_audit", boom)
    response = activate(client, DIRECTOR, second["id"])
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "rule_conflict"
    monkeypatch.setattr(entitlements, "_write_audit", original)
    assert fetch_rule(client, DIRECTOR, first["id"])["status"] == "active"
    assert fetch_rule(client, DIRECTOR, second["id"])["status"] == "inactive"
