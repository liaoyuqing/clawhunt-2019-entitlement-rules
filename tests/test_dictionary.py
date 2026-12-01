"""CRM 字典：内置桩、HTTP 客户端、字典不可用时的 503 与列表降级。"""
from __future__ import annotations

import httpx
import pytest

from app.integrations.crm_dict import (
    EMBEDDED_LEVELS,
    DictionaryUnavailable,
    EmbeddedDictionary,
    HttpDictionary,
)
from tests.conftest import DIRECTOR
from tests.helpers import create_rule, rule_body

RULES = "/api/admin/academy/entitlement-rules"


class DownDictionary:
    def fetch_levels(self):
        raise DictionaryUnavailable("CRM 字典接口不可用（演练）")


def test_embedded_dictionary_has_five_levels():
    levels = EmbeddedDictionary().fetch_levels()
    assert [level.code for level in levels] == ["basic", "standard", "premium", "vip", "strategic"]
    assert len(EMBEDDED_LEVELS) == 5


def test_internal_stub_matches_crm_contract(client):
    response = client.get("/internal/dict/membership-levels")
    assert response.status_code == 200
    levels = response.json()["levels"]
    assert [level["code"] for level in levels][0] == "basic"
    assert all({"code", "name", "order"} <= set(level) for level in levels)


def test_http_dictionary_parses_levels():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/internal/dict/membership-levels"
        return httpx.Response(
            200,
            json={"levels": [{"code": "vip", "name": "尊享会员", "order": 40}]},
        )

    client = HttpDictionary("https://crm.example.internal", transport=httpx.MockTransport(handler))
    levels = client.fetch_levels()
    assert [level.code for level in levels] == ["vip"]


def test_http_dictionary_failure_raises():
    transport = httpx.MockTransport(lambda request: httpx.Response(500, json={"error": "boom"}))
    client = HttpDictionary("https://crm.example.internal", transport=transport)
    with pytest.raises(DictionaryUnavailable):
        client.fetch_levels()


def test_create_returns_503_when_dictionary_is_down(client, monkeypatch):
    monkeypatch.setattr(client.app.state, "dictionary", DownDictionary())
    response = client.post(RULES, json=rule_body(), headers=DIRECTOR)
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "crm_dictionary_unavailable"


def test_list_degrades_when_dictionary_is_down(client, monkeypatch):
    rule = create_rule(client, DIRECTOR)
    monkeypatch.setattr(client.app.state, "dictionary", DownDictionary())
    response = client.get(RULES, headers=DIRECTOR)
    assert response.status_code == 200
    group = response.json()[0]
    assert group["membership_level"] == rule["membership_level"]
    assert group["level_name"] is None

