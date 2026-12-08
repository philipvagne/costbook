"""parse_pack_text and strip_pack_text: a table of exact examples, one test per rule."""

from decimal import Decimal

import pytest

from app.units import PackText, parse_pack_text, strip_pack_text

SURE = [
    ("Cola 24x33cl BRK", PackText(24, Decimal(33), "cl", "BRK")),
    ("Vin röd 6 x 70 cl", PackText(6, Decimal(70), "cl", None)),
    ("Mjöl 6x1kg", PackText(6, Decimal(1), "kg", None)),
    ("Ris 2x5kg", PackText(2, Decimal(5), "kg", None)),
    ("Öl 1x30L FAT", PackText(1, Decimal(30), "l", "FAT")),
    ("Ägg FP 12", PackText(12, Decimal(1), "piece", None)),
    ("Juice 12X1,5L", PackText(12, Decimal("1.5"), "l", None)),
    ("24x33CL BRK", PackText(24, Decimal(33), "cl", "BRK")),
    ("  Cola 24x33cl  ", PackText(24, Decimal(33), "cl", None)),
]

BLANK = [
    ("Gin 70cl", "a bare size with no N x"),
    ("Mjöl 5kg", "a bare size"),
    ("Cola 24x33cl 12x1l", "two pack patterns"),
    ("Cola 24x33cl FP 12", "two pack patterns of different kinds"),
    ("Cola 24x33oz", "a unit not in the table"),
    ("Cola 0x33cl", "zero packs"),
    ("Cola 24x0cl", "zero size"),
    ("Cola 99999x33cl", "a huge count"),
    ("Cola 24x1.500l", "an ambiguous size"),
    ("Cola 24x1,500l", "an ambiguous size with a comma"),
    ("Cola 1,5x2l", "a decimal count"),
    ("Maxi24x33cl", "an x inside a word"),
    ("Pax2x5kg", "an x inside a word, with a number after it"),
    ("Cola 24x33cl blandade smaker", "pack text in the middle"),
    ("24x33cl Cola", "pack text at the start (a word is not a container code)"),
    ("Cola 24x33cl BRKXXXX", "a container code that is too long"),
    ("", "empty"),
    ("FP 0", "zero pieces"),
    ("FP 12 st", "something after FP 12"),
]


@pytest.mark.parametrize(("text", "expected"), SURE)
def test_sure_pack_text_is_read(text, expected):
    assert parse_pack_text(text) == expected


@pytest.mark.parametrize(("text", "why"), BLANK)
def test_unsure_pack_text_is_blank(text, why):
    assert parse_pack_text(text) is None, why


def test_not_text_is_blank():
    assert parse_pack_text(None) is None  # type: ignore[arg-type]
    assert parse_pack_text(24) is None  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("text", "name"),
    [
        ("Cola 24x33cl BRK", "Cola"),
        ("Vin röd - 6 x 70 cl", "Vin röd"),
        ("Ägg FP 12", "Ägg"),
        ("Gin 70cl", "Gin 70cl"),  # not sure: left as it is
        ("  Plain name ", "Plain name"),
        ("Cola 24x33cl 12x1l", "Cola 24x33cl 12x1l"),
        ("24x33cl", ""),
    ],
)
def test_stripping_removes_only_a_sure_pack_text(text, name):
    assert strip_pack_text(text) == name
