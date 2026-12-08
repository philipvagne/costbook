"""M3.5: the import_batches table. The DATABASE must refuse bad rows, whatever the code does."""

from datetime import UTC, datetime

from alembic import command
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models import ImportBatch
from tests.test_ingredient_tables import refuses
from tests.test_invoice_concurrency import committed_venue  # noqa: F401  (a pytest fixture)
from tests.test_invoice_tables import make_invoice
from tests.test_models import alembic_config, make_venue


def make_batch(db, venue, **changes) -> ImportBatch:
    values = {"venue_id": venue.id, "kind": "invoice", "extractor": "fake"}
    values.update(changes)
    batch = ImportBatch(**values)
    db.add(batch)
    db.flush()
    return batch


def test_a_fresh_batch_is_unconfirmed(db):
    batch = make_batch(db, make_venue(db), proposed={"lines": []}, tokens_in=0, tokens_out=0)
    assert batch.created_at is not None
    assert batch.accepted is None and batch.invoice_id is None and batch.confirmed_at is None


def test_a_failed_attempt_may_have_no_result(db):
    assert make_batch(db, make_venue(db), proposed=None).proposed is None


def test_a_confirmed_batch_points_at_its_invoice(db):
    venue = make_venue(db)
    invoice = make_invoice(db, venue)
    batch = make_batch(
        db,
        venue,
        proposed={"lines": []},
        accepted={"lines": []},
        confirmed_at=datetime.now(UTC),
        invoice_id=invoice.id,
    )
    assert batch.invoice_id == invoice.id


def test_the_database_refuses_an_unknown_kind(db):
    refuses(db, lambda: make_batch(db, make_venue(db), kind="recipe"), "ck_import_batches_kind")


def test_accepted_and_confirmed_at_come_together(db):
    venue = make_venue(db)
    because = "ck_import_batches_accepted_iff_confirmed"
    refuses(db, lambda: make_batch(db, venue, accepted={"lines": []}), because)
    refuses(db, lambda: make_batch(db, venue, confirmed_at=datetime.now(UTC)), because)


def test_an_unconfirmed_batch_cannot_point_at_an_invoice(db):
    venue = make_venue(db)
    invoice = make_invoice(db, venue)
    refuses(
        db,
        lambda: make_batch(db, venue, invoice_id=invoice.id),
        "ck_import_batches_invoice_only_when_confirmed",
    )


def test_token_counts_cannot_be_negative(db):
    refuses(
        db,
        lambda: make_batch(db, make_venue(db), tokens_in=-1),
        "ck_import_batches_tokens_not_negative",
    )


def test_a_batch_cannot_point_at_an_invoice_of_another_venue(db):  # allow-list: invoice_id
    a, b = make_venue(db, "A"), make_venue(db, "B")
    invoice_of_b = make_invoice(db, b)
    refuses(
        db,
        lambda: make_batch(
            db,
            a,
            proposed={},
            accepted={},
            confirmed_at=datetime.now(UTC),
            invoice_id=invoice_of_b.id,
        ),
        "fk_import_batches_venue_id_invoices",
    )


def test_an_invoice_that_a_batch_points_at_cannot_be_deleted_by_itself(db):
    venue = make_venue(db)
    invoice = make_invoice(db, venue)
    make_batch(
        db, venue, proposed={}, accepted={}, confirmed_at=datetime.now(UTC), invoice_id=invoice.id
    )
    refuses(db, lambda: db.execute(text("DELETE FROM invoices WHERE id = :i"), {"i": invoice.id}))


def test_deleting_a_venue_removes_its_batches_and_their_invoices(db):
    venue, other = make_venue(db), make_venue(db, "Other")
    invoice = make_invoice(db, venue)
    make_batch(
        db, venue, proposed={}, accepted={}, confirmed_at=datetime.now(UTC), invoice_id=invoice.id
    )
    make_batch(db, other)
    db.execute(text("DELETE FROM venues WHERE id = :v"), {"v": venue.id})
    assert db.execute(text("SELECT count(*) FROM import_batches")).scalar() == 1
    assert db.execute(text("SELECT count(*) FROM invoices")).scalar() == 0


def test_undoing_0009_drops_only_the_batches(committed_venue, test_engine):  # noqa: F811
    venue_id, _, _, _ = committed_venue
    with Session(test_engine) as db:
        db.add(ImportBatch(venue_id=venue_id, kind="invoice", extractor="fake"))
        db.commit()
    config = alembic_config(str(test_engine.url.render_as_string(hide_password=False)))
    try:
        command.downgrade(config, "0008")
        with test_engine.connect() as connection:
            tables = (
                connection.execute(
                    text(
                        "SELECT table_name FROM information_schema.tables "
                        "WHERE table_schema = 'public'"
                    )
                )
                .scalars()
                .all()
            )
        assert "import_batches" not in tables
        assert "invoices" in tables
    finally:
        command.upgrade(config, "head")
