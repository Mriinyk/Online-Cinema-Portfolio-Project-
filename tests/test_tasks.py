from contextlib import nullcontext
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from online_cinema.models.auth import (
    ActivationToken,
    PasswordResetToken,
    RefreshToken,
    User,
    UserGroup,
    UserGroupEnum,
)
from online_cinema.tasks.auth import (
    cleanup_expired_tokens,
    delete_expired_tokens,
)


def test_delete_expired_tokens(db_session: Session) -> None:
    group = UserGroup(name=UserGroupEnum.USER)
    db_session.add(group)
    db_session.flush()
    user = User(
        email="cleanup@example.com",
        hashed_password="hash",
        is_active=True,
        group_id=group.id,
    )
    db_session.add(user)
    db_session.flush()

    now = datetime.now(UTC)
    expired_at = now - timedelta(hours=1)
    valid_at = now + timedelta(hours=1)
    db_session.add_all(
        [
            ActivationToken(
                user_id=user.id,
                token="expired-activation",
                expires_at=expired_at,
            ),
            PasswordResetToken(
                user_id=user.id,
                token="expired-reset",
                expires_at=expired_at,
            ),
            RefreshToken(
                user_id=user.id,
                token="expired-refresh",
                expires_at=expired_at,
            ),
            RefreshToken(
                user_id=user.id,
                token="valid-refresh",
                expires_at=valid_at,
            ),
        ]
    )
    db_session.commit()

    deleted = delete_expired_tokens(db_session, now)

    assert deleted == 3
    assert (
        db_session.scalar(
            select(RefreshToken).where(RefreshToken.token == "valid-refresh")
        )
        is not None
    )


def test_cleanup_expired_tokens_task(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "online_cinema.tasks.auth.SessionLocal",
        lambda: nullcontext(db_session),
    )

    assert cleanup_expired_tokens.run() == 0
