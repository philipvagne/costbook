from collections.abc import Iterator

from sqlalchemy import MetaData, create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings

# Fixed names for indexes and constraints, so the database always has predictable names
# (e.g. "uq_users_email") and Alembic can compare the models with the database reliably.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "%(table_name)s_pkey",
}


class Base(DeclarativeBase):
    """All database tables inherit from this."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)


# connect_timeout: give up after 5 seconds if the database does not answer (on Windows a
# stopped database can otherwise leave the app waiting a long time).
engine = create_engine(get_settings().database_url, connect_args={"connect_timeout": 5})
SessionLocal = sessionmaker(engine)


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one database session per request, always closed afterwards."""
    with SessionLocal() as session:
        yield session
