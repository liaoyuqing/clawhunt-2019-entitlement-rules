"""AC3：运营专员调用 activate 返回 403，运营主管 200 作对照。"""
from __future__ import annotations

from tests.conftest import DIRECTOR, SPECIALIST, auth_headers
from tests.helpers import RULES, activate, create_rule, rule_body


def test_ac3_specialist_activation_is_forbidden(client):
    rule = create_rule(client, DIRECTOR)
    response = activate(client, SPECIALIST, rule["id"])
    assert response.status_code == 403
    detail = response.json()["detail"]
    assert detail["code"] == "forbidden"
    assert detail["required_permission"] == "academy.entitlement.config"
    assert detail["roles"] == ["academy_specialist"]


def test_director_activation_is_allowed_as_contrast(client):
    rule = create_rule(client, DIRECTOR)
    response = activate(client, DIRECTOR, rule["id"])
    assert response.status_code == 200
    assert response.json()["status"] == "active"


def test_specialist_create_is_forbidden(client):
    response = client.post(RULES, json=rule_body(), headers=SPECIALIST)
    assert response.status_code == 403
    assert response.json()["detail"]["required_permission"] == "academy.entitlement.config"


def test_specialist_deactivate_is_forbidden(client):
    rule = create_rule(client, DIRECTOR)
    activate(client, DIRECTOR, rule["id"])
    response = client.post(f"{RULES}/{rule['id']}/deactivate", headers=SPECIALIST)
    assert response.status_code == 403


def test_forbidden_activation_does_not_change_database(client, session):
    import uuid

    from sqlalchemy import text

    rule = create_rule(client, DIRECTOR)
    activate(client, SPECIALIST, rule["id"])

    def count(sql: str) -> int:
        return session.execute(text(sql), {"rid": rule["id"]}).scalar_one()

    assert count("SELECT count(*) FROM academy_entitlement_rule WHERE id = CAST(:rid AS uuid) AND status = 'active'") == 0
    assert count("SELECT count(*) FROM academy_entitlement_rule_audit WHERE rule_id = CAST(:rid AS uuid) AND action = 'activate'") == 0
    assert uuid.UUID(rule["id"])


def test_specialist_can_read_listing(client):
    create_rule(client, DIRECTOR)
    response = client.get(RULES, headers=SPECIALIST)
    assert response.status_code == 200
    assert len(response.json()) == 1


def test_missing_user_header_is_401(client):
    response = client.get(RULES, headers={"X-Roles": "academy_director"})
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "unauthenticated"


def test_empty_roles_is_403(client):
    headers = auth_headers(roles="", user="u-unknown")
    response = client.get(RULES, headers=headers)
    assert response.status_code == 403


def test_unknown_role_has_no_permission(client):
    headers = auth_headers(roles="guest_reader", user="u-guest")
    response = client.get(RULES, headers=headers)
    assert response.status_code == 403


def test_malformed_org_header_is_422(client):
    headers = {
        "X-User-Id": "u-ops-director",
        "X-Roles": "academy_director",
        "X-Org-Id": "not-a-uuid",
        "X-Site-Id": str(auth_headers()["X-Site-Id"]),
    }
    response = client.get(RULES, headers=headers)
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "tenant_header_invalid"


def test_missing_site_header_is_422(client):
    headers = auth_headers()
    headers.pop("X-Site-Id")
    response = client.get(RULES, headers=headers)
    assert response.status_code == 422
