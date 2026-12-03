from fastapi import FastAPI

from app.api import health

app = FastAPI(title="Costbook API")

# Every API route lives under /api, so the front end's dev server can forward that prefix.
app.include_router(health.router, prefix="/api")
