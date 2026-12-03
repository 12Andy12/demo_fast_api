"""Подмены Redis, S3 и CoinMarketCap.

Живут в памяти процесса. Тесты не ходят в docker и не портят рабочие данные.
"""

from __future__ import annotations

import asyncio

from fast_api.clients.mail_publisher import MailPublishError, OutgoingMail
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
        self._listeners: dict[str, set[_MemoryPubSub]] = {}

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

    async def delete(self, *keys: str) -> int:
        removed = 0
        for key in keys:
            if self.store.pop(key, None) is not None:
                self.ttl.pop(key, None)
                removed += 1
        return removed

    async def ping(self) -> bool:
        return True

    async def aclose(self) -> None:
        return None

    def pubsub(self) -> _MemoryPubSub:
        return _MemoryPubSub(self)

    async def publish(self, channel: str, message: bytes | str) -> int:
        payload = message if isinstance(message, bytes) else message.encode("utf-8")
        listeners = list(self._listeners.get(channel, ()))
        for listener in listeners:
            await listener.push(channel, payload)
        return len(listeners)


class _MemoryPubSub:
    """Очередь вместо Redis Pub/Sub. Слушатель видит только каналы, на которые подписался."""

    def __init__(self, redis: MemoryRedis) -> None:
        self._redis = redis
        self._channels: set[str] = set()
        self._queue: asyncio.Queue[dict[str, object] | None] = asyncio.Queue()

    async def subscribe(self, *channels: str) -> None:
        for channel in channels:
            self._channels.add(channel)
            self._redis._listeners.setdefault(channel, set()).add(self)
            await self._queue.put({"type": "subscribe", "pattern": None, "channel": channel.encode(), "data": 1})

    async def unsubscribe(self, *channels: str) -> None:
        names = channels or tuple(self._channels)
        for channel in names:
            self._channels.discard(channel)
            bucket = self._redis._listeners.get(channel)
            if bucket is not None:
                bucket.discard(self)
            await self._queue.put({"type": "unsubscribe", "pattern": None, "channel": channel.encode(), "data": 0})

    async def push(self, channel: str, payload: bytes) -> None:
        if channel not in self._channels:
            return
        await self._queue.put({"type": "message", "pattern": None, "channel": channel.encode(), "data": payload})

    async def listen(self):
        while True:
            message = await self._queue.get()
            if message is None:
                return
            yield message

    async def aclose(self) -> None:
        for channel in list(self._channels):
            bucket = self._redis._listeners.get(channel)
            if bucket is not None:
                bucket.discard(self)
        self._channels.clear()
        await self._queue.put(None)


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


class FakeMail:
    """Список писем вместо RabbitMQ."""

    def __init__(self) -> None:
        self.messages: list[OutgoingMail] = []
        self.fail = False

    async def publish(self, message: OutgoingMail) -> None:
        if self.fail:
            raise MailPublishError("broker down")
        self.messages.append(message)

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
