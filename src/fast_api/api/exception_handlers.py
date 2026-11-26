from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from fast_api.service.errors import (
    AvatarNotFound,
    ChatWithSelf,
    ConversationNotFound,
    DomainError,
    EmptyMessage,
    InsufficientFunds,
    InvalidAvatar,
    InvalidWalletName,
    MessageNotFound,
    MessageTooLong,
    PeerNotFound,
    SameWalletTransfer,
    StorageUnavailable,
    WalletAlreadyExists,
    WalletNotFound,
)

_STATUS_BY_ERROR: dict[type[DomainError], int] = {
    InvalidWalletName: 400,
    InvalidAvatar: 400,
    InsufficientFunds: 400,
    SameWalletTransfer: 400,
    ChatWithSelf: 400,
    EmptyMessage: 400,
    MessageTooLong: 400,
    WalletNotFound: 404,
    AvatarNotFound: 404,
    PeerNotFound: 404,
    ConversationNotFound: 404,
    MessageNotFound: 404,
    WalletAlreadyExists: 409,
    StorageUnavailable: 502,
}


def register_exception_handlers(app: FastAPI) -> None:
    for error_type, status_code in _STATUS_BY_ERROR.items():
        app.add_exception_handler(error_type, _handler(status_code))


def _handler(status_code: int) -> Callable[[Request, DomainError], Awaitable[JSONResponse]]:
    async def handle_domain_error(request: Request, exc: DomainError) -> JSONResponse:
        return JSONResponse(status_code=status_code, content={"detail": exc.detail})

    return handle_domain_error
