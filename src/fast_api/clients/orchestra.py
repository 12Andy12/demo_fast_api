from collections.abc import AsyncIterator

import httpx

from fast_api.utils.sse import iter_sse_events


class OrchestraError(Exception):
    """Оркестратор ответил ошибкой или до него не достучаться."""

    def __init__(self, status: int, detail: str) -> None:
        self.status = status
        self.detail = detail
        super().__init__(detail)


class OrchestraClient:
    """Ходит в demo_orchestra. Браузер этот адрес не видит."""

    def __init__(self, base_url: str, service_token: str) -> None:
        self._base_url = base_url.rstrip("/")
        self._token = service_token
        self._http = httpx.AsyncClient(timeout=httpx.Timeout(300.0, connect=5.0))

    @property
    def configured(self) -> bool:
        return bool(self._base_url and self._token)

    def _headers(self, user_id: str) -> dict[str, str]:
        return {
            "X-Service-Token": self._token,
            "X-User-Id": user_id,
        }

    async def list_models(self, user_id: str) -> dict[str, object]:
        if not self.configured:
            raise OrchestraError(503, "оркестратор не настроен")
        try:
            response = await self._http.get(
                f"{self._base_url}/v1/models",
                headers=self._headers(user_id),
            )
        except httpx.HTTPError as exc:
            raise OrchestraError(503, "оркестратор недоступен") from exc
        if response.status_code >= 400:
            raise OrchestraError(response.status_code, _detail(response.text))
        payload = response.json()
        if not isinstance(payload, dict):
            raise OrchestraError(502, "оркестратор вернул не объект")
        return payload

    async def iter_turn(
        self,
        user_id: str,
        thread_id: str | None,
        text: str,
        model: str | None = None,
    ) -> AsyncIterator[dict[str, object]]:
        if not self.configured:
            raise OrchestraError(503, "оркестратор не настроен")
        body: dict[str, object] = {"thread_id": thread_id, "text": text}
        if model:
            body["model"] = model
        try:
            async with self._http.stream(
                "POST",
                f"{self._base_url}/v1/turns",
                json=body,
                headers={**self._headers(user_id), "Accept": "text/event-stream"},
            ) as response:
                if response.status_code >= 400:
                    body = (await response.aread()).decode("utf-8", errors="replace")
                    raise OrchestraError(response.status_code, _detail(body))
                async for event in iter_sse_events(response.aiter_bytes()):
                    yield event
        except httpx.HTTPError as exc:
            raise OrchestraError(503, "оркестратор недоступен") from exc

    async def cancel_turn(self, user_id: str, turn_id: str) -> None:
        if not self.configured:
            raise OrchestraError(503, "оркестратор не настроен")
        try:
            response = await self._http.post(
                f"{self._base_url}/v1/turns/{turn_id}/cancel",
                headers=self._headers(user_id),
            )
        except httpx.HTTPError as exc:
            raise OrchestraError(503, "оркестратор недоступен") from exc
        if response.status_code >= 400:
            raise OrchestraError(response.status_code, _detail(response.text))

    async def get_thread(self, user_id: str, thread_id: str) -> dict[str, object]:
        if not self.configured:
            raise OrchestraError(503, "оркестратор не настроен")
        try:
            response = await self._http.get(
                f"{self._base_url}/v1/threads/{thread_id}",
                headers=self._headers(user_id),
            )
        except httpx.HTTPError as exc:
            raise OrchestraError(503, "оркестратор недоступен") from exc
        if response.status_code >= 400:
            raise OrchestraError(response.status_code, _detail(response.text))

        payload = response.json()

        if not isinstance(payload, dict):
            raise OrchestraError(502, "оркестратор вернул не объект")

        return payload

    async def upload_document(self, user_id: str, filename: str, content: bytes, content_type: str) -> dict[str, object]:
        if not self.configured:
            raise OrchestraError(503, "оркестратор не настроен")
        try:
            response = await self._http.post(
                f"{self._base_url}/v1/documents",
                headers=self._headers(user_id),
                files={"file": (filename, content, content_type or "application/pdf")},
                timeout=180.0,
            )
        except httpx.HTTPError as exc:
            raise OrchestraError(503, "оркестратор недоступен") from exc
        if response.status_code >= 400:
            raise OrchestraError(response.status_code, _detail(response.text))
        payload = response.json()
        if not isinstance(payload, dict):
            raise OrchestraError(502, "оркестратор вернул не объект")
        return payload

    async def list_documents(self, user_id: str) -> dict[str, object]:
        if not self.configured:
            raise OrchestraError(503, "оркестратор не настроен")
        try:
            response = await self._http.get(
                f"{self._base_url}/v1/documents",
                headers=self._headers(user_id),
            )
        except httpx.HTTPError as exc:
            raise OrchestraError(503, "оркестратор недоступен") from exc
        if response.status_code >= 400:
            raise OrchestraError(response.status_code, _detail(response.text))
        payload = response.json()
        if not isinstance(payload, dict):
            raise OrchestraError(502, "оркестратор вернул не объект")
        return payload

    async def delete_document(self, user_id: str, document_id: str) -> None:
        if not self.configured:
            raise OrchestraError(503, "оркестратор не настроен")
        try:
            response = await self._http.delete(
                f"{self._base_url}/v1/documents/{document_id}",
                headers=self._headers(user_id),
            )
        except httpx.HTTPError as exc:
            raise OrchestraError(503, "оркестратор недоступен") from exc
        if response.status_code >= 400:
            raise OrchestraError(response.status_code, _detail(response.text))

    async def download_document(self, user_id: str, document_id: str) -> tuple[bytes, str | None]:
        if not self.configured:
            raise OrchestraError(503, "оркестратор не настроен")
        try:
            response = await self._http.get(
                f"{self._base_url}/v1/documents/{document_id}/file",
                headers=self._headers(user_id),
            )
        except httpx.HTTPError as exc:
            raise OrchestraError(503, "оркестратор недоступен") from exc
        if response.status_code >= 400:
            raise OrchestraError(response.status_code, _detail(response.text))
        disposition = response.headers.get("content-disposition")
        return response.content, disposition

    async def close(self) -> None:
        await self._http.aclose()


def _detail(body: str) -> str:
    text = body.strip()
    if not text:
        return "оркестратор недоступен"
    if len(text) > 300:
        return text[:300]
    return text
