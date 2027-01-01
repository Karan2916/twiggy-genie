import secrets
from datetime import UTC, datetime, timedelta

import bcrypt
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from twiggy.models import AccessToken, User, UserProfile
from twiggy.schemas.account import LoginRequest, SignupRequest
from twiggy.services import catalog
from twiggy.services.errors import CommerceError
from twiggy.services.tokens import hash_bearer_token


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("ascii")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("ascii"))
    except (ValueError, UnicodeDecodeError):
        return False


def issue_bearer_token(session: Session, user: User, ttl_seconds: int) -> str:
    token = secrets.token_urlsafe(32)
    session.add(
        AccessToken(
            user_id=user.id,
            token_hash=hash_bearer_token(token),
            expires_at=datetime.now(UTC) + timedelta(seconds=ttl_seconds),
        )
    )
    session.commit()
    return token


def signup(session: Session, request: SignupRequest, ttl_seconds: int) -> str:
    user = User(
        name=request.name,
        email=str(request.email).casefold(),
        password_hash=hash_password(request.password),
    )
    try:
        with session.begin():
            city = catalog.city_for_location(session, request.address) or "Bengaluru"
            profile = UserProfile(
                address=request.address,
                city=city,
                diet=request.diet,
                allergens=request.allergens,
                default_budget=request.default_budget,
            )
            session.add(user)
            session.flush()
            profile.user_id = user.id
            session.add(profile)
    except IntegrityError as exc:
        raise CommerceError(409, "An account with that email already exists.") from exc
    return issue_bearer_token(session, user, ttl_seconds)


def login(session: Session, request: LoginRequest, ttl_seconds: int) -> str:
    user = session.scalar(select(User).where(User.email == str(request.email).casefold()))
    if user is None or not verify_password(request.password, user.password_hash):
        raise CommerceError(401, "Email or password is incorrect.")
    return issue_bearer_token(session, user, ttl_seconds)
