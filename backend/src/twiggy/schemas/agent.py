import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=4000)
    conversation_id: uuid.UUID | None = None
    voice_language: str | None = Field(default=None, pattern="^en$")


class ChatResponse(BaseModel):
    conversation_id: uuid.UUID
    response: str


class ConversationMessageResponse(BaseModel):
    id: uuid.UUID
    role: str
    content: str
    metadata: dict[str, Any] | None = None
    created_at: datetime


class ConversationHistoryResponse(BaseModel):
    conversation_id: uuid.UUID
    messages: list[ConversationMessageResponse]
