"""Sending login emails, behind a small interface (like the AI provider will be)."""

from typing import Protocol

from app.config import Settings

MIN_SESSION_SECRET_LENGTH = 32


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

    google_values = [
        settings.google_client_id,
        settings.google_client_secret,
        settings.session_secret,
    ]
    if any(google_values) and not all(google_values):
        raise RuntimeError(
            "Google sign-in needs GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET and SESSION_SECRET "
            "all set (or none of them). One or two are missing."
        )
    if settings.session_secret and len(settings.session_secret) < MIN_SESSION_SECRET_LENGTH:
        raise RuntimeError(
            f"SESSION_SECRET is too short (at least {MIN_SESSION_SECRET_LENGTH} characters)."
        )
