from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from online_cinema.auth.email import EmailService, get_email_service
from online_cinema.auth.service import AuthError, AuthService
from online_cinema.auth.tokens import InvalidTokenError, decode_token
from online_cinema.core.config import Settings, get_settings
from online_cinema.database import get_db
from online_cinema.models.auth import User, UserGroupEnum

bearer_scheme = HTTPBearer(auto_error=False)


def get_auth_service(
    session: Annotated[Session, Depends(get_db)],
    email_service: Annotated[EmailService, Depends(get_email_service)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AuthService:
    """Build the authentication service for a request."""

    return AuthService(session, email_service, settings)


def get_current_user(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Security(bearer_scheme),
    ],
    session: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> User:
    """Resolve the authenticated user from an access token."""

    if credentials is None:
        raise AuthError(401, "Authentication credentials are required")

    try:
        payload = decode_token(
            credentials.credentials,
            settings.secret_key,
            "access",
        )
        user_id = int(payload.subject)
    except (InvalidTokenError, ValueError) as error:
        raise AuthError(401, "Access token is invalid") from error

    user = session.scalar(select(User).where(User.id == user_id))
    if user is None or not user.is_active:
        raise AuthError(401, "User is unavailable")
    return user


def require_group(
    required_group: UserGroupEnum,
) -> Callable[..., User]:
    """Build a dependency that requires a specific user group."""

    def dependency(
        current_user: Annotated[User, Depends(get_current_user)],
    ) -> User:
        if current_user.group.name != required_group:
            raise AuthError(403, "Insufficient permissions")
        return current_user

    return dependency


def require_roles(
    *required_roles: UserGroupEnum,
) -> Callable[..., User]:
    """Build a dependency that accepts any of the supplied roles."""

    def dependency(
        current_user: Annotated[User, Depends(get_current_user)],
    ) -> User:
        if current_user.group.name not in required_roles:
            raise AuthError(403, "Insufficient permissions")
        return current_user

    return dependency
