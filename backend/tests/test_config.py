"""Configuration must be explicit, consistent and safe to diagnose."""

import pytest
from pydantic import ValidationError

from app.core.config import DatabaseSettings, Settings


def settings(**overrides):
    values = {
        "app_env": "development",
        "secret_key": "test-signing-key-with-at-least-32-characters",
        "database_url": "postgresql://test:test@localhost/config_test",
        "cors_origins": "http://localhost:3006,http://127.0.0.1:3006/",
        "access_token_expire_minutes": 60,
        "gcp_project_id": "test-project",
        "upload_bucket": "private-test",
        "upload_prefix": "tree-uploads",
    }
    return Settings(_env_file=None, **(values | overrides))


def test_cors_uses_explicit_trusted_origins():
    configured = settings()
    assert configured.cors_origin_list == ["http://localhost:3006", "http://127.0.0.1:3006"]


@pytest.mark.parametrize("origin", ["*", "localhost:3006", "https://example.com/api"])
def test_rejects_invalid_credentialed_cors_origins(origin):
    with pytest.raises(ValidationError, match="CORS_ORIGINS"):
        settings(cors_origins=origin)


def test_required_settings_do_not_fall_back_to_demo_credentials(monkeypatch):
    for key in ["SECRET_KEY", "CORS_ORIGINS", "ACCESS_TOKEN_EXPIRE_MINUTES"]:
        monkeypatch.delenv(key, raising=False)
    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None)
    missing = {item["loc"][0] for item in error.value.errors()}
    assert {"secret_key", "cors_origins", "access_token_expire_minutes"} <= missing


def test_migrations_only_need_database_settings():
    configured = DatabaseSettings(
        _env_file=None,
        DATABASE_URL="postgresql://runtime:password@/db?host=/cloudsql/project:region:instance",
    )
    assert "sslmode" not in configured.database_url
    assert configured.database_url.startswith("postgresql+psycopg://")


def test_explicit_database_wins_over_legacy_hosted_aliases(tmp_path, monkeypatch):
    for key in ["DATABASE_URL", "POSTGRES_URL_NON_POOLING", "POSTGRES_URL"]:
        monkeypatch.delenv(key, raising=False)
    env = tmp_path / ".env"
    env.write_text(
        "DATABASE_URL=postgresql://test:test@localhost/config_test\n"
        "POSTGRES_URL_NON_POOLING=postgresql://old:old@old.example.com/db\n"
    )
    assert "localhost/config_test" in DatabaseSettings(_env_file=env).database_url


def test_secrets_are_hidden_from_settings_repr_and_validation_errors():
    key = "sensitive-key-that-must-not-appear-in-output"
    assert key not in repr(settings(secret_key=key, gemini_api_key=key))
    with pytest.raises(ValidationError) as error:
        settings(secret_key="short-sensitive-key")
    assert "short-sensitive-key" not in str(error.value)


def test_chat_model_keeps_fallback_and_accepts_env_override(monkeypatch):
    monkeypatch.delenv("CHAT_MODEL", raising=False)
    monkeypatch.delenv("chat_model", raising=False)
    assert settings().chat_model == "gemini-3.5-flash"
    monkeypatch.setenv("CHAT_MODEL", "configured-model")
    assert settings().chat_model == "configured-model"
