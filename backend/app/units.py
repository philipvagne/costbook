"""Units, amounts and cost per base unit. Pure Python: no database, no web.

The rules (CLAUDE.md, docs/M2_PLAN.md section 3):
- Money and quantities are Decimal, never float.
- Every ingredient has ONE unit family: volume (base unit ml), weight (g) or count (piece).
- Units convert only inside their family. There is deliberately no way to go from weight to
  volume (that needs a density, which is not built yet).
- The cost per base unit is rounded once, to 10 decimals, half up. Nothing is rounded again.
- Display strings are a separate step: rounded half up to 2 decimals, in one place.
"""

import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation, localcontext
from typing import NamedTuple

FAMILIES = ("volume", "weight", "count")


class Unit(NamedTuple):
    family: str
    to_base: Decimal  # how many base units one of this unit is (always a whole number)


# The base units are ml, g and piece. Every factor is a whole number, so conversion is exact.
UNITS: dict[str, Unit] = {
    "ml": Unit("volume", Decimal(1)),
    "cl": Unit("volume", Decimal(10)),
    "dl": Unit("volume", Decimal(100)),
    "l": Unit("volume", Decimal(1000)),
    "g": Unit("weight", Decimal(1)),
    "kg": Unit("weight", Decimal(1000)),
    "piece": Unit("count", Decimal(1)),
}

BASE_UNIT = {"volume": "ml", "weight": "g", "count": "piece"}
# Prices are shown per litre, per kilogram and per piece (what price lists use).
DISPLAY_UNIT = {"volume": "l", "weight": "kg", "count": "piece"}

# Limits, so that no input can become a database error (docs/M2_PLAN.md section 3).
MAX_PRICE = Decimal(1_000_000)
MAX_PACKS = 10_000
MAX_PACK_SIZE = Decimal(100_000)
MAX_DECIMALS = 4  # the price and pack size are stored with 4 decimals; more is refused
COST_DECIMALS = Decimal("0.0000000001")  # 10 decimals
MIN_COST = COST_DECIMALS  # a cost that rounds to 0 is refused
MAX_COST = Decimal("9999999999.9999999999")  # fits NUMERIC(20,10)

_AMOUNT = re.compile(r"([0-9]+)(?:[.,]([0-9]+))?", re.ASCII)
MAX_AMOUNT_TEXT_LENGTH = 30


class InvalidAmount(ValueError):
    """A number that was typed wrongly, is out of range, or would give a useless cost."""


class UnitNotInFamily(ValueError):
    """An unknown unit, or one that belongs to another family than the ingredient."""


def parse_amount(text: str) -> Decimal:
    """Read a typed number: digits, then at most one '.' or ',' and more digits.

    A single separator is always a decimal point, so "1,234" is 1.234 (not one thousand), and
    thousands separators and spaces are refused. Not accepted either (Decimal() would take
    them): NaN, Infinity, exponents such as 1e5, a sign, empty text, more than 4 decimals
    (we never round what a person typed).
    """
    if not isinstance(text, str):
        raise InvalidAmount("an amount must be text")
    text = text.strip()
    if len(text) > MAX_AMOUNT_TEXT_LENGTH:
        raise InvalidAmount("too long")
    match = _AMOUNT.fullmatch(text)
    if match is None:
        raise InvalidAmount("not a number")
    whole, fraction = match.groups()
    if fraction is not None and len(fraction) > MAX_DECIMALS:
        raise InvalidAmount(f"more than {MAX_DECIMALS} decimals")
    return Decimal(f"{whole}.{fraction}" if fraction is not None else whole)


def parse_price(text: str) -> Decimal:
    """A price in kr, ex moms: above 0 and up to 1 000 000."""
    price = parse_amount(text)
    if price <= 0 or price > MAX_PRICE:
        raise InvalidAmount("price out of range")
    return price


def parse_pack_size(text: str) -> Decimal:
    """The amount in one pack (in the chosen unit): above 0 and up to 100 000."""
    size = parse_amount(text)
    if size <= 0 or size > MAX_PACK_SIZE:
        raise InvalidAmount("pack size out of range")
    return size


def parse_packs(text: str) -> int:
    """Read a typed pack count: ASCII digits only, whole number from 1 to 10 000."""
    if not isinstance(text, str):
        raise InvalidAmount("packs must be text")
    text = text.strip()
    if not re.fullmatch(r"[0-9]{1,5}", text, re.ASCII):
        raise InvalidAmount("packs must be a whole number")
    return check_packs(int(text))


def check_packs(packs: int) -> int:
    """How many packs: a whole number from 1 to 10 000."""
    if isinstance(packs, bool) or not isinstance(packs, int):
        raise InvalidAmount("packs must be a whole number")
    if packs < 1 or packs > MAX_PACKS:
        raise InvalidAmount("packs out of range")
    return packs


def unit_in_family(unit: str, family: str) -> Unit:
    """The unit's details, but only if it exists and belongs to the family."""
    if not isinstance(unit, str) or not isinstance(family, str) or family not in FAMILIES:
        raise UnitNotInFamily(f"unknown unit or family {unit!r}, {family!r}")
    found = UNITS.get(unit)
    if found is None or found.family != family:
        raise UnitNotInFamily(f"{unit!r} is not a {family} unit")
    return found


def convert(quantity: Decimal, from_unit: str, to_unit: str) -> Decimal:
    """Change a quantity to another unit of the same family (exact). Never across families."""
    _require_decimal(quantity)
    source = UNITS.get(from_unit) if isinstance(from_unit, str) else None
    if source is None:
        raise UnitNotInFamily(f"unknown unit {from_unit!r}")
    target = unit_in_family(to_unit, source.family)  # refuses another family
    with localcontext() as context:
        context.prec = 60
        return quantity * source.to_base / target.to_base


def cost_per_base_unit(
    price: Decimal, packs: int, pack_size: Decimal, unit: str, family: str
) -> Decimal:
    """Cost of ONE base unit (per ml, per g or per piece), ex moms.

    price / (packs x pack_size x factor): "24 x 33 cl for 312 kr" is 312 / (24 x 33 x 10).
    Rounded once to 10 decimals, half up. A result that would round to zero (or be too large
    to store) is refused instead of being stored wrongly.
    """
    _require_decimal(price)
    _require_decimal(pack_size)
    factor = unit_in_family(unit, family).to_base
    if price <= 0 or price > MAX_PRICE or pack_size <= 0 or pack_size > MAX_PACK_SIZE:
        raise InvalidAmount("price or pack size out of range")
    # The same 4-decimal limit as typed amounts (and as the database columns), also for a
    # Decimal handed in directly: 1E-50 is above zero but is not a usable pack size.
    if _decimals(price) > MAX_DECIMALS or _decimals(pack_size) > MAX_DECIMALS:
        raise InvalidAmount(f"more than {MAX_DECIMALS} decimals")
    check_packs(packs)
    try:
        with localcontext() as context:
            context.prec = 60  # plenty: nothing is lost before the single rounding below
            cost = (price / (packs * pack_size * factor)).quantize(COST_DECIMALS, ROUND_HALF_UP)
    except InvalidOperation:  # belt and braces: whatever the maths cannot do is our error
        raise InvalidAmount("the cost per unit cannot be calculated") from None
    if cost < MIN_COST:
        raise InvalidAmount("the cost per unit would be zero")
    if cost > MAX_COST:
        raise InvalidAmount("the cost per unit is too large")
    return cost


class DisplayPrice(NamedTuple):
    unit: str  # "l", "kg" or "piece"
    exact: str  # the stored value times the unit's factor, exact, no rounding
    rounded: str  # the same, rounded half up to 2 decimals, for showing


def display_price(cost_per_base: Decimal, family: str) -> DisplayPrice:
    """A stored cost per base unit, as a price per litre / kilogram / piece."""
    _require_decimal(cost_per_base)
    if cost_per_base <= 0 or cost_per_base > MAX_COST:
        raise InvalidAmount("a stored cost is above zero and at most the maximum")
    unit = DISPLAY_UNIT.get(family) if isinstance(family, str) else None
    if unit is None:
        raise UnitNotInFamily(f"unknown unit family {family!r}")
    factor = UNITS[unit].to_base
    with localcontext() as context:
        context.prec = 60
        exact = cost_per_base * factor
        rounded = exact.quantize(Decimal("0.01"), ROUND_HALF_UP)
    return DisplayPrice(unit, plain(exact.normalize()), plain(rounded))


def _decimals(value: Decimal) -> int:
    """How many decimals a (finite) Decimal has. 12.50 has 1 (trailing zeros do not count),
    1E-50 has 50, 1E+5 has 0."""
    # Read the digits as they are. normalize() would round to the context precision (28 digits)
    # and could make a value with 38 decimals look as if it had none.
    sign, digits, exponent = value.as_tuple()
    zeros = 0  # trailing zeros in the digits are not real decimals
    for digit in reversed(digits):
        if digit != 0:
            break
        zeros += 1
    if zeros == len(digits):  # the value is zero
        return 0
    return max(0, -(exponent + zeros))  # type: ignore[operator]


def plain(value: Decimal) -> str:
    """A Decimal as ordinary text, never with an exponent (1E+3). The caller decides about
    trailing zeros: exact values are normalised first, rounded values keep their 2 decimals."""
    return format(value, "f")


def _require_decimal(value: object) -> None:
    """Floats are refused outright (TypeError): they cannot hold money exactly. A Decimal that
    is not a finite number (NaN, Infinity) is refused as an InvalidAmount, so it can never
    turn into an unexpected error further down."""
    if not isinstance(value, Decimal):
        raise TypeError(f"expected a Decimal, got {type(value).__name__}")
    if not value.is_finite():
        raise InvalidAmount("not a finite number")


# ---- Pack text at the end of an invoice description (docs/M3_PLAN.md section 7) ----------------


class PackText(NamedTuple):
    packs: int  # packs in one outer package ("24" in 24x33cl)
    size: Decimal  # the size of one pack ("33")
    unit: str  # "cl"; a count pack ("FP 12") is 1 piece
    container: str | None  # printed code such as "BRK" or "FAT"; kept as text, never used in maths


_SIZE_UNITS = "|".join(sorted((u for u in UNITS if u != "piece"), key=len, reverse=True))
# "24x33cl BRK", "6 x 70 cl", "1x30L FAT": the text must start at the beginning of the description
# or after a space, so an x inside a word or inside a number ("1,5x2l") never matches.
_PACK_X = re.compile(
    rf"(?<!\S)([0-9]{{1,5}})\s*[xX×]\s*([0-9]+(?:[.,][0-9]+)?)\s*({_SIZE_UNITS})"
    r"(?:\s+((?-i:[A-ZÅÄÖ]{2,5})))?(?!\S)",
    re.IGNORECASE,
)
_PACK_FP = re.compile(r"(?<!\S)FP\s+([0-9]{1,5})(?!\S)", re.IGNORECASE)


def _find_pack_text(description: str) -> tuple[int, PackText] | None:
    """Where the pack text starts and what it says, or nothing when it is not certain."""
    if not isinstance(description, str):
        return None
    text = description.strip()
    found = list(_PACK_X.finditer(text)) + list(_PACK_FP.finditer(text))
    if len(found) != 1:  # none, or two pack patterns: never choose
        return None
    match = found[0]
    if match.end() != len(text):  # the pack text belongs at the END of the description
        return None
    if match.re is _PACK_FP:
        packs, size, unit, container = int(match.group(1)), Decimal(1), "piece", None
    else:
        size_text = match.group(2)
        fraction = re.split(r"[.,]", size_text)[1:]
        if fraction and len(fraction[0]) == 3:  # 1.500 could be 1,5 or one thousand five hundred
            return None
        try:
            size = parse_amount(size_text)
        except InvalidAmount:
            return None
        packs, unit, container = int(match.group(1)), match.group(3).lower(), match.group(4)
        if size <= 0 or size > MAX_PACK_SIZE:
            return None
    if packs < 1 or packs > MAX_PACKS:
        return None
    return match.start(), PackText(packs, size, unit, container.upper() if container else None)


def parse_pack_text(description: str) -> PackText | None:
    """Read the pack text at the END of a description, or return None when not sure.

    "24x33cl BRK" is 24 packs of 33 cl, container BRK. "FP 12" is 12 pieces. Never half an
    answer, never a guess: a bare "70cl", two patterns, an unknown unit, 0, a huge count, a size
    like "1.500", or a pack text in the middle of the description all give None.
    """
    found = _find_pack_text(description)
    return found[1] if found else None


def strip_pack_text(description: str) -> str:
    """The description without its pack text ("Cola 24x33cl BRK" -> "Cola"); with no sure pack
    text the description is returned as it is (only trimmed)."""
    text = description.strip() if isinstance(description, str) else ""
    found = _find_pack_text(text)
    if found is None:
        return text
    return text[: found[0]].rstrip(" ,;:-–/").strip()
