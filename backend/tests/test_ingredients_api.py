"""Creating and listing ingredients (M2.3)."""

# ruff: noqa: F811  (the fixtures anna and bo are imported, then used as arguments)

import pytest
from sqlalchemy import func, select

from app.models import Ingredient, IngredientPrice
from tests.helpers import csrf
from tests.ingredient_helpers import GOOD_PRICE, NOT_FOUND, anna, bo, code  # noqa: F401

# --- Creating -------------------------------------------------------------------------------


def test_create_an_ingredient_without_a_price(anna):
    response = anna.post(json={"name": "Vodka", "unit_family": "volume"})
    assert response.status_code == 201
    body = response.json()
    assert body["name"] == "Vodka"
    assert body["unit_family"] == "volume"
    assert body["archived"] is False
    assert body["current_price"] is None


def test_the_name_is_stored_cleaned(anna):
    assert anna.make("  Crème   fraîche ")["name"] == "Crème fraîche"


def test_create_with_a_first_price_and_the_cost_is_worked_out(anna):
    body = anna.make("Cola", first_price=GOOD_PRICE)
    price = body["current_price"]
    # 312.00 kr for 24 x 33 cl = 7 920 ml. 312 / 7920 = 0.039393939393..., rounded once to 10
    # decimals (worked out by hand, not by the function under test).
    assert price["cost_per_base_unit"] == "0.0393939394"
    assert price["shown"] == {"unit": "l", "exact": "39.3939394", "rounded": "39.39"}
    assert (price["price"], price["packs"], price["pack_size"], price["pack_unit"]) == (
        "312",
        "24",
        "33",
        "cl",
    )
    assert price["effective_on"] == "2026-06-01"


def test_the_stored_cost_is_the_hand_calculated_value(anna, db):
    """Not what the function says: what is in the database."""
    anna.make("Cola", first_price=GOOD_PRICE)
    anna.make(
        "Vodka",
        first_price={**GOOD_PRICE, "price": "250", "packs": "1", "pack_size": "70"},
    )  # 250 / (1 x 70 cl x 10) = 0.35714285714 -> 0.3571428571
    anna.make(
        "Lime",
        "count",
        {**GOOD_PRICE, "price": "30", "packs": "2", "pack_size": "6", "pack_unit": "piece"},
    )  # 30 / 12 = 2.5
    anna.make(
        "Flour",
        "weight",
        {**GOOD_PRICE, "price": "49,90", "packs": "1", "pack_size": "2", "pack_unit": "kg"},
    )  # 49.9 / 2000 = 0.02495
    costs = {
        r.ingredient.name: r.cost_per_base_unit for r in db.scalars(select(IngredientPrice)).all()
    }
    from decimal import Decimal as D

    assert costs == {
        "Cola": D("0.0393939394"),
        "Vodka": D("0.3571428571"),
        "Lime": D("2.5"),
        "Flour": D("0.02495"),
    }


def test_the_same_name_twice_is_a_conflict(anna):
    anna.make("Vodka")
    response = anna.post(json={"name": " VODKA ", "unit_family": "volume"})
    assert response.status_code == 409
    assert code(response) == "duplicate_ingredient_name"


def test_swedish_letters_are_the_same_name_in_any_case(anna):
    anna.make("Äpple", "count")
    assert code(anna.post(json={"name": "äpple", "unit_family": "count"})) == (
        "duplicate_ingredient_name"
    )


def test_another_venue_may_use_the_same_name(anna, bo):
    anna.make("Vodka")
    assert bo.make("Vodka")["name"] == "Vodka"


@pytest.mark.parametrize("name", ["", "   ", "x" * 101])
def test_bad_names(anna, name):
    response = anna.post(json={"name": name, "unit_family": "volume"})
    assert response.status_code == 422
    assert code(response) == "invalid_ingredient_name"


def test_a_name_of_exactly_100_characters_is_fine(anna):
    assert anna.make("x" * 100)["name"] == "x" * 100


def test_a_bad_first_price_saves_nothing(anna, db):
    response = anna.post(
        json={"name": "Cola", "unit_family": "volume", "first_price": {**GOOD_PRICE, "price": "0"}}
    )
    assert code(response) == "invalid_price"
    assert db.scalar(select(func.count()).select_from(Ingredient)) == 0


def test_the_name_is_checked_before_the_price(anna):
    response = anna.post(
        json={"name": "", "unit_family": "volume", "first_price": {**GOOD_PRICE, "price": "0"}}
    )
    assert code(response) == "invalid_ingredient_name"


# Strict types: text must be text, and nothing unknown is accepted.
@pytest.mark.parametrize(
    "body",
    [
        {"name": 5, "unit_family": "volume"},
        {"name": True, "unit_family": "volume"},
        {"name": "Vodka", "unit_family": "liquid"},
        {"name": "Vodka"},
        {"name": "Vodka", "unit_family": "volume", "extra": 1},
        {"name": "Vodka", "unit_family": "volume", "first_price": 12},
    ],
)
def test_wrong_types_and_unknown_fields_are_invalid_request(anna, body):
    response = anna.post(json=body)
    assert response.status_code == 422
    assert code(response) == "invalid_request"


@pytest.mark.parametrize(
    "change",
    [
        {"price": 312},  # a JSON number
        {"price": 1.5},
        {"price": True},
        {"packs": 24},
        {"pack_size": 33.0},
        {"effective_on": 1700000000},  # a number where a date goes
        {"effective_on": True},
    ],
)
def test_money_and_dates_must_be_json_strings(anna, change):
    response = anna.post(
        json={"name": "Cola", "unit_family": "volume", "first_price": {**GOOD_PRICE, **change}}
    )
    assert response.status_code == 422
    assert code(response) == "invalid_request"


def test_a_string_that_is_the_wrong_kind_of_number_has_its_own_code(anna):
    response = anna.post(
        json={"name": "C", "unit_family": "volume", "first_price": {**GOOD_PRICE, "packs": "1e2"}}
    )
    assert code(response) == "invalid_packs"


def test_a_change_needs_the_csrf_header(anna):
    response = anna.client.post(anna.base, json={"name": "Vodka", "unit_family": "volume"})
    assert response.status_code == 403
    assert code(response) == "csrf_failed"


def test_signed_out_is_401(anna):
    from fastapi.testclient import TestClient

    from app.main import app

    assert TestClient(app).get(anna.base).status_code == 401


# --- Listing --------------------------------------------------------------------------------


def test_an_empty_list(anna):
    assert anna.get().json() == []


def test_the_list_is_ordered_by_name_then_id_and_shows_current_prices(anna):
    anna.make("vodka", first_price=GOOD_PRICE)
    anna.make("Cola", "volume")
    anna.make("BANANA", "count")
    names = [i["name"] for i in anna.get().json()]
    # By the lower-case key, so capitals do not matter. (Letters outside a-z follow the
    # database's collation, so they are not asserted here.)
    assert names == ["BANANA", "Cola", "vodka"]
    by_name = {i["name"]: i for i in anna.get().json()}
    assert by_name["vodka"]["current_price"]["cost_per_base_unit"] == "0.0393939394"
    assert by_name["BANANA"]["current_price"] is None


def test_the_list_uses_a_fixed_number_of_queries(anna, db):
    """One query for the ingredients and one for all their current prices, however many."""
    from sqlalchemy import event

    for i in range(5):
        anna.make(f"Thing {i}", first_price=GOOD_PRICE)
    statements = []

    def count(conn, cursor, statement, *a):
        if statement.lstrip().upper().startswith("SELECT") and ("ingredient" in statement):
            statements.append(statement)

    event.listen(db.get_bind(), "before_cursor_execute", count)
    try:
        anna.get()
    finally:
        event.remove(db.get_bind(), "before_cursor_execute", count)
    assert len([s for s in statements if "ingredient_prices" in s]) == 1


# --- Another venue ---------------------------------------------------------------------------


def test_another_venue_sees_none_of_it(anna, bo):
    anna.make("Vodka", first_price=GOOD_PRICE)
    assert bo.get().json() == []


def test_a_stranger_gets_404_for_a_venue_that_is_not_theirs(anna, bo):
    response = bo.client.get(anna.base)
    assert response.status_code == 404
    assert response.json() == NOT_FOUND
    response = bo.client.post(
        anna.base, json={"name": "Spy", "unit_family": "volume"}, headers=csrf(bo.me)
    )
    assert response.status_code == 404


def test_the_answer_never_names_another_person(anna):
    text = anna.make("Cola", first_price=GOOD_PRICE) and anna.get().text
    assert "anna@example.com" not in text
    assert "created_by" not in text


def test_the_order_is_plain_byte_order_of_the_lower_case_key_on_every_database(anna):
    """COLLATE "C": the same answer on PostgreSQL 16 and 19, whatever their language settings.
    It is NOT Swedish dictionary order: ä, å and ö come after z, and ä before å before ö (their
    UTF-8 bytes C3 A4, C3 A5, C3 B6)."""
    for name in ["Öl", "zebra", "Åsa", "apa", "Ärta"]:
        anna.make(name, "count")
    assert [i["name"] for i in anna.get().json()] == ["apa", "zebra", "Ärta", "Åsa", "Öl"]
