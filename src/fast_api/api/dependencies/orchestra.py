from typing import Annotated

from fastapi import Depends, Request

from fast_api.clients.orchestra import OrchestraClient, OrchestraError


def get_orchestra(request: Request) -> OrchestraClient | None:
    return getattr(request.app.state, "orchestra", None)


CurrentOrchestra = Annotated[OrchestraClient | None, Depends(get_orchestra)]


def upstream_status(error: OrchestraError) -> int:
    """Ошибка оркестратора не должна выглядеть как отказ входа пользователя."""
    if error.status == 401:
        return 503
    if 400 <= error.status < 500:
        return error.status
    return 503
