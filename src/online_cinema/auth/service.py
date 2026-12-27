from datetime import UTC, datetime, timedelta
from secrets import token_urlsafe

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from online_cinema.auth.email import EmailService
from online_cinema.auth.passwords import hash_password, verify_password
from online_cinema.auth.schemas import (
    AccessTokenResponse,
    LoginRequest,
    PasswordChangeRequest,
    PasswordResetConfirmRequest,
    RegisterRequest,
    TokenPairResponse,
)
from online_cinema.auth.tokens import (
    InvalidTokenError,
    create_access_token,
    create_refresh_token,
    decode_token,
)
from online_cinema.core.config import Settings
from online_cinema.models.auth import (
    ActivationToken,
    PasswordResetToken,
    RefreshToken,
    User,
    UserGroup,
    UserGroupEnum,
    UserProfile,
)


class AuthError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


class AuthService:
    def __init__(
        self,
        session: Session,
        email_service: EmailService,
        settings: Settings,
    ) -> None:
        self.session = session
        self.email_service = email_service
        self.settings = settings

    def register(self, request: RegisterRequest) -> User:
        existing = self.session.scalar(select(User).where(User.email == request.email))
        if existing is not None:
            raise AuthError(409, "Email is already registered")

        self._ensure_default_groups()
        group = self.session.scalar(
            select(UserGroup).where(UserGroup.name == UserGroupEnum.USER)
        )
        if group is None:
            raise AuthError(500, "Default user group is unavailable")

        user = User(
            email=request.email,
            hashed_password=hash_password(request.password),
            is_active=False,
            group_id=group.id,
        )
        self.session.add(user)
        self.session.flush()
        self.session.add(UserProfile(user_id=user.id))

        activation_token = self._create_activation_token(user)
        self._send_activation_email(user.email, activation_token.token)
        self.session.commit()
        self.session.refresh(user)
        return user

    def activate(self, token: str) -> None:
        activation_token = self.session.scalar(
            select(ActivationToken).where(ActivationToken.token == token)
        )
        if activation_token is None:
            raise AuthError(400, "Activation token is invalid")
        if _is_expired(activation_token.expires_at):
            raise AuthError(400, "Activation token has expired")

        activation_token.user.is_active = True
        self.session.delete(activation_token)
        self.session.commit()

    def resend_activation(self, email: str) -> None:
        user = self.session.scalar(select(User).where(User.email == email))
        if user is None or user.is_active:
            return

        existing = self.session.scalar(
            select(ActivationToken).where(ActivationToken.user_id == user.id)
        )
        if existing is not None:
            self.session.delete(existing)
            self.session.flush()

        activation_token = self._create_activation_token(user)
        self._send_activation_email(user.email, activation_token.token)
        self.session.commit()

    def login(self, request: LoginRequest) -> TokenPairResponse:
        user = self.session.scalar(select(User).where(User.email == request.email))
        if user is None or not verify_password(
            request.password,
            user.hashed_password,
        ):
            raise AuthError(401, "Incorrect email or password")
        if not user.is_active:
            raise AuthError(403, "Account is not active")

        return self._issue_token_pair(user)

    def refresh(self, refresh_token: str) -> AccessTokenResponse:
        try:
            payload = decode_token(
                refresh_token,
                self.settings.secret_key,
                "refresh",
            )
        except InvalidTokenError as error:
            raise AuthError(401, "Refresh token is invalid") from error

        stored_token = self.session.scalar(
            select(RefreshToken).where(RefreshToken.token == refresh_token)
        )
        if stored_token is None or _is_expired(stored_token.expires_at):
            raise AuthError(401, "Refresh token is invalid")

        user = self.session.scalar(select(User).where(User.id == int(payload.subject)))
        if user is None or not user.is_active:
            raise AuthError(401, "User is unavailable")

        access_token = create_access_token(
            str(user.id),
            self.settings.secret_key,
            self.settings.access_token_expire_minutes,
        )
        return AccessTokenResponse(access_token=access_token)

    def logout(self, refresh_token: str) -> None:
        try:
            decode_token(
                refresh_token,
                self.settings.secret_key,
                "refresh",
            )
        except InvalidTokenError as error:
            raise AuthError(401, "Refresh token is invalid") from error

        stored_token = self.session.scalar(
            select(RefreshToken).where(RefreshToken.token == refresh_token)
        )
        if stored_token is None:
            raise AuthError(401, "Refresh token is invalid")
        self.session.delete(stored_token)
        self.session.commit()

    def change_password(
        self,
        user: User,
        request: PasswordChangeRequest,
    ) -> None:
        if not verify_password(request.old_password, user.hashed_password):
            raise AuthError(400, "Old password is incorrect")
        user.hashed_password = hash_password(request.new_password)
        self.session.execute(
            delete(RefreshToken).where(RefreshToken.user_id == user.id)
        )
        self.session.commit()

    def request_password_reset(self, email: str) -> None:
        user = self.session.scalar(select(User).where(User.email == email))
        if user is None or not user.is_active:
            return

        existing = self.session.scalar(
            select(PasswordResetToken).where(PasswordResetToken.user_id == user.id)
        )
        if existing is not None:
            self.session.delete(existing)
            self.session.flush()

        reset_token = PasswordResetToken(
            user_id=user.id,
            token=token_urlsafe(32),
            expires_at=datetime.now(UTC) + timedelta(hours=24),
        )
        self.session.add(reset_token)
        self.session.flush()
        reset_url = (
            f"{self.settings.frontend_url}/reset-password?token={reset_token.token}"
        )
        self.email_service.send(
            user.email,
            "Reset your Online Cinema password",
            f"Use this link to set a new password: {reset_url}",
        )
        self.session.commit()

    def reset_password(self, request: PasswordResetConfirmRequest) -> None:
        reset_token = self.session.scalar(
            select(PasswordResetToken).where(PasswordResetToken.token == request.token)
        )
        if reset_token is None or _is_expired(reset_token.expires_at):
            raise AuthError(400, "Password reset token is invalid")

        reset_token.user.hashed_password = hash_password(request.new_password)
        self.session.execute(
            delete(RefreshToken).where(RefreshToken.user_id == reset_token.user_id)
        )
        self.session.delete(reset_token)
        self.session.commit()

    def update_user_group(self, user_id: int, group: UserGroupEnum) -> User:
        user = self._get_user(user_id)
        user_group = self.session.scalar(
            select(UserGroup).where(UserGroup.name == group)
        )
        if user_group is None:
            raise AuthError(404, "User group does not exist")
        user.group_id = user_group.id
        self.session.commit()
        self.session.refresh(user)
        return user

    def activate_user(self, user_id: int) -> User:
        user = self._get_user(user_id)
        user.is_active = True
        self.session.commit()
        self.session.refresh(user)
        return user

    def _ensure_default_groups(self) -> None:
        existing = set(self.session.scalars(select(UserGroup.name)).all())
        missing = [
            UserGroup(name=group) for group in UserGroupEnum if group not in existing
        ]
        self.session.add_all(missing)
        self.session.flush()

    def _create_activation_token(self, user: User) -> ActivationToken:
        activation_token = ActivationToken(
            user_id=user.id,
            token=token_urlsafe(32),
            expires_at=datetime.now(UTC) + timedelta(hours=24),
        )
        self.session.add(activation_token)
        self.session.flush()
        return activation_token

    def _send_activation_email(self, email: str, token: str) -> None:
        activation_url = f"{self.settings.frontend_url}/activate?token={token}"
        self.email_service.send(
            email,
            "Activate your Online Cinema account",
            f"Use this link to activate your account: {activation_url}",
        )

    def _issue_token_pair(self, user: User) -> TokenPairResponse:
        access_token = create_access_token(
            str(user.id),
            self.settings.secret_key,
            self.settings.access_token_expire_minutes,
        )
        refresh_token = create_refresh_token(
            str(user.id),
            self.settings.secret_key,
            self.settings.refresh_token_expire_days,
        )
        self.session.add(
            RefreshToken(
                user_id=user.id,
                token=refresh_token,
                expires_at=datetime.now(UTC)
                + timedelta(days=self.settings.refresh_token_expire_days),
            )
        )
        self.session.commit()
        return TokenPairResponse(
            access_token=access_token,
            refresh_token=refresh_token,
        )

    def _get_user(self, user_id: int) -> User:
        user = self.session.scalar(select(User).where(User.id == user_id))
        if user is None:
            raise AuthError(404, "User does not exist")
        return user


def _is_expired(expires_at: datetime) -> bool:
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    return expires_at <= datetime.now(UTC)
