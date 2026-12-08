"""Two people create the same ingredient at the very same moment.

Like test_auth_concurrency, this really commits to the test database (two connections are
needed to see a race) and removes everything it made afterwards, or the "no rows left behind"
guard in conftest.py fails the test.
"""

import threading
import uuid
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import auth_service
from app.api.ingredients import name_conflicts_are_409
from app.clock import get_today
from app.config import get_settings
from app.db import get_db
from app.main import app
from app.models import ROLE_OWNER, Ingredient, Membership, User, Venue
from tests.ingredient_helpers import TODAY

THREADS = 6


@pytest.fixture
def committed_venue(test_engine, settings):
    """A user, a venue and a signed-in session, really saved. Yields (venue id, cookie, csrf)."""
    with Session(test_engine) as db:
        user = User(email=f"race-{uuid.uuid4().hex[:12]}@example.com")
        venue = Venue(name="Race")
        db.add_all([user, venue])
        db.flush()
        db.add(Membership(user_id=user.id, venue_id=venue.id, role=ROLE_OWNER))
        session, token = auth_service.create_session(db, user, datetime.now(UTC))
        csrf_token = session.csrf_token
        ids = (user.id, venue.id)
        db.commit()

    def real_session():  # every request gets its own database connection, as in real life
        with Session(test_engine) as db:
            yield db

    app.dependency_overrides[get_db] = real_session
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_today] = lambda: TODAY
    yield ids[1], token, csrf_token
    app.dependency_overrides.clear()
    with Session(test_engine) as cleanup:
        cleanup.execute(delete(Venue).where(Venue.id == ids[1]))  # takes its ingredients along
        cleanup.execute(delete(User).where(User.id == ids[0]))  # and its sessions, memberships
        cleanup.commit()


def test_two_creates_of_one_name_at_once_give_one_201_and_the_rest_409(
    committed_venue, test_engine
):
    venue_id, token, csrf_token = committed_venue
    barrier = threading.Barrier(THREADS, timeout=10)
    answers: list[tuple[int, str]] = [(0, "")] * THREADS

    def worker(index: int) -> None:
        browser = TestClient(app)
        browser.cookies.set("session", token)
        barrier.wait()
        response = browser.post(
            f"/api/venues/{venue_id}/ingredients",
            json={"name": "Vodka", "unit_family": "volume"},
            headers={"X-CSRF-Token": csrf_token},
        )
        answers[index] = (response.status_code, response.text)

    threads = [threading.Thread(target=worker, args=(i,), daemon=True) for i in range(THREADS)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    statuses = sorted(status for status, _ in answers)
    assert statuses == [201] + [409] * (THREADS - 1), answers  # never a 500
    assert all("duplicate_ingredient_name" in text for status, text in answers if status == 409)
    with Session(test_engine) as db:
        assert db.scalar(select(func.count()).select_from(Ingredient)) == 1


def test_a_database_error_that_is_not_the_name_rule_is_not_hidden():
    """Only the unique-name index becomes a 409. Any other IntegrityError is raised again."""

    class Diag:
        constraint_name = "ck_ingredients_name_valid"

    class Original(Exception):
        diag = Diag()

    class FakeScope:
        rolled_back = False

        def rollback(self):
            self.rolled_back = True

    scope = FakeScope()
    with pytest.raises(IntegrityError):
        with name_conflicts_are_409(scope):  # type: ignore[arg-type]
            raise IntegrityError("INSERT ...", {}, Original())
    assert scope.rolled_back  # the half-done work is thrown away either way


def test_the_name_rule_becomes_a_409():
    from fastapi import HTTPException

    class Diag:
        constraint_name = "uq_ingredients_venue_id_name_key"

    class Original(Exception):
        diag = Diag()

    class FakeScope:
        def rollback(self):
            pass

    with pytest.raises(HTTPException) as caught:
        with name_conflicts_are_409(FakeScope()):  # type: ignore[arg-type]
            raise IntegrityError("INSERT ...", {}, Original())
    assert caught.value.status_code == 409
    assert caught.value.detail == {"code": "duplicate_ingredient_name"}
