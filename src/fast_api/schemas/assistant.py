from pydantic import BaseModel, Field


class AssistantTurnRequest(BaseModel):
    thread_id: str | None = None
    text: str = Field(min_length=1, max_length=8000)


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
