"""Login links used at the very same moment, from separate database connections.

Every other test runs inside one rolled-back transaction, which cannot show a race between two
connections. These tests really commit to the test database and clean up afterwards, using a
unique email address each so they cannot disturb other data.
"""

import threading
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app import auth_service
from app.auth_service import InvalidLoginLink
from app.models import LoginToken, User, UserSession
from app.security import hash_token, new_token

THREADS = 8


@pytest.fixture
def unique_email(test_engine):
    email = f"race-{uuid.uuid4().hex[:12]}@example.com"
    yield email
    with Session(test_engine) as cleanup:  # removes what the test really committed
        cleanup.execute(delete(User).where(User.email == email))  # sessions go with the user
        cleanup.execute(delete(LoginToken).where(LoginToken.email == email))
        cleanup.commit()


def commit_login_link(engine, email: str) -> str:
    token = new_token()
    now = datetime.now(UTC)
    with Session(engine) as db:
        db.add(
            LoginToken(
                email=email,
                token_hash=hash_token(token),
                created_at=now,
                expires_at=now + timedelta(minutes=15),
            )
        )
        db.commit()
    return token


def use_links_at_once(engine, tokens: list[str]) -> list[str]:
    """Each thread gets its own database connection and tries one token; all start together.
    Returns "ok" or "refused" for each thread."""
    barrier = threading.Barrier(len(tokens), timeout=10)
    results: list[str] = [""] * len(tokens)

    def worker(index: int) -> None:
        with Session(engine) as db:
            barrier.wait()  # everybody is ready: go
            try:
                auth_service.sign_in_with_login_link(db, tokens[index], datetime.now(UTC))
                results[index] = "ok"
            except InvalidLoginLink:
                results[index] = "refused"

    threads = [threading.Thread(target=worker, args=(i,), daemon=True) for i in range(len(tokens))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert all(results), "a thread did not finish"
    return results


def count_for(engine, email: str, model) -> int:
    with Session(engine) as db:
        if model is User:
            return db.scalar(select(func.count()).select_from(User).where(User.email == email))
        return db.scalar(
            select(func.count()).select_from(UserSession).join(User).where(User.email == email)
        )


def test_one_link_used_by_many_connections_at_once_works_exactly_once(test_engine, unique_email):
    token = commit_login_link(test_engine, unique_email)

    results = use_links_at_once(test_engine, [token] * THREADS)

    assert results.count("ok") == 1
    assert results.count("refused") == THREADS - 1
    assert count_for(test_engine, unique_email, UserSession) == 1  # only one session was made


def test_two_links_for_a_new_address_used_at_once_make_one_account(test_engine, unique_email):
    """Two different links, same new email, at the same moment: both log in, one account."""
    tokens = [commit_login_link(test_engine, unique_email) for _ in range(2)]

    results = use_links_at_once(test_engine, tokens)

    assert results == ["ok", "ok"]
    assert count_for(test_engine, unique_email, User) == 1
    assert count_for(test_engine, unique_email, UserSession) == 2
