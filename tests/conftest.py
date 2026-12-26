from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from online_cinema.auth.email import EmailService, get_email_service
from online_cinema.core.config import Settings, get_settings
from online_cinema.database import get_db
from online_cinema.main import create_app
from online_cinema.models.base import Base


class FakeEmailService:
    def __init__(self) -> None:
        self.messages: list[tuple[str, str, str]] = []

    def send(self, recipient: str, subject: str, body: str) -> None:
        self.messages.append((recipient, subject, body))


test_engine = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(
    bind=test_engine,
    autoflush=False,
    expire_on_commit=False,
)


@pytest.fixture
def database() -> Iterator[sessionmaker[Session]]:
    Base.metadata.create_all(bind=test_engine)
    yield TestingSessionLocal
    Base.metadata.drop_all(bind=test_engine)


@pytest.fixture
def db_session(
    database: sessionmaker[Session],
) -> Iterator[Session]:
    with database() as session:
        yield session


@pytest.fixture
def email_service() -> FakeEmailService:
    return FakeEmailService()


@pytest.fixture
def test_settings() -> Settings:
    return Settings(
        database_url="sqlite://",
        secret_key="test-secret",
        debug=False,
        frontend_url="http://testserver",
    )


@pytest.fixture
def client(
    database: sessionmaker[Session],
    email_service: EmailService,
    test_settings: Settings,
) -> Iterator[TestClient]:
    """Provide a test client for the application."""

    app = create_app()

    def override_get_db() -> Iterator[Session]:
        with database() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_email_service] = lambda: email_service
    app.dependency_overrides[get_settings] = lambda: test_settings

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()
