import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api import (
    auth,
    errors,
    health,
    imports,
    ingredients,
    invoices,
    match_memory,
    units,
    venue_settings,
    venues,
)
from app.config import get_settings
from app.extraction import build_extractor
from app.google_login import AuthlibGoogleLogin, RedirectCookieOnGoogleRoutes
from app.mail import build_email_sender, check_startup_settings


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # Runs once when the app starts. Unsafe settings stop the start here, with a clear message.
    settings = get_settings()
    check_startup_settings(settings)
    app.state.email_sender = build_email_sender(settings)
    app.state.extractor = build_extractor(settings)  # the fake is refused outside development
    # Google sign-in exists only when all its settings are present (checked just above).
    app.state.google = (
        AuthlibGoogleLogin(settings.google_client_id, settings.google_client_secret)
        if settings.google_enabled
        else None
    )
    yield


# Every route can answer 422 for a request it cannot understand, always in the common shape.
app = FastAPI(
    title="Costbook API",
    lifespan=lifespan,
    responses={422: {"model": errors.ErrorResponse}},
)
errors.register(app)

# Every API route lives under /api, so the front end's dev server can forward that prefix.
app.include_router(health.router, prefix="/api")
app.include_router(auth.router, prefix="/api")
app.include_router(venues.router, prefix="/api")
app.include_router(units.router, prefix="/api")
app.include_router(ingredients.router, prefix="/api")
app.include_router(invoices.router, prefix="/api")
app.include_router(match_memory.router, prefix="/api")
app.include_router(imports.router, prefix="/api")
app.include_router(venue_settings.router, prefix="/api")

# The short-lived cookie Authlib needs during the Google redirect (see google_login.py). With no
# SESSION_SECRET, Google sign-in is off, and a throwaway secret is used that nothing relies on.
_settings = get_settings()
app.add_middleware(
    RedirectCookieOnGoogleRoutes,
    secret_key=_settings.session_secret or secrets.token_urlsafe(48),
    secure=_settings.cookie_secure,
)
