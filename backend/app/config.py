from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# The .env file sits in the repository root, one level above backend/.
ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    """Settings are read from environment variables, or from the .env file.

    The safe choice is always the default: unless .env says APP_ENV=development, the app
    behaves like production (secure cookies, no console email).
    """

    model_config = SettingsConfigDict(env_file=ENV_FILE, extra="ignore")

    database_url: str
    test_database_url: str | None = None

    # "development" on a developer machine. Anything else is treated as production.
    app_env: str = "production"
    # The address people use in the browser. Login links start with it.
    app_base_url: str = "http://localhost:5173"
    # Cookies marked Secure are only sent over https. Only development may switch this off.
    cookie_secure: bool = True
    # How login emails are sent. Only "console" exists so far (development only, see
    # docs/decisions/0007-dev-login-link-in-console.md).
    email_sender: str = "console"
    # Who reads uploaded invoices. Only "fake" (made-up answers, development only) exists so far.
    extractor: str = "fake"

    # Google sign-in. All three must be set together (see app/mail.py check_startup_settings).
    # With none of them set, the Google button explains that Google sign-in is not available.
    google_client_id: str | None = None
    google_client_secret: str | None = None
    # Signs the short-lived cookie that holds Google's state/nonce values during the redirect.
    session_secret: str | None = None

    @property
    def google_enabled(self) -> bool:
        return bool(self.google_client_id and self.google_client_secret and self.session_secret)

    @property
    def is_development(self) -> bool:
        return self.app_env == "development"

    @property
    def allowed_origins(self) -> set[str]:
        """Browser addresses that may send login requests (see app/api/auth.py)."""
        origins = {self.app_base_url.rstrip("/")}
        if self.is_development:
            # The API's own /docs page, handy for trying things out by hand.
            origins |= {"http://localhost:8000", "http://127.0.0.1:8000"}
        return origins


def get_settings() -> Settings:
    return Settings()
