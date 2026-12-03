from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# The .env file sits in the repository root, one level above backend/.
ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    """Settings are read from environment variables, or from the .env file."""

    model_config = SettingsConfigDict(env_file=ENV_FILE, extra="ignore")

    database_url: str
    test_database_url: str | None = None


def get_settings() -> Settings:
    return Settings()
