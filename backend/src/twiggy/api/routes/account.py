from fastapi import APIRouter, Depends
from fastapi import HTTPException
from datetime import UTC, datetime
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from twiggy.config import Settings, get_settings
from twiggy.db.session import get_db
from twiggy.models import Cart, Conversation, OrderConfirmation, User
from twiggy.schemas.account import (
    AuthResponse,
    LoginRequest,
    ProfilePatch,
    ProfileResponse,
    SignupRequest,
)
from twiggy.services import catalog
from twiggy.services.account import login, signup
from twiggy.services.auth import get_current_user

router = APIRouter(prefix="/api", tags=["account"])


@router.post("/auth/signup", response_model=AuthResponse, status_code=201)
def signup_account(
    request: SignupRequest,
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthResponse:
    return AuthResponse(token=signup(session, request, settings.token_ttl_seconds))


@router.post("/auth/login", response_model=AuthResponse)
def login_account(
    request: LoginRequest,
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthResponse:
    return AuthResponse(token=login(session, request, settings.token_ttl_seconds))


@router.get("/profile", response_model=ProfileResponse)
def get_profile(
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> ProfileResponse:
    db_user = session.get(User, user.id)
    if db_user is None:
        raise HTTPException(status_code=401, detail="The authenticated account is unavailable.")
    profile = db_user.profile
    if profile is None:
        return ProfileResponse(
            id=db_user.id,
            name=db_user.name,
            email=db_user.email,
            address=None,
            city=None,
            diet="veg",
            allergens=[],
            default_budget=None,
        )
    return ProfileResponse(
        id=db_user.id,
        name=db_user.name,
        email=db_user.email,
        address=profile.address,
        city=profile.city,
        diet=profile.diet,
        allergens=profile.allergens,
        default_budget=profile.default_budget,
    )


@router.patch("/profile", response_model=ProfileResponse)
def patch_profile(
    request: ProfilePatch,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> ProfileResponse:
    db_user = session.get(User, user.id)
    if db_user is None:
        raise HTTPException(status_code=401, detail="The authenticated account is unavailable.")
    profile = db_user.profile
    if profile is None:
        raise HTTPException(status_code=409, detail="The authenticated account has no profile.")
    preference_changed = bool(
        {"address", "diet", "allergens", "default_budget"} & request.model_fields_set
    )
    for field in request.model_fields_set:
        setattr(profile, field, getattr(request, field))
    if "address" in request.model_fields_set and request.address is not None:
        profile.city = catalog.city_for_location(session, request.address) or profile.city
    if preference_changed:
        cart_ids = list(
            session.scalars(select(Cart.id).where(Cart.user_id == db_user.id))
        )
        if cart_ids:
            session.execute(
                update(OrderConfirmation)
                .where(
                    OrderConfirmation.cart_id.in_(cart_ids),
                    OrderConfirmation.consumed_at.is_(None),
                    OrderConfirmation.invalidated_at.is_(None),
                )
                .values(invalidated_at=datetime.now(UTC))
            )
        for conversation in session.scalars(
            select(Conversation).where(Conversation.user_id == db_user.id)
        ):
            conversation.pending_confirmation = None
    session.commit()
    session.refresh(db_user)
    session.refresh(profile)
    return ProfileResponse(
        id=db_user.id,
        name=db_user.name,
        email=db_user.email,
        address=profile.address,
        city=profile.city,
        diet=profile.diet,
        allergens=profile.allergens,
        default_budget=profile.default_budget,
    )
