import sqlite3
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from fast_api.__main__ import app
from fast_api.repository import database as database_module
from fast_api.repository.database import get_db

# Память, а не файл: тесты не пишут test_database.sqlite и не зависят от текущей директории.
# StaticPool держит одно соединение. Иначе поток эндпоинта получил бы другую пустую базу.
# autocommit=False нужен Python 3.12+, чтобы SAVEPOINT участвовал во внешней транзакции.
test_engine = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False, "autocommit": False},
    poolclass=StaticPool,
)


@event.listens_for(test_engine, "connect")
def _enable_sqlite_foreign_keys(dbapi_connection: sqlite3.Connection, _: object) -> None:
    # Тот же PRAGMA, что включает рабочий движок в repository/database.py.
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


@pytest.fixture()
def _running_app(monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    # init_db() внутри lifespan смотрит на глобальный engine и иначе создаст таблицы в database.sqlite.
    monkeypatch.setattr(database_module, "engine", test_engine)
    # Контекстный менеджер выполняет startup и shutdown приложения.
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def db_session(_running_app: TestClient) -> Generator[Session, None, None]:
    # Схема уже создана startup-ом. Открываем транзакцию, которую тест в конце откатит.
    connection = test_engine.connect()
    transaction = connection.begin()
    # commit() сервиса закроет только savepoint и не зафиксирует внешнюю транзакцию.
    session = Session(
        bind=connection,
        autoflush=False,
        expire_on_commit=False,
        join_transaction_mode="create_savepoint",
    )
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture()
def client(db_session: Session, _running_app: TestClient) -> Generator[TestClient, None, None]:
    def get_test_db() -> Generator[Session, None, None]:
        # Та же сессия, что у теста. Не закрываем её здесь: транзакцией владеет db_session.
        try:
            yield db_session
        except Exception:
            db_session.rollback()
            raise

    # Подмена живёт только на время теста, чтобы остальные импорты app не ходили в тестовую базу.
    app.dependency_overrides[get_db] = get_test_db
    try:
        yield _running_app
    finally:
        app.dependency_overrides.clear()
