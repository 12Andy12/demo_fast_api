from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from fast_api.utils.paths import PROJECT_ROOT


class Settings(BaseSettings):
    COIN_MARKET_CAP_API_KEY: SecretStr = Field(..., min_length=1)

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def settings() -> Settings:
    return Settings()
