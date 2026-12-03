from alembic import context
from sqlalchemy import create_engine

from app import models  # noqa: F401  (importing registers the tables on Base.metadata)
from app.config import get_settings
from app.db import Base

target_metadata = Base.metadata


def run_migrations() -> None:
    # Tests can pass a different URL with: config.set_main_option("sqlalchemy.url", ...)
    url = context.config.get_main_option("sqlalchemy.url") or get_settings().database_url
    engine = create_engine(url)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


run_migrations()
