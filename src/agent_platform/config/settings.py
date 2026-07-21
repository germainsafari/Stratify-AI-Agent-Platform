from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AGENT_PLATFORM_", env_file=".env", extra="ignore")

    environment: str = "local"
    database_url: str = "sqlite+aiosqlite:///./agent-platform.db"
    database_pool_size: int = Field(default=10, ge=1, le=100)
    database_max_overflow: int = Field(default=10, ge=0, le=100)
    redis_url: str = "redis://localhost:6379/0"
    jwt_secret: str = "development-only-change-me-at-deploy"  # noqa: S105 - local default only
    jwt_issuer: str = "agent-platform-local"
    jwt_audience: str = "agent-platform"
    jwt_algorithm: str = "HS256"
    jwt_jwks_url: str | None = None
    review_agent_url: str | None = None
    a2a_jwt_issuer: str = "agent-platform-local"
    a2a_jwt_audience: str = "remote-review-agent"
    otel_endpoint: str | None = None
    enable_bedrock: bool = False
    enable_agentcore: bool = False
    cors_origins: str = "http://localhost:5173,http://localhost:8000"
    max_tool_response_bytes: int = Field(default=262_144, ge=1024)

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
