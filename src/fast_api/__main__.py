from contextlib import asynccontextmanager

from fastapi import FastAPI

from fast_api.api.exception_handlers import register_exception_handlers
from fast_api.api.v1.api import api_router
from fast_api.repository.database import init_db
from fast_api.utils.log_manager import setup_logging

setup_logging()


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    init_db()
    yield


app = FastAPI(lifespan=lifespan)
register_exception_handlers(app)
app.include_router(api_router)


def main() -> None:
    """Запуск uvicorn с общим форматом логов, включая процесс --reload."""
    import sys

    import uvicorn.config as uvicorn_config
    import uvicorn.main as uvicorn_main

    from fast_api.utils.log_manager import uvicorn_log_config

    uvicorn_config.LOGGING_CONFIG.clear()
    uvicorn_config.LOGGING_CONFIG.update(uvicorn_log_config())
    if len(sys.argv) == 1 or sys.argv[1].startswith("-"):
        sys.argv.insert(1, "fast_api.__main__:app")
    uvicorn_main.main()


if __name__ == "__main__":
    main()
