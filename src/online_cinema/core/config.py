from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    app_name: str = "Online Cinema"
    environment: str = "development"
    debug: bool = True
    database_url: str = (
        "postgresql+psycopg://postgres:postgres@localhost:5432/online_cinema"
    )
    redis_url: str = "redis://localhost:6379/0"
    secret_key: str = "change-me"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 7
    stripe_secret_key: str = ""
    stripe_webhook_secret: str = ""
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from: str = "noreply@online-cinema.local"
    frontend_url: str = "http://127.0.0.1:8000"
    docs_username: str = "admin"
    docs_password: str = "change-me"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""

    return Settings()
