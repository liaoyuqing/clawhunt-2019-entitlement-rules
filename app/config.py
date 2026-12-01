"""运行配置：连接串、时区、CRM 字典地址全部来自环境变量，代码里不留口令与地址。"""
from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache

from sqlalchemy.engine import URL


class ConfigError(RuntimeError):
    """缺少必需的环境变量。"""


def _env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise ConfigError(f"环境变量 {name} 未设置")
    return value


def _build_dsn() -> str:
    explicit = os.environ.get("ACAD_DATABASE_URL", "").strip()
    if explicit:
        return explicit
    url = URL.create(
        "postgresql+psycopg",
        username=_env("ACAD_PGUSER"),
        password=_env("ACAD_PGPASSWORD"),
        host=_env("ACAD_PGHOST"),
        port=int(os.environ.get("ACAD_PGPORT", "5432")),
        database=os.environ.get("ACAD_PGDATABASE", "clawhunt2019"),
    )
    return url.render_as_string(hide_password=False)


@dataclass(frozen=True)
class Settings:
    database_url: str
    admin_database: str
    timezone: str
    crm_dict_base_url: str | None
    crm_dict_timeout: float


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings(
        database_url=_build_dsn(),
        admin_database=os.environ.get("ACAD_ADMIN_DATABASE", "postgres"),
        timezone=os.environ.get("ACAD_TIMEZONE", "Asia/Shanghai"),
        crm_dict_base_url=os.environ.get("CRM_DICT_BASE_URL") or None,
        crm_dict_timeout=float(os.environ.get("CRM_DICT_TIMEOUT", "2.0")),
    )


def reset_settings_cache() -> None:
    get_settings.cache_clear()

