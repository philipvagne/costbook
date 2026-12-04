from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api import auth, errors, health, venues
from app.config import get_settings
from app.mail import build_email_sender, check_startup_settings


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # Runs once when the app starts. Unsafe settings stop the start here, with a clear message.
    settings = get_settings()
    check_startup_settings(settings)
    app.state.email_sender = build_email_sender(settings)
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
