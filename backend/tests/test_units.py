"""Units, amounts and cost per base unit: exact values, edge cases, and the rules that must
never be broken (no float, no conversion across families, rounding half up once)."""

from decimal import Decimal as D

import pytest

from app.units import (
    BASE_UNIT,
    DISPLAY_UNIT,
    FAMILIES,
    UNITS,
    InvalidAmount,
    UnitNotInFamily,
    check_packs,
    convert,
    cost_per_base_unit,
    display_price,
    parse_amount,
    parse_pack_size,
    parse_packs,
    parse_price,
    unit_in_family,
)

# --- The unit table ----------------------------------------------------------------------


def test_every_unit_belongs_to_a_known_family_and_has_a_whole_number_factor():
    for name, unit in UNITS.items():
        assert unit.family in FAMILIES, name
        assert unit.to_base == unit.to_base.to_integral_value(), name
        assert unit.to_base >= 1


def test_the_base_units_have_factor_one():
    for family, base in BASE_UNIT.items():
        assert UNITS[base].family == family and UNITS[base].to_base == 1


def test_the_expected_units_exist_and_nothing_else():
    assert set(UNITS) == {"ml", "cl", "dl", "l", "g", "kg", "piece"}  # no oz, no dussin


# --- Typed amounts -----------------------------------------------------------------------


@pytest.mark.parametrize(
    "text, expected",
    [
        ("12", D("12")),
        ("12.50", D("12.50")),
        ("12,50", D("12.50")),  # the Swedish way
        ("0,5", D("0.5")),
        ("0.0001", D("0.0001")),
        ("  7 ", D("7")),  # spaces around are trimmed
        ("1,234", D("1.234")),  # a single separator is ALWAYS a decimal point
        ("007", D("7")),
    ],
)
def test_good_amounts_are_read_exactly(text, expected):
    assert parse_amount(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "",
        " ",
        "abc",
        "NaN",
        "nan",
        "Infinity",
        "-Infinity",
        "inf",
        "1e5",
        "1E5",
        "1_000",
        "1 000",  # a space inside
        "1.234,5",  # two separators
        "1,234.5",
        "1..2",
        ".5",
        "5.",
        "+5",
        "-5",
        "12.50 kr",
        "0.00001",  # five decimals: never rounded silently
        "٣",  # a non-ASCII digit
        "1" * 31,  # absurdly long
    ],
)
def test_bad_amounts_are_refused(text):
    with pytest.raises(InvalidAmount):
        parse_amount(text)


def test_an_amount_must_be_text():
    for not_text in (12.5, 12, None, D("12")):
        with pytest.raises(InvalidAmount):
            parse_amount(not_text)  # type: ignore[arg-type]


@pytest.mark.parametrize("text", ["0", "0,0000", "1000000,0001", "9999999"])
def test_prices_out_of_range_are_refused(text):
    with pytest.raises(InvalidAmount):
        parse_price(text)


def test_the_edges_of_the_price_range_are_accepted():
    assert parse_price("0,0001") == D("0.0001")
    assert parse_price("1000000") == D("1000000")


@pytest.mark.parametrize("text", ["0", "100000,0001", "1000000"])
def test_pack_sizes_out_of_range_are_refused(text):
    with pytest.raises(InvalidAmount):
        parse_pack_size(text)


def test_the_edges_of_the_pack_size_range_are_accepted():
    assert parse_pack_size("0.0001") == D("0.0001")
    assert parse_pack_size("100000") == D("100000")


@pytest.mark.parametrize("packs", [0, -1, 10_001, True, 1.0, "2", None])
def test_bad_pack_counts_are_refused(packs):
    with pytest.raises(InvalidAmount):
        check_packs(packs)  # type: ignore[arg-type]


def test_good_pack_counts_are_accepted():
    assert check_packs(1) == 1 and check_packs(10_000) == 10_000


# --- Families and conversion --------------------------------------------------------------


def test_a_unit_must_belong_to_the_family():
    assert unit_in_family("cl", "volume").to_base == 10
    for unit, family in [("kg", "volume"), ("cl", "weight"), ("piece", "volume"), ("l", "count")]:
        with pytest.raises(UnitNotInFamily):
            unit_in_family(unit, family)


def test_unknown_units_and_families_are_refused():
    for unit in ("oz", "dussin", "tsk", "", "CL", "litre"):
        with pytest.raises(UnitNotInFamily):
            unit_in_family(unit, "volume")
    with pytest.raises(UnitNotInFamily):
        unit_in_family("cl", "liquid")


@pytest.mark.parametrize(
    "quantity, from_unit, to_unit, expected",
    [
        (D("70"), "cl", "l", D("0.7")),
        (D("1"), "l", "ml", D("1000")),
        (D("2.5"), "dl", "cl", D("25")),
        (D("33"), "cl", "cl", D("33")),
        (D("1500"), "g", "kg", D("1.5")),
        (D("0.25"), "kg", "g", D("250")),
        (D("12"), "piece", "piece", D("12")),
    ],
)
def test_conversion_inside_a_family_is_exact(quantity, from_unit, to_unit, expected):
    assert convert(quantity, from_unit, to_unit) == expected


@pytest.mark.parametrize(
    "from_unit, to_unit",
    [("l", "kg"), ("kg", "l"), ("g", "ml"), ("piece", "g"), ("cl", "piece"), ("ml", "g")],
)
def test_weight_volume_and_count_are_never_converted_into_each_other(from_unit, to_unit):
    with pytest.raises(UnitNotInFamily):
        convert(D("1"), from_unit, to_unit)


def test_conversion_to_an_unknown_unit_is_refused():
    with pytest.raises(UnitNotInFamily):
        convert(D("1"), "oz", "g")
    with pytest.raises(UnitNotInFamily):
        convert(D("1"), "g", "oz")


# --- Cost per base unit: exact values ------------------------------------------------------


@pytest.mark.parametrize(
    "price, packs, size, unit, family, per_base, per_display, shown",
    [
        # 24 x 33 cl for 312 kr: the example in the plan
        ("312", 24, "33", "cl", "volume", "0.0393939394", "39.3939394", "39.39"),
        # a 70 cl bottle for 189 kr
        ("189", 1, "70", "cl", "volume", "0.2700000000", "270", "270.00"),
        # a 20 l keg (bag-in-box) for 1400 kr
        ("1400", 1, "20", "l", "volume", "0.0700000000", "70", "70.00"),
        # a 1 l bottle, written in ml
        ("142.50", 1, "1000", "ml", "volume", "0.1425000000", "142.5", "142.50"),
        # produce by the kilo
        ("89.90", 1, "1", "kg", "weight", "0.0899000000", "89.9", "89.90"),
        # a 25 kg sack, in grams per pack
        ("500", 1, "25000", "g", "weight", "0.0200000000", "20", "20.00"),
        # lemons: "1 pack of 12 pieces" is how weight-bought count items are entered
        ("36", 1, "12", "piece", "count", "3.0000000000", "3", "3.00"),
        # 6 packs of 12 pieces
        ("216", 6, "12", "piece", "count", "3.0000000000", "3", "3.00"),
        # a price with the comma already read
        ("0.0001", 1, "1", "ml", "volume", "0.0001000000", "0.1", "0.10"),
    ],
)
def test_cost_per_base_unit_and_display_for_real_buying_examples(
    price, packs, size, unit, family, per_base, per_display, shown
):
    cost = cost_per_base_unit(D(price), packs, D(size), unit, family)
    assert cost == D(per_base)
    assert str(cost) == per_base  # exactly ten decimals, stored and compared as text
    shown_price = display_price(cost, family)
    assert shown_price.unit == DISPLAY_UNIT[family]
    assert shown_price.exact == per_display
    assert shown_price.rounded == shown


def test_the_result_is_a_decimal_never_a_float():
    cost = cost_per_base_unit(D("312"), 24, D("33"), "cl", "volume")
    assert isinstance(cost, D)
    shown = display_price(cost, "volume")
    assert all(isinstance(part, str) for part in shown)


@pytest.mark.parametrize("bad_price", [12.5, 12, "12.5", None])
def test_floats_and_other_non_decimals_are_refused_outright(bad_price):
    with pytest.raises(TypeError):
        cost_per_base_unit(bad_price, 1, D("1"), "kg", "weight")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        cost_per_base_unit(D("1"), 1, bad_price, "kg", "weight")  # type: ignore[arg-type]


def test_a_float_cannot_sneak_into_display_or_convert_either():
    with pytest.raises(TypeError):
        display_price(0.5, "volume")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        convert(0.5, "l", "ml")  # type: ignore[arg-type]


def test_a_unit_from_the_wrong_family_is_refused_when_pricing():
    with pytest.raises(UnitNotInFamily):
        cost_per_base_unit(D("100"), 1, D("1"), "kg", "volume")
    with pytest.raises(UnitNotInFamily):
        cost_per_base_unit(D("100"), 1, D("1"), "l", "weight")


# --- Rounding ------------------------------------------------------------------------------


def test_rounding_goes_up_from_five_and_down_below():
    # 1 kr over 3 ml: 0.33333... rounds down; 2 kr over 3 ml: 0.66666... rounds up
    assert cost_per_base_unit(D("1"), 1, D("3"), "ml", "volume") == D("0.3333333333")
    assert cost_per_base_unit(D("2"), 1, D("3"), "ml", "volume") == D("0.6666666667")


def test_a_cost_that_would_round_to_zero_is_refused_not_stored():
    # 0.0001 kr over 100 000 l (1e8 ml): 1e-12, below half of 1e-10 -> would be 0
    with pytest.raises(InvalidAmount):
        cost_per_base_unit(D("0.0001"), 1, D("100000"), "l", "volume")


def test_the_smallest_storable_cost_is_accepted_and_a_tie_rounds_up():
    # 0.0001 kr over 2 000 000 ml = 5e-11: exactly half of the 10th decimal. Half UP gives the
    # minimum, 1e-10. (Half-even, Python's default for round(), would give 0 and refuse it.)
    cost = cost_per_base_unit(D("0.0001"), 1, D("2000"), "l", "volume")
    assert cost == D("0.0000000001")


def test_a_cost_too_large_to_store_is_refused():
    # 1 000 000 kr for 0.0001 ml = 1e10 per ml, over the 10-integer-digit limit
    with pytest.raises(InvalidAmount):
        cost_per_base_unit(D("1000000"), 1, D("0.0001"), "ml", "volume")


@pytest.mark.parametrize(
    "price, packs, size",
    [
        ("0", 1, "1"),
        ("-1", 1, "1"),
        ("1000000.0001", 1, "1"),
        ("1", 0, "1"),
        ("1", 1, "0"),
        ("1", 1, "100000.0001"),
        ("1", 10_001, "1"),
    ],
)
def test_out_of_range_values_are_refused_when_pricing(price, packs, size):
    with pytest.raises(InvalidAmount):
        cost_per_base_unit(D(price), packs, D(size), "ml", "volume")


def test_display_rounding_is_half_up_where_a_float_would_get_it_wrong():
    # 1.005 per litre: a float shows 1.00 (it is really 1.00499999...); half-up on the exact
    # decimal gives 1.01
    assert display_price(D("0.001005"), "volume").rounded == "1.01"
    assert display_price(D("0.001004"), "volume").rounded == "1.00"
    assert display_price(D("0.0000000001"), "volume").exact == "0.0000001"


def test_display_never_uses_exponent_notation():
    for family in FAMILIES:
        for cost in (D("0.0000000001"), D("9999999999.9999999999"), D("1E+3")):
            shown = display_price(cost, family)
            assert "e" not in shown.exact.lower() and "e" not in shown.rounded.lower()


def test_the_stored_value_does_not_change_when_it_is_displayed_and_read_back():
    cost = cost_per_base_unit(D("312"), 24, D("33"), "cl", "volume")
    again = D(display_price(cost, "volume").exact) / 1000
    assert again == cost  # the exact display string loses nothing


# --- Not-a-number values passed directly (not typed) ----------------------------------------

NOT_FINITE = [D("NaN"), D("sNaN"), D("Infinity"), D("-Infinity")]


@pytest.mark.parametrize("bad", NOT_FINITE)
def test_non_finite_decimals_are_refused_as_invalid_amounts_everywhere(bad):
    with pytest.raises(InvalidAmount):
        cost_per_base_unit(bad, 1, D("1"), "ml", "volume")
    with pytest.raises(InvalidAmount):
        cost_per_base_unit(D("1"), 1, bad, "ml", "volume")
    with pytest.raises(InvalidAmount):
        display_price(bad, "volume")
    with pytest.raises(InvalidAmount):
        convert(bad, "l", "ml")


@pytest.mark.parametrize("text, expected", [("1", 1), (" 24 ", 24), ("10000", 10_000), ("007", 7)])
def test_typed_pack_counts_are_read(text, expected):
    assert parse_packs(text) == expected


@pytest.mark.parametrize(
    "text", ["", "0", "10001", "1_0", "1.5", "1,5", "-1", "+1", "1e2", "١٢", "1 0", "٣", None]
)
def test_bad_typed_pack_counts_are_refused(text):
    with pytest.raises(InvalidAmount):
        parse_packs(text)  # type: ignore[arg-type]


def test_odd_types_for_units_and_families_are_refused_not_crashed():
    for unit in (["l"], None, 5):
        with pytest.raises(UnitNotInFamily):
            unit_in_family(unit, "volume")  # type: ignore[arg-type]
        with pytest.raises(UnitNotInFamily):
            convert(D("1"), unit, "ml")  # type: ignore[arg-type]
    with pytest.raises(UnitNotInFamily):
        display_price(D("1"), "liquid")
    with pytest.raises(UnitNotInFamily):
        display_price(D("1"), ["volume"])  # type: ignore[arg-type]


# --- Tiny and huge Decimals handed in directly -------------------------------------------------


@pytest.mark.parametrize("tiny", [D("1E-50"), D("0.00001"), D("1E-9999")])
def test_a_price_or_pack_size_with_too_many_decimals_is_refused_not_crashed(tiny):
    with pytest.raises(InvalidAmount):
        cost_per_base_unit(D("10"), 1, tiny, "g", "weight")
    with pytest.raises(InvalidAmount):
        cost_per_base_unit(tiny, 1, D("10"), "g", "weight")


def test_trailing_zeros_do_not_count_as_decimals():
    # 12.500000 is the same number as 12.5; it is fine
    assert cost_per_base_unit(D("12.500000"), 1, D("1.000000"), "kg", "weight") == D("0.0125000000")


@pytest.mark.parametrize("bad", [D("0"), D("-0"), D("-1"), D("1E+9999"), D("10000000000")])
def test_display_refuses_a_cost_that_could_never_have_been_stored(bad):
    with pytest.raises(InvalidAmount):
        display_price(bad, "weight")


def test_typed_pack_counts_with_white_space_around_are_trimmed():
    assert parse_packs("5" + chr(10)) == 5 and parse_packs(" 5 ") == 5


def test_many_decimals_are_counted_exactly_not_after_rounding():
    """38 decimals must be refused. Counting after normalize() would round the value to 28
    digits first and see no decimals at all."""
    long_one = D("1.00000000000000000000000000000000000001")
    for args in [(long_one, 1, D("10")), (D("10"), 1, long_one)]:
        with pytest.raises(InvalidAmount):
            cost_per_base_unit(*args, "g", "weight")


def test_trailing_zeros_are_not_decimals():
    assert cost_per_base_unit(D("12.5000"), 1, D("1000.0000"), "g", "weight") == D("0.0125000000")
