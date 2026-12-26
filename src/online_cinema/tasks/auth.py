from datetime import UTC, datetime
from typing import cast

from sqlalchemy import delete
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from online_cinema.database import SessionLocal
from online_cinema.models.auth import (
    ActivationToken,
    PasswordResetToken,
    RefreshToken,
)
from online_cinema.tasks.celery import celery_app


def delete_expired_tokens(
    session: Session,
    now: datetime | None = None,
) -> int:
    """Delete expired activation, reset, and refresh tokens."""

    cutoff = now or datetime.now(UTC)
    deleted = 0
    for token_model in (
        ActivationToken,
        PasswordResetToken,
        RefreshToken,
    ):
        result = cast(
            CursorResult[tuple[object, ...]],
            session.execute(
                delete(token_model).where(token_model.expires_at <= cutoff)
            ),
        )
        deleted += result.rowcount
    return deleted


@celery_app.task(  # type: ignore[untyped-decorator]
    name="online_cinema.tasks.auth.cleanup_expired_tokens"
)
def cleanup_expired_tokens() -> int:
    """Delete expired authentication tokens on the Celery schedule."""

    with SessionLocal() as session:
        deleted = delete_expired_tokens(session)
        session.commit()
        return deleted
