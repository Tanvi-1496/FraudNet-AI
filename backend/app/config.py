"""Environment-based configuration (12-factor). Values come from env vars or a .env file."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), env_file_encoding="utf-8", extra="ignore")

    app_name: str = "FraudNet AI"
    environment: str = Field("development", description="development | test | production")
    database_url: str = f"sqlite:///{(BACKEND_DIR / 'data' / 'fraudnet.db').as_posix()}"
    artifact_dir: Path = BACKEND_DIR / "artifacts"
    upload_dir: Path = BACKEND_DIR / "data" / "uploads"

    jwt_secret: str = Field("dev-only-insecure-secret-change-me", min_length=16)
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 480

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    max_upload_mb: int = 10
    max_upload_rows: int = 50_000

    # demo users created by `python -m app.cli bootstrap` (passwords must come from env)
    admin_email: str = "admin@fraudnet.local"
    admin_password: str | None = None
    analyst_email: str = "analyst@fraudnet.local"
    analyst_password: str | None = None
    viewer_email: str = "viewer@fraudnet.local"
    viewer_password: str | None = None

    log_level: str = "INFO"
    load_engine_on_startup: bool = True

    @field_validator("jwt_secret")
    @classmethod
    def _secret_not_default_in_prod(cls, v: str, info):
        env = (info.data or {}).get("environment", "development")
        if env == "production" and v.startswith("dev-only"):
            raise ValueError("JWT_SECRET must be set to a strong random value in production")
        return v

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
