from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.middleware.cors import CORSMiddleware

from twiggy.api.routes.commerce import router as commerce_router
from twiggy.api.routes.chat import router as chat_router
from twiggy.api.routes.eval import router as eval_router
from twiggy.api.routes.account import router as account_router
from twiggy.config import Settings, get_settings
from twiggy.db.session import SessionLocal
from twiggy.mcp.auth import BearerAuthMiddleware, SessionFactory
from twiggy.mcp.server import create_mcp_server
from twiggy.services.errors import CommerceError
from mcp.server.transport_security import TransportSecuritySettings

logger = logging.getLogger(__name__)


def create_app(
    *,
    session_factory: SessionFactory = SessionLocal,
    settings: Settings | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    settings.validate_production()
    mcp_server = create_mcp_server(session_factory, settings)
    transport_security = TransportSecuritySettings(
        allowed_hosts=settings.allowed_mcp_hosts(),
        allowed_origins=settings.allowed_mcp_origins(),
    )
    mcp_app = mcp_server.streamable_http_app(
        transport_security=transport_security
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        async with mcp_server.session_manager.run():
            yield

    app = FastAPI(
        title="Twiggy Commerce API",
        version="0.1.0",
        description=(
            "Twiggy commerce API and authenticated Streamable HTTP MCP server."
        ),
        lifespan=lifespan,
    )
    app.include_router(eval_router)
    app.include_router(account_router)
    app.include_router(commerce_router)
    app.include_router(chat_router)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins(),
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Accept", "Authorization", "Content-Type"],
        max_age=600,
    )

    @app.exception_handler(CommerceError)
    def handle_commerce_error(_request: Request, exc: CommerceError) -> JSONResponse:
        content: dict[str, object] = {"detail": exc.detail}
        if exc.details:
            content["details"] = exc.details
        return JSONResponse(status_code=exc.status_code, content=content)

    @app.get("/health", tags=["operations"])
    def health_check() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/ready", tags=["operations"], response_model=None)
    def readiness_check() -> JSONResponse | dict[str, str]:
        try:
            with session_factory() as session:
                session.execute(text("SELECT 1"))
        except SQLAlchemyError:
            logger.error("Readiness check failed: database unavailable")
            return JSONResponse(
                status_code=503,
                content={"status": "unavailable", "database": "unavailable"},
            )
        return {"status": "ok", "database": "ok"}

    app.mount("/", BearerAuthMiddleware(mcp_app, session_factory))
    return app


app = create_app()

