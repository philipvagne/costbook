"""M3.1a: the invoice tables. The DATABASE must refuse bad rows, whatever the code does.

CHECK constraints are not compared by `alembic check`, so every rule here has a behaviour test.
"""

import uuid
from datetime import date
from decimal import Decimal

import pytest
from alembic import command
from sqlalchemy import inspect, text

from app.models import Invoice, InvoiceLine
from app.tenancy import VenueChangeError
from tests.test_ingredient_tables import (
    make_ingredient,
    make_price,
    price_values,
    refuses,
)
from tests.test_models import alembic_config, make_user, make_venue

INVOICE_TABLES = {"invoices", "invoice_lines"}


def make_invoice(db, venue, **changes) -> Invoice:
    values = {
        "venue_id": venue.id,
        "supplier_name": "Dryckesgrossisten AB",
        "invoice_number": "2026-0042",
        "invoice_date": date(2026, 11, 3),
        "total_ex_moms": Decimal("1000.0000"),
    }
    values.update(changes)
    invoice = Invoice(**values)
    db.add(invoice)
    db.flush()
    return invoice


def line_values(venue, invoice, position=1, **changes) -> dict:
    """A good ingredient line unless changed. `ingredient_id` is filled in by the caller."""
    values = {
        "venue_id": venue.id,
        "invoice_id": invoice.id,
        "position": position,
        "kind": "ingredient",
        "text": "ABSOLUT VODKA 6 x 70 cl",
        "packs": 6,
        "pack_size": Decimal("70.0000"),
        "pack_unit": "cl",
        "line_total": Decimal("1200.0000"),
    }
    values.update(changes)
    return values


def make_line(db, venue, invoice, position=1, **changes) -> InvoiceLine:
    row = InvoiceLine(**line_values(venue, invoice, position, **changes))
    db.add(row)
    db.flush()
    return row


def ingredient_line(db, venue, invoice, ingredient, position=1, **changes) -> InvoiceLine:
    return make_line(db, venue, invoice, position, ingredient_id=ingredient.id, **changes)


NO_AMOUNTS = {"packs": None, "pack_size": None, "pack_unit": None}


def other_line(db, venue, invoice, position=2, kind="pant", total="-50.0000", **changes):
    """A line with no ingredient and (unless `changes` gives some) no amounts."""
    values = {"kind": kind, "text": "Pant", "line_total": Decimal(total), **NO_AMOUNTS, **changes}
    return make_line(db, venue, invoice, position, **values)


# --- The migration ------------------------------------------------------------------------


def test_the_migration_made_the_tables_and_can_be_undone_and_redone(test_engine):
    config = alembic_config(str(test_engine.url.render_as_string(hide_password=False)))
    assert INVOICE_TABLES <= set(inspect(test_engine).get_table_names())
    columns = {c["name"] for c in inspect(test_engine).get_columns("ingredient_prices")}
    assert "invoice_line_id" in columns
    try:
        command.downgrade(config, "0004")
        assert INVOICE_TABLES.isdisjoint(inspect(test_engine).get_table_names())
        columns = {c["name"] for c in inspect(test_engine).get_columns("ingredient_prices")}
        assert "invoice_line_id" not in columns
    finally:
        command.upgrade(config, "head")
    assert INVOICE_TABLES <= set(inspect(test_engine).get_table_names())


# --- Invoice headers ----------------------------------------------------------------------


def test_the_supplier_is_cleaned_and_its_key_follows(db):
    invoice = make_invoice(db, make_venue(db), supplier_name="  Åhlens   DRYCK ")
    assert invoice.supplier_name == "Åhlens DRYCK"
    assert invoice.supplier_key == "åhlens dryck"


def test_the_number_is_cleaned_and_its_key_follows_and_none_stays_none(db):
    venue = make_venue(db)
    invoice = make_invoice(db, venue, invoice_number=" ab-0042 ")
    assert (invoice.invoice_number, invoice.invoice_number_key) == ("ab-0042", "ab-0042")
    invoice.invoice_number = None
    db.flush()
    assert invoice.invoice_number_key is None


@pytest.mark.parametrize(
    ("change", "rule"),
    [
        ({"supplier_name": "   "}, "supplier_key_not_blank"),
        ({"supplier_name": "x" * 101}, "supplier_valid"),
        ({"invoice_number": "   "}, "number_valid"),
        ({"invoice_number": "9" * 51}, "number_valid"),
        ({"invoice_date": date(1999, 12, 31)}, "date_not_ancient"),
        ({"total_ex_moms": Decimal("-0.01")}, "total_not_negative"),
        ({"moms_total": Decimal("-1")}, "moms_not_negative"),
        ({"total_to_pay": Decimal("-1")}, "to_pay_not_negative"),
        ({"rounding": Decimal("1")}, "rounding_small"),
        ({"rounding": Decimal("-1.5")}, "rounding_small"),
    ],
)
def test_the_database_refuses_bad_invoice_values(db, change, rule):
    venue = make_venue(db)
    refuses(db, lambda: make_invoice(db, venue, **change), because=f"ck_invoices_{rule}")


def test_good_edge_values_are_accepted(db):
    venue = make_venue(db)
    make_invoice(
        db,
        venue,
        invoice_number=None,
        invoice_date=date(2000, 1, 1),
        total_ex_moms=Decimal("0"),
        moms_total=Decimal("0"),
        rounding=Decimal("-0.5"),
        total_to_pay=Decimal("0"),
    )


def test_a_number_without_its_key_is_refused(db):
    venue = make_venue(db)
    refuses(
        db,
        lambda: make_invoice(db, venue, invoice_number="1", invoice_number_key=None),
        because="ck_invoices_number_and_key_together",
    )


def test_the_same_invoice_twice_is_refused_in_one_venue(db):
    venue = make_venue(db)
    make_invoice(db, venue, supplier_name="Åhlens", invoice_number="A-1")
    refuses(
        db,
        lambda: make_invoice(db, venue, supplier_name="ÅHLENS ", invoice_number=" a-1"),
        because="uq_invoices_venue_id_supplier_key_number_key",
    )


def test_the_same_number_is_fine_for_another_supplier_another_venue_or_no_number(db):
    a, b = make_venue(db, "A"), make_venue(db, "B")
    make_invoice(db, a, supplier_name="One", invoice_number="1")
    make_invoice(db, a, supplier_name="Two", invoice_number="1")
    make_invoice(db, b, supplier_name="One", invoice_number="1")
    make_invoice(db, a, supplier_name="One", invoice_number=None)
    make_invoice(db, a, supplier_name="One", invoice_number=None)


def test_a_deleted_invoice_frees_its_number(db):
    venue = make_venue(db)
    first = make_invoice(db, venue, invoice_number="1")
    db.execute(text("UPDATE invoices SET deleted_at = now() WHERE id = :i"), {"i": first.id})
    make_invoice(db, venue, invoice_number="1")


def test_venue_id_cannot_move_a_saved_invoice(db):
    a, b = make_venue(db, "A"), make_venue(db, "B")
    invoice = make_invoice(db, a)
    invoice.venue_id = b.id
    with pytest.raises(VenueChangeError):
        with db.begin_nested():
            db.flush()
    db.rollback()


# --- Invoice lines: what each kind may carry ----------------------------------------------


def test_good_lines_of_every_kind_are_accepted(db):
    venue = make_venue(db)
    invoice = make_invoice(db, venue)
    ingredient = make_ingredient(db, venue)
    product = ingredient_line(db, venue, invoice, ingredient, 1, moms_rate=Decimal("25"))
    other_line(db, venue, invoice, 2, "pant", "-50")  # returned pant: negative is fine
    other_line(db, venue, invoice, 3, "pant", "96.0000")
    other_line(db, venue, invoice, 4, "freight", "120.0000")
    other_line(db, venue, invoice, 5, "other", "0.3000")
    other_line(db, venue, invoice, 6, "discount", "-15.0000", applies_to_line_id=product.id)
    other_line(db, venue, invoice, 7, "discount", "-100.0000")  # not attached: fine
    # Pant or freight may also carry amounts if they were read (kept, never used for a price).
    other_line(db, venue, invoice, 8, "pant", "96.0000", packs=24, pack_size=Decimal("1"),
               pack_unit="piece")  # fmt: skip
    # The unit price table is the same one prices use; moms rate edges are fine.
    other_line(db, venue, invoice, 9, "other", "1.0000", moms_rate=Decimal("0"))
    other_line(db, venue, invoice, 10, "other", "1.0000", moms_rate=Decimal("100"))


@pytest.mark.parametrize(
    ("change", "rule"),
    [
        ({"position": 0}, "position_positive"),
        ({"text": "   "}, "text_valid"),
        ({"text": "x" * 201}, "text_valid"),
        ({"moms_rate": Decimal("-1")}, "moms_rate_valid"),
        ({"moms_rate": Decimal("100.01")}, "moms_rate_valid"),
        ({"packs": None}, "amounts_together"),
        ({"pack_size": None}, "amounts_together"),
        ({"pack_unit": None}, "amounts_together"),
        ({"packs": 0}, "amounts_positive"),
        ({"pack_size": Decimal("0")}, "amounts_positive"),
        ({"pack_unit": "oz"}, "pack_unit_valid"),
        ({"line_total": Decimal("0")}, "total_sign_by_kind"),
        ({"line_total": Decimal("-1")}, "total_sign_by_kind"),
    ],
)
def test_the_database_refuses_bad_ingredient_line_values(db, change, rule):
    venue = make_venue(db)
    invoice = make_invoice(db, venue)
    ingredient = make_ingredient(db, venue)
    refuses(
        db,
        lambda: ingredient_line(db, venue, invoice, ingredient, **change),
        because=f"ck_invoice_lines_{rule}",
    )


def test_an_unknown_kind_is_refused(db):
    venue = make_venue(db)
    invoice = make_invoice(db, venue)
    refuses(
        db,
        lambda: other_line(db, venue, invoice, 1, kind="credit_note", total="5"),
        because="ck_invoice_lines_kind_valid",
    )


def test_an_ingredient_line_needs_an_ingredient(db):
    venue = make_venue(db)
    invoice = make_invoice(db, venue)
    refuses(
        db, lambda: make_line(db, venue, invoice), because="ck_invoice_lines_ingredient_iff_kind"
    )


def test_an_ingredient_line_needs_its_amounts(db):
    venue = make_venue(db)
    invoice = make_invoice(db, venue)
    ingredient = make_ingredient(db, venue)
    refuses(
        db,
        lambda: ingredient_line(db, venue, invoice, ingredient, **NO_AMOUNTS),
        because="ck_invoice_lines_ingredient_has_amounts",
    )


@pytest.mark.parametrize("kind", ["pant", "freight", "discount", "other"])
def test_only_an_ingredient_line_can_point_at_an_ingredient(db, kind):
    venue = make_venue(db)
    invoice = make_invoice(db, venue)
    ingredient = make_ingredient(db, venue)
    total = "-5.0000" if kind == "discount" else "5.0000"
    refuses(
        db,
        lambda: other_line(db, venue, invoice, 1, kind, total, ingredient_id=ingredient.id),
        because="ck_invoice_lines_ingredient_iff_kind",
    )


@pytest.mark.parametrize(
    ("kind", "total"),
    [
        ("discount", "0"),
        ("discount", "15"),  # a discount takes money off: it must be negative
        ("pant", "0"),
        ("freight", "0"),
        ("other", "0"),
    ],
)
def test_the_sign_of_the_total_follows_the_kind(db, kind, total):
    venue = make_venue(db)
    invoice = make_invoice(db, venue)
    refuses(
        db,
        lambda: other_line(db, venue, invoice, 1, kind, total),
        because="ck_invoice_lines_total_sign_by_kind",
    )


def test_a_discount_carries_no_amounts(db):
    venue = make_venue(db)
    invoice = make_invoice(db, venue)
    refuses(
        db,
        lambda: make_line(
            db, venue, invoice, kind="discount", line_total=Decimal("-5"), text="Rabatt"
        ),
        because="ck_invoice_lines_total_sign_by_kind",
    )


def test_a_position_is_used_once_per_invoice(db):
    venue = make_venue(db)
    invoice, second = make_invoice(db, venue), make_invoice(db, venue, invoice_number="2")
    other_line(db, venue, invoice, 1)
    other_line(db, venue, second, 1)  # another invoice: fine
    refuses(
        db,
        lambda: other_line(db, venue, invoice, 1),
        because="uq_invoice_lines_invoice_id_position",
    )


# --- Attaching a discount to a product line -----------------------------------------------


def test_only_a_discount_or_pant_line_can_be_attached(db):
    venue = make_venue(db)
    invoice = make_invoice(db, venue)
    product = ingredient_line(db, venue, invoice, make_ingredient(db, venue), 1)
    other_line(db, venue, invoice, 2, "pant", "96", applies_to_line_id=product.id)  # fine
    for position, kind, total in [(3, "freight", "5"), (4, "other", "5")]:
        refuses(
            db,
            lambda position=position, kind=kind, total=total: other_line(
                db, venue, invoice, position, kind, total, applies_to_line_id=product.id
            ),
            because="ck_invoice_lines_applies_to_discount_or_pant",
        )
    second = make_ingredient(db, venue, "Rom")
    refuses(
        db,
        lambda: ingredient_line(
            db, venue, invoice, second, 5,
            applies_to_line_id=product.id,
        ),
        because="ck_invoice_lines_applies_to_discount_or_pant",
    )  # fmt: skip


def test_an_unattached_pant_line_is_still_fine(db):
    venue = make_venue(db)
    invoice = make_invoice(db, venue)
    assert other_line(db, venue, invoice, 1, "pant", "-50").applies_to_line_id is None


def test_a_line_cannot_be_attached_to_itself(db):
    venue = make_venue(db)
    invoice = make_invoice(db, venue)
    own_id = uuid.uuid4()
    refuses(
        db,
        lambda: other_line(db, venue, invoice, 1, "discount", "-5", id=own_id,
                           applies_to_line_id=own_id),
        because="ck_invoice_lines_applies_to_discount_or_pant",
    )  # fmt: skip


# --- Prices that come from an invoice -----------------------------------------------------


def test_a_price_from_an_invoice_line_is_accepted_and_a_line_has_one_price(db):
    venue = make_venue(db)
    invoice = make_invoice(db, venue)
    ingredient = make_ingredient(db, venue)
    line = ingredient_line(db, venue, invoice, ingredient)
    price = make_price(db, venue, ingredient, source="invoice", invoice_line_id=line.id)
    assert price.invoice_line_id == line.id
    refuses(
        db,
        lambda: make_price(db, venue, ingredient, source="invoice", invoice_line_id=line.id),
        because="uq_ingredient_prices_invoice_line_id",
    )


def test_a_price_from_an_invoice_must_name_its_line(db):
    venue = make_venue(db)
    ingredient = make_ingredient(db, venue)
    refuses(
        db,
        lambda: make_price(db, venue, ingredient, source="invoice"),
        because="ck_ingredient_prices_invoice_line_iff_invoice",
    )


def test_a_manual_price_cannot_name_an_invoice_line(db):
    venue = make_venue(db)
    invoice = make_invoice(db, venue)
    ingredient = make_ingredient(db, venue)
    line = ingredient_line(db, venue, invoice, ingredient)
    refuses(
        db,
        lambda: make_price(db, venue, ingredient, invoice_line_id=line.id),
        because="ck_ingredient_prices_invoice_line_iff_invoice",
    )


def test_many_manual_prices_are_still_fine(db):
    """invoice_line_id is NULL on all of them; NULLs are never duplicates."""
    venue = make_venue(db)
    ingredient = make_ingredient(db, venue)
    for day in (1, 2, 3):
        make_price(db, venue, ingredient, effective_on=date(2026, 1, day))


# --- Cross-venue pointers are refused by the database -------------------------------------
# One test per reference, including every column on the allow-list in
# tests/test_venue_reference_guard.py: with the pointer SET, a row in venue A must not be
# able to point into venue B.


def test_a_line_cannot_belong_to_an_invoice_of_another_venue(db):
    a, b = make_venue(db, "A"), make_venue(db, "B")
    invoice_of_b = make_invoice(db, b)
    refuses(
        db,
        lambda: other_line(db, a, invoice_of_b, 1),
        because="fk_invoice_lines_venue_id_invoices",
    )


def test_a_line_cannot_point_at_an_ingredient_of_another_venue(db):  # allow-list: ingredient_id
    a, b = make_venue(db, "A"), make_venue(db, "B")
    invoice = make_invoice(db, a)
    ingredient_of_b = make_ingredient(db, b)
    refuses(
        db,
        lambda: ingredient_line(db, a, invoice, ingredient_of_b),
        because="fk_invoice_lines_venue_id_ingredients",
    )


def test_a_pant_line_cannot_be_attached_to_a_line_of_another_venue(db):  # allow-list: applies_to
    a, b = make_venue(db, "A"), make_venue(db, "B")
    product_of_b = ingredient_line(
        db, b, make_invoice(db, b, invoice_number="1"), make_ingredient(db, b), 1
    )
    invoice_of_a = make_invoice(db, a)
    refuses(
        db,
        lambda: other_line(db, a, invoice_of_a, 1, "pant", "5", applies_to_line_id=product_of_b.id),
        because="fk_invoice_lines_venue_id_applies_to",
    )


def test_a_discount_cannot_be_attached_to_a_line_of_another_venue(db):  # allow-list: applies_to
    a, b = make_venue(db, "A"), make_venue(db, "B")
    invoice_of_a, invoice_of_b = make_invoice(db, a), make_invoice(db, b)
    product_of_b = ingredient_line(db, b, invoice_of_b, make_ingredient(db, b))
    refuses(
        db,
        lambda: other_line(
            db, a, invoice_of_a, 1, "discount", "-5", applies_to_line_id=product_of_b.id
        ),
        because="fk_invoice_lines_venue_id_applies_to",
    )


def test_a_price_cannot_point_at_an_invoice_line_of_another_venue(
    db,
):  # allow-list: invoice_line_id
    a, b = make_venue(db, "A"), make_venue(db, "B")
    ingredient_of_a = make_ingredient(db, a)
    ingredient_of_b = make_ingredient(db, b)
    line_of_b = ingredient_line(db, b, make_invoice(db, b), ingredient_of_b)
    refuses(
        db,
        lambda: make_price(db, a, ingredient_of_a, source="invoice", invoice_line_id=line_of_b.id),
        because="fk_ingredient_prices_venue_id_invoice_lines",
    )


def test_the_same_pointers_are_fine_inside_one_venue(db):
    venue = make_venue(db)
    ingredient = make_ingredient(db, venue)
    invoice = make_invoice(db, venue)
    product = ingredient_line(db, venue, invoice, ingredient, 1)
    other_line(db, venue, invoice, 2, "discount", "-5", applies_to_line_id=product.id)
    make_price(db, venue, ingredient, source="invoice", invoice_line_id=product.id)


# --- Deletes ------------------------------------------------------------------------------


def test_an_ingredient_used_by_an_invoice_line_cannot_be_deleted(db):
    venue = make_venue(db)
    ingredient = make_ingredient(db, venue)
    ingredient_line(db, venue, make_invoice(db, venue), ingredient)
    refuses(
        db, lambda: db.execute(text("DELETE FROM ingredients WHERE id = :i"), {"i": ingredient.id})
    )


def test_an_invoice_with_lines_cannot_be_deleted_by_itself(db):
    """Invoices are soft-deleted (deleted_at); a hard delete is refused while lines exist."""
    venue = make_venue(db)
    invoice = make_invoice(db, venue)
    other_line(db, venue, invoice, 1)
    refuses(db, lambda: db.execute(text("DELETE FROM invoices WHERE id = :i"), {"i": invoice.id}))


def test_deleting_a_venue_removes_all_of_its_invoice_data(db):
    venue = make_venue(db)
    ingredient = make_ingredient(db, venue)
    invoice = make_invoice(db, venue)
    product = ingredient_line(db, venue, invoice, ingredient, 1)
    other_line(db, venue, invoice, 2, "discount", "-5", applies_to_line_id=product.id)
    make_price(db, venue, ingredient, source="invoice", invoice_line_id=product.id)
    db.execute(text("DELETE FROM venues WHERE id = :v"), {"v": venue.id})
    for table in ("invoices", "invoice_lines", "ingredient_prices", "ingredients"):
        count = db.execute(text(f"SELECT count(*) FROM {table}")).scalar()  # noqa: S608
        assert count == 0, table


def test_deleting_the_creator_keeps_the_invoice(db):
    venue = make_venue(db)
    user = make_user(db)
    invoice = make_invoice(db, venue, created_by=user.id)
    db.execute(text("DELETE FROM users WHERE id = :u"), {"u": user.id})
    db.expire(invoice)
    assert invoice.created_by is None


def test_price_values_helper_still_matches_the_table(db):
    """A guard for these tests themselves: price_values must stay a valid manual price."""
    venue = make_venue(db)
    make_price(db, venue, make_ingredient(db, venue))
    assert price_values(venue, make_ingredient(db, venue, "X"))["pack_unit"] == "cl"


# --- M3.4b: where an ingredient came from ---------------------------------------------------


def test_an_ingredient_is_manual_unless_an_invoice_made_it(db):
    venue = make_venue(db)
    assert make_ingredient(db, venue).source == "manual"
    invoice = make_invoice(db, venue)
    made = make_ingredient(db, venue, name="Sirap")
    made.source, made.created_via_invoice_id = "invoice", invoice.id
    db.flush()


def test_the_database_refuses_an_unclear_ingredient_source(db):
    venue = make_venue(db)
    invoice = make_invoice(db, venue)
    refuses(
        db,
        lambda: make_ingredient(db, venue, name="A", source="gift"),
        because="ck_ingredients_source_valid",
    )
    refuses(  # an invoice ingredient must name its invoice ...
        db,
        lambda: make_ingredient(db, venue, name="B", source="invoice"),
        because="ck_ingredients_invoice_iff_source",
    )
    refuses(  # ... and a manual one must not
        db,
        lambda: make_ingredient(db, venue, name="C", created_via_invoice_id=invoice.id),
        because="ck_ingredients_invoice_iff_source",
    )


def test_an_ingredient_cannot_point_at_an_invoice_of_another_venue(
    db,
):  # allow-list: created_via_invoice_id
    a, b = make_venue(db, "A"), make_venue(db, "B")
    invoice_of_b = make_invoice(db, b)
    refuses(
        db,
        lambda: make_ingredient(
            db, a, name="Sirap", source="invoice", created_via_invoice_id=invoice_of_b.id
        ),
        because="fk_ingredients_venue_id_invoices",
    )


def test_an_invoice_that_made_an_ingredient_cannot_be_deleted_by_itself(db):
    venue = make_venue(db)
    invoice = make_invoice(db, venue)
    make_ingredient(db, venue, name="Sirap", source="invoice", created_via_invoice_id=invoice.id)
    refuses(db, lambda: db.execute(text("DELETE FROM invoices WHERE id = :i"), {"i": invoice.id}))


def test_deleting_a_venue_removes_invoices_lines_and_the_ingredients_they_made(db):
    """The invoice and the ingredient now point at each other's venue rows (ingredient -> invoice,
    line -> ingredient). One DELETE of the venue must still clear everything."""
    venue = make_venue(db)
    invoice = make_invoice(db, venue)
    made = make_ingredient(
        db, venue, name="Sirap", source="invoice", created_via_invoice_id=invoice.id
    )
    line = ingredient_line(db, venue, invoice, made, 1)
    make_price(db, venue, made, source="invoice", invoice_line_id=line.id)
    other = make_venue(db, "Other")
    make_ingredient(db, other, name="Stays")
    db.execute(text("DELETE FROM venues WHERE id = :v"), {"v": venue.id})
    for table in ("invoices", "invoice_lines", "ingredient_prices"):
        assert db.execute(text(f"SELECT count(*) FROM {table}")).scalar() == 0, table  # noqa: S608
    assert db.execute(text("SELECT name FROM ingredients")).scalars().all() == ["Stays"]
