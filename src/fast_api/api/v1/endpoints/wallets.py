import hashlib
from collections.abc import Callable
from typing import Annotated, Any

from fastapi import APIRouter, Path, status
from fastapi_cache import FastAPICache
from fastapi_cache.decorator import cache
from starlette.requests import Request
from starlette.responses import Response

from fast_api.api.dependencies.authorization import CurrentUser
from fast_api.repository.database import CurrentSession
from fast_api.schemas.wallet_request import CreateWalletRequest
from fast_api.schemas.wallet_response import WalletResponse
from fast_api.service import wallets as wallets_service

router = APIRouter(prefix="/wallets", tags=["wallets"])

WALLETS_CACHE_NAMESPACE = "wallets"
WALLETS_CACHE_EXPIRE_SECONDS = 60


def wallets_cache_key(
    func: Callable[..., Any],
    namespace: str = "",
    *,
    request: Request | None = None,
    response: Response | None = None,
    args: tuple[Any, ...] = (),
    kwargs: dict[str, Any] | None = None,
) -> str:
    # Сессия и объект User в kwargs новые на каждый запрос, из них ключ не собрать.
    # Берём id пользователя и имя кошелька, чтобы ответы разных пользователей не смешивались.
    del request, response, args
    data = kwargs or {}
    user = data.get("user")
    user_id = getattr(user, "id", None)
    wallet_name = data.get("wallet_name")
    raw = f"{func.__module__}:{func.__name__}:{user_id}:{wallet_name}"
    digest = hashlib.md5(raw.encode()).hexdigest()  # noqa: S324
    return f"{namespace}:{digest}"


@router.get("", response_model=list[WalletResponse])
@cache(
    expire=WALLETS_CACHE_EXPIRE_SECONDS,
    namespace=WALLETS_CACHE_NAMESPACE,
    key_builder=wallets_cache_key,
)
async def list_wallets(session: CurrentSession, user: CurrentUser) -> list[WalletResponse]:
    wallets = await wallets_service.list_wallets(session, user)
    return [WalletResponse.model_validate(wallet) for wallet in wallets]


@router.get("/{wallet_name}", response_model=WalletResponse)
@cache(
    expire=WALLETS_CACHE_EXPIRE_SECONDS,
    namespace=WALLETS_CACHE_NAMESPACE,
    key_builder=wallets_cache_key,
)
async def get_wallet(
    session: CurrentSession,
    user: CurrentUser,
    wallet_name: Annotated[str, Path(min_length=1, max_length=127)],
) -> WalletResponse:
    wallet = await wallets_service.get_wallet(session, user, wallet_name)
    return WalletResponse.model_validate(wallet)


@router.post("", response_model=WalletResponse, status_code=status.HTTP_201_CREATED)
async def create_wallet(
    wallet: CreateWalletRequest,
    session: CurrentSession,
    user: CurrentUser,
) -> WalletResponse:
    created = await wallets_service.create_wallet(session, user, wallet)
    await FastAPICache.clear(namespace=WALLETS_CACHE_NAMESPACE)
    return WalletResponse.model_validate(created)
