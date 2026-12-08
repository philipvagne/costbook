"""Invoices, manual path (M3.1b). Rules: docs/M3_PLAN.md sections 2 to 5 and 12.

Same habits as the ingredient routes: every route goes through the venue gate and the
VenueScope, every number is a JSON string, nothing is saved before it has all been checked.
The browser does no money maths: `check` (saves nothing) and the confirm both answer with
sums, differences and per-line prices worked out here.
"""

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import NamedTuple

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.api.errors import ErrorResponse
from app.api.ingredients import (
    Body,
    DisplayPriceOut,
    check_date,
    current_prices,
    number,
)
from app.api.venue_gate import venue_scope
from app.clock import get_today
from app.invoice_math import (
    MomsLine,
    Totals,
    check_totals,
    net_price,
    parse_header_amount,
    parse_line_total,
    parse_moms_rate,
    parse_rounding,
)
from app.models import (
    INVOICE_LINE_KINDS,
    MAX_INVOICE_NUMBER_LENGTH,
    MAX_LINE_TEXT_LENGTH,
    MAX_SUPPLIER_LENGTH,
    Ingredient,
)
from app.names import clean_name
from app.tenancy import VenueScope
from app.units import (
    UNITS,
    InvalidAmount,
    UnitNotInFamily,
    cost_per_base_unit,
    display_price,
    parse_pack_size,
    parse_packs,
    unit_in_family,
)

router = APIRouter(prefix="/venues/{venue_id}/invoices", tags=["invoices"])

DUPLICATE_CONSTRAINT = "uq_invoices_venue_id_supplier_key_number_key"
MAX_LINES = 200
LIST_LIMIT = 200  # the list shows the newest invoices; paging comes when it is needed
PRICE_JUMP = Decimal("0.30")  # a new cost more than 30 % away from the current one is flagged


# --- What comes in --------------------------------------------------------------------------


class LineIn(Body):
    """One line, exactly as typed. Text for every number; amounts only where the kind needs
    them (see docs/M3_PLAN.md section 3)."""

    kind: str  # ingredient, pant, freight, discount or other
    text: str  # as printed on the invoice
    line_total: str  # ex moms, after the line's own discount; "-15,00" for a discount
    packs: str | None = None  # all packs on the line (quantity x items per quantity)
    pack_size: str | None = None
    pack_unit: str | None = None
    moms_rate: str | None = None  # as printed ("25"); only used for the total check
    ingredient_id: str | None = None  # an ingredient line needs one
    discount_for_line: int | None = None  # a discount line: the NUMBER (1, 2, ...) of the
    # earlier ingredient line it belongs to


class InvoiceIn(Body):
    supplier_name: str
    invoice_number: str | None = None
    invoice_date: str  # YYYY-MM-DD
    total_ex_moms: str
    moms_total: str | None = None
    rounding: str | None = None  # öresavrundning, signed
    total_to_pay: str | None = None
    lines: list[LineIn]


class InvoiceConfirm(InvoiceIn):
    acknowledge_mismatch: bool = False  # "I know the totals do not add up, save it anyway"


# --- What goes out --------------------------------------------------------------------------


class ProblemOut(BaseModel):
    line: int | None  # 1, 2, ... or None for the header (and for the line count)
    field: str
    code: str


class InvoiceProblems(BaseModel):
    code: str  # always "invalid_invoice"
    problems: list[ProblemOut]


class InvoiceErrorResponse(BaseModel):
    detail: InvoiceProblems


class WarningOut(BaseModel):
    code: str  # same_ingredient_twice, price_jump, moms_differs
    line: int | None


class LineCheckOut(BaseModel):
    line: int
    price_paid: str | None  # an ingredient line: its total plus its attached discounts
    shown: DisplayPriceOut | None  # what that makes per litre, kilogram or piece
    current: DisplayPriceOut | None  # what the ingredient costs now, if it has a price


class TotalsOut(BaseModel):
    lines_sum: str
    difference: str  # total ex moms minus lines_sum; "0" when they add up
    to_pay_difference: str | None
    moms_from_lines: str | None
    moms_difference: str | None
    mismatch: bool  # the person must tick "save it anyway" to confirm


class CheckOut(TotalsOut):
    lines: list[LineCheckOut]
    warnings: list[WarningOut]


class IngredientRefOut(BaseModel):
    id: uuid.UUID
    name: str
    archived: bool


class LinePriceOut(BaseModel):
    id: uuid.UUID
    price_paid: str
    shown: DisplayPriceOut
    removed: bool  # the price was deleted on the ingredient page


class LineOut(BaseModel):
    id: uuid.UUID
    position: int
    kind: str
    text: str
    line_total: str
    packs: str | None
    pack_size: str | None
    pack_unit: str | None
    moms_rate: str | None
    ingredient: IngredientRefOut | None
    discount_for_line: int | None
    price: LinePriceOut | None  # only an ingredient line makes a price


class InvoiceSummaryOut(BaseModel):
    id: uuid.UUID
    supplier_name: str
    invoice_number: str | None
    invoice_date: date
    total_ex_moms: str
    line_count: int
    mismatch: bool
    created_at: datetime


class InvoiceOut(TotalsOut):
    id: uuid.UUID
    supplier_name: str
    invoice_number: str | None
    invoice_date: date
    total_ex_moms: str
    moms_total: str | None
    rounding: str | None
    total_to_pay: str | None
    created_at: datetime
    lines: list[LineOut]


ERRORS = {
    401: {"model": ErrorResponse},
    404: {"model": ErrorResponse},
    422: {"model": InvoiceErrorResponse},
}


def invalid_invoice(problems: list[ProblemOut]) -> HTTPException:
    return HTTPException(
        status_code=422,
        detail={
            "code": "invalid_invoice",
            "problems": [problem.model_dump() for problem in problems],
        },
    )


# --- Checking what was typed ----------------------------------------------------------------


@dataclass
class CheckedLine:
    number: int  # 1, 2, ... in the order given
    kind: str
    text: str
    total: Decimal
    packs: int | None = None
    pack_size: Decimal | None = None
    pack_unit: str | None = None
    moms_rate: Decimal | None = None
    ingredient: Ingredient | None = None
    discount_for_line: int | None = None
    discounts: list[Decimal] = field(default_factory=list)  # attached discounts (ingredient)
    net: Decimal | None = None  # ingredient line: total plus attached discounts
    cost: Decimal | None = None  # ingredient line: per base unit, from the net price


class CheckedInvoice(NamedTuple):
    supplier_name: str
    invoice_number: str | None
    invoice_date: date
    total_ex_moms: Decimal
    moms_total: Decimal | None
    rounding: Decimal | None
    total_to_pay: Decimal | None
    lines: list[CheckedLine]


def _parse(problems: list[ProblemOut], line: int | None, name: str, code: str, parse, value):
    """Run one parser; on a bad value, note the problem and return None."""
    try:
        return parse(value)
    except InvalidAmount:
        problems.append(ProblemOut(line=line, field=name, code=code))
        return None


def _check_header(
    body: InvoiceIn, today: date, problems: list[ProblemOut]
) -> tuple[str | None, str | None, date | None, dict[str, Decimal | None]]:
    supplier = clean_name(body.supplier_name)
    if not 1 <= len(supplier) <= MAX_SUPPLIER_LENGTH:
        problems.append(ProblemOut(line=None, field="supplier_name", code="invalid_supplier"))
        supplier = None
    number_text = None
    if body.invoice_number is not None:
        number_text = clean_name(body.invoice_number)
        if not 1 <= len(number_text) <= MAX_INVOICE_NUMBER_LENGTH:
            problems.append(
                ProblemOut(line=None, field="invoice_number", code="invalid_invoice_number")
            )
            number_text = None
    invoice_date = None
    try:
        invoice_date = check_date(body.invoice_date, today)
    except HTTPException as problem:
        problems.append(ProblemOut(line=None, field="invoice_date", code=problem.detail["code"]))
    amounts: dict[str, Decimal | None] = {
        "total_ex_moms": _parse(
            problems,
            None,
            "total_ex_moms",
            "invalid_total",
            parse_header_amount,
            body.total_ex_moms,
        ),
        "moms_total": None,
        "total_to_pay": None,
        "rounding": None,
    }
    for name in ("moms_total", "total_to_pay"):
        text = getattr(body, name)
        if text is not None:
            amounts[name] = _parse(problems, None, name, "invalid_total", parse_header_amount, text)
    if body.rounding is not None:
        amounts["rounding"] = _parse(
            problems, None, "rounding", "invalid_rounding", parse_rounding, body.rounding
        )
    return supplier, number_text, invoice_date, amounts


def _check_amounts(
    line: LineIn, number_: int, problems: list[ProblemOut], family: str | None, check_unit: bool
) -> tuple[int | None, Decimal | None, str | None]:
    """The packs, pack size and unit of one line. `family` is the ingredient's unit family; a
    line without an ingredient only needs a unit the program knows. `check_unit` is False when
    the ingredient was not found (then its family is unknown, and it already has a problem)."""
    packs = _parse(problems, number_, "packs", "invalid_packs", parse_packs, line.packs)
    size = _parse(
        problems, number_, "pack_size", "invalid_pack_size", parse_pack_size, line.pack_size
    )
    if not check_unit:
        return packs, size, None
    try:
        if family is not None:
            unit_in_family(line.pack_unit, family)
        elif line.pack_unit not in UNITS:
            raise UnitNotInFamily(str(line.pack_unit))
    except UnitNotInFamily:
        problems.append(ProblemOut(line=number_, field="pack_unit", code="unit_not_in_family"))
        return packs, size, None
    return packs, size, line.pack_unit


def _check_line(
    line: LineIn,
    number_: int,
    kinds_before: list[str],
    ingredients: dict[uuid.UUID, Ingredient],
    problems: list[ProblemOut],
) -> CheckedLine | None:
    """Check one line completely and report EVERY problem on it. None if any was found."""
    before = len(problems)

    def problem(name: str, code: str) -> None:
        problems.append(ProblemOut(line=number_, field=name, code=code))

    kind = line.kind
    if kind not in INVOICE_LINE_KINDS:
        problem("kind", "invalid_kind")
    text = clean_name(line.text)
    if not 1 <= len(text) <= MAX_LINE_TEXT_LENGTH:
        problem("text", "invalid_line_text")
    total = _parse(
        problems, number_, "line_total", "invalid_price", parse_line_total, line.line_total
    )
    moms_rate = None
    if line.moms_rate is not None:
        moms_rate = _parse(
            problems, number_, "moms_rate", "invalid_moms_rate", parse_moms_rate, line.moms_rate
        )
    # The sign of the total follows the kind: an ingredient is above zero, a discount below,
    # the rest anything but zero (returned pant is negative).
    if total is not None and kind in INVOICE_LINE_KINDS:
        wrong = (
            total <= 0 if kind == "ingredient" else total >= 0 if kind == "discount" else total == 0
        )
        if wrong:
            problem("line_total", "invalid_price")

    ingredient = None
    packs = size = unit = None
    has_amounts = any(x is not None for x in (line.packs, line.pack_size, line.pack_unit))
    if kind == "ingredient":
        found = None
        if line.ingredient_id is None:
            problem("ingredient_id", "ingredient_required")
        else:
            try:
                found = ingredients.get(uuid.UUID(line.ingredient_id))
            except ValueError:
                found = None
            if found is None:
                problem("ingredient_id", "ingredient_not_found")  # also another venue's id
            elif found.archived_at is not None:
                problem("ingredient_id", "ingredient_archived")
            else:
                ingredient = found
        packs, size, unit = _check_amounts(
            line,
            number_,
            problems,
            found.unit_family if found is not None else None,
            check_unit=found is not None,
        )
        if line.discount_for_line is not None:
            problem("discount_for_line", "discount_target_invalid")
    else:
        if line.ingredient_id is not None:
            problem("ingredient_id", "ingredient_not_allowed")
        if kind == "discount":
            if has_amounts:
                problem("packs", "ingredient_not_allowed")
            target = line.discount_for_line
            if target is not None and not (
                1 <= target < number_ and kinds_before[target - 1] == "ingredient"
            ):
                problem("discount_for_line", "discount_target_invalid")
        else:
            if line.discount_for_line is not None:
                problem("discount_for_line", "discount_target_invalid")
            if has_amounts:
                packs, size, unit = _check_amounts(line, number_, problems, None, check_unit=True)

    if len(problems) > before or total is None:
        return None
    return CheckedLine(
        number=number_,
        kind=kind,
        text=text,
        total=total,
        packs=packs,
        pack_size=size,
        pack_unit=unit,
        moms_rate=moms_rate,
        ingredient=ingredient,
        discount_for_line=line.discount_for_line if kind == "discount" else None,
    )


def check_invoice(scope: VenueScope, body: InvoiceIn, today: date) -> CheckedInvoice:
    """Check the whole draft and report ALL problems at once (422 invalid_invoice), or return
    it checked, with every ingredient line's net price and cost worked out. Saves nothing."""
    problems: list[ProblemOut] = []
    supplier, number_text, invoice_date, amounts = _check_header(body, today, problems)
    if not body.lines:
        problems.append(ProblemOut(line=None, field="lines", code="invoice_has_no_lines"))
    if len(body.lines) > MAX_LINES:
        problems.append(ProblemOut(line=None, field="lines", code="too_many_lines"))
        raise invalid_invoice(problems)

    wanted: set[uuid.UUID] = set()
    for line in body.lines:
        if line.ingredient_id is not None:
            try:
                wanted.add(uuid.UUID(line.ingredient_id))
            except ValueError:
                pass  # reported as ingredient_not_found on its line
    ingredients = (
        {i.id: i for i in scope.scalars(scope.select(Ingredient, Ingredient.id.in_(wanted)))}
        if wanted
        else {}
    )

    checked: list[CheckedLine | None] = []
    kinds: list[str] = []
    for index, line in enumerate(body.lines, start=1):
        checked.append(_check_line(line, index, kinds, ingredients, problems))
        kinds.append(line.kind)

    # The net price of each ingredient line: its own total plus the discount lines attached to it.
    by_number = {c.number: c for c in checked if c is not None}
    for c in checked:
        if c is not None and c.kind == "discount" and c.discount_for_line in by_number:
            by_number[c.discount_for_line].discounts.append(c.total)
    for c in checked:
        if c is None or c.kind != "ingredient":
            continue
        c.net = net_price(c.total, c.discounts)
        if c.net <= 0:
            problems.append(
                ProblemOut(line=c.number, field="line_total", code="price_not_positive")
            )
            continue
        try:
            assert c.ingredient is not None and c.packs and c.pack_size and c.pack_unit
            c.cost = cost_per_base_unit(
                c.net, c.packs, c.pack_size, c.pack_unit, c.ingredient.unit_family
            )
        except InvalidAmount:
            problems.append(ProblemOut(line=c.number, field="line_total", code="invalid_amount"))

    if problems:
        raise invalid_invoice(problems)
    assert supplier and invoice_date and amounts["total_ex_moms"] is not None
    return CheckedInvoice(
        supplier,
        number_text,
        invoice_date,
        amounts["total_ex_moms"],
        amounts["moms_total"],
        amounts["rounding"],
        amounts["total_to_pay"],
        [c for c in checked if c is not None],
    )


def totals_of(
    line_totals: list[Decimal],
    moms_lines: list[MomsLine],
    total_ex_moms: Decimal,
    moms_total: Decimal | None,
    rounding: Decimal | None,
    total_to_pay: Decimal | None,
) -> Totals:
    return check_totals(line_totals, moms_lines, total_ex_moms, moms_total, rounding, total_to_pay)


def totals_out(totals: Totals) -> dict:
    def text(value: Decimal | None) -> str | None:
        return None if value is None else number(value)

    return {
        "lines_sum": number(totals.lines_sum),
        "difference": number(totals.difference),
        "to_pay_difference": text(totals.to_pay_difference),
        "moms_from_lines": text(totals.moms_from_lines),
        "moms_difference": text(totals.moms_difference),
        "mismatch": totals.mismatch,
    }


def totals_of_checked(invoice: CheckedInvoice) -> Totals:
    return totals_of(
        [c.total for c in invoice.lines],
        [MomsLine(c.total, c.moms_rate) for c in invoice.lines],
        invoice.total_ex_moms,
        invoice.moms_total,
        invoice.rounding,
        invoice.total_to_pay,
    )


@router.post("/check", response_model=CheckOut, responses=ERRORS)
def check_a_draft(
    body: InvoiceIn,
    scope: VenueScope = Depends(venue_scope),
    today: date = Depends(get_today),
) -> CheckOut:
    """Check a draft invoice WITHOUT saving anything: every problem at once, the sums and
    differences, each ingredient line's price per litre/kilogram/piece, and warnings. The
    browser shows these; it does no maths of its own."""
    invoice = check_invoice(scope, body, today)
    totals = totals_of_checked(invoice)
    ingredient_ids = [c.ingredient.id for c in invoice.lines if c.ingredient is not None]
    current = current_prices(scope, ingredient_ids)
    lines: list[LineCheckOut] = []
    warnings: list[WarningOut] = []
    seen: set[uuid.UUID] = set()
    for c in invoice.lines:
        if c.kind != "ingredient" or c.ingredient is None or c.cost is None or c.net is None:
            lines.append(LineCheckOut(line=c.number, price_paid=None, shown=None, current=None))
            continue
        family = c.ingredient.unit_family
        shown = display_price(c.cost, family)
        now = current.get(c.ingredient.id)
        now_shown = display_price(now.cost_per_base_unit, family) if now else None
        lines.append(
            LineCheckOut(
                line=c.number,
                price_paid=number(c.net),
                shown=DisplayPriceOut(unit=shown.unit, exact=shown.exact, rounded=shown.rounded),
                current=DisplayPriceOut(
                    unit=now_shown.unit, exact=now_shown.exact, rounded=now_shown.rounded
                )
                if now_shown
                else None,
            )
        )
        if c.ingredient.id in seen:
            warnings.append(WarningOut(code="same_ingredient_twice", line=c.number))
        seen.add(c.ingredient.id)
        if (
            now is not None
            and abs(c.cost - now.cost_per_base_unit) > PRICE_JUMP * now.cost_per_base_unit
        ):
            warnings.append(WarningOut(code="price_jump", line=c.number))
    if totals.moms_difference:
        warnings.append(WarningOut(code="moms_differs", line=None))
    return CheckOut(**totals_out(totals), lines=lines, warnings=warnings)
