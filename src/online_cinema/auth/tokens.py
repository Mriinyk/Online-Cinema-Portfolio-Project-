from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from secrets import token_urlsafe
from typing import cast

from jose import JWTError, jwt  # type: ignore[import-untyped]


class InvalidTokenError(Exception):
    """Raised when a JWT cannot be validated."""


@dataclass(frozen=True)
class TokenPayload:
    subject: str
    token_type: str


def create_access_token(
    subject: str,
    secret_key: str,
    expires_minutes: int,
) -> str:
    """Create a short-lived access token."""

    return _create_token(
        subject=subject,
        token_type="access",
        secret_key=secret_key,
        expires_delta=timedelta(minutes=expires_minutes),
    )


def create_refresh_token(
    subject: str,
    secret_key: str,
    expires_days: int,
) -> str:
    """Create a refresh token."""

    return _create_token(
        subject=subject,
        token_type="refresh",
        secret_key=secret_key,
        expires_delta=timedelta(days=expires_days),
    )


def decode_token(
    token: str,
    secret_key: str,
    expected_type: str,
) -> TokenPayload:
    """Decode and validate a JWT."""

    try:
        payload = cast(
            dict[str, object],
            jwt.decode(
                token,
                secret_key,
                algorithms=["HS256"],
                options={"require_exp": True, "require_sub": True},
            ),
        )
    except JWTError as error:
        raise InvalidTokenError("Invalid or expired token") from error

    subject = payload.get("sub")
    token_type = payload.get("type")
    if not isinstance(subject, str) or token_type != expected_type:
        raise InvalidTokenError("Invalid token payload")
    return TokenPayload(subject=subject, token_type=expected_type)


def _create_token(
    subject: str,
    token_type: str,
    secret_key: str,
    expires_delta: timedelta,
) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": subject,
        "type": token_type,
        "iat": now,
        "exp": now + expires_delta,
        "jti": token_urlsafe(32),
    }
    return cast(str, jwt.encode(payload, secret_key, algorithm="HS256"))
