import uuid
from datetime import datetime
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from fast_api.enums.operation_type import OperationType
from fast_api.repository.models import Operation, User, Wallet
from tests.factories import bearer, make_user, make_wallet, money


def test_operation_expense_success(db_session: Session, client: TestClient) -> None:
    # Данные готовим через модели: проверка расхода не должна зависеть от ручки создания кошелька.
    user = User(login="tester")
    db_session.add(user)
    # id пользователя нужен до вставки кошелька, на него ссылается внешний ключ.
    db_session.flush()

    wallet = Wallet(name="test_bank", balance=Decimal("1000.00"), user=user)
    db_session.add(wallet)
    # Отпускает savepoint. Строки остаются видимыми до отката внешней транзакции.
    db_session.commit()

    response = client.post(
        "/api/v1/operations/expense",
        json={
            "wallet_name": "test_bank",
            # Строка, а не JSON-число: так сумма не проходит через float.
            "amount": "800.00",
            "description": "Отжали за долги",
        },
        # Сейчас токен — это логин. Так пользователя находит get_current_user.
        headers={"Authorization": f"Bearer {user.login}"},
    )

    # Эндпоинт создаёт операцию и сам объявляет 201.
    assert response.status_code == 201
    body = response.json()
    assert body["type"] == "expense"
    assert body["wallet_name"] == "test_bank"
    assert body["description"] == "Отжали за долги"
    # str() покрывает и строковый Decimal из ответа, и число.
    assert Decimal(str(body["amount"])) == Decimal("800.00")
    assert Decimal(str(body["balance_after"])) == Decimal("200.00")
    # Идентификатор и время должны прийти из сохранённой строки, а не из запроса.
    operation_id = uuid.UUID(body["id"])
    datetime.fromisoformat(body["created_at"])

    # UPDATE баланса выполнен в этой сессии и не обновляет уже загруженный объект кошелька.
    db_session.expire_all()

    stored_wallet = db_session.get(Wallet, wallet.id)
    assert stored_wallet is not None
    # Ответ мог сойтись, а баланс в базе остаться прежним. Проверяем саму строку.
    assert stored_wallet.balance == Decimal("200.00")

    stored_operations = list(db_session.scalars(select(Operation).where(Operation.wallet_id == wallet.id)))
    # Повторный запрос не должен был создать вторую операцию: здесь ровно одна.
    assert len(stored_operations) == 1
    stored = stored_operations[0]
    assert stored.id == operation_id
    assert stored.type == OperationType.EXPENSE
    assert stored.amount == Decimal("800.00")
    assert stored.balance_after == Decimal("200.00")
    assert stored.description == "Отжали за долги"


def test_operation_income_success(db_session: Session, client: TestClient) -> None:
    user = make_user(db_session)
    wallet = make_wallet(db_session, user, "test_bank", Decimal("1000.00"))

    response = client.post(
        "/api/v1/operations/income",
        json={"wallet_name": "test_bank", "amount": "800.00", "description": "Вернули долг"},
        headers=bearer(user),
    )

    assert response.status_code == 201
    body = response.json()
    assert body["type"] == "income"
    assert body["wallet_name"] == "test_bank"
    assert body["description"] == "Вернули долг"
    assert money(body["amount"]) == Decimal("800.00")
    assert money(body["balance_after"]) == Decimal("1800.00")
    operation_id = uuid.UUID(body["id"])
    datetime.fromisoformat(body["created_at"])

    db_session.expire_all()
    stored_wallet = db_session.get(Wallet, wallet.id)
    assert stored_wallet is not None
    assert stored_wallet.balance == Decimal("1800.00")
    stored = db_session.scalars(select(Operation).where(Operation.wallet_id == wallet.id)).one()
    assert stored.id == operation_id
    assert stored.type == OperationType.INCOME
    assert stored.amount == Decimal("800.00")
    assert stored.balance_after == Decimal("1800.00")


def test_operation_expense_can_spend_the_whole_balance(db_session: Session, client: TestClient) -> None:
    user = make_user(db_session)
    wallet = make_wallet(db_session, user, "cash", Decimal("100.00"))

    response = client.post(
        "/api/v1/operations/expense",
        json={"wallet_name": "cash", "amount": "100.00", "description": "Всё"},
        headers=bearer(user),
    )

    assert response.status_code == 201
    assert money(response.json()["balance_after"]) == Decimal("0.00")
    db_session.expire_all()
    stored_wallet = db_session.get(Wallet, wallet.id)
    assert stored_wallet is not None
    assert stored_wallet.balance == Decimal("0.00")


def test_operation_expense_rejects_insufficient_funds(db_session: Session, client: TestClient) -> None:
    user = make_user(db_session)
    wallet = make_wallet(db_session, user, "cash", Decimal("100.00"))

    response = client.post(
        "/api/v1/operations/expense",
        json={"wallet_name": "cash", "amount": "100.01", "description": "Не хватает"},
        headers=bearer(user),
    )

    assert response.status_code == 400
    assert response.json() == {"detail": "Insufficient funds on wallet 'cash'"}
    db_session.expire_all()
    stored_wallet = db_session.get(Wallet, wallet.id)
    assert stored_wallet is not None
    # Отказ не должен списать деньги и оставить операцию.
    assert stored_wallet.balance == Decimal("100.00")
    assert db_session.query(Operation).count() == 0


def test_operation_income_rejects_unknown_wallet(db_session: Session, client: TestClient) -> None:
    user = make_user(db_session)

    response = client.post(
        "/api/v1/operations/income",
        json={"wallet_name": "missing", "amount": "1.00", "description": "Никуда"},
        headers=bearer(user),
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Wallet 'missing' not found"}
    assert db_session.query(Operation).count() == 0


def test_operation_expense_hides_another_users_wallet(db_session: Session, client: TestClient) -> None:
    owner = make_user(db_session, "owner")
    stranger = make_user(db_session, "stranger")
    wallet = make_wallet(db_session, owner, "cash", Decimal("100.00"))

    response = client.post(
        "/api/v1/operations/expense",
        json={"wallet_name": "cash", "amount": "10.00", "description": "Чужое"},
        headers=bearer(stranger),
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Wallet 'cash' not found"}
    db_session.expire_all()
    stored_wallet = db_session.get(Wallet, wallet.id)
    assert stored_wallet is not None
    assert stored_wallet.balance == Decimal("100.00")
    assert db_session.query(Operation).count() == 0


def test_list_operations_returns_only_own_operations(db_session: Session, client: TestClient) -> None:
    user = make_user(db_session)
    other = make_user(db_session, "other")
    make_wallet(db_session, user, "cash", Decimal("50.00"))
    make_wallet(db_session, user, "bank", Decimal("50.00"))
    make_wallet(db_session, other, "foreign", Decimal("50.00"))
    own_income = client.post(
        "/api/v1/operations/income",
        json={"wallet_name": "cash", "amount": "10.00", "description": "Свои"},
        headers=bearer(user),
    )
    own_expense = client.post(
        "/api/v1/operations/expense",
        json={"wallet_name": "bank", "amount": "5.00", "description": "Тоже свои"},
        headers=bearer(user),
    )
    client.post(
        "/api/v1/operations/income",
        json={"wallet_name": "foreign", "amount": "7.00", "description": "Чужие"},
        headers=bearer(other),
    )

    response = client.get("/api/v1/operations", headers=bearer(user))

    assert response.status_code == 200
    body = response.json()
    assert [item["id"] for item in body] == [own_income.json()["id"], own_expense.json()["id"]]
    assert [item["wallet_name"] for item in body] == ["cash", "bank"]
    assert [item["type"] for item in body] == ["income", "expense"]


def test_list_operations_filters_by_wallet_name(db_session: Session, client: TestClient) -> None:
    user = make_user(db_session)
    make_wallet(db_session, user, "cash", Decimal("20.00"))
    make_wallet(db_session, user, "bank", Decimal("20.00"))
    income = client.post(
        "/api/v1/operations/income",
        json={"wallet_name": "cash", "amount": "1.00", "description": "Наличные"},
        headers=bearer(user),
    )
    client.post(
        "/api/v1/operations/income",
        json={"wallet_name": "bank", "amount": "2.00", "description": "Банк"},
        headers=bearer(user),
    )

    response = client.get("/api/v1/operations", params={"wallet_name": "  cash  "}, headers=bearer(user))

    assert response.status_code == 200
    body = response.json()
    assert [item["id"] for item in body] == [income.json()["id"]]
    assert body[0]["wallet_name"] == "cash"


def test_list_operations_rejects_unknown_wallet(db_session: Session, client: TestClient) -> None:
    user = make_user(db_session)

    response = client.get("/api/v1/operations", params={"wallet_name": "missing"}, headers=bearer(user))

    assert response.status_code == 404
    assert response.json() == {"detail": "Wallet 'missing' not found"}


def test_list_operations_is_empty_when_wallet_has_no_operations(db_session: Session, client: TestClient) -> None:
    user = make_user(db_session)
    make_wallet(db_session, user, "cash")

    response = client.get("/api/v1/operations", params={"wallet_name": "cash"}, headers=bearer(user))

    assert response.status_code == 200
    assert response.json() == []


def test_operation_rejects_negative_amount(db_session: Session, client: TestClient) -> None:
    user = make_user(db_session)
    make_wallet(db_session, user, "cash", Decimal("10.00"))

    response = client.post(
        "/api/v1/operations/income",
        json={"wallet_name": "cash", "amount": "-1.00", "description": "Минус"},
        headers=bearer(user),
    )

    assert response.status_code == 422
    assert db_session.query(Operation).count() == 0


def test_operation_transfer_moves_money_between_wallets(db_session: Session, client: TestClient) -> None:
    user = make_user(db_session)
    source = make_wallet(db_session, user, "cash", Decimal("1000.00"))
    destination = make_wallet(db_session, user, "bank", Decimal("200.00"))

    response = client.post(
        "/api/v1/operations/transfer",
        json={
            "from_wallet_name": "cash",
            "to_wallet_name": "bank",
            "amount": "800.00",
            "description": "На карту",
        },
        headers=bearer(user),
    )

    assert response.status_code == 201
    body = response.json()
    outgoing = body["from_operation"]
    incoming = body["to_operation"]
    assert outgoing["type"] == "transfer"
    assert incoming["type"] == "transfer"
    assert outgoing["wallet_name"] == "cash"
    assert incoming["wallet_name"] == "bank"
    assert outgoing["from_wallet_name"] == "cash"
    assert outgoing["to_wallet_name"] == "bank"
    assert incoming["from_wallet_name"] == "cash"
    assert incoming["to_wallet_name"] == "bank"
    assert outgoing["description"] == "На карту"
    assert money(outgoing["amount"]) == Decimal("800.00")
    assert money(outgoing["balance_after"]) == Decimal("200.00")
    assert money(incoming["balance_after"]) == Decimal("1000.00")
    datetime.fromisoformat(outgoing["created_at"])
    datetime.fromisoformat(incoming["created_at"])

    db_session.expire_all()
    stored_source = db_session.get(Wallet, source.id)
    stored_destination = db_session.get(Wallet, destination.id)
    assert stored_source is not None
    assert stored_destination is not None
    assert stored_source.balance == Decimal("200.00")
    assert stored_destination.balance == Decimal("1000.00")

    stored = list(db_session.scalars(select(Operation)))
    assert len(stored) == 2
    by_wallet = {operation.wallet_id: operation for operation in stored}
    assert set(by_wallet) == {source.id, destination.id}
    assert by_wallet[source.id].id == uuid.UUID(outgoing["id"])
    assert by_wallet[destination.id].id == uuid.UUID(incoming["id"])
    assert by_wallet[source.id].type == OperationType.TRANSFER
    assert by_wallet[source.id].transfer_from_name == "cash"
    assert by_wallet[source.id].transfer_to_name == "bank"
    assert by_wallet[destination.id].balance_after == Decimal("1000.00")

    listed = client.get("/api/v1/operations", params={"wallet_name": "bank"}, headers=bearer(user))
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()] == [incoming["id"]]
    assert listed.json()[0]["type"] == "transfer"


def test_operation_transfer_can_move_the_whole_balance(db_session: Session, client: TestClient) -> None:
    user = make_user(db_session)
    source = make_wallet(db_session, user, "cash", Decimal("100.00"))
    destination = make_wallet(db_session, user, "bank", Decimal("0.00"))

    response = client.post(
        "/api/v1/operations/transfer",
        json={"from_wallet_name": "cash", "to_wallet_name": "bank", "amount": "100.00", "description": "Всё"},
        headers=bearer(user),
    )

    assert response.status_code == 201
    assert money(response.json()["from_operation"]["balance_after"]) == Decimal("0.00")
    assert money(response.json()["to_operation"]["balance_after"]) == Decimal("100.00")
    db_session.expire_all()
    stored_source = db_session.get(Wallet, source.id)
    stored_destination = db_session.get(Wallet, destination.id)
    assert stored_source is not None
    assert stored_destination is not None
    assert stored_source.balance == Decimal("0.00")
    assert stored_destination.balance == Decimal("100.00")


def test_operation_transfer_rejects_insufficient_funds(db_session: Session, client: TestClient) -> None:
    user = make_user(db_session)
    source = make_wallet(db_session, user, "cash", Decimal("100.00"))
    destination = make_wallet(db_session, user, "bank", Decimal("40.00"))

    response = client.post(
        "/api/v1/operations/transfer",
        json={"from_wallet_name": "cash", "to_wallet_name": "bank", "amount": "100.01", "description": "Не хватает"},
        headers=bearer(user),
    )

    assert response.status_code == 400
    assert response.json() == {"detail": "Insufficient funds on wallet 'cash'"}
    db_session.expire_all()
    stored_source = db_session.get(Wallet, source.id)
    stored_destination = db_session.get(Wallet, destination.id)
    assert stored_source is not None
    assert stored_destination is not None
    # Отказ не должен списать деньги с источника и зачислить их получателю.
    assert stored_source.balance == Decimal("100.00")
    assert stored_destination.balance == Decimal("40.00")
    assert db_session.query(Operation).count() == 0


def test_operation_transfer_rejects_unknown_wallet(db_session: Session, client: TestClient) -> None:
    user = make_user(db_session)
    source = make_wallet(db_session, user, "cash", Decimal("50.00"))

    missing_source = client.post(
        "/api/v1/operations/transfer",
        json={"from_wallet_name": "missing", "to_wallet_name": "cash", "amount": "1.00", "description": "Никуда"},
        headers=bearer(user),
    )
    missing_destination = client.post(
        "/api/v1/operations/transfer",
        json={"from_wallet_name": "cash", "to_wallet_name": "missing", "amount": "1.00", "description": "Никуда"},
        headers=bearer(user),
    )

    assert missing_source.status_code == 404
    assert missing_source.json() == {"detail": "Wallet 'missing' not found"}
    assert missing_destination.status_code == 404
    assert missing_destination.json() == {"detail": "Wallet 'missing' not found"}
    db_session.expire_all()
    stored_source = db_session.get(Wallet, source.id)
    assert stored_source is not None
    assert stored_source.balance == Decimal("50.00")
    assert db_session.query(Operation).count() == 0


def test_operation_transfer_rejects_same_wallet(db_session: Session, client: TestClient) -> None:
    user = make_user(db_session)
    wallet = make_wallet(db_session, user, "cash", Decimal("50.00"))

    response = client.post(
        "/api/v1/operations/transfer",
        json={"from_wallet_name": "cash", "to_wallet_name": "cash", "amount": "10.00", "description": "Себе"},
        headers=bearer(user),
    )

    assert response.status_code == 400
    assert response.json() == {"detail": "Can not transfer to the same wallet"}
    db_session.expire_all()
    stored_wallet = db_session.get(Wallet, wallet.id)
    assert stored_wallet is not None
    assert stored_wallet.balance == Decimal("50.00")
    assert db_session.query(Operation).count() == 0


def test_operation_transfer_hides_another_users_wallet(db_session: Session, client: TestClient) -> None:
    owner = make_user(db_session, "owner")
    stranger = make_user(db_session, "stranger")
    owners_wallet = make_wallet(db_session, owner, "cash", Decimal("100.00"))
    strangers_wallet = make_wallet(db_session, stranger, "bank", Decimal("80.00"))

    response = client.post(
        "/api/v1/operations/transfer",
        json={"from_wallet_name": "bank", "to_wallet_name": "cash", "amount": "10.00", "description": "Чужое"},
        headers=bearer(stranger),
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Wallet 'cash' not found"}
    db_session.expire_all()
    stored_owner = db_session.get(Wallet, owners_wallet.id)
    stored_stranger = db_session.get(Wallet, strangers_wallet.id)
    assert stored_owner is not None
    assert stored_stranger is not None
    assert stored_owner.balance == Decimal("100.00")
    assert stored_stranger.balance == Decimal("80.00")
    assert db_session.query(Operation).count() == 0


def test_operation_rejects_blank_wallet_name(db_session: Session, client: TestClient) -> None:
    user = make_user(db_session)

    response = client.post(
        "/api/v1/operations/expense",
        json={"wallet_name": "   ", "amount": "1.00", "description": "Пусто"},
        headers=bearer(user),
    )

    assert response.status_code == 422
