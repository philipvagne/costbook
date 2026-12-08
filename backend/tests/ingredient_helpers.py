"""Shared set-up for the ingredient and price API tests."""

from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.clock import get_today
from app.main import app
from tests.helpers import csrf, sign_in

TODAY = date(2026, 6, 15)  # the day "today" is in these tests

GOOD_PRICE = {
    "price": "312.00",
    "packs": "24",
    "pack_size": "33",
    "pack_unit": "cl",
    "effective_on": "2026-06-01",
}
NOT_FOUND = {"detail": {"code": "not_found"}}


def code(response) -> str:
    return response.json()["detail"]["code"]


def new_venue(client, me, name="Bar Anna") -> str:
    response = client.post("/api/venues", json={"name": name}, headers=csrf(me))
    assert response.status_code == 201, response.text
    return response.json()["id"]


class Venue:
    """One signed-in browser with its venue, and short helpers for the ingredient routes."""

    def __init__(self, client: TestClient, me: dict, venue_id: str):
        self.client, self.me, self.id = client, me, venue_id
        self.base = f"/api/venues/{venue_id}/ingredients"

    def get(self, path="", **kw):
        return self.client.get(self.base + path, **kw)

    def post(self, path="", json=None):
        return self.client.post(self.base + path, json=json, headers=csrf(self.me))

    def patch(self, path, json):
        return self.client.patch(self.base + path, json=json, headers=csrf(self.me))

    def delete(self, path):
        return self.client.delete(self.base + path, headers=csrf(self.me))

    def make(self, name="Vodka", family="volume", first_price=None) -> dict:
        body = {"name": name, "unit_family": family}
        if first_price is not None:
            body["first_price"] = first_price
        response = self.post(json=body)
        assert response.status_code == 201, response.text
        return response.json()

    def add_price(self, ingredient_id: str, **changes) -> dict:
        response = self.post(f"/{ingredient_id}/prices", json={**GOOD_PRICE, **changes})
        assert response.status_code == 201, response.text
        return response.json()


@pytest.fixture
def anna(client, outbox, db) -> Venue:
    """Anna, signed in, with a venue. "Today" is fixed to TODAY."""
    app.dependency_overrides[get_today] = lambda: TODAY  # the client fixture clears it again
    me = sign_in(client, outbox, "anna@example.com")
    return Venue(client, me, new_venue(client, me))


@pytest.fixture
def bo(outbox, db, anna) -> Venue:
    """Bo, another person in a separate browser, with a venue of their own."""
    browser = TestClient(app)
    me = sign_in(browser, outbox, "bo@example.com")
    return Venue(browser, me, new_venue(browser, me, "Bar Bo"))
