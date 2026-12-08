"""Guards for references between venue tables (decision 0012).

A table that points at another venue table must use a composite foreign key
(venue_id, id) -> (venue_id, id), so the database itself refuses a cross-venue reference.
"""

import uuid

import pytest
from sqlalchemy import (
    CheckConstraint,
    Column,
    ForeignKey,
    ForeignKeyConstraint,
    MetaData,
    Table,
    Uuid,
    text,
)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.db import Base
from app.tenancy import VenueOwned

# Pointers that may be empty, one entry per column: (table, column) -> (why it may be empty, the
# name of the CHECK constraint that says WHEN it is empty). Decision 0012 says a NULL switches
# the composite key off for that row. That is harmless for a pointer that is meant to point at
# nothing in some rows, as long as (1) venue_id is still NOT NULL, so a SET pointer is always
# checked, (2) a CHECK ties the pointer to its kind or source, and (3) a test proves that a set
# cross-venue pointer is refused (test_invoice_tables.py, one per entry).
# Limits: the guard checks that the CHECK mentions the column, not what it says (the behaviour
# tests in test_invoice_tables.py cover that), and it cannot see whether the cross-venue test
# exists: that is a review rule.
# To add an entry: write the CHECK, add the cross-venue test, and ask the developer first.
ALLOWED_NULLABLE_POINTERS = {
    ("invoice_lines", "ingredient_id"): (
        "only an ingredient line points at an ingredient",
        "ck_invoice_lines_ingredient_iff_kind",
    ),
    ("invoice_lines", "applies_to_line_id"): (
        "only a discount or pant line can be attached to a product line",
        "ck_invoice_lines_applies_to_discount_or_pant",
    ),
    ("match_memory", "ingredient_id"): (
        "only a remembered ingredient line points at an ingredient",
        "ck_match_memory_ingredient_iff_kind",
    ),
    ("ingredients", "created_via_invoice_id"): (
        "only an ingredient made from an invoice points at that invoice",
        "ck_ingredients_invoice_iff_source",
    ),
    ("import_batches", "invoice_id"): (
        "only an upload that a person confirmed points at the invoice it became",
        "ck_import_batches_invoice_only_when_confirmed",
    ),
    ("ingredient_prices", "invoice_line_id"): (
        "only a price that came from an invoice points at an invoice line",
        "ck_ingredient_prices_invoice_line_iff_invoice",
    ),
}


def venue_references_with_problems(base, allowed=ALLOWED_NULLABLE_POINTERS) -> list[str]:
    """Every foreign key from one VenueOwned table to another must:
    - point at the other table's venue_id AND id (in that pairing), and
    - use the referencing table's own venue_id as the source of the venue_id part, and
    - have a venue_id that can never be NULL, and
    - have an id column that can never be NULL, unless it is on the allow-list `allowed`
      (and every allow-list entry must still be true: the column exists, can be NULL, and its
      CHECK exists and mentions it).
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
                if not fk.parent.nullable:
                    continue
                if fk.parent.name == "venue_id":
                    problems.append(f"{name}.venue_id must be NOT NULL")
                elif (name, fk.parent.name) not in allowed:
                    problems.append(
                        f"{name}.{fk.parent.name} must be NOT NULL "
                        "(or be on ALLOWED_NULLABLE_POINTERS, with a CHECK and a cross-venue test)"
                    )
    problems += stale_allow_list_entries(base, owned, allowed)
    return problems


def stale_allow_list_entries(base, owned, allowed) -> list[str]:
    """An allow-list entry that is no longer true must not stay on the list."""
    problems = []
    for (table_name, column_name), (_why, check_name) in sorted(allowed.items()):
        table = base.metadata.tables.get(table_name) if table_name in owned else None
        if table is None or column_name not in table.c:
            problems.append(f"allow-list entry {table_name}.{column_name}: no such column")
            continue
        column = table.c[column_name]
        points_at_a_venue_table = any(
            column_name in fk.constraint.column_keys and fk.constraint.referred_table.name in owned
            for fk in table.foreign_keys
        )
        if not points_at_a_venue_table:
            problems.append(f"allow-list entry {table_name}.{column_name}: not a venue reference")
        if not column.nullable:
            problems.append(f"allow-list entry {table_name}.{column_name}: is NOT NULL, remove it")
        check = next((c for c in table.constraints if getattr(c, "name", None) == check_name), None)
        if check is None or column_name not in str(check.sqltext):
            problems.append(
                f"allow-list entry {table_name}.{column_name}: CHECK {check_name} missing"
            )
    return problems


def test_every_reference_between_real_venue_tables_is_composite():
    assert venue_references_with_problems(Base) == []


# --- Proof that the guard can fail ---------------------------------------------------------


def make_base_with_child(
    child_fk: ForeignKeyConstraint | None,
    plain_fk: bool,
    nullable: bool = False,
    check: CheckConstraint | None = None,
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
        __table_args__ = tuple(x for x in (child_fk, check) if x is not None)
        id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
        parent_id: Mapped[uuid.UUID] = mapped_column(
            *([ForeignKey("parent.id")] if plain_fk else []), nullable=nullable
        )

    return PretendBase


def test_the_guard_catches_a_plain_foreign_key():
    base = make_base_with_child(None, plain_fk=True)
    assert venue_references_with_problems(base, {}) == ["child -> parent"]


def test_the_guard_catches_a_composite_key_with_the_columns_swapped():
    swapped = ForeignKeyConstraint(["venue_id", "parent_id"], ["parent.id", "parent.venue_id"])
    base = make_base_with_child(swapped, plain_fk=False)
    assert venue_references_with_problems(base, {}) == ["child -> parent"]


def test_the_guard_catches_a_key_that_mentions_venue_id_but_not_as_a_pair():
    # venue_id is among the columns, but the child's venue_id is not tied to the parent's.
    odd = ForeignKeyConstraint(["parent_id", "id"], ["parent.id", "parent.venue_id"])
    base = make_base_with_child(odd, plain_fk=False)
    assert venue_references_with_problems(base, {}) == ["child -> parent"]


def test_the_guard_catches_a_reference_column_that_can_be_null():
    good_shape = ForeignKeyConstraint(["venue_id", "parent_id"], ["parent.venue_id", "parent.id"])
    base = make_base_with_child(good_shape, plain_fk=False, nullable=True)
    [problem] = venue_references_with_problems(base, {})
    assert problem.startswith("child.parent_id must be NOT NULL")


def test_the_guard_catches_a_nullable_venue_id_even_if_the_pointer_is_allowed():
    """venue_id must be NOT NULL everywhere; the allow-list is only for the other column."""

    class PretendBase(DeclarativeBase):
        metadata = MetaData()

    Table("venues", PretendBase.metadata, Column("id", Uuid, primary_key=True))

    class Parent(VenueOwned, PretendBase):
        __tablename__ = "parent"
        id: Mapped[uuid.UUID] = mapped_column(primary_key=True)

    class Child(VenueOwned, PretendBase):
        __tablename__ = "child"
        __table_args__ = (
            ForeignKeyConstraint(["venue_id", "parent_id"], ["parent.venue_id", "parent.id"]),
            CheckConstraint("parent_id IS NULL OR parent_id IS NOT NULL", name="ck_child_tied"),
        )
        id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
        parent_id: Mapped[uuid.UUID | None]

    Child.__table__.c.venue_id.nullable = True  # what a careless edit would do
    allowed = {("child", "parent_id"): ("test", "ck_child_tied")}
    assert "child.venue_id must be NOT NULL" in venue_references_with_problems(PretendBase, allowed)


def test_the_guard_accepts_the_right_composite_key():
    good = ForeignKeyConstraint(["venue_id", "parent_id"], ["parent.venue_id", "parent.id"])
    base = make_base_with_child(good, plain_fk=False)
    assert venue_references_with_problems(base, {}) == []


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


# --- The allow-list for pointers that may be empty (M3) --------------------------------------

GOOD_KEY = ForeignKeyConstraint(["venue_id", "parent_id"], ["parent.venue_id", "parent.id"])
TIED = ("why", "ck_child_tied")


def tied_check(sql="parent_id IS NULL OR id IS NOT NULL") -> CheckConstraint:
    return CheckConstraint(sql, name="ck_child_tied")


def optional_child(allowed, check=None, nullable=True):
    base = make_base_with_child(
        ForeignKeyConstraint(["venue_id", "parent_id"], ["parent.venue_id", "parent.id"]),
        plain_fk=False,
        nullable=nullable,
        check=check,
    )
    return venue_references_with_problems(base, allowed)


def test_a_nullable_pointer_on_the_list_with_its_check_is_accepted():
    assert optional_child({("child", "parent_id"): TIED}, check=tied_check()) == []


def test_a_nullable_pointer_that_is_not_on_the_list_is_caught():
    [problem] = optional_child({}, check=tied_check())
    assert problem.startswith("child.parent_id must be NOT NULL")


def test_a_nullable_pointer_next_to_a_different_list_entry_is_still_caught():
    other = {("other_table", "x_id"): TIED}
    problems = optional_child(other, check=tied_check())
    assert any(p.startswith("child.parent_id must be NOT NULL") for p in problems)


def test_a_list_entry_without_its_check_is_caught():
    assert optional_child({("child", "parent_id"): TIED}, check=None) == [
        "allow-list entry child.parent_id: CHECK ck_child_tied missing"
    ]


def test_a_list_entry_whose_check_does_not_mention_the_column_is_caught():
    problems = optional_child({("child", "parent_id"): TIED}, check=tied_check("id IS NOT NULL"))
    assert problems == ["allow-list entry child.parent_id: CHECK ck_child_tied missing"]


def test_a_list_entry_for_a_column_that_is_not_nullable_is_caught():
    problems = optional_child({("child", "parent_id"): TIED}, check=tied_check(), nullable=False)
    assert problems == ["allow-list entry child.parent_id: is NOT NULL, remove it"]


def test_a_list_entry_for_a_column_that_does_not_exist_is_caught():
    problems = optional_child(
        {("child", "parent_id"): TIED, ("child", "gone_id"): TIED}, check=tied_check()
    )
    assert problems == ["allow-list entry child.gone_id: no such column"]


def test_every_real_list_entry_is_a_nullable_venue_reference_with_its_check():
    """The real list, read on its own, so a stale entry is named clearly."""
    owned = {m.local_table.name for m in Base.registry.mappers if issubclass(m.class_, VenueOwned)}
    assert stale_allow_list_entries(Base, owned, ALLOWED_NULLABLE_POINTERS) == []
