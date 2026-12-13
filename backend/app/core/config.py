"""Runtime configuration. Secrets come from the environment, never from source."""

from functools import lru_cache
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_ROOT.parent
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


class DatabaseSettings(BaseSettings):
    # One local file. Deployed services/jobs supply the same names through env vars.
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env",
        extra="ignore",
        hide_input_in_errors=True,
        populate_by_name=True,
    )

    database_url: str = Field(
        min_length=1,
        repr=False,
        validation_alias=AliasChoices("DATABASE_URL", "POSTGRES_URL_NON_POOLING", "POSTGRES_URL"),
    )

    @field_validator("database_url")
    @classmethod
    def normalize_database(cls, value: str) -> str:
        return normalize_database_url(value)


class Settings(DatabaseSettings):
    app_env: str = Field(min_length=1)
    secret_key: str = Field(min_length=32, repr=False)
    cors_origins: str
    access_token_expire_minutes: int = Field(gt=0)
    seed_demo_data: bool = False
    demo_admin_password: str = Field(default="", repr=False)
    demo_officer_password: str = Field(default="", repr=False)
    demo_viewer_password: str = Field(default="", repr=False)
    demo_farmer_password: str = Field(default="", repr=False)
    gcp_project_id: str = Field(min_length=1)
    upload_bucket: str = Field(min_length=1)
    upload_prefix: str = Field(min_length=1)
    gemini_api_key: str = Field(default="", repr=False)
    chat_model: str = "gemini-3.5-flash"

    @field_validator("upload_prefix")
    @classmethod
    def validate_upload_prefix(cls, value: str) -> str:
        prefix = value.strip().strip("/")
        if any(part in {"", ".", ".."} for part in prefix.split("/")):
            raise ValueError("UPLOAD_PREFIX must be a nonempty object prefix")
        return prefix

    @field_validator("cors_origins")
    @classmethod
    def validate_origins(cls, value: str) -> str:
        origins = []
        for origin in value.split(","):
            if not origin.strip():
                continue
            parsed = urlsplit(origin.strip())
            if (
                parsed.scheme not in {"http", "https"}
                or not parsed.hostname
                or parsed.username
                or parsed.password
                or parsed.path not in {"", "/"}
                or parsed.query
                or parsed.fragment
            ):
                raise ValueError("CORS_ORIGINS must contain comma-separated HTTP(S) origins")
            origins.append(f"{parsed.scheme}://{parsed.netloc}")
        return ",".join(origins)

    @property
    def uses_hosted_database(self) -> bool:
        return not is_local_database(self.database_url)

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin for origin in self.cors_origins.split(",") if origin]

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
