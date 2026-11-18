from functools import lru_cache
from typing import Annotated

from pydantic import Field, PostgresDsn, SecretStr, AfterValidator, RedisDsn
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
    DATABASE_URL: PostgresDsn = "postgresql+asyncpg://app_user:strong_password@localhost:5432/app_db"
    COIN_MARKET_CAP_API_KEY: SecretStr = Field(..., min_length=1)
    SECRET_KEY: StrongSecretKey = Field(..., description="Ключ для подписи JWT (HS256)")
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    # Пример значения в .env: REDIS_URL=redis://localhost:6379/0
    # Если с паролем: redis://:password@localhost:6379/0
    REDIS_URL: RedisDsn = "redis://localhost:6379/0"

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def settings() -> Settings:
    return Settings()
