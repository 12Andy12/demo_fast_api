from aiohttp import ClientSession


class HttpClient:
    def __init__(self, base_url: str, api_key) -> None:
        self._session = ClientSession(
            base_url=base_url,
            headers={
                "X-CMC_PRO_API_KEY": api_key,
            }
        )

    async def close(self):
        if not self._session.closed:
            await self._session.close()
