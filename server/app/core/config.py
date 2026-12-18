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
    deepseek_chat_model: str = "deepseek-flash"
    # 默认不让 httpx 读取系统代理；部署在必须走代理的网络时再开启。
    deepseek_trust_env: bool = False
    chat_temperature: float = Field(default=0.3, ge=0, le=2)
    chat_max_tokens: int = Field(default=2048, ge=1, le=8192)
    run_timeout_seconds: float = Field(default=60, gt=0, le=600)
    agent_max_tool_rounds: int = Field(default=3, ge=0, le=5)
    history_max_turns: int = Field(default=10, ge=1, le=50)
    history_max_chars: int = Field(default=6000, ge=500, le=100000)
    # legacy=手写工具循环，graph=LangGraph 状态图；默认走新链路，可回退 legacy。
    agent_engine: Literal["legacy", "graph"] = "graph"
    router_model: str = ""
    router_timeout_seconds: float = Field(default=8, gt=0, le=60)

    # P2 知识库：通义 embedding（OpenAI 兼容接口）
    dashscope_api_key: str = ""
    dashscope_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    embedding_provider: Literal["auto", "dashscope", "fake"] = "auto"
    embedding_model: str = "text-embedding-v3"
    embedding_dim: int = Field(default=1024, ge=256, le=2048)
    embedding_batch_size: int = Field(default=10, ge=1, le=64)
    embedding_timeout_seconds: float = Field(default=30, gt=0, le=120)
    embedding_trust_env: bool = False

    # P2 知识库：通义重排（原生接口，非 OpenAI 兼容）
    rerank_enabled: bool = False
    rerank_model: str = "gte-rerank-v2"
    rerank_base_url: str = "https://dashscope.aliyuncs.com/api/v1"
    rerank_timeout_seconds: float = Field(default=15, gt=0, le=60)

    upload_dir: str = "./data/uploads"
    max_upload_mb: int = Field(default=20, ge=1, le=100)
    knowledge_top_k: int = Field(default=5, ge=1, le=20)
    knowledge_candidate_k: int = Field(default=20, ge=1, le=100)
    knowledge_min_similarity: float = Field(default=0.25, ge=0, le=1)
    knowledge_chunk_size: int = Field(default=700, ge=200, le=2000)
    knowledge_chunk_overlap: int = Field(default=110, ge=0, le=500)
    # legacy=纯向量召回，fusion=向量 + 关键词双路召回（RRF 融合）；默认走新链路。
    retrieval_engine: Literal["legacy", "fusion"] = "fusion"
    knowledge_keyword_candidate_k: int = Field(default=20, ge=1, le=100)
    knowledge_rrf_k: int = Field(default=60, ge=1, le=200)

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
        if self.embedding_provider == "fake":
            raise ValueError("生产环境必须使用真实的 embedding 服务")
        if not self.dashscope_api_key:
            raise ValueError("生产环境必须配置 DASHSCOPE_API_KEY")
        return self

    @property
    def allowed_host_list(self) -> list[str]:
        return [host.strip() for host in self.allowed_hosts.split(",") if host.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
