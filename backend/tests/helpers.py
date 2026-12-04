"""Small helpers shared by the API tests."""

import uuid

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select


def sign_in(client: TestClient, outbox, email: str = "anna@example.com") -> dict:
    """Ask for a login link, 'open' it and press Sign in. Returns the answer of /verify
    (the user, their venues and the CSRF value). The client keeps the session cookie."""
    request = client.post("/api/auth/email/request", json={"email": email})
    assert request.status_code == 202
    response = client.post("/api/auth/email/verify", json={"token": outbox.last_token})
    assert response.status_code == 200, response.text
    return response.json()


def csrf(me: dict) -> dict:
    """The header a signed-in browser sends with every changing request."""
    return {"X-CSRF-Token": me["csrf_token"]}


def count(db, model) -> int:
    return db.scalar(select(func.count()).select_from(model))


VENUE_ROUTE_PREFIX = "/api/venues/{venue_id}"
METHODS = ("get", "post", "put", "patch", "delete")


def venue_routes_that_let_outsiders_in(
    app: FastAPI, anonymous: TestClient, outsider: TestClient, outsider_me: dict
) -> tuple[list[str], int]:
    """Tries every route the API lists under /api/venues/{venue_id}/... as someone who is not
    allowed in. Returns (routes that wrongly let them in, how many routes were tried).

    - Not signed in must give 401.
    - Signed in, but not a member of that venue, must give 404 (the same as for a venue that
      does not exist).
    A new venue route that forgets the gate shows up here automatically.
    """
    wrong: list[str] = []
    tried = 0
    for path, operations in app.openapi()["paths"].items():
        if not path.startswith(VENUE_ROUTE_PREFIX):
            continue
        # Fill in random ids for {venue_id} and any other {...} part of the address.
        url = path
        for part in [p.split("}")[0] for p in path.split("{")[1:]]:
            url = url.replace("{" + part + "}", str(uuid.uuid4()))
        for method in operations:
            if method not in METHODS:
                continue
            tried += 1
            body = {"json": {}} if method in ("post", "put", "patch") else {}
            signed_out = anonymous.request(method, url, **body)
            signed_in = outsider.request(method, url, headers=csrf(outsider_me), **body)
            if signed_out.status_code != 401:
                wrong.append(f"{method.upper()} {path}: signed out got {signed_out.status_code}")
            if signed_in.status_code != 404:
                wrong.append(f"{method.upper()} {path}: outsider got {signed_in.status_code}")
    return wrong, tried
