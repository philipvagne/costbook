"""Tests for the M1.1 tables: the rules the database itself enforces."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import IntegrityError

from app.models import (
    LoginIdentity,
    LoginToken,
    Membership,
    User,
    UserSession,
    Venue,
)

NEW_TABLES = {
    "users",
    "login_identities",
    "login_tokens",
    "sessions",
    "venues",
    "memberships",
    "ingredients",
    "ingredient_prices",
}


def make_user(db, email="anna@example.com", name=None) -> User:
    user = User(email=email, name=name)
    db.add(user)
    db.flush()
    return user


def make_venue(db, name="Bar Test") -> Venue:
    venue = Venue(name=name)
    db.add(venue)
    db.flush()
    return venue


def in_one_hour() -> datetime:
    return datetime.now(UTC) + timedelta(hours=1)


# --- Migrations ---------------------------------------------------------------------------


def alembic_config(url: str) -> Config:
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", url)
    return config


def test_migration_created_the_tables(test_engine):
    assert NEW_TABLES <= set(inspect(test_engine).get_table_names())


def test_models_and_migrations_agree(test_engine):
    """`alembic check` fails if the tables, columns or indexes in the models differ from what
    the migrations build. Limit: it does NOT compare CHECK constraints, so those rules are
    protected only by the behaviour tests below (e.g. test_email_must_be_lowercase)."""
    command.check(alembic_config(str(test_engine.url.render_as_string(hide_password=False))))


def test_migration_can_be_undone_and_redone(test_engine):
    config = alembic_config(str(test_engine.url.render_as_string(hide_password=False)))
    try:
        command.downgrade(config, "0001")
        assert NEW_TABLES.isdisjoint(inspect(test_engine).get_table_names())
    finally:
        command.upgrade(config, "head")
    assert NEW_TABLES <= set(inspect(test_engine).get_table_names())


# --- Defaults -----------------------------------------------------------------------------


def test_new_rows_get_an_id_and_a_timestamp(db):
    user = make_user(db)
    db.refresh(user)
    assert user.id is not None
    assert user.created_at.tzinfo is not None  # stored with a time zone


def test_the_database_makes_an_id_itself_when_none_is_given(db):
    """Raw SQL skips the application's own id, so this proves gen_random_uuid() works."""
    new_id = db.execute(text("INSERT INTO venues (name) VALUES ('x') RETURNING id")).scalar_one()
    assert isinstance(new_id, uuid.UUID)
    assert new_id.version == 4  # random, not a counter


# --- users --------------------------------------------------------------------------------


def test_email_must_be_unique(db):
    make_user(db, "anna@example.com")
    with pytest.raises(IntegrityError):
        make_user(db, "anna@example.com")


def test_email_must_be_lowercase(db):
    """The same email in another case would otherwise become a second account."""
    with pytest.raises(IntegrityError):
        make_user(db, "Anna@Example.com")


# --- login_identities ---------------------------------------------------------------------


def test_one_google_account_cannot_belong_to_two_users(db):
    first, second = make_user(db, "a@example.com"), make_user(db, "b@example.com")
    db.add(LoginIdentity(user_id=first.id, provider="google", subject="sub-123"))
    db.flush()
    db.add(LoginIdentity(user_id=second.id, provider="google", subject="sub-123"))
    with pytest.raises(IntegrityError):
        db.flush()


def test_a_user_can_have_identities_from_different_providers(db):
    user = make_user(db)
    db.add(LoginIdentity(user_id=user.id, provider="google", subject="same"))
    db.add(LoginIdentity(user_id=user.id, provider="other", subject="same"))
    db.flush()


def test_identity_needs_an_existing_user(db):
    db.add(LoginIdentity(user_id=uuid.uuid4(), provider="google", subject="x"))
    with pytest.raises(IntegrityError):
        db.flush()


# --- login_tokens -------------------------------------------------------------------------


def test_login_token_hash_must_be_unique(db):
    db.add(LoginToken(email="a@example.com", token_hash="a" * 64, expires_at=in_one_hour()))
    db.flush()
    db.add(LoginToken(email="b@example.com", token_hash="a" * 64, expires_at=in_one_hour()))
    with pytest.raises(IntegrityError):
        db.flush()


def test_login_token_email_must_be_lowercase(db):
    db.add(LoginToken(email="Anna@Example.com", token_hash="e" * 64, expires_at=in_one_hour()))
    with pytest.raises(IntegrityError, match="ck_login_tokens_email_lowercase"):
        db.flush()


def test_login_token_starts_unused(db):
    token = LoginToken(email="a@example.com", token_hash="b" * 64, expires_at=in_one_hour())
    db.add(token)
    db.flush()
    assert token.used_at is None


# --- sessions -----------------------------------------------------------------------------


def test_session_token_hash_must_be_unique(db):
    user = make_user(db)
    for _ in range(2):
        db.add(
            UserSession(
                token_hash="c" * 64, csrf_token="csrf", user_id=user.id, expires_at=in_one_hour()
            )
        )
    with pytest.raises(IntegrityError):
        db.flush()


# --- venues and memberships ---------------------------------------------------------------


def test_venue_name_cannot_be_blank(db):
    with pytest.raises(IntegrityError):
        make_venue(db, "   ")


def test_a_user_cannot_be_a_member_of_the_same_venue_twice(db):
    user, venue = make_user(db), make_venue(db)
    db.add(Membership(user_id=user.id, venue_id=venue.id, role="owner"))
    db.flush()
    db.add(Membership(user_id=user.id, venue_id=venue.id, role="owner"))
    with pytest.raises(IntegrityError):
        db.flush()


def test_users_and_venues_can_be_many_to_many(db):
    anna, bo = make_user(db, "a@example.com"), make_user(db, "b@example.com")
    bar, cafe = make_venue(db, "Bar"), make_venue(db, "Café")
    for user, venue in [(anna, bar), (anna, cafe), (bo, bar)]:
        db.add(Membership(user_id=user.id, venue_id=venue.id, role="owner"))
    db.flush()
    anna_venues = db.scalars(select(Membership.venue_id).where(Membership.user_id == anna.id))
    assert set(anna_venues) == {bar.id, cafe.id}


def test_the_app_only_accepts_known_roles():
    """Checked in the application, wherever a Membership is made (only "owner" for now)."""
    Membership(user_id=uuid.uuid4(), venue_id=uuid.uuid4(), role="owner")  # fine
    with pytest.raises(ValueError, match="Unknown role"):
        Membership(user_id=uuid.uuid4(), venue_id=uuid.uuid4(), role="manager")
    membership = Membership(user_id=uuid.uuid4(), venue_id=uuid.uuid4(), role="owner")
    with pytest.raises(ValueError, match="Unknown role"):
        membership.role = "OWNER"  # also when changed later; case matters


def test_the_database_column_is_plain_text_so_new_roles_need_no_migration(db):
    user, venue = make_user(db), make_venue(db)
    db.execute(
        text("INSERT INTO memberships (user_id, venue_id, role) VALUES (:u, :v, 'future-role')"),
        {"u": user.id, "v": venue.id},
    )


# --- Deleting ------------------------------------------------------------------------------


def test_deleting_a_user_removes_their_sessions_identities_and_memberships(db):
    user, venue = make_user(db), make_venue(db)
    db.add(Membership(user_id=user.id, venue_id=venue.id, role="owner"))
    db.add(LoginIdentity(user_id=user.id, provider="google", subject="s"))
    db.add(
        UserSession(
            token_hash="d" * 64, csrf_token="csrf", user_id=user.id, expires_at=in_one_hour()
        )
    )
    db.flush()

    db.delete(user)
    db.flush()
    db.expire_all()

    assert db.scalars(select(Membership)).first() is None
    assert db.scalars(select(LoginIdentity)).first() is None
    assert db.scalars(select(UserSession)).first() is None
    assert db.get(Venue, venue.id) is not None  # the venue itself stays


def test_deleting_a_venue_removes_memberships_but_not_users(db):
    user, venue = make_user(db), make_venue(db)
    db.add(Membership(user_id=user.id, venue_id=venue.id, role="owner"))
    db.flush()

    db.delete(venue)
    db.flush()
    db.expire_all()

    assert db.scalars(select(Membership)).first() is None
    assert db.get(User, user.id) is not None
