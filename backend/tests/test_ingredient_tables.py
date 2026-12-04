"""M2.2: the ingredient tables. The DATABASE must refuse bad rows, whatever the code does."""

import uuid
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.models import Ingredient, IngredientPrice
from app.names import clean_name, name_key
from app.tenancy import VenueChangeError
from tests.test_models import make_user, make_venue


def make_ingredient(db, venue, name="Vodka", family="volume") -> Ingredient:
    ingredient = Ingredient(venue_id=venue.id, name=name, unit_family=family)
    db.add(ingredient)
    db.flush()
    return ingredient


def price_values(venue, ingredient, **changes) -> dict:
    values = {
        "venue_id": venue.id,
        "ingredient_id": ingredient.id,
        "price": Decimal("250.0000"),
        "packs": 1,
        "pack_size": Decimal("70.0000"),
        "pack_unit": "cl",
        "cost_per_base_unit": Decimal("0.3571428571"),
        "effective_on": date(2026, 1, 15),
    }
    values.update(changes)
    return values


def make_price(db, venue, ingredient, **changes) -> IngredientPrice:
    row = IngredientPrice(**price_values(venue, ingredient, **changes))
    db.add(row)
    db.flush()
    return row


def refuses(db, build):
    """The database must raise IntegrityError for this row. The savepoint keeps the test's
    transaction usable afterwards."""
    with pytest.raises(IntegrityError):
        with db.begin_nested():
            build()
            db.flush()


# --- Names --------------------------------------------------------------------------------


def test_name_is_cleaned_and_the_key_follows_it(db):
    venue = make_venue(db)
    ing = make_ingredient(db, venue, name="  Crème   FRAÎCHE ")
    assert ing.name == "Crème FRAÎCHE"
    assert ing.name_key == "crème fraîche"


def test_name_key_treats_swedish_letters_and_composed_forms_alike():
    assert name_key("Äpple") == name_key("äpple")
    assert name_key("Ål") == name_key("ål")
    assert name_key("Öl") == name_key("öl")
    assert name_key("Å") == name_key("å")  # a + combining ring = å
    assert clean_name("Å") == "Å"
    assert name_key("Straße") == name_key("STRASSE")  # casefold, not lower


def test_the_key_is_updated_when_the_name_is_renamed(db):
    venue = make_venue(db)
    ing = make_ingredient(db, venue, name="Gin")
    ing.name = "Rom"
    db.flush()
    assert ing.name_key == "rom"


def test_two_live_ingredients_cannot_share_a_name_in_one_venue(db):
    venue = make_venue(db)
    make_ingredient(db, venue, name="Vodka")
    refuses(db, lambda: db.add(Ingredient(venue_id=venue.id, name=" VODKA", unit_family="volume")))


def test_an_archived_name_can_be_used_again(db):
    venue = make_venue(db)
    old = make_ingredient(db, venue, name="Vodka")
    old.archived_at = text("now()")
    db.flush()
    make_ingredient(db, venue, name="Vodka")


def test_another_venue_may_use_the_same_name(db):
    make_ingredient(db, make_venue(db, "A"), name="Vodka")
    make_ingredient(db, make_venue(db, "B"), name="Vodka")


def test_the_database_refuses_bad_names_and_families(db):
    venue = make_venue(db)
    for name, key, family in [
        ("", "x", "volume"),
        ("a" * 101, "x", "volume"),
        (" padded", "x", "volume"),
        ("Vodka", "", "volume"),
        ("Vodka", "vodka", "liquid"),
    ]:
        refuses(
            db,
            lambda n=name, k=key, f=family: db.execute(
                text(
                    "INSERT INTO ingredients (venue_id, name, name_key, unit_family) "
                    "VALUES (:v, :n, :k, :f)"
                ),
                {"v": venue.id, "n": n, "k": k, "f": f},
            ),
        )


# --- Prices: values -----------------------------------------------------------------------


def test_a_price_is_saved_exactly_as_decimals(db):
    venue = make_venue(db)
    ing = make_ingredient(db, venue)
    row = make_price(db, venue, ing)
    db.expire(row)
    assert row.price == Decimal("250.0000")
    assert row.cost_per_base_unit == Decimal("0.3571428571")
    assert row.source == "manual"
    assert row.deleted_at is None
    assert row.created_at is not None


@pytest.mark.parametrize(
    "change",
    [
        {"price": Decimal("0")},
        {"price": Decimal("-1")},
        {"packs": 0},
        {"packs": -2},
        {"pack_size": Decimal("0")},
        {"pack_size": Decimal("-1")},
        {"cost_per_base_unit": Decimal("0")},
        {"pack_unit": "oz"},
        {"pack_unit": "tsk"},
        {"source": "invoice"},
    ],
)
def test_the_database_refuses_bad_price_values(db, change):
    venue = make_venue(db)
    ing = make_ingredient(db, venue)
    refuses(db, lambda: make_price(db, venue, ing, **change))


def test_a_price_must_have_an_ingredient(db):
    venue = make_venue(db)
    ing = make_ingredient(db, venue)
    refuses(db, lambda: make_price(db, venue, ing, ingredient_id=None))


def test_a_price_for_an_unknown_ingredient_is_refused(db):
    venue = make_venue(db)
    ing = make_ingredient(db, venue)
    refuses(db, lambda: make_price(db, venue, ing, ingredient_id=uuid.uuid4()))


# --- Prices: the venue rule ---------------------------------------------------------------


def test_a_price_cannot_point_at_an_ingredient_of_another_venue(db):
    """The real thing: venue A's price row, pointing at venue B's ingredient."""
    a, b = make_venue(db, "A"), make_venue(db, "B")
    ingredient_of_b = make_ingredient(db, b)
    refuses(db, lambda: make_price(db, a, ingredient_of_b))


def test_the_same_price_is_fine_in_the_right_venue(db):
    b = make_venue(db, "B")
    make_price(db, b, make_ingredient(db, b))


def test_venue_id_set_through_a_relationship_cannot_move_a_saved_row(db):
    """Pointing a saved price at another venue's ingredient through the relationship would
    copy that ingredient's venue_id into the price. It must be refused, not moved."""
    a, b = make_venue(db, "A"), make_venue(db, "B")
    price = make_price(db, a, make_ingredient(db, a))
    ingredient_of_b = make_ingredient(db, b)
    price.ingredient = ingredient_of_b
    with pytest.raises((VenueChangeError, IntegrityError)):
        with db.begin_nested():
            db.flush()
    db.rollback()


def test_a_price_made_through_the_relationship_gets_the_venue_of_its_ingredient(db):
    a = make_venue(db, "A")
    ing = make_ingredient(db, a)
    row = IngredientPrice(
        **{k: v for k, v in price_values(a, ing).items() if k not in ("venue_id", "ingredient_id")}
    )
    ing.prices.append(row)
    db.flush()
    assert row.venue_id == a.id


# --- Deletes ------------------------------------------------------------------------------


def test_an_ingredient_with_prices_cannot_be_deleted(db):
    """Ingredients are archived, never deleted; the key has no cascade to prove it."""
    venue = make_venue(db)
    ing = make_ingredient(db, venue)
    make_price(db, venue, ing)
    refuses(db, lambda: db.execute(text("DELETE FROM ingredients WHERE id = :i"), {"i": ing.id}))


def test_deleting_the_creator_keeps_the_price(db):
    venue = make_venue(db)
    user = make_user(db)
    ing = make_ingredient(db, venue)
    row = make_price(db, venue, ing, created_by=user.id)
    db.execute(text("DELETE FROM users WHERE id = :u"), {"u": user.id})
    db.expire(row)
    assert row.created_by is None
    assert db.get(IngredientPrice, row.id) is not None


def test_deleting_a_venue_removes_its_ingredients_and_prices(db):
    """venue_id cascades. The composite key has no rule of its own, but the database checks
    it after the whole delete, when the prices are already gone."""
    venue = make_venue(db)
    ing = make_ingredient(db, venue)
    make_price(db, venue, ing)
    db.execute(text("DELETE FROM venues WHERE id = :v"), {"v": venue.id})
    count = db.scalar(text("SELECT count(*) FROM ingredients WHERE venue_id = :v"), {"v": venue.id})
    prices = db.scalar(
        text("SELECT count(*) FROM ingredient_prices WHERE venue_id = :v"), {"v": venue.id}
    )
    assert (count, prices) == (0, 0)


def test_soft_delete_keeps_the_row(db):
    venue = make_venue(db)
    row = make_price(db, venue, make_ingredient(db, venue))
    row.deleted_at = text("now()")
    db.flush()
    db.expire(row)
    assert row.deleted_at is not None
    assert db.get(IngredientPrice, row.id) is not None
