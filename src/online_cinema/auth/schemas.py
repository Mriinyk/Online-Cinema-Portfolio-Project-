from re import search

from pydantic import BaseModel, EmailStr, Field, field_validator

from online_cinema.models.auth import UserGroupEnum


def validate_password(value: str) -> str:
    """Validate password complexity requirements."""

    if len(value) < 8:
        raise ValueError("Password must contain at least 8 characters")
    if not search(r"[A-Z]", value):
        raise ValueError("Password must contain an uppercase letter")
    if not search(r"[a-z]", value):
        raise ValueError("Password must contain a lowercase letter")
    if not search(r"\d", value):
        raise ValueError("Password must contain a digit")
    if not search(r"[^A-Za-z0-9]", value):
        raise ValueError("Password must contain a special character")
    return value


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str

    @field_validator("password")
    @classmethod
    def password_complexity(cls, value: str) -> str:
        return validate_password(value)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class ActivationRequest(BaseModel):
    token: str = Field(min_length=1)


class ResendActivationRequest(BaseModel):
    email: EmailStr


class PasswordChangeRequest(BaseModel):
    old_password: str
    new_password: str

    @field_validator("new_password")
    @classmethod
    def password_complexity(cls, value: str) -> str:
        return validate_password(value)


class PasswordResetRequest(BaseModel):
    email: EmailStr


class PasswordResetConfirmRequest(BaseModel):
    token: str = Field(min_length=1)
    new_password: str

    @field_validator("new_password")
    @classmethod
    def password_complexity(cls, value: str) -> str:
        return validate_password(value)


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=1)


class LogoutRequest(BaseModel):
    refresh_token: str = Field(min_length=1)


class UpdateUserGroupRequest(BaseModel):
    group: UserGroupEnum


class MessageResponse(BaseModel):
    message: str


class TokenPairResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class AccessTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserResponse(BaseModel):
    id: int
    email: EmailStr
    is_active: bool
    group: UserGroupEnum

    model_config = {"from_attributes": True}
