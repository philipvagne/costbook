import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import auth_service
from app.api.errors import ErrorResponse, error
from app.config import Settings, get_settings
from app.db import get_db
from app.google_login import GoogleLogin, GoogleLoginFailed
from app.mail import EmailSender
from app.models import Membership, User, UserSession, Venue
from app.security import InvalidEmail, normalize_email, same_secret

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
CSRF_HEADER = "X-CSRF-Token"


# --- Shapes of requests and answers (these become the TypeScript types) ------------------


class EmailLinkRequest(BaseModel):
    email: str = Field(max_length=254)


class EmailLinkAccepted(BaseModel):
    # Always the same answer, whether or not an email was really sent.
    status: str = "accepted"


class VerifyLinkRequest(BaseModel):
    token: str = Field(min_length=1, max_length=200)


class UserOut(BaseModel):
    id: uuid.UUID
    email: str
    name: str | None


class VenueOut(BaseModel):
    id: uuid.UUID
    name: str
    role: str


class Me(BaseModel):
    user: UserOut
    venues: list[VenueOut]
    csrf_token: str


# --- Dependencies ------------------------------------------------------------------------


def get_email_sender(request: Request) -> EmailSender:
    """The sender chosen at start-up (tests replace this with a fake)."""
    return request.app.state.email_sender


def session_cookie_name(settings: Settings) -> str:
    # Browsers only accept the "__Host-" prefix on Secure cookies. It pins the cookie to our
    # own host. Development over plain http gets a plain name.
    return "__Host-session" if settings.cookie_secure else "session"


def check_origin(request: Request, settings: Settings = Depends(get_settings)) -> None:
    """Login endpoints have no session yet, so no CSRF token. Instead: a browser always says
    which site a POST came from (the Origin header). If it is not us, refuse. A request with
    no Origin at all is not from a browser (curl, tests), and a forged cross-site request
    from a browser always has one."""
    origin = request.headers.get("origin")
    if origin is not None and origin not in settings.allowed_origins:
        raise error(403, "origin_not_allowed")


@dataclass
class CurrentSession:
    session: UserSession
    user: User


def require_session(
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> CurrentSession:
    """Every route that needs a signed-in user uses this, and nothing else.

    It checks the cookie, and for anything that changes data it also checks the CSRF header,
    so a route cannot be signed-in-only and forget the CSRF check.
    """
    token = request.cookies.get(session_cookie_name(settings))
    session = auth_service.find_session(db, token, utcnow()) if token else None
    if session is None:
        raise error(401, "not_signed_in")
    user = db.get(User, session.user_id)
    if user is None:  # cannot happen (sessions are deleted with their user), but be safe
        raise error(401, "not_signed_in")

    if request.method not in SAFE_METHODS:
        sent = request.headers.get(CSRF_HEADER)
        if sent is None or not same_secret(sent, session.csrf_token):
            raise error(403, "csrf_failed")
    return CurrentSession(session, user)


def utcnow() -> datetime:
    return datetime.now(UTC)


# --- Helpers -----------------------------------------------------------------------------


def build_me(db: Session, current: CurrentSession) -> Me:
    rows = db.execute(
        select(Venue.id, Venue.name, Membership.role)
        .join(Membership, Membership.venue_id == Venue.id)
        .where(Membership.user_id == current.user.id)
        .order_by(Venue.created_at)
    )
    return Me(
        user=UserOut(id=current.user.id, email=current.user.email, name=current.user.name),
        venues=[VenueOut(id=r.id, name=r.name, role=r.role) for r in rows],
        csrf_token=current.session.csrf_token,
    )


def get_google(request: Request) -> GoogleLogin | None:
    """The Google login chosen at start-up, or None when Google sign-in is not set up.
    (Tests replace this with a fake.)"""
    return getattr(request.app.state, "google", None)


def start_session_cookie(response: Response, signed_in: auth_service.SignIn, settings: Settings):
    response.set_cookie(
        value=signed_in.session_token,
        max_age=int(auth_service.SESSION_LIFETIME.total_seconds()),
        **cookie_options(settings),
    )
    response.headers["Cache-Control"] = "no-store"


def cookie_options(settings: Settings) -> dict:
    return {
        "key": session_cookie_name(settings),
        "httponly": True,  # JavaScript on the page cannot read it
        "secure": settings.cookie_secure,  # only sent over https
        "samesite": "lax",  # not sent on cross-site POSTs
        "path": "/",
    }


# --- Routes ------------------------------------------------------------------------------


@router.post(
    "/email/request",
    status_code=202,
    response_model=EmailLinkAccepted,
    responses={403: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
    dependencies=[Depends(check_origin)],
)
def request_email_link(
    body: EmailLinkRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    sender: EmailSender = Depends(get_email_sender),
) -> EmailLinkAccepted:
    """Ask for a login link. The answer is the same whether or not the address is known or
    a rate limit was hit, so this cannot be used to find out anything."""
    try:
        email = normalize_email(body.email)
    except InvalidEmail:
        raise error(422, "invalid_email") from None
    auth_service.request_login_link(db, email, settings.app_base_url, sender, utcnow())
    return EmailLinkAccepted()


@router.post(
    "/email/verify",
    response_model=Me,
    responses={400: {"model": ErrorResponse}, 403: {"model": ErrorResponse}},
    dependencies=[Depends(check_origin)],
)
def verify_email_link(
    body: VerifyLinkRequest,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Me:
    """Use a login link (the front end calls this when the person presses "Sign in")."""
    try:
        signed_in = auth_service.sign_in_with_login_link(db, body.token, utcnow())
    except auth_service.InvalidLoginLink:
        raise error(400, "invalid_login_link") from None
    start_session_cookie(response, signed_in, settings)
    return build_me(db, CurrentSession(signed_in.session, signed_in.user))


@router.get("/me", response_model=Me, responses={401: {"model": ErrorResponse}})
def me(
    response: Response,
    db: Session = Depends(get_db),
    current: CurrentSession = Depends(require_session),
) -> Me:
    """Who is signed in, their venues, and the CSRF value for later requests. The front end
    calls this on every page load."""
    response.headers["Cache-Control"] = "no-store"  # never cache: it holds the CSRF value
    return build_me(db, current)


@router.post(
    "/logout",
    status_code=204,
    responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}},
)
def logout(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    current: CurrentSession = Depends(require_session),
) -> Response:
    auth_service.end_session(db, current.session)
    response = Response(status_code=204)
    response.delete_cookie(**cookie_options(settings))
    return response


# --- Google sign-in ----------------------------------------------------------------------
# These are plain links the browser follows (not API calls from JavaScript), so they answer
# with redirects, also on failure: the person always ends up on a page of ours.


def back_to_login(settings: Settings, error: str) -> RedirectResponse:
    return RedirectResponse(f"{settings.app_base_url.rstrip('/')}/login?error={error}")


@router.get("/google/login", include_in_schema=False)
async def google_login(
    request: Request,
    settings: Settings = Depends(get_settings),
    google: GoogleLogin | None = Depends(get_google),
) -> Response:
    """Send the browser to Google. The callback address must be the one registered in the
    Google console (docs/M1_PLAN.md, section 8)."""
    if google is None:
        return back_to_login(settings, "google_not_available")
    callback = f"{settings.app_base_url.rstrip('/')}/api/auth/google/callback"
    return await google.start(request, callback)


@router.get("/google/callback", include_in_schema=False)
async def google_callback(
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    google: GoogleLogin | None = Depends(get_google),
) -> Response:
    """Google sends the person back here. Check the answer, sign them in, go to the app."""
    if google is None:
        return back_to_login(settings, "google_not_available")
    try:
        claims = await google.finish(request)
        signed_in = auth_service.sign_in_with_google(db, claims, utcnow())
    except GoogleLoginFailed as failure:
        # The reason is for whoever runs the server, never for the person. GoogleLoginFailed
        # carries only our own fixed wording or an error class name, never tokens or codes.
        logger.warning("google login failed: %s", failure)
        return back_to_login(settings, "google_failed")
    except InvalidEmail:
        logger.warning("google login failed: Google sent an invalid email address")
        return back_to_login(settings, "google_failed")
    finally:
        # The redirect cookie has done its job: delete it, whatever happened.
        request.session.clear()
    response = RedirectResponse(f"{settings.app_base_url.rstrip('/')}/")
    start_session_cookie(response, signed_in, settings)
    return response
