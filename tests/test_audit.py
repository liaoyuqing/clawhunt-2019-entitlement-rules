"""审计：create / activate / deactivate 三段快照与审计读取接口。"""
from __future__ import annotations

import uuid

from tests.conftest import DIRECTOR
from tests.helpers import RULES, activate, create_rule, deactivate


def test_create_audit_has_null_before_and_full_after(client):
    rule = create_rule(client, DIRECTOR)
    rows = client.get(f"{RULES}/{rule['id']}/audit", headers=DIRECTOR).json()
    assert len(rows) == 1
    row = rows[0]
    assert row["action"] == "create"
    assert row["before_state"] is None
    assert row["after_state"] == {
        "membership_level": "vip",
        "courses_per_term": 12,
        "applies_to_categories": ["企业管理"],
        "effective_from": rule["effective_from"],
        "status": "inactive",
    }
    assert row["actor_id"] == "u-ops-director"
    assert row["actor_roles"] == ["academy_director"]


def test_audit_lists_newest_first(client):
    rule = create_rule(client, DIRECTOR)
    activate(client, DIRECTOR, rule["id"])
    deactivate(client, DIRECTOR, rule["id"])
    rows = client.get(f"{RULES}/{rule['id']}/audit", headers=DIRECTOR).json()
    assert [row["action"] for row in rows] == ["deactivate", "activate", "create"]
    assert rows[0]["before_state"]["status"] == "active"
    assert rows[0]["after_state"]["status"] == "inactive"


def test_audit_limit_is_applied(client):
    rule = create_rule(client, DIRECTOR)
    activate(client, DIRECTOR, rule["id"])
    rows = client.get(f"{RULES}/{rule['id']}/audit", params={"limit": 1}, headers=DIRECTOR).json()
    assert len(rows) == 1
    assert rows[0]["action"] == "activate"


def test_audit_of_unknown_rule_is_404(client):
    response = client.get(f"{RULES}/{uuid.uuid4()}/audit", headers=DIRECTOR)
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "rule_not_found"
