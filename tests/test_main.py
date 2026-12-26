from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from online_cinema.main import run


def test_health_endpoint(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_openapi_documentation(client: TestClient) -> None:
    response = client.get(
        "/openapi.json",
        auth=("admin", "change-me"),
    )

    assert response.status_code == 200
    assert response.json()["info"]["title"] == "Online Cinema"


def test_api_documentation_requires_credentials(client: TestClient) -> None:
    response = client.get("/docs")

    assert response.status_code == 401


def test_api_documentation_accepts_credentials(client: TestClient) -> None:
    response = client.get("/docs", auth=("admin", "change-me"))

    assert response.status_code == 200


def test_every_openapi_operation_has_description(
    client: TestClient,
) -> None:
    response = client.get(
        "/openapi.json",
        auth=("admin", "change-me"),
    )
    schema = response.json()

    operations = [
        operation
        for path in schema["paths"].values()
        for method, operation in path.items()
        if method in {"get", "post", "patch", "delete"}
    ]
    assert operations
    assert all(operation.get("description") for operation in operations)


def test_run(monkeypatch: pytest.MonkeyPatch) -> None:
    uvicorn_run = Mock()
    monkeypatch.setattr("online_cinema.main.uvicorn.run", uvicorn_run)

    run()

    uvicorn_run.assert_called_once_with(
        "online_cinema.main:app",
        host="127.0.0.1",
        port=8000,
        reload=True,
    )
