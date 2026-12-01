"""GET 列表：按会员等级分组，当前生效与历史分开，不拍平。"""
from __future__ import annotations

from datetime import timedelta

from tests.conftest import DIRECTOR
from tests.helpers import RULES, activate, create_rule, server_today


def test_empty_list_returns_no_groups(client):
    response = client.get(RULES, headers=DIRECTOR)
    assert response.status_code == 200
    assert response.json() == []


def test_group_keeps_active_and_history_separate(client):
    old = create_rule(client, DIRECTOR, courses_per_term=8)
    activate(client, DIRECTOR, old["id"])
    draft = create_rule(client, DIRECTOR, courses_per_term=14)
    groups = client.get(RULES, headers=DIRECTOR).json()
    assert len(groups) == 1
    group = groups[0]
    assert group["membership_level"] == "vip"
    assert group["level_name"] == "尊享会员"
    assert group["active_count"] == 1
    assert group["active_rule"]["id"] == old["id"]
    assert [item["id"] for item in group["history"]] == [draft["id"]]


def test_groups_follow_dictionary_order(client):
    vip = create_rule(client, DIRECTOR, membership_level="vip")
    basic = create_rule(client, DIRECTOR, membership_level="basic")
    activate(client, DIRECTOR, vip["id"])
    activate(client, DIRECTOR, basic["id"])
    groups = client.get(RULES, headers=DIRECTOR).json()
    assert [group["membership_level"] for group in groups] == ["basic", "vip"]


def test_history_is_ordered_by_effective_from_desc(client):
    near = (server_today() + timedelta(days=2)).isoformat()
    far = (server_today() + timedelta(days=9)).isoformat()
    draft_near = create_rule(client, DIRECTOR, effective_from=near)
    draft_far = create_rule(client, DIRECTOR, effective_from=far)
    group = client.get(RULES, headers=DIRECTOR).json()[0]
    assert [item["id"] for item in group["history"]] == [draft_far["id"], draft_near["id"]]


def test_soft_deleted_rule_leaves_the_listing(client, session):
    from sqlalchemy import text

    rule = create_rule(client, DIRECTOR)
    session.execute(
        text("UPDATE academy_entitlement_rule SET deleted_at = now() WHERE id = CAST(:id AS uuid)"),
        {"id": rule["id"]},
    )
    session.commit()
    assert client.get(RULES, headers=DIRECTOR).json() == []
