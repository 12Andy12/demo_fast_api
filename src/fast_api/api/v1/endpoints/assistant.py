from collections.abc import AsyncIterator

from fastapi import APIRouter, HTTPException, Response, UploadFile
from fastapi.responses import StreamingResponse

from fast_api.api.dependencies.authorization import CurrentUser
from fast_api.api.dependencies.orchestra import CurrentOrchestra, upstream_status
from fast_api.clients.orchestra import OrchestraError
from fast_api.schemas.assistant import (
    AssistantDocumentListResponse,
    AssistantDocumentResponse,
    AssistantModelListResponse,
    AssistantThreadResponse,
    AssistantTurnRequest,
)
from fast_api.utils.sse import format_sse

router = APIRouter(prefix="/assistant", tags=["assistant"])

_SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "X-Accel-Buffering": "no",
}


@router.post("/turns")
async def turn(body: AssistantTurnRequest, user: CurrentUser, orchestra: CurrentOrchestra) -> StreamingResponse:
    if orchestra is None:
        raise HTTPException(status_code=503, detail="оркестратор не настроен")
    text = body.text.strip()
    if not text:
        raise HTTPException(status_code=422, detail="пустое сообщение")
    stream = orchestra.iter_turn(str(user.id), body.thread_id, text, body.model)
    try:
        # Попытка получить первый чанк/событие (проверка соединения)
        first = await anext(stream)
    except StopAsyncIteration:
        first = None
    except OrchestraError as exc:
        raise HTTPException(status_code=upstream_status(exc), detail=exc.detail) from exc

    async def frames() -> AsyncIterator[bytes]:
        if first is not None:
            yield format_sse(first)
        try:
            async for event in stream:
                yield format_sse(event)
        except OrchestraError as exc:
            yield format_sse({"event": "error", "detail": exc.detail})

    return StreamingResponse(frames(), media_type="text/event-stream", headers=_SSE_HEADERS)


@router.get("/models", response_model=AssistantModelListResponse)
async def models(user: CurrentUser, orchestra: CurrentOrchestra) -> AssistantModelListResponse:
    if orchestra is None:
        raise HTTPException(status_code=503, detail="оркестратор не настроен")
    try:
        payload = await orchestra.list_models(str(user.id))
    except OrchestraError as exc:
        raise HTTPException(status_code=upstream_status(exc), detail=exc.detail) from exc
    return AssistantModelListResponse.model_validate(payload)


@router.post("/turns/{turn_id}/cancel", status_code=204)
async def cancel_turn(turn_id: str, user: CurrentUser, orchestra: CurrentOrchestra) -> Response:
    if orchestra is None:
        raise HTTPException(status_code=503, detail="оркестратор не настроен")
    try:
        await orchestra.cancel_turn(str(user.id), turn_id)
    except OrchestraError as exc:
        raise HTTPException(status_code=upstream_status(exc), detail=exc.detail) from exc
    return Response(status_code=204)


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


@router.get("/documents", response_model=AssistantDocumentListResponse)
async def documents(user: CurrentUser, orchestra: CurrentOrchestra) -> AssistantDocumentListResponse:
    if orchestra is None:
        raise HTTPException(status_code=503, detail="оркестратор не настроен")
    try:
        payload = await orchestra.list_documents(str(user.id))
    except OrchestraError as exc:
        raise HTTPException(status_code=upstream_status(exc), detail=exc.detail) from exc
    return AssistantDocumentListResponse.model_validate(payload)


@router.delete("/documents/{document_id}", status_code=204)
async def delete_document(document_id: str, user: CurrentUser, orchestra: CurrentOrchestra) -> Response:
    if orchestra is None:
        raise HTTPException(status_code=503, detail="оркестратор не настроен")
    try:
        await orchestra.delete_document(str(user.id), document_id)
    except OrchestraError as exc:
        raise HTTPException(status_code=upstream_status(exc), detail=exc.detail) from exc
    return Response(status_code=204)


@router.get("/documents/{document_id}/file")
async def download_document(document_id: str, user: CurrentUser, orchestra: CurrentOrchestra) -> Response:
    if orchestra is None:
        raise HTTPException(status_code=503, detail="оркестратор не настроен")
    try:
        content, disposition = await orchestra.download_document(str(user.id), document_id)
    except OrchestraError as exc:
        raise HTTPException(status_code=upstream_status(exc), detail=exc.detail) from exc
    headers = {"Content-Disposition": disposition} if disposition else None
    return Response(content=content, media_type="application/pdf", headers=headers)
