from typing import cast

from passlib.context import CryptContext  # type: ignore[import-untyped]

password_context = CryptContext(
    schemes=["bcrypt"],
    deprecated="auto",
)


def hash_password(password: str) -> str:
    """Hash a plaintext password."""

    return cast(str, password_context.hash(password))


def verify_password(password: str, hashed_password: str) -> bool:
    """Verify a plaintext password against a stored hash."""

    return cast(bool, password_context.verify(password, hashed_password))
