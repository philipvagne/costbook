"""Google sign-in. Everything except the real round trip to Google (that is a by-hand check)."""

import asyncio
import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from joserfc import jwt
from joserfc.jwk import RSAKey
from starlette.requests import Request
from starlette.responses import RedirectResponse

from app.api import auth
from app.api.auth import get_google
from app.config import Settings, get_settings
from app.db import get_db
from app.google_login import (
    GOOGLE_PATH,
    AuthlibGoogleLogin,
    GoogleClaims,
    GoogleLoginFailed,
    RedirectCookieOnGoogleRoutes,
    build_google_client,
    check_claims,
)
from app.main import app
from app.models import LoginIdentity, User, UserSession
from tests.helpers import count, sign_in

CLIENT_ID = "our-client.apps.googleusercontent.com"
GOOD = {
    "iss": "https://accounts.google.com",
    "aud": CLIENT_ID,
    "sub": "google-sub-1",
    "email": "anna@example.com",
    "email_verified": True,
    "name": "Anna",
}


# --- The checks on what Google says ------------------------------------------------------


def test_good_claims_are_accepted():
    claims = check_claims(GOOD, CLIENT_ID)
    assert claims == GoogleClaims("google-sub-1", "anna@example.com", "Anna")


@pytest.mark.parametrize(
    "change",
    [
        {"email_verified": False},
        {"email_verified": "true"},  # text is not the same as yes
        {"email_verified": None},
        {"iss": "https://evil.example"},
        {"aud": "someone-elses-client"},
        {"aud": ["someone-elses-client"]},
        {"sub": ""},
        {"sub": None},
        {"email": ""},
        {"email": None},
    ],
)
def test_bad_claims_are_refused(change):
    with pytest.raises(GoogleLoginFailed):
        check_claims({**GOOD, **change}, CLIENT_ID)


def test_missing_claims_are_refused():
    for nothing in (None, {}):
        with pytest.raises(GoogleLoginFailed):
            check_claims(nothing, CLIENT_ID)
    missing = {k: v for k, v in GOOD.items() if k != "email_verified"}
    with pytest.raises(GoogleLoginFailed):
        check_claims(missing, CLIENT_ID)


def test_audience_may_be_a_list_that_contains_our_client():
    assert check_claims({**GOOD, "aud": ["x", CLIENT_ID]}, CLIENT_ID).subject == "google-sub-1"


# --- Authlib's own ID-token checks, with a key made for the test --------------------------
# We cannot call Google here, but we can give the real Authlib client a key of our own and
# sign ID tokens with it. This proves the library is set up to refuse a wrong nonce, a wrong
# audience, a wrong issuer, an expired token and a forged signature.

KEY = RSAKey.generate_key(2048, parameters={"kid": "test-key"})
OTHER_KEY = RSAKey.generate_key(2048, parameters={"kid": "test-key"})
NONCE = "the-nonce-we-sent"


def make_id_token(key=KEY, **changes) -> str:
    now = int(time.time())
    payload = {**GOOD, "iat": now, "exp": now + 600, "nonce": NONCE, **changes}
    return jwt.encode({"alg": "RS256", "kid": "test-key"}, payload, key)


def parse(id_token: str, nonce: str = NONCE):
    client = build_google_client(
        CLIENT_ID,
        "secret",
        server_metadata_url=None,
        issuer="https://accounts.google.com",
        authorize_url="https://accounts.google.com/o/oauth2/v2/auth",
        access_token_url="https://oauth2.googleapis.com/token",
        jwks={"keys": [KEY.as_dict(private=False)]},
    )
    token = {"id_token": id_token, "access_token": "unused"}
    return asyncio.run(client.parse_id_token(token, nonce))


def test_authlib_accepts_a_good_token():
    assert parse(make_id_token())["sub"] == "google-sub-1"


@pytest.mark.parametrize(
    "token_changes, nonce",
    [
        ({}, "a-different-nonce"),  # wrong nonce (replayed token)
        ({"aud": "someone-elses-client"}, NONCE),  # wrong audience
        ({"iss": "https://evil.example"}, NONCE),  # wrong issuer
        ({"exp": 1}, NONCE),  # expired
    ],
)
def test_authlib_refuses_bad_tokens(token_changes, nonce):
    with pytest.raises(Exception):  # noqa: B017 - Authlib has several error classes for this
        parse(make_id_token(**token_changes), nonce)


def test_authlib_refuses_a_token_signed_with_another_key():
    with pytest.raises(Exception):  # noqa: B017
        parse(make_id_token(key=OTHER_KEY))


def test_a_network_failure_at_google_becomes_a_normal_failed_login():
    from app.google_login import AuthlibGoogleLogin

    class Unreachable:
        async def authorize_access_token(self, request):
            raise ConnectionError("secret-looking text that must never be kept")

    google = AuthlibGoogleLogin(CLIENT_ID, "secret")  # pragma: allowlist secret
    google.client = Unreachable()
    with pytest.raises(GoogleLoginFailed) as caught:
        asyncio.run(google.finish(None))
    assert "secret-looking" not in str(caught.value)


def test_a_google_outage_during_the_callback_ends_on_the_login_page(client, db):
    class Down:
        async def start(self, request, redirect_uri): ...

        async def finish(self, request):
            raise GoogleLoginFailed("ConnectError")

    use_google(Down())
    assert callback(client).headers["location"].endswith("error=google_failed")
    assert count(db, User) == 0


def test_the_reason_is_logged_as_a_warning_but_never_shown(client, caplog):
    use_google(FakeGoogle(fail=True))
    with caplog.at_level("WARNING", logger="app.api.auth"):
        response = callback(client)
    assert "google login failed: pretend failure" in caplog.text
    assert "pretend" not in response.headers["location"]


def test_an_exception_text_from_google_is_not_logged():
    # What reaches the log is only what GoogleLoginFailed carries: the error class name.
    google = AuthlibGoogleLogin(CLIENT_ID, "secret")  # pragma: allowlist secret

    class Broken:
        async def authorize_access_token(self, request):
            raise ConnectionError("token=abc123 code=xyz")

    google.client = Broken()
    with pytest.raises(GoogleLoginFailed) as caught:
        asyncio.run(google.finish(None))
    assert str(caught.value) == "ConnectionError"


def test_a_bad_google_address_is_logged_without_the_address(client, caplog):
    use_google(FakeGoogle(GoogleClaims("sub-x", "not-an-email", None)))
    with caplog.at_level("WARNING", logger="app.api.auth"):
        callback(client)
    assert "invalid email address" in caplog.text
    assert "not-an-email" not in caplog.text


# --- The routes, with a fake Google ------------------------------------------------------


class FakeGoogle:
    def __init__(self, claims: GoogleClaims | None = None, fail: bool = False) -> None:
        self.claims = claims
        self.fail = fail
        self.redirect_uri: str | None = None

    async def start(self, request, redirect_uri):
        self.redirect_uri = redirect_uri
        request.session["state"] = "pretend-state"  # like Authlib, uses the redirect cookie
        return RedirectResponse("https://accounts.google.test/auth")

    async def finish(self, request):
        if self.fail:
            raise GoogleLoginFailed("pretend failure")
        return self.claims


ANNA = GoogleClaims("google-sub-1", "anna@example.com", "Anna")


def use_google(fake) -> None:
    app.dependency_overrides[get_google] = lambda: fake


def callback(client: TestClient):
    return client.get("/api/auth/google/callback?code=x&state=y", follow_redirects=False)


def test_login_sends_the_browser_to_google_with_our_callback_address(client):
    fake = FakeGoogle(ANNA)
    use_google(fake)
    response = client.get("/api/auth/google/login", follow_redirects=False)
    assert response.status_code in (302, 307)
    assert response.headers["location"].startswith("https://accounts.google.test/")
    assert fake.redirect_uri == "http://localhost:5173/api/auth/google/callback"


def test_without_google_settings_the_person_is_sent_back_with_a_message(client):
    use_google(None)
    for path in ("/api/auth/google/login", "/api/auth/google/callback"):
        response = client.get(path, follow_redirects=False)
        assert (
            response.headers["location"] == "http://localhost:5173/login?error=google_not_available"
        )


def test_a_new_person_is_signed_in_and_gets_an_account(client, db):
    use_google(FakeGoogle(ANNA))
    response = callback(client)
    assert response.status_code in (302, 307)
    assert response.headers["location"] == "http://localhost:5173/"
    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["user"]["email"] == "anna@example.com"
    assert count(db, User) == 1 and count(db, LoginIdentity) == 1


def test_the_session_cookie_is_http_only_and_not_readable_by_scripts(client):
    use_google(FakeGoogle(ANNA))
    cookie = callback(client).headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie


def test_google_and_an_email_link_with_the_same_address_are_the_same_account(client, outbox, db):
    first = sign_in(client, outbox, "anna@example.com")  # an email link first
    client.cookies.clear()
    use_google(FakeGoogle(ANNA))
    callback(client)
    second = client.get("/api/auth/me").json()
    assert second["user"]["id"] == first["user"]["id"]
    assert count(db, User) == 1
    assert count(db, LoginIdentity) == 1  # the Google account was attached to the same user


def test_the_other_way_round_google_first_then_an_email_link(client, outbox, db):
    use_google(FakeGoogle(ANNA))
    callback(client)
    google_id = client.get("/api/auth/me").json()["user"]["id"]
    client.cookies.clear()
    link_id = sign_in(client, outbox, "anna@example.com")["user"]["id"]
    assert link_id == google_id and count(db, User) == 1


def test_the_google_address_is_tidied_like_every_other_email(client, db):
    use_google(FakeGoogle(GoogleClaims("sub-2", "  Bo@Example.COM ", None)))
    callback(client)
    assert client.get("/api/auth/me").json()["user"]["email"] == "bo@example.com"


def test_the_same_google_account_with_a_new_email_is_still_the_same_user(client, db):
    use_google(FakeGoogle(ANNA))
    callback(client)
    first = client.get("/api/auth/me").json()["user"]["id"]
    client.cookies.clear()
    use_google(FakeGoogle(GoogleClaims("google-sub-1", "anna.new@example.com", "Anna")))
    callback(client)
    assert client.get("/api/auth/me").json()["user"]["id"] == first
    assert count(db, User) == 1


def test_two_different_google_accounts_are_two_users(client, db):
    use_google(FakeGoogle(ANNA))
    callback(client)
    client.cookies.clear()
    use_google(FakeGoogle(GoogleClaims("sub-b", "bo@example.com", "Bo")))
    callback(client)
    assert count(db, User) == 2


def test_a_failed_google_answer_signs_nobody_in_and_creates_nothing(client, db):
    use_google(FakeGoogle(fail=True))
    response = callback(client)
    assert response.headers["location"] == "http://localhost:5173/login?error=google_failed"
    assert client.get("/api/auth/me").status_code == 401
    assert count(db, User) == 0 and count(db, UserSession) == 0


def test_a_google_answer_that_is_not_a_valid_email_is_refused(client, db):
    use_google(FakeGoogle(GoogleClaims("sub-x", "not-an-email", None)))
    assert callback(client).headers["location"].endswith("error=google_failed")
    assert count(db, User) == 0


def test_the_google_user_can_sign_out_like_anyone_else(client):
    use_google(FakeGoogle(ANNA))
    callback(client)
    me = client.get("/api/auth/me").json()
    out = client.post("/api/auth/logout", headers={"X-CSRF-Token": me["csrf_token"]})
    assert out.status_code == 204
    assert client.get("/api/auth/me").status_code == 401


def test_a_failed_callback_never_replaces_an_existing_session(client, outbox):
    sign_in(client, outbox, "anna@example.com")
    use_google(FakeGoogle(fail=True))
    callback(client)
    assert client.get("/api/auth/me").status_code == 200  # still signed in, nothing replaced


def test_login_never_reveals_the_provider_error(client):
    use_google(FakeGoogle(fail=True))
    response = callback(client)
    assert "pretend" not in response.headers["location"]


# --- The short-lived redirect cookie ------------------------------------------------------


def mini_app(secure: bool, fake, db) -> TestClient:
    """The auth routes plus only the redirect-cookie middleware, to look at that cookie alone.
    It uses the test's own rolled-back session: without that, the real callback would commit a
    user into the real database (it did, until M2.2)."""
    small = FastAPI()
    small.include_router(auth.router, prefix="/api")
    small.add_middleware(RedirectCookieOnGoogleRoutes, secret_key="s" * 40, secure=secure)
    test_settings = Settings(
        database_url="postgresql+psycopg://unused",
        app_env="development",
        cookie_secure=False,
        _env_file=None,
    )
    small.dependency_overrides[get_settings] = lambda: test_settings
    small.dependency_overrides[get_google] = lambda: fake
    small.dependency_overrides[get_db] = lambda: db
    return TestClient(small)


def test_the_redirect_cookie_is_short_lived_scoped_and_secure_in_production(db):
    response = mini_app(True, FakeGoogle(ANNA), db).get(
        "/api/auth/google/login", follow_redirects=False
    )
    cookie = response.headers["set-cookie"]
    assert cookie.startswith("google_login=")
    lowered = cookie.lower()
    assert "max-age=300" in lowered  # five minutes
    assert f"path={GOOGLE_PATH}".lower() in lowered  # only sent to the Google routes
    assert "httponly" in lowered and "samesite=lax" in lowered
    assert "secure" in lowered.replace("samesite", "")


def test_the_redirect_cookie_is_not_secure_only_when_cookies_are_allowed_insecure(db):
    response = mini_app(False, FakeGoogle(ANNA), db).get(
        "/api/auth/google/login", follow_redirects=False
    )
    assert "secure" not in response.headers["set-cookie"].lower().replace("samesite", "")


def test_the_callback_deletes_the_redirect_cookie(db):
    web = mini_app(False, FakeGoogle(ANNA), db)
    web.get("/api/auth/google/login", follow_redirects=False)  # the cookie is now in the jar
    response = callback(web)
    deleted = [c for c in response.headers.get_list("set-cookie") if c.startswith("google_login=")]
    assert deleted, "the callback must delete the redirect cookie"
    assert "max-age=0" in deleted[0].lower() or "1970" in deleted[0]


def test_outside_the_google_routes_the_redirect_cookie_cannot_even_be_written(db):
    web = mini_app(False, FakeGoogle(ANNA), db)

    @web.app.get("/api/not-google")
    def sneaky(request: Request):
        request.session["x"] = "y"  # would set the cookie if the middleware covered this route

    with pytest.raises(AssertionError, match="SessionMiddleware"):
        web.get("/api/not-google")


def test_other_routes_never_set_or_need_the_redirect_cookie(db):
    web = mini_app(False, FakeGoogle(ANNA), db)
    response = web.get("/api/auth/me")  # signed out: 401, and no cookie of any kind
    assert response.status_code == 401
    assert "set-cookie" not in response.headers


def test_the_real_app_only_uses_the_redirect_cookie_on_google_routes(client):
    for path in ("/api/health", "/api/auth/me"):
        assert "google_login" not in client.get(path).headers.get("set-cookie", "")


def test_a_forged_redirect_cookie_does_nothing_on_other_routes(client):
    client.cookies.set("google_login", "forged")
    assert client.get("/api/auth/me").status_code == 401  # ignored, no crash
