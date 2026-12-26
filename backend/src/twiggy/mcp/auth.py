import uuid
from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from twiggy.db.session import SessionLocal
from twiggy.models import UserProfile
from twiggy.services.auth import authenticate_bearer_token

SessionFactory = Callable[[], Session]


@dataclass(frozen=True)
class AuthenticatedPrincipal:
    user_id: uuid.UUID


_current_principal: ContextVar[AuthenticatedPrincipal | None] = ContextVar(
    "twiggy_mcp_principal", default=None
)


def current_principal() -> AuthenticatedPrincipal | None:
    return _current_principal.get()


def _authorization_header(scope: Scope) -> str | None:
    values = [
        value
        for name, value in scope.get("headers", [])
        if name.lower() == b"authorization"
    ]
    if len(values) != 1:
        return None
    try:
        parts = values[0].decode("ascii").split()
    except UnicodeDecodeError:
        return None
    if len(parts) != 2 or parts[0].casefold() != "bearer":
        return None
    return parts[1]


def _resolve_principal(
    token: str, session_factory: SessionFactory
) -> tuple[AuthenticatedPrincipal | None, bool]:
    with session_factory() as session:
        user = authenticate_bearer_token(session, token)
        if user is None:
            return None, False
        if session.get(UserProfile, user.id) is None:
            return None, True
        return AuthenticatedPrincipal(user_id=user.id), False


class BearerAuthMiddleware:
    def __init__(
        self, app: ASGIApp, session_factory: SessionFactory = SessionLocal
    ) -> None:
        self.app = app
        self.session_factory = session_factory

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope.get("path") not in {"/mcp", "/mcp/"}:
            await self.app(scope, receive, send)
            return

        token = _authorization_header(scope)
        if token is None:
            await JSONResponse(
                status_code=401,
                content={"detail": "A bearer token is required."},
                headers={"WWW-Authenticate": "Bearer"},
            )(scope, receive, send)
            return

        try:
            principal, profile_missing = await run_in_threadpool(
                _resolve_principal, token, self.session_factory
            )
        except SQLAlchemyError:
            await JSONResponse(
                status_code=503,
                content={"detail": "Authentication is temporarily unavailable."},
            )(scope, receive, send)
            return

        if principal is None:
            if profile_missing:
                await JSONResponse(
                    status_code=403,
                    content={"detail": "The authenticated account has no profile."},
                )(scope, receive, send)
            else:
                await JSONResponse(
                    status_code=401,
                    content={"detail": "The bearer token is invalid, expired, or revoked."},
                    headers={"WWW-Authenticate": "Bearer"},
                )(scope, receive, send)
            return

        principal_token = _current_principal.set(principal)
        try:
            await self.app(scope, receive, send)
        finally:
            _current_principal.reset(principal_token)
