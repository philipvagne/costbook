"""The match_memory table (M3.3): its rules are enforced by the database itself."""

import pytest
from alembic import command
from sqlalchemy import inspect

from app.models import MatchMemory
from tests.test_ingredient_tables import make_ingredient, refuses
from tests.test_models import alembic_config, make_venue


def remember(db, venue, text_key="ljus lager 24x33cl", kind="ingredient", ingredient=None, **more):
    """One memory. An ingredient memory needs an ingredient: pass one."""
    row = MatchMemory(
        venue_id=venue.id,
        text_key=text_key,
        kind=kind,
        ingredient_id=ingredient.id if ingredient else None,
        **more,
    )
    db.add(row)
    db.flush()
    return row


def test_the_migration_made_the_table_and_can_be_undone_and_redone(test_engine):
    config = alembic_config(str(test_engine.url.render_as_string(hide_password=False)))
    assert "match_memory" in inspect(test_engine).get_table_names()
    try:
        command.downgrade(config, "0006")
        assert "match_memory" not in inspect(test_engine).get_table_names()
    finally:
        command.upgrade(config, "head")
    assert "match_memory" in inspect(test_engine).get_table_names()


def test_an_ingredient_memory_and_a_pant_memory_are_both_fine(db):
    venue = make_venue(db)
    remember(db, venue, ingredient=make_ingredient(db, venue))
    remember(db, venue, "pant 1,60", kind="pant")
    assert remember(db, venue, "frakt", kind="freight").updated_at is not None


@pytest.mark.parametrize("kind", ["pant", "freight", "discount", "other"])
def test_only_an_ingredient_memory_has_an_ingredient(db, kind):
    venue = make_venue(db)
    ingredient = make_ingredient(db, venue)
    refuses(
        db,
        lambda: remember(db, venue, kind=kind, ingredient=ingredient),
        because="ck_match_memory_ingredient_iff_kind",
    )


def test_an_ingredient_memory_must_have_an_ingredient(db):
    venue = make_venue(db)
    refuses(
        db,
        lambda: remember(db, venue, kind="ingredient"),
        because="ck_match_memory_ingredient_iff_kind",
    )


def test_a_bad_kind_or_text_is_refused(db):
    venue = make_venue(db)
    refuses(db, lambda: remember(db, venue, kind="food"), because="ck_match_memory_kind_valid")
    refuses(
        db, lambda: remember(db, venue, "", kind="pant"), because="ck_match_memory_text_key_valid"
    )
    refuses(
        db,
        lambda: remember(db, venue, "x" * 201, kind="pant"),
        because="ck_match_memory_text_key_valid",
    )


def test_one_memory_per_text_in_a_venue_but_another_venue_may_have_its_own(db):
    a, b = make_venue(db, "A"), make_venue(db, "B")
    remember(db, a, "pant", kind="pant")
    remember(db, b, "pant", kind="pant")
    refuses(
        db,
        lambda: remember(db, a, "pant", kind="other"),
        because="uq_match_memory_venue_id_text_key",
    )


def test_a_memory_cannot_point_at_an_ingredient_of_another_venue(db):  # allow-list: ingredient_id
    a, b = make_venue(db, "A"), make_venue(db, "B")
    ingredient_of_b = make_ingredient(db, b)
    refuses(
        db,
        lambda: remember(db, a, ingredient=ingredient_of_b),
        because="fk_match_memory_venue_id_ingredients",
    )
