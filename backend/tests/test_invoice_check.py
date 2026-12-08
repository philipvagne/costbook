"""M3.1b: POST /invoices/check. It judges a whole draft and saves nothing."""

# ruff: noqa: F811  (the fixtures anna and bo are imported, then used as arguments)

import pytest
from fastapi.testclient import TestClient

from app.main import app
from tests.helpers import csrf
from tests.ingredient_helpers import anna, bo, code  # noqa: F401
from tests.invoice_helpers import (
    check,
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


# --- A good draft ---------------------------------------------------------------------------


def test_a_good_draft_gets_its_prices_and_sums(anna, cola):
    response = check(anna, invoice([ingredient_line(cola), pant_line(), freight_line()]))
    assert response.status_code == 200, response.text
    answer = response.json()
    assert answer["lines_sum"] == "1302"
    assert answer["difference"] == "0"
    assert answer["mismatch"] is False
    first = answer["lines"][0]
    # 1056 kr / (96 cans x 33 cl x 10 ml) = 0.0333333333 per ml = 33.3333333 per litre
    assert first["price_paid"] == "1056"
    assert first["shown"] == {"unit": "l", "exact": "33.3333333", "rounded": "33.33"}
    assert first["current"] is None  # no price yet
    assert answer["lines"][1] == {"line": 2, "price_paid": None, "shown": None, "current": None}
    assert answer["warnings"] == []


def test_a_discount_attached_to_a_line_lowers_that_lines_price(anna, cola):
    body = invoice([ingredient_line(cola, line_total="1200"), discount_line(1, line_total="-144")])
    answer = check(anna, body).json()
    assert answer["lines"][0]["price_paid"] == "1056"  # 1200 - 144
    assert answer["lines"][0]["shown"]["rounded"] == "33.33"
    assert answer["lines_sum"] == "1056"


def test_a_discount_that_is_not_attached_changes_no_price(anna, cola):
    body = invoice([ingredient_line(cola), discount_line(None, line_total="-100")])
    answer = check(anna, body).json()
    assert answer["lines"][0]["price_paid"] == "1056"
    assert answer["lines_sum"] == "956"


def test_pant_and_freight_never_get_a_price(anna, cola):
    answer = check(anna, invoice([pant_line(), freight_line(), ingredient_line(cola)])).json()
    assert [line["price_paid"] for line in answer["lines"]] == [None, None, "1056"]


def test_the_current_price_is_shown_next_to_the_new_one(anna, cola):
    anna.add_price(cola)  # 312 for 24 x 33 cl: 39.39 per litre
    answer = check(anna, invoice([ingredient_line(cola)])).json()
    assert answer["lines"][0]["current"]["rounded"] == "39.39"


# --- Totals ---------------------------------------------------------------------------------


def test_lines_that_do_not_add_up_show_the_exact_difference(anna, cola):
    answer = check(anna, invoice([ingredient_line(cola)], total_ex_moms="1072")).json()
    assert answer["difference"] == "16"
    assert answer["mismatch"] is True


def test_the_total_to_pay_is_checked_against_ex_moms_moms_and_rounding(anna, cola):
    body = invoice(
        [ingredient_line(cola, moms_rate="25")],
        moms_total="264",
        rounding="-0,50",
        total_to_pay="1319,50",
    )
    answer = check(anna, body).json()
    assert answer["to_pay_difference"] == "0"  # 1056 + 264 - 0.50 = 1319.50
    assert answer["moms_from_lines"] == "264"
    assert answer["moms_difference"] == "0"
    assert answer["mismatch"] is False
    body["total_to_pay"] = "1320"
    answer = check(anna, body).json()
    assert answer["to_pay_difference"] == "0.5"
    assert answer["mismatch"] is True


def test_a_moms_difference_is_a_warning_not_a_mismatch(anna, cola):
    body = invoice(
        [ingredient_line(cola, moms_rate="25")],
        moms_total="265",
        total_to_pay="1321",
    )
    answer = check(anna, body).json()
    assert answer["moms_difference"] == "1"
    assert answer["mismatch"] is False
    assert {"code": "moms_differs", "line": None} in answer["warnings"]


def without_total(body: dict) -> dict:
    return {key: value for key, value in body.items() if key != "total_ex_moms"}


def test_a_missing_total_is_the_lines_sum_and_nothing_is_compared(anna, cola):
    body = without_total(invoice([ingredient_line(cola), pant_line(), freight_line()]))
    data = check(anna, body).json()
    assert data["total_ex_moms"] == "1302" and data["lines_sum"] == "1302"
    assert (data["total_given"], data["difference"], data["mismatch"]) == (False, "0", False)


def test_a_typed_total_is_compared_as_before_and_reported_as_given(anna, cola):
    data = check(anna, invoice([ingredient_line(cola)], total_ex_moms="1072")).json()
    assert data["total_given"] is True and data["total_ex_moms"] == "1072"
    assert (data["difference"], data["mismatch"]) == ("16", True)


def test_a_missing_total_still_checks_the_to_pay_total(anna, cola):
    """No printed total, but the invoice says what to pay: moms and to-pay are still compared."""
    body = without_total(invoice([ingredient_line(cola)], moms_total="264", total_to_pay="1330"))
    data = check(anna, body).json()
    assert data["to_pay_difference"] == "10" and data["mismatch"] is True  # 1056 + 264 != 1330


def test_a_missing_total_cannot_be_a_negative_sum(anna):
    body = without_total(invoice([pant_line(line_total="-50")]))
    assert problems(check(anna, body)) == [(None, "total_ex_moms", "invalid_total")]


def test_a_garbled_line_still_reports_its_own_problem_when_the_total_is_missing(anna, cola):
    body = without_total(invoice([ingredient_line(cola, packs="0")]))
    assert problems(check(anna, body)) == [(1, "packs", "invalid_packs")]


# --- Warnings -------------------------------------------------------------------------------


def test_the_same_ingredient_twice_is_a_warning_on_the_later_line(anna, cola):
    body = invoice([ingredient_line(cola), ingredient_line(cola, text="Läsk, andra raden")])
    assert check(anna, body).json()["warnings"] == [{"code": "same_ingredient_twice", "line": 2}]


def warning_codes(response) -> list[str]:
    return [w["code"] for w in response.json()["warnings"]]


def test_a_saved_invoice_with_the_same_supplier_and_number_is_a_warning(anna, cola):
    body = invoice([ingredient_line(cola)])
    assert "duplicate_invoice" not in warning_codes(check(anna, body))
    assert confirm(anna, body).status_code == 201
    again = check(
        anna, {**body, "supplier_name": "  DRYCKESGROSSISTEN  ab", "invoice_number": " 2026-0042"}
    )
    assert again.status_code == 200  # a warning only; confirm's 409 is the real rule
    assert {"code": "duplicate_invoice", "line": None} in again.json()["warnings"]


def test_no_duplicate_warning_for_another_number_a_missing_number_or_a_deleted_invoice(
    anna, bo, cola
):
    body = invoice([ingredient_line(cola)])
    saved = confirm(anna, body).json()
    assert "duplicate_invoice" not in warning_codes(check(anna, {**body, "invoice_number": "9"}))
    assert "duplicate_invoice" not in warning_codes(check(anna, {**body, "invoice_number": None}))
    anna.client.delete(invoices_url(anna, f"/{saved['id']}"), headers=csrf(anna.me))
    assert "duplicate_invoice" not in warning_codes(check(anna, body))


def test_another_venues_invoice_does_not_make_a_duplicate_warning(anna, bo, cola):
    assert confirm(bo, invoice([pant_line()])).status_code == 201
    assert "duplicate_invoice" not in warning_codes(check(anna, invoice([ingredient_line(cola)])))


def test_a_price_far_from_the_current_one_is_a_warning(anna, cola):
    anna.add_price(cola)  # 312 / (24 x 33 cl) = 0.0393939394 per ml
    # 30 % above is the limit (a cost MORE than 30 % away is flagged): 1.3 x 0.0393939394
    cheap = ingredient_line(cola, packs="24", pack_size="33", line_total="312")
    near = ingredient_line(cola, packs="24", pack_size="33", line_total="405")  # +29.8 %
    far = ingredient_line(cola, packs="24", pack_size="33", line_total="410")  # +31.4 %
    assert check(anna, invoice([cheap])).json()["warnings"] == []
    assert check(anna, invoice([near])).json()["warnings"] == []
    assert check(anna, invoice([far])).json()["warnings"] == [{"code": "price_jump", "line": 1}]
    low = ingredient_line(cola, packs="24", pack_size="33", line_total="200")  # -35.9 %
    assert check(anna, invoice([low])).json()["warnings"] == [{"code": "price_jump", "line": 1}]


# --- Problems: all at once, with line and field ----------------------------------------------


def test_every_problem_is_reported_at_once(anna, cola):
    body = invoice(
        [
            ingredient_line(cola, packs="0"),
            ingredient_line(cola, pack_size="x"),
            {"kind": "pant", "text": "  ", "line_total": "0"},
        ],
        total_ex_moms="abc",
        invoice_date="2026-02-30",
        supplier_name="  ",
    )
    assert problems(check(anna, body)) == [
        (None, "supplier_name", "invalid_supplier"),
        (None, "invoice_date", "invalid_date"),
        (None, "total_ex_moms", "invalid_total"),
        (1, "packs", "invalid_packs"),
        (2, "pack_size", "invalid_pack_size"),
        (3, "text", "invalid_line_text"),
        (3, "line_total", "invalid_price"),
    ]


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({"supplier_name": "x" * 101}, (None, "supplier_name", "invalid_supplier")),
        ({"invoice_number": "  "}, (None, "invoice_number", "invalid_invoice_number")),
        ({"invoice_number": "9" * 51}, (None, "invoice_number", "invalid_invoice_number")),
        ({"invoice_date": "1999-12-31"}, (None, "invoice_date", "invalid_date")),
        ({"invoice_date": "10/06/2026"}, (None, "invoice_date", "invalid_date")),
        ({"invoice_date": "2026-06-16"}, (None, "invoice_date", "date_in_future")),
        ({"total_ex_moms": "-1"}, (None, "total_ex_moms", "invalid_total")),
        ({"total_ex_moms": "1 000"}, (None, "total_ex_moms", "invalid_total")),
        ({"total_ex_moms": "10000000,01"}, (None, "total_ex_moms", "invalid_total")),
        ({"moms_total": "x"}, (None, "moms_total", "invalid_total")),
        ({"total_to_pay": "-5"}, (None, "total_to_pay", "invalid_total")),
        ({"rounding": "1"}, (None, "rounding", "invalid_rounding")),
        ({"rounding": "--1"}, (None, "rounding", "invalid_rounding")),
    ],
)
def test_header_problems_have_their_own_code(anna, cola, change, expected):
    body = invoice([ingredient_line(cola)], **change)
    assert expected in problems(check(anna, body))


def test_today_is_fine_and_so_is_the_first_allowed_day(anna, cola):
    for day in ("2026-06-15", "2000-01-01"):
        assert check(anna, invoice([ingredient_line(cola)], invoice_date=day)).status_code == 200


def test_no_lines_and_too_many_lines(anna, cola):
    assert (None, "lines", "invoice_has_no_lines") in problems(check(anna, invoice([], "0")))
    many = [pant_line() for _ in range(201)]
    assert problems(check(anna, invoice(many))) == [(None, "lines", "too_many_lines")]
    assert check(anna, invoice([pant_line() for _ in range(200)])).status_code == 200


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({"kind": "credit_note"}, (1, "kind", "invalid_kind")),
        ({"text": "x" * 201}, (1, "text", "invalid_line_text")),
        ({"line_total": "0"}, (1, "line_total", "invalid_price")),
        ({"line_total": "-5"}, (1, "line_total", "invalid_price")),
        ({"line_total": "1000000,01"}, (1, "line_total", "invalid_price")),
        ({"line_total": "1,234.5"}, (1, "line_total", "invalid_price")),
        ({"moms_rate": "101"}, (1, "moms_rate", "invalid_moms_rate")),
        ({"packs": None}, (1, "packs", "invalid_packs")),
        ({"packs": "10001"}, (1, "packs", "invalid_packs")),
        ({"packs": "1,5"}, (1, "packs", "invalid_packs")),
        ({"pack_size": None}, (1, "pack_size", "invalid_pack_size")),
        ({"pack_size": "0"}, (1, "pack_size", "invalid_pack_size")),
        ({"pack_unit": None}, (1, "pack_unit", "unit_not_in_family")),
        ({"pack_unit": "kg"}, (1, "pack_unit", "unit_not_in_family")),  # a liquid in kg
        ({"pack_unit": "oz"}, (1, "pack_unit", "unit_not_in_family")),
        ({"ingredient_id": None}, (1, "ingredient_id", "ingredient_required")),
        ({"ingredient_id": "not-an-id"}, (1, "ingredient_id", "ingredient_not_found")),
        (
            {"ingredient_id": "00000000-0000-0000-0000-000000000000"},
            (1, "ingredient_id", "ingredient_not_found"),
        ),
        ({"attaches_to_line": 1}, (1, "attaches_to_line", "attach_target_invalid")),
    ],
)
def test_ingredient_line_problems_have_their_own_code(anna, cola, change, expected):
    body = invoice([ingredient_line(cola, **change)], total_ex_moms="1")
    assert expected in problems(check(anna, body))


def test_a_tiny_price_that_rounds_to_no_cost_is_invalid_amount(anna):
    flour = anna.make("Salt", "weight")["id"]
    line = ingredient_line(
        flour, packs="10000", pack_size="100000", pack_unit="kg", line_total="0,0001", text="Salt"
    )
    assert (1, "line_total", "invalid_amount") in problems(check(anna, invoice([line], "1")))


@pytest.mark.parametrize("kind", ["pant", "freight", "other"])
def test_other_kinds_accept_a_negative_total_but_not_zero_or_an_ingredient(anna, cola, kind):
    line = {"kind": kind, "text": "Rad", "line_total": "-50"}
    assert check(anna, invoice([line], "0")).status_code == 200
    assert (1, "line_total", "invalid_price") in problems(
        check(anna, invoice([{**line, "line_total": "0"}], "0"))
    )
    with_ingredient = {**line, "ingredient_id": cola}
    assert (1, "ingredient_id", "ingredient_not_allowed") in problems(
        check(anna, invoice([with_ingredient]))
    )


def test_other_kinds_may_carry_amounts_if_all_three_are_good(anna):
    line = pant_line(packs="24", pack_size="1", pack_unit="piece")
    assert check(anna, invoice([line])).status_code == 200
    half = pant_line(packs="24")
    assert problems(check(anna, invoice([half]))) == [
        (1, "pack_size", "invalid_pack_size"),
        (1, "pack_unit", "unit_not_in_family"),
    ]


def test_a_discount_is_negative_and_carries_no_amounts_and_no_ingredient(anna, cola):
    assert (1, "line_total", "invalid_price") in problems(
        check(anna, invoice([discount_line(line_total="5")], "5"))
    )
    assert (1, "line_total", "invalid_price") in problems(
        check(anna, invoice([discount_line(line_total="0")], "0"))
    )
    assert (1, "packs", "ingredient_not_allowed") in problems(
        check(anna, invoice([discount_line(packs="1")]))
    )
    assert (1, "ingredient_id", "ingredient_not_allowed") in problems(
        check(anna, invoice([discount_line(ingredient_id=cola)]))
    )


# --- API rules the database cannot check -----------------------------------------------------


def test_a_discount_attaches_to_an_earlier_ingredient_line_of_the_same_invoice(anna, cola):
    ok = invoice([ingredient_line(cola), discount_line(1)])
    assert check(anna, ok).status_code == 200


@pytest.mark.parametrize(
    ("lines_after_first", "target"),
    [
        ([], 2),  # a line that does not exist
        ([], 1),  # itself (the discount is line 1)
        ([], 0),
        ([], -1),
        ([], 99),
    ],
)
def test_a_discount_cannot_point_at_itself_a_missing_line_or_a_bad_number(
    anna, cola, lines_after_first, target
):
    body = invoice([discount_line(target)], "0")
    assert problems(check(anna, body)) == [(1, "attaches_to_line", "attach_target_invalid")]


def test_a_discount_cannot_point_forward(anna, cola):
    body = invoice([discount_line(2), ingredient_line(cola)], "1041")
    assert problems(check(anna, body)) == [(1, "attaches_to_line", "attach_target_invalid")]


def test_a_discount_cannot_point_at_a_pant_freight_or_discount_line(anna, cola):
    for target_line in (pant_line(), freight_line(), discount_line(None)):
        body = invoice([target_line, discount_line(1)], "0")
        assert problems(check(anna, body)) == [(2, "attaches_to_line", "attach_target_invalid")]


def test_only_a_discount_or_pant_can_be_attached(anna, cola):
    for make in (freight_line, lambda **c: {**freight_line(), "kind": "other", **c}):
        body = invoice([ingredient_line(cola), make(attaches_to_line=1)])
        assert problems(check(anna, body)) == [(2, "attaches_to_line", "attach_target_invalid")]


def test_a_pant_line_can_sit_under_its_product_and_changes_no_price(anna, cola):
    """The owner's example: 96 cans for 1056 and the pant 96 under it. The price per litre is
    still 33.33 (pant is never part of the cost); the lines sum is 1152 and matches the total."""
    body = invoice([ingredient_line(cola), pant_line(attaches_to_line=1)])
    answer = check(anna, body)
    assert answer.status_code == 200, answer.text
    data = answer.json()
    assert (data["lines_sum"], data["difference"], data["mismatch"]) == ("1152", "0", False)
    [priced] = [line for line in data["lines"] if line["price_paid"] is not None]
    assert priced["line"] == 1 and priced["price_paid"] == "1056"
    assert priced["shown"]["rounded"] == "33.33"


def test_a_pant_line_may_also_stand_alone_or_carry_a_returned_deposit(anna, cola):
    body = invoice([ingredient_line(cola), pant_line(), pant_line(line_total="-50")])
    assert check(anna, body).status_code == 200


def test_a_pant_line_cannot_point_at_itself_forward_or_at_a_non_ingredient_line(anna, cola):
    cases = [
        (invoice([pant_line(attaches_to_line=1)], "96"), (1, "attaches_to_line")),
        (invoice([pant_line(attaches_to_line=2), ingredient_line(cola)]), (1, "attaches_to_line")),
        (invoice([freight_line(), pant_line(attaches_to_line=1)]), (2, "attaches_to_line")),
        (
            invoice([ingredient_line(cola), pant_line(), pant_line(attaches_to_line=2)]),
            (3, "attaches_to_line"),
        ),
    ]
    for body, (line, field) in cases:
        assert problems(check(anna, body)) == [(line, field, "attach_target_invalid")], body


def test_the_net_price_must_stay_above_zero(anna, cola):
    for discount in ("-1056", "-2000"):
        body = invoice([ingredient_line(cola), discount_line(1, line_total=discount)], "0")
        assert problems(check(anna, body)) == [(1, "line_total", "price_not_positive")]
    ok = invoice([ingredient_line(cola), discount_line(1, line_total="-1055,99")])
    assert check(anna, ok).status_code == 200


def test_two_discounts_on_one_line_are_added_together(anna, cola):
    body = invoice(
        [
            ingredient_line(cola),
            discount_line(1, line_total="-500"),
            discount_line(1, line_total="-556"),
        ]
    )
    assert problems(check(anna, body)) == [(1, "line_total", "price_not_positive")]


# --- Other venues' ingredients ---------------------------------------------------------------


def test_another_venues_ingredient_is_not_found_on_its_line(anna, bo, cola):
    spy = bo.make("Bos läsk", "volume")["id"]
    assert problems(check(anna, invoice([ingredient_line(spy)]))) == [
        (1, "ingredient_id", "ingredient_not_found")
    ]


def test_an_archived_ingredient_is_refused_on_its_line(anna, cola):
    anna.patch(f"/{cola}", {"archived": True})
    assert problems(check(anna, invoice([ingredient_line(cola)]))) == [
        (1, "ingredient_id", "ingredient_archived")
    ]


def test_an_ingredient_of_the_wrong_family_is_a_unit_problem(anna):
    flour = anna.make("Mjöl", "weight")["id"]
    body = invoice([ingredient_line(flour)])  # cl on a weight ingredient
    assert (1, "pack_unit", "unit_not_in_family") in problems(check(anna, body))


# --- Strict input, the gate and CSRF ---------------------------------------------------------


@pytest.mark.parametrize(
    "change",
    [
        {"total_ex_moms": 1056},  # a number instead of text
        {"supplier_name": None},
        {"surprise": "x"},  # an unknown field
        {"acknowledge_mismatch": True},  # belongs to the confirm only
        {"lines": "x"},
        {"lines": [{"kind": "pant"}]},  # a missing field
    ],
)
def test_strict_input_is_refused_as_invalid_request(anna, cola, change):
    response = check(anna, {**invoice([ingredient_line(cola)]), **change})
    assert response.status_code == 422
    assert code(response) == "invalid_request"


def test_a_line_with_a_number_instead_of_text_or_a_bool_is_invalid_request(anna, cola):
    for change in ({"line_total": 5}, {"packs": 96}, {"attaches_to_line": True}):
        body = invoice([ingredient_line(cola, **change)], "1")
        assert code(check(anna, body)) == "invalid_request"


def test_check_needs_the_csrf_header(anna, cola):
    response = anna.client.post(invoices_url(anna, "/check"), json=invoice([ingredient_line(cola)]))
    assert response.status_code == 403
    assert code(response) == "csrf_failed"


def test_signed_out_is_401(anna, cola):
    response = TestClient(app).post(
        invoices_url(anna, "/check"), json=invoice([ingredient_line(cola)])
    )
    assert response.status_code == 401


def test_a_stranger_gets_404_for_a_venue_that_is_not_theirs(anna, bo, cola):
    response = bo.client.post(
        invoices_url(anna, "/check"), json=invoice([ingredient_line(cola)]), headers=csrf(bo.me)
    )
    assert response.status_code == 404
    assert code(response) == "not_found"


# --- It writes nothing -----------------------------------------------------------------------


def test_check_writes_nothing_not_even_when_it_fails(anna, cola, db):
    anna.add_price(cola)
    before = row_counts(db)
    assert sum(before.values()) > 0
    good = invoice([ingredient_line(cola), pant_line(), discount_line(1)])
    bad = invoice([ingredient_line(cola, packs="0"), discount_line(9)])
    mismatch = invoice([ingredient_line(cola)], total_ex_moms="1")
    assert check(anna, good).status_code == 200
    assert check(anna, bad).status_code == 422
    assert check(anna, mismatch).status_code == 200
    assert row_counts(db) == before
    assert set(before) >= {
        "invoices",
        "invoice_lines",
        "ingredient_prices",
        "ingredients",
        "sessions",
    }
