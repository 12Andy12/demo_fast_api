"""Доход, расход, перевод и список операций.

Суммы в JSON передаём строкой: число прошло бы через float и могло потерять копейки.
Данные для проверки готовим моделями, а не ручкой создания кошелька.
"""

import uuid
from datetime import datetime
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import select

from fast_api.enums.operation_type import OperationType
from fast_api.repository.models import Operation, Wallet
from tests.factories import auth_headers, count_rows, get_row, make_user, make_wallet, money, scalars


def test_operation_expense_success(client: TestClient) -> None:
    user = make_user(client)
    wallet = make_wallet(client, user, "test_bank", Decimal("1000.00"))

    response = client.post(
        "/api/v1/operations/expense",
        json={
            "wallet_name": "test_bank",
            "amount": "800.00",
            "description": "Отжали за долги",
        },
        headers=auth_headers(user),
    )

    # Эндпоинт создаёт операцию и сам объявляет 201.
    assert response.status_code == 201
    body = response.json()
    assert body["type"] == "expense"
    assert body["wallet_name"] == "test_bank"
    assert body["description"] == "Отжали за долги"
    assert money(body["amount"]) == Decimal("800.00")
    assert money(body["balance_after"]) == Decimal("200.00")
    # Идентификатор и время должны прийти из сохранённой строки, а не из запроса.
    operation_id = uuid.UUID(body["id"])
    datetime.fromisoformat(body["created_at"])

    # Читаем новой сессией: так видно то, что commit запроса записал в базу.
    stored_wallet = get_row(client, Wallet, wallet.id)
    assert isinstance(stored_wallet, Wallet)
    assert stored_wallet.balance == Decimal("200.00")

    stored_operations = scalars(client, select(Operation).where(Operation.wallet_id == wallet.id))
    # Повторный запрос не должен был создать вторую операцию: здесь ровно одна.
    assert len(stored_operations) == 1
    stored = stored_operations[0]
    assert isinstance(stored, Operation)
    assert stored.id == operation_id
    assert stored.type == OperationType.EXPENSE
    assert stored.amount == Decimal("800.00")
    assert stored.balance_after == Decimal("200.00")
    assert stored.description == "Отжали за долги"


def test_operation_income_success(client: TestClient) -> None:
    user = make_user(client)
    wallet = make_wallet(client, user, "test_bank", Decimal("1000.00"))

    response = client.post(
        "/api/v1/operations/income",
        json={"wallet_name": "test_bank", "amount": "800.00", "description": "Вернули долг"},
        headers=auth_headers(user),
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

    stored_wallet = get_row(client, Wallet, wallet.id)
    assert isinstance(stored_wallet, Wallet)
    assert stored_wallet.balance == Decimal("1800.00")
    stored_rows = scalars(client, select(Operation).where(Operation.wallet_id == wallet.id))
    assert len(stored_rows) == 1
    stored = stored_rows[0]
    assert isinstance(stored, Operation)
    assert stored.id == operation_id
    assert stored.type == OperationType.INCOME
    assert stored.amount == Decimal("800.00")
    assert stored.balance_after == Decimal("1800.00")


def test_operation_income_accepts_zero_amount(client: TestClient) -> None:
    # Ноль проходит границу ge=0: операция пишется, баланс не меняется.
    user = make_user(client)
    wallet = make_wallet(client, user, "cash", Decimal("10.00"))

    response = client.post(
        "/api/v1/operations/income",
        json={"wallet_name": "cash", "amount": "0.00", "description": "Пусто"},
        headers=auth_headers(user),
    )

    assert response.status_code == 201
    assert money(response.json()["balance_after"]) == Decimal("10.00")
    stored_wallet = get_row(client, Wallet, wallet.id)
    assert isinstance(stored_wallet, Wallet)
    assert stored_wallet.balance == Decimal("10.00")
    assert count_rows(client, Operation) == 1


def test_operation_expense_can_spend_the_whole_balance(client: TestClient) -> None:
    user = make_user(client)
    wallet = make_wallet(client, user, "cash", Decimal("100.00"))

    response = client.post(
        "/api/v1/operations/expense",
        json={"wallet_name": "cash", "amount": "100.00", "description": "Всё"},
        headers=auth_headers(user),
    )

    assert response.status_code == 201
    assert money(response.json()["balance_after"]) == Decimal("0.00")
    stored_wallet = get_row(client, Wallet, wallet.id)
    assert isinstance(stored_wallet, Wallet)
    assert stored_wallet.balance == Decimal("0.00")


def test_operation_expense_rejects_insufficient_funds(client: TestClient) -> None:
    user = make_user(client)
    wallet = make_wallet(client, user, "cash", Decimal("100.00"))

    response = client.post(
        "/api/v1/operations/expense",
        json={"wallet_name": "cash", "amount": "100.01", "description": "Не хватает"},
        headers=auth_headers(user),
    )

    assert response.status_code == 400
    assert response.json() == {"detail": "Insufficient funds on wallet 'cash'"}
    stored_wallet = get_row(client, Wallet, wallet.id)
    assert isinstance(stored_wallet, Wallet)
    # Отказ не должен списать деньги и оставить операцию.
    assert stored_wallet.balance == Decimal("100.00")
    assert count_rows(client, Operation) == 0


def test_operation_income_rejects_unknown_wallet(client: TestClient) -> None:
    user = make_user(client)

    response = client.post(
        "/api/v1/operations/income",
        json={"wallet_name": "missing", "amount": "1.00", "description": "Никуда"},
        headers=auth_headers(user),
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Wallet 'missing' not found"}
    assert count_rows(client, Operation) == 0


def test_operation_expense_rejects_unknown_wallet(client: TestClient) -> None:
    # Расход идёт той же развилкой, что и доход: нет строки — 404, а не «не хватает денег».
    user = make_user(client)

    response = client.post(
        "/api/v1/operations/expense",
        json={"wallet_name": "missing", "amount": "1.00", "description": "Никуда"},
        headers=auth_headers(user),
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Wallet 'missing' not found"}
    assert count_rows(client, Operation) == 0


def test_operation_expense_hides_another_users_wallet(client: TestClient) -> None:
    owner = make_user(client, "owner")
    stranger = make_user(client, "stranger")
    wallet = make_wallet(client, owner, "cash", Decimal("100.00"))

    response = client.post(
        "/api/v1/operations/expense",
        json={"wallet_name": "cash", "amount": "10.00", "description": "Чужое"},
        headers=auth_headers(stranger),
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Wallet 'cash' not found"}
    stored_wallet = get_row(client, Wallet, wallet.id)
    assert isinstance(stored_wallet, Wallet)
    assert stored_wallet.balance == Decimal("100.00")
    assert count_rows(client, Operation) == 0


def test_list_operations_returns_only_own_operations(client: TestClient) -> None:
    user = make_user(client)
    other = make_user(client, "other")
    make_wallet(client, user, "cash", Decimal("50.00"))
    make_wallet(client, user, "bank", Decimal("50.00"))
    make_wallet(client, other, "foreign", Decimal("50.00"))
    own_income = client.post(
        "/api/v1/operations/income",
        json={"wallet_name": "cash", "amount": "10.00", "description": "Свои"},
        headers=auth_headers(user),
    )
    own_expense = client.post(
        "/api/v1/operations/expense",
        json={"wallet_name": "bank", "amount": "5.00", "description": "Тоже свои"},
        headers=auth_headers(user),
    )
    client.post(
        "/api/v1/operations/income",
        json={"wallet_name": "foreign", "amount": "7.00", "description": "Чужие"},
        headers=auth_headers(other),
    )

    response = client.get("/api/v1/operations", headers=auth_headers(user))

    assert response.status_code == 200
    body = response.json()
    assert [item["id"] for item in body] == [own_income.json()["id"], own_expense.json()["id"]]
    assert [item["wallet_name"] for item in body] == ["cash", "bank"]
    assert [item["type"] for item in body] == ["income", "expense"]


def test_list_operations_filters_by_wallet_name(client: TestClient) -> None:
    user = make_user(client)
    make_wallet(client, user, "cash", Decimal("20.00"))
    make_wallet(client, user, "bank", Decimal("20.00"))
    income = client.post(
        "/api/v1/operations/income",
        json={"wallet_name": "cash", "amount": "1.00", "description": "Наличные"},
        headers=auth_headers(user),
    )
    client.post(
        "/api/v1/operations/income",
        json={"wallet_name": "bank", "amount": "2.00", "description": "Банк"},
        headers=auth_headers(user),
    )

    response = client.get("/api/v1/operations", params={"wallet_name": "  cash  "}, headers=auth_headers(user))

    assert response.status_code == 200
    body = response.json()
    assert [item["id"] for item in body] == [income.json()["id"]]
    assert body[0]["wallet_name"] == "cash"


def test_list_operations_rejects_unknown_wallet(client: TestClient) -> None:
    user = make_user(client)

    response = client.get("/api/v1/operations", params={"wallet_name": "missing"}, headers=auth_headers(user))

    assert response.status_code == 404
    assert response.json() == {"detail": "Wallet 'missing' not found"}


def test_list_operations_rejects_blank_wallet_name(client: TestClient) -> None:
    # Пробелы обрезаются. Пустое имя — та же ошибка, что у карточки кошелька.
    user = make_user(client)

    response = client.get("/api/v1/operations", params={"wallet_name": "   "}, headers=auth_headers(user))

    assert response.status_code == 400
    assert response.json() == {"detail": "Wallet name can not be empty"}


def test_list_operations_is_empty_when_wallet_has_no_operations(client: TestClient) -> None:
    user = make_user(client)
    make_wallet(client, user, "cash")

    response = client.get("/api/v1/operations", params={"wallet_name": "cash"}, headers=auth_headers(user))

    assert response.status_code == 200
    assert response.json() == []


def test_operation_rejects_negative_amount(client: TestClient) -> None:
    user = make_user(client)
    make_wallet(client, user, "cash", Decimal("10.00"))

    response = client.post(
        "/api/v1/operations/income",
        json={"wallet_name": "cash", "amount": "-1.00", "description": "Минус"},
        headers=auth_headers(user),
    )

    assert response.status_code == 422
    assert count_rows(client, Operation) == 0


def test_operation_rejects_too_many_decimal_places(client: TestClient) -> None:
    user = make_user(client)
    make_wallet(client, user, "cash", Decimal("10.00"))

    response = client.post(
        "/api/v1/operations/income",
        json={"wallet_name": "cash", "amount": "1.001", "description": "Лишняя цифра"},
        headers=auth_headers(user),
    )

    assert response.status_code == 422
    assert count_rows(client, Operation) == 0


def test_operation_rejects_too_long_description(client: TestClient) -> None:
    user = make_user(client)
    make_wallet(client, user, "cash", Decimal("10.00"))

    response = client.post(
        "/api/v1/operations/income",
        json={"wallet_name": "cash", "amount": "1.00", "description": "x" * 1001},
        headers=auth_headers(user),
    )

    assert response.status_code == 422
    assert count_rows(client, Operation) == 0


def test_operation_transfer_moves_money_between_wallets(client: TestClient) -> None:
    user = make_user(client)
    source = make_wallet(client, user, "cash", Decimal("1000.00"))
    destination = make_wallet(client, user, "bank", Decimal("200.00"))

    response = client.post(
        "/api/v1/operations/transfer",
        json={
            "from_wallet_name": "cash",
            "to_wallet_name": "bank",
            "amount": "800.00",
            "description": "На карту",
        },
        headers=auth_headers(user),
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

    stored_source = get_row(client, Wallet, source.id)
    stored_destination = get_row(client, Wallet, destination.id)
    assert isinstance(stored_source, Wallet)
    assert isinstance(stored_destination, Wallet)
    assert stored_source.balance == Decimal("200.00")
    assert stored_destination.balance == Decimal("1000.00")

    stored = [row for row in scalars(client, select(Operation)) if isinstance(row, Operation)]
    assert len(stored) == 2
    by_wallet = {operation.wallet_id: operation for operation in stored}
    assert set(by_wallet) == {source.id, destination.id}
    assert by_wallet[source.id].id == uuid.UUID(outgoing["id"])
    assert by_wallet[destination.id].id == uuid.UUID(incoming["id"])
    assert by_wallet[source.id].type == OperationType.TRANSFER
    assert by_wallet[source.id].transfer_from_name == "cash"
    assert by_wallet[source.id].transfer_to_name == "bank"
    assert by_wallet[destination.id].balance_after == Decimal("1000.00")

    listed = client.get("/api/v1/operations", params={"wallet_name": "bank"}, headers=auth_headers(user))
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()] == [incoming["id"]]
    assert listed.json()[0]["type"] == "transfer"


def test_operation_transfer_strips_wallet_names(client: TestClient) -> None:
    # Пробелы обрезает схема запроса, до сервиса доходят уже чистые имена.
    user = make_user(client)
    make_wallet(client, user, "cash", Decimal("10.00"))
    make_wallet(client, user, "bank", Decimal("1.00"))

    response = client.post(
        "/api/v1/operations/transfer",
        json={
            "from_wallet_name": "  cash  ",
            "to_wallet_name": "  bank  ",
            "amount": "4.00",
            "description": "На карту",
        },
        headers=auth_headers(user),
    )

    assert response.status_code == 201
    assert response.json()["from_operation"]["wallet_name"] == "cash"
    assert response.json()["to_operation"]["wallet_name"] == "bank"


def test_operation_transfer_can_move_the_whole_balance(client: TestClient) -> None:
    user = make_user(client)
    source = make_wallet(client, user, "cash", Decimal("100.00"))
    destination = make_wallet(client, user, "bank", Decimal("0.00"))

    response = client.post(
        "/api/v1/operations/transfer",
        json={"from_wallet_name": "cash", "to_wallet_name": "bank", "amount": "100.00", "description": "Всё"},
        headers=auth_headers(user),
    )

    assert response.status_code == 201
    assert money(response.json()["from_operation"]["balance_after"]) == Decimal("0.00")
    assert money(response.json()["to_operation"]["balance_after"]) == Decimal("100.00")
    stored_source = get_row(client, Wallet, source.id)
    stored_destination = get_row(client, Wallet, destination.id)
    assert isinstance(stored_source, Wallet)
    assert isinstance(stored_destination, Wallet)
    assert stored_source.balance == Decimal("0.00")
    assert stored_destination.balance == Decimal("100.00")


def test_operation_transfer_rejects_insufficient_funds(client: TestClient) -> None:
    user = make_user(client)
    source = make_wallet(client, user, "cash", Decimal("100.00"))
    destination = make_wallet(client, user, "bank", Decimal("40.00"))

    response = client.post(
        "/api/v1/operations/transfer",
        json={"from_wallet_name": "cash", "to_wallet_name": "bank", "amount": "100.01", "description": "Не хватает"},
        headers=auth_headers(user),
    )

    assert response.status_code == 400
    assert response.json() == {"detail": "Insufficient funds on wallet 'cash'"}
    stored_source = get_row(client, Wallet, source.id)
    stored_destination = get_row(client, Wallet, destination.id)
    assert isinstance(stored_source, Wallet)
    assert isinstance(stored_destination, Wallet)
    # Отказ не должен списать деньги с источника и зачислить их получателю.
    assert stored_source.balance == Decimal("100.00")
    assert stored_destination.balance == Decimal("40.00")
    assert count_rows(client, Operation) == 0


def test_operation_transfer_rejects_unknown_wallet(client: TestClient) -> None:
    user = make_user(client)
    source = make_wallet(client, user, "cash", Decimal("50.00"))

    missing_source = client.post(
        "/api/v1/operations/transfer",
        json={"from_wallet_name": "missing", "to_wallet_name": "cash", "amount": "1.00", "description": "Никуда"},
        headers=auth_headers(user),
    )
    missing_destination = client.post(
        "/api/v1/operations/transfer",
        json={"from_wallet_name": "cash", "to_wallet_name": "missing", "amount": "1.00", "description": "Никуда"},
        headers=auth_headers(user),
    )

    assert missing_source.status_code == 404
    assert missing_source.json() == {"detail": "Wallet 'missing' not found"}
    assert missing_destination.status_code == 404
    assert missing_destination.json() == {"detail": "Wallet 'missing' not found"}
    stored_source = get_row(client, Wallet, source.id)
    assert isinstance(stored_source, Wallet)
    assert stored_source.balance == Decimal("50.00")
    assert count_rows(client, Operation) == 0


def test_operation_transfer_rejects_same_wallet(client: TestClient) -> None:
    user = make_user(client)
    wallet = make_wallet(client, user, "cash", Decimal("50.00"))

    response = client.post(
        "/api/v1/operations/transfer",
        json={"from_wallet_name": "cash", "to_wallet_name": "cash", "amount": "10.00", "description": "Себе"},
        headers=auth_headers(user),
    )

    assert response.status_code == 400
    assert response.json() == {"detail": "Can not transfer to the same wallet"}
    stored_wallet = get_row(client, Wallet, wallet.id)
    assert isinstance(stored_wallet, Wallet)
    assert stored_wallet.balance == Decimal("50.00")
    assert count_rows(client, Operation) == 0


def test_operation_transfer_hides_another_users_wallet(client: TestClient) -> None:
    owner = make_user(client, "owner")
    stranger = make_user(client, "stranger")
    owners_wallet = make_wallet(client, owner, "cash", Decimal("100.00"))
    strangers_wallet = make_wallet(client, stranger, "bank", Decimal("80.00"))

    response = client.post(
        "/api/v1/operations/transfer",
        json={"from_wallet_name": "bank", "to_wallet_name": "cash", "amount": "10.00", "description": "Чужое"},
        headers=auth_headers(stranger),
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Wallet 'cash' not found"}
    stored_owner = get_row(client, Wallet, owners_wallet.id)
    stored_stranger = get_row(client, Wallet, strangers_wallet.id)
    assert isinstance(stored_owner, Wallet)
    assert isinstance(stored_stranger, Wallet)
    assert stored_owner.balance == Decimal("100.00")
    assert stored_stranger.balance == Decimal("80.00")
    assert count_rows(client, Operation) == 0


def test_operation_rejects_blank_wallet_name(client: TestClient) -> None:
    user = make_user(client)

    response = client.post(
        "/api/v1/operations/expense",
        json={"wallet_name": "   ", "amount": "1.00", "description": "Пусто"},
        headers=auth_headers(user),
    )

    assert response.status_code == 422
