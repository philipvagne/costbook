"""Invoices, manual path (M3.1b). Rules: docs/M3_PLAN.md sections 2 to 5 and 12.

Same habits as the ingredient routes: every route goes through the venue gate and the
VenueScope, every number is a JSON string, nothing is saved before it has all been checked.
The browser does no money maths: `check` (saves nothing) and the confirm both answer with
sums, differences and per-line prices worked out here.
"""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import NamedTuple

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import desc
from sqlalchemy.exc import IntegrityError

from app import match_memory
from app.api.errors import ErrorResponse, error
from app.api.ingredients import (
    NAME_TAKEN_CONSTRAINT,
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
    PRICE_SOURCE_INVOICE,
    ImportBatch,
    Ingredient,
    IngredientPrice,
    Invoice,
    InvoiceLine,
)
from app.names import MAX_NAME_LENGTH, clean_name, name_key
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
ATTACHABLE_KINDS = ("discount", "pant")  # kinds that may point at an ingredient line
LIST_LIMIT = 200  # the list shows the newest invoices; paging comes when it is needed
MAX_NEW_INGREDIENTS = 30  # most new ingredients one invoice may make (M3.4b)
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
    ingredient_id: str | None = None  # an ingredient line needs one ...
    # ... or, when the venue's setting "add new ingredients automatically" is on, the NAME of an
    # ingredient to make when the invoice is saved (the family comes from pack_unit). A name that
    # already belongs to a live ingredient just links to it; one that belongs to an archived
    # ingredient is refused.
    new_ingredient_name: str | None = None
    attaches_to_line: int | None = None  # a discount or pant line: the NUMBER (1, 2, ...) of the
    # earlier ingredient line it belongs to


class InvoiceIn(Body):
    supplier_name: str
    invoice_number: str | None = None
    invoice_date: str  # YYYY-MM-DD
    # Total ex moms as printed on the invoice. Left out, the invoice is stored with the sum of
    # its lines as its total, and nothing is compared (the answer says total_given is false).
    total_ex_moms: str | None = None
    moms_total: str | None = None
    rounding: str | None = None  # öresavrundning, signed
    total_to_pay: str | None = None
    lines: list[LineIn]


class InvoiceConfirm(InvoiceIn):
    acknowledge_mismatch: bool = False  # "I know the totals do not add up, save it anyway"
    # An invoice that came from an upload names its batch, so what the person accepted can be
    # recorded next to what was proposed (the accuracy record, docs/M3_PLAN.md section 3).
    import_batch_id: str | None = None  # the `batch_id` an upload answered with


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
    code: str  # same_ingredient_twice, price_jump, moms_differs, duplicate_invoice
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


class NewIngredientOut(BaseModel):
    name: str
    unit_family: str
    lines: list[int]  # the invoice lines that will use it


class CheckOut(TotalsOut):
    total_ex_moms: str  # the total used: as typed, or the lines' sum if none was given
    total_given: bool  # False: nothing was compared with the invoice's own total
    lines: list[LineCheckOut]
    warnings: list[WarningOut]
    will_create: list[NewIngredientOut]  # what Save will make: the person sees it before Save


class IngredientRefOut(BaseModel):
    id: uuid.UUID
    name: str
    archived: bool
    created_here: bool = False  # this invoice made the ingredient (the "ny" tag)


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
    attaches_to_line: int | None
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
    ingredient: Ingredient | None = None  # for a NEW one: not saved yet (see AutoAdd)
    new_ingredient: bool = False  # the ingredient above is one this invoice will make
    attaches_to_line: int | None = None
    discounts: list[Decimal] = field(default_factory=list)  # attached discounts (ingredient)
    net: Decimal | None = None  # ingredient line: total plus attached discounts
    cost: Decimal | None = None  # ingredient line: per base unit, from the net price


class CheckedInvoice(NamedTuple):
    supplier_name: str
    invoice_number: str | None
    invoice_date: date
    total_ex_moms: Decimal  # as typed, or the lines' sum when none was given
    moms_total: Decimal | None
    rounding: Decimal | None
    total_to_pay: Decimal | None
    lines: list[CheckedLine]
    total_given: bool = True  # False: the person left the total out, so it is the lines' sum
    new_ingredients: tuple[Ingredient, ...] = ()  # to be made at Save (not in the session)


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
        "total_ex_moms": None
        if body.total_ex_moms is None
        else _parse(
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


@dataclass
class AutoAdd:
    """What `check` knows about "make this ingredient when saving": whether the venue allows it,
    which names are taken (live or archived), and the new ingredients made so far in THIS check
    (one per name, so two lines with the same new name share one). They are plain objects, never
    added to the database session here."""

    on: bool
    live: dict[str, Ingredient] = field(default_factory=dict)  # by name_key
    archived: dict[str, Ingredient] = field(default_factory=dict)
    made: dict[str, Ingredient] = field(default_factory=dict)


def _load_auto_add(scope: VenueScope, body: InvoiceIn) -> AutoAdd:
    auto = AutoAdd(on=scope.venue.auto_add_ingredients)
    keys = {
        name_key(line.new_ingredient_name)
        for line in body.lines
        if line.new_ingredient_name is not None and clean_name(line.new_ingredient_name)
    }
    if keys:
        for found in scope.scalars(scope.select(Ingredient, Ingredient.name_key.in_(keys))):
            (auto.archived if found.archived_at is not None else auto.live)[found.name_key] = found
    return auto


def _resolve_new_ingredient(
    line: LineIn, number_: int, auto: AutoAdd, problems: list[ProblemOut]
) -> tuple[Ingredient | None, bool]:
    """The ingredient for a line that names a NEW one: (ingredient, will_be_made). Reports the
    problems it finds on the line."""

    def problem(name: str, code: str) -> None:
        problems.append(ProblemOut(line=number_, field=name, code=code))

    assert line.new_ingredient_name is not None
    if not auto.on:
        problem("new_ingredient_name", "auto_add_off")
        return None, False
    name = clean_name(line.new_ingredient_name)
    if not 1 <= len(name) <= MAX_NAME_LENGTH:
        problem("new_ingredient_name", "invalid_ingredient_name")
        return None, False
    key = name_key(name)
    if key in auto.live:
        return auto.live[key], False  # the name exists: link to it, never a second one
    if key in auto.archived:
        problem("new_ingredient_name", "ingredient_archived")
        return None, False
    if line.pack_unit not in UNITS:
        problem("pack_unit", "unit_not_in_family")
        return None, False
    if key not in auto.made:
        auto.made[key] = Ingredient(
            id=uuid.uuid4(),
            name=name,
            unit_family=UNITS[line.pack_unit].family,
            source="invoice",
        )
    return auto.made[key], True


def _check_line(
    line: LineIn,
    number_: int,
    kinds_before: list[str],
    ingredients: dict[uuid.UUID, Ingredient],
    problems: list[ProblemOut],
    auto: AutoAdd,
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
    is_new = False
    packs = size = unit = None
    has_amounts = any(x is not None for x in (line.packs, line.pack_size, line.pack_unit))
    if kind == "ingredient":
        found = None
        if line.ingredient_id is None and line.new_ingredient_name is not None:
            ingredient, is_new = _resolve_new_ingredient(line, number_, auto, problems)
            found = ingredient
        elif line.ingredient_id is None:
            problem("ingredient_id", "ingredient_required")
        else:
            if line.new_ingredient_name is not None:
                problem("new_ingredient_name", "ingredient_not_allowed")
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
        if line.attaches_to_line is not None:
            problem("attaches_to_line", "attach_target_invalid")
    else:
        if line.ingredient_id is not None:
            problem("ingredient_id", "ingredient_not_allowed")
        if line.new_ingredient_name is not None:
            problem("new_ingredient_name", "ingredient_not_allowed")
        if kind == "discount" and has_amounts:
            problem("packs", "ingredient_not_allowed")
        if kind in ATTACHABLE_KINDS:
            # A discount or a pant line may belong to an EARLIER ingredient line of this invoice.
            target = line.attaches_to_line
            if target is not None and not (
                1 <= target < number_ and kinds_before[target - 1] == "ingredient"
            ):
                problem("attaches_to_line", "attach_target_invalid")
        elif line.attaches_to_line is not None:
            problem("attaches_to_line", "attach_target_invalid")
        if kind != "discount" and has_amounts:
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
        new_ingredient=is_new,
        attaches_to_line=line.attaches_to_line if kind in ATTACHABLE_KINDS else None,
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

    auto = _load_auto_add(scope, body)
    checked: list[CheckedLine | None] = []
    kinds: list[str] = []
    for index, line in enumerate(body.lines, start=1):
        checked.append(_check_line(line, index, kinds, ingredients, problems, auto))
        kinds.append(line.kind)
    if len(auto.made) > MAX_NEW_INGREDIENTS:
        problems.append(
            ProblemOut(line=None, field="new_ingredient_name", code="too_many_new_ingredients")
        )

    # The net price of each ingredient line: its own total plus the discount lines attached to it
    # (an attached pant line is NOT added: pant is never part of an ingredient's price).
    by_number = {c.number: c for c in checked if c is not None}
    for c in checked:
        if c is not None and c.kind == "discount" and c.attaches_to_line in by_number:
            by_number[c.attaches_to_line].discounts.append(c.total)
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

    total = amounts["total_ex_moms"]
    if body.total_ex_moms is None and not problems:
        # No printed total given: it is the lines' sum (worked out here, never in the browser),
        # as long as that is a total the database accepts.
        total = sum((c.total for c in checked if c is not None), Decimal(0))
        try:
            parse_header_amount(number(total))
        except InvalidAmount:
            problems.append(ProblemOut(line=None, field="total_ex_moms", code="invalid_total"))
    if problems:
        raise invalid_invoice(problems)
    assert supplier and invoice_date and total is not None
    return CheckedInvoice(
        supplier,
        number_text,
        invoice_date,
        total,
        amounts["moms_total"],
        amounts["rounding"],
        amounts["total_to_pay"],
        [c for c in checked if c is not None],
        total_given=body.total_ex_moms is not None,
        new_ingredients=tuple(auto.made.values()),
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


def already_saved(scope: VenueScope, invoice: CheckedInvoice) -> bool:
    """Does this venue already have a live invoice with the same supplier and number? Only a
    warning here; the real rule is the unique index that makes confirm answer 409."""
    if invoice.invoice_number is None:
        return False
    found = scope.scalars(
        scope.select(
            Invoice,
            Invoice.deleted_at.is_(None),
            Invoice.supplier_key == name_key(invoice.supplier_name),
            Invoice.invoice_number_key == name_key(invoice.invoice_number),
        ).limit(1)
    )
    return len(found) > 0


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
    if already_saved(scope, invoice):
        warnings.append(WarningOut(code="duplicate_invoice", line=None))
    return CheckOut(
        **totals_out(totals),
        total_ex_moms=number(invoice.total_ex_moms),
        total_given=invoice.total_given,
        lines=lines,
        warnings=warnings,
        will_create=[
            NewIngredientOut(
                name=new.name,
                unit_family=new.unit_family,
                lines=[c.number for c in invoice.lines if c.ingredient is new],
            )
            for new in invoice.new_ingredients
        ],
    )


# --- Saving ---------------------------------------------------------------------------------


@contextmanager
def duplicate_invoice_is_409(scope: VenueScope) -> Iterator[None]:
    """The database's unique index is what really stops the same invoice (same supplier and
    number) being saved twice, even when two requests arrive at the same moment. Only its
    refusal becomes a 409; any other database error is raised again."""
    try:
        yield
    except IntegrityError as problem:
        scope.rollback()
        diagnostics = getattr(problem.orig, "diag", None)
        if getattr(diagnostics, "constraint_name", None) == DUPLICATE_CONSTRAINT:
            raise error(409, "duplicate_invoice") from None
        raise


def new_invoice_price(
    scope: VenueScope, line: CheckedLine, line_id: uuid.UUID, invoice_date: date, made_at: datetime
) -> IngredientPrice:
    """The price an ingredient line makes: stored exactly like a typed one (same fields, same
    cost), with source "invoice" and a pointer to its line. `made_at` rises with the line
    number, so of two lines for one ingredient the LATER line is the current price (a plain
    now() is the same for every row of one transaction and would tie)."""
    assert line.ingredient is not None and line.net is not None and line.cost is not None
    assert line.packs is not None and line.pack_size is not None and line.pack_unit is not None
    row = IngredientPrice(
        ingredient_id=line.ingredient.id,
        price=line.net,
        packs=line.packs,
        pack_size=line.pack_size,
        pack_unit=line.pack_unit,
        cost_per_base_unit=line.cost,
        effective_on=invoice_date,
        source=PRICE_SOURCE_INVOICE,
        invoice_line_id=line_id,
        created_by=scope.user_id,
        created_at=made_at,
    )
    scope.add(row)
    return row


def make_new_ingredients(scope: VenueScope, checked: CheckedInvoice, invoice: Invoice) -> None:
    """Make the ingredients the invoice asked for, inside the invoice's own transaction. Each one
    is made in a SAVEPOINT: if someone else made the same name a moment ago (the unique index
    refuses), only that step is undone and the transaction stays usable. The line then links to
    the ingredient that is there now, as long as it is the same kind of ingredient; otherwise the
    whole save is refused (409), and nothing is kept."""
    for new in checked.new_ingredients:
        new.created_via_invoice_id = invoice.id
        try:
            with scope.savepoint():
                scope.add(new)
                scope.flush()
        except IntegrityError as problem:
            diagnostics = getattr(problem.orig, "diag", None)
            if getattr(diagnostics, "constraint_name", None) != NAME_TAKEN_CONSTRAINT:
                raise
            existing = scope.scalars(
                scope.select(Ingredient, Ingredient.name_key == new.name_key).where(
                    Ingredient.archived_at.is_(None)
                )
            )
            if not existing or existing[0].unit_family != new.unit_family:
                raise error(409, "duplicate_ingredient_name") from None
            for c in checked.lines:
                if c.ingredient is new:
                    c.ingredient = existing[0]
                    c.new_ingredient = False


def _batch_id_of(body: InvoiceConfirm) -> uuid.UUID | None:
    if body.import_batch_id is None:
        return None
    try:
        return uuid.UUID(body.import_batch_id)
    except ValueError:
        raise error(404, "not_found") from None


def claim_batch(
    scope: VenueScope, batch_id: uuid.UUID, accepted: dict, invoice_id: uuid.UUID
) -> None:
    """Mark an upload's batch as confirmed, inside the invoice's own transaction. The row is
    locked first, so two confirms of the same upload cannot both succeed (409 batch_used)."""
    batch = scope.scalars(scope.select(ImportBatch, ImportBatch.id == batch_id).with_for_update())[
        0
    ]
    if batch.confirmed_at is not None:
        raise error(409, "batch_used")
    batch.accepted = accepted
    batch.confirmed_at = datetime.now(UTC)
    batch.invoice_id = invoice_id


def save_invoice(
    scope: VenueScope,
    checked: CheckedInvoice,
    batch_id: uuid.UUID | None = None,
    accepted: dict | None = None,
) -> Invoice:
    """Everything in ONE transaction: the invoice, its lines, a price for every ingredient
    line, and (for an upload) the batch record. Nothing is kept unless all of it works."""
    base = datetime.now(UTC)
    try:
        with duplicate_invoice_is_409(scope):
            invoice = Invoice(
                supplier_name=checked.supplier_name,
                invoice_number=checked.invoice_number,
                invoice_date=checked.invoice_date,
                total_ex_moms=checked.total_ex_moms,
                moms_total=checked.moms_total,
                rounding=checked.rounding,
                total_to_pay=checked.total_to_pay,
                created_by=scope.user_id,
            )
            scope.add(invoice)
            scope.flush()  # the unique supplier + number is checked here; gives the invoice its id
            make_new_ingredients(scope, checked, invoice)
            line_ids: dict[int, uuid.UUID] = {}
            for c in checked.lines:
                line_ids[c.number] = uuid.uuid4()
                scope.add(
                    InvoiceLine(
                        id=line_ids[c.number],
                        invoice_id=invoice.id,
                        position=c.number,
                        kind=c.kind,
                        text=c.text,
                        packs=c.packs,
                        pack_size=c.pack_size,
                        pack_unit=c.pack_unit,
                        line_total=c.total,
                        moms_rate=c.moms_rate,
                        ingredient_id=c.ingredient.id if c.ingredient else None,
                        applies_to_line_id=(
                            line_ids[c.attaches_to_line] if c.attaches_to_line else None
                        ),
                    )
                )
            scope.flush()
            for c in checked.lines:
                if c.kind == "ingredient":
                    made_at = base + timedelta(microseconds=c.number)
                    new_invoice_price(scope, c, line_ids[c.number], checked.invoice_date, made_at)
            scope.flush()
            if batch_id is not None:
                claim_batch(scope, batch_id, accepted or {}, invoice.id)
                scope.flush()
        scope.commit()
    except Exception:
        scope.rollback()  # whatever went wrong, nothing of this invoice stays
        raise
    return invoice


# --- Reading --------------------------------------------------------------------------------


def find_invoice(scope: VenueScope, invoice_id: uuid.UUID, *, deleted_ok: bool = False) -> Invoice:
    """One of THIS venue's invoices. Another venue's id gets the same 404 as an unknown one,
    and so does a deleted invoice (unless the caller is deleting it again)."""
    found = scope.get(Invoice, invoice_id)
    if found is None or (found.deleted_at is not None and not deleted_ok):
        raise error(404, "not_found")
    return found


def _optional(value: Decimal | None) -> str | None:
    return None if value is None else number(value)


def invoice_out(scope: VenueScope, invoice: Invoice) -> InvoiceOut:
    lines = scope.scalars(
        scope.select(InvoiceLine, InvoiceLine.invoice_id == invoice.id).order_by(
            InvoiceLine.position
        )
    )
    ingredient_ids = {line.ingredient_id for line in lines if line.ingredient_id}
    ingredients = (
        {
            i.id: i
            for i in scope.scalars(scope.select(Ingredient, Ingredient.id.in_(ingredient_ids)))
        }
        if ingredient_ids
        else {}
    )
    prices = scope.scalars(
        scope.select(IngredientPrice, IngredientPrice.invoice_line_id.in_([x.id for x in lines]))
    )
    price_of = {price.invoice_line_id: price for price in prices}
    position_of = {line.id: line.position for line in lines}
    totals = totals_of(
        [line.line_total for line in lines],
        [MomsLine(line.line_total, line.moms_rate) for line in lines],
        invoice.total_ex_moms,
        invoice.moms_total,
        invoice.rounding,
        invoice.total_to_pay,
    )
    out_lines = []
    for line in lines:
        price = price_of.get(line.id)
        ingredient = ingredients.get(line.ingredient_id) if line.ingredient_id else None
        shown = (
            display_price(price.cost_per_base_unit, ingredient.unit_family)
            if (price and ingredient)
            else None
        )
        out_lines.append(
            LineOut(
                id=line.id,
                position=line.position,
                kind=line.kind,
                text=line.text,
                line_total=number(line.line_total),
                packs=None if line.packs is None else str(line.packs),
                pack_size=_optional(line.pack_size),
                pack_unit=line.pack_unit,
                moms_rate=_optional(line.moms_rate),
                ingredient=IngredientRefOut(
                    id=ingredient.id,
                    name=ingredient.name,
                    archived=ingredient.archived_at is not None,
                    created_here=ingredient.created_via_invoice_id == invoice.id,
                )
                if ingredient
                else None,
                attaches_to_line=position_of.get(line.applies_to_line_id)
                if line.applies_to_line_id
                else None,
                price=LinePriceOut(
                    id=price.id,
                    price_paid=number(price.price),
                    shown=DisplayPriceOut(
                        unit=shown.unit, exact=shown.exact, rounded=shown.rounded
                    ),
                    removed=price.deleted_at is not None,
                )
                if price and shown
                else None,
            )
        )
    return InvoiceOut(
        **totals_out(totals),
        id=invoice.id,
        supplier_name=invoice.supplier_name,
        invoice_number=invoice.invoice_number,
        invoice_date=invoice.invoice_date,
        total_ex_moms=number(invoice.total_ex_moms),
        moms_total=_optional(invoice.moms_total),
        rounding=_optional(invoice.rounding),
        total_to_pay=_optional(invoice.total_to_pay),
        created_at=invoice.created_at,
        lines=out_lines,
    )


# --- Routes ---------------------------------------------------------------------------------


@router.post(
    "",
    status_code=201,
    response_model=InvoiceOut,
    responses={**ERRORS, 409: {"model": ErrorResponse}},
)
def confirm_invoice(
    body: InvoiceConfirm,
    scope: VenueScope = Depends(venue_scope),
    today: date = Depends(get_today),
) -> InvoiceOut:
    """Save a checked invoice and the prices of its ingredient lines, all or nothing. Every
    problem is reported at once (422 invalid_invoice). If the lines and the header total do not
    add up, `acknowledge_mismatch` must be true: the person has seen the difference."""
    batch_id = _batch_id_of(body)
    if batch_id is not None:
        batch = scope.get(ImportBatch, batch_id)  # another venue's batch: 404
        if batch is None or "lines" not in (batch.proposed or {}):  # only a real draft
            raise error(404, "not_found")
        if batch.confirmed_at is not None:
            raise error(409, "batch_used")
    checked = check_invoice(scope, body, today)
    if totals_of_checked(checked).mismatch and not body.acknowledge_mismatch:
        raise error(422, "total_mismatch_not_acknowledged")
    accepted = body.model_dump(mode="json", exclude={"import_batch_id", "acknowledge_mismatch"})
    invoice = save_invoice(scope, checked, batch_id, accepted)
    # Remember what these texts meant (a convenience, in its own step after the invoice is safe).
    match_memory.remember(
        scope,
        [(c.text, c.kind, c.ingredient.id if c.ingredient else None) for c in checked.lines],
    )
    return invoice_out(scope, invoice)


@router.get(
    "", response_model=list[InvoiceSummaryOut], responses={401: ERRORS[401], 404: ERRORS[404]}
)
def list_invoices(scope: VenueScope = Depends(venue_scope)) -> list[InvoiceSummaryOut]:
    """The venue's newest invoices (at most 200), newest date first. Deleted ones are not listed."""
    invoices = scope.scalars(
        scope.select(Invoice, Invoice.deleted_at.is_(None))
        .order_by(desc(Invoice.invoice_date), desc(Invoice.created_at), desc(Invoice.id))
        .limit(LIST_LIMIT)
    )
    totals: dict[uuid.UUID, list[Decimal]] = {i.id: [] for i in invoices}
    if invoices:
        for line in scope.scalars(
            scope.select(InvoiceLine, InvoiceLine.invoice_id.in_(list(totals)))
        ):
            totals[line.invoice_id].append(line.line_total)
    summaries = []
    for invoice in invoices:
        checked = check_totals(
            totals[invoice.id], [], invoice.total_ex_moms, invoice.moms_total,
            invoice.rounding, invoice.total_to_pay,
        )  # fmt: skip
        summaries.append(
            InvoiceSummaryOut(
                id=invoice.id,
                supplier_name=invoice.supplier_name,
                invoice_number=invoice.invoice_number,
                invoice_date=invoice.invoice_date,
                total_ex_moms=number(invoice.total_ex_moms),
                line_count=len(totals[invoice.id]),
                mismatch=checked.mismatch,
                created_at=invoice.created_at,
            )
        )
    return summaries


@router.get(
    "/{invoice_id}", response_model=InvoiceOut, responses={401: ERRORS[401], 404: ERRORS[404]}
)
def get_invoice(invoice_id: uuid.UUID, scope: VenueScope = Depends(venue_scope)) -> InvoiceOut:
    """One invoice with its lines, and for each ingredient line the price it made."""
    return invoice_out(scope, find_invoice(scope, invoice_id))


@router.delete(
    "/{invoice_id}",
    status_code=204,
    responses={401: ERRORS[401], 404: ERRORS[404]},
)
def delete_invoice(invoice_id: uuid.UUID, scope: VenueScope = Depends(venue_scope)) -> None:
    """Undo a mistaken invoice: it is hidden (deleted_at) and every price it made is hidden too,
    in one transaction. Nothing is removed from the database. Deleting again is fine."""
    invoice = find_invoice(scope, invoice_id, deleted_ok=True)
    if invoice.deleted_at is not None:
        return
    now = datetime.now(UTC)
    line_ids = [
        line.id
        for line in scope.scalars(scope.select(InvoiceLine, InvoiceLine.invoice_id == invoice.id))
    ]
    invoice.deleted_at = now
    if line_ids:
        for price in scope.scalars(
            scope.select(
                IngredientPrice,
                IngredientPrice.invoice_line_id.in_(line_ids),
                IngredientPrice.deleted_at.is_(None),
            )
        ):
            price.deleted_at = now
    scope.commit()
