"""Runtime configuration. Secrets come from the environment, never from source."""

from functools import lru_cache
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_ROOT.parent
LOCAL_DATABASE_URL = "postgresql+psycopg://treelife:treelife@localhost:5433/treelife"
LOCAL_DATABASE_HOSTS = {"localhost", "127.0.0.1", "db", "postgres", "host.docker.internal"}


def database_host(url: str) -> str:
    after_at = url.rsplit("@", 1)[-1]
    host = after_at.split("/", 1)[0].split(":")[0]
    return host.strip("[]")


def is_local_database(url: str) -> bool:
    return database_host(url) in LOCAL_DATABASE_HOSTS


def normalize_database_url(url: str) -> str:
    """Use the psycopg driver and a connection string Neon accepts."""
    cleaned = url.strip()
    if cleaned.startswith("postgres://"):
        cleaned = "postgresql://" + cleaned[len("postgres://") :]
    if cleaned.startswith("postgresql://"):
        cleaned = "postgresql+psycopg://" + cleaned[len("postgresql://") :]
    for token in ("channel_binding=require", "pgbouncer=true"):
        cleaned = cleaned.replace(f"&{token}", "")
        cleaned = cleaned.replace(f"?{token}&", "?")
        cleaned = cleaned.replace(f"?{token}", "")
    socket_host = parse_qs(urlsplit(cleaned).query).get("host", [""])[0]
    if (
        not socket_host.startswith("/")
        and not is_local_database(cleaned)
        and "sslmode=" not in cleaned
    ):
        cleaned += "&sslmode=require" if "?" in cleaned else "?sslmode=require"
    return cleaned


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(REPO_ROOT / ".env", BACKEND_ROOT / ".env"),
        extra="ignore",
    )

    app_env: str = "development"
    secret_key: str = "dev-only-change-me-use-a-long-random-string"
    database_url: str = LOCAL_DATABASE_URL
    postgres_url: str | None = None
    postgres_url_non_pooling: str | None = None
    cors_origins: str = (
        "http://localhost:3000,http://localhost:3001,http://127.0.0.1:3000,http://127.0.0.1:3001"
    )
    access_token_expire_minutes: int = 480
    seed_demo_data: bool = False
    demo_admin_password: str = "demo-admin-pass1"
    demo_officer_password: str = "demo-officer-pass1"
    demo_viewer_password: str = "demo-viewer-pass1"
    demo_farmer_password: str = "demo-farmer-pass1"
    profile_photo_dir: str = str(BACKEND_ROOT / "profile-photos")
    carbon_document_dir: str = str(BACKEND_ROOT / "carbon-documents")
    assistant_api_key: str = ""
    assistant_api_base_url: str = ""
    assistant_model: str = ""
    gemini_api_key: str = ""
    chat_model: str = ""

    @model_validator(mode="after")
    def prefer_hosted_database(self):
        # Prefer a direct Neon connection. The pooled URL rejects schema changes.
        if self.database_url == LOCAL_DATABASE_URL or "-pooler" in self.database_url:
            hosted = self.postgres_url_non_pooling or self.postgres_url
            if hosted:
                self.database_url = hosted
        self.database_url = normalize_database_url(self.database_url)
        return self

    @property
    def uses_hosted_database(self) -> bool:
        return not is_local_database(self.database_url)

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
