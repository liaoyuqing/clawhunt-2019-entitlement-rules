"""配置层：数据库名不留默认值，缺失即报错；显式 DSN 优先。"""
from __future__ import annotations

import pytest

from app.config import ConfigError, get_settings, reset_settings_cache


def test_missing_database_name_is_a_config_error(monkeypatch):
    monkeypatch.delenv("ACAD_DATABASE_URL", raising=False)
    monkeypatch.delenv("ACAD_PGDATABASE", raising=False)
    monkeypatch.setenv("ACAD_PGHOST", "db.example.invalid")
    monkeypatch.setenv("ACAD_PGUSER", "app")
    monkeypatch.setenv("ACAD_PGPASSWORD", "secret")
    reset_settings_cache()
    try:
        with pytest.raises(ConfigError) as error:
            get_settings()
        assert "ACAD_PGDATABASE" in str(error.value)
    finally:
        reset_settings_cache()


def test_explicit_database_url_ignores_partial_variables(monkeypatch):
    explicit = "postgresql+psycopg://app:secret@db.example.invalid:5432/appdb"
    monkeypatch.setenv("ACAD_DATABASE_URL", explicit)
    monkeypatch.setenv("ACAD_PGDATABASE", "not-the-real-database")
    monkeypatch.setenv("ACAD_ADMIN_DATABASE", "postgres")
    reset_settings_cache()
    try:
        settings = get_settings()
        assert settings.database_url == explicit
        assert settings.admin_database == "postgres"
    finally:
        reset_settings_cache()
