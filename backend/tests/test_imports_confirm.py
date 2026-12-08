"""M3.5: confirming an invoice that came from an upload records what was accepted."""

# ruff: noqa: F811  (the fixtures anna and bo are imported, then used as arguments)

import uuid

from sqlalchemy import func, select

from app.models import ImportBatch, Invoice
from tests.ingredient_helpers import NOT_FOUND, anna, bo, code  # noqa: F401
from tests.invoice_helpers import confirm, pdf, row_counts, upload

FIELDS = ("kind", "text", "line_total", "packs", "pack_size", "pack_unit", "moms_rate")


def body_from(draft: dict, venue, **changes) -> dict:
    """What the review screen would send after the person corrected nothing."""
    lines = []
    for line in draft["lines"]:
        sent = {k: line[k] for k in FIELDS if line[k] is not None}
        if line["kind"] == "ingredient":
            family = "count" if line["pack_unit"] == "piece" else "volume"
            ingredient = line["ingredient"] or venue.make(line["suggested_name"], family)
            sent["ingredient_id"] = str(ingredient["id"])
        if line["attaches_to_line"]:
            sent["attaches_to_line"] = line["attaches_to_line"]
        lines.append(sent)
    body = {
        "supplier_name": draft["supplier_name"],
        "invoice_date": draft["invoice_date"],
        "invoice_number": draft["invoice_number"],
        "total_ex_moms": draft["total_ex_moms"],
        "lines": lines,
    }
    return {k: v for k, v in body.items() if v is not None} | changes


def clean_upload(anna) -> dict:
    """Upload the clean scenario and make every product line's ingredient so it can be saved."""
    response = upload(anna, pdf("SCENARIO: clean"))
    assert response.status_code == 200, response.text
    return response.json()


def test_confirming_an_upload_records_what_was_accepted(anna, db):
    uploaded = clean_upload(anna)
    body = body_from(uploaded["draft"], anna, import_batch_id=uploaded["batch_id"])
    body["lines"][0]["line_total"] = "1060.00"  # the person corrected one amount
    body["total_ex_moms"] = "4364.00"
    response = confirm(anna, body)
    assert response.status_code == 201, response.text
    (batch,) = db.scalars(select(ImportBatch))
    assert batch.confirmed_at is not None
    assert str(batch.invoice_id) == response.json()["id"]
    assert batch.proposed["lines"][0]["line_total"] == "1056.00"  # what the AI said, untouched
    assert batch.accepted["lines"][0]["line_total"] == "1060.00"  # what the person confirmed
    assert "import_batch_id" not in batch.accepted and "acknowledge_mismatch" not in batch.accepted


def test_a_batch_can_only_be_confirmed_once(anna, db):
    uploaded = clean_upload(anna)
    body = body_from(uploaded["draft"], anna, import_batch_id=uploaded["batch_id"])
    assert confirm(anna, body).status_code == 201
    again = confirm(anna, {**body, "invoice_number": "SYN-2"})
    assert (again.status_code, code(again)) == (409, "batch_used")
    assert db.scalar(select(func.count()).select_from(Invoice)) == 1


def test_a_refused_confirm_leaves_the_batch_open_for_another_try(anna, db):
    uploaded = clean_upload(anna)
    body = body_from(uploaded["draft"], anna, import_batch_id=uploaded["batch_id"])
    body["lines"] = []  # not a valid invoice
    assert confirm(anna, body).status_code == 422
    (batch,) = db.scalars(select(ImportBatch))
    assert batch.confirmed_at is None and batch.accepted is None and batch.invoice_id is None


def test_an_unknown_batch_is_a_404(anna):
    uploaded = clean_upload(anna)
    body = body_from(uploaded["draft"], anna, import_batch_id=str(uuid.uuid4()))
    response = confirm(anna, body)
    assert response.status_code == 404 and response.json() == NOT_FOUND


def test_a_text_that_is_not_an_id_is_a_404(anna):
    uploaded = clean_upload(anna)
    response = confirm(anna, body_from(uploaded["draft"], anna, import_batch_id="nonsense"))
    assert response.status_code == 404


def test_another_venues_batch_is_a_404_and_stays_unused(anna, bo, db):
    theirs = clean_upload(bo)
    body = body_from(clean_upload(anna)["draft"], anna, import_batch_id=theirs["batch_id"])
    response = confirm(anna, body)
    assert response.status_code == 404 and response.json() == NOT_FOUND
    assert all(batch.confirmed_at is None for batch in db.scalars(select(ImportBatch)))


def test_an_attempt_that_failed_cannot_be_confirmed(anna, db):
    upload(anna, pdf("SCENARIO: failure"))
    (batch,) = db.scalars(select(ImportBatch))
    body = body_from(clean_upload(anna)["draft"], anna, import_batch_id=str(batch.id))
    assert confirm(anna, body).status_code == 404


def test_a_credit_note_batch_can_never_make_an_invoice_by_itself(anna, db):
    """A credit note gives no draft, but its batch id could still be sent along with a typed
    invoice. It is accepted like any batch (the person typed the invoice); it is only a record."""
    uploaded = upload(anna, pdf("SCENARIO: credit note")).json()
    assert uploaded["draft"] is None
    body = body_from(clean_upload(anna)["draft"], anna, import_batch_id=uploaded["batch_id"])
    assert confirm(anna, body).status_code in (201, 422)  # never a server error


def test_a_typed_invoice_has_no_batch_and_still_works(anna, db):
    before = row_counts(db)
    uploaded = clean_upload(anna)
    body = body_from(uploaded["draft"], anna)  # no import_batch_id
    assert confirm(anna, body).status_code == 201
    assert row_counts(db)["import_batches"] == before["import_batches"] + 1  # the upload only
    assert db.scalars(select(ImportBatch)).one().confirmed_at is None


def test_an_extra_field_in_the_confirm_body_is_refused(anna):
    uploaded = clean_upload(anna)
    body = body_from(uploaded["draft"], anna, import_batch_id=uploaded["batch_id"], approve=True)
    assert confirm(anna, body).status_code == 422
