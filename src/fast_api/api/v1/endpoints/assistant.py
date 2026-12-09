import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, HTTPException, Response, UploadFile
from fastapi.responses import StreamingResponse

from fast_api.api.dependencies.authorization import CurrentUser
from fast_api.api.dependencies.orchestra import CurrentOrchestra, upstream_status
from fast_api.clients.orchestra import OrchestraError
from fast_api.schemas.assistant import (
    AssistantDocumentListResponse,
    AssistantDocumentResponse,
    AssistantThreadResponse,
    AssistantTurnRequest,
)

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
