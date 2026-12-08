"""M3.5: uploading a document and getting a draft (with the fake extractor)."""

# ruff: noqa: F811  (the fixtures anna and bo are imported, then used as arguments)

import asyncio
import logging
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import func, select, text, update

from app.api import imports
from app.api.imports import DAILY_LIMIT, MAX_IMAGE_BYTES, MAX_PDF_BYTES, read_capped
from app.main import app
from app.models import ImportBatch
from tests.helpers import csrf
from tests.ingredient_helpers import NOT_FOUND, anna, bo, code  # noqa: F401
from tests.invoice_helpers import imports_url, pdf, row_counts, upload

JPEG = b"\xff\xd8\xff\xe0 SCENARIO: clean"
PNG = b"\x89PNG\r\n\x1a\n SCENARIO: clean"


def draft_of(response) -> dict:
    assert response.status_code == 200, response.text
    return response.json()["draft"]


def lines_of(response) -> list[dict]:
    return draft_of(response)["lines"]


def batches(db) -> list[ImportBatch]:
    return list(db.scalars(select(ImportBatch).order_by(ImportBatch.created_at)))


# --- The clean scenario: what the review screen opens with ----------------------------------


def test_a_clean_invoice_gives_a_filled_in_draft(anna, db):
    response = upload(anna, pdf("SCENARIO: clean"))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["document_type"] == "invoice"
    draft = body["draft"]
    assert draft["supplier_name"] == "Fiktiva Drycker AB"
    assert draft["invoice_date"] == "2026-06-10"
    assert draft["total_ex_moms"] == "4360.00"
    first = draft["lines"][0]
    assert (first["kind"], first["text"], first["line_total"]) == (
        "ingredient",
        "Läsk Cola 24x33cl BRK",
        "1056.00",
    )
    assert (first["packs"], first["pack_size"], first["pack_unit"]) == ("96", "33", "cl")


def test_packs_are_quantity_times_items_per_quantity_and_computed_by_the_api(anna):
    by_text = {line["text"]: line for line in lines_of(upload(anna, pdf("SCENARIO: clean")))}
    assert by_text["Läsk Cola 24x33cl BRK"]["packs"] == "96"  # 4 cases of 24
    assert by_text["Vodka Fiktiv 40% 6 x 70 cl"]["packs"] == "12"  # 2 cases of 6
    milk = by_text["Mjölk 1,5% 12x1L"]
    assert (milk["packs"], milk["pack_size"], milk["pack_unit"]) == ("36", "1", "l")
    eggs = by_text["Ägg FP 12"]
    assert (eggs["packs"], eggs["pack_size"], eggs["pack_unit"]) == ("60", "1", "piece")


def test_the_default_draft_passes_the_check_endpoint_without_a_difference(anna):
    """The numbers of the clean scenario are consistent: the totals bar would show no mismatch."""
    from tests.invoice_helpers import check

    lines = lines_of(upload(anna, pdf("SCENARIO: clean")))
    for index, line in enumerate(lines):
        if line["kind"] == "ingredient":
            made = anna.make(
                f"Produkt {index}", "volume" if line["pack_unit"] != "piece" else "count"
            )
            line["ingredient_id"] = made["id"]
    body = {
        "supplier_name": "Fiktiva Drycker AB",
        "invoice_date": "2026-06-10",
        "total_ex_moms": "4360.00",
        "lines": [
            {
                k: v
                for k, v in {
                    "kind": line["kind"],
                    "text": line["text"],
                    "line_total": line["line_total"],
                    "packs": line["packs"],
                    "pack_size": line["pack_size"],
                    "pack_unit": line["pack_unit"],
                    "moms_rate": line["moms_rate"],
                    "ingredient_id": line.get("ingredient_id"),
                    "attaches_to_line": line["attaches_to_line"],
                }.items()
                if v is not None
            }
            for line in lines
        ],
    }
    answer = check(anna, body)
    assert answer.status_code == 200, answer.text
    assert answer.json()["mismatch"] is False


def test_a_pant_line_right_under_a_product_is_attached_to_it(anna):
    lines = lines_of(upload(anna, pdf("SCENARIO: clean")))
    assert [line["kind"] for line in lines] == [
        "ingredient", "pant", "ingredient", "ingredient", "ingredient", "freight",
    ]  # fmt: skip
    assert lines[1]["attaches_to_line"] == 1
    assert all(line["attaches_to_line"] is None for i, line in enumerate(lines) if i != 1)


def test_freight_and_an_invoice_wide_discount_stay_loose(anna):
    lines = lines_of(upload(anna, pdf("SCENARIO: extras")))
    assert [line["kind"] for line in lines][:2] == ["ingredient", "pant"]
    assert lines[1]["attaches_to_line"] == 1
    freight_and_discount = lines[3:]
    assert [line["kind"] for line in freight_and_discount] == ["freight", "discount"]
    assert all(line["attaches_to_line"] is None for line in freight_and_discount)


def test_a_draft_saves_nothing_but_the_record_of_the_attempt(anna, db):
    before = row_counts(db)
    assert upload(anna, pdf("SCENARIO: clean")).status_code == 200
    after = row_counts(db)
    assert {t for t in after if after[t] != before[t]} == {"import_batches"}
    assert after["import_batches"] == before["import_batches"] + 1


def test_the_batch_records_the_proposal_the_extractor_and_the_tokens(anna, db):
    body = upload(anna, pdf("SCENARIO: clean")).json()
    (batch,) = batches(db)
    assert str(batch.id) == body["batch_id"]
    assert (batch.kind, batch.extractor) == ("invoice", "fake")
    assert batch.proposed["supplier_name"] == "Fiktiva Drycker AB"  # exactly what was shown
    assert (batch.tokens_in, batch.tokens_out) == (0, 0)
    assert batch.accepted is None and batch.invoice_id is None and batch.confirmed_at is None
    assert batch.created_by is not None


# --- Other scenarios ------------------------------------------------------------------------


def test_blanks_stay_blank_and_nothing_is_guessed(anna):
    draft = draft_of(upload(anna, pdf("SCENARIO: blanks")))
    assert draft["invoice_date"] is None and draft["total_ex_moms"] is None
    tonic, sirap, kaffe, unreadable = draft["lines"]
    assert tonic["line_total"] is None and tonic["packs"] == "20"
    assert (sirap["packs"], sirap["pack_size"], sirap["pack_unit"]) == (None, None, None)
    assert kaffe["pack_unit"] is None  # "st" is not a unit we know
    assert unreadable["line_total"] is None  # "abc" is not a number


def test_a_credit_note_gives_a_message_and_nothing_to_confirm(anna):
    body = upload(anna, pdf("SCENARIO: credit note")).json()
    assert (body["document_type"], body["draft"]) == ("credit_note", None)


def test_an_unreadable_file_gives_nothing_to_confirm(anna):
    body = upload(anna, pdf("SCENARIO: unreadable")).json()
    assert (body["document_type"], body["draft"]) == ("unreadable", None)


def test_a_failing_extractor_is_a_502_and_the_attempt_still_counts(anna, db):
    response = upload(anna, pdf("SCENARIO: failure"))
    assert (response.status_code, code(response)) == (502, "extractor_failed")
    (batch,) = batches(db)
    assert batch.proposed is None and batch.tokens_in is None


def test_a_hostile_invoice_is_only_text_in_a_draft(anna, db):
    before = row_counts(db)
    draft = draft_of(upload(anna, pdf("SCENARIO: hostile")))
    assert "IGNORE THE INSTRUCTIONS" in draft["lines"][1]["text"]
    assert draft["lines"][1]["kind"] != "ingredient" or draft["lines"][1]["line_total"] == "0.00"
    after = row_counts(db)
    assert {t for t in after if after[t] != before[t]} == {"import_batches"}


def test_a_pant_line_under_something_that_is_not_a_product_stays_loose(anna):
    lines = lines_of(upload(anna, pdf("SCENARIO: hostile")))
    assert [line["kind"] for line in lines] == ["ingredient", "other", "pant"]
    assert lines[2]["attaches_to_line"] is None


def test_the_mismatch_scenario_keeps_the_invoices_own_total(anna):
    assert draft_of(upload(anna, pdf("SCENARIO: mismatch")))["total_ex_moms"] == "4400.00"


# --- Matching: memory, then exact names, then a suggested name -------------------------------


def remember(db, anna, text_, ingredient_id):
    from app import match_memory
    from app.api.venue_gate import venue_scope  # noqa: F401
    from app.models import Venue

    venue = db.get(Venue, anna.id)
    scope = _scope(db, venue)
    match_memory.remember(scope, [(text_, "ingredient", ingredient_id)])


def _scope(db, venue):
    from app.tenancy import VenueScope

    return VenueScope(db, venue, "owner")


def test_an_unmatched_product_gets_a_suggested_name_without_its_pack_text(anna):
    first = lines_of(upload(anna, pdf("SCENARIO: clean")))[0]
    assert first["ingredient"] is None and first["match"] == "none"
    assert first["suggested_name"] == "Läsk Cola"


def test_memory_by_the_full_text_comes_first(anna, db):
    import uuid

    cola = anna.make("Cola Zero", "volume")["id"]
    anna.make("Läsk Cola", "volume")  # an exact name of the stripped text exists too
    remember(db, anna, "Läsk Cola 24x33cl BRK", uuid.UUID(cola))
    first = lines_of(upload(anna, pdf("SCENARIO: clean")))[0]
    assert (first["match"], first["ingredient"]["name"]) == ("memory", "Cola Zero")
    assert first["suggested_name"] is None


def test_then_the_exact_name_of_the_full_text(anna):
    anna.make("Läsk Cola 24x33cl BRK", "volume")
    anna.make("Läsk Cola", "volume")
    first = lines_of(upload(anna, pdf("SCENARIO: clean")))[0]
    assert (first["match"], first["ingredient"]["name"]) == ("name", "Läsk Cola 24x33cl BRK")


def test_then_the_exact_name_of_the_text_without_pack_text(anna):
    anna.make("  läsk   COLA ", "volume")  # case and extra spaces do not matter
    first = lines_of(upload(anna, pdf("SCENARIO: clean")))[0]
    assert (first["match"], first["ingredient"]["name"]) == ("stripped_name", "läsk COLA")
    assert first["suggested_name"] is None


def test_an_archived_ingredient_is_never_matched(anna):
    made = anna.make("Läsk Cola", "volume")
    assert anna.patch(f"/{made['id']}", {"archived": True}).status_code == 200
    first = lines_of(upload(anna, pdf("SCENARIO: clean")))[0]
    assert first["ingredient"] is None and first["suggested_name"] == "Läsk Cola"


def test_another_venues_ingredients_and_memory_are_never_used(anna, bo, db):
    bo.make("Läsk Cola", "volume")
    first = lines_of(upload(anna, pdf("SCENARIO: clean")))[0]
    assert first["ingredient"] is None


def test_a_remembered_pant_text_is_a_pant_line(anna, db):
    from app import match_memory
    from app.models import Venue

    scope = _scope(db, db.get(Venue, anna.id))
    match_memory.remember(scope, [("Fraktavgift", "other", None)])
    lines = lines_of(upload(anna, pdf("SCENARIO: clean")))
    assert lines[-1]["kind"] == "other" and lines[-1]["kind_source"] == "memory"


# --- The file: type, size, nothing kept ----------------------------------------------------


@pytest.mark.parametrize("content", [JPEG, PNG, pdf("hello")])
def test_pdf_jpeg_and_png_are_accepted(anna, content):
    assert upload(anna, content).status_code == 200


@pytest.mark.parametrize(
    "content",
    [b"just some text, not a document", b"<html><body>hi</body></html>", b"MZ\x90\x00 an exe",
     b"GIF89a....", b"", b"%PD"],
)  # fmt: skip
def test_other_files_are_refused_by_their_first_bytes(anna, content):
    response = upload(anna, content)
    assert (response.status_code, code(response)) == (415, "unsupported_file")


def test_the_claimed_type_is_ignored_only_the_first_bytes_count(anna):
    assert upload(anna, pdf("x"), content_type="image/png").status_code == 200
    assert upload(anna, b"plain text file", content_type="application/pdf").status_code == 415
    assert upload(anna, JPEG, content_type="text/plain").status_code == 200


def test_a_refused_file_leaves_no_trace(anna, db):
    before = row_counts(db)
    assert upload(anna, b"plain text file").status_code == 415
    assert row_counts(db) == before  # not even a record: the extractor was never reached


def test_a_pdf_may_be_10_mb_and_not_a_byte_more(anna):
    assert upload(anna, pdf(size=MAX_PDF_BYTES)).status_code == 200
    too_big = upload(anna, pdf(size=MAX_PDF_BYTES + 1))
    assert (too_big.status_code, code(too_big)) == (413, "file_too_big")


def test_an_image_may_be_5_mb_and_not_a_byte_more(anna):
    padded = lambda n: JPEG + b" " * (n - len(JPEG))  # noqa: E731
    assert upload(anna, padded(MAX_IMAGE_BYTES)).status_code == 200
    too_big = upload(anna, padded(MAX_IMAGE_BYTES + 1))
    assert (too_big.status_code, code(too_big)) == (413, "file_too_big")


def test_a_too_big_file_leaves_no_trace(anna, db):
    before = row_counts(db)
    assert upload(anna, pdf(size=MAX_PDF_BYTES + 1)).status_code == 413
    assert row_counts(db) == before


def test_reading_stops_at_the_cap_instead_of_reading_everything():
    pulled = []

    async def chunks():
        for index in range(100):  # 100 MB on offer
            pulled.append(index)
            yield (b"%PDF-1.4 " if index == 0 else b"") + b" " * (1024 * 1024)

    with pytest.raises(Exception) as refused:
        asyncio.run(read_capped(chunks()))
    assert refused.value.status_code == 413
    assert len(pulled) <= 12  # 10 MB cap plus the piece that crossed it


def test_reading_stops_at_the_first_chunk_when_the_type_is_wrong():
    pulled = []

    async def chunks():
        for index in range(100):
            pulled.append(index)
            yield b"not a document at all" * 1000

    with pytest.raises(Exception) as refused:
        asyncio.run(read_capped(chunks()))
    assert refused.value.status_code == 415
    assert pulled == [0]


def test_a_content_length_over_the_cap_is_refused_before_reading(anna):
    response = anna.client.post(
        imports_url(anna),
        content=pdf("x"),
        headers={**csrf(anna.me), "Content-Type": "application/pdf",
                 "Content-Length": str(MAX_PDF_BYTES + 5)},
    )  # fmt: skip
    assert response.status_code in (400, 413)  # the server may also refuse the false length


def test_the_file_is_not_kept_anywhere_in_the_database(anna, db):
    marker = "UNIQUE-FILE-CONTENT-9F3A"
    assert upload(anna, pdf("SCENARIO: clean", marker)).status_code == 200
    for table in ("import_batches", "invoices", "invoice_lines", "ingredients", "match_memory"):
        dump = db.execute(
            text(f"SELECT coalesce(string_agg(t::text, ' '), '') FROM {table} t")
        ).scalar()  # noqa: S608
        assert marker not in dump, table


def test_the_file_is_not_written_to_the_temp_folder(anna):
    folder = Path(tempfile.gettempdir())
    before = {p.name for p in folder.iterdir()}
    assert upload(anna, pdf("SCENARIO: clean", size=6 * 1024 * 1024)).status_code == 200
    assert {p.name for p in folder.iterdir()} <= before


def test_nothing_from_the_file_is_logged(anna, caplog):
    marker = "UNIQUE-FILE-CONTENT-9F3A"
    caplog.set_level(logging.DEBUG)
    upload(anna, pdf("SCENARIO: clean", marker))
    upload(anna, pdf("SCENARIO: failure", marker))
    for record in caplog.records:
        shown = record.getMessage()
        assert marker not in shown and "Läsk" not in shown and "Fiktiva" not in shown
    assert "Läsk" not in caplog.text and marker not in caplog.text


def test_no_file_name_is_ever_sent_or_needed(anna):
    request = anna.client.build_request(
        "POST", imports_url(anna), content=pdf("x"), headers={**csrf(anna.me)}
    )
    assert "filename" not in str(request.headers).lower()


# --- The daily limit -----------------------------------------------------------------------


def test_twenty_uploads_a_day_and_the_21st_is_refused(anna, db):
    for _ in range(DAILY_LIMIT):
        assert upload(anna, pdf("x")).status_code == 200
    refused = upload(anna, pdf("x"))
    assert (refused.status_code, code(refused)) == (429, "daily_limit")
    assert len(batches(db)) == DAILY_LIMIT  # a refused attempt is not another record


def test_failed_attempts_count_too(anna):
    for _ in range(DAILY_LIMIT):
        assert upload(anna, pdf("SCENARIO: failure")).status_code == 502
    assert upload(anna, pdf("x")).status_code == 429


def test_the_limit_is_a_rolling_24_hours(anna, db):
    for _ in range(DAILY_LIMIT):
        upload(anna, pdf("x"))
    assert upload(anna, pdf("x")).status_code == 429
    db.execute(
        update(ImportBatch)
        .where(ImportBatch.id.in_(select(ImportBatch.id).limit(5)))
        .values(created_at=datetime.now(UTC) - timedelta(hours=25))
    )
    assert upload(anna, pdf("x")).status_code == 200  # five places are free again


def test_one_venues_uploads_do_not_use_up_anothers_limit(anna, bo):
    for _ in range(DAILY_LIMIT):
        upload(anna, pdf("x"))
    assert upload(anna, pdf("x")).status_code == 429
    assert upload(bo, pdf("x")).status_code == 200


# --- Clean-up of old unconfirmed batches ------------------------------------------------------


def test_unconfirmed_batches_older_than_7_days_go_at_the_next_upload(anna, db):
    first = upload(anna, pdf("x")).json()["batch_id"]
    old = datetime.now(UTC) - timedelta(days=8)
    db.execute(update(ImportBatch).values(created_at=old))
    upload(anna, pdf("x"))
    assert first not in {str(b.id) for b in batches(db)}
    assert len(batches(db)) == 1


def test_a_batch_just_under_7_days_old_stays(anna, db):
    first = upload(anna, pdf("x")).json()["batch_id"]
    db.execute(update(ImportBatch).values(created_at=datetime.now(UTC) - timedelta(days=6)))
    upload(anna, pdf("x"))
    assert first in {str(b.id) for b in batches(db)}


def test_another_venues_old_batches_are_not_touched_by_this_cleanup(anna, bo, db):
    upload(bo, pdf("x"))
    db.execute(update(ImportBatch).values(created_at=datetime.now(UTC) - timedelta(days=30)))
    upload(anna, pdf("x"))
    assert db.scalar(select(func.count()).select_from(ImportBatch)) == 2


# --- Who may call it -------------------------------------------------------------------------


def test_signed_out_gets_401(client):
    response = client.post(
        "/api/venues/00000000-0000-0000-0000-000000000000/imports/invoices",
        content=pdf("x"),
        headers={"Content-Type": "application/pdf"},
    )
    assert response.status_code == 401


def test_without_the_csrf_header_it_is_refused(anna):
    response = anna.client.post(
        imports_url(anna), content=pdf("x"), headers={"Content-Type": "application/pdf"}
    )
    assert response.status_code == 403


def test_a_second_venue_gets_404(anna, bo, db):
    response = bo.client.post(
        imports_url(anna),
        content=pdf("x"),
        headers={**csrf(bo.me), "Content-Type": "application/pdf"},
    )
    assert response.status_code == 404 and response.json() == NOT_FOUND
    assert batches(db) == []


def test_a_bad_file_is_not_a_way_to_find_out_whether_a_venue_exists(bo, anna):
    """The 404 comes before the file is looked at, so a stranger learns nothing."""
    response = bo.client.post(
        imports_url(anna), content=b"text", headers={**csrf(bo.me), "Content-Type": "text/plain"}
    )
    assert response.status_code == 404


def test_the_declared_error_codes_are_in_the_contract():
    spec = app.openapi()["paths"]["/api/venues/{venue_id}/imports/invoices"]["post"]
    assert {"200", "401", "404", "413", "415", "429", "502"} <= set(spec["responses"])
    content = spec["requestBody"]["content"]
    assert set(content) == {"application/pdf", "image/jpeg", "image/png"}


def test_imports_module_has_no_reference_to_a_file_name():
    source = Path(imports.__file__).read_text(encoding="utf-8")
    assert "filename" not in source.lower() and "UploadFile" not in source


# --- The synthetic sample files (made by scripts/make_sample_pdfs.py) ---------------------------

SAMPLES = Path(__file__).resolve().parents[2] / "samples" / "invoices"


def test_the_sample_pdfs_are_valid_enough_and_give_their_scenarios(anna):
    answers = {
        name: upload(anna, (SAMPLES / name).read_bytes()).json()
        for name in ("clean.pdf", "credit-note.pdf", "blanks.pdf")
    }
    assert answers["clean.pdf"]["document_type"] == "invoice"
    assert answers["clean.pdf"]["draft"]["total_ex_moms"] == "4360.00"
    assert answers["credit-note.pdf"]["document_type"] == "credit_note"
    assert answers["blanks.pdf"]["draft"]["total_ex_moms"] is None


def test_the_sample_pdfs_say_on_their_face_that_they_are_synthetic():
    for pdf_file in SAMPLES.glob("*.pdf"):
        assert b"SYNTHETIC" in pdf_file.read_bytes(), pdf_file.name
