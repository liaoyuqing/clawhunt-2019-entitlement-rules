"""请求依赖：会话、CRM 字典、服务端时区。"""
from __future__ import annotations

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.errors import ApiError
from app.integrations.crm_dict import DictionaryUnavailable, MembershipLevel


def get_session(request: Request):
    session: Session = request.app.state.session_factory()
    try:
        yield session
    finally:
        session.close()


def get_dictionary(request: Request):
    return request.app.state.dictionary


def get_runtime_settings() -> Settings:
    return get_settings()


def strict_levels(dictionary) -> list[MembershipLevel]:
    """写操作要求字典可用：拿不到就 503，绝不把未知等级当合法。"""
    try:
        return dictionary.fetch_levels()
    except DictionaryUnavailable as exc:
        raise ApiError(503, "crm_dictionary_unavailable", str(exc)) from exc


def tolerant_levels(dictionary) -> list[MembershipLevel]:
    """列表接口容忍字典故障：仍按库里数据返回，只是等级名与排序退化。"""
    try:
        return dictionary.fetch_levels()
    except DictionaryUnavailable:
        return []


SessionDep = Depends(get_session)
DictionaryDep = Depends(get_dictionary)
RuntimeSettingsDep = Depends(get_runtime_settings)

