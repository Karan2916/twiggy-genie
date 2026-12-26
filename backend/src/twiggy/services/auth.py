from datetime import UTC, datetime

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from twiggy.db.session import get_auth_db
from twiggy.models import AccessToken, User
from twiggy.services.tokens import hash_bearer_token

_bearer_scheme = HTTPBearer(auto_error=False)


def authenticate_bearer_token(session: Session, token: str) -> User | None:
    access_token = session.scalar(
        select(AccessToken).where(AccessToken.token_hash == hash_bearer_token(token))
    )
    if access_token is None or access_token.revoked_at is not None:
        return None

    expires_at = access_token.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    if expires_at <= datetime.now(UTC):
        return None

    return session.get(User, access_token.user_id)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    session: Session = Depends(get_auth_db),
) -> User:
    if credentials is None:
        raise HTTPException(
            status_code=401,
            detail="A bearer token is required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    user = authenticate_bearer_token(session, credentials.credentials)
    if user is None:
        raise HTTPException(
            status_code=401,
            detail="The bearer token is invalid, expired, or revoked",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user

