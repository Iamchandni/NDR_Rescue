from functools import lru_cache

from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", env_ignore_empty=True, extra="ignore"
    )

    app_env: str = "development"
    evaluation_mode: bool = Field(
        default=False,
        validation_alias=AliasChoices("EVAL_HOOKS", "EVALUATION_MODE", "evaluation_mode"),
    )
    database_url: str = "sqlite:///./runtime/ndr_rescue.db"
    redis_url: str = ""
    api_host: str = "0.0.0.0"
    api_port: int = Field(default=8000, ge=1, le=65535)
    log_level: str = "INFO"
    ops_tokens: SecretStr = SecretStr("")
    message_encryption_key: SecretStr = SecretStr("")
    customer_identity_hmac_key: SecretStr = SecretStr("")
    tms_mode: str = "mock"
    tms_base_url: str = "https://d2fx6o52qv8n2b.cloudfront.net"
    tms_api_key: SecretStr = Field(
        default=SecretStr(""), validation_alias=AliasChoices("DELLIVERY_TMS_KEY", "TMS_API_KEY")
    )
    channel_mode: str = "disabled"
    tms_seed_file: str = ""
    mock_serviceable_pincodes: str = ""
    poll_interval_seconds: int = Field(default=60, ge=10, le=3600)
    reminder_delay_minutes: int = Field(default=30, ge=1, le=10080)
    desk_escalation_delay_minutes: int = Field(default=60, ge=1, le=10080)
    mock_tms_timezone: str = "Asia/Kolkata"
    llm_base_url: str = ""
    llm_api_key: SecretStr = SecretStr("")
    llm_model: str = ""
    llm_timeout_seconds: float = Field(default=8.0, gt=0, le=60)
    llm_cost_per_request_inr: float = Field(default=0.05, ge=0)
    channel_cost_per_message_inr: float = Field(default=0.20, ge=0)


@lru_cache
def get_settings() -> Settings:
    return Settings()
