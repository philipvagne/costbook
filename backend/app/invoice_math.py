"""The numbers of an invoice. Pure Python: no database, no web. (docs/M3_PLAN.md sections 2, 4.)

All money is Decimal. Nothing here rounds a price: the cost of an ingredient is worked out by
app/units.py. The only rounding is moms (2 decimals, half up), and it is only used for a check.
"""

from decimal import ROUND_HALF_UP, Decimal
from typing import NamedTuple

from app.units import InvalidAmount, parse_amount

MAX_LINE_TOTAL = Decimal(1_000_000)  # one line: the same ceiling as one price (units.MAX_PRICE)
MAX_HEADER_AMOUNT = Decimal(10_000_000)  # an invoice as a whole
MAX_MOMS_RATE = Decimal(100)
MAX_ROUNDING = Decimal(1)  # öresavrundning is always less than one krona (the database agrees)


def parse_signed(text: str) -> Decimal:
    """A typed amount that may start with one minus sign ("-15,00"). The digits follow the
    same rules as every other amount (one separator, at most 4 decimals). A plus sign, a
    fancy minus (U+2212) or a second sign is refused, never guessed."""
    if not isinstance(text, str):
        raise InvalidAmount("an amount must be text")
    text = text.strip()
    if text.startswith("-"):
        rest = text[1:]
        if rest != rest.strip():
            raise InvalidAmount("no space after the minus sign")
        return -parse_amount(rest)
    return parse_amount(text)


def parse_line_total(text: str) -> Decimal:
    """The total of one line, ex moms: signed, at most 1 000 000 in size."""
    value = parse_signed(text)
    if abs(value) > MAX_LINE_TOTAL:
        raise InvalidAmount("line total out of range")
    return value


def parse_header_amount(text: str) -> Decimal:
    """Total ex moms, moms or total to pay: not negative, at most 10 000 000."""
    value = parse_amount(text)
    if value > MAX_HEADER_AMOUNT:
        raise InvalidAmount("amount out of range")
    return value


def parse_rounding(text: str) -> Decimal:
    """Öresavrundning: signed, smaller than one krona in size."""
    value = parse_signed(text)
    if abs(value) >= MAX_ROUNDING:
        raise InvalidAmount("rounding must be less than one krona")
    return value


def parse_moms_rate(text: str) -> Decimal:
    """A moms rate as printed on the line ("25", "12", "6,5"): 0 to 100. Never used for costing,
    and no rate is built into the program."""
    value = parse_amount(text)
    if value > MAX_MOMS_RATE:
        raise InvalidAmount("moms rate out of range")
    return value


def net_price(line_total: Decimal, attached_discounts: list[Decimal]) -> Decimal:
    """What was really paid for an ingredient line: its own total plus the (negative) discount
    lines attached to it. Can be zero or less if the discounts are too big; the caller refuses."""
    return line_total + sum(attached_discounts, Decimal(0))


class MomsLine(NamedTuple):
    total: Decimal
    rate: Decimal | None  # None: the line shows no rate


def moms_from_lines(lines: list[MomsLine]) -> Decimal | None:
    """The moms the lines add up to: for each rate, (sum of the line totals) x rate / 100,
    rounded half up to 2 decimals, and the groups added. None if any line has no rate (then
    there is nothing to compare). Suppliers round moms in different ways (per line, per rate,
    at the bottom), so a small difference to the printed moms is normal: the caller only warns."""
    if not lines or any(line.rate is None for line in lines):
        return None
    per_rate: dict[Decimal, Decimal] = {}
    for line in lines:
        assert line.rate is not None
        per_rate[line.rate] = per_rate.get(line.rate, Decimal(0)) + line.total
    return sum(
        (
            (total * rate / 100).quantize(Decimal("0.01"), ROUND_HALF_UP)
            for rate, total in per_rate.items()
        ),
        Decimal(0),
    )


class Totals(NamedTuple):
    lines_sum: Decimal  # every line, signed
    difference: Decimal  # header total ex moms minus lines_sum (0 = they add up)
    to_pay_difference: Decimal | None  # total to pay minus (ex moms + moms + rounding), if known
    moms_from_lines: Decimal | None
    moms_difference: Decimal | None  # printed moms minus moms_from_lines, if both known
    mismatch: bool  # the lines or the total to pay do not add up: needs the person's tick


def check_totals(
    line_totals: list[Decimal],
    moms_lines: list[MomsLine],
    total_ex_moms: Decimal,
    moms_total: Decimal | None,
    rounding: Decimal | None,
    total_to_pay: Decimal | None,
) -> Totals:
    """Compare what the invoice says with what its lines add up to. Nothing is fixed here."""
    lines_sum = sum(line_totals, Decimal(0))
    difference = total_ex_moms - lines_sum
    to_pay_difference = None
    if moms_total is not None and total_to_pay is not None:
        expected = total_ex_moms + moms_total + (rounding or Decimal(0))
        to_pay_difference = total_to_pay - expected
    from_lines = moms_from_lines(moms_lines)
    moms_difference = (
        moms_total - from_lines if (moms_total is not None and from_lines is not None) else None
    )
    mismatch = difference != 0 or bool(to_pay_difference)
    return Totals(lines_sum, difference, to_pay_difference, from_lines, moms_difference, mismatch)
