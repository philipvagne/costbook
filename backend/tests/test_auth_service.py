"""Email-link login and sessions, tested directly with a controlled clock."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select

from app import auth_service
from app.auth_service import InvalidLoginLink
from app.models import LoginToken, User, UserSession
from app.security import hash_token

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)
BASE_URL = "http://localhost:5173"


def ask_for_link(db, outbox, email="anna@example.com", now=NOW) -> bool:
    return auth_service.request_login_link(db, email, BASE_URL, outbox, now)


def count(db, model) -> int:
    return db.scalar(select(func.count()).select_from(model))


# --- Asking for a link -----------------------------------------------------------------


def test_a_link_is_sent_and_only_its_hash_is_stored(db, outbox):
    assert ask_for_link(db, outbox)

    to, link = outbox.sent[0]
    assert to == "anna@example.com"
    assert link.startswith(f"{BASE_URL}/login/verify?token=")

    stored = db.scalars(select(LoginToken)).one()
    assert stored.token_hash == hash_token(outbox.last_token)
    assert outbox.last_token != stored.token_hash
    # The raw token appears in no column at all.
    assert outbox.last_token not in (stored.email, stored.token_hash)
    assert stored.expires_at == NOW + timedelta(minutes=15)
    assert stored.used_at is None


def test_every_link_is_different(db, outbox):
    ask_for_link(db, outbox)
    ask_for_link(db, outbox)
    assert outbox.sent[0][1] != outbox.sent[1][1]


def test_at_most_five_links_per_email_per_hour(db, outbox):
    results = [ask_for_link(db, outbox, now=NOW + timedelta(minutes=i)) for i in range(7)]
    assert results == [True] * 5 + [False] * 2
    assert len(outbox.sent) == 5  # nothing was sent for the refused ones
    assert count(db, LoginToken) == 5


def test_the_limit_is_per_email_so_others_are_not_affected(db, outbox):
    for _ in range(5):
        ask_for_link(db, outbox, "anna@example.com")
    assert not ask_for_link(db, outbox, "anna@example.com")
    assert ask_for_link(db, outbox, "bo@example.com")


def test_the_limit_lifts_after_an_hour(db, outbox):
    for _ in range(5):
        ask_for_link(db, outbox)
    assert not ask_for_link(db, outbox, now=NOW + timedelta(minutes=59))
    assert ask_for_link(db, outbox, now=NOW + timedelta(hours=1, minutes=1))


def test_there_is_also_a_limit_for_all_emails_together(db, outbox, monkeypatch):
    monkeypatch.setattr(auth_service, "MAX_LINKS_PER_HOUR", 3)
    results = [ask_for_link(db, outbox, f"user{i}@example.com") for i in range(5)]
    assert results == [True, True, True, False, False]


# --- Using a link ----------------------------------------------------------------------


def sign_in(db, outbox, now=NOW):
    return auth_service.sign_in_with_login_link(db, outbox.last_token, now)


def test_a_valid_link_creates_the_user_and_a_session(db, outbox):
    ask_for_link(db, outbox)
    result = sign_in(db, outbox)

    assert result.user.email == "anna@example.com"
    assert count(db, User) == 1
    used = db.scalars(select(LoginToken)).one()
    assert used.used_at == NOW
    assert result.session.user_id == result.user.id


def test_a_link_works_only_once(db, outbox):
    ask_for_link(db, outbox)
    sign_in(db, outbox)
    with pytest.raises(InvalidLoginLink):
        sign_in(db, outbox, now=NOW + timedelta(seconds=1))
    assert count(db, UserSession) == 1  # the second attempt made no session


def test_an_expired_link_is_refused(db, outbox):
    ask_for_link(db, outbox)
    with pytest.raises(InvalidLoginLink):
        sign_in(db, outbox, now=NOW + timedelta(minutes=15, seconds=1))
    assert count(db, User) == 0


def test_a_link_is_still_valid_just_before_it_expires(db, outbox):
    ask_for_link(db, outbox)
    sign_in(db, outbox, now=NOW + timedelta(minutes=14, seconds=59))


def test_a_wrong_or_changed_token_is_refused(db, outbox):
    ask_for_link(db, outbox)
    real = outbox.last_token
    for wrong in ["", "nonsense", real[:-1], real + "x", real.upper(), hash_token(real)]:
        with pytest.raises(InvalidLoginLink):
            auth_service.sign_in_with_login_link(db, wrong, NOW)
    assert count(db, User) == 0
    # ...and the real one still works, so the failed attempts did not use it up.
    auth_service.sign_in_with_login_link(db, real, NOW)


def test_the_same_email_is_always_the_same_account(db, outbox):
    ask_for_link(db, outbox, "anna@example.com")
    first = sign_in(db, outbox)
    ask_for_link(db, outbox, "anna@example.com", now=NOW + timedelta(days=1))
    second = sign_in(db, outbox, now=NOW + timedelta(days=1))

    assert first.user.id == second.user.id
    assert count(db, User) == 1
    assert first.session.id != second.session.id  # but each login is a new session


def test_a_user_that_already_exists_is_found_not_duplicated(db, outbox):
    existing = User(email="anna@example.com", name="Anna")
    db.add(existing)
    db.flush()
    ask_for_link(db, outbox)
    result = sign_in(db, outbox)
    assert result.user.id == existing.id
    assert result.user.name == "Anna"
    assert count(db, User) == 1


# --- Sessions --------------------------------------------------------------------------


def test_the_session_token_is_stored_hashed(db, outbox):
    ask_for_link(db, outbox)
    result = sign_in(db, outbox)
    stored = db.scalars(select(UserSession)).one()

    assert stored.token_hash == hash_token(result.session_token)
    assert result.session_token not in (stored.token_hash, stored.csrf_token)
    assert len(stored.token_hash) == 64
    # Looking it up with the hash instead of the token must not work:
    assert auth_service.find_session(db, stored.token_hash, NOW) is None
    assert auth_service.find_session(db, result.session_token, NOW) is not None


def test_a_session_lasts_thirty_days_from_login(db, outbox):
    ask_for_link(db, outbox)
    result = sign_in(db, outbox)
    assert result.session.expires_at == NOW + timedelta(days=30)

    last_moment = NOW + timedelta(days=30) - timedelta(seconds=1)
    assert auth_service.find_session(db, result.session_token, last_moment) is not None
    after = NOW + timedelta(days=30, seconds=1)
    assert auth_service.find_session(db, result.session_token, after) is None


def test_using_a_session_does_not_extend_it(db, outbox):
    ask_for_link(db, outbox)
    result = sign_in(db, outbox)
    auth_service.find_session(db, result.session_token, NOW + timedelta(days=20))
    assert result.session.expires_at == NOW + timedelta(days=30)


def test_an_unknown_session_token_finds_nothing(db):
    assert auth_service.find_session(db, "not-a-real-token", NOW) is None


def test_each_session_has_its_own_csrf_value(db, outbox):
    ask_for_link(db, outbox)
    first = sign_in(db, outbox)
    ask_for_link(db, outbox)
    second = sign_in(db, outbox)
    assert first.session.csrf_token != second.session.csrf_token
    assert first.session_token != second.session_token


def test_ending_a_session_removes_it(db, outbox):
    ask_for_link(db, outbox)
    result = sign_in(db, outbox)
    auth_service.end_session(db, result.session)
    assert auth_service.find_session(db, result.session_token, NOW) is None
    assert count(db, UserSession) == 0


def test_old_sessions_and_links_are_cleaned_up_at_login(db, outbox):
    ask_for_link(db, outbox, "old@example.com")
    old_session_id = sign_in(db, outbox).session.id
    ask_for_link(db, outbox, "new@example.com", now=NOW + timedelta(days=40))
    sign_in(db, outbox, now=NOW + timedelta(days=40))

    remaining = db.scalars(select(UserSession.id)).all()
    assert old_session_id not in remaining
    assert len(remaining) == 1
    # The old login link row is gone too (expired more than a day ago):
    assert db.scalar(select(func.count()).where(LoginToken.email == "old@example.com")) == 0
