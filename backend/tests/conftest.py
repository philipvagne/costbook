import os

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.main import app


@pytest.fixture(scope="session")
def test_engine():
    """Engine for the separate costbook_test database, migrated with Alembic once per run."""
    url = get_settings().test_database_url
    if url is None:
        message = "TEST_DATABASE_URL is not set, so the database tests cannot run"
        if os.environ.get("CI") == "true":
            # In CI a missing database must be a red build, never a quietly green one.
            pytest.fail(message)
        pytest.skip(message)
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", url)
    command.upgrade(config, "head")
    engine = create_engine(url)
    yield engine
    engine.dispose()


@pytest.fixture
def client(test_engine):
    """A test client whose requests use the test database."""

    def override_get_db():
        with Session(test_engine) as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def db(test_engine):
    """A database session for one test. Everything it writes is rolled back afterwards, so
    tests never leave data behind and never affect each other."""
    connection = test_engine.connect()
    outer = connection.begin()
    # "create_savepoint": if a test triggers a database error and rolls back, only the test's
    # own work is undone, not the outer transaction.
    session = Session(connection, join_transaction_mode="create_savepoint")
    yield session
    session.close()
    outer.rollback()
    connection.close()
