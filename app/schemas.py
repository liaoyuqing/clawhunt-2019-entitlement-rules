"""请求/响应模型：字段级约束与业务错误同在 422 通道。"""
from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class RuleCreate(BaseModel):
    membership_level: str = Field(min_length=1, max_length=64)
    courses_per_term: int = Field(ge=0, le=50)
    applies_to_categories: list[str] = Field(min_length=1, max_length=20)
    effective_from: date

    @field_validator("applies_to_categories")
    @classmethod
    def _clean_categories(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        for item in value:
            text = item.strip()
            if not text or len(text) > 64:
                raise ValueError("课程类目需为 1–64 个字符的非空串")
            if text not in cleaned:
                cleaned.append(text)
        if not cleaned:
            raise ValueError("applies_to_categories 至少 1 个课程类目")
        return cleaned


class RuleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    org_id: uuid.UUID
    site_id: uuid.UUID
    membership_level: str
    courses_per_term: int
    applies_to_categories: list[str]
    effective_from: date
    status: str
    created_at: datetime
    created_by: str | None
    updated_at: datetime


class GroupOut(BaseModel):
    membership_level: str
    level_name: str | None
    active_rule: RuleOut | None
    active_count: int
    history: list[RuleOut]


class BalanceOut(BaseModel):
    membership_level: str
    term: str | None
    quota: int
    used: int
    remaining: int
    over_quota: bool
    rule_id: uuid.UUID
    effective_from: date


class AuditOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    rule_id: uuid.UUID
    action: str
    before_state: dict | None
    after_state: dict | None
    actor_id: str
    actor_roles: list[str]
    created_at: datetime

