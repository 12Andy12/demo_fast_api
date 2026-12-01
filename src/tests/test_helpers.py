"""Мелкие чистые функции, до которых HTTP-тест не доходит.

Здесь проверка секрета, схемы пароля, часов в SQLite, имён лог-файлов,
кодека Redis, склейки публичной ссылки и разбор ответов S3 и CoinMarketCap.
"""

import asyncio
from datetime import UTC, datetime, timedelta, timezone
from typing import Self

import pytest
from botocore.exceptions import ClientError
from pydantic import SecretStr, ValidationError

from fast_api.api.dependencies.redis_client import decode_redis, encode_redis
from fast_api.clients.coin_market_cap_client import CoinMarketCapClient
from fast_api.clients.http_client import HttpClient
from fast_api.clients.s3_storage import S3ObjectNotFound, S3Storage, S3StorageError
from fast_api.repository.models.operation import UtcDateTime
from fast_api.schemas.user_request import EmailUpdate, UserCreate, UserCreateForm
from fast_api.service.avatars import public_avatar_url
from fast_api.utils.config import Settings
from fast_api.utils.log_manager import _log_filename, _log_group


def _settings(**overrides: object) -> Settings:
    # Свой экземпляр, не кеш settings(): боевой .env тут не подменяется.
    values: dict[str, object] = {
        "COIN_MARKET_CAP_API_KEY": "cmc-key",
        "SECRET_KEY": "0123456789abcdef" * 4,
        "S3_ENDPOINT_URL": "http://s3.local",
        "S3_PUBLIC_URL": "http://public.local/",
        "S3_ACCESS_KEY": "access",
        "S3_SECRET_KEY": "secret",
        "S3_BUCKET_NAME": "avatars",
        "POSTGRES_USER": "app",
        "POSTGRES_PASSWORD": "pw",
        "POSTGRES_DB": "db",
        "POSTGRES_HOST": "db.local",
        "POSTGRES_PORT": 5432,
    }
    values.update(overrides)
    return Settings(**values)  # type: ignore[arg-type]


def test_secret_key_must_be_long_and_not_repetitive() -> None:
    # 64 символа и хотя бы 10 разных: отсекаем и короткий ключ, и строку из одного символа.
    built = _settings()
    assert isinstance(built.SECRET_KEY, SecretStr)

    with pytest.raises(ValidationError, match="не короче 64"):
        _settings(SECRET_KEY="short")
    with pytest.raises(ValidationError, match="предсказуем"):
        _settings(SECRET_KEY="a" * 64)


def test_database_url_is_asyncpg() -> None:
    # DATABASE_URL собирается из полей Postgres. Пароль в проверку не кладём, смотрим только части адреса.
    # У PostgresDsn это MultiHostUrl: логин и хост лежат в hosts(), не в отдельных полях.
    url = _settings().DATABASE_URL
    host = url.hosts()[0]

    assert url.scheme == "postgresql+asyncpg"
    assert url.path == "/db"
    assert host["username"] == "app"
    assert host["host"] == "db.local"
    assert host["port"] == 5432


def test_email_address_is_normalized_in_request_models() -> None:
    # Пустая строка очищает почту. Регистр и пробелы не создают другой адрес.
    created = UserCreateForm(username="alice", password="secret", email=" Alice@Example.com ")
    cleared = EmailUpdate(email="  ")
    missing = UserCreateForm(username="alice", password="secret")

    assert created.email == "alice@example.com"
    assert cleared.email is None
    assert missing.email is None
    assert EmailUpdate(email=None).email is None

    with pytest.raises(ValidationError, match="Некорректный адрес почты"):
        UserCreateForm(username="alice", password="secret", email="not-an-email")
    with pytest.raises(ValidationError, match="Некорректный адрес почты"):
        EmailUpdate(email="a@b")


def test_user_create_checks_password_strength() -> None:
    # Схема пока не подключена к ручке (ручка принимает любую OAuth2-форму).
    # Тест фиксирует правила, которые валидатор уже требует.
    UserCreate(username="alice", password="Secret12")

    with pytest.raises(ValidationError, match="заглавную"):
        UserCreate(username="alice", password="secret12")
    with pytest.raises(ValidationError, match="строчную"):
        UserCreate(username="alice", password="SECRET12")
    with pytest.raises(ValidationError, match="цифру"):
        UserCreate(username="alice", password="Secretab")
    with pytest.raises(ValidationError):
        UserCreate(username="alice", password="Aa1aaaa")
    with pytest.raises(ValidationError):
        UserCreate(username="alice", password="Secret1" + "a" * 122)


def test_utc_datetime_stores_naive_utc_and_reads_it_back_aware() -> None:
    # SQLite не хранит пояс. В базу пишем наивный UTC, при чтении возвращаем пояс UTC.
    column = UtcDateTime()
    moscow = timezone(timedelta(hours=3))

    stored = column.process_bind_param(datetime(2026, 11, 21, 15, 0, tzinfo=moscow), None)
    naive = datetime(2026, 11, 21, 12, 0)

    assert stored == naive
    assert column.process_bind_param(naive, None) is naive
    assert column.process_bind_param(None, None) is None
    assert column.process_result_value(naive, None) == naive.replace(tzinfo=UTC)
    aware = naive.replace(tzinfo=UTC)
    assert column.process_result_value(aware, None) is aware
    assert column.process_result_value(None, None) is None


def test_log_names_group_by_root_and_drop_forbidden_characters() -> None:
    # Файл называется по куску имени логгера до первой точки. Знаки, запрещённые в Windows, заменяются.
    assert _log_group("uvicorn.access") == "uvicorn"
    assert _log_group("fast_api") == "fast_api"
    assert _log_group("") == "root"
    assert _log_filename("uvicorn") == "uvicorn.log"
    assert _log_filename("a<b>c") == "a_b_c.log"
    assert _log_filename("...") == "root.log"
    assert _log_filename(" ok ") == "ok.log"


def test_redis_codec_roundtrip() -> None:
    # Клиент Redis отдаёт bytes. Строки, которые мы сами туда положили, читаются обратно.
    assert decode_redis(encode_redis("привет")) == "привет"
    assert decode_redis("уже строка") == "уже строка"


def test_public_avatar_url_skips_empty_key() -> None:
    # Пустой ключ — аватара нет, ссылку не клеим. Хвостовой слэш базового URL снимается.
    assert public_avatar_url(None) is None
    assert public_avatar_url("") is None
    url = public_avatar_url("avatars/a.jpg")
    assert url is not None
    assert url.endswith("/avatars/a.jpg")
    assert "//" not in url.split("://", 1)[1]


class _Body:
    def __init__(self, payload: bytes) -> None:
        self.payload = payload

    async def read(self) -> bytes:
        return self.payload


class _S3Client:
    """Подмена boto-клиента. error — ClientError, который должен увидеть S3Storage."""

    def __init__(self, error: ClientError | None = None, content_type: str | None = "image/png") -> None:
        self.error = error
        self.content_type = content_type
        self.calls: list[tuple[str, dict[str, object]]] = []

    async def put_object(self, **kwargs: object) -> None:
        self.calls.append(("put", kwargs))
        if self.error is not None:
            raise self.error

    async def get_object(self, **kwargs: object) -> dict[str, object]:
        self.calls.append(("get", kwargs))
        if self.error is not None:
            raise self.error
        response: dict[str, object] = {"Body": _Body(b"png")}
        if self.content_type is not None:
            response["ContentType"] = self.content_type
        return response

    async def delete_object(self, **kwargs: object) -> None:
        self.calls.append(("delete", kwargs))
        if self.error is not None:
            raise self.error


def _client_error(code: str) -> ClientError:
    return ClientError({"Error": {"Code": code, "Message": code}}, "GetObject")


def _storage(client: object | None) -> S3Storage:
    # __new__, а не конструктор: конструктор сразу создаёт клиент aioboto3 и тянет сеть в тест.
    storage = S3Storage.__new__(S3Storage)
    storage._bucket = "bucket"
    storage._client = client
    return storage


def test_s3_storage_requires_connect_and_maps_client_errors() -> None:
    # До connect() клиента нет. NoSuchKey, 404 и NotFound становятся S3ObjectNotFound.
    # Прочие коды boto — общий отказ. Чтение без ContentType отдаёт application/octet-stream.

    async def scenario() -> None:
        with pytest.raises(S3StorageError, match="not connected"):
            await _storage(None).put_bytes("a", b"b", "image/png")

        with pytest.raises(S3ObjectNotFound):
            await _storage(_S3Client(_client_error("NoSuchKey"))).get_bytes("avatars/a")

        for code in ("404", "NotFound"):
            with pytest.raises(S3ObjectNotFound):
                await _storage(_S3Client(_client_error(code))).get_bytes("avatars/a")

        denied = _storage(_S3Client(_client_error("AccessDenied")))
        with pytest.raises(S3StorageError):
            await denied.get_bytes("avatars/a")
        with pytest.raises(S3StorageError):
            await denied.put_bytes("avatars/a", b"png", "image/png")
        with pytest.raises(S3StorageError):
            await denied.delete("avatars/a")

        boto = _S3Client()
        ok = _storage(boto)
        await ok.put_bytes("avatars/a", b"png", "image/png")
        assert boto.calls[0][1]["Bucket"] == "bucket"
        assert boto.calls[0][1]["Key"] == "avatars/a"
        assert boto.calls[0][1]["Body"] == b"png"
        assert boto.calls[0][1]["ContentType"] == "image/png"
        assert "immutable" in str(boto.calls[0][1]["CacheControl"])

        data, content_type = await ok.get_bytes("avatars/a")
        assert data == b"png"
        assert content_type == "image/png"
        await ok.delete("avatars/a")

        _, default_type = await _storage(_S3Client(content_type=None)).get_bytes("avatars/a")
        assert default_type == "application/octet-stream"

    asyncio.run(scenario())


class _Response:
    def __init__(self, payload: dict[str, object]) -> None:
        self.payload = payload

    async def json(self) -> dict[str, object]:
        return self.payload

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *_: object) -> bool:
        return False


class _Session:
    def __init__(self, payload: dict[str, object]) -> None:
        self.payload = payload
        self.calls: list[tuple[str, dict[str, object] | None]] = []
        self.closed = False
        self.close_calls = 0

    def get(self, url: str, params: dict[str, object] | None = None) -> _Response:
        self.calls.append((url, params))
        return _Response(self.payload)

    async def close(self) -> None:
        self.close_calls += 1
        self.closed = True


def test_coin_market_cap_client_reads_data_field() -> None:
    # Клиент не проверяет статус HTTP. Он забирает data, а если ключа нет — отдаёт пустой список.

    async def scenario() -> None:
        client = CoinMarketCapClient.__new__(CoinMarketCapClient)
        session = _Session({"data": [{"id": 1}]})
        client._session = session  # type: ignore[assignment]
        assert await client.get_listings() == [{"id": 1}]
        assert session.calls == [("/v3/cryptocurrency/listings/latest", None)]

        session.payload = {}
        assert await client.get_listings() == []

        session.payload = {"data": [{"id": 7}]}
        assert await client.get_currency(7) == [{"id": 7}]
        assert session.calls[-1] == ("/v3/cryptocurrency/quotes/latest", {"id": 7})

        session.payload = {}
        assert await client.get_currency(7) == []

    asyncio.run(scenario())


def test_http_client_close_is_idempotent() -> None:
    # Повторный close не зовёт сессию ещё раз: флаг closed уже поднят.

    async def scenario() -> None:
        client = HttpClient.__new__(HttpClient)
        session = _Session({})
        client._session = session  # type: ignore[assignment]
        await client.close()
        await client.close()
        assert session.close_calls == 1

    asyncio.run(scenario())
