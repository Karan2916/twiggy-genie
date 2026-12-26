from functools import lru_cache
from typing import Literal
from urllib.parse import urlsplit

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: Literal["development", "test", "production"] = "development"
    database_url: str = "sqlite:///./twiggy.db"
    token_ttl_seconds: int = Field(default=86_400, gt=0)
    confirmation_ttl_seconds: int = Field(default=300, gt=0)
    large_order_confirmation_threshold: int = Field(default=2000, ge=0)
    mcp_allowed_hosts: str = (
        "localhost,localhost:*,127.0.0.1,127.0.0.1:*,[::1],[::1]:*"
    )
    mcp_allowed_origins: str = (
        "http://localhost:6274,http://127.0.0.1:6274"
    )
    mcp_server_url: str = "http://127.0.0.1:8000/mcp"
    cors_allowed_origins: str = ""
    llm_api_key: str | None = None
    llm_model: str | None = None
    llm_base_url: str = Field(
        default="https://api.openai.com/v1",
        validation_alias=AliasChoices(
            "LLM_API_BASE_URL", "LLM_BASE_URL", "llm_base_url"
        ),
    )
    llm_timeout_seconds: float = Field(default=30, gt=0, le=180)
    agent_tool_timeout_seconds: float = Field(default=15, gt=0, le=120)
    agent_max_tool_iterations: int = Field(default=5, gt=0, le=12)

    model_config = SettingsConfigDict(
        env_file=".env", extra="ignore", populate_by_name=True
    )

    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.cors_allowed_origins.split(",") if origin.strip()]

    def allowed_mcp_hosts(self) -> list[str]:
        return [host.strip() for host in self.mcp_allowed_hosts.split(",") if host.strip()]

    def allowed_mcp_origins(self) -> list[str]:
        return [origin.strip() for origin in self.mcp_allowed_origins.split(",") if origin.strip()]

    def validate_production(self) -> None:
        if self.app_env != "production":
            return

        errors: list[str] = []
        if not self.database_url.startswith(("postgresql://", "postgresql+psycopg://")):
            errors.append("DATABASE_URL must use PostgreSQL in production.")
        if not self.llm_api_key or not self.llm_api_key.strip():
            errors.append("LLM_API_KEY is required in production.")
        if not self.llm_model or not self.llm_model.strip():
            errors.append("LLM_MODEL is required in production.")
        if not _is_https_url(self.llm_base_url):
            errors.append("LLM_API_BASE_URL must be an absolute HTTPS URL in production.")

        cors_origins = self.cors_origins()
        if not cors_origins or any(not _is_https_origin(origin) for origin in cors_origins):
            errors.append("CORS_ALLOWED_ORIGINS must contain exact HTTPS origins.")

        hosts = self.allowed_mcp_hosts()
        if not hosts or any("*" in host for host in hosts):
            errors.append("MCP_ALLOWED_HOSTS must contain exact hostnames in production.")
        mcp_endpoint = urlsplit(self.mcp_server_url)
        if not mcp_endpoint.hostname or mcp_endpoint.netloc not in hosts:
            errors.append(
                "MCP_SERVER_URL host must be included exactly in MCP_ALLOWED_HOSTS."
            )

        mcp_origins = self.allowed_mcp_origins()
        if not mcp_origins or any(
            "*" in origin or not _is_https_origin(origin) for origin in mcp_origins
        ):
            errors.append("MCP_ALLOWED_ORIGINS must contain exact HTTPS origins.")

        if errors:
            raise ValueError("Invalid production configuration: " + " ".join(errors))


def _is_https_url(value: str) -> bool:
    parsed = urlsplit(value)
    return parsed.scheme == "https" and bool(parsed.hostname) and not parsed.username


def _is_https_origin(value: str) -> bool:
    parsed = urlsplit(value)
    return (
        parsed.scheme == "https"
        and bool(parsed.hostname)
        and not parsed.path
        and not parsed.query
        and not parsed.fragment
        and not parsed.username
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()

