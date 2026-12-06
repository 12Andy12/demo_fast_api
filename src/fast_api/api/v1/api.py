from fastapi import APIRouter

from fast_api.api.v1.endpoints.assistant import router as assistant_router
from fast_api.api.v1.endpoints.chat import router as chat_router
from fast_api.api.v1.endpoints.chat import ws_router as chat_ws_router
from fast_api.api.v1.endpoints.coin_market_cap import router as coin_market_cap_router
from fast_api.api.v1.endpoints.operations import router as operations_router
from fast_api.api.v1.endpoints.user import router as users_router
from fast_api.api.v1.endpoints.wallets import router as wallets_router

api_router = APIRouter(prefix="/api/v1", tags=["api"])

api_router.include_router(wallets_router)
api_router.include_router(operations_router)
api_router.include_router(users_router)
api_router.include_router(coin_market_cap_router)
api_router.include_router(chat_router)
api_router.include_router(chat_ws_router)
api_router.include_router(assistant_router)
