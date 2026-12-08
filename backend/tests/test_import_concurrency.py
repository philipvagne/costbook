"""M3.5: many uploads at once must not slip past the daily limit. Really commits (a race needs
several connections); the committed_venue fixture removes everything afterwards."""

import threading

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.imports import DAILY_LIMIT
from app.main import app
from app.models import ImportBatch
from tests.invoice_helpers import pdf
from tests.test_invoice_concurrency import committed_venue  # noqa: F401  (a pytest fixture)

THREADS = DAILY_LIMIT + 6


def test_parallel_uploads_cannot_pass_the_daily_limit(committed_venue, test_engine):  # noqa: F811
    venue_id, _, token, csrf_token = committed_venue
    barrier = threading.Barrier(THREADS, timeout=10)
    statuses = [0] * THREADS

    def worker(index: int) -> None:
        browser = TestClient(app)
        browser.cookies.set("session", token)
        barrier.wait()
        response = browser.post(
            f"/api/venues/{venue_id}/imports/invoices",
            content=pdf("SCENARIO: clean"),
            headers={"X-CSRF-Token": csrf_token, "Content-Type": "application/pdf"},
        )
        statuses[index] = response.status_code

    threads = [threading.Thread(target=worker, args=(i,), daemon=True) for i in range(THREADS)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)

    assert sorted(statuses) == [200] * DAILY_LIMIT + [429] * (THREADS - DAILY_LIMIT), statuses
    with Session(test_engine) as db:
        assert db.scalar(select(func.count()).select_from(ImportBatch)) == DAILY_LIMIT
