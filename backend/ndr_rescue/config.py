from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", env_ignore_empty=True, extra="ignore"
    )

    app_env: str = "development"
    evaluation_mode: bool = False
    database_url: str = "postgresql+psycopg://ndr:ndr_local_only@localhost:5432/ndr_rescue"
    redis_url: str = "redis://localhost:6379/0"
    api_host: str = "0.0.0.0"
    api_port: int = Field(default=8000, ge=1, le=65535)
    log_level: str = "INFO"
    ops_tokens: SecretStr = SecretStr("")
    message_encryption_key: SecretStr = SecretStr("")
    customer_identity_hmac_key: SecretStr = SecretStr("")
    tms_mode: str = "mock"
    tms_seed_file: str = ""
    mock_serviceable_pincodes: str = ""
    poll_interval_seconds: int = Field(default=60, ge=10, le=3600)
    reminder_delay_minutes: int | None = Field(default=None, ge=1, le=10080)
    mock_tms_timezone: str = "Asia/Kolkata"


@lru_cache
def get_settings() -> Settings:
    return Settings()
