"""Structure guard: venue routes must go through the gate and never take the raw database
session themselves (decision 0010). The behaviour guard (outsiders get 401/404) is in
test_venues_api.py; this one catches the mistake before anyone even runs a request."""

import uuid

from fastapi import APIRouter, Depends, FastAPI
from sqlalchemy.orm import Session

from app.api.venue_gate import venue_scope
from app.db import get_db
from app.main import app
from app.tenancy import VenueScope
from tests.helpers import api_routes_under_a_venue, venue_routes_without_the_gate


def test_every_real_venue_route_uses_the_gate_and_not_the_raw_session():
    routes = api_routes_under_a_venue(app)
    assert len(routes) >= 1  # the check really looked at something
    assert venue_routes_without_the_gate(routes) == []


def routes_of(router: APIRouter) -> list:
    web = FastAPI()
    web.include_router(router)
    return api_routes_under_a_venue(web)


def test_the_guard_catches_a_route_that_takes_the_raw_session_instead_of_the_gate():
    router = APIRouter()

    @router.get("/venues/{venue_id}/leaky")
    def leaky(venue_id: uuid.UUID, db: Session = Depends(get_db)) -> dict:
        return {}

    assert venue_routes_without_the_gate(routes_of(router)) == [
        "GET /venues/{venue_id}/leaky: does not use the gate",
        "GET /venues/{venue_id}/leaky: takes the raw database session",
    ]


def test_the_guard_catches_a_route_that_has_both_the_gate_and_the_raw_session():
    router = APIRouter()

    @router.get("/venues/{venue_id}/both")
    def both(scope: VenueScope = Depends(venue_scope), db: Session = Depends(get_db)) -> dict:
        return {}

    assert venue_routes_without_the_gate(routes_of(router)) == [
        "GET /venues/{venue_id}/both: takes the raw database session"
    ]


def test_the_guard_finds_a_route_whose_prefix_is_given_when_the_router_is_included():
    inner = APIRouter()

    @inner.get("/leaky")
    def leaky(db: Session = Depends(get_db)) -> dict:
        return {}

    middle = APIRouter()
    middle.include_router(inner, prefix="/venues/{venue_id}/things")
    web = FastAPI()
    web.include_router(middle, prefix="/api")  # two levels of include, prefix on each
    found = api_routes_under_a_venue(web)
    assert [path for path, _ in found] == ["/api/venues/{venue_id}/things/leaky"]
    assert venue_routes_without_the_gate(found) == [
        "GET /api/venues/{venue_id}/things/leaky: does not use the gate",
        "GET /api/venues/{venue_id}/things/leaky: takes the raw database session",
    ]


def test_the_guard_accepts_a_route_that_only_uses_the_gate():
    router = APIRouter()

    @router.get("/venues/{venue_id}/fine")
    def fine(scope: VenueScope = Depends(venue_scope)) -> dict:
        return {}

    assert venue_routes_without_the_gate(routes_of(router)) == []
