"""权益规则、变更审计、扣减流水与部分唯一索引。

Revision ID: 0001_entitlement_rules
Revises:
Create Date: 2026-12-01
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001_entitlement_rules"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "academy_entitlement_rule",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("site_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("membership_level", sa.String(length=64), nullable=False),
        sa.Column("courses_per_term", sa.SmallInteger(), nullable=False),
        sa.Column("applies_to_categories", postgresql.JSONB(), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("status", sa.String(length=16), server_default=sa.text("'inactive'"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("created_by", sa.String(length=64), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "courses_per_term >= 0 AND courses_per_term <= 50",
            name="ck_acad_entitlement_rule_courses_range",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(applies_to_categories) = 'array'"
            " AND jsonb_array_length(applies_to_categories) >= 1",
            name="ck_acad_entitlement_rule_categories_non_empty",
        ),
        sa.CheckConstraint(
            "status IN ('active', 'inactive')",
            name="ck_acad_entitlement_rule_status",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_acad_entitlement_rule_scope_level",
        "academy_entitlement_rule",
        ["org_id", "site_id", "membership_level"],
    )
    op.create_index(
        "uq_acad_entitlement_rule_active_level",
        "academy_entitlement_rule",
        ["org_id", "site_id", "membership_level"],
        unique=True,
        postgresql_where=sa.text("status = 'active' AND deleted_at IS NULL"),
    )

    op.create_table(
        "academy_entitlement_rule_audit",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("site_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("rule_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("action", sa.String(length=16), nullable=False),
        sa.Column("before_state", postgresql.JSONB(), nullable=True),
        sa.Column("after_state", postgresql.JSONB(), nullable=True),
        sa.Column("actor_id", sa.String(length=64), nullable=False),
        sa.Column("actor_roles", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("created_by", sa.String(length=64), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "action IN ('create', 'activate', 'deactivate')",
            name="ck_acad_entitlement_rule_audit_action",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_acad_entitlement_rule_audit_rule",
        "academy_entitlement_rule_audit",
        ["org_id", "site_id", "rule_id"],
    )

    op.create_table(
        "academy_entitlement_deduction",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("site_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("membership_level", sa.String(length=64), nullable=False),
        sa.Column("term", sa.String(length=32), nullable=True),
        sa.Column("deduct_count", sa.Integer(), nullable=False),
        sa.Column("quota_snapshot", sa.SmallInteger(), nullable=True),
        sa.Column("source", sa.String(length=64), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("created_by", sa.String(length=64), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("deduct_count > 0", name="ck_acad_entitlement_deduction_positive"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_acad_entitlement_deduction_scope_level",
        "academy_entitlement_deduction",
        ["org_id", "site_id", "membership_level", "term"],
    )

    op.execute(
        """
        CREATE FUNCTION acad_entitlement_deduction_append_only() RETURNS trigger
        LANGUAGE plpgsql AS $body$
        BEGIN
            RAISE EXCEPTION 'academy_entitlement_deduction is append-only';
        END;
        $body$;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_acad_entitlement_deduction_append_only
        BEFORE UPDATE OR DELETE ON academy_entitlement_deduction
        FOR EACH ROW EXECUTE FUNCTION acad_entitlement_deduction_append_only();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_acad_entitlement_deduction_append_only ON academy_entitlement_deduction")
    op.execute("DROP FUNCTION IF EXISTS acad_entitlement_deduction_append_only()")
    op.drop_index("ix_acad_entitlement_deduction_scope_level", table_name="academy_entitlement_deduction")
    op.drop_table("academy_entitlement_deduction")
    op.drop_index("ix_acad_entitlement_rule_audit_rule", table_name="academy_entitlement_rule_audit")
    op.drop_table("academy_entitlement_rule_audit")
    op.drop_index("uq_acad_entitlement_rule_active_level", table_name="academy_entitlement_rule")
    op.drop_index("ix_acad_entitlement_rule_scope_level", table_name="academy_entitlement_rule")
    op.drop_table("academy_entitlement_rule")

