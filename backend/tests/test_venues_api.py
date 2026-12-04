"""Creating venues, and the rule that one venue never sees another's data."""

import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import get_settings
from app.db import get_db
from app.main import app
from app.models import Membership, Venue
from tests.helpers import count, csrf, sign_in, venue_routes_that_let_outsiders_in

NOT_FOUND = {"detail": {"code": "not_found"}}


def create_venue(client, me, name="Bar Anna") -> dict:
    response = client.post("/api/venues", json={"name": name}, headers=csrf(me))
    assert response.status_code == 201, response.text
    return response.json()


@pytest.fixture
def anna(client, outbox):
    """Anna, signed in with `client`."""
    return sign_in(client, outbox, "anna@example.com")


@pytest.fixture
def bo_client(outbox):
    """A second browser, for a second person."""
    return TestClient(app)


@pytest.fixture
def bo(bo_client, outbox):
    return sign_in(bo_client, outbox, "bo@example.com")


# --- Creating a venue ------------------------------------------------------------------


def test_creating_a_venue_makes_me_its_owner(client, anna, db):
    venue = create_venue(client, anna, "Bar Anna")
    assert venue["name"] == "Bar Anna"
    assert venue["role"] == "owner"
    uuid.UUID(venue["id"])  # a real id

    membership = db.scalars(select(Membership)).one()
    assert str(membership.venue_id) == venue["id"]
    assert str(membership.user_id) == anna["user"]["id"]
    assert membership.role == "owner"


def test_the_new_venue_shows_up_in_me(client, anna):
    venue = create_venue(client, anna)
    assert client.get("/api/auth/me").json()["venues"] == [venue]


def test_the_name_is_trimmed(client, anna):
    assert create_venue(client, anna, "   Café Sol  ")["name"] == "Café Sol"


@pytest.mark.parametrize("bad", ["", "   ", "\t\n", "x" * 101])
def test_a_blank_or_too_long_name_is_refused(client, anna, db, bad):
    response = client.post("/api/venues", json={"name": bad}, headers=csrf(anna))
    assert response.status_code == 422
    assert response.json() == {"detail": {"code": "invalid_venue_name"}}
    assert count(db, Venue) == 0  # nothing half-created


def test_a_name_of_exactly_100_characters_is_fine(client, anna):
    create_venue(client, anna, "x" * 100)


def test_creating_a_venue_needs_a_signed_in_user(client):
    response = client.post("/api/venues", json={"name": "Bar"})
    assert response.status_code == 401


def test_creating_a_venue_needs_the_csrf_header(client, anna, db):
    response = client.post("/api/venues", json={"name": "Bar"})
    assert response.status_code == 403
    assert response.json() == {"detail": {"code": "csrf_failed"}}
    assert count(db, Venue) == 0


def test_two_people_get_separate_venues(client, anna, bo_client, bo):
    anna_venue = create_venue(client, anna, "Anna's")
    bo_venue = create_venue(bo_client, bo, "Bo's")
    assert anna_venue["id"] != bo_venue["id"]
    assert [v["name"] for v in client.get("/api/auth/me").json()["venues"]] == ["Anna's"]
    assert [v["name"] for v in bo_client.get("/api/auth/me").json()["venues"]] == ["Bo's"]


# --- Reading one venue -----------------------------------------------------------------


def test_i_can_read_my_own_venue(client, anna):
    venue = create_venue(client, anna)
    response = client.get(f"/api/venues/{venue['id']}")
    assert response.status_code == 200
    assert response.json() == venue


# --- Isolation: another venue's data is a 404 ------------------------------------------


def test_user_a_gets_404_for_user_bs_venue(client, anna, bo_client, bo):
    create_venue(client, anna, "Anna's")
    bos_venue = create_venue(bo_client, bo, "Bo's")

    response = client.get(f"/api/venues/{bos_venue['id']}")
    assert response.status_code == 404
    assert response.json() == NOT_FOUND
    assert "Bo's" not in response.text  # nothing about the venue leaks


def test_and_user_b_gets_404_for_user_as_venue(client, anna, bo_client, bo):
    annas_venue = create_venue(client, anna, "Anna's")
    create_venue(bo_client, bo, "Bo's")
    assert bo_client.get(f"/api/venues/{annas_venue['id']}").status_code == 404


def test_the_answer_for_someone_elses_venue_is_identical_to_one_that_does_not_exist(
    client, anna, bo_client, bo
):
    """A 404 for 'not yours' that differs from 'does not exist' would reveal which ids are
    real venues."""
    bos_venue = create_venue(bo_client, bo)
    not_yours = client.get(f"/api/venues/{bos_venue['id']}")
    made_up = client.get(f"/api/venues/{uuid.uuid4()}")
    assert (not_yours.status_code, not_yours.text) == (made_up.status_code, made_up.text)
    assert not_yours.headers["content-type"] == made_up.headers["content-type"]


def test_a_person_with_no_venue_at_all_gets_404(client, anna, bo_client, bo):
    bos_venue = create_venue(bo_client, bo)
    assert client.get("/api/venues/" + bos_venue["id"]).status_code == 404


def test_someone_who_is_not_signed_in_gets_401(client, anna, bo_client, bo):
    bos_venue = create_venue(bo_client, bo)
    anonymous = TestClient(app)
    assert anonymous.get(f"/api/venues/{bos_venue['id']}").status_code == 401


def test_my_venue_list_never_contains_someone_elses_venue(client, anna, bo_client, bo):
    create_venue(client, anna, "Anna's")
    create_venue(bo_client, bo, "Bo's")
    names = [v["name"] for v in client.get("/api/auth/me").json()["venues"]]
    assert names == ["Anna's"]


def test_losing_your_membership_closes_the_door_at_once(client, anna, db):
    venue = create_venue(client, anna)
    assert client.get(f"/api/venues/{venue['id']}").status_code == 200
    db.execute(Membership.__table__.delete())  # e.g. a future "remove staff member"
    db.flush()
    assert client.get(f"/api/venues/{venue['id']}").status_code == 404


def test_a_malformed_venue_id_is_refused_in_the_common_error_shape(client, anna):
    response = client.get("/api/venues/not-a-uuid")
    assert response.status_code == 422
    assert response.json() == {"detail": {"code": "invalid_request"}}


@pytest.mark.parametrize("body", [{}, {"name": 5}, {"name": None}, {"nme": "typo"}, []])
def test_a_request_body_that_cannot_be_read_gets_the_common_error_shape(client, anna, body, db):
    response = client.post("/api/venues", json=body, headers=csrf(anna))
    assert response.status_code == 422
    assert response.json() == {"detail": {"code": "invalid_request"}}
    assert count(db, Venue) == 0


def test_the_same_person_can_have_several_venues_and_open_each(client, anna):
    first = create_venue(client, anna, "First")
    second = create_venue(client, anna, "Second")
    assert client.get(f"/api/venues/{first['id']}").json()["name"] == "First"
    assert client.get(f"/api/venues/{second['id']}").json()["name"] == "Second"


# --- Guard: every route under /api/venues/{venue_id}/... is behind the gate -------------


def test_every_venue_route_keeps_outsiders_out(client, anna, bo_client, bo):
    annas_venue = create_venue(client, anna, "Anna's")
    anonymous = TestClient(app)
    wrong, tried = venue_routes_that_let_outsiders_in(
        app, anonymous, bo_client, bo, annas_venue["id"]
    )
    assert wrong == []
    assert tried >= 1  # the check really looked at something


def test_the_guard_does_catch_a_venue_route_without_the_gate(
    client, anna, bo_client, bo, db, settings
):
    """Proves the guard above can fail: here one route forgets the gate."""
    leaky = FastAPI()
    leaky.dependency_overrides = {get_db: lambda: db, get_settings: lambda: settings}

    @leaky.get("/api/venues/{venue_id}/ungated")
    def ungated(venue_id: uuid.UUID) -> dict:
        return {"data": "everything"}

    # Same cookies as the real clients, so "signed in" really is signed in.
    outsider = TestClient(leaky)
    outsider.cookies.set("session", bo_client.cookies["session"])
    wrong, tried = venue_routes_that_let_outsiders_in(
        leaky, TestClient(leaky), outsider, bo, str(uuid.uuid4())
    )

    assert tried == 1
    assert len(wrong) == 2  # let a signed-out person in, and a signed-in outsider
    assert "GET /api/venues/{venue_id}/ungated" in wrong[0]


def test_the_guard_also_catches_a_route_that_is_only_half_protected(
    client, anna, bo_client, bo, db, settings
):
    """A route that checks 'signed in' but not 'member of this venue' answers 404 for a made-up
    id, so only a REAL venue of somebody else exposes it."""
    from fastapi import Depends

    from app.api.auth import CurrentSession, require_session
    from app.api.errors import error

    annas_venue = create_venue(client, anna, "Anna's")
    half = FastAPI()
    half.dependency_overrides = {get_db: lambda: db, get_settings: lambda: settings}

    @half.get("/api/venues/{venue_id}/half")
    def half_protected(
        venue_id: uuid.UUID, current: CurrentSession = Depends(require_session)
    ) -> dict:
        if db.get(Venue, venue_id) is None:
            raise error(404, "not_found")
        return {"name": db.get(Venue, venue_id).name}  # forgot to check membership

    outsider = TestClient(half)
    outsider.cookies.set("session", bo_client.cookies["session"])
    anonymous = TestClient(half)

    with_random_id, _ = venue_routes_that_let_outsiders_in(
        half, anonymous, outsider, bo, str(uuid.uuid4())
    )
    with_real_id, _ = venue_routes_that_let_outsiders_in(
        half, anonymous, outsider, bo, annas_venue["id"]
    )
    assert with_random_id == []  # a made-up id hides the mistake...
    assert any("outsider got 200" in problem for problem in with_real_id)  # ...a real one shows it
