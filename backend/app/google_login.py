"""Sign in with Google (OpenID Connect), behind a small interface.

The real class uses Authlib. Tests use a fake that returns chosen answers, plus separate tests
that run Authlib's real ID-token checks with a locally made key (tests/test_google_login.py).
The real round trip to Google can only be tried by hand (docs/M1_PLAN.md, section 8).
"""

from collections.abc import Mapping
from typing import Any, NamedTuple, Protocol

from authlib.integrations.starlette_client import OAuth
from starlette.middleware.sessions import SessionMiddleware
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp, Receive, Scope, Send

GOOGLE_METADATA_URL = "https://accounts.google.com/.well-known/openid-configuration"
GOOGLE_ISSUERS = {"https://accounts.google.com", "accounts.google.com"}

# The paths where the redirect cookie exists. Nowhere else in the API sees it.
GOOGLE_PATH = "/api/auth/google"
REDIRECT_COOKIE_NAME = "google_login"
REDIRECT_COOKIE_LIFETIME_SECONDS = 5 * 60  # the redirect to Google and back takes seconds


class GoogleLoginFailed(Exception):
    """Anything wrong with the Google answer. The person only sees "Google sign-in failed";
    the reason is never shown (it could help an attacker). It is logged as a warning, so the
    message must be our own fixed wording or an error class name: never a token, a code or the
    text of another exception."""


class GoogleClaims(NamedTuple):
    """What we learn about a person from Google, after it has been checked."""

    subject: str  # Google's own stable id ("sub"); it never changes, unlike the email
    email: str
    name: str | None


class GoogleLogin(Protocol):
    async def start(self, request: Request, redirect_uri: str) -> Response: ...

    async def finish(self, request: Request) -> GoogleClaims: ...


def check_claims(info: Mapping[str, Any] | None, client_id: str) -> GoogleClaims:
    """Our own checks on the ID token's contents. (Authlib has already checked the signature,
    the expiry, the nonce, and that the token is for our client; we check again anyway, because
    a mistake here would let the wrong person in.)"""
    if not info:
        raise GoogleLoginFailed("no ID token claims")
    if info.get("iss") not in GOOGLE_ISSUERS:
        raise GoogleLoginFailed("wrong issuer")
    audience = info.get("aud")
    audiences = audience if isinstance(audience, list) else [audience]
    if client_id not in audiences:
        raise GoogleLoginFailed("token is not for this app")
    subject = info.get("sub")
    email = info.get("email")
    if not isinstance(subject, str) or not subject or not isinstance(email, str) or not email:
        raise GoogleLoginFailed("missing sub or email")
    # `is not True` on purpose: a missing value, "true" as text or anything else is refused.
    if info.get("email_verified") is not True:
        raise GoogleLoginFailed("email is not verified by Google")
    name = info.get("name")
    return GoogleClaims(subject=subject, email=email, name=name if isinstance(name, str) else None)


def build_google_client(client_id: str, client_secret: str, **overrides: Any):
    """The Authlib client for Google. `overrides` is only for tests (a local key instead of
    Google's published keys)."""
    options: dict[str, Any] = {
        "server_metadata_url": GOOGLE_METADATA_URL,
        "client_kwargs": {
            "scope": "openid email profile",
            "code_challenge_method": "S256",  # PKCE
        },
    }
    options.update(overrides)
    return OAuth().register(
        name="google", client_id=client_id, client_secret=client_secret, **options
    )


class AuthlibGoogleLogin:
    def __init__(self, client_id: str, client_secret: str) -> None:
        self.client_id = client_id
        self.client = build_google_client(client_id, client_secret)

    async def start(self, request: Request, redirect_uri: str) -> Response:
        # Authlib makes state, nonce and a PKCE challenge, stores them in the redirect cookie
        # (request.session) and sends the browser to Google.
        return await self.client.authorize_redirect(request, redirect_uri)

    async def finish(self, request: Request) -> GoogleClaims:
        try:
            # Checks state, trades the code for tokens (with the PKCE verifier), then checks
            # the ID token: signature, issuer, audience, expiry and nonce.
            token = await self.client.authorize_access_token(request)
        except Exception as problem:  # noqa: BLE001 - any failure at all means "not signed in"
            # Wrong state, a bad ID token, Google unreachable or down: all the same to the person.
            # Only the kind of error is kept; its text could contain tokens, so it is never kept.
            raise GoogleLoginFailed(type(problem).__name__) from None
        return check_claims(token.get("userinfo"), self.client_id)


class RedirectCookieOnGoogleRoutes:
    """Starlette's SessionMiddleware, but only for the Google login routes.

    Authlib needs a signed cookie for the few seconds of the redirect. This keeps it small:
    it exists only on /api/auth/google/..., lasts 5 minutes, is Secure in production, and the
    callback deletes it. Every other request never sees it and never sets it.
    """

    def __init__(self, app: ASGIApp, secret_key: str, secure: bool) -> None:
        self.app = app
        self.with_cookie = SessionMiddleware(
            app,
            secret_key=secret_key,
            session_cookie=REDIRECT_COOKIE_NAME,
            max_age=REDIRECT_COOKIE_LIFETIME_SECONDS,
            path=GOOGLE_PATH,  # the browser only sends it to these routes
            same_site="lax",  # must be lax: Google sends the person back with a link click
            https_only=secure,
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and (scope["path"] + "/").startswith(GOOGLE_PATH + "/"):
            await self.with_cookie(scope, receive, send)
        else:
            await self.app(scope, receive, send)
