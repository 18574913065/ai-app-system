from functools import lru_cache
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    app_env: Literal["development", "test", "production"] = "development"
    database_url: str = "sqlite+aiosqlite:///./data/ai-p0.db"
    db_auto_create: bool = True

    jwt_secret: str = "local-development-only-secret-change-me-0123456789abcdef"
    access_token_minutes: int = Field(default=120, ge=1, le=1440)
    refresh_token_days: int = Field(default=7, ge=1, le=90)
    token_timezone: str = "Asia/Shanghai"

    admin_username: str = "admin"
    admin_password: str = "admin123456"
    common_username: str = "common"
    common_password: str = "common123456"

    sse_echo_interval_ms: int = Field(default=80, ge=1, le=5000)
    sse_heartbeat_seconds: float = Field(default=15, gt=0, le=300)
    allowed_hosts: str = "*"

    deepseek_api_key: str = ""
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_chat_model: str = "deepseek-chat"
    # 默认不让 httpx 读取系统代理；部署在必须走代理的网络时再开启。
    deepseek_trust_env: bool = False
    chat_temperature: float = Field(default=0.3, ge=0, le=2)
    chat_max_tokens: int = Field(default=2048, ge=1, le=8192)
    run_timeout_seconds: float = Field(default=60, gt=0, le=600)
    history_max_turns: int = Field(default=10, ge=1, le=50)
    history_max_chars: int = Field(default=6000, ge=500, le=100000)

    @field_validator("token_timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError(f"未知时区: {value}") from exc
        return value

    @model_validator(mode="after")
    def validate_production_settings(self):
        if self.app_env != "production":
            return self
        if (
            len(self.jwt_secret) < 32
            or self.jwt_secret.startswith("local-development-only")
        ):
            raise ValueError("生产环境必须设置随机且至少 32 字符的 JWT_SECRET")
        if not self.database_url.startswith("postgresql+asyncpg://"):
            raise ValueError("生产环境必须使用 PostgreSQL")
        for name, password in (
            ("ADMIN_PASSWORD", self.admin_password),
            ("COMMON_PASSWORD", self.common_password),
        ):
            if len(password) < 12 or password in {"admin123456", "common123456"}:
                raise ValueError(f"生产环境必须为 {name} 设置至少 12 字符的强密码")
        return self

    @property
    def allowed_host_list(self) -> list[str]:
        return [host.strip() for host in self.allowed_hosts.split(",") if host.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
