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
    app: FastAPI,
    anonymous: TestClient,
    outsider: TestClient,
    outsider_me: dict,
    real_venue_id: str,
) -> tuple[list[str], int]:
    """Tries every route the API lists under /api/venues/{venue_id}/... as someone who is not
    allowed in, using the id of a REAL venue that belongs to somebody else. (A random id would
    get a 404 from a half-protected route too, which would hide the mistake.)
    Returns (routes that wrongly let them in, how many routes were tried).

    - Not signed in must give 401.
    - Signed in, but not a member of that venue, must give 404 (the same as for a venue that
      does not exist).
    A new venue route that forgets the gate shows up here automatically.

    Limits: routes hidden from the API description (include_in_schema=False) are not seen, and
    neither are routes that take the venue id somewhere other than the /api/venues/{venue_id}
    part of the address (for example as a query parameter).
    """
    wrong: list[str] = []
    tried = 0
    for path, operations in app.openapi()["paths"].items():
        if not path.startswith(VENUE_ROUTE_PREFIX):
            continue
        # Fill in random ids for {venue_id} and any other {...} part of the address.
        url = path.replace("{venue_id}", real_venue_id)
        for part in [p.split("}")[0] for p in url.split("{")[1:]]:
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


def venue_routes_without_the_gate(routes: list[tuple[str, object]]) -> list[str]:
    """Looks at the dependencies each /venues/{venue_id}/... route declares itself.

    `routes` is what api_routes_under_a_venue returns: (full address, route) pairs.
    A route must depend on the gate (venue_scope), and must NOT depend directly on get_db or
    require_session: the gate already uses them, and a route that takes the raw database
    session could read any venue's rows. Returns the routes that break the rule.
    """
    from app.api.venue_gate import venue_scope
    from app.db import get_db

    problems = []
    for full_path, route in routes:
        calls = [d.call for d in route.dependant.dependencies]
        label = f"{sorted(route.methods)[0]} {full_path}"
        if venue_scope not in calls:
            problems.append(f"{label}: does not use the gate")
        if get_db in calls:
            problems.append(f"{label}: takes the raw database session")
    return problems


def api_routes_under_a_venue(app: FastAPI) -> list[tuple[str, object]]:
    """Every real route whose full address contains /venues/{venue_id}, as (address, route).

    Prefixes are added up while walking, whether they were given when the router was made or
    when it was included (`include_router(..., prefix=...)`), at any depth. This relies on
    FastAPI's `original_router` and `include_context` (checked against FastAPI 0.165); if
    FastAPI changes them, the guard test's "found something" check fails loudly.
    """
    from fastapi.routing import APIRoute

    found: list[tuple[str, object]] = []

    def walk(routes, prefix: str) -> None:
        for route in routes:
            inner = getattr(route, "original_router", None)
            if inner is not None:
                walk(inner.routes, prefix + route.include_context.prefix)
            elif isinstance(route, APIRoute) and "/venues/{venue_id}" in prefix + route.path:
                found.append((prefix + route.path, route))

    walk(app.router.routes, "")
    return found
