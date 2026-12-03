from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    """All database tables inherit from this."""


engine = create_engine(get_settings().database_url)
SessionLocal = sessionmaker(engine)


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one database session per request, always closed afterwards."""
    with SessionLocal() as session:
        yield session
