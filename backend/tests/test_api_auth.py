"""API authentication, health, and error-envelope tests."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.models.enums import RoleName


def test_login_returns_token_and_user(client: TestClient, make_user) -> None:
    make_user("admin@example.com", roles=(RoleName.ADMINISTRATOR,))

    response = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@example.com", "password": "Password123"},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] > 0
    assert body["user"]["email"] == "admin@example.com"
    assert body["user"]["roles"] == ["ADMINISTRATOR"]


def test_login_rejects_wrong_password(client: TestClient, make_user) -> None:
    make_user("user@example.com")

    response = client.post(
        "/api/v1/auth/login",
        json={"email": "user@example.com", "password": "wrong-password"},
    )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthenticated"


def test_login_rejects_unknown_email(client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/login", json={"email": "nobody@example.com", "password": "Password123"}
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthenticated"


def test_login_rejects_inactive_user(client: TestClient, make_user) -> None:
    make_user("inactive@example.com", is_active=False)
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "inactive@example.com", "password": "Password123"},
    )
    assert response.status_code == 401


def test_login_validation_error_envelope(client: TestClient) -> None:
    response = client.post("/api/v1/auth/login", json={"email": "not-an-email", "password": "x"})
    assert response.status_code == 422
    body = response.json()["error"]
    assert body["code"] == "validation_error"
    assert any("email" in detail["field"] for detail in body["details"])


def test_me_requires_token(client: TestClient) -> None:
    response = client.get("/api/v1/auth/me")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthenticated"


def test_me_returns_current_user(client: TestClient, make_user, auth_headers) -> None:
    make_user("me@example.com", roles=(RoleName.ORDER_OPERATOR,))
    headers = auth_headers("me@example.com")

    response = client.get("/api/v1/auth/me", headers=headers)

    assert response.status_code == 200
    assert response.json()["email"] == "me@example.com"


def test_me_rejects_garbage_token(client: TestClient) -> None:
    response = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer not-a-token"})
    assert response.status_code == 401


def test_health_endpoints(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "ok"}

    ready = client.get("/health/ready")
    assert ready.status_code == 200
    assert ready.json()["database"] == "up"


def test_responses_carry_request_id(client: TestClient) -> None:
    response = client.get("/health")
    assert response.headers.get("X-Request-ID")
