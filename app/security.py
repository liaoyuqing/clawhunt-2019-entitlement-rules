"""S2-IAM 桩：从请求头解析主体与租户，按角色到权限的映射做鉴权。

真实对接点：S2-IAM 下发 token 后，由网关把 user / org / site / roles 写进同名请求头，
本模块只认这四个头；换成 JWT 校验时替换 get_principal() 的实现即可。
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Header

from app.errors import ApiError, forbidden

PERMISSION_READ = "academy.entitlement.read"
PERMISSION_CONFIG = "academy.entitlement.config"

ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    "academy_director": frozenset({PERMISSION_READ, PERMISSION_CONFIG}),
    "academy_specialist": frozenset({PERMISSION_READ}),
    "academy_auditor": frozenset({PERMISSION_READ}),
}


@dataclass(frozen=True)
class Principal:
    user_id: str
    org_id: uuid.UUID
    site_id: uuid.UUID
    roles: tuple[str, ...]

    @property
    def permissions(self) -> frozenset[str]:
        granted: set[str] = set()
        for role in self.roles:
            granted |= ROLE_PERMISSIONS.get(role, frozenset())
        return frozenset(granted)

    def can(self, permission: str) -> bool:
        return permission in self.permissions


def _parse_uuid(raw: str | None, header: str) -> uuid.UUID:
    if not raw or not raw.strip():
        raise ApiError(422, "tenant_header_missing", f"缺少请求头 {header}")
    try:
        return uuid.UUID(raw.strip())
    except ValueError as exc:
        raise ApiError(422, "tenant_header_invalid", f"请求头 {header} 不是合法 UUID") from exc


def get_principal(
    x_user_id: Annotated[str | None, Header(alias="X-User-Id")] = None,
    x_roles: Annotated[str | None, Header(alias="X-Roles")] = None,
    x_org_id: Annotated[str | None, Header(alias="X-Org-Id")] = None,
    x_site_id: Annotated[str | None, Header(alias="X-Site-Id")] = None,
) -> Principal:
    """401 在租户与权限之前判定；角色为空的主体没有任何权限。"""
    if not x_user_id or not x_user_id.strip():
        raise ApiError(401, "unauthenticated", "缺少 X-User-Id")
    roles = tuple(sorted({part.strip() for part in (x_roles or "").split(",") if part.strip()}))
    return Principal(
        user_id=x_user_id.strip(),
        org_id=_parse_uuid(x_org_id, "X-Org-Id"),
        site_id=_parse_uuid(x_site_id, "X-Site-Id"),
        roles=roles,
    )


def require(permission: str):
    def dependency(principal: Principal = Depends(get_principal)) -> Principal:
        if not principal.can(permission):
            raise forbidden(permission, principal.roles)
        return principal

    return dependency


ReadActor = Annotated[Principal, Depends(require(PERMISSION_READ))]
ConfigActor = Annotated[Principal, Depends(require(PERMISSION_CONFIG))]
