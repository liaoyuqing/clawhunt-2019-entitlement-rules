"""ORM 模型：权益规则、规则变更审计、门数扣减流水（只追加）。"""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    Index,
    Integer,
    SmallInteger,
    String,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

STATUS_ACTIVE = "active"
STATUS_INACTIVE = "inactive"


class Base(DeclarativeBase):
    pass


class TimestampMixin:
    """统一七列里的五个：created_at / created_by / updated_at / deleted_at（id 在子类）。"""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    created_by: Mapped[str | None] = mapped_column(String(64))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EntitlementRule(TimestampMixin, Base):
    """会籍档位权益规则：一个租户的同一等级最多一条 active（部分唯一索引兜底）。"""

    __tablename__ = "academy_entitlement_rule"
    __table_args__ = (
        CheckConstraint(
            "courses_per_term >= 0 AND courses_per_term <= 50",
            name="ck_acad_entitlement_rule_courses_range",
        ),
        CheckConstraint(
            "jsonb_typeof(applies_to_categories) = 'array'"
            " AND jsonb_array_length(applies_to_categories) >= 1",
            name="ck_acad_entitlement_rule_categories_non_empty",
        ),
        CheckConstraint(
            "status IN ('active', 'inactive')",
            name="ck_acad_entitlement_rule_status",
        ),
        Index(
            "uq_acad_entitlement_rule_active_level",
            "org_id",
            "site_id",
            "membership_level",
            unique=True,
            postgresql_where=text("status = 'active' AND deleted_at IS NULL"),
        ),
        Index(
            "ix_acad_entitlement_rule_scope_level",
            "org_id",
            "site_id",
            "membership_level",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    org_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    site_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    membership_level: Mapped[str] = mapped_column(String(64), nullable=False)
    courses_per_term: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    applies_to_categories: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=text("'inactive'")
    )


class EntitlementRuleAudit(TimestampMixin, Base):
    """规则变更审计：before_state / after_state 记录整条规则快照。"""

    __tablename__ = "academy_entitlement_rule_audit"
    __table_args__ = (
        CheckConstraint(
            "action IN ('create', 'activate', 'deactivate')",
            name="ck_acad_entitlement_rule_audit_action",
        ),
        Index(
            "ix_acad_entitlement_rule_audit_rule",
            "org_id",
            "site_id",
            "rule_id",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    org_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    site_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    rule_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    action: Mapped[str] = mapped_column(String(16), nullable=False)
    before_state: Mapped[dict | None] = mapped_column(JSONB)
    after_state: Mapped[dict | None] = mapped_column(JSONB)
    actor_id: Mapped[str] = mapped_column(String(64), nullable=False)
    actor_roles: Mapped[list[str]] = mapped_column(JSONB, nullable=False)


class EntitlementDeduction(TimestampMixin, Base):
    """门数扣减流水：只追加，迁移里装了 BEFORE UPDATE/DELETE 触发器。"""

    __tablename__ = "academy_entitlement_deduction"
    __table_args__ = (
        CheckConstraint("deduct_count > 0", name="ck_acad_entitlement_deduction_positive"),
        Index(
            "ix_acad_entitlement_deduction_scope_level",
            "org_id",
            "site_id",
            "membership_level",
            "term",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    org_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    site_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    membership_level: Mapped[str] = mapped_column(String(64), nullable=False)
    term: Mapped[str | None] = mapped_column(String(32))
    deduct_count: Mapped[int] = mapped_column(Integer, nullable=False)
    quota_snapshot: Mapped[int | None] = mapped_column(SmallInteger)
    source: Mapped[str | None] = mapped_column(String(64))
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

