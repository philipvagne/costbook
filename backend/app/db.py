from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    """All database tables inherit from this."""


# connect_timeout: give up after 5 seconds if the database does not answer (on Windows a
# stopped database can otherwise leave the app waiting a long time).
engine = create_engine(get_settings().database_url, connect_args={"connect_timeout": 5})
SessionLocal = sessionmaker(engine)


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one database session per request, always closed afterwards."""
    with SessionLocal() as session:
        yield session
