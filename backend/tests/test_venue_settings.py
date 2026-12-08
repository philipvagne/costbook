"""M3.4b: the venue setting "add new ingredients automatically", and the new columns."""

# ruff: noqa: F811  (the fixtures anna and bo are imported, then used as arguments)

import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select

from app.main import app
from app.models import Venue
from tests.helpers import csrf
from tests.ingredient_helpers import NOT_FOUND, anna, bo, code  # noqa: F401
from tests.test_models import alembic_config


def url(venue) -> str:
    return f"/api/venues/{venue.id}/settings"


def put(venue, value=True):
    return venue.client.put(
        url(venue), json={"auto_add_ingredients": value}, headers=csrf(venue.me)
    )


def stored(db, venue) -> bool:
    db.expire_all()
    return db.scalar(select(Venue.auto_add_ingredients).where(Venue.id == venue.id))


def test_the_setting_is_off_until_an_owner_turns_it_on(anna, db):
    first = anna.client.get(url(anna))
    assert first.status_code == 200
    assert first.json() == {"auto_add_ingredients": False, "can_change": True}
    assert stored(db, anna) is False
    assert put(anna, True).json() == {"auto_add_ingredients": True, "can_change": True}
    assert stored(db, anna) is True
    assert anna.client.get(url(anna)).json()["auto_add_ingredients"] is True
    assert put(anna, False).json()["auto_add_ingredients"] is False
    assert stored(db, anna) is False


def test_a_role_other_than_owner_may_read_but_not_change(anna, db, monkeypatch):
    # Only "owner" exists today, so the role check is proven by pretending the person has another.
    from app.api import venue_settings

    monkeypatch.setattr(venue_settings, "may_change_settings", lambda role: False)
    assert anna.client.get(url(anna)).json()["can_change"] is False
    refused = put(anna, True)
    assert (refused.status_code, code(refused)) == (403, "not_allowed")
    assert stored(db, anna) is False


def test_only_the_owner_role_may_change_settings():
    from app.api.venue_settings import may_change_settings

    assert may_change_settings("owner") is True
    assert may_change_settings("cook") is False


def test_a_second_venue_gets_404_and_nothing_changes(anna, bo, db):
    for response in (
        bo.client.get(url(anna)),
        bo.client.put(url(anna), json={"auto_add_ingredients": True}, headers=csrf(bo.me)),
    ):
        assert response.status_code == 404
        assert response.json() == NOT_FOUND
    assert stored(db, anna) is False
    put(bo, True)
    assert stored(db, bo) is True
    assert stored(db, anna) is False  # each venue has its own


def test_changing_needs_the_csrf_token_and_a_session(anna):
    no_token = anna.client.put(url(anna), json={"auto_add_ingredients": True})
    assert (no_token.status_code, code(no_token)) == (403, "csrf_failed")
    browser = TestClient(app)
    assert browser.get(url(anna)).status_code == 401
    assert browser.put(url(anna), json={"auto_add_ingredients": True}).status_code == 401


@pytest.mark.parametrize("body", [{"auto_add_ingredients": "yes"}, {}, {"other": True}])
def test_the_body_is_strict(anna, body):
    response = anna.client.put(url(anna), json=body, headers=csrf(anna.me))
    assert (response.status_code, code(response)) == (422, "invalid_request")


def test_the_migration_adds_and_removes_the_columns(test_engine):
    config = alembic_config(str(test_engine.url.render_as_string(hide_password=False)))

    def columns():
        inspector = inspect(test_engine)
        return (
            {c["name"] for c in inspector.get_columns("venues")},
            {c["name"] for c in inspector.get_columns("ingredients")},
        )

    assert "auto_add_ingredients" in columns()[0]
    assert {"source", "created_via_invoice_id"} <= columns()[1]
    try:
        command.downgrade(config, "0007")
        assert "auto_add_ingredients" not in columns()[0]
        assert columns()[1].isdisjoint({"source", "created_via_invoice_id"})
    finally:
        command.upgrade(config, "head")
    assert "auto_add_ingredients" in columns()[0]
