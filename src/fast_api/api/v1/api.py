from fastapi import APIRouter
from fast_api.api.v1.endpoints.wallets import router as wallets_router
from fast_api.api.v1.endpoints.operations import router as operations_router
from fast_api.api.v1.endpoints.user import router as users_router

api_router = APIRouter(prefix="/api/v1", tags=["api"])

api_router.include_router(wallets_router)
api_router.include_router(operations_router)
api_router.include_router(users_router)
