"""数据库会话：DSN 只从环境变量来；每个请求一个会话，事务由服务层显式提交。"""
from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings, get_settings


def build_engine(settings: Settings | None = None):
    cfg = settings or get_settings()
    return create_engine(cfg.database_url, pool_pre_ping=True, pool_size=5, max_overflow=5)


def build_session_factory(engine=None) -> sessionmaker[Session]:
    return sessionmaker(bind=engine or build_engine(), expire_on_commit=False, autoflush=False)


def get_engine():
    return build_engine()

