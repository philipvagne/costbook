"""M3.1b: the invoice numbers, with exact expected values. No database."""

from decimal import Decimal

import pytest

from app.invoice_math import (
    MomsLine,
    check_totals,
    moms_from_lines,
    net_price,
    parse_header_amount,
    parse_line_total,
    parse_moms_rate,
    parse_rounding,
    parse_signed,
)
from app.units import InvalidAmount

D = Decimal


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("15", D("15")),
        ("-15,00", D("-15.00")),
        ("-0,5", D("-0.5")),
        (" -3.25 ", D("-3.25")),
        ("0", D("0")),
    ],
)
def test_signed_amounts(text, expected):
    assert parse_signed(text) == expected


@pytest.mark.parametrize(
    "text", ["", "-", "--5", "+5", "−5", "- 5", "5-", "1 000", "1,234.5", "1e3", "NaN", "-1,23456"]
)
def test_signed_amounts_never_guess(text):
    with pytest.raises(InvalidAmount):
        parse_signed(text)


def test_a_non_text_amount_is_refused():
    with pytest.raises(InvalidAmount):
        parse_signed(5)  # type: ignore[arg-type]


def test_line_total_limits():
    assert parse_line_total("1000000") == D("1000000")
    assert parse_line_total("-1000000") == D("-1000000")
    for text in ("1000000,01", "-1000000,01"):
        with pytest.raises(InvalidAmount):
            parse_line_total(text)


def test_header_amount_limits_and_no_sign():
    assert parse_header_amount("10000000") == D("10000000")
    for text in ("10000000,01", "-1"):
        with pytest.raises(InvalidAmount):
            parse_header_amount(text)


def test_rounding_is_signed_and_less_than_one_krona():
    assert parse_rounding("-0,49") == D("-0.49")
    assert parse_rounding("0,5") == D("0.5")
    assert parse_rounding("0.9999") == D("0.9999")
    for text in ("1", "-1", "1,5"):
        with pytest.raises(InvalidAmount):
            parse_rounding(text)


def test_moms_rate_limits():
    assert parse_moms_rate("25") == D("25")
    assert parse_moms_rate("6,5") == D("6.5")
    assert parse_moms_rate("0") == D("0")
    assert parse_moms_rate("100") == D("100")
    for text in ("100,01", "-1", "x"):
        with pytest.raises(InvalidAmount):
            parse_moms_rate(text)


def test_net_price_adds_the_negative_discounts():
    assert net_price(D("1200"), [D("-15"), D("-5.50")]) == D("1179.50")
    assert net_price(D("1200"), []) == D("1200")
    assert net_price(D("100"), [D("-100")]) == D("0")  # the caller refuses it
    assert net_price(D("100"), [D("-150")]) == D("-50")


def test_moms_from_lines_groups_by_rate_and_rounds_half_up_per_group():
    lines = [
        MomsLine(D("100.00"), D("25")),
        MomsLine(D("0.30"), D("25")),  # group 25: 100.30 -> 25.075 -> 25.08 (half up)
        MomsLine(D("200.00"), D("12")),  # group 12: 24.00
    ]
    assert moms_from_lines(lines) == D("49.08")


def test_moms_from_lines_counts_negative_lines():
    lines = [MomsLine(D("200"), D("25")), MomsLine(D("-20"), D("25"))]
    assert moms_from_lines(lines) == D("45.00")


def test_moms_from_lines_is_unknown_if_a_line_has_no_rate_or_there_are_no_lines():
    assert moms_from_lines([MomsLine(D("100"), D("25")), MomsLine(D("5"), None)]) is None
    assert moms_from_lines([]) is None


def test_totals_that_add_up():
    totals = check_totals(
        [D("1000"), D("-50"), D("96")],
        [MomsLine(D("1000"), D("25")), MomsLine(D("-50"), D("25")), MomsLine(D("96"), D("25"))],
        total_ex_moms=D("1046"),
        moms_total=D("261.50"),
        rounding=D("-0.50"),
        total_to_pay=D("1307"),
    )
    assert totals.lines_sum == D("1046")
    assert totals.difference == 0
    assert totals.to_pay_difference == 0  # 1046 + 261.50 - 0.50 = 1307
    assert totals.moms_from_lines == D("261.50")
    assert totals.moms_difference == 0
    assert totals.mismatch is False


def test_lines_that_do_not_add_up_are_a_mismatch_with_the_exact_difference():
    totals = check_totals([D("1000")], [], D("1016"), None, None, None)
    assert totals.difference == D("16")
    assert totals.to_pay_difference is None
    assert totals.moms_from_lines is None
    assert totals.mismatch is True


def test_a_total_to_pay_that_does_not_add_up_is_a_mismatch():
    totals = check_totals([D("1000")], [], D("1000"), D("250"), None, D("1251"))
    assert totals.difference == 0
    assert totals.to_pay_difference == D("1")
    assert totals.mismatch is True


def test_a_moms_difference_alone_is_only_a_difference_not_a_mismatch():
    """Suppliers round moms in different ways: the caller warns, the person need not tick."""
    totals = check_totals(
        [D("1000")], [MomsLine(D("1000"), D("25"))], D("1000"), D("251"), None, D("1251")
    )
    assert totals.moms_difference == D("1")
    assert totals.to_pay_difference == 0
    assert totals.mismatch is False


def test_the_total_to_pay_needs_the_moms_to_be_checked():
    totals = check_totals([D("1000")], [], D("1000"), None, None, D("9999"))
    assert totals.to_pay_difference is None
    assert totals.mismatch is False


def test_decimals_stay_exact_where_floats_would_drift():
    totals = check_totals([D("0.1"), D("0.2")], [], D("0.3"), None, None, None)
    assert totals.lines_sum == D("0.3")
    assert totals.difference == 0
