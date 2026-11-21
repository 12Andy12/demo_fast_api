"""Подмены Redis, S3 и CoinMarketCap.

Живут в памяти процесса. Тесты не ходят в docker и не портят рабочие данные.
"""

from fast_api.clients.s3_storage import S3ObjectNotFound, S3StorageError


class MemoryRedis:
    """Минимум команд, которые вызывают авторизация, кеш курсов и logout.

    Значения храним байтами, как redis с decode_responses=False.
    ttl запоминаем отдельно: сам словарь срок жизни не проверяет,
    тестам важно лишь, что сервис передал нужное число секунд.
    """

    def __init__(self) -> None:
        self.store: dict[str, bytes] = {}
        self.ttl: dict[str, int | None] = {}

    async def get(self, key: str) -> bytes | None:
        return self.store.get(key)

    async def set(self, key: str, value: bytes | str, ex: int | None = None) -> bool:
        self.store[key] = value if isinstance(value, bytes) else value.encode("utf-8")
        self.ttl[key] = ex
        return True

    async def setex(self, name: str, time: int, value: bytes | str) -> bool:
        # redis-py зовёт setex(name, time, value). Тот же смысл, что у set(..., ex=time).
        return await self.set(name, value, ex=time)

    async def exists(self, key: str) -> int:
        return 1 if key in self.store else 0

    async def ping(self) -> bool:
        return True

    async def aclose(self) -> None:
        return None


class FakeS3:
    """Словарь вместо бакета. Флаги включают отказы, которые у настоящего клиента даёт сеть."""

    def __init__(self) -> None:
        self.objects: dict[str, tuple[bytes, str]] = {}
        self.fail_put = False
        self.fail_get = False
        self.fail_delete = False

    async def put_bytes(self, key: str, body: bytes, content_type: str) -> None:
        if self.fail_put:
            raise S3StorageError("put failed")
        self.objects[key] = (body, content_type)

    async def get_bytes(self, key: str) -> tuple[bytes, str]:
        if self.fail_get:
            raise S3StorageError("get failed")
        found = self.objects.get(key)
        if found is None:
            raise S3ObjectNotFound(key)
        return found

    async def delete(self, key: str) -> None:
        if self.fail_delete:
            raise S3StorageError("delete failed")
        self.objects.pop(key, None)

    async def connect(self) -> None:
        return None

    async def close(self) -> None:
        return None


class FakeCoinMarketCap:
    """Ответы задаёт тест. Счётчики показывают, сходил ли сервис в «API» или взял Redis."""

    def __init__(self) -> None:
        self.listings: list[object] = []
        self.currencies: dict[int, object] = {}
        self.listing_calls = 0
        self.currency_calls = 0

    async def get_listings(self) -> list[object]:
        self.listing_calls += 1
        return self.listings

    async def get_currency(self, currency_id: int) -> object:
        self.currency_calls += 1
        return self.currencies.get(currency_id, [])

    async def close(self) -> None:
        return None
