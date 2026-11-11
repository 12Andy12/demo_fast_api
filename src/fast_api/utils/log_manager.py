import logging
import re
import sys
from pathlib import Path

from rich.console import Console
from rich.logging import RichHandler
from rich.traceback import install as install_rich_traceback

from fast_api.utils.paths import LOGS_DIR

LOG_FORMAT = "%(message)s"
LOG_DATEFMT = "%H:%M:%S"
FILE_FORMAT = "%(asctime)s %(levelname)-8s %(name)s: %(message)s"
FILE_DATEFMT = "%Y-%m-%d %H:%M:%S"
_TRACEBACK_SUPPRESS = ("PySide6", "shiboken6")
_INVALID_FILENAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')

logger = logging.getLogger("accounting")
_console: Console | None = None


def get_console() -> Console | None:
    """Консоль Rich, общая для логов и прогресс-бара."""
    return _console


class _LoggerFileRouter(logging.Handler):
    """Пишет запись в logs/{корневое имя логгера}.log."""

    def __init__(self, directory: Path) -> None:
        super().__init__()
        self._directory = directory
        self._handlers: dict[str, logging.FileHandler] = {}
        self._directory.mkdir(parents=True, exist_ok=True)
        self.setFormatter(
            logging.Formatter(FILE_FORMAT, datefmt=FILE_DATEFMT),
        )

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self._handler_for(record.name).emit(record)
        except Exception:
            self.handleError(record)

    def _handler_for(self, name: str) -> logging.FileHandler:
        group = _log_group(name)
        handler = self._handlers.get(group)
        if handler is not None:
            return handler
        path = self._directory / _log_filename(group)
        handler = logging.FileHandler(path, encoding="utf-8")
        if self.formatter is not None:
            handler.setFormatter(self.formatter)
        self._handlers[group] = handler
        return handler

    def close(self) -> None:
        for handler in self._handlers.values():
            handler.close()
        self._handlers.clear()
        super().close()


def _log_group(name: str) -> str:
    head, _, _ = name.partition(".")
    return head or "root"


def _log_filename(name: str) -> str:
    cleaned = _INVALID_FILENAME.sub("_", name).strip(" .")
    if cleaned in {"", ".", ".."}:
        cleaned = "root"
    return f"{cleaned}.log"


def setup_logging(level: int = logging.DEBUG) -> None:
    """Писать логи в консоль и в logs/{корневое имя логгера}.log."""
    global _console
    handlers: list[logging.Handler] = [_LoggerFileRouter(LOGS_DIR)]
    _console = None
    if sys.stderr is not None or sys.stdout is not None:
        _console = Console(stderr=True)
        console = _console
        install_rich_traceback(
            console=console,
            show_locals=False,
            suppress=_TRACEBACK_SUPPRESS,
        )
        handlers.append(
            RichHandler(
                console=console,
                rich_tracebacks=True,
                tracebacks_show_locals=False,
                tracebacks_suppress=_TRACEBACK_SUPPRESS,
                show_time=True,
                show_level=True,
                show_path=True,
                log_time_format=LOG_DATEFMT,
                markup=False,
            )
        )
        handlers[-1].setFormatter(logging.Formatter(LOG_FORMAT, datefmt=LOG_DATEFMT))

    logging.basicConfig(
        level=level,
        format=LOG_FORMAT,
        datefmt=LOG_DATEFMT,
        handlers=handlers,
        force=True,
    )
