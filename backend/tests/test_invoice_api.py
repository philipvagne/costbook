"""M3.1b: confirming, reading and deleting invoices (manual path)."""

# ruff: noqa: F811  (the fixtures anna and bo are imported, then used as arguments)

from datetime import timedelta
from decimal import Decimal as D

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.api import invoices as invoices_module
from app.api.invoices import duplicate_invoice_is_409
from app.main import app
from app.models import IngredientPrice, Invoice, InvoiceLine
from tests.helpers import csrf
from tests.ingredient_helpers import GOOD_PRICE, NOT_FOUND, anna, bo, code  # noqa: F401
from tests.invoice_helpers import (
    confirm,
    discount_line,
    freight_line,
    ingredient_line,
    invoice,
    invoices_url,
    pant_line,
    problems,
    row_counts,
)


@pytest.fixture
def cola(anna) -> str:
    return anna.make("Läsk", "volume")["id"]


def prices_of(db, ingredient_id) -> list[IngredientPrice]:
    return list(
        db.scalars(
            select(IngredientPrice)
            .where(IngredientPrice.ingredient_id == ingredient_id)
            .order_by(IngredientPrice.created_at)
        )
    )


def made(anna, body) -> dict:
    response = confirm(anna, body)
    assert response.status_code == 201, response.text
    return response.json()


# --- Confirming: what is saved ---------------------------------------------------------------


def test_confirming_saves_the_invoice_its_lines_and_one_price(anna, cola, db):
    saved = made(anna, invoice([ingredient_line(cola), pant_line(), freight_line()]))
    assert saved["supplier_name"] == "Dryckesgrossisten AB"
    assert saved["invoice_number"] == "2026-0042"
    assert saved["invoice_date"] == "2026-06-10"
    assert saved["total_ex_moms"] == "1302"
    assert [line["kind"] for line in saved["lines"]] == ["ingredient", "pant", "freight"]
    assert [line["position"] for line in saved["lines"]] == [1, 2, 3]
    assert saved["mismatch"] is False
    assert db.scalar(select(func.count()).select_from(Invoice)) == 1
    assert db.scalar(select(func.count()).select_from(InvoiceLine)) == 3
    assert len(prices_of(db, cola)) == 1


def test_the_cost_of_4_cases_of_24_cans_is_the_hand_calculated_value(anna, cola, db):
    """4 cases x 24 cans of 33 cl for 1056 kr = 96 cans = 3168 cl = 31680 ml:
    1056 / 31680 = 0.033333... kr per ml, stored with 10 decimals; 33.33 kr per litre."""
    saved = made(anna, invoice([ingredient_line(cola)]))
    [price] = prices_of(db, cola)
    assert price.cost_per_base_unit == D("0.0333333333")
    assert (price.price, price.packs, price.pack_size, price.pack_unit) == (
        D("1056"),
        96,
        D("33"),
        "cl",
    )
    assert saved["lines"][0]["price"]["shown"] == {
        "unit": "l",
        "exact": "33.3333333",
        "rounded": "33.33",
    }


def test_an_invoice_price_is_stored_exactly_like_a_typed_price(anna, cola, db):
    """Same inputs through the other door (a manual price) give the same stored cost."""
    made(anna, invoice([ingredient_line(cola)]))
    anna.post(
        f"/{cola}/prices",
        json={"price": "1056", "packs": "96", "pack_size": "33", "pack_unit": "cl",
              "effective_on": "2026-06-10"},
    )  # fmt: skip
    by_source = {price.source: price for price in prices_of(db, cola)}
    from_invoice, typed = by_source["invoice"], by_source["manual"]
    assert (from_invoice.source, typed.source) == ("invoice", "manual")
    for column in (
        "price",
        "packs",
        "pack_size",
        "pack_unit",
        "cost_per_base_unit",
        "effective_on",
    ):
        assert getattr(from_invoice, column) == getattr(typed, column), column
    assert from_invoice.created_by == typed.created_by is not None
    assert from_invoice.invoice_line_id is not None and typed.invoice_line_id is None


def test_the_price_of_a_line_is_its_total_plus_the_discounts_attached_to_it(anna, cola, db):
    body = invoice([ingredient_line(cola, line_total="1200"), discount_line(1, line_total="-144")])
    saved = made(anna, body)
    [price] = prices_of(db, cola)
    assert price.price == D("1056")  # 1200 - 144
    assert price.cost_per_base_unit == D("0.0333333333")
    assert saved["lines"][0]["price"]["price_paid"] == "1056"
    assert saved["lines"][1]["attaches_to_line"] == 1
    assert saved["lines"][1]["price"] is None


def test_an_attached_pant_line_is_saved_linked_and_makes_no_price_and_changes_no_price(
    anna, cola, db
):
    saved = made(anna, invoice([ingredient_line(cola), pant_line(attaches_to_line=1)]))
    assert saved["lines_sum"] == "1152" and saved["total_ex_moms"] == "1152"
    assert saved["difference"] == "0" and saved["mismatch"] is False
    assert [line["attaches_to_line"] for line in saved["lines"]] == [None, 1]
    assert saved["lines"][0]["price"]["price_paid"] == "1056"  # the pant is not in it
    assert saved["lines"][0]["price"]["shown"]["rounded"] == "33.33"
    [price] = prices_of(db, cola)  # exactly one price, from the ingredient line
    assert price.price == D("1056") and price.cost_per_base_unit == D("0.0333333333")
    assert db.scalar(select(func.count()).select_from(IngredientPrice)) == 1
    page = anna.client.get(invoices_url(anna, f"/{saved['id']}")).json()
    assert [line["attaches_to_line"] for line in page["lines"]] == [None, 1]


def test_a_pant_and_a_discount_can_belong_to_the_same_product(anna, cola, db):
    body = invoice(
        [
            ingredient_line(cola, line_total="1200"),
            discount_line(1, line_total="-144"),
            pant_line(attaches_to_line=1),
        ]
    )
    made(anna, body)
    [price] = prices_of(db, cola)
    assert price.price == D("1056")  # 1200 - 144; the pant 96 is not added


def test_confirm_refuses_a_pant_attached_to_a_later_or_non_ingredient_line(anna, cola, db):
    before = row_counts(db)
    for lines in (
        [pant_line(attaches_to_line=2), ingredient_line(cola)],
        [freight_line(), pant_line(attaches_to_line=1)],
    ):
        response = confirm(anna, invoice(lines))
        assert response.status_code == 422
        assert [p[2] for p in problems(response)] == ["attach_target_invalid"]
    assert row_counts(db) == before


def test_a_discount_that_is_not_attached_changes_no_price(anna, cola, db):
    saved = made(anna, invoice([ingredient_line(cola), discount_line(None, line_total="-100")]))
    [price] = prices_of(db, cola)
    assert price.price == D("1056")
    assert saved["lines"][1]["attaches_to_line"] is None


@pytest.mark.parametrize("make_line", [pant_line, freight_line, discount_line])
def test_pant_freight_and_discount_lines_never_make_a_price(anna, cola, db, make_line):
    other = {"kind": "other", "text": "Småorderavgift", "line_total": "45"}
    made(anna, invoice([make_line(), other], total_ex_moms=None))
    assert db.scalar(select(func.count()).select_from(IngredientPrice)) == 0
    assert db.scalar(select(func.count()).select_from(InvoiceLine)) == 2


def test_an_invoice_with_only_non_ingredient_lines_is_fine_and_has_no_prices(anna, db):
    made(anna, invoice([pant_line(), freight_line()]))
    assert db.scalar(select(func.count()).select_from(IngredientPrice)) == 0


def test_text_is_cleaned_before_it_is_saved(anna, cola, db):
    body = invoice(
        [ingredient_line(cola, text="  Läsk \n  24x33cl\tBRK "), pant_line(text=" Pant   96 ")],
        supplier_name="  Åhlens   Dryck ",
        invoice_number="  ab-1  ",
    )
    saved = made(anna, body)
    assert saved["supplier_name"] == "Åhlens Dryck"
    assert saved["invoice_number"] == "ab-1"
    assert [line["text"] for line in saved["lines"]] == ["Läsk 24x33cl BRK", "Pant 96"]
    stored = db.scalars(select(InvoiceLine).order_by(InvoiceLine.position)).all()
    assert [line.text for line in stored] == ["Läsk 24x33cl BRK", "Pant 96"]
    assert db.scalar(select(Invoice.supplier_key)) == "åhlens dryck"


def test_decimals_commas_and_signs_are_read_as_typed(anna, cola):
    lines = [ingredient_line(cola, line_total="1056,00"), pant_line(line_total="-96,50")]
    saved = made(anna, invoice(lines))
    assert [line["line_total"] for line in saved["lines"]] == ["1056", "-96.5"]
    assert saved["lines_sum"] == "959.5"


def test_the_moms_rate_is_kept_as_typed_and_never_used_for_costing(anna, cola, db):
    saved = made(anna, invoice([ingredient_line(cola, moms_rate="25"), pant_line(moms_rate="0")]))
    assert [line["moms_rate"] for line in saved["lines"]] == ["25", "0"]
    [price] = prices_of(db, cola)
    assert price.cost_per_base_unit == D("0.0333333333")  # the same with or without a rate


def test_every_header_total_is_kept(anna, cola):
    body = invoice([ingredient_line(cola, moms_rate="25")], moms_total="264", rounding="-0,50",
                   total_to_pay="1319,50")  # fmt: skip
    saved = made(anna, body)
    assert (saved["moms_total"], saved["rounding"], saved["total_to_pay"]) == (
        "264",
        "-0.5",
        "1319.5",
    )
    assert saved["to_pay_difference"] == "0"


# --- Confirming: totals that do not add up -----------------------------------------------------


def test_an_invoice_without_a_total_is_saved_with_the_lines_sum(anna, cola):
    body = invoice([ingredient_line(cola), pant_line()])
    del body["total_ex_moms"]
    saved = made(anna, body)
    assert saved["total_ex_moms"] == "1152" and saved["lines_sum"] == "1152"
    assert (saved["difference"], saved["mismatch"]) == ("0", False)
    page = anna.client.get(invoices_url(anna, f"/{saved['id']}")).json()
    assert page["total_ex_moms"] == "1152"


def test_a_mismatch_needs_the_persons_tick_and_nothing_is_saved_without_it(anna, cola, db):
    body = invoice([ingredient_line(cola)], total_ex_moms="1072")
    before = row_counts(db)
    response = confirm(anna, body)
    assert response.status_code == 422
    assert code(response) == "total_mismatch_not_acknowledged"
    assert row_counts(db) == before
    saved = made(anna, {**body, "acknowledge_mismatch": True})
    assert saved["mismatch"] is True
    assert saved["difference"] == "16"  # the difference stays visible afterwards


def test_a_tick_without_a_mismatch_does_no_harm(anna, cola):
    made(anna, {**invoice([ingredient_line(cola)]), "acknowledge_mismatch": True})


def test_confirming_reports_every_problem_at_once_and_saves_nothing(anna, cola, db):
    before = row_counts(db)
    body = invoice([ingredient_line(cola, packs="0"), discount_line(9)], "0", supplier_name=" ")
    assert problems(confirm(anna, body)) == [
        (None, "supplier_name", "invalid_supplier"),
        (1, "packs", "invalid_packs"),
        (2, "attaches_to_line", "attach_target_invalid"),
    ]
    assert row_counts(db) == before


def test_the_confirm_refuses_unknown_fields(anna, cola):
    response = confirm(anna, {**invoice([ingredient_line(cola)]), "created_by": "x"})
    assert code(response) == "invalid_request"


def test_another_venues_ingredient_in_a_line_is_ingredient_not_found_and_saves_nothing(
    anna, bo, cola, db
):
    spy = bo.make("Bos läsk", "volume")["id"]
    before = row_counts(db)
    assert problems(confirm(anna, invoice([ingredient_line(spy)]))) == [
        (1, "ingredient_id", "ingredient_not_found")
    ]
    assert row_counts(db) == before


# --- Several lines for one ingredient, and dates -----------------------------------------------


def test_of_two_lines_for_one_ingredient_the_later_line_is_the_current_price(anna, cola, db):
    first = ingredient_line(cola, line_total="1056", text="Läsk, första")
    second = ingredient_line(cola, line_total="960", text="Läsk, andra")
    made(anna, invoice([first, second]))
    older, newer = prices_of(db, cola)
    assert newer.created_at > older.created_at  # explicit, rising: line 2 is later
    assert newer.created_at - older.created_at == timedelta(microseconds=1)
    current = anna.get(f"/{cola}").json()["current_price"]
    assert current["price"] == "960"  # the later line wins, not luck


def test_the_order_of_lines_decides_which_is_current_not_the_prices(anna, cola):
    made(
        anna,
        invoice(
            [ingredient_line(cola, line_total="960"), ingredient_line(cola, line_total="1056")]
        ),
    )
    assert anna.get(f"/{cola}").json()["current_price"]["price"] == "1056"


def test_an_invoice_dated_before_the_current_price_does_not_change_it(anna, cola):
    anna.add_price(cola)  # dated 2026-06-01
    made(anna, invoice([ingredient_line(cola)], invoice_date="2026-05-01"))
    current = anna.get(f"/{cola}").json()["current_price"]
    assert current["effective_on"] == "2026-06-01"
    assert len(anna.get(f"/{cola}").json()["prices"]) == 2


def test_a_newer_invoice_becomes_the_current_price(anna, cola):
    anna.add_price(cola)
    made(anna, invoice([ingredient_line(cola)], invoice_date="2026-06-10"))
    assert anna.get(f"/{cola}").json()["current_price"]["price"] == "1056"


# --- Atomic -----------------------------------------------------------------------------------


def test_a_failure_on_the_third_line_leaves_nothing_behind(anna, cola, db, monkeypatch):
    calls = []
    real = invoices_module.new_invoice_price

    def breaks_on_the_third(*args, **kwargs):
        calls.append(1)
        if len(calls) == 3:
            raise RuntimeError("boom")
        return real(*args, **kwargs)

    monkeypatch.setattr(invoices_module, "new_invoice_price", breaks_on_the_third)
    lines = [ingredient_line(cola, text=f"Rad {n}", line_total="100") for n in range(1, 5)]
    before = row_counts(db)
    with pytest.raises(RuntimeError):
        confirm(anna, invoice(lines))
    assert len(calls) == 3  # it really got as far as the third price
    assert row_counts(db) == before  # no invoice, no lines, no prices


# --- The same invoice twice ---------------------------------------------------------------------


def test_the_same_supplier_and_number_twice_is_a_409_and_saves_nothing_more(anna, cola, db):
    made(anna, invoice([ingredient_line(cola)]))
    before = row_counts(db)
    for supplier, number in [
        ("Dryckesgrossisten AB", "2026-0042"),
        ("  DRYCKESGROSSISTEN   ab ", " 2026-0042 "),
    ]:
        response = confirm(
            anna, invoice([ingredient_line(cola)], supplier_name=supplier, invoice_number=number)
        )
        assert response.status_code == 409
        assert code(response) == "duplicate_invoice"
    assert row_counts(db) == before


def test_another_number_another_supplier_or_no_number_is_fine(anna, cola):
    made(anna, invoice([pant_line()]))
    made(anna, invoice([pant_line()], invoice_number="2026-0043"))
    made(anna, invoice([pant_line()], supplier_name="Annan AB"))
    made(anna, invoice([pant_line()], invoice_number=None))
    made(anna, invoice([pant_line()], invoice_number=None))


def test_another_venue_may_use_the_same_supplier_and_number(anna, bo):
    made(anna, invoice([pant_line()]))
    made(bo, invoice([pant_line()]))


def test_a_deleted_invoice_frees_its_number(anna):
    saved = made(anna, invoice([pant_line()]))
    assert (
        anna.client.delete(invoices_url(anna, f"/{saved['id']}"), headers=csrf(anna.me)).status_code
        == 204
    )
    made(anna, invoice([pant_line()]))


def test_only_the_unique_invoice_rule_becomes_a_409():
    class Diag:
        def __init__(self, name):
            self.constraint_name = name

    def original(name):
        class Original(Exception):
            diag = Diag(name)

        return Original()

    class FakeScope:
        rolled_back = False

        def rollback(self):
            self.rolled_back = True

    other = FakeScope()
    with pytest.raises(IntegrityError):
        with duplicate_invoice_is_409(other):  # type: ignore[arg-type]
            raise IntegrityError("INSERT ...", {}, original("ck_invoices_total_not_negative"))
    assert other.rolled_back  # the half-done work is thrown away either way

    ours = FakeScope()
    with pytest.raises(HTTPException) as caught:
        with duplicate_invoice_is_409(ours):  # type: ignore[arg-type]
            raise IntegrityError(
                "INSERT ...", {}, original("uq_invoices_venue_id_supplier_key_number_key")
            )
    assert (caught.value.status_code, caught.value.detail) == (409, {"code": "duplicate_invoice"})


# --- Reading ----------------------------------------------------------------------------------


def test_the_invoice_page_shows_lines_ingredient_and_price(anna, cola):
    saved = made(anna, invoice([ingredient_line(cola), discount_line(1, line_total="-10")], "1046"))
    page = anna.client.get(invoices_url(anna, f"/{saved['id']}")).json()
    first, second = page["lines"]
    assert first["ingredient"] == {
        "id": cola,
        "name": "Läsk",
        "archived": False,
        "created_here": False,
    }
    assert (first["packs"], first["pack_size"], first["pack_unit"]) == ("96", "33", "cl")
    assert first["price"]["removed"] is False
    assert first["price"]["price_paid"] == "1046"  # net: 1056 - 10
    assert second["ingredient"] is None and second["price"] is None
    assert second["attaches_to_line"] == 1
    assert page["lines_sum"] == "1046" and page["difference"] == "0"


def test_the_ingredient_page_says_where_each_price_came_from(anna, cola):
    anna.add_price(cola)
    made(anna, invoice([ingredient_line(cola)], invoice_date="2026-06-10"))
    detail = anna.get(f"/{cola}").json()
    assert sorted(p["source"] for p in detail["prices"]) == ["invoice", "manual"]
    assert detail["current_price"]["source"] == "invoice"


def test_a_price_removed_on_the_ingredient_page_shows_as_removed_on_the_invoice(anna, cola):
    saved = made(anna, invoice([ingredient_line(cola)]))
    price_id = saved["lines"][0]["price"]["id"]
    assert anna.delete(f"/{cola}/prices/{price_id}").status_code == 204
    page = anna.client.get(invoices_url(anna, f"/{saved['id']}")).json()
    assert page["lines"][0]["price"]["removed"] is True
    assert anna.get(f"/{cola}").json()["current_price"] is None


def test_the_list_is_newest_date_first_with_counts_and_the_mismatch_tag(anna, cola):
    made(anna, invoice([pant_line()], invoice_number="A", invoice_date="2026-05-01"))
    made(
        anna, invoice([pant_line(), freight_line()], invoice_number="B", invoice_date="2026-06-10")
    )
    made(
        anna,
        {
            **invoice([pant_line()], "1", invoice_number="C", invoice_date="2026-06-01"),
            "acknowledge_mismatch": True,
        },
    )
    rows = anna.client.get(invoices_url(anna)).json()
    assert [(r["invoice_number"], r["line_count"], r["mismatch"]) for r in rows] == [
        ("B", 2, False),
        ("C", 1, True),
        ("A", 1, False),
    ]
    assert rows[0]["total_ex_moms"] == "246" and rows[0]["supplier_name"] == "Dryckesgrossisten AB"


def test_an_empty_list_is_an_empty_list(anna):
    assert anna.client.get(invoices_url(anna)).json() == []


def test_the_list_shows_only_the_newest_invoices_up_to_the_limit(anna, monkeypatch):
    monkeypatch.setattr(invoices_module, "LIST_LIMIT", 2)
    for number, day in [("A", "2026-05-01"), ("B", "2026-06-01"), ("C", "2026-06-10")]:
        made(anna, invoice([pant_line()], invoice_number=number, invoice_date=day))
    rows = anna.client.get(invoices_url(anna)).json()
    assert [r["invoice_number"] for r in rows] == ["C", "B"]


# --- Deleting ---------------------------------------------------------------------------------


def delete(venue, invoice_id):
    return venue.client.delete(invoices_url(venue, f"/{invoice_id}"), headers=csrf(venue.me))


def test_deleting_hides_the_invoice_and_every_price_it_made_and_keeps_the_rows(anna, cola, db):
    anna.add_price(cola)  # a typed price that must stay
    other = anna.make("Juice", "volume")["id"]
    saved = made(
        anna,
        invoice(
            [ingredient_line(cola), ingredient_line(other, text="Juice")], invoice_date="2026-06-11"
        ),
    )
    assert anna.get(f"/{cola}").json()["current_price"]["price"] == "1056"
    assert delete(anna, saved["id"]).status_code == 204
    assert anna.get(f"/{cola}").json()["current_price"]["price"] == "312"
    assert anna.get(f"/{other}").json()["current_price"] is None
    assert anna.client.get(invoices_url(anna)).json() == []
    assert anna.client.get(invoices_url(anna, f"/{saved['id']}")).status_code == 404
    # Nothing was removed from the database.
    assert db.scalar(select(func.count()).select_from(Invoice)) == 1
    assert db.scalar(select(Invoice.deleted_at)) is not None
    assert db.scalar(select(func.count()).select_from(InvoiceLine)) == 2
    assert db.scalar(select(func.count()).select_from(IngredientPrice)) == 3
    from_invoice = db.scalars(
        select(IngredientPrice).where(IngredientPrice.source == "invoice")
    ).all()
    assert len(from_invoice) == 2 and all(p.deleted_at is not None for p in from_invoice)
    typed = db.scalars(select(IngredientPrice).where(IngredientPrice.source == "manual")).all()
    assert len(typed) == 1 and typed[0].deleted_at is None


def test_deleting_twice_is_fine_and_an_unknown_id_is_404(anna, cola):
    saved = made(anna, invoice([ingredient_line(cola)]))
    assert delete(anna, saved["id"]).status_code == 204
    assert delete(anna, saved["id"]).status_code == 204
    assert delete(anna, "00000000-0000-0000-0000-000000000000").status_code == 404


def test_a_price_already_deleted_by_hand_keeps_its_own_deletion_time(anna, cola, db):
    saved = made(anna, invoice([ingredient_line(cola)]))
    anna.delete(f"/{cola}/prices/{saved['lines'][0]['price']['id']}")
    first = db.scalar(select(IngredientPrice.deleted_at))
    assert delete(anna, saved["id"]).status_code == 204
    db.expire_all()
    assert db.scalar(select(IngredientPrice.deleted_at)) == first


# --- Every route: the gate, other venues, CSRF -----------------------------------------------


def test_a_second_venue_gets_404_on_every_route(anna, bo, cola, db):
    saved = made(anna, invoice([ingredient_line(cola)]))
    mine = invoices_url(anna)
    cases = [
        ("get", mine, None),
        ("get", f"{mine}/{saved['id']}", None),
        ("post", f"{mine}/check", invoice([pant_line()])),
        ("post", mine, invoice([pant_line()])),
        ("delete", f"{mine}/{saved['id']}", None),
    ]
    for method, url, body in cases:  # bo knocks on anna's venue
        kwargs = {"headers": csrf(bo.me)}
        if body is not None:
            kwargs["json"] = body
        response = getattr(bo.client, method)(url, **kwargs)
        assert (response.status_code, response.json()) == (404, NOT_FOUND), (method, url)
    # ... and anna's invoice id inside bo's own venue is just as unknown.
    own = invoices_url(bo, f"/{saved['id']}")
    assert bo.client.get(own).status_code == 404
    assert bo.client.delete(own, headers=csrf(bo.me)).status_code == 404
    assert bo.client.get(invoices_url(bo)).json() == []
    # Nothing of anna's was touched.
    assert anna.client.get(invoices_url(anna, f"/{saved['id']}")).status_code == 200


def test_changes_need_the_csrf_header(anna, cola):
    saved = made(anna, invoice([ingredient_line(cola)]))
    for method, url, body in [
        ("post", invoices_url(anna), invoice([pant_line()])),
        ("delete", invoices_url(anna, f"/{saved['id']}"), None),
    ]:
        kwargs = {"json": body} if body is not None else {}
        response = getattr(anna.client, method)(url, **kwargs)
        assert (response.status_code, code(response)) == (403, "csrf_failed")
    assert anna.client.get(invoices_url(anna, f"/{saved['id']}")).status_code == 200  # still there


def test_signed_out_is_401_on_every_route(anna, cola):
    saved = made(anna, invoice([ingredient_line(cola)]))
    browser = TestClient(app)
    mine = invoices_url(anna)
    assert browser.get(mine).status_code == 401
    assert browser.get(f"{mine}/{saved['id']}").status_code == 401
    assert browser.post(mine, json=invoice([pant_line()])).status_code == 401
    assert browser.post(f"{mine}/check", json=invoice([pant_line()])).status_code == 401
    assert browser.delete(f"{mine}/{saved['id']}").status_code == 401


def test_a_bad_id_in_the_address_is_invalid_request(anna):
    assert code(anna.client.get(invoices_url(anna, "/not-an-id"))) == "invalid_request"


def test_the_answers_never_name_another_person(anna, cola):
    saved = made(anna, invoice([ingredient_line(cola)]))
    text = (
        anna.client.get(invoices_url(anna, f"/{saved['id']}")).text
        + anna.client.get(invoices_url(anna)).text
    )
    assert "anna@example.com" not in text and "created_by" not in text
