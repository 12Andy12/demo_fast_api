from contextlib import asynccontextmanager

from fastapi import FastAPI

from fast_api.api.exception_handlers import register_exception_handlers
from fast_api.api.v1.api import api_router
from fast_api.repository.database import init_db
from fast_api.utils.log_manager import setup_logging


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    init_db()
    yield


app = FastAPI(lifespan=lifespan)
register_exception_handlers(app)
app.include_router(api_router)
