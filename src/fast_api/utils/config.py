from functools import lru_cache
from typing import Annotated

from pydantic import AfterValidator, Field, PostgresDsn, RedisDsn, SecretStr, computed_field
from pydantic_settings import BaseSettings, SettingsConfigDict

from fast_api.utils.paths import PROJECT_ROOT


def validate_secret_key(secret: SecretStr) -> SecretStr:
    value = secret.get_secret_value()

    # 1. Проверка минимальной длины (для hex-строки 32 байта = 64 символа)
    if len(value) < 64:
        raise ValueError("SECRET_KEY должен быть не короче 64 символов (32 байта в hex)")

    # 2. Защита от строк вида "000000..." или "aaaaaaaa..."
    if len(set(value)) < 10:
        raise ValueError("SECRET_KEY слишком предсказуем (низкое разнообразие символов)")

    return secret


StrongSecretKey = Annotated[SecretStr, AfterValidator(validate_secret_key)]


class Settings(BaseSettings):
    POSTGRES_USER: str = "app_user"
    POSTGRES_PASSWORD: SecretStr = SecretStr("strong_password")
    POSTGRES_DB: str = "app_db"
    POSTGRES_HOST: str = "localhost"
    POSTGRES_PORT: int = 5432
    COIN_MARKET_CAP_API_KEY: SecretStr = Field(..., min_length=1)
    SECRET_KEY: StrongSecretKey = Field(..., description="Ключ для подписи JWT (HS256)")
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    # С хоста: localhost, в сети compose: redis
    REDIS_HOST: str = "localhost"
    REDIS_PORT: int = 6379
    REDIS_DB: int = 0
    REDIS_PASSWORD: SecretStr = Field(..., min_length=1)
    # API S3. С хоста: http://localhost:9000, в docker-сети: http://minio:9000
    S3_ENDPOINT_URL: str
    # Базовый URL, с которого браузер скачивает публичные объекты
    S3_PUBLIC_URL: str
    S3_ACCESS_KEY: SecretStr
    S3_SECRET_KEY: SecretStr
    S3_BUCKET_NAME: str
    # С хоста: amqp://guest:guest@localhost:5672/ , в сети compose: amqp://guest:guest@rabbitmq:5672/
    RABBITMQ_URL: str = "amqp://guest:guest@localhost:5672/"
    # Запасной адрес ссылки в письме, если запрос пришёл без заголовков прокси.
    # Локально край — http://localhost. На сервере — https://project.devlinks.ru.
    # Из браузера берётся реальный хост: localhost, IP в Wi-Fi, Vite или имя сайта.
    PUBLIC_SITE_URL: str = "http://localhost"
    # Оркестратор чата с моделью. С хоста: http://127.0.0.1:8090
    # В compose API: http://orchestra:8090 (сеть orchestra).
    # Пустой токен — ручки /assistant отвечают 503, остальной API работает.
    ORCHESTRA_URL: str = "http://127.0.0.1:8090"
    ORCHESTRA_SERVICE_TOKEN: SecretStr = SecretStr("")

    @computed_field
    @property
    def DATABASE_URL(self) -> PostgresDsn:
        return PostgresDsn.build(
            scheme="postgresql+asyncpg",
            username=self.POSTGRES_USER,
            password=self.POSTGRES_PASSWORD.get_secret_value(),
            host=self.POSTGRES_HOST,
            port=self.POSTGRES_PORT,
            path=self.POSTGRES_DB,
        )

    @computed_field
    @property
    def REDIS_URL(self) -> RedisDsn:
        return RedisDsn.build(
            scheme="redis",
            host=self.REDIS_HOST,
            port=self.REDIS_PORT,
            password=self.REDIS_PASSWORD.get_secret_value(),
            path=str(self.REDIS_DB),
        )

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def settings() -> Settings:
    return Settings()
