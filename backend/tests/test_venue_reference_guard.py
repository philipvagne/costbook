"""Guards for references between venue tables (decision 0012).

A table that points at another venue table must use a composite foreign key
(venue_id, id) -> (venue_id, id), so the database itself refuses a cross-venue reference.
"""

import uuid

import pytest
from sqlalchemy import Column, ForeignKey, ForeignKeyConstraint, MetaData, Table, Uuid, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.db import Base
from app.tenancy import VenueOwned


def venue_references_with_problems(base) -> list[str]:
    """Every foreign key from one VenueOwned table to another must:
    - point at the other table's venue_id AND id (in that pairing), and
    - use the referencing table's own venue_id as the source of the venue_id part.
    A plain foreign key on id alone, or one that merely mentions venue_id somewhere, fails."""
    owned = {m.local_table.name for m in base.registry.mappers if issubclass(m.class_, VenueOwned)}
    problems = []
    for name in sorted(owned):
        table = base.metadata.tables[name]
        for constraint in table.foreign_key_constraints:
            if constraint.referred_table.name not in owned:
                continue
            pairs = {(fk.parent.name, fk.column.name) for fk in constraint.elements}
            others = pairs - {("venue_id", "venue_id")}
            exactly_the_composite_key = (
                len(constraint.elements) == 2
                and ("venue_id", "venue_id") in pairs
                and len(others) == 1
                and next(iter(others))[1] == "id"
            )
            if not exactly_the_composite_key:
                problems.append(f"{name} -> {constraint.referred_table.name}")
            # A NULL in any column of a composite key switches the check off for that row
            # (PostgreSQL's default), so a venue table could point at nothing-in-particular.
            for fk in constraint.elements:
                if fk.parent.nullable:
                    problems.append(f"{name}.{fk.parent.name} must be NOT NULL")
    return problems


def test_every_reference_between_real_venue_tables_is_composite():
    assert venue_references_with_problems(Base) == []


# --- Proof that the guard can fail ---------------------------------------------------------


def make_base_with_child(
    child_fk: ForeignKeyConstraint | None, plain_fk: bool, nullable: bool = False
):
    """A tiny pretend schema: Parent and Child, both VenueOwned, with the given foreign key."""

    class PretendBase(DeclarativeBase):
        metadata = MetaData()

    Table("venues", PretendBase.metadata, Column("id", Uuid, primary_key=True))

    class Parent(VenueOwned, PretendBase):
        __tablename__ = "parent"
        id: Mapped[uuid.UUID] = mapped_column(primary_key=True)

    class Child(VenueOwned, PretendBase):
        __tablename__ = "child"
        __table_args__ = (child_fk,) if child_fk is not None else ()
        id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
        parent_id: Mapped[uuid.UUID] = mapped_column(
            *([ForeignKey("parent.id")] if plain_fk else []), nullable=nullable
        )

    return PretendBase


def test_the_guard_catches_a_plain_foreign_key():
    base = make_base_with_child(None, plain_fk=True)
    assert venue_references_with_problems(base) == ["child -> parent"]


def test_the_guard_catches_a_composite_key_with_the_columns_swapped():
    swapped = ForeignKeyConstraint(["venue_id", "parent_id"], ["parent.id", "parent.venue_id"])
    base = make_base_with_child(swapped, plain_fk=False)
    assert venue_references_with_problems(base) == ["child -> parent"]


def test_the_guard_catches_a_key_that_mentions_venue_id_but_not_as_a_pair():
    # venue_id is among the columns, but the child's venue_id is not tied to the parent's.
    odd = ForeignKeyConstraint(["parent_id", "id"], ["parent.id", "parent.venue_id"])
    base = make_base_with_child(odd, plain_fk=False)
    assert venue_references_with_problems(base) == ["child -> parent"]


def test_the_guard_catches_a_reference_column_that_can_be_null():
    good_shape = ForeignKeyConstraint(["venue_id", "parent_id"], ["parent.venue_id", "parent.id"])
    base = make_base_with_child(good_shape, plain_fk=False, nullable=True)
    assert venue_references_with_problems(base) == ["child.parent_id must be NOT NULL"]


def test_the_guard_accepts_the_right_composite_key():
    good = ForeignKeyConstraint(["venue_id", "parent_id"], ["parent.venue_id", "parent.id"])
    base = make_base_with_child(good, plain_fk=False)
    assert venue_references_with_problems(base) == []


# --- The database really refuses a cross-venue reference -----------------------------------


def test_the_database_refuses_a_reference_into_another_venue(db):
    """The pattern, built for real in the test database (removed again by the rollback)."""
    from app.models import Venue

    a, b = Venue(name="A"), Venue(name="B")
    db.add_all([a, b])
    db.flush()
    db.execute(
        text(
            """
        CREATE TABLE ref_parent (
            venue_id uuid NOT NULL REFERENCES venues(id), id uuid NOT NULL,
            PRIMARY KEY (id), UNIQUE (venue_id, id));
        CREATE TABLE ref_child (
            venue_id uuid NOT NULL REFERENCES venues(id), id uuid NOT NULL PRIMARY KEY,
            parent_id uuid NOT NULL,
            FOREIGN KEY (venue_id, parent_id) REFERENCES ref_parent (venue_id, id));
        """
        )
    )
    parent_in_a = uuid.uuid4()
    db.execute(
        text("INSERT INTO ref_parent (venue_id, id) VALUES (:v, :i)"),
        {"v": a.id, "i": parent_in_a},
    )
    insert_child = text("INSERT INTO ref_child (venue_id, id, parent_id) VALUES (:v, :i, :p)")
    db.execute(insert_child, {"v": a.id, "i": uuid.uuid4(), "p": parent_in_a})  # same venue: fine
    with pytest.raises(IntegrityError):
        with db.begin_nested():
            db.execute(insert_child, {"v": b.id, "i": uuid.uuid4(), "p": parent_in_a})
