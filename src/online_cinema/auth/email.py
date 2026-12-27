from email.message import EmailMessage
from smtplib import SMTP
from typing import Protocol

from online_cinema.core.config import Settings
from online_cinema.tasks.celery import celery_app


class EmailService(Protocol):
    def send(self, recipient: str, subject: str, body: str) -> None:
        """Send an email message."""


class SMTPEmailService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def send(self, recipient: str, subject: str, body: str) -> None:
        """Send an email through the configured SMTP server."""

        message = EmailMessage()
        message["From"] = self.settings.smtp_from
        message["To"] = recipient
        message["Subject"] = subject
        message.set_content(body)

        with SMTP(self.settings.smtp_host, self.settings.smtp_port) as smtp:
            smtp.starttls()
            if self.settings.smtp_username:
                smtp.login(
                    self.settings.smtp_username,
                    self.settings.smtp_password,
                )
            smtp.send_message(message)


class CeleryEmailService:
    def send(self, recipient: str, subject: str, body: str) -> None:
        """Queue an email for asynchronous delivery."""

        celery_app.send_task(
            "online_cinema.tasks.email.send_email",
            args=[recipient, subject, body],
        )


def get_email_service() -> EmailService:
    """Return the asynchronous email service."""

    return CeleryEmailService()
