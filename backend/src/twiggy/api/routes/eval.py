from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from twiggy.config import Settings, get_settings
from twiggy.db.session import get_db
from twiggy.schemas.eval import EvalTokenRequest, EvalTokenResponse
from twiggy.services.eval_identity import create_eval_identity

router = APIRouter(prefix="/api/eval", tags=["evaluation"])


@router.post("/token", response_model=EvalTokenResponse, status_code=201)
def create_evaluation_token(
    request: EvalTokenRequest,
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> EvalTokenResponse:
    identity = create_eval_identity(
        session,
        request,
        token_ttl_seconds=settings.token_ttl_seconds,
    )
    return EvalTokenResponse(token=identity.access_token)

