"""AC2：新 quota 小于已用门数时 remaining 返回 0，不返回负数。"""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from app.models import EntitlementDeduction
from tests.conftest import DIRECTOR, ORG_ID, SITE_ID
from tests.helpers import RULES, activate, create_rule

BALANCE = f"{RULES}/balance"


def add_usage(session, count: int, level: str = "vip", term: str | None = None, quota: int | None = None) -> None:
    session.add(
        EntitlementDeduction(
            org_id=ORG_ID,
            site_id=SITE_ID,
            membership_level=level,
            term=term,
            deduct_count=count,
            quota_snapshot=quota,
            source="course_booking",
            occurred_at=datetime.now(timezone.utc),
        )
    )
    session.commit()


def active_rule(client, **overrides) -> dict:
    rule = create_rule(client, DIRECTOR, **overrides)
    assert activate(client, DIRECTOR, rule["id"]).status_code == 200
    return rule


def test_ac2_remaining_is_zero_when_used_exceeds_quota(client):
    rule = active_rule(client, courses_per_term=3)
    response = client.get(BALANCE, params={"membership_level": "vip", "used": 5}, headers=DIRECTOR)
    assert response.status_code == 200
    body = response.json()
    assert body["quota"] == 3
    assert body["used"] == 5
    assert body["remaining"] == 0
    assert body["over_quota"] is True
    assert body["rule_id"] == rule["id"]


def test_remaining_is_zero_when_exactly_exhausted(client):
    active_rule(client, courses_per_term=4)
    body = client.get(BALANCE, params={"membership_level": "vip", "used": 4}, headers=DIRECTOR).json()
    assert body["remaining"] == 0
    assert body["over_quota"] is False


def test_remaining_is_difference_when_under_quota(client):
    active_rule(client, courses_per_term=10)
    body = client.get(BALANCE, params={"membership_level": "vip", "used": 4}, headers=DIRECTOR).json()
    assert body["remaining"] == 6
    assert body["over_quota"] is False


def test_used_defaults_to_append_only_ledger(client, session):
    active_rule(client, courses_per_term=5)
    add_usage(session, 4)
    add_usage(session, 3)
    body = client.get(BALANCE, params={"membership_level": "vip"}, headers=DIRECTOR).json()
    assert body["used"] == 7
    assert body["remaining"] == 0
    assert body["over_quota"] is True


def test_ledger_supports_term_filter(client, session):
    active_rule(client, courses_per_term=10)
    add_usage(session, 4, term="2026Q4")
    add_usage(session, 3, term="2027Q1")
    body = client.get(
        BALANCE, params={"membership_level": "vip", "term": "2026Q4"}, headers=DIRECTOR
    ).json()
    assert body["used"] == 4
    assert body["remaining"] == 6
    assert body["term"] == "2026Q4"


def test_balance_without_active_rule_is_404(client):
    create_rule(client, DIRECTOR)
    response = client.get(BALANCE, params={"membership_level": "vip"}, headers=DIRECTOR)
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "no_active_rule"


@pytest.mark.parametrize("used", [-1, -100])
def test_negative_used_is_422(client, used):
    active_rule(client, courses_per_term=6)
    response = client.get(BALANCE, params={"membership_level": "vip", "used": used}, headers=DIRECTOR)
    assert response.status_code == 422


def test_rule_change_does_not_rewrite_ledger(client, session):
    from sqlalchemy import text

    active_rule(client, courses_per_term=12)
    add_usage(session, 1, quota=12)
    before = session.execute(
        text("SELECT deduct_count, quota_snapshot FROM academy_entitlement_deduction")
    ).all()
    new_rule = active_rule(client, courses_per_term=3)
    after = session.execute(
        text("SELECT deduct_count, quota_snapshot FROM academy_entitlement_deduction")
    ).all()
    assert [(row.deduct_count, row.quota_snapshot) for row in before] == [
        (row.deduct_count, row.quota_snapshot) for row in after
    ]
    body = client.get(BALANCE, params={"membership_level": "vip"}, headers=DIRECTOR).json()
    assert body["rule_id"] == new_rule["id"]
    assert body["quota"] == 3
    assert body["used"] == 1
    assert body["remaining"] == 2
