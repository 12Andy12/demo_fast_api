from fast_api.clients.http_client import HttpClient


class CoinMarketCapClient(HttpClient):
    async def get_listings(self):
        async with self._session.get(
            url="/v3/cryptocurrency/listings/latest",
        ) as response:
            result = await response.json()
            return result.get("data", [])

    async def get_currency(self, _id: int):
        async with self._session.get(
            url="/v3/cryptocurrency/quotes/latest",
            params={
                "id": _id,
            },
        ) as response:
            result = await response.json()
            return result.get("data", [])
