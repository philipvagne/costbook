"""Sending login emails, behind a small interface (like the AI provider will be)."""

from typing import Protocol

from app.config import Settings


class EmailSender(Protocol):
    def send_login_link(self, to: str, link: str) -> None: ...


class ConsoleEmailSender:
    """Development only: prints the login link in the API's terminal instead of emailing it.

    This is a deliberate, narrow exception to "never log tokens", see
    docs/decisions/0007-dev-login-link-in-console.md. It prints only the link, never the
    address, and build_email_sender refuses to create it outside development.
    """

    def send_login_link(self, to: str, link: str) -> None:
        print(f"LOGIN LINK (development only): {link}", flush=True)


def build_email_sender(settings: Settings) -> EmailSender:
    """Pick the sender from the settings. Called when the app starts."""
    if settings.email_sender == "console":
        if not settings.is_development:
            raise RuntimeError(
                "EMAIL_SENDER=console prints login links in the terminal and is only allowed "
                "when APP_ENV=development. Set APP_ENV=development in .env for local work."
            )
        return ConsoleEmailSender()
    raise RuntimeError(f"Unknown EMAIL_SENDER '{settings.email_sender}'. Only 'console' exists.")


def check_startup_settings(settings: Settings) -> None:
    """Refuse to start with unsafe settings."""
    if not settings.is_development and not settings.cookie_secure:
        raise RuntimeError(
            "COOKIE_SECURE=false is only allowed when APP_ENV=development. "
            "Without Secure, login cookies could travel over plain http."
        )
