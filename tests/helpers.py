"""用例共用的小工具：请求体、建规则、查库。"""
from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

RULES = "/api/admin/academy/entitlement-rules"


def server_today() -> date:
    return datetime.now(ZoneInfo("Asia/Shanghai")).date()


def rule_body(**overrides) -> dict:
    body = {
        "membership_level": "vip",
        "courses_per_term": 12,
        "applies_to_categories": ["企业管理"],
        "effective_from": server_today().isoformat(),
    }
    body.update(overrides)
    return body


def create_rule(client, headers, **overrides) -> dict:
    response = client.post(RULES, json=rule_body(**overrides), headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def activate(client, headers, rule_id: str):
    return client.post(f"{RULES}/{rule_id}/activate", headers=headers)


def deactivate(client, headers, rule_id: str):
    return client.post(f"{RULES}/{rule_id}/deactivate", headers=headers)


def fetch_rule(client, headers, rule_id: str) -> dict:
    """列表接口里按 id 找规则：接口没有单条 GET，列表就是唯一读入口。"""
    listing = client.get(RULES, headers=headers)
    assert listing.status_code == 200, listing.text
    for group in listing.json():
        if group["active_rule"] and group["active_rule"]["id"] == rule_id:
            return group["active_rule"]
        for item in group["history"]:
            if item["id"] == rule_id:
                return item
    raise AssertionError(f"规则 {rule_id} 不在列表里")

