from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from online_cinema.auth.schemas import validate_password
from online_cinema.auth.service import _is_expired
from online_cinema.auth.tokens import (
    InvalidTokenError,
    create_access_token,
    create_refresh_token,
    decode_token,
)
from online_cinema.models.auth import (
    ActivationToken,
    PasswordResetToken,
    RefreshToken,
    User,
    UserGroup,
    UserGroupEnum,
)


def _register(client: TestClient, email: str = "user@example.com") -> None:
    response = client.post(
        "/auth/register",
        json={"email": email, "password": "StrongPass1!"},
    )
    assert response.status_code == 201


def _activate(
    client: TestClient,
    db_session: Session,
    email: str = "user@example.com",
) -> None:
    user = db_session.scalar(select(User).where(User.email == email))
    assert user is not None
    token = db_session.scalar(
        select(ActivationToken).where(ActivationToken.user_id == user.id)
    )
    assert token is not None
    response = client.post("/auth/activate", json={"token": token.token})
    assert response.status_code == 200


def _login(client: TestClient, email: str, password: str) -> dict[str, str]:
    response = client.post(
        "/auth/login",
        json={"email": email, "password": password},
    )
    assert response.status_code == 200
    return response.json()


def test_registration_activation_login_refresh_and_logout(
    client: TestClient,
    db_session: Session,
) -> None:
    _register(client)
    user = db_session.scalar(select(User).where(User.email == "user@example.com"))
    assert user is not None
    assert user.is_active is False

    activation = db_session.scalar(
        select(ActivationToken).where(ActivationToken.user_id == user.id)
    )
    assert activation is not None
    response = client.post(
        "/auth/activate",
        json={"token": activation.token},
    )
    assert response.status_code == 200

    tokens = _login(client, "user@example.com", "StrongPass1!")

    stored_refresh = db_session.scalar(
        select(RefreshToken).where(RefreshToken.token == tokens["refresh_token"])
    )
    assert stored_refresh is not None

    refresh_response = client.post(
        "/auth/refresh",
        json={"refresh_token": tokens["refresh_token"]},
    )
    assert refresh_response.status_code == 200
    assert refresh_response.json()["access_token"]

    logout_response = client.post(
        "/auth/logout",
        json={"refresh_token": tokens["refresh_token"]},
    )
    assert logout_response.status_code == 200
    assert (
        db_session.scalar(
            select(RefreshToken).where(RefreshToken.token == tokens["refresh_token"])
        )
        is None
    )


def test_change_password_and_password_reset(
    client: TestClient,
    db_session: Session,
) -> None:
    _register(client)
    _activate(client, db_session)
    tokens = _login(client, "user@example.com", "StrongPass1!")

    change_response = client.post(
        "/auth/change-password",
        headers={"Authorization": f"Bearer {tokens['access_token']}"},
        json={
            "old_password": "StrongPass1!",
            "new_password": "ChangedPass2!",
        },
    )
    assert change_response.status_code == 200
    assert (
        db_session.scalar(
            select(RefreshToken).where(RefreshToken.token == tokens["refresh_token"])
        )
        is None
    )

    old_login = client.post(
        "/auth/login",
        json={"email": "user@example.com", "password": "StrongPass1!"},
    )
    assert old_login.status_code == 401

    reset_request = client.post(
        "/auth/password-reset/request",
        json={"email": "user@example.com"},
    )
    assert reset_request.status_code == 200

    user = db_session.scalar(select(User).where(User.email == "user@example.com"))
    assert user is not None
    reset_token = db_session.scalar(
        select(PasswordResetToken).where(PasswordResetToken.user_id == user.id)
    )
    assert reset_token is not None

    confirm_response = client.post(
        "/auth/password-reset/confirm",
        json={
            "token": reset_token.token,
            "new_password": "ResetPass3!",
        },
    )
    assert confirm_response.status_code == 200
    assert (
        db_session.scalar(
            select(RefreshToken).where(RefreshToken.token == tokens["refresh_token"])
        )
        is None
    )
    _login(client, "user@example.com", "ResetPass3!")


def test_resend_expired_activation(
    client: TestClient,
    db_session: Session,
) -> None:
    _register(client)
    user = db_session.scalar(select(User).where(User.email == "user@example.com"))
    assert user is not None
    old_token = db_session.scalar(
        select(ActivationToken).where(ActivationToken.user_id == user.id)
    )
    assert old_token is not None
    old_token_value = old_token.token
    old_token.expires_at = datetime.now(UTC) - timedelta(hours=1)
    db_session.commit()

    response = client.post(
        "/auth/resend-activation",
        json={"email": "user@example.com"},
    )
    assert response.status_code == 200

    db_session.expire_all()
    new_token = db_session.scalar(
        select(ActivationToken).where(ActivationToken.user_id == user.id)
    )
    assert new_token is not None
    assert new_token.token != old_token_value
    assert new_token.expires_at.replace(tzinfo=UTC) > datetime.now(UTC)


def test_duplicate_registration_and_password_validation(
    client: TestClient,
) -> None:
    _register(client)
    duplicate = client.post(
        "/auth/register",
        json={"email": "user@example.com", "password": "StrongPass1!"},
    )
    assert duplicate.status_code == 409

    weak = client.post(
        "/auth/register",
        json={"email": "weak@example.com", "password": "weak"},
    )
    assert weak.status_code == 422


def test_invalid_authentication_requests(
    client: TestClient,
    db_session: Session,
) -> None:
    invalid_activation = client.post(
        "/auth/activate",
        json={"token": "invalid"},
    )
    assert invalid_activation.status_code == 400

    wrong_login = client.post(
        "/auth/login",
        json={"email": "missing@example.com", "password": "StrongPass1!"},
    )
    assert wrong_login.status_code == 401

    invalid_refresh = client.post(
        "/auth/refresh",
        json={"refresh_token": "invalid"},
    )
    assert invalid_refresh.status_code == 401

    invalid_logout = client.post(
        "/auth/logout",
        json={"refresh_token": "invalid"},
    )
    assert invalid_logout.status_code == 401

    missing_auth = client.post(
        "/auth/change-password",
        json={
            "old_password": "StrongPass1!",
            "new_password": "ChangedPass2!",
        },
    )
    assert missing_auth.status_code == 401

    malformed_access = client.post(
        "/auth/change-password",
        headers={"Authorization": "Bearer invalid"},
        json={
            "old_password": "StrongPass1!",
            "new_password": "ChangedPass2!",
        },
    )
    assert malformed_access.status_code == 401

    nonexistent_access = create_access_token(
        "999",
        "test-secret",
        15,
    )
    unavailable_user = client.post(
        "/auth/change-password",
        headers={"Authorization": f"Bearer {nonexistent_access}"},
        json={
            "old_password": "StrongPass1!",
            "new_password": "ChangedPass2!",
        },
    )
    assert unavailable_user.status_code == 401

    reset_unknown = client.post(
        "/auth/password-reset/request",
        json={"email": "unknown@example.com"},
    )
    assert reset_unknown.status_code == 200

    reset_invalid = client.post(
        "/auth/password-reset/confirm",
        json={"token": "invalid", "new_password": "ChangedPass2!"},
    )
    assert reset_invalid.status_code == 400

    resend_unknown = client.post(
        "/auth/resend-activation",
        json={"email": "unknown@example.com"},
    )
    assert resend_unknown.status_code == 200

    assert db_session.scalar(select(User)) is None


def test_authentication_edge_cases(
    client: TestClient,
    db_session: Session,
) -> None:
    _register(client)
    user = db_session.scalar(select(User).where(User.email == "user@example.com"))
    assert user is not None
    activation = db_session.scalar(
        select(ActivationToken).where(ActivationToken.user_id == user.id)
    )
    assert activation is not None
    activation.expires_at = datetime.now(UTC) - timedelta(hours=1)
    db_session.commit()

    expired = client.post(
        "/auth/activate",
        json={"token": activation.token},
    )
    assert expired.status_code == 400

    inactive_login = client.post(
        "/auth/login",
        json={"email": "user@example.com", "password": "StrongPass1!"},
    )
    assert inactive_login.status_code == 403

    activation.expires_at = datetime.now(UTC) + timedelta(hours=1)
    db_session.commit()
    activate = client.post(
        "/auth/activate",
        json={"token": activation.token},
    )
    assert activate.status_code == 200

    active_resend = client.post(
        "/auth/resend-activation",
        json={"email": "user@example.com"},
    )
    assert active_resend.status_code == 200

    tokens = _login(client, "user@example.com", "StrongPass1!")
    db_session.expire_all()
    user = db_session.scalar(select(User).where(User.email == "user@example.com"))
    assert user is not None
    user.is_active = False
    db_session.commit()
    inactive_refresh = client.post(
        "/auth/refresh",
        json={"refresh_token": tokens["refresh_token"]},
    )
    assert inactive_refresh.status_code == 401
    user.is_active = True
    db_session.commit()

    wrong_old = client.post(
        "/auth/change-password",
        headers={"Authorization": f"Bearer {tokens['access_token']}"},
        json={
            "old_password": "WrongPass1!",
            "new_password": "ChangedPass2!",
        },
    )
    assert wrong_old.status_code == 400

    valid_missing_refresh = create_refresh_token(
        "999",
        "test-secret",
        7,
    )
    missing_refresh = client.post(
        "/auth/refresh",
        json={"refresh_token": valid_missing_refresh},
    )
    assert missing_refresh.status_code == 401

    valid_missing_logout = create_refresh_token(
        "999",
        "test-secret",
        7,
    )
    missing_logout = client.post(
        "/auth/logout",
        json={"refresh_token": valid_missing_logout},
    )
    assert missing_logout.status_code == 401

    reset_request = client.post(
        "/auth/password-reset/request",
        json={"email": "user@example.com"},
    )
    assert reset_request.status_code == 200
    reset_request_again = client.post(
        "/auth/password-reset/request",
        json={"email": "user@example.com"},
    )
    assert reset_request_again.status_code == 200

    assert not _is_expired(datetime.now(UTC) + timedelta(hours=1))
    assert _is_expired(datetime.now(UTC) - timedelta(hours=1))
    assert _is_expired(datetime.now(UTC).replace(tzinfo=None))


def test_admin_can_activate_and_change_user_group(
    client: TestClient,
    db_session: Session,
) -> None:
    _register(client, "target@example.com")
    _register(client, "admin@example.com")
    _activate(client, db_session, "admin@example.com")

    admin = db_session.scalar(select(User).where(User.email == "admin@example.com"))
    admin_group = db_session.scalar(
        select(UserGroup).where(UserGroup.name == UserGroupEnum.ADMIN)
    )
    assert admin is not None
    assert admin_group is not None
    admin.group_id = admin_group.id
    db_session.commit()

    admin_tokens = _login(client, "admin@example.com", "StrongPass1!")
    headers = {
        "Authorization": f"Bearer {admin_tokens['access_token']}",
    }

    activate_response = client.post(
        "/admin/users/1/activate",
        headers=headers,
    )
    assert activate_response.status_code == 200

    group_response = client.patch(
        "/admin/users/1/group",
        headers=headers,
        json={"group": "MODERATOR"},
    )
    assert group_response.status_code == 200
    assert group_response.json()["group"] == "MODERATOR"


def test_regular_user_cannot_use_admin_endpoint(
    client: TestClient,
    db_session: Session,
) -> None:
    _register(client)
    _activate(client, db_session)
    tokens = _login(client, "user@example.com", "StrongPass1!")

    response = client.post(
        "/admin/users/1/activate",
        headers={"Authorization": f"Bearer {tokens['access_token']}"},
    )
    assert response.status_code == 403


@pytest.mark.parametrize(
    "password",
    [
        "short",
        "alllower1!",
        "ALLUPPER1!",
        "Allletters!",
        "Allletters1",
    ],
)
def test_password_validation_failures(password: str) -> None:
    with pytest.raises(ValueError):
        validate_password(password)


def test_password_validation_success() -> None:
    assert validate_password("StrongPass1!") == "StrongPass1!"


def test_token_validation() -> None:
    access_token = create_access_token("42", "test-secret", 15)
    payload = decode_token(access_token, "test-secret", "access")
    assert payload.subject == "42"

    refresh_token = create_refresh_token("42", "test-secret", 7)
    with pytest.raises(InvalidTokenError):
        decode_token(refresh_token, "test-secret", "access")

    with pytest.raises(InvalidTokenError):
        decode_token("invalid", "test-secret", "access")
