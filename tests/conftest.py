from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from online_cinema.main import create_app


@pytest.fixture
def client() -> Iterator[TestClient]:
    """Provide a test client for the application."""

    with TestClient(create_app()) as test_client:
        yield test_client
