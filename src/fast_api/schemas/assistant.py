from typing import Literal

from pydantic import BaseModel, Field

# SSE turn events: API re-frames what orchestra emits.
# `status` is the turn lifecycle. `running` carries turn_id so the client can cancel.
AssistantTurnEventName = Literal["delta", "citation", "reasoning", "tool", "done", "error", "status"]
AssistantTurnStatus = Literal["running", "done", "error", "cancelled"]


class AssistantTurnRequest(BaseModel):
    thread_id: str | None = None
    text: str = Field(min_length=1, max_length=8000)
    model: str | None = Field(default=None, max_length=128)


class AssistantModel(BaseModel):
    id: str
    label: str


class AssistantModelListResponse(BaseModel):
    default: str
    models: list[AssistantModel]


class AssistantDeltaEvent(BaseModel):
    event: Literal["delta"] = "delta"
    text: str


class AssistantReasoningEvent(BaseModel):
    event: Literal["reasoning"] = "reasoning"
    text: str


class AssistantCitationEvent(BaseModel):
    event: Literal["citation"] = "citation"
    document_id: str
    text: str


class AssistantToolEvent(BaseModel):
    event: Literal["tool"] = "tool"
    name: str
    arguments: dict[str, object] | None = None


class AssistantDoneEvent(BaseModel):
    event: Literal["done"] = "done"
    thread_id: str


class AssistantErrorEvent(BaseModel):
    event: Literal["error"] = "error"
    detail: str


class AssistantStatusEvent(BaseModel):
    event: Literal["status"] = "status"
    status: AssistantTurnStatus
    turn_id: str | None = None


class AssistantMessage(BaseModel):
    role: str
    content: str


class AssistantThreadResponse(BaseModel):
    id: str
    messages: list[AssistantMessage]


class AssistantDocumentResponse(BaseModel):
    document_id: str
    filename: str
    chunks: int


class AssistantDocumentListResponse(BaseModel):
    documents: list[AssistantDocumentResponse]
