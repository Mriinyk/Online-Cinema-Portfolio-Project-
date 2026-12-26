from datetime import timedelta

from celery import Celery  # type: ignore[import-untyped]

from online_cinema.core.config import get_settings

settings = get_settings()
celery_app = Celery(
    "online_cinema",
    broker=settings.redis_url,
    backend=settings.redis_url,
)
celery_app.conf.update(
    timezone="UTC",
    enable_utc=True,
    beat_schedule={
        "cleanup-expired-auth-tokens": {
            "task": "online_cinema.tasks.auth.cleanup_expired_tokens",
            "schedule": timedelta(hours=1),
        },
    },
)
