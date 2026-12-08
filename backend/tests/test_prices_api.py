"""Adding and deleting prices, and which price counts as current (M2.3)."""

# ruff: noqa: F811  (the fixtures anna and bo are imported, then used as arguments)

import uuid
from decimal import Decimal as D

import pytest
from sqlalchemy import select, update

from app.models import IngredientPrice, User
from tests.helpers import csrf
from tests.ingredient_helpers import GOOD_PRICE, NOT_FOUND, anna, bo, code  # noqa: F401

# --- Adding ---------------------------------------------------------------------------------


def test_add_a_price_returns_the_new_row_and_the_current_price(anna, db):
    ingredient = anna.make("Cola")
    answer = anna.add_price(ingredient["id"])
    assert answer["price"]["cost_per_base_unit"] == "0.0393939394"
    assert answer["current_price"]["id"] == answer["price"]["id"]
    row = db.scalars(select(IngredientPrice)).one()
    assert row.source == "manual"
    assert str(row.created_by) == anna.me["user"]["id"]
    assert row.cost_per_base_unit == D("0.0393939394")  # what is stored, hand-calculated


def test_the_cost_is_calculated_from_the_unit_the_price_was_typed_in(anna, db):
    """The same real price typed in three units is the same stored cost per ml."""
    ingredient = anna.make("Gin")
    for size, unit in [("700", "ml"), ("70", "cl"), ("7", "dl")]:
        anna.add_price(ingredient["id"], price="350", packs="1", pack_size=size, pack_unit=unit)
    assert {r.cost_per_base_unit for r in db.scalars(select(IngredientPrice))} == {D("0.5")}


def test_a_newer_date_becomes_current_and_an_older_one_does_not(anna):
    ingredient = anna.make("Cola")
    anna.add_price(ingredient["id"], price="100", effective_on="2026-03-01")
    later = anna.add_price(ingredient["id"], price="200", effective_on="2026-05-01")
    assert later["current_price"]["id"] == later["price"]["id"]
    older = anna.add_price(ingredient["id"], price="50", effective_on="2026-01-01")
    assert older["current_price"]["id"] == later["price"]["id"]  # an old invoice changes nothing
    detail = anna.get(f"/{ingredient['id']}").json()
    assert [p["effective_on"] for p in detail["prices"]] == [
        "2026-05-01",
        "2026-03-01",
        "2026-01-01",
    ]
    assert detail["current_price"]["id"] == later["price"]["id"]


def set_created_at(db, price_id, when):
    db.execute(
        update(IngredientPrice)
        .where(IngredientPrice.id == uuid.UUID(price_id))
        .values(created_at=when)
    )


def test_same_day_the_price_saved_last_is_current(anna, db):
    from datetime import UTC, datetime

    ingredient = anna.make("Cola")
    first = anna.add_price(ingredient["id"], price="100")["price"]["id"]
    second = anna.add_price(ingredient["id"], price="200")["price"]["id"]
    # In a test every row is saved in one transaction and would share one timestamp, so the
    # times are set by hand.
    set_created_at(db, first, datetime(2026, 6, 1, 10, 0, tzinfo=UTC))
    set_created_at(db, second, datetime(2026, 6, 1, 11, 0, tzinfo=UTC))
    assert anna.get(f"/{ingredient['id']}").json()["current_price"]["id"] == second
    set_created_at(db, first, datetime(2026, 6, 1, 12, 0, tzinfo=UTC))
    assert anna.get(f"/{ingredient['id']}").json()["current_price"]["id"] == first
    assert anna.get().json()[0]["current_price"]["id"] == first  # the list agrees


def test_same_day_and_same_time_the_highest_id_wins(anna, db):
    from datetime import UTC, datetime

    ingredient = anna.make("Cola")
    ids = [anna.add_price(ingredient["id"], price=p)["price"]["id"] for p in ("100", "200", "300")]
    for price_id in ids:
        set_created_at(db, price_id, datetime(2026, 6, 1, 10, 0, tzinfo=UTC))
    highest = max(ids, key=uuid.UUID)
    assert anna.get(f"/{ingredient['id']}").json()["current_price"]["id"] == highest
    assert anna.get().json()[0]["current_price"]["id"] == highest
    assert [p["id"] for p in anna.get(f"/{ingredient['id']}").json()["prices"]] == sorted(
        ids, key=uuid.UUID, reverse=True
    )


# --- Checking what was typed ----------------------------------------------------------------


def try_price(anna, **changes):
    ingredient = anna.make(f"Thing {uuid.uuid4().hex[:6]}")
    return anna.post(f"/{ingredient['id']}/prices", json={**GOOD_PRICE, **changes})


@pytest.mark.parametrize(
    "changes, expected",
    [
        ({"price": "1000000", "packs": "1", "pack_size": "1"}, 201),  # the largest price
        ({"price": "1000000.01"}, "invalid_price"),
        ({"price": "0"}, "invalid_price"),
        ({"price": "-5"}, "invalid_price"),
        ({"price": "12.00001"}, "invalid_price"),  # more than 4 decimals is never rounded
        ({"price": "1e5"}, "invalid_price"),
        ({"price": "1.234,5"}, "invalid_price"),
        ({"price": ""}, "invalid_price"),
        ({"price": "NaN"}, "invalid_price"),
        ({"packs": "10000"}, 201),  # the largest number of packs
        ({"packs": "10001"}, "invalid_packs"),
        ({"packs": "0"}, "invalid_packs"),
        ({"packs": "1.5"}, "invalid_packs"),
        ({"packs": "1e2"}, "invalid_packs"),
        ({"pack_size": "100000", "price": "10"}, 201),  # the largest pack size
        ({"pack_size": "100000.0001"}, "invalid_pack_size"),
        ({"pack_size": "0"}, "invalid_pack_size"),
        ({"pack_size": "abc"}, "invalid_pack_size"),
        ({"pack_unit": "kg"}, "unit_not_in_family"),  # weight for a volume ingredient
        ({"pack_unit": "piece"}, "unit_not_in_family"),
        ({"pack_unit": "oz"}, "unit_not_in_family"),
        ({"pack_unit": "tsk"}, "unit_not_in_family"),
        ({"pack_unit": ""}, "unit_not_in_family"),
        ({"effective_on": "2026-06-15"}, 201),  # today
        ({"effective_on": "2026-06-16"}, "date_in_future"),  # tomorrow
        ({"effective_on": "2027-01-01"}, "date_in_future"),
        ({"effective_on": "2000-01-01"}, 201),
        ({"effective_on": "1999-12-31"}, "invalid_date"),
        ({"effective_on": "2026-02-30"}, "invalid_date"),
        ({"effective_on": "15/06/2026"}, "invalid_date"),
        ({"effective_on": "2026-6-1"}, "invalid_date"),
        ({"effective_on": ""}, "invalid_date"),
        # Each field is fine, but the cost per ml would round to zero (the combined check).
        (
            {"price": "0.0001", "packs": "10000", "pack_size": "100000", "pack_unit": "l"},
            "invalid_amount",
        ),
    ],
)
def test_each_limit_has_its_own_error_code(anna, changes, expected):
    response = try_price(anna, **changes)
    if expected == 201:
        assert response.status_code == 201, response.text
    else:
        assert response.status_code == 422
        assert code(response) == expected


def test_only_the_first_problem_is_reported_in_the_documented_order(anna):
    ingredient = anna.make("Cola")
    everything_wrong = {
        "price": "0",
        "packs": "0",
        "pack_size": "0",
        "pack_unit": "kg",
        "effective_on": "2099-01-01",
    }
    order = [
        ("price", "0", "1", "invalid_price"),
        ("packs", "0", "1", "invalid_packs"),
        ("pack_size", "0", "1", "invalid_pack_size"),
        ("pack_unit", "kg", "cl", "unit_not_in_family"),
        ("effective_on", "2099-01-01", "2026-06-01", "date_in_future"),
    ]
    body = dict(everything_wrong)
    for field, _bad, good, expected in order:
        response = anna.post(f"/{ingredient['id']}/prices", json=body)
        assert code(response) == expected
        body[field] = good  # fix that one, and the next problem is reported
    assert anna.post(f"/{ingredient['id']}/prices", json=body).status_code == 201


def test_a_bad_date_is_reported_before_a_bad_combined_cost(anna):
    response = try_price(
        anna, price="0.0001", packs="10000", pack_size="100000", pack_unit="l", effective_on="nope"
    )
    assert code(response) == "invalid_date"


@pytest.mark.parametrize(
    "change",
    [
        {"price": 312},
        {"price": 1.5},
        {"packs": 24},
        {"pack_size": True},
        {"effective_on": 1700000000},
    ],
)
def test_numbers_and_booleans_are_invalid_request(anna, change):
    response = try_price(anna, **change)
    assert response.status_code == 422
    assert code(response) == "invalid_request"


def test_unknown_and_missing_fields_are_invalid_request(anna):
    ingredient = anna.make("Cola")
    for body in [
        {**GOOD_PRICE, "currency": "EUR"},
        {k: v for k, v in GOOD_PRICE.items() if k != "price"},
    ]:
        assert code(anna.post(f"/{ingredient['id']}/prices", json=body)) == "invalid_request"


def test_a_bad_price_saves_nothing(anna, db):
    try_price(anna, price="0")
    assert db.scalars(select(IngredientPrice)).all() == []


def test_a_weight_ingredient_takes_weights_and_refuses_volumes(anna):
    flour = anna.make("Flour", "weight")
    assert anna.add_price(flour["id"], pack_unit="kg", pack_size="2", packs="1", price="40")
    assert code(anna.post(f"/{flour['id']}/prices", json={**GOOD_PRICE, "pack_unit": "cl"})) == (
        "unit_not_in_family"
    )


# --- Deleting -------------------------------------------------------------------------------


def test_a_deleted_price_is_hidden_but_kept(anna, db):
    ingredient = anna.make("Cola")
    old = anna.add_price(ingredient["id"], price="100", effective_on="2026-03-01")["price"]["id"]
    wrong = anna.add_price(ingredient["id"], price="9999", effective_on="2026-05-01")["price"]["id"]
    response = anna.delete(f"/{ingredient['id']}/prices/{wrong}")
    assert response.status_code == 204
    assert response.content == b""
    detail = anna.get(f"/{ingredient['id']}").json()
    assert [p["id"] for p in detail["prices"]] == [old]
    assert detail["current_price"]["id"] == old  # falls back to the one before
    assert anna.get().json()[0]["current_price"]["id"] == old
    kept = db.get(IngredientPrice, uuid.UUID(wrong))
    assert kept is not None and kept.deleted_at is not None  # soft delete


def test_deleting_the_only_price_leaves_the_ingredient_without_one(anna):
    ingredient = anna.make("Cola", first_price=GOOD_PRICE)
    anna.delete(f"/{ingredient['id']}/prices/{ingredient['current_price']['id']}")
    assert anna.get().json()[0]["current_price"] is None


def test_deleting_twice_is_a_404(anna):
    ingredient = anna.make("Cola", first_price=GOOD_PRICE)
    path = f"/{ingredient['id']}/prices/{ingredient['current_price']['id']}"
    assert anna.delete(path).status_code == 204
    assert anna.delete(path).status_code == 404


def test_a_price_of_another_ingredient_in_the_url_is_a_404(anna):
    cola = anna.make("Cola", first_price=GOOD_PRICE)
    gin = anna.make("Gin")
    response = anna.delete(f"/{gin['id']}/prices/{cola['current_price']['id']}")
    assert response.status_code == 404
    assert response.json() == NOT_FOUND
    assert anna.get().json()[0]["current_price"] is not None  # cola's price is untouched


def test_an_unknown_price_is_a_404(anna):
    cola = anna.make("Cola")
    assert anna.delete(f"/{cola['id']}/prices/{uuid.uuid4()}").status_code == 404


# --- Archived ingredients -------------------------------------------------------------------


def test_an_archived_ingredient_refuses_new_prices_but_keeps_the_old_ones(anna):
    ingredient = anna.make("Cola", first_price=GOOD_PRICE)
    anna.patch(f"/{ingredient['id']}", {"archived": True})
    response = anna.post(f"/{ingredient['id']}/prices", json=GOOD_PRICE)
    assert response.status_code == 409
    assert code(response) == "ingredient_archived"
    assert (
        anna.get(f"/{ingredient['id']}").json()["prices"][0]["id"]
        == ingredient["current_price"]["id"]
    )


def test_the_archived_check_comes_before_the_price_check(anna):
    ingredient = anna.make("Cola")
    anna.patch(f"/{ingredient['id']}", {"archived": True})
    response = anna.post(f"/{ingredient['id']}/prices", json={**GOOD_PRICE, "price": "0"})
    assert code(response) == "ingredient_archived"


def test_a_price_can_be_deleted_from_an_archived_ingredient(anna):
    ingredient = anna.make("Cola", first_price=GOOD_PRICE)
    anna.patch(f"/{ingredient['id']}", {"archived": True})
    assert (
        anna.delete(f"/{ingredient['id']}/prices/{ingredient['current_price']['id']}").status_code
        == 204
    )


def test_after_restoring_a_price_can_be_added_again(anna):
    ingredient = anna.make("Cola")
    anna.patch(f"/{ingredient['id']}", {"archived": True})
    anna.patch(f"/{ingredient['id']}", {"archived": False})
    assert anna.post(f"/{ingredient['id']}/prices", json=GOOD_PRICE).status_code == 201


# --- Another venue --------------------------------------------------------------------------


def test_a_stranger_cannot_reach_prices_in_a_venue_that_is_not_theirs(anna, bo):
    cola = anna.make("Cola", first_price=GOOD_PRICE)
    price_path = f"/{cola['id']}/prices"
    delete_path = f"{price_path}/{cola['current_price']['id']}"
    headers = csrf(bo.me)
    assert (
        bo.client.post(anna.base + price_path, json=GOOD_PRICE, headers=headers).status_code == 404
    )
    assert bo.client.delete(anna.base + delete_path, headers=headers).status_code == 404
    assert anna.get().json()[0]["current_price"]["id"] == cola["current_price"]["id"]


def test_another_venues_ids_inside_my_own_venue_url_are_404(anna, bo):
    theirs = bo.make("Cola", first_price=GOOD_PRICE)
    path = f"/{theirs['id']}"
    for response in [
        anna.get(path),
        anna.patch(path, {"name": "Mine now"}),
        anna.post(f"{path}/prices", json=GOOD_PRICE),
        anna.delete(f"{path}/prices/{theirs['current_price']['id']}"),
    ]:
        assert response.status_code == 404
        assert response.json() == NOT_FOUND
    assert bo.get(path).json()["name"] == "Cola"  # nothing happened to it


def test_my_ingredient_with_their_price_id_is_a_404(anna, bo):
    mine = anna.make("Cola")
    theirs = bo.make("Cola", first_price=GOOD_PRICE)
    response = anna.delete(f"/{mine['id']}/prices/{theirs['current_price']['id']}")
    assert response.status_code == 404
    assert len(bo.get(f"/{theirs['id']}").json()["prices"]) == 1


def test_no_response_names_another_person(anna, db):
    cola = anna.make("Cola", first_price=GOOD_PRICE)
    texts = [
        anna.get().text,
        anna.get(f"/{cola['id']}").text,
        str(anna.add_price(cola["id"])),
    ]
    email = db.scalars(select(User.email)).first()
    for text in texts:
        assert email not in text
        assert "created_by" not in text


def test_every_changing_route_needs_the_csrf_header(anna):
    cola = anna.make("Cola", first_price=GOOD_PRICE)
    path = f"/{cola['id']}"
    price_id = cola["current_price"]["id"]
    for response in [
        anna.client.post(anna.base, json={"name": "X", "unit_family": "volume"}),
        anna.client.patch(anna.base + path, json={"archived": True}),
        anna.client.post(anna.base + path + "/prices", json=GOOD_PRICE),
        anna.client.delete(anna.base + path + f"/prices/{price_id}"),
    ]:
        assert response.status_code == 403
        assert code(response) == "csrf_failed"
    detail = anna.get(path).json()
    assert detail["archived"] is False and len(detail["prices"]) == 1  # nothing happened
