from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict


class CryptocurrencyQuote(BaseModel):
    """Одна котировка из v3: quote — массив, валюта указана в symbol."""

    model_config = ConfigDict(extra="ignore")

    id: int
    symbol: str
    price: Decimal | None = None
    volume_24h: Decimal | None = None
    volume_change_24h: Decimal | None = None
    percent_change_1h: Decimal | None = None
    percent_change_24h: Decimal | None = None
    percent_change_7d: Decimal | None = None
    percent_change_30d: Decimal | None = None
    market_cap: Decimal | None = None
    market_cap_dominance: Decimal | None = None
    fully_diluted_market_cap: Decimal | None = None
    last_updated: datetime | None = None


class CryptocurrencyPlatform(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: int
    name: str
    symbol: str
    slug: str
    token_address: str


class CryptocurrencyResponse(BaseModel):
    """Элемент data из /v3/cryptocurrency/listings/latest и quotes/latest."""

    model_config = ConfigDict(extra="ignore")

    id: int
    name: str
    symbol: str
    slug: str
    cmc_rank: int | None = None
    num_market_pairs: int | None = None
    circulating_supply: Decimal | None = None
    total_supply: Decimal | None = None
    max_supply: Decimal | None = None
    infinite_supply: bool | None = None
    date_added: datetime | None = None
    last_updated: datetime | None = None
    platform: CryptocurrencyPlatform | None = None
    quote: list[CryptocurrencyQuote]
