from typing import Annotated

from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import JSONResponse

from online_cinema.auth.dependencies import (
    get_auth_service,
    get_current_user,
    require_group,
)
from online_cinema.auth.schemas import (
    AccessTokenResponse,
    ActivationRequest,
    LoginRequest,
    LogoutRequest,
    MessageResponse,
    PasswordChangeRequest,
    PasswordResetConfirmRequest,
    PasswordResetRequest,
    RefreshRequest,
    RegisterRequest,
    ResendActivationRequest,
    TokenPairResponse,
    UpdateUserGroupRequest,
    UserResponse,
)
from online_cinema.auth.service import AuthError, AuthService
from online_cinema.models.auth import User, UserGroupEnum

auth_router = APIRouter(prefix="/auth", tags=["authentication"])
admin_router = APIRouter(prefix="/admin/users", tags=["admin"])


def auth_error_handler(_request: Request, error: Exception) -> JSONResponse:
    """Convert authentication errors to API responses."""

    if isinstance(error, AuthError):
        return JSONResponse(
            status_code=error.status_code,
            content={"detail": error.detail},
        )
    return JSONResponse(status_code=500, content={"detail": "Internal error"})


def to_user_response(user: User) -> UserResponse:
    """Convert a user model to its API representation."""

    return UserResponse(
        id=user.id,
        email=user.email,
        is_active=user.is_active,
        group=user.group.name,
    )


@auth_router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new account",
)
def register(
    request: RegisterRequest,
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> UserResponse:
    """Register a user and send an account activation email."""

    return to_user_response(auth_service.register(request))


@auth_router.post(
    "/activate",
    response_model=MessageResponse,
    summary="Activate an account",
)
def activate(
    request: ActivationRequest,
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> MessageResponse:
    """Activate an account using a valid activation token."""

    auth_service.activate(request.token)
    return MessageResponse(message="Account activated")


@auth_router.post(
    "/resend-activation",
    response_model=MessageResponse,
    summary="Resend an activation email",
)
def resend_activation(
    request: ResendActivationRequest,
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> MessageResponse:
    """Send a fresh activation link to an inactive account."""

    auth_service.resend_activation(request.email)
    return MessageResponse(message="If the account is inactive, an email was sent")


@auth_router.post(
    "/login",
    response_model=TokenPairResponse,
    summary="Log in and receive JWT tokens",
)
def login(
    request: LoginRequest,
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> TokenPairResponse:
    """Authenticate credentials and issue access and refresh tokens."""

    return auth_service.login(request)


@auth_router.post(
    "/refresh",
    response_model=AccessTokenResponse,
    summary="Refresh an access token",
)
def refresh(
    request: RefreshRequest,
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> AccessTokenResponse:
    """Exchange a valid refresh token for a short-lived access token."""

    return auth_service.refresh(request.refresh_token)


@auth_router.post(
    "/logout",
    response_model=MessageResponse,
    summary="Revoke a refresh token",
)
def logout(
    request: LogoutRequest,
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> MessageResponse:
    """Delete a refresh token so it can no longer be used."""

    auth_service.logout(request.refresh_token)
    return MessageResponse(message="Logged out")


@auth_router.post(
    "/change-password",
    response_model=MessageResponse,
    summary="Change the current user's password",
)
def change_password(
    request: PasswordChangeRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> MessageResponse:
    """Change a password after verifying the current password."""

    auth_service.change_password(current_user, request)
    return MessageResponse(message="Password changed")


@auth_router.post(
    "/password-reset/request",
    response_model=MessageResponse,
    summary="Request a password reset",
)
def request_password_reset(
    request: PasswordResetRequest,
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> MessageResponse:
    """Email a reset link when the account exists and is active."""

    auth_service.request_password_reset(request.email)
    return MessageResponse(message="If the account is active, an email was sent")


@auth_router.post(
    "/password-reset/confirm",
    response_model=MessageResponse,
    summary="Set a new password",
)
def confirm_password_reset(
    request: PasswordResetConfirmRequest,
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> MessageResponse:
    """Set a new password using a valid reset token."""

    auth_service.reset_password(request)
    return MessageResponse(message="Password reset")


@admin_router.patch(
    "/{user_id}/group",
    response_model=UserResponse,
    summary="Change a user's group",
)
def update_user_group(
    user_id: int,
    request: UpdateUserGroupRequest,
    _admin: Annotated[
        User,
        Depends(require_group(UserGroupEnum.ADMIN)),
    ],
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> UserResponse:
    """Change a user's role. Requires the ADMIN group."""

    return to_user_response(auth_service.update_user_group(user_id, request.group))


@admin_router.post(
    "/{user_id}/activate",
    response_model=UserResponse,
    summary="Manually activate a user",
)
def activate_user(
    user_id: int,
    _admin: Annotated[
        User,
        Depends(require_group(UserGroupEnum.ADMIN)),
    ],
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> UserResponse:
    """Manually activate a user. Requires the ADMIN group."""

    return to_user_response(auth_service.activate_user(user_id))
