"""The venue-scoping helper, tested against a pretend venue table (tests/probe.py)."""

import uuid

import pytest
from sqlalchemy import Column, Uuid
from sqlalchemy.orm import DeclarativeBase

from app.db import Base
from app.models import Membership, User, Venue
from app.tenancy import VenueChangeError, VenueOwned, VenueScope
from tests.probe import Note


@pytest.fixture
def probe_table(db):
    """Creates the pretend table for one test (removed again by the test's rollback)."""
    Note.__table__.create(bind=db.connection())
    db.commit()


def make_venue(db, name) -> Venue:
    venue = Venue(name=name)
    db.add(venue)
    db.flush()
    return venue


@pytest.fixture
def two_venues(db, probe_table):
    """Venue A and venue B, each with one note. Both notes are made by direct inserts that
    bypass the scope, which is how the 'other venue' data gets there."""
    a, b = make_venue(db, "A"), make_venue(db, "B")
    note_a = Note(venue_id=a.id, text="note in A")
    note_b = Note(venue_id=b.id, text="note in B")
    db.add_all([note_a, note_b])
    db.flush()
    return a, b, note_a, note_b


def scope_for(db, venue) -> VenueScope:
    return VenueScope(db, venue, role="owner")


# --- Reading ---------------------------------------------------------------------------


def test_get_returns_a_row_of_the_same_venue(db, two_venues):
    a, _, note_a, _ = two_venues
    assert scope_for(db, a).get(Note, note_a.id).text == "note in A"


def test_get_returns_nothing_for_a_row_of_another_venue(db, two_venues):
    a, b, note_a, note_b = two_venues
    assert scope_for(db, a).get(Note, note_b.id) is None  # B's note, asked for from A
    assert scope_for(db, b).get(Note, note_a.id) is None  # and the other way round


def test_get_returns_nothing_for_an_unknown_id(db, two_venues):
    a, *_ = two_venues
    assert scope_for(db, a).get(Note, uuid.uuid4()) is None


def test_list_only_shows_the_venues_own_rows(db, two_venues):
    a, b, *_ = two_venues
    assert [n.text for n in scope_for(db, a).list_rows(Note)] == ["note in A"]
    assert [n.text for n in scope_for(db, b).list_rows(Note)] == ["note in B"]


def test_list_with_extra_conditions_is_still_limited_to_the_venue(db, two_venues):
    """A condition that matches the other venue's row must not let it through."""
    a, *_ = two_venues
    assert scope_for(db, a).list_rows(Note, Note.text == "note in B") == []
    assert [n.text for n in scope_for(db, a).list_rows(Note, Note.text.like("note%"))] == [
        "note in A"
    ]


def test_list_can_be_ordered(db, two_venues):
    a, *_ = two_venues
    scope = scope_for(db, a)
    for text in ["b", "a", "c"]:
        scope.add(Note(text=text))
    db.flush()
    ordered = scope.list_rows(Note, Note.text.in_(["a", "b", "c"]), order_by=Note.text)
    assert [n.text for n in ordered] == ["a", "b", "c"]


# --- Writing ---------------------------------------------------------------------------


def test_add_puts_the_row_in_the_scopes_venue(db, two_venues):
    a, b, *_ = two_venues
    note = Note(text="new")  # no venue given
    scope_for(db, a).add(note)
    db.flush()
    assert note.venue_id == a.id
    assert "new" in [n.text for n in scope_for(db, a).list_rows(Note)]
    assert "new" not in [n.text for n in scope_for(db, b).list_rows(Note)]


def test_add_accepts_a_row_that_already_names_the_same_venue(db, two_venues):
    a, *_ = two_venues
    scope_for(db, a).add(Note(venue_id=a.id, text="same venue"))
    db.flush()


def test_add_refuses_a_row_that_names_another_venue(db, two_venues):
    a, b, *_ = two_venues
    with pytest.raises(ValueError, match="another venue"):
        scope_for(db, a).add(Note(venue_id=b.id, text="smuggled"))
    db.flush()
    assert "smuggled" not in [n.text for n in scope_for(db, b).list_rows(Note)]


# --- Only venue tables are accepted ----------------------------------------------------


def test_the_scope_refuses_tables_that_are_not_venue_data(db, two_venues):
    a, *_ = two_venues
    scope = scope_for(db, a)
    with pytest.raises(TypeError, match="not a venue table"):
        scope.get(User, uuid.uuid4())
    with pytest.raises(TypeError, match="not a venue table"):
        scope.list_rows(Venue)
    with pytest.raises(TypeError, match="not a venue table"):
        scope.add(User(email="x@example.com"))
    with pytest.raises(TypeError, match="not a venue table"):
        scope.list_rows("ingredients")


def test_the_scope_knows_its_venue_and_role(db, two_venues):
    a, *_ = two_venues
    scope = VenueScope(db, a, role="owner")
    assert scope.venue_id == a.id
    assert scope.role == "owner"


# --- Guard: every table with a venue_id must be a VenueOwned table ----------------------

# memberships has a venue_id, but it is the table that DECIDES who may enter a venue, so it
# is looked up by the gate and must not be fetched through a scope.
NOT_VENUE_DATA = {Membership}


def tables_with_venue_id_that_are_not_venue_owned(base) -> list[str]:
    """Names of tables that have a venue_id column but would escape the scoping helper."""
    return sorted(
        mapper.class_.__name__
        for mapper in base.registry.mappers
        if "venue_id" in mapper.columns
        and not issubclass(mapper.class_, VenueOwned)
        and mapper.class_ not in NOT_VENUE_DATA
    )


def test_every_app_table_with_a_venue_id_is_a_venue_owned_table():
    assert tables_with_venue_id_that_are_not_venue_owned(Base) == []


def test_the_guard_does_notice_a_table_that_forgot_the_marker():
    """Proves the guard above can fail (otherwise it could pass while checking nothing)."""

    class OtherBase(DeclarativeBase):  # separate, so the app's own tables are not touched
        pass

    class Forgetful(OtherBase):  # has a venue_id, but forgot to inherit VenueOwned
        __tablename__ = "forgetful"
        id = Column(Uuid, primary_key=True)
        venue_id = Column(Uuid)

    class Careful(VenueOwned, OtherBase):
        __tablename__ = "careful"
        id = Column(Uuid, primary_key=True)

    assert tables_with_venue_id_that_are_not_venue_owned(OtherBase) == ["Forgetful"]


# --- A row never moves to another venue ----------------------------------------------------


def test_a_saved_row_cannot_be_moved_to_another_venue(db, two_venues):
    a, b, note_a, _ = two_venues
    note_a.venue_id = b.id
    with pytest.raises(VenueChangeError):
        db.flush()
    db.rollback()


def test_a_move_is_refused_even_when_the_row_was_expired(db, two_venues):
    _, b, note_a, _ = two_venues
    db.expire(note_a)  # the old venue_id is no longer loaded
    note_a.venue_id = b.id
    with pytest.raises(VenueChangeError):
        db.flush()
    db.rollback()


def test_a_move_is_refused_right_after_a_commit(db, two_venues):
    """Real sessions expire every loaded row on commit, so this is the common case."""
    a, b, note_a, _ = two_venues
    scope_for(db, a).commit()
    note_a.venue_id = b.id
    with pytest.raises(VenueChangeError):
        db.flush()
    db.rollback()


def test_a_move_in_two_steps_is_refused(db, two_venues):
    a, b, note_a, _ = two_venues
    c = make_venue(db, "C")
    note_a.venue_id = b.id
    note_a.venue_id = c.id  # a -> b -> c within one flush
    with pytest.raises(VenueChangeError):
        db.flush()
    db.rollback()


def test_moving_away_and_back_is_not_a_move(db, two_venues):
    a, b, note_a, _ = two_venues
    note_a.venue_id = b.id
    note_a.venue_id = a.id  # a -> b -> a: nothing changed in the end
    db.flush()


def test_other_changes_to_a_saved_row_are_still_fine(db, two_venues):
    _, _, note_a, _ = two_venues
    note_a.text = "edited"
    db.flush()  # no error
    assert note_a.text == "edited"


def test_setting_the_same_venue_again_is_not_a_move(db, two_venues):
    a, _, note_a, _ = two_venues
    note_a.venue_id = a.id
    note_a.text = "same venue, new text"
    db.flush()


# --- Delete, commit, and a refused add --------------------------------------------------------


def test_delete_removes_a_row_of_the_same_venue(db, two_venues):
    a, _, note_a, _ = two_venues
    scope = scope_for(db, a)
    scope.delete(note_a)
    db.flush()
    assert scope.get(Note, note_a.id) is None


def test_delete_refuses_a_row_of_another_venue_and_deletes_nothing(db, two_venues):
    a, b, _, note_b = two_venues
    with pytest.raises(ValueError, match="another venue"):
        scope_for(db, a).delete(note_b)
    db.flush()
    assert scope_for(db, b).get(Note, note_b.id) is not None  # still there


def test_delete_refuses_tables_that_are_not_venue_data(db, two_venues):
    a, *_ = two_venues
    with pytest.raises(TypeError):
        scope_for(db, a).delete(a)  # a Venue is not venue data


def test_commit_keeps_what_was_added(db, two_venues):
    a, *_ = two_venues
    scope = scope_for(db, a)
    scope.add(Note(text="kept"))
    scope.commit()
    db.rollback()  # throws away anything not committed
    assert [n.text for n in scope.list_rows(Note, Note.text == "kept")] == ["kept"]


def test_without_commit_a_rollback_throws_the_add_away(db, two_venues):
    """The other half of the commit test: shows that test can fail."""
    a, *_ = two_venues
    scope = scope_for(db, a)
    scope.add(Note(text="not kept"))
    db.rollback()
    assert scope.list_rows(Note, Note.text == "not kept") == []


def test_a_refused_add_leaves_nothing_behind(db, two_venues):
    a, b, *_ = two_venues
    refused = Note(venue_id=b.id, text="sneaky")
    with pytest.raises(ValueError):
        scope_for(db, a).add(refused)
    assert refused not in db  # not even waiting in the session
    scope_for(db, a).commit()
    assert scope_for(db, a).list_rows(Note, Note.text == "sneaky") == []
    assert scope_for(db, b).list_rows(Note, Note.text == "sneaky") == []


# --- select / scalars (for lists that need more than list_rows) ---------------------------


def test_select_only_sees_the_venues_own_rows(db, two_venues):
    a, b, note_a, note_b = two_venues
    scope = scope_for(db, a)
    assert scope.scalars(scope.select(Note)) == [note_a]
    assert scope.scalars(scope.select(Note, Note.id == note_b.id)) == []  # B's id, asked in A


def test_select_refuses_tables_that_are_not_venue_tables(db):
    with pytest.raises(TypeError):
        scope_for(db, make_venue(db, "A")).select(Venue)


def test_the_gate_tells_the_scope_who_is_signed_in():
    user_id = uuid.uuid4()
    assert VenueScope(None, None, "owner", user_id).user_id == user_id  # type: ignore[arg-type]
