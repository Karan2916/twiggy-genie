import json
import uuid

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from twiggy.agent.mcp_client import MCPClientFactory
from twiggy.agent.provider import ChatProvider, OpenAICompatibleProvider
from twiggy.agent.service import (
    AgentRequestError,
    chat_turn,
    get_conversation_history,
    stream_chat_turn,
)
from twiggy.config import Settings, get_settings
from twiggy.db.session import get_db
from twiggy.models import User
from twiggy.schemas.agent import (
    ChatRequest,
    ChatResponse,
    ConversationHistoryResponse,
)
from twiggy.services.auth import get_current_user

router = APIRouter(prefix="/api/chat", tags=["chat"])
_bearer_scheme = HTTPBearer(auto_error=False)


def get_chat_provider(
    settings: Settings = Depends(get_settings),
) -> ChatProvider:
    return OpenAICompatibleProvider(settings)


def get_mcp_client_factory(
    settings: Settings = Depends(get_settings),
) -> MCPClientFactory:
    return MCPClientFactory(settings.mcp_server_url)


@router.post("", response_model=ChatResponse)
async def chat(
    request: ChatRequest,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    provider: ChatProvider = Depends(get_chat_provider),
    mcp_client_factory: MCPClientFactory = Depends(get_mcp_client_factory),
) -> ChatResponse:
    if credentials is None:
        raise HTTPException(
            status_code=401,
            detail="A bearer token is required.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return await _run_chat_turn(
        session,
        user,
        credentials.credentials,
        request,
        settings=settings,
        provider=provider,
        mcp_client_factory=mcp_client_factory,
    )


@router.post("/stream")
async def chat_stream(
    request: ChatRequest,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    provider: ChatProvider = Depends(get_chat_provider),
    mcp_client_factory: MCPClientFactory = Depends(get_mcp_client_factory),
) -> StreamingResponse:
    if credentials is None:
        raise HTTPException(
            status_code=401,
            detail="A bearer token is required.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    stream_events = await stream_chat_turn(
        session,
        user,
        credentials.credentials,
        request,
        settings=settings,
        provider=provider,
        mcp_client_factory=mcp_client_factory,
    )

    async def events():
        async for stream_event in stream_events:
            event_name = stream_event["event"]
            event_data = json.dumps(stream_event["data"], ensure_ascii=False)
            yield f"event: {event_name}\ndata: {event_data}\n\n"
            if event_name == "message_complete":
                legacy = {
                    "conversation_id": stream_event["data"].get("conversation_id"),
                    "response": stream_event["data"].get("response", ""),
                }
                yield f"event: message\ndata: {json.dumps(legacy, ensure_ascii=False)}\n\n"
        yield "event: done\ndata: [DONE]\n\n"

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


async def _run_chat_turn(
    session: Session,
    user: User,
    bearer_token: str,
    request: ChatRequest,
    *,
    settings: Settings,
    provider: ChatProvider,
    mcp_client_factory: MCPClientFactory,
) -> ChatResponse:
    try:
        return await chat_turn(
            session,
            user,
            bearer_token,
            request,
            settings=settings,
            provider=provider,
            mcp_client_factory=mcp_client_factory,
        )
    except AgentRequestError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.get(
    "/{conversation_id}/history",
    response_model=ConversationHistoryResponse,
)
def conversation_history(
    conversation_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> ConversationHistoryResponse:
    try:
        return get_conversation_history(session, user, conversation_id)
    except AgentRequestError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
