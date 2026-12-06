from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}

class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "DevPulse"
    environment: Literal["development", "testing", "production"] = "development"
    debug: bool = False

    database_url: str
    redis_url: str
    secret_key: SecretStr = Field(min_length=32)
    cors_origins: list[str] = Field(default_factory=list)
    access_token_expire_minutes: int = Field(default=15, ge=1, le=1440)
    jwt_algorithm: Literal["HS256"] = "HS256"
    auth_rate_limit_per_minute: int = Field(default=10, ge=1, le=1000)
    manual_check_rate_limit_per_minute: int = Field(default=6, ge=1, le=1000)
    celery_broker_url: str | None = None
    scheduler_tick_seconds: int = Field(default=15, ge=5, le=300)
    scheduler_batch_size: int = Field(default=500, ge=1, le=10000)
    allow_private_targets: bool = False
    email_backend: Literal["console", "smtp"] = "console"
    email_from: str = "DevPulse <noreply@devpulse.local>"
    smtp_host: str = "localhost"
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_security: Literal["starttls", "ssl", "none"] = "starttls"
    smtp_timeout_seconds: int = Field(default=15, ge=1, le=120)

    @field_validator("database_url")
    @classmethod
    def require_async_driver(cls, value: str) -> str:
        if not value.startswith("postgresql+asyncpg://"):
            raise ValueError("DATABASE_URL harus diawali 'postgresql+asyncpg://'")
        return value

    @model_validator(mode="after")
    def _check_email_settings(self) -> "Settings":
        if self.environment == "production" and self.email_backend == "console":
            raise ValueError("EMAIL_BACKEND=console tidak boleh dipakai di production")
        if (self.smtp_username is None) != (self.smtp_password is None):
            raise ValueError("SMTP_USERNAME dan SMTP_PASSWORD harus diisi bersamaan")
        if (
            self.smtp_password is not None
            and self.smtp_security == "none"
            and self.smtp_host not in _LOCAL_HOSTS
        ):
            raise ValueError("Kredensial SMTP tidak boleh dikirim tanpa enkripsi (SMTP_SECURITY=none)")
        return self


@lru_cache
def get_settings() -> Settings:
    @property
    def effective_broker_url(self) -> str:
        """Broker Celery; kalau tidak diisi, memakai Redis yang sama dengan aplikasi."""
        return self.celery_broker_url or self.redis_url
    return Settings()
