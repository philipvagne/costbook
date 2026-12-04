"""The app must refuse to start with unsafe settings (decisions/0007 and the cookie rules)."""

import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.config import Settings
from app.mail import ConsoleEmailSender, build_email_sender, check_startup_settings


def make_settings(**overrides) -> Settings:
    values = {"database_url": "postgresql+psycopg://unused", "_env_file": None, **overrides}
    return Settings(**values)


def test_console_sender_is_allowed_in_development():
    sender = build_email_sender(make_settings(app_env="development", email_sender="console"))
    assert isinstance(sender, ConsoleEmailSender)


@pytest.mark.parametrize("env", ["production", "staging", "test", ""])
def test_console_sender_is_refused_outside_development(env):
    with pytest.raises(RuntimeError, match="only allowed when APP_ENV=development"):
        build_email_sender(make_settings(app_env=env, email_sender="console"))


def test_the_default_settings_are_the_safe_ones():
    """Forgetting to configure anything must give production behaviour, not development."""
    settings = make_settings()
    assert settings.app_env == "production"
    assert settings.cookie_secure is True
    assert not settings.is_development


def test_unknown_email_sender_is_refused():
    with pytest.raises(RuntimeError, match="Unknown EMAIL_SENDER"):
        build_email_sender(make_settings(app_env="development", email_sender="carrier-pigeon"))


def test_insecure_cookies_are_refused_outside_development():
    with pytest.raises(RuntimeError, match="COOKIE_SECURE=false"):
        check_startup_settings(make_settings(app_env="production", cookie_secure=False))


def test_insecure_cookies_are_allowed_in_development():
    check_startup_settings(make_settings(app_env="development", cookie_secure=False))


def test_the_app_itself_refuses_to_start_with_the_console_sender_in_production(monkeypatch):
    """Not just the helper: really starting the app (which runs its start-up code) fails."""
    monkeypatch.setattr(main, "get_settings", lambda: make_settings(app_env="production"))
    with pytest.raises(RuntimeError, match="only allowed when APP_ENV=development"):
        with TestClient(main.app):
            pass


def test_the_app_starts_in_development_with_the_console_sender(monkeypatch):
    monkeypatch.setattr(
        main,
        "get_settings",
        lambda: make_settings(app_env="development", cookie_secure=False),
    )
    with TestClient(main.app) as client:
        assert isinstance(client.app.state.email_sender, ConsoleEmailSender)


def test_the_console_sender_prints_only_the_link(capsys):
    ConsoleEmailSender().send_login_link("anna@example.com", "http://x/login/verify?token=abc")
    printed = capsys.readouterr().out
    assert "http://x/login/verify?token=abc" in printed
    assert "anna@example.com" not in printed  # never log email addresses
