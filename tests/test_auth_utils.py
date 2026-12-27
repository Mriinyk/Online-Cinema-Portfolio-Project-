import json
from unittest.mock import MagicMock, Mock

import pytest
from fastapi import Request

from online_cinema.auth.email import (
    CeleryEmailService,
    EmailService,
    SMTPEmailService,
)
from online_cinema.auth.passwords import hash_password, verify_password
from online_cinema.auth.router import auth_error_handler
from online_cinema.auth.schemas import RegisterRequest
from online_cinema.auth.service import AuthError, AuthService
from online_cinema.core.config import Settings
from online_cinema.tasks.email import send_email


def test_password_hashing() -> None:
    hashed = hash_password("StrongPass1!")

    assert hashed != "StrongPass1!"
    assert verify_password("StrongPass1!", hashed)
    assert not verify_password("WrongPass1!", hashed)


def test_smtp_email_service(monkeypatch: pytest.MonkeyPatch) -> None:
    smtp = MagicMock()
    smtp.__enter__.return_value = smtp
    smtp_constructor = Mock(return_value=smtp)
    monkeypatch.setattr("online_cinema.auth.email.SMTP", smtp_constructor)
    settings = Settings(
        smtp_host="smtp.example.com",
        smtp_port=587,
        smtp_username="user",
        smtp_password="password",
        smtp_from="noreply@example.com",
    )

    SMTPEmailService(settings).send(
        "recipient@example.com",
        "Subject",
        "Body",
    )

    smtp_constructor.assert_called_once_with("smtp.example.com", 587)
    smtp.starttls.assert_called_once_with()
    smtp.login.assert_called_once_with("user", "password")
    smtp.send_message.assert_called_once()


def test_smtp_email_service_without_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    smtp = MagicMock()
    smtp.__enter__.return_value = smtp
    monkeypatch.setattr(
        "online_cinema.auth.email.SMTP",
        Mock(return_value=smtp),
    )
    settings = Settings(smtp_username="")

    SMTPEmailService(settings).send(
        "recipient@example.com",
        "Subject",
        "Body",
    )

    smtp.login.assert_not_called()


def test_celery_email_service(monkeypatch: pytest.MonkeyPatch) -> None:
    send_task = Mock()
    monkeypatch.setattr(
        "online_cinema.auth.email.celery_app.send_task",
        send_task,
    )

    CeleryEmailService().send(
        "recipient@example.com",
        "Subject",
        "Body",
    )

    send_task.assert_called_once_with(
        "online_cinema.tasks.email.send_email",
        args=["recipient@example.com", "Subject", "Body"],
    )


def test_send_email_task(monkeypatch: pytest.MonkeyPatch) -> None:
    send = Mock()
    monkeypatch.setattr(SMTPEmailService, "send", send)

    send_email.run("recipient@example.com", "Subject", "Body")

    send.assert_called_once_with(
        "recipient@example.com",
        "Subject",
        "Body",
    )


def test_auth_error_handler() -> None:
    request = Mock(spec=Request)
    auth_response = auth_error_handler(
        request,
        AuthError(409, "Conflict"),
    )
    generic_response = auth_error_handler(request, RuntimeError("Failure"))

    assert auth_response.status_code == 409
    assert json.loads(auth_response.body)["detail"] == "Conflict"
    assert generic_response.status_code == 500


def test_register_without_default_user_group() -> None:
    session = Mock()
    session.scalar.side_effect = [None, None]
    service = AuthService(
        session,
        Mock(spec=EmailService),
        Settings(secret_key="test-secret"),
    )
    service._ensure_default_groups = Mock()

    with pytest.raises(AuthError) as error:
        service.register(
            RegisterRequest(
                email="missing-group@example.com",
                password="StrongPass1!",
            )
        )

    assert error.value.status_code == 500
