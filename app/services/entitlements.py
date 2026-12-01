"""权益规则服务：创建、启用（同等级互斥）、停用、分组列表、余额与审计。"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.errors import ApiError
from app.models import (
    STATUS_ACTIVE,
    STATUS_INACTIVE,
    EntitlementDeduction,
    EntitlementRule,
    EntitlementRuleAudit,
)
from app.security import Principal


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def today_in_tz(tz_name: str) -> date:
    return datetime.now(ZoneInfo(tz_name)).date()


def rule_snapshot(rule: EntitlementRule) -> dict:
    """审计用的规则快照：变更前后各存一份，字段与接口出参同名。"""
    return {
        "membership_level": rule.membership_level,
        "courses_per_term": rule.courses_per_term,
        "applies_to_categories": list(rule.applies_to_categories),
        "effective_from": rule.effective_from.isoformat(),
        "status": rule.status,
    }


def _write_audit(
    session: Session,
    principal: Principal,
    rule: EntitlementRule,
    action: str,
    before: dict | None,
    after: dict | None,
) -> None:
    session.add(
        EntitlementRuleAudit(
            org_id=rule.org_id,
            site_id=rule.site_id,
            rule_id=rule.id,
            action=action,
            before_state=before,
            after_state=after,
            actor_id=principal.user_id,
            actor_roles=list(principal.roles),
            created_by=principal.user_id,
        )
    )


def _get_rule(
    session: Session, principal: Principal, rule_id: uuid.UUID, for_update: bool = False
) -> EntitlementRule | None:
    stmt = select(EntitlementRule).where(
        EntitlementRule.id == rule_id,
        EntitlementRule.org_id == principal.org_id,
        EntitlementRule.site_id == principal.site_id,
        EntitlementRule.deleted_at.is_(None),
    )
    if for_update:
        stmt = stmt.with_for_update()
    return session.scalars(stmt).one_or_none()


def create_rule(session: Session, principal: Principal, payload) -> EntitlementRule:
    """新建规则一律以 inactive 落库；启用必须显式调 activate，保证同等级只有一条生效。"""
    rule = EntitlementRule(
        org_id=principal.org_id,
        site_id=principal.site_id,
        membership_level=payload.membership_level,
        courses_per_term=payload.courses_per_term,
        applies_to_categories=list(payload.applies_to_categories),
        effective_from=payload.effective_from,
        status=STATUS_INACTIVE,
        created_by=principal.user_id,
    )
    try:
        session.add(rule)
        session.flush()
        _write_audit(session, principal, rule, "create", None, rule_snapshot(rule))
        session.commit()
    except Exception:
        session.rollback()
        raise
    session.refresh(rule)
    return rule


def activate_rule(session: Session, principal: Principal, rule_id: uuid.UUID) -> EntitlementRule:
    """启用：同一事务内先把同等级原 active 置为 inactive，再把本条置 active。"""
    try:
        rule = _get_rule(session, principal, rule_id, for_update=True)
        if rule is None:
            raise ApiError(404, "rule_not_found", "规则不存在或不属于当前租户")
        if rule.status == STATUS_ACTIVE:
            raise ApiError(409, "rule_already_active", "该规则已经是生效状态")
        previous = session.scalars(
            select(EntitlementRule)
            .where(
                EntitlementRule.org_id == principal.org_id,
                EntitlementRule.site_id == principal.site_id,
                EntitlementRule.membership_level == rule.membership_level,
                EntitlementRule.status == STATUS_ACTIVE,
                EntitlementRule.deleted_at.is_(None),
            )
            .order_by(EntitlementRule.id)
            .with_for_update()
        ).all()
        for stale in previous:
            before = rule_snapshot(stale)
            stale.status = STATUS_INACTIVE
            stale.updated_at = now_utc()
            _write_audit(session, principal, stale, "deactivate", before, rule_snapshot(stale))
        session.flush()
        before = rule_snapshot(rule)
        rule.status = STATUS_ACTIVE
        rule.updated_at = now_utc()
        _write_audit(session, principal, rule, "activate", before, rule_snapshot(rule))
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise ApiError(
            409,
            "rule_conflict",
            "同一会员等级已有生效规则（并发启用冲突），请重试",
        ) from exc
    except Exception:
        session.rollback()
        raise
    session.refresh(rule)
    return rule


def deactivate_rule(session: Session, principal: Principal, rule_id: uuid.UUID) -> EntitlementRule:
    try:
        rule = _get_rule(session, principal, rule_id, for_update=True)
        if rule is None:
            raise ApiError(404, "rule_not_found", "规则不存在或不属于当前租户")
        if rule.status == STATUS_INACTIVE:
            raise ApiError(409, "rule_already_inactive", "该规则已经是停用状态")
        before = rule_snapshot(rule)
        rule.status = STATUS_INACTIVE
        rule.updated_at = now_utc()
        _write_audit(session, principal, rule, "deactivate", before, rule_snapshot(rule))
        session.commit()
    except Exception:
        session.rollback()
        raise
    session.refresh(rule)
    return rule


def list_groups(
    session: Session, principal: Principal, levels: list[tuple[str, str | None]]
) -> list[dict]:
    """按 CRM 字典顺序分组：每组一条当前生效规则 + 历史规则列表，绝不拍平。"""
    rows = session.scalars(
        select(EntitlementRule)
        .where(
            EntitlementRule.org_id == principal.org_id,
            EntitlementRule.site_id == principal.site_id,
            EntitlementRule.deleted_at.is_(None),
        )
        .order_by(EntitlementRule.effective_from.desc(), EntitlementRule.created_at.desc())
    ).all()
    buckets: dict[str, list[EntitlementRule]] = {}
    for row in rows:
        buckets.setdefault(row.membership_level, []).append(row)
    order = {code: index for index, (code, _name) in enumerate(levels)}
    names = {code: name for code, name in levels}
    keys = sorted(buckets, key=lambda code: (order.get(code, len(order)), code))
    groups: list[dict] = []
    for code in keys:
        items = buckets[code]
        active = [item for item in items if item.status == STATUS_ACTIVE]
        history = [item for item in items if item.status != STATUS_ACTIVE]
        groups.append(
            {
                "membership_level": code,
                "level_name": names.get(code),
                "active_rule": active[0] if active else None,
                "active_count": len(active),
                "history": history,
            }
        )
    return groups


def sum_used(
    session: Session, principal: Principal, membership_level: str, term: str | None = None
) -> int:
    stmt = select(func.coalesce(func.sum(EntitlementDeduction.deduct_count), 0)).where(
        EntitlementDeduction.org_id == principal.org_id,
        EntitlementDeduction.site_id == principal.site_id,
        EntitlementDeduction.membership_level == membership_level,
        EntitlementDeduction.deleted_at.is_(None),
    )
    if term:
        stmt = stmt.where(EntitlementDeduction.term == term)
    return int(session.scalar(stmt) or 0)


def active_rule(session: Session, principal: Principal, membership_level: str) -> EntitlementRule | None:
    return session.scalars(
        select(EntitlementRule)
        .where(
            EntitlementRule.org_id == principal.org_id,
            EntitlementRule.site_id == principal.site_id,
            EntitlementRule.membership_level == membership_level,
            EntitlementRule.status == STATUS_ACTIVE,
            EntitlementRule.deleted_at.is_(None),
        )
        .order_by(EntitlementRule.effective_from.desc(), EntitlementRule.created_at.desc())
    ).first()


def get_balance(
    session: Session,
    principal: Principal,
    membership_level: str,
    used: int | None,
    term: str | None,
) -> dict:
    """余额 = max(0, 当前生效规则 quota - 已用门数)；流水只读，不因换规则回写。"""
    rule = active_rule(session, principal, membership_level)
    if rule is None:
        raise ApiError(404, "no_active_rule", f"会员等级 {membership_level} 没有生效中的权益规则")
    used_value = used if used is not None else sum_used(session, principal, membership_level, term)
    quota = rule.courses_per_term
    return {
        "membership_level": membership_level,
        "term": term,
        "quota": quota,
        "used": used_value,
        "remaining": max(0, quota - used_value),
        "over_quota": used_value > quota,
        "rule_id": rule.id,
        "effective_from": rule.effective_from,
    }


def list_audit(
    session: Session, principal: Principal, rule_id: uuid.UUID, limit: int = 100
) -> list[EntitlementRuleAudit]:
    if _get_rule(session, principal, rule_id) is None:
        raise ApiError(404, "rule_not_found", "规则不存在或不属于当前租户")
    return list(
        session.scalars(
            select(EntitlementRuleAudit)
            .where(
                EntitlementRuleAudit.org_id == principal.org_id,
                EntitlementRuleAudit.site_id == principal.site_id,
                EntitlementRuleAudit.rule_id == rule_id,
            )
            .order_by(EntitlementRuleAudit.created_at.desc())
            .limit(limit)
        ).all()
    )

