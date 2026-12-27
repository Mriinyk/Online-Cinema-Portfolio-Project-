from online_cinema.auth.email import SMTPEmailService
from online_cinema.core.config import get_settings
from online_cinema.tasks.celery import celery_app


@celery_app.task(  # type: ignore[untyped-decorator]
    name="online_cinema.tasks.email.send_email"
)
def send_email(recipient: str, subject: str, body: str) -> None:
    """Send an email asynchronously through Celery."""

    SMTPEmailService(get_settings()).send(recipient, subject, body)
