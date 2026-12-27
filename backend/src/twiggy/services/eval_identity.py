import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from twiggy.models import AccessToken, User, UserProfile
from twiggy.schemas.eval import EvalTokenRequest
from twiggy.services.tokens import hash_bearer_token


@dataclass(frozen=True)
class CreatedEvalIdentity:
    user_id: uuid.UUID
    access_token: str
    expires_at: datetime
    expires_in: int


def _hash_generated_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=16_384, r=8, p=1, dklen=32
    )
    return f"scrypt$16384$8$1${salt.hex()}${digest.hex()}"


def create_eval_identity(
    session: Session,
    profile: EvalTokenRequest,
    token_ttl_seconds: int,
) -> CreatedEvalIdentity:
    if token_ttl_seconds <= 0:
        raise ValueError("Token lifetime must be positive")

    now = datetime.now(UTC)
    expires_at = now + timedelta(seconds=token_ttl_seconds)
    bearer_token = secrets.token_urlsafe(32)
    user = User(
        name="Evaluation user",
        email=f"{uuid.uuid4().hex}@eval.twiggy.invalid",
        password_hash=_hash_generated_password(secrets.token_urlsafe(32)),
    )
    user_profile = UserProfile(
        address=None,
        city=profile.city,
        diet=profile.diet,
        allergens=profile.allergens,
        default_budget=profile.budget,
    )
    access_token = AccessToken(
        token_hash=hash_bearer_token(bearer_token),
        expires_at=expires_at,
    )

    with session.begin():
        session.add(user)
        session.flush()
        user_profile.user_id = user.id
        access_token.user_id = user.id
        session.add_all([user_profile, access_token])

    return CreatedEvalIdentity(
        user_id=user.id,
        access_token=bearer_token,
        expires_at=expires_at,
        expires_in=token_ttl_seconds,
    )

