"""Email-link login, session cookie, CSRF and logout, through the real HTTP endpoints."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text

from app.config import Settings, get_settings
from app.db import get_db
from app.main import app
from app.models import LoginToken, Membership, User, UserSession, Venue
from app.security import hash_token

ORIGIN = {"Origin": "http://localhost:5173"}


def sign_in(client, outbox, email="anna@example.com"):
    """Ask for a link, 'open' it and press Sign in. Returns the answer of the verify call."""
    assert client.post("/api/auth/email/request", json={"email": email}).status_code == 202
    response = client.post("/api/auth/email/verify", json={"token": outbox.last_token})
    assert response.status_code == 200, response.text
    return response.json()


def count(db, model) -> int:
    return db.scalar(select(func.count()).select_from(model))


# --- Asking for a link -----------------------------------------------------------------


def test_asking_for_a_link_sends_it_and_answers_202(client, outbox):
    response = client.post("/api/auth/email/request", json={"email": "anna@example.com"})
    assert response.status_code == 202
    assert response.json() == {"status": "accepted"}
    assert len(outbox.sent) == 1
    assert "/login/verify?token=" in outbox.sent[0][1]


def test_the_email_is_trimmed_and_lowercased_before_use(client, outbox, db):
    client.post("/api/auth/email/request", json={"email": "  Anna@Example.COM "})
    assert outbox.sent[0][0] == "anna@example.com"
    assert db.scalars(select(LoginToken.email)).one() == "anna@example.com"


@pytest.mark.parametrize("bad", ["", "not-an-email", "a@b", "two words@x.se", "x" * 300])
def test_something_that_is_not_an_email_is_refused(client, outbox, bad):
    response = client.post("/api/auth/email/request", json={"email": bad})
    assert response.status_code == 422
    assert outbox.sent == []


def test_a_missing_email_field_is_refused(client, outbox):
    assert client.post("/api/auth/email/request", json={}).status_code == 422
    assert outbox.sent == []


def test_the_answer_is_identical_when_the_rate_limit_stops_the_email(client, outbox):
    answers = [
        client.post("/api/auth/email/request", json={"email": "anna@example.com"}) for _ in range(7)
    ]
    assert len(outbox.sent) == 5  # the last two were silently not sent
    assert {(a.status_code, a.text) for a in answers} == {(202, '{"status":"accepted"}')}


def test_the_answer_is_identical_for_a_known_and_an_unknown_address(client, outbox, db):
    db.add(User(email="known@example.com"))
    db.flush()
    known = client.post("/api/auth/email/request", json={"email": "known@example.com"})
    unknown = client.post("/api/auth/email/request", json={"email": "unknown@example.com"})
    assert (known.status_code, known.text) == (unknown.status_code, unknown.text)


# --- Origin check on the login endpoints -----------------------------------------------


def test_a_request_from_another_website_is_refused(client, outbox):
    response = client.post(
        "/api/auth/email/request",
        json={"email": "anna@example.com"},
        headers={"Origin": "https://evil.example"},
    )
    assert response.status_code == 403
    assert response.json() == {"detail": {"code": "origin_not_allowed"}}
    assert outbox.sent == []


def test_verifying_from_another_website_is_refused_and_does_not_use_the_link(client, outbox):
    client.post("/api/auth/email/request", json={"email": "anna@example.com"})
    response = client.post(
        "/api/auth/email/verify",
        json={"token": outbox.last_token},
        headers={"Origin": "https://evil.example"},
    )
    assert response.status_code == 403
    assert "set-cookie" not in response.headers
    # The link was not used up by the refused attempt:
    assert (
        client.post("/api/auth/email/verify", json={"token": outbox.last_token}).status_code == 200
    )


def test_our_own_address_is_accepted(client, outbox):
    response = client.post(
        "/api/auth/email/request", json={"email": "anna@example.com"}, headers=ORIGIN
    )
    assert response.status_code == 202


# --- Signing in ------------------------------------------------------------------------


def test_the_whole_flow_works_from_link_to_me_to_logout(client, outbox):
    me = sign_in(client, outbox)
    assert me["user"]["email"] == "anna@example.com"
    assert me["venues"] == []
    assert len(me["csrf_token"]) >= 40

    assert client.get("/api/auth/me").json() == me

    out = client.post("/api/auth/logout", headers={"X-CSRF-Token": me["csrf_token"]})
    assert out.status_code == 204
    assert client.get("/api/auth/me").status_code == 401


def test_a_bad_link_gives_400_and_no_cookie(client):
    response = client.post("/api/auth/email/verify", json={"token": "nonsense"})
    assert response.status_code == 400
    assert response.json() == {"detail": {"code": "invalid_login_link"}}
    assert "set-cookie" not in response.headers


def test_a_link_cannot_be_used_twice(client, outbox):
    sign_in(client, outbox)
    again = client.post("/api/auth/email/verify", json={"token": outbox.last_token})
    assert again.status_code == 400
    assert again.json()["detail"]["code"] == "invalid_login_link"


def test_an_expired_link_gives_400(client, outbox, db):
    client.post("/api/auth/email/request", json={"email": "anna@example.com"})
    db.execute(text("UPDATE login_tokens SET expires_at = now() - interval '1 second'"))
    response = client.post("/api/auth/email/verify", json={"token": outbox.last_token})
    assert response.status_code == 400
    assert count(db, UserSession) == 0


def test_an_empty_token_is_refused(client):
    assert client.post("/api/auth/email/verify", json={"token": ""}).status_code == 422


def test_two_logins_with_the_same_email_are_one_account(client, outbox, db):
    first = sign_in(client, outbox, "anna@example.com")
    second = sign_in(client, outbox, "ANNA@example.com ")
    assert first["user"]["id"] == second["user"]["id"]
    assert count(db, User) == 1


# --- The cookie ------------------------------------------------------------------------


def test_the_cookie_is_httponly_lax_and_lasts_30_days(client, outbox):
    client.post("/api/auth/email/request", json={"email": "anna@example.com"})
    response = client.post("/api/auth/email/verify", json={"token": outbox.last_token})
    header = response.headers["set-cookie"].lower()
    assert header.startswith("session=")  # test settings: development, no Secure
    assert "httponly" in header
    assert "samesite=lax" in header
    assert "path=/" in header
    assert "max-age=2592000" in header


def test_in_production_mode_the_cookie_is_secure_and_host_locked(client, outbox):
    secure = Settings(
        database_url="postgresql+psycopg://unused", app_env="production", _env_file=None
    )
    app.dependency_overrides[get_settings] = lambda: secure
    client.post("/api/auth/email/request", json={"email": "anna@example.com"})
    response = client.post("/api/auth/email/verify", json={"token": outbox.last_token})
    header = response.headers["set-cookie"].lower()
    assert header.startswith("__host-session=")
    assert "secure" in header
    assert "httponly" in header
    assert "samesite=lax" in header
    assert "domain" not in header  # no Domain: the cookie belongs to this exact host only


def test_the_cookie_holds_a_random_token_that_is_only_stored_hashed(client, outbox, db):
    me = sign_in(client, outbox)
    cookie_value = client.cookies["session"]
    link_token = outbox.last_token

    stored = db.scalars(select(UserSession)).one()
    assert stored.token_hash == hash_token(cookie_value)
    assert cookie_value != stored.token_hash

    # Look at every column of both tables: neither raw secret appears anywhere.
    rows = db.execute(text("SELECT * FROM sessions")).all()
    rows += db.execute(text("SELECT * FROM login_tokens")).all()
    everything = " ".join(str(value) for row in rows for value in row)
    assert cookie_value not in everything
    assert link_token not in everything
    assert me["csrf_token"] in everything  # (the CSRF value is not a login secret: it is
    # useless without the cookie, and it is meant to be handed to the page)


def test_the_cookie_is_not_in_the_answer_body(client, outbox):
    client.post("/api/auth/email/request", json={"email": "anna@example.com"})
    response = client.post("/api/auth/email/verify", json={"token": outbox.last_token})
    assert client.cookies["session"] not in response.text


# --- Who am I --------------------------------------------------------------------------


def test_me_needs_a_session(client):
    response = client.get("/api/auth/me")
    assert response.status_code == 401
    assert response.json() == {"detail": {"code": "not_signed_in"}}


def test_me_refuses_a_made_up_cookie(client):
    client.cookies.set("session", "made-up-value")
    assert client.get("/api/auth/me").status_code == 401


def test_me_is_never_cached(client, outbox):
    sign_in(client, outbox)
    assert client.get("/api/auth/me").headers["cache-control"] == "no-store"


def test_me_lists_my_venues_and_only_mine(client, outbox, db):
    anna_me = sign_in(client, outbox, "anna@example.com")
    anna = db.get(User, anna_me["user"]["id"])
    bo = User(email="bo@example.com")
    bar, cafe, others = Venue(name="Bar"), Venue(name="Café"), Venue(name="Not Anna's")
    db.add_all([bo, bar, cafe, others])
    db.flush()
    db.add_all(
        [
            Membership(user_id=anna.id, venue_id=bar.id, role="owner"),
            Membership(user_id=anna.id, venue_id=cafe.id, role="owner"),
            Membership(user_id=bo.id, venue_id=others.id, role="owner"),
        ]
    )
    db.flush()

    venues = client.get("/api/auth/me").json()["venues"]
    assert {v["name"] for v in venues} == {"Bar", "Café"}
    assert all(v["role"] == "owner" for v in venues)


def test_an_expired_session_is_refused(client, outbox, db):
    sign_in(client, outbox)
    db.execute(text("UPDATE sessions SET expires_at = now() - interval '1 second'"))
    assert client.get("/api/auth/me").status_code == 401


def test_a_session_of_a_deleted_user_stops_working(client, outbox, db):
    me = sign_in(client, outbox)
    db.delete(db.get(User, me["user"]["id"]))
    db.flush()
    assert client.get("/api/auth/me").status_code == 401


# --- CSRF and logout -------------------------------------------------------------------


def test_logout_without_the_csrf_header_is_refused_and_keeps_the_session(client, outbox, db):
    sign_in(client, outbox)
    response = client.post("/api/auth/logout")
    assert response.status_code == 403
    assert response.json() == {"detail": {"code": "csrf_failed"}}
    assert count(db, UserSession) == 1
    assert client.get("/api/auth/me").status_code == 200


def test_logout_with_a_wrong_csrf_value_is_refused(client, outbox, db):
    me = sign_in(client, outbox)
    for wrong in ["", "wrong", me["csrf_token"] + "x", me["csrf_token"][:-1]]:
        response = client.post("/api/auth/logout", headers={"X-CSRF-Token": wrong})
        assert response.status_code == 403
    assert count(db, UserSession) == 1


def test_a_csrf_value_from_another_session_does_not_work(client, outbox):
    sign_in(client, outbox, "anna@example.com")
    other = TestClient(app)
    other_me = sign_in(other, outbox, "bo@example.com")
    response = client.post("/api/auth/logout", headers={"X-CSRF-Token": other_me["csrf_token"]})
    assert response.status_code == 403


def test_a_csrf_value_alone_is_not_enough_without_the_cookie(client, outbox):
    me = sign_in(client, outbox)
    client.cookies.clear()
    response = client.post("/api/auth/logout", headers={"X-CSRF-Token": me["csrf_token"]})
    assert response.status_code == 401


def test_logout_deletes_the_session_and_clears_the_cookie(client, outbox, db):
    me = sign_in(client, outbox)
    response = client.post("/api/auth/logout", headers={"X-CSRF-Token": me["csrf_token"]})
    assert response.status_code == 204
    assert "max-age=0" in response.headers["set-cookie"].lower()
    assert count(db, UserSession) == 0


def test_an_old_cookie_does_not_work_again_after_logout(client, outbox):
    me = sign_in(client, outbox)
    old_cookie = client.cookies["session"]
    client.post("/api/auth/logout", headers={"X-CSRF-Token": me["csrf_token"]})

    client.cookies.set("session", old_cookie)  # someone kept a copy of the cookie
    assert client.get("/api/auth/me").status_code == 401


def test_logging_out_while_signed_out_is_401(client):
    assert client.post("/api/auth/logout", headers={"X-CSRF-Token": "x"}).status_code == 401


def test_reading_does_not_need_the_csrf_header(client, outbox):
    sign_in(client, outbox)
    assert client.get("/api/auth/me").status_code == 200  # no X-CSRF-Token sent


def test_logout_only_accepts_post(client, outbox):
    sign_in(client, outbox)
    assert client.get("/api/auth/logout").status_code == 405


def test_the_session_dependency_checks_csrf_on_every_changing_method(client, outbox, db, settings):
    """require_session is what every protected route uses. Try it on a throwaway app with one
    route for each changing method, so a future route cannot forget CSRF by accident."""
    from fastapi import Depends, FastAPI

    from app.api.auth import CurrentSession, require_session

    probe_app = FastAPI()
    probe_app.dependency_overrides = {get_db: lambda: db, get_settings: lambda: settings}

    @probe_app.api_route("/probe", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
    def probe(current: CurrentSession = Depends(require_session)) -> dict:
        return {"ok": True}

    me = sign_in(client, outbox)  # signs in through the real app...
    probe_client = TestClient(probe_app)
    probe_client.cookies.set("session", client.cookies["session"])  # ...then uses the cookie
    headers = {"X-CSRF-Token": me["csrf_token"]}

    assert probe_client.get("/probe").status_code == 200
    for method in ["POST", "PUT", "PATCH", "DELETE"]:
        assert probe_client.request(method, "/probe").status_code == 403, method
        assert probe_client.request(method, "/probe", headers=headers).status_code == 200, method


def test_the_test_database_session_is_what_the_endpoints_use(client, db):
    """Guards the test setup itself: if the override did not work, the tests above would be
    talking to a different database session and could pass or fail for the wrong reasons."""
    assert app.dependency_overrides[get_db]() is db


def test_login_links_are_dated_in_utc(client, outbox, db):
    client.post("/api/auth/email/request", json={"email": "anna@example.com"})
    created = db.scalars(select(LoginToken.created_at)).one()
    assert created.tzinfo is not None
    assert abs(datetime.now(UTC) - created) < timedelta(minutes=1)


# --- Added after the M1.2 review ---------------------------------------------------------


def test_extra_origins_exist_only_in_development():
    production = Settings(
        database_url="postgresql+psycopg://unused",
        app_env="production",
        app_base_url="https://costbook.example/",
        _env_file=None,
    )
    assert production.allowed_origins == {"https://costbook.example"}  # nothing else, no slash

    development = Settings(
        database_url="postgresql+psycopg://unused", app_env="development", _env_file=None
    )
    assert "http://localhost:5173" in development.allowed_origins
    assert "http://localhost:8000" in development.allowed_origins  # the API's own /docs page


def test_a_null_origin_is_refused(client, outbox):
    """Browsers send "Origin: null" from sandboxed or odd contexts. It is not us."""
    response = client.post(
        "/api/auth/email/request", json={"email": "anna@example.com"}, headers={"Origin": "null"}
    )
    assert response.status_code == 403
    assert outbox.sent == []


def test_in_production_mode_logout_clears_the_secure_host_cookie(client, outbox, db):
    """If the clearing cookie had a different name or flags than the real one, the browser
    would keep the signed-in cookie. The test client will not send a Secure cookie over http,
    so the cookie is passed by hand."""
    app.dependency_overrides[get_settings] = lambda: Settings(
        database_url="postgresql+psycopg://unused", app_env="production", _env_file=None
    )
    client.post("/api/auth/email/request", json={"email": "anna@example.com"})
    verified = client.post("/api/auth/email/verify", json={"token": outbox.last_token})
    cookie_value = verified.headers["set-cookie"].split(";")[0].split("=", 1)[1]
    csrf = verified.json()["csrf_token"]

    response = client.post(
        "/api/auth/logout",
        headers={"X-CSRF-Token": csrf, "Cookie": f"__Host-session={cookie_value}"},
    )
    assert response.status_code == 204
    header = response.headers["set-cookie"].lower()
    assert header.startswith("__host-session=")
    assert "secure" in header
    assert "path=/" in header
    assert "max-age=0" in header
    assert count(db, UserSession) == 0
