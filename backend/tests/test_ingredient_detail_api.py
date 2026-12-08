"""One ingredient: reading it, renaming, archiving and restoring (M2.3)."""

# ruff: noqa: F811  (the fixtures anna and bo are imported, then used as arguments)

import uuid

import pytest

from app.models import Ingredient
from tests.ingredient_helpers import GOOD_PRICE, NOT_FOUND, anna, bo, code  # noqa: F401


def test_the_detail_shows_the_history_newest_first(anna):
    ingredient = anna.make("Cola", first_price=GOOD_PRICE)
    anna.add_price(ingredient["id"], price="400", effective_on="2026-06-10")
    detail = anna.get(f"/{ingredient['id']}").json()
    assert detail["name"] == "Cola"
    assert detail["unit_family"] == "volume"
    assert [p["effective_on"] for p in detail["prices"]] == ["2026-06-10", "2026-06-01"]
    assert detail["current_price"] == detail["prices"][0]


def test_an_ingredient_without_prices_has_an_empty_history(anna):
    detail = anna.get(f"/{anna.make('Cola')['id']}").json()
    assert detail["prices"] == []
    assert detail["current_price"] is None


def test_an_unknown_ingredient_is_a_404(anna):
    response = anna.get(f"/{uuid.uuid4()}")
    assert response.status_code == 404
    assert response.json() == NOT_FOUND


def test_a_malformed_id_is_invalid_request(anna):
    response = anna.get("/not-an-id")
    assert response.status_code == 422
    assert code(response) == "invalid_request"


# --- Rename ---------------------------------------------------------------------------------


def test_rename(anna):
    ingredient = anna.make("Vodka")
    response = anna.patch(f"/{ingredient['id']}", {"name": "  Smirnoff   Red "})
    assert response.status_code == 200
    assert response.json()["name"] == "Smirnoff Red"
    assert anna.get().json()[0]["name"] == "Smirnoff Red"


def test_rename_to_a_taken_name_is_a_409_and_changes_nothing(anna):
    anna.make("Vodka")
    gin = anna.make("Gin")
    response = anna.patch(f"/{gin['id']}", {"name": "vodka"})
    assert response.status_code == 409
    assert code(response) == "duplicate_ingredient_name"
    assert anna.get(f"/{gin['id']}").json()["name"] == "Gin"


def test_renaming_to_the_same_name_in_another_case_is_fine(anna):
    vodka = anna.make("vodka")
    assert anna.patch(f"/{vodka['id']}", {"name": "VODKA"}).json()["name"] == "VODKA"


def test_a_bad_new_name(anna):
    vodka = anna.make("Vodka")
    for name in ["", "  ", "x" * 101]:
        assert code(anna.patch(f"/{vodka['id']}", {"name": name})) == "invalid_ingredient_name"


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"name": None},
        {"archived": None},
        {"name": None, "archived": None},
        {"archived": "yes"},
        {"archived": 1},
        {"name": 5},
        {"unit_family": "weight"},  # the family can never change
        {"name": "Ok", "id": "x"},
    ],
)
def test_an_empty_or_wrong_patch_is_invalid_request(anna, body):
    vodka = anna.make("Vodka", first_price=GOOD_PRICE)
    response = anna.patch(f"/{vodka['id']}", body)
    assert response.status_code == 422
    assert code(response) == "invalid_request"
    assert anna.get(f"/{vodka['id']}").json()["name"] == "Vodka"


# --- Archive and restore --------------------------------------------------------------------


def test_archive_and_restore(anna):
    vodka = anna.make("Vodka", first_price=GOOD_PRICE)
    archived = anna.patch(f"/{vodka['id']}", {"archived": True}).json()
    assert archived["archived"] is True
    assert archived["current_price"] is not None  # its history is still there
    restored = anna.patch(f"/{vodka['id']}", {"archived": False}).json()
    assert restored["archived"] is False


def test_archiving_twice_succeeds_and_keeps_the_first_time(anna, db):
    vodka = anna.make("Vodka")
    assert anna.patch(f"/{vodka['id']}", {"archived": True}).status_code == 200
    first = db.get(Ingredient, uuid.UUID(vodka["id"])).archived_at
    assert anna.patch(f"/{vodka['id']}", {"archived": True}).status_code == 200
    db.expire_all()
    assert db.get(Ingredient, uuid.UUID(vodka["id"])).archived_at == first


def test_restoring_a_live_ingredient_is_fine(anna):
    vodka = anna.make("Vodka")
    assert anna.patch(f"/{vodka['id']}", {"archived": False}).json()["archived"] is False


def test_an_archived_ingredient_can_be_renamed(anna):
    vodka = anna.make("Vodka")
    anna.patch(f"/{vodka['id']}", {"archived": True})
    response = anna.patch(f"/{vodka['id']}", {"name": "Old vodka"})
    assert response.status_code == 200
    assert response.json()["archived"] is True


def test_the_name_of_an_archived_ingredient_can_be_used_again(anna):
    old = anna.make("Vodka")
    anna.patch(f"/{old['id']}", {"archived": True})
    assert anna.make("Vodka")["id"] != old["id"]


def test_restoring_into_a_name_that_is_taken_now_is_a_409(anna):
    old = anna.make("Vodka")
    anna.patch(f"/{old['id']}", {"archived": True})
    anna.make("Vodka")  # a new live ingredient took the name
    response = anna.patch(f"/{old['id']}", {"archived": False})
    assert response.status_code == 409
    assert code(response) == "duplicate_ingredient_name"
    assert anna.get(f"/{old['id']}").json()["archived"] is True  # still archived
    # Renaming it in the same request is the way out.
    fixed = anna.patch(f"/{old['id']}", {"archived": False, "name": "Vodka (old)"})
    assert fixed.status_code == 200
    assert fixed.json()["archived"] is False


def test_the_family_cannot_be_changed_but_is_shown(anna):
    assert anna.make("Flour", "weight")["unit_family"] == "weight"


# --- Another venue --------------------------------------------------------------------------


def test_a_stranger_cannot_change_anything_in_a_venue_that_is_not_theirs(anna, bo):
    from tests.helpers import csrf

    vodka = anna.make("Vodka")
    path = anna.base + f"/{vodka['id']}"
    assert bo.client.get(path).status_code == 404
    assert bo.client.patch(path, json={"archived": True}, headers=csrf(bo.me)).status_code == 404
    assert anna.get(f"/{vodka['id']}").json()["archived"] is False
