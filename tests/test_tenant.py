"""租户隔离：部分唯一索引按 org + site 生效，跨租户一律看不到。"""
from __future__ import annotations

from sqlalchemy import text

from tests.conftest import DIRECTOR, OTHER_ORG_ID, OTHER_SITE_ID, SITE_ID, auth_headers
from tests.helpers import RULES, activate, create_rule, fetch_rule

OTHER_DIRECTOR = auth_headers("academy_director", "u-other-director", OTHER_ORG_ID, OTHER_SITE_ID)


def test_same_level_can_be_active_in_two_orgs(client, session):
    mine = create_rule(client, DIRECTOR)
    theirs = create_rule(client, OTHER_DIRECTOR)
    assert activate(client, DIRECTOR, mine["id"]).status_code == 200
    assert activate(client, OTHER_DIRECTOR, theirs["id"]).status_code == 200
    counts = session.execute(
        text(
            """
            SELECT org_id::text AS org, count(*) AS total FROM academy_entitlement_rule
            WHERE membership_level = 'vip' AND status = 'active' AND deleted_at IS NULL
            GROUP BY org_id
            """
        )
    ).all()
    assert {row.total for row in counts} == {1}
    assert len(counts) == 2


def test_listing_is_scoped_to_the_calling_tenant(client):
    create_rule(client, DIRECTOR)
    response = client.get(RULES, headers=OTHER_DIRECTOR)
    assert response.status_code == 200
    assert response.json() == []


def test_other_tenant_rule_is_not_readable_by_id(client):
    mine = create_rule(client, DIRECTOR)
    assert fetch_rule(client, DIRECTOR, mine["id"])["id"] == mine["id"]
    response = activate(client, OTHER_DIRECTOR, mine["id"])
    assert response.status_code == 404


def test_other_tenant_audit_is_404(client):
    mine = create_rule(client, DIRECTOR)
    response = client.get(f"{RULES}/{mine['id']}/audit", headers=OTHER_DIRECTOR)
    assert response.status_code == 404


def test_site_scope_is_part_of_the_identity(client, session):
    mine = create_rule(client, DIRECTOR)
    other_site = auth_headers("academy_director", "u-other-site", org=OTHER_ORG_ID, site=OTHER_SITE_ID)
    assert client.get(RULES, headers=other_site).json() == []
    assert OTHER_SITE_ID != SITE_ID
    response = activate(client, other_site, mine["id"])
    assert response.status_code == 404
