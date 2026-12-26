import pytest
from fastapi.testclient import TestClient

from twiggy.config import Settings
from twiggy.main import create_app
from twiggy.agent.provider import LLMConfigurationError, OpenAICompatibleProvider


def test_llm_api_base_url_accepts_current_and_legacy_environment_names() -> None:
    current = Settings(
        _env_file=None,
        LLM_API_BASE_URL="https://provider.example/v1",
    )
    legacy = Settings(
        _env_file=None,
        LLM_BASE_URL="https://legacy.example/v1",
    )

    assert current.llm_base_url == "https://provider.example/v1"
    assert legacy.llm_base_url == "https://legacy.example/v1"


def test_llm_provider_rejects_an_invalid_api_base_url() -> None:
    settings = Settings(
        _env_file=None,
        llm_api_key="test-only",
        llm_model="test-model",
        llm_base_url="file:///tmp/provider",
    )

    with pytest.raises(LLMConfigurationError, match="LLM_API_BASE_URL"):
        OpenAICompatibleProvider(settings).validate_configuration()


def test_production_settings_require_postgres_llm_and_exact_https_allowlists() -> None:
    settings = Settings(_env_file=None, app_env="production")

    with pytest.raises(ValueError) as error:
        settings.validate_production()

    message = str(error.value)
    assert "DATABASE_URL" in message
    assert "LLM_API_KEY" in message
    assert "LLM_MODEL" in message
    assert "CORS_ALLOWED_ORIGINS" in message
    assert "MCP_ALLOWED_HOSTS" in message


def test_production_origins_reject_paths_instead_of_accepting_non_origin_urls() -> None:
    settings = Settings(
        _env_file=None,
        app_env="production",
        cors_allowed_origins="https://twiggy.example.com/",
        mcp_allowed_origins="https://twiggy.example.com/",
    )

    with pytest.raises(ValueError) as error:
        settings.validate_production()

    assert "exact HTTPS origins" in str(error.value)


def test_valid_production_settings_pass_validation() -> None:
    settings = Settings(
        _env_file=None,
        app_env="production",
        database_url="postgresql+psycopg://app:password@db:5432/twiggy",
        llm_api_key="test-only",
        llm_model="test-model",
        mcp_server_url="http://api:8000/mcp",
        mcp_allowed_hosts="api:8000,twiggy.example.com",
        mcp_allowed_origins="https://twiggy.example.com",
        cors_allowed_origins="https://twiggy.example.com",
    )

    settings.validate_production()


def test_readiness_and_cors_preflight_use_runtime_configuration(client) -> None:
    settings = Settings(
        _env_file=None,
        cors_allowed_origins="https://twiggy.example.com",
    )
    session_factory = client.app.state.test_session_factory
    app = create_app(session_factory=session_factory, settings=settings)

    with TestClient(app) as configured_client:
        ready = configured_client.get("/ready")
        allowed = configured_client.options(
            "/api/eval/token",
            headers={
                "Origin": "https://twiggy.example.com",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "authorization,content-type",
            },
        )
        denied = configured_client.options(
            "/api/eval/token",
            headers={
                "Origin": "https://other.example.com",
                "Access-Control-Request-Method": "POST",
            },
        )

    assert ready.status_code == 200
    assert ready.json() == {"status": "ok", "database": "ok"}
    assert allowed.status_code == 200
    assert allowed.headers["access-control-allow-origin"] == "https://twiggy.example.com"
    assert denied.status_code == 400
    assert "access-control-allow-origin" not in denied.headers
