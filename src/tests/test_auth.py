import pytest
from fastapi.testclient import TestClient

# Ручки, которым нужен текущий пользователь. Тело валидное, чтобы ответ был именно про авторизацию.
PROTECTED_REQUESTS = [
    ("GET", "/api/v1/user/users/me", None),
    ("GET", "/api/v1/wallets", None),
    ("GET", "/api/v1/wallets/cash", None),
    ("POST", "/api/v1/wallets", {"name": "cash"}),
    ("GET", "/api/v1/operations", None),
    ("POST", "/api/v1/operations/income", {"wallet_name": "cash", "amount": "1.00", "description": "pay"}),
    ("POST", "/api/v1/operations/expense", {"wallet_name": "cash", "amount": "1.00", "description": "pay"}),
    (
        "POST",
        "/api/v1/operations/transfer",
        {
            "from_wallet_name": "cash",
            "to_wallet_name": "bank",
            "amount": "1.00",
            "description": "pay",
        },
    ),
]


@pytest.mark.parametrize(("method", "url", "body"), PROTECTED_REQUESTS)
def test_protected_endpoints_reject_missing_token(
    client: TestClient, method: str, url: str, body: dict[str, str] | None
) -> None:
    response = client.request(method, url, json=body)

    assert response.status_code == 401
    assert response.json()["detail"] == "Not authenticated"


@pytest.mark.parametrize(("method", "url", "body"), PROTECTED_REQUESTS)
def test_protected_endpoints_reject_unknown_user(
    client: TestClient, method: str, url: str, body: dict[str, str] | None
) -> None:
    response = client.request(method, url, json=body, headers={"Authorization": "Bearer nobody"})

    assert response.status_code == 401
    assert response.json() == {"detail": "Unauthorized"}
