"""M3.1b: two people confirm the same invoice at once, and undoing the migration with real data.

Like test_ingredient_concurrency, these really commit to the test database (a race needs two
connections) and remove everything they made afterwards, or the "no rows left behind" guard in
conftest.py fails the test.
"""

import threading
import uuid
from datetime import UTC, datetime

import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, inspect, select
from sqlalchemy.orm import Session

from app import auth_service
from app.clock import get_today
from app.config import get_settings
from app.db import get_db
from app.main import app
from app.models import ROLE_OWNER, Ingredient, IngredientPrice, Invoice, Membership, User, Venue
from tests.ingredient_helpers import TODAY
from tests.invoice_helpers import ingredient_line, invoice
from tests.test_invoice_tables import INVOICE_TABLES
from tests.test_models import alembic_config

THREADS = 6


@pytest.fixture
def committed_venue(test_engine, settings):
    """A user, a venue, one ingredient and a signed-in session, really saved.
    Yields (venue id, ingredient id, cookie, csrf token)."""
    with Session(test_engine) as db:
        user = User(email=f"race-{uuid.uuid4().hex[:12]}@example.com")
        venue = Venue(name="Race")
        db.add_all([user, venue])
        db.flush()
        db.add(Membership(user_id=user.id, venue_id=venue.id, role=ROLE_OWNER))
        ingredient = Ingredient(venue_id=venue.id, name="Läsk", unit_family="volume")
        db.add(ingredient)
        session, token = auth_service.create_session(db, user, datetime.now(UTC))
        csrf_token = session.csrf_token
        ids = (user.id, venue.id, ingredient.id)
        db.commit()

    def real_session():  # every request gets its own database connection, as in real life
        with Session(test_engine) as db:
            yield db

    app.dependency_overrides[get_db] = real_session
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_today] = lambda: TODAY
    yield ids[1], str(ids[2]), token, csrf_token
    app.dependency_overrides.clear()
    with Session(test_engine) as cleanup:
        cleanup.execute(delete(Venue).where(Venue.id == ids[1]))  # takes its rows along
        cleanup.execute(delete(User).where(User.id == ids[0]))
        cleanup.commit()


def _signed_in(token) -> TestClient:
    browser = TestClient(app)
    browser.cookies.set("session", token)
    return browser


def test_the_same_invoice_confirmed_at_once_gives_one_201_and_the_rest_409(
    committed_venue, test_engine
):
    venue_id, ingredient_id, token, csrf_token = committed_venue
    body = invoice([ingredient_line(ingredient_id)])
    barrier = threading.Barrier(THREADS, timeout=10)
    answers: list[tuple[int, str]] = [(0, "")] * THREADS

    def worker(index: int) -> None:
        browser = TestClient(app)
        browser.cookies.set("session", token)
        barrier.wait()
        response = browser.post(
            f"/api/venues/{venue_id}/invoices", json=body, headers={"X-CSRF-Token": csrf_token}
        )
        answers[index] = (response.status_code, response.text)

    threads = [threading.Thread(target=worker, args=(i,), daemon=True) for i in range(THREADS)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    statuses = sorted(status for status, _ in answers)
    assert statuses == [201] + [409] * (THREADS - 1), answers  # never a 500
    assert all("duplicate_invoice" in text for status, text in answers if status == 409)
    with Session(test_engine) as db:
        assert db.scalar(select(func.count()).select_from(Invoice)) == 1
        assert db.scalar(select(func.count()).select_from(IngredientPrice)) == 1  # not 6


def test_undoing_the_migration_removes_invoice_prices_but_keeps_typed_ones(
    committed_venue, test_engine
):
    venue_id, ingredient_id, token, csrf_token = committed_venue
    browser = TestClient(app)
    browser.cookies.set("session", token)
    headers = {"X-CSRF-Token": csrf_token}
    base = f"/api/venues/{venue_id}"
    typed = browser.post(
        f"{base}/ingredients/{ingredient_id}/prices",
        json={"price": "312", "packs": "24", "pack_size": "33", "pack_unit": "cl",
              "effective_on": "2026-06-01"},
        headers=headers,
    )  # fmt: skip
    assert typed.status_code == 201, typed.text
    made = browser.post(
        f"{base}/invoices", json=invoice([ingredient_line(ingredient_id)]), headers=headers
    )
    assert made.status_code == 201, made.text

    config = alembic_config(str(test_engine.url.render_as_string(hide_password=False)))
    try:
        command.downgrade(config, "0004")  # must not fail on the real invoice-made price
        assert INVOICE_TABLES.isdisjoint(inspect(test_engine).get_table_names())
        with Session(test_engine) as db:
            sources = db.scalars(select(IngredientPrice.source)).all()
        assert sources == ["manual"]  # the invoice price went, the typed one stayed
    finally:
        command.upgrade(config, "head")
    assert INVOICE_TABLES <= set(inspect(test_engine).get_table_names())


def test_undoing_0006_keeps_an_attached_pant_line_but_loses_its_link(committed_venue, test_engine):
    from datetime import date
    from decimal import Decimal

    from sqlalchemy import text

    from app.models import InvoiceLine

    venue_id, ingredient_id, _, _ = committed_venue
    with Session(test_engine) as db:
        header = Invoice(
            venue_id=venue_id,
            supplier_name="Pantfirman",
            invoice_number="P-1",
            invoice_date=date(2026, 6, 10),
            total_ex_moms=Decimal("1152"),
        )
        db.add(header)
        db.flush()
        product = InvoiceLine(
            venue_id=venue_id, invoice_id=header.id, position=1, kind="ingredient",
            text="Ljus Lager", line_total=Decimal("1056"), packs=Decimal("96"),
            pack_size=Decimal("33"), pack_unit="cl", ingredient_id=uuid.UUID(ingredient_id),
        )  # fmt: skip
        db.add(product)
        db.flush()
        db.add(
            InvoiceLine(
                venue_id=venue_id, invoice_id=header.id, position=2, kind="pant",
                text="Pant", line_total=Decimal("96"), applies_to_line_id=product.id,
            )
        )  # fmt: skip
        db.commit()

    config = alembic_config(str(test_engine.url.render_as_string(hide_password=False)))
    try:
        command.downgrade(config, "0005")  # must not fail on the attached pant line
        with test_engine.connect() as connection:
            rows = connection.execute(
                text("SELECT kind, applies_to_line_id FROM invoice_lines ORDER BY position")
            ).all()
        assert [(kind, pointer is None) for kind, pointer in rows] == [
            ("ingredient", True),
            ("pant", True),  # the line stayed, the link went
        ]
    finally:
        command.upgrade(config, "head")


def test_undoing_0008_keeps_an_ingredient_an_invoice_made(committed_venue, test_engine):
    from datetime import date
    from decimal import Decimal

    from sqlalchemy import text

    from app.models import Ingredient

    venue_id, _, _, _ = committed_venue
    with Session(test_engine) as db:
        header = Invoice(
            venue_id=venue_id,
            supplier_name="Sirapsfirman",
            invoice_number="S-1",
            invoice_date=date(2026, 6, 10),
            total_ex_moms=Decimal("100"),
        )
        db.add(header)
        db.flush()
        db.add(
            Ingredient(
                venue_id=venue_id,
                name="Sirap",
                unit_family="volume",
                source="invoice",
                created_via_invoice_id=header.id,
            )
        )
        db.commit()

    config = alembic_config(str(test_engine.url.render_as_string(hide_password=False)))
    try:
        command.downgrade(config, "0007")  # must not fail on the invoice-made ingredient
        with test_engine.connect() as connection:
            names = connection.execute(text("SELECT name FROM ingredients")).scalars().all()
        assert "Sirap" in names  # the ingredient stayed, only the note of its origin went
    finally:
        command.upgrade(config, "head")


# --- M3.4b: the same new ingredient made at the same moment --------------------------------------


def _turn_on_auto_add(browser, venue_id, csrf_token):
    response = browser.put(
        f"/api/venues/{venue_id}/settings",
        json={"auto_add_ingredients": True},
        headers={"X-CSRF-Token": csrf_token},
    )
    assert response.status_code == 200, response.text


def _new_ingredient_line(name="Sirap"):
    line = ingredient_line(None, text="Sirap 1l", pack_unit="l", packs="6", pack_size="1")
    line.pop("ingredient_id")
    return {**line, "new_ingredient_name": name}


def test_two_invoices_making_the_same_new_ingredient_at_once_share_one(
    committed_venue, test_engine
):
    venue_id, _, token, csrf_token = committed_venue
    _turn_on_auto_add(_signed_in(token), venue_id, csrf_token)
    barrier = threading.Barrier(2, timeout=10)
    answers: list[tuple[int, dict]] = [(0, {})] * 2

    def worker(index: int) -> None:
        browser = _signed_in(token)
        body = invoice([_new_ingredient_line()], invoice_number=f"RACE-{index}")
        barrier.wait()
        response = browser.post(
            f"/api/venues/{venue_id}/invoices", json=body, headers={"X-CSRF-Token": csrf_token}
        )
        answers[index] = (response.status_code, response.json())

    threads = [threading.Thread(target=worker, args=(i,), daemon=True) for i in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert [status for status, _ in answers] == [201, 201], answers  # never a 500
    ids = {body["lines"][0]["ingredient"]["id"] for _, body in answers}
    assert len(ids) == 1  # both lines use the one ingredient
    with Session(test_engine) as db:
        names = db.scalars(select(Ingredient.name).where(Ingredient.name == "Sirap")).all()
    assert names == ["Sirap"]  # one, not two
    created_here = [body["lines"][0]["ingredient"]["created_here"] for _, body in answers]
    assert sorted(created_here) == [False, True]  # only the invoice that won made it


def test_a_same_name_rival_committed_just_before_the_insert_is_linked(
    committed_venue, test_engine, monkeypatch
):
    from app.api import invoices as invoices_module

    venue_id, _, token, csrf_token = committed_venue
    browser = _signed_in(token)
    _turn_on_auto_add(browser, venue_id, csrf_token)
    original = invoices_module.make_new_ingredients

    def late_rival(scope, checked, invoice_row):
        with Session(test_engine) as other:  # the rival commits after our check, before our insert
            other.add(Ingredient(venue_id=venue_id, name="Sirap", unit_family="volume"))
            other.commit()
        return original(scope, checked, invoice_row)

    monkeypatch.setattr(invoices_module, "make_new_ingredients", late_rival)
    saved = browser.post(
        f"/api/venues/{venue_id}/invoices",
        json=invoice([_new_ingredient_line()]),
        headers={"X-CSRF-Token": csrf_token},
    )
    assert saved.status_code == 201, saved.text  # the transaction was not poisoned
    assert saved.json()["lines"][0]["ingredient"]["created_here"] is False
    with Session(test_engine) as db:
        assert db.scalars(select(Ingredient.name).where(Ingredient.name == "Sirap")).all() == [
            "Sirap"
        ]
        assert db.scalar(select(func.count()).select_from(Invoice)) == 1


def test_a_rival_of_another_family_refuses_the_whole_save(
    committed_venue, test_engine, monkeypatch
):
    from app.api import invoices as invoices_module

    venue_id, _, token, csrf_token = committed_venue
    browser = _signed_in(token)
    _turn_on_auto_add(browser, venue_id, csrf_token)
    original = invoices_module.make_new_ingredients

    def late_rival(scope, checked, invoice_row):
        with Session(test_engine) as other:
            other.add(Ingredient(venue_id=venue_id, name="Sirap", unit_family="weight"))
            other.commit()
        return original(scope, checked, invoice_row)

    monkeypatch.setattr(invoices_module, "make_new_ingredients", late_rival)
    refused = browser.post(
        f"/api/venues/{venue_id}/invoices",
        json=invoice([_new_ingredient_line()]),
        headers={"X-CSRF-Token": csrf_token},
    )
    assert refused.status_code == 409
    assert refused.json()["detail"]["code"] == "duplicate_ingredient_name"
    with Session(test_engine) as db:
        assert db.scalar(select(func.count()).select_from(Invoice)) == 0  # nothing kept
