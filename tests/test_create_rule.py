"""POST 新建：字段边界、字典校验、生效日期与服务端时区。"""
from __future__ import annotations

import uuid
from datetime import timedelta

import pytest

from tests.conftest import DIRECTOR, ORG_ID, SITE_ID
from tests.helpers import RULES, create_rule, rule_body, server_today


def test_create_returns_inactive_draft(client):
    rule = create_rule(client, DIRECTOR)
    assert rule["status"] == "inactive"
    assert rule["membership_level"] == "vip"
    assert rule["courses_per_term"] == 12
    assert rule["applies_to_categories"] == ["企业管理"]
    assert rule["created_by"] == "u-ops-director"
    assert uuid.UUID(rule["id"])
    assert rule["org_id"] == str(ORG_ID) and rule["site_id"] == str(SITE_ID)


@pytest.mark.parametrize("qty", [0, 50])
def test_courses_per_term_boundaries_are_accepted(client, qty):
    rule = create_rule(client, DIRECTOR, courses_per_term=qty)
    assert rule["courses_per_term"] == qty


@pytest.mark.parametrize("qty", [-1, 51])
def test_courses_per_term_out_of_range_is_422(client, qty):
    response = client.post(RULES, json=rule_body(courses_per_term=qty), headers=DIRECTOR)
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "courses_per_term"]


def test_unknown_membership_level_is_422_with_field(client):
    response = client.post(RULES, json=rule_body(membership_level="platinum"), headers=DIRECTOR)
    assert response.status_code == 422
    detail = response.json()["detail"][0]
    assert detail["loc"] == ["body", "membership_level"]
    assert "platinum" in detail["msg"]


def test_empty_categories_is_422_with_field(client):
    response = client.post(RULES, json=rule_body(applies_to_categories=[]), headers=DIRECTOR)
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "applies_to_categories"]


def test_blank_category_is_rejected(client):
    response = client.post(RULES, json=rule_body(applies_to_categories=["  "]), headers=DIRECTOR)
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "applies_to_categories"]


def test_over_long_category_is_rejected(client):
    response = client.post(RULES, json=rule_body(applies_to_categories=["类" * 65]), headers=DIRECTOR)
    assert response.status_code == 422


def test_categories_are_deduplicated_and_trimmed(client):
    rule = create_rule(client, DIRECTOR, applies_to_categories=["企业管理", " 企业管理 ", " 领导力 "])
    assert rule["applies_to_categories"] == ["企业管理", "领导力"]


def test_more_than_twenty_categories_is_rejected(client):
    categories = [f"类目{index}" for index in range(21)]
    response = client.post(RULES, json=rule_body(applies_to_categories=categories), headers=DIRECTOR)
    assert response.status_code == 422


def test_effective_from_yesterday_is_422(client):
    yesterday = (server_today() - timedelta(days=1)).isoformat()
    response = client.post(RULES, json=rule_body(effective_from=yesterday), headers=DIRECTOR)
    assert response.status_code == 422
    detail = response.json()["detail"][0]
    assert detail["loc"] == ["body", "effective_from"]
    assert "不能早于" in detail["msg"]


def test_effective_from_today_and_future_are_accepted(client):
    today = server_today().isoformat()
    future = (server_today() + timedelta(days=30)).isoformat()
    assert create_rule(client, DIRECTOR, membership_level="basic", effective_from=today)["effective_from"] == today
    assert create_rule(client, DIRECTOR, membership_level="vip", effective_from=future)["effective_from"] == future


def test_duplicate_effective_rules_allowed_as_drafts(client):
    first = create_rule(client, DIRECTOR)
    second = create_rule(client, DIRECTOR, courses_per_term=20)
    assert first["id"] != second["id"]
    assert first["status"] == second["status"] == "inactive"
