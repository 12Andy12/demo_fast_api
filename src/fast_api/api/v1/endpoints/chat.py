from uuid import UUID

from fastapi import APIRouter, Query, WebSocket

from fast_api.api.dependencies.authorization import CurrentUser
from fast_api.api.infrastructure.chat_socket import ChatConnection
from fast_api.repository.database import CurrentSession
from fast_api.schemas.chat import (
    ConversationResponse,
    CreateConversationRequest,
    MessageListResponse,
    MessageResponse,
)
from fast_api.service import chat as chat_service

router = APIRouter(prefix="/conversations", tags=["chat"])
ws_router = APIRouter(tags=["chat"])


@router.post("", response_model=ConversationResponse)
async def create_conversation(
    body: CreateConversationRequest,
    session: CurrentSession,
    user: CurrentUser,
) -> ConversationResponse:
    summary = await chat_service.open_conversation(session, user, body.login)
    return ConversationResponse.model_validate(summary)


@router.get("", response_model=list[ConversationResponse])
async def list_conversations(session: CurrentSession, user: CurrentUser) -> list[ConversationResponse]:
    summaries = await chat_service.list_conversations(session, user)
    return [ConversationResponse.model_validate(summary) for summary in summaries]


@router.get("/{conversation_id}/messages", response_model=MessageListResponse)
async def list_messages(
    conversation_id: UUID,
    session: CurrentSession,
    user: CurrentUser,
    limit: int = Query(default=50, ge=1, le=100),
    before: int | None = Query(default=None, ge=1),
) -> MessageListResponse:
    messages = await chat_service.list_messages(session, user, conversation_id, limit, before)
    return MessageListResponse(messages=[MessageResponse.model_validate(message) for message in messages])


@ws_router.websocket("/ws")
async def chat_socket(websocket: WebSocket) -> None:
    await ChatConnection(websocket).run()
