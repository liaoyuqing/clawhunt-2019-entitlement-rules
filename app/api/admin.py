"""权益规则管理接口：前缀 /api/admin/academy/entitlement-rules。"""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from fastapi.exceptions import RequestValidationError
from sqlalchemy.orm import Session

from app.api.deps import (
    DictionaryDep,
    RuntimeSettingsDep,
    SessionDep,
    strict_levels,
    tolerant_levels,
)
from app.errors import ApiError
from app.schemas import AuditOut, BalanceOut, GroupOut, RuleCreate, RuleOut
from app.security import ConfigActor, ReadActor
from app.services import entitlements

router = APIRouter(prefix="/api/admin/academy/entitlement-rules", tags=["academy-entitlement-rules"])


@router.get("", response_model=list[GroupOut])
def list_rules(
    principal: ReadActor,
    session: Annotated[Session, SessionDep],
    dictionary: Annotated[object, DictionaryDep],
):
    """按会员等级分组：每组给当前生效规则与历史规则。"""
    levels = [(level.code, level.name) for level in tolerant_levels(dictionary)]
    return entitlements.list_groups(session, principal, levels)


@router.post("", response_model=RuleOut, status_code=status.HTTP_201_CREATED)
def create_rule(
    payload: RuleCreate,
    principal: ConfigActor,
    session: Annotated[Session, SessionDep],
    dictionary: Annotated[object, DictionaryDep],
    settings: Annotated[object, RuntimeSettingsDep],
):
    levels = strict_levels(dictionary)
    known = {level.code for level in levels}
    if payload.membership_level not in known:
        raise RequestValidationError(
            [
                {
                    "type": "value_error",
                    "loc": ("body", "membership_level"),
                    "msg": f"会员等级 {payload.membership_level} 不在 CRM 字典内",
                    "input": payload.membership_level,
                }
            ]
        )
    today = entitlements.today_in_tz(settings.timezone)
    if payload.effective_from < today:
        raise RequestValidationError(
            [
                {
                    "type": "value_error",
                    "loc": ("body", "effective_from"),
                    "msg": f"effective_from 不能早于服务端今天 {today.isoformat()}",
                    "input": payload.effective_from.isoformat(),
                }
            ]
        )
    return entitlements.create_rule(session, principal, payload)


@router.get("/balance", response_model=BalanceOut)
def read_balance(
    principal: ReadActor,
    session: Annotated[Session, SessionDep],
    membership_level: str = Query(min_length=1, max_length=64),
    used: int | None = Query(default=None, ge=0),
    term: str | None = Query(default=None, max_length=32),
):
    """余额接口：不传 used 时按只追加流水汇总；remaining 恒 >= 0。"""
    return entitlements.get_balance(session, principal, membership_level, used, term)


@router.post("/{rule_id}/activate", response_model=RuleOut)
def activate_rule(
    rule_id: uuid.UUID,
    principal: ConfigActor,
    session: Annotated[Session, SessionDep],
):
    """启用：同一事务内先停用同等级原 active 规则，再启用本条。"""
    return entitlements.activate_rule(session, principal, rule_id)


@router.post("/{rule_id}/deactivate", response_model=RuleOut)
def deactivate_rule(
    rule_id: uuid.UUID,
    principal: ConfigActor,
    session: Annotated[Session, SessionDep],
):
    return entitlements.deactivate_rule(session, principal, rule_id)


@router.get("/{rule_id}/audit", response_model=list[AuditOut])
def read_audit(
    rule_id: uuid.UUID,
    principal: ReadActor,
    session: Annotated[Session, SessionDep],
    limit: int = Query(default=100, ge=1, le=500),
):
    """变更审计：before_state / after_state 全量快照，按时间倒序。"""
    return entitlements.list_audit(session, principal, rule_id, limit)

