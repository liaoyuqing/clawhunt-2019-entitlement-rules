"""应用入口：uvicorn app.main:app；依赖注入的连接池、字典与配置都在这里装配。"""
from __future__ import annotations

from fastapi import FastAPI

from app.api import admin, internal
from app.config import get_settings
from app.db import build_engine, build_session_factory
from app.integrations.crm_dict import build_dictionary


def create_app() -> FastAPI:
    settings = get_settings()
    application = FastAPI(
        title="学院会籍权益规则接口",
        version="1.0.0",
        description="会籍档位权益门数规则的配置与查询接口（工单 2019）。",
    )
    application.state.settings = settings
    application.state.session_factory = build_session_factory(build_engine(settings))
    application.state.dictionary = build_dictionary(settings)
    application.include_router(admin.router)
    application.include_router(internal.router)

    @application.get("/healthz", tags=["ops"])
    def healthz() -> dict:
        return {"status": "ok"}

    return application


app = create_app()

