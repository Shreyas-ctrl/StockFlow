"""Shared pytest fixtures.

Integration tests run against a **real PostgreSQL database** (``TEST_DATABASE_URL``).
The schema is built by running the Alembic migrations, which also validates that the
migrations match the models. Each test runs against a clean (truncated) database.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from decimal import Decimal
from pathlib import Path

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session, sessionmaker

import app.models  # noqa: F401  (register metadata)
from alembic import command
from app.core.config import get_settings
from app.core.security import hash_password
from app.db.base import Base
from app.db.session import get_db, make_engine, make_session_factory
from app.main import create_app
from app.models.catalog import Product, Warehouse
from app.models.enums import RoleName
from app.models.user import Role, User, UserRole

BACKEND_DIR = Path(__file__).resolve().parents[1]
_settings = get_settings()
TEST_DATABASE_URL = _settings.test_database_url
API_PASSWORD = "Password123"

_TABLE_NAMES = [table.name for table in Base.metadata.sorted_tables]


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    eng = make_engine(TEST_DATABASE_URL)
    # Rebuild the schema from the migrations for a deterministic starting point.
    with eng.begin() as conn:
        Base.metadata.drop_all(conn)
        conn.execute(text("DROP TABLE IF EXISTS alembic_version"))
    alembic_cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", TEST_DATABASE_URL)
    command.upgrade(alembic_cfg, "head")
    yield eng
    eng.dispose()


@pytest.fixture(autouse=True)
def _clean_tables(engine: Engine) -> Iterator[None]:
    with engine.begin() as conn:
        conn.execute(
            text(f"TRUNCATE TABLE {', '.join(_TABLE_NAMES)} RESTART IDENTITY CASCADE")
        )
    yield


@pytest.fixture
def session_factory(engine: Engine) -> sessionmaker[Session]:
    return make_session_factory(engine)


@pytest.fixture
def session(session_factory: sessionmaker[Session]) -> Iterator[Session]:
    with session_factory() as s:
        yield s


@pytest.fixture
def make_product(session: Session) -> Callable[..., Product]:
    def _make(**overrides: object) -> Product:
        defaults: dict[str, object] = {
            "sku": "SKU-TEST-1",
            "name": "Test Product",
            "unit_price": Decimal("9.99"),
            "unit_of_measure": "UNIT",
            "low_stock_threshold": 5,
        }
        defaults.update(overrides)
        product = Product(**defaults)  # type: ignore[arg-type]
        session.add(product)
        session.flush()
        return product

    return _make


@pytest.fixture
def make_warehouse(session: Session) -> Callable[..., Warehouse]:
    def _make(**overrides: object) -> Warehouse:
        defaults: dict[str, object] = {
            "code": "WH-TEST-1",
            "name": "Test Warehouse",
            "city": "Test City",
            "country": "IN",
        }
        defaults.update(overrides)
        warehouse = Warehouse(**defaults)  # type: ignore[arg-type]
        session.add(warehouse)
        session.flush()
        return warehouse

    return _make


@pytest.fixture
def client(session_factory: sessionmaker[Session]) -> Iterator[TestClient]:
    """A TestClient whose request sessions use the test database.

    The override mirrors the real ``get_db`` unit-of-work: commit on success,
    roll back on error, always close.
    """
    app = create_app()

    def override_get_db() -> Iterator[Session]:
        session = session_factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def make_user(session: Session) -> Callable[..., User]:
    """Create an active user with the given roles (default: ORDER_OPERATOR)."""

    def _make(
        email: str = "user@example.com",
        *,
        password: str = API_PASSWORD,
        roles: tuple[RoleName, ...] = (RoleName.ORDER_OPERATOR,),
        is_active: bool = True,
    ) -> User:
        role_rows: list[Role] = []
        for name in roles:
            role = session.scalar(select(Role).where(Role.name == name.value))
            if role is None:
                role = Role(name=name.value, description=name.value)
                session.add(role)
                session.flush()
            role_rows.append(role)

        user = User(
            email=email.lower(),
            full_name="Test User",
            password_hash=hash_password(password),
            is_active=is_active,
        )
        session.add(user)
        session.flush()
        for role in role_rows:
            session.add(UserRole(user_id=user.id, role_id=role.id))
        session.commit()
        session.refresh(user)
        return user

    return _make


@pytest.fixture
def auth_headers(client: TestClient) -> Callable[..., dict[str, str]]:
    """Log in and return an ``Authorization`` header for the given email."""

    def _headers(email: str = "user@example.com", password: str = API_PASSWORD) -> dict[str, str]:
        response = client.post(
            "/api/v1/auth/login", json={"email": email, "password": password}
        )
        assert response.status_code == 200, response.text
        return {"Authorization": f"Bearer {response.json()['access_token']}"}

    return _headers
