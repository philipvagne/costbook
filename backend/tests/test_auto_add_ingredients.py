"""M3.4b: new ingredients made at Save, when the venue's setting is on."""

# ruff: noqa: F811  (the fixtures anna and bo are imported, then used as arguments)

import uuid

import pytest
from sqlalchemy import func, select

from app.models import Ingredient, IngredientPrice
from tests.helpers import csrf
from tests.ingredient_helpers import anna, bo, code  # noqa: F401
from tests.invoice_helpers import (
    check,
    confirm,
    discount_line,
    freight_line,
    ingredient_line,
    invoice,
    invoices_url,
    problems,
    row_counts,
)


def turn_on(venue, value=True):
    response = venue.client.put(
        f"/api/venues/{venue.id}/settings",
        json={"auto_add_ingredients": value},
        headers=csrf(venue.me),
    )
    assert response.status_code == 200, response.text


def new_line(name="Sirap", **changes) -> dict:
    """An ingredient line with no ingredient yet, only the name of one to make."""
    line = ingredient_line(None, text="Sirap 1l", pack_unit="l", packs="6", pack_size="1")
    line.pop("ingredient_id")
    line["new_ingredient_name"] = name
    return {**line, **changes}


def ingredients_of(db, venue) -> list[Ingredient]:
    db.expire_all()
    return list(db.scalars(select(Ingredient).where(Ingredient.venue_id == uuid.UUID(venue.id))))


@pytest.fixture
def on(anna):
    turn_on(anna)
    return anna


# --- The check shows what Save will make ---------------------------------------------------------


def test_check_lists_what_save_will_create_and_saves_nothing(on, db):
    before = row_counts(db)
    answer = check(on, invoice([new_line("Sirap"), new_line("Sirap", line_total="500")]))
    assert answer.status_code == 200, answer.text
    assert answer.json()["will_create"] == [
        {"name": "Sirap", "unit_family": "volume", "lines": [1, 2]}  # one ingredient, two lines
    ]
    assert row_counts(db) == before


def test_the_family_comes_from_the_unit_of_the_line(on):
    answer = check(
        on,
        invoice(
            [
                new_line("Mjöl", pack_unit="kg", pack_size="5", packs="2"),
                new_line("Ägg", pack_unit="piece", pack_size="1", packs="30"),
                new_line("Sirap", pack_unit="cl", pack_size="70", packs="6"),
            ]
        ),
    )
    families = {x["name"]: x["unit_family"] for x in answer.json()["will_create"]}
    assert families == {"Mjöl": "weight", "Ägg": "count", "Sirap": "volume"}


def test_a_name_that_exists_is_linked_not_listed_for_creation(on, db):
    existing = on.make("Läsk", "volume")
    answer = check(on, invoice([new_line("  LÄSK ")]))
    assert answer.json()["will_create"] == []
    saved = confirm(on, invoice([new_line("läsk")]))
    assert saved.status_code == 201, saved.text
    assert saved.json()["lines"][0]["ingredient"]["id"] == existing["id"]
    assert saved.json()["lines"][0]["ingredient"]["created_here"] is False
    assert len(ingredients_of(db, on)) == 1  # never a second one


def test_an_archived_name_is_refused_and_nothing_is_made(on, db):
    old = on.make("Sirap", "volume")
    on.patch(f"/{old['id']}", {"archived": True})
    before = row_counts(db)
    refused = confirm(on, invoice([new_line("sirap")]))
    assert problems(refused) == [(1, "new_ingredient_name", "ingredient_archived")]
    assert row_counts(db) == before


# --- Saving ---------------------------------------------------------------------------------------


def test_save_makes_the_ingredient_the_price_and_the_invoice_together(on, db):
    saved = confirm(on, invoice([new_line("Sirap")]))
    assert saved.status_code == 201, saved.text
    line = saved.json()["lines"][0]
    assert line["ingredient"]["name"] == "Sirap"
    assert line["ingredient"]["created_here"] is True
    assert line["price"] is not None  # the line makes its price as any ingredient line does
    [made] = ingredients_of(db, on)
    assert (made.name, made.unit_family, made.source) == ("Sirap", "volume", "invoice")
    assert str(made.created_via_invoice_id) == saved.json()["id"]
    assert db.scalar(select(func.count()).select_from(IngredientPrice)) == 1


def test_two_lines_with_the_same_new_name_make_one_ingredient(on, db):
    saved = confirm(on, invoice([new_line("Sirap"), new_line("sirap", line_total="500")]))
    assert saved.status_code == 201, saved.text
    ids = {x["ingredient"]["id"] for x in saved.json()["lines"]}
    assert len(ids) == 1
    assert len(ingredients_of(db, on)) == 1


def test_the_invoice_page_and_the_ingredient_page_both_know_the_origin(on):
    saved = confirm(on, invoice([new_line("Sirap")])).json()
    ingredient_id = saved["lines"][0]["ingredient"]["id"]
    detail = on.get(f"/{ingredient_id}").json()
    assert detail["made_from_invoice_id"] == saved["id"]
    # once the invoice is deleted there is nothing to open
    on.client.delete(invoices_url(on, f"/{saved['id']}"), headers=csrf(on.me))
    assert on.get(f"/{ingredient_id}").json()["made_from_invoice_id"] is None


def test_a_typed_ingredient_has_no_origin(on):
    made = on.make("Vodka", "volume")
    assert on.get(f"/{made['id']}").json()["made_from_invoice_id"] is None


def test_match_memory_remembers_the_text_for_the_new_ingredient(on, db):
    from app.models import MatchMemory

    confirm(on, invoice([new_line("Sirap", text="Sirap Eriks 1l")]))
    db.expire_all()
    [memory] = db.scalars(select(MatchMemory)).all()
    assert (memory.text_key, memory.kind) == ("sirap eriks 1l", "ingredient")
    assert memory.ingredient_id is not None


def test_a_failing_save_leaves_no_ingredient_behind(on, db):
    assert confirm(on, invoice([new_line("Sirap")])).status_code == 201
    before = row_counts(db)
    again = confirm(on, invoice([new_line("Honung")]))  # the same supplier and number
    assert (again.status_code, code(again)) == (409, "duplicate_invoice")
    assert row_counts(db) == before  # no "Honung" either
    assert [i.name for i in ingredients_of(db, on)] == ["Sirap"]


# --- Rules ------------------------------------------------------------------------------------


def test_with_the_setting_off_a_new_name_is_refused(anna, db):
    before = row_counts(db)
    refused = confirm(anna, invoice([new_line("Sirap")]))
    assert problems(refused) == [(1, "new_ingredient_name", "auto_add_off")]
    assert row_counts(db) == before
    assert problems(check(anna, invoice([new_line("Sirap")]))) == [
        (1, "new_ingredient_name", "auto_add_off")
    ]


def test_a_bad_name_or_unit_is_a_problem_on_its_line(on):
    got = problems(
        check(
            on,
            invoice(
                [
                    new_line("   "),
                    new_line("x" * 101),
                    new_line("Sirap", pack_unit="gallon"),
                ]
            ),
        )
    )
    assert got == [
        (1, "new_ingredient_name", "invalid_ingredient_name"),
        (2, "new_ingredient_name", "invalid_ingredient_name"),
        (3, "pack_unit", "unit_not_in_family"),
    ]


def test_the_same_new_name_with_units_of_two_families_is_a_problem(on):
    got = problems(
        check(on, invoice([new_line("Sirap"), new_line("Sirap", pack_unit="kg", pack_size="1")]))
    )
    assert got == [(2, "pack_unit", "unit_not_in_family")]


def test_an_id_and_a_new_name_together_are_refused(on):
    existing = on.make("Läsk", "volume")["id"]
    line = ingredient_line(existing, new_ingredient_name="Sirap")
    assert problems(check(on, invoice([line]))) == [
        (1, "new_ingredient_name", "ingredient_not_allowed")
    ]


def test_only_an_ingredient_line_may_name_a_new_ingredient(on):
    got = problems(
        check(
            on,
            invoice(
                [
                    new_line("Sirap"),
                    freight_line(new_ingredient_name="Frakt"),
                    discount_line(1, new_ingredient_name="Rabatt"),
                ]
            ),
        )
    )
    assert got == [
        (2, "new_ingredient_name", "ingredient_not_allowed"),
        (3, "new_ingredient_name", "ingredient_not_allowed"),
    ]


def test_at_most_30_new_ingredients_on_one_invoice(on, db):
    thirty = [new_line(f"Vara {n}", line_total="10") for n in range(30)]
    assert check(on, invoice(thirty)).status_code == 200
    thirty_one = [*thirty, new_line("Vara 30", line_total="10")]
    before = row_counts(db)
    got = problems(confirm(on, invoice(thirty_one)))
    assert got == [(None, "new_ingredient_name", "too_many_new_ingredients")]
    assert row_counts(db) == before
    # 31 LINES with 30 different names are fine: the limit counts ingredients, not lines
    repeated = [*thirty, new_line("Vara 0", line_total="10")]
    assert check(on, invoice(repeated)).status_code == 200


def test_a_second_venue_does_not_see_or_link_to_the_first_venues_names(anna, bo, db):
    turn_on(bo)
    anna.make("Sirap", "volume")
    saved = confirm(bo, invoice([new_line("Sirap")]))
    assert saved.status_code == 201, saved.text
    assert len(ingredients_of(db, anna)) == 1 and len(ingredients_of(db, bo)) == 1
    assert saved.json()["lines"][0]["ingredient"]["created_here"] is True


def test_the_setting_of_one_venue_does_not_switch_on_another(anna, bo):
    turn_on(anna)
    refused = confirm(bo, invoice([new_line("Sirap")]))
    assert problems(refused) == [(1, "new_ingredient_name", "auto_add_off")]
