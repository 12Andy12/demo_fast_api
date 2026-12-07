import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, HTTPException, UploadFile
from fastapi.responses import StreamingResponse

from fast_api.api.dependencies.authorization import CurrentUser
from fast_api.api.dependencies.orchestra import CurrentOrchestra, upstream_status
from fast_api.clients.orchestra import OrchestraError
from fast_api.schemas.assistant import AssistantDocumentResponse, AssistantThreadResponse, AssistantTurnRequest

router = APIRouter(prefix="/assistant", tags=["assistant"])


@router.post("/turns")
async def turn(body: AssistantTurnRequest, user: CurrentUser, orchestra: CurrentOrchestra) -> StreamingResponse:
    if orchestra is None:
        raise HTTPException(status_code=503, detail="оркестратор не настроен")
    text = body.text.strip()
    if not text:
        raise HTTPException(status_code=422, detail="пустое сообщение")
    stream = orchestra.iter_turn(str(user.id), body.thread_id, text)
    try:
        # Попытка получить первый чанк (проверка соединения)
        first = await anext(stream)
    except StopAsyncIteration:
        first = b""
    except OrchestraError as exc:
        raise HTTPException(status_code=upstream_status(exc), detail=exc.detail) from exc

    async def frames() -> AsyncIterator[bytes]:
        if first:
            yield first
        try:
            async for chunk in stream:
                yield chunk
        except OrchestraError as exc:
            payload = json.dumps({"detail": exc.detail}, ensure_ascii=False)
            yield f"event: error\ndata: {payload}\n\n".encode()

    return StreamingResponse(frames(), media_type="text/event-stream")


@router.get("/threads/{thread_id}", response_model=AssistantThreadResponse)
async def thread(thread_id: str, user: CurrentUser, orchestra: CurrentOrchestra) -> AssistantThreadResponse:
    if orchestra is None:
        raise HTTPException(status_code=503, detail="оркестратор не настроен")
    try:
        payload = await orchestra.get_thread(str(user.id), thread_id)
    except OrchestraError as exc:
        raise HTTPException(status_code=upstream_status(exc), detail=exc.detail) from exc
    return AssistantThreadResponse.model_validate(payload)


@router.post("/documents", response_model=AssistantDocumentResponse)
async def upload(file: UploadFile, user: CurrentUser, orchestra: CurrentOrchestra) -> AssistantDocumentResponse:
    if orchestra is None:
        raise HTTPException(status_code=503, detail="оркестратор не настроен")
    data = await file.read()
    try:
        payload = await orchestra.upload_document(
            str(user.id),
            file.filename or "document.pdf",
            data,
            file.content_type or "application/pdf",
        )
    except OrchestraError as exc:
        raise HTTPException(status_code=upstream_status(exc), detail=exc.detail) from exc
    return AssistantDocumentResponse.model_validate(payload)
