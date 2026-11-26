import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class CreateConversationRequest(BaseModel):
    login: str = Field(min_length=1, max_length=128)

    @field_validator("login")
    @classmethod
    def login_not_empty(cls, value: str) -> str:
        login = value.strip()
        if not login:
            raise ValueError("Login can not be empty")
        return login


class MessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    conversation_id: uuid.UUID
    sender_id: uuid.UUID
    body: str
    client_msg_id: uuid.UUID
    created_at: datetime


class ConversationSummary(BaseModel):
    id: uuid.UUID
    peer_id: uuid.UUID
    peer_login: str
    last_message: MessageResponse | None
    unread_count: int
    last_read_message_id: int | None


class ConversationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    peer_id: uuid.UUID
    peer_login: str
    last_message: MessageResponse | None
    unread_count: int
    last_read_message_id: int | None


class MessageListResponse(BaseModel):
    messages: list[MessageResponse]


class SendCommand(BaseModel):
    type: str = "send"
    conversation_id: uuid.UUID
    client_msg_id: uuid.UUID
    body: str


class ReadCommand(BaseModel):
    type: str = "read"
    conversation_id: uuid.UUID
    message_id: int = Field(gt=0)
