"""Ingredients and their prices (M2.3). Rules: docs/M2_PLAN.md sections 3, 5 and 12.

Every route here goes through the venue gate and uses the VenueScope, never the raw database
session. All numbers are sent and received as JSON strings, so nothing is ever a float.
"""

import re
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Literal, NamedTuple

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict
from sqlalchemy import desc
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.exc import IntegrityError

from app.api.errors import ErrorResponse, error
from app.api.venue_gate import venue_scope
from app.clock import get_today
from app.models import PRICE_SOURCE_MANUAL, Ingredient, IngredientPrice, Invoice
from app.names import MAX_NAME_LENGTH, clean_name
from app.tenancy import VenueScope
from app.units import (
    InvalidAmount,
    UnitNotInFamily,
    cost_per_base_unit,
    display_price,
    parse_pack_size,
    parse_packs,
    parse_price,
    plain,
    unit_in_family,
)

router = APIRouter(prefix="/venues/{venue_id}/ingredients", tags=["ingredients"])

NAME_TAKEN_CONSTRAINT = "uq_ingredients_venue_id_name_key"
EARLIEST_DATE = date(2000, 1, 1)  # an older price date is almost surely a typing mistake
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", re.ASCII)

# What the routes can answer besides success (shown in /docs and in the generated types).
ERRORS = {
    401: {"model": ErrorResponse},
    404: {"model": ErrorResponse},
    409: {"model": ErrorResponse},
}


# --- What comes in --------------------------------------------------------------------------


class Body(BaseModel):
    """Strict: a JSON number or true/false where text is expected, and any unknown field, is
    refused (invalid_request) instead of being quietly converted."""

    model_config = ConfigDict(extra="forbid", strict=True)


class PriceIn(Body):
    price: str  # kr, ex moms, for ALL the packs together ("312.00" or "312,00")
    packs: str  # how many packs were bought ("24")
    pack_size: str  # the amount in ONE pack, in pack_unit ("33")
    pack_unit: str  # ml, cl, dl, l, g, kg or piece
    effective_on: str  # the date of the price: YYYY-MM-DD


class IngredientPatch(Body):
    """Give a new name, archive or restore, or both. At least one is needed. (The unit family
    cannot be changed, so it is not here.)"""

    name: str | None = None
    archived: bool | None = None


class IngredientCreate(Body):
    name: str
    unit_family: Literal["volume", "weight", "count"]  # fixed for life
    first_price: PriceIn | None = None


# --- What goes out --------------------------------------------------------------------------


class DisplayPriceOut(BaseModel):
    unit: str  # l, kg or piece
    exact: str  # the cost per that unit, exact
    rounded: str  # the same, rounded to 2 decimals, for showing


class PriceOut(BaseModel):
    id: uuid.UUID
    price: str
    packs: str
    pack_size: str
    pack_unit: str
    cost_per_base_unit: str  # per ml, g or piece, 10 decimals at most
    shown: DisplayPriceOut
    effective_on: date
    source: str  # manual, or invoice (the price came from a saved invoice)
    created_at: datetime


class IngredientOut(BaseModel):
    id: uuid.UUID
    name: str
    unit_family: str
    archived: bool
    current_price: PriceOut | None  # None: no price yet


class IngredientDetailOut(IngredientOut):
    prices: list[PriceOut]  # the live prices, newest first
    # The saved invoice that made this ingredient (automatic add), if it still exists.
    made_from_invoice_id: uuid.UUID | None = None


class PriceAddedOut(BaseModel):
    price: PriceOut  # the row that was just saved
    current_price: PriceOut  # what the ingredient costs now (an older date may not change it)


def number(value: Decimal) -> str:
    """A stored number as plain digits: no exponent, no trailing zeros ("312", "0.0393939394")."""
    return plain(value.normalize())


def price_out(row: IngredientPrice, family: str) -> PriceOut:
    shown = display_price(row.cost_per_base_unit, family)
    return PriceOut(
        id=row.id,
        price=number(row.price),
        packs=str(row.packs),
        pack_size=number(row.pack_size),
        pack_unit=row.pack_unit,
        cost_per_base_unit=number(row.cost_per_base_unit),
        shown=DisplayPriceOut(unit=shown.unit, exact=shown.exact, rounded=shown.rounded),
        effective_on=row.effective_on,
        source=row.source,
        created_at=row.created_at,
    )


def ingredient_out(ingredient: Ingredient, current: IngredientPrice | None) -> IngredientOut:
    return IngredientOut(
        id=ingredient.id,
        name=ingredient.name,
        unit_family=ingredient.unit_family,
        archived=ingredient.archived_at is not None,
        current_price=price_out(current, ingredient.unit_family) if current else None,
    )


# --- Checking what was typed ----------------------------------------------------------------


def check_name(raw: str) -> str:
    name = clean_name(raw)
    if not 1 <= len(name) <= MAX_NAME_LENGTH:
        raise error(422, "invalid_ingredient_name")
    return name


class CheckedPrice(NamedTuple):
    price: Decimal
    packs: int
    pack_size: Decimal
    pack_unit: str
    effective_on: date
    cost: Decimal


def check_price(body: PriceIn, family: str, today: date) -> CheckedPrice:
    """Check a typed price, in this order, and report only the FIRST problem: price, packs,
    pack size, unit, date, and last the combined cost (the only check that gives
    invalid_amount, because no single field is to blame)."""
    try:
        price = parse_price(body.price)
    except InvalidAmount:
        raise error(422, "invalid_price") from None
    try:
        packs = parse_packs(body.packs)
    except InvalidAmount:
        raise error(422, "invalid_packs") from None
    try:
        pack_size = parse_pack_size(body.pack_size)
    except InvalidAmount:
        raise error(422, "invalid_pack_size") from None
    try:
        unit_in_family(body.pack_unit, family)
    except UnitNotInFamily:
        raise error(422, "unit_not_in_family") from None
    effective_on = check_date(body.effective_on, today)
    try:
        cost = cost_per_base_unit(price, packs, pack_size, body.pack_unit, family)
    except InvalidAmount:
        raise error(422, "invalid_amount") from None
    return CheckedPrice(price, packs, pack_size, body.pack_unit, effective_on, cost)


def check_date(text: str, today: date) -> date:
    if not _DATE.fullmatch(text):
        raise error(422, "invalid_date")
    try:
        found = date.fromisoformat(text)
    except ValueError:  # 2026-02-30
        raise error(422, "invalid_date") from None
    if found < EARLIEST_DATE:
        raise error(422, "invalid_date")
    if found > today:
        raise error(422, "date_in_future")
    return found


# --- Saving ---------------------------------------------------------------------------------


@contextmanager
def name_conflicts_are_409(scope: VenueScope) -> Iterator[None]:
    """The database's unique index is what really stops two live ingredients with one name
    (even when two requests arrive at the same moment). Its refusal becomes a 409. Any other
    database error is NOT hidden: it is raised again."""
    try:
        yield
    except IntegrityError as problem:
        scope.rollback()
        diagnostics = getattr(problem.orig, "diag", None)
        if getattr(diagnostics, "constraint_name", None) == NAME_TAKEN_CONSTRAINT:
            raise error(409, "duplicate_ingredient_name") from None
        raise


def new_price_row(
    scope: VenueScope, ingredient: Ingredient, checked: CheckedPrice
) -> IngredientPrice:
    row = IngredientPrice(
        ingredient_id=ingredient.id,
        price=checked.price,
        packs=checked.packs,
        pack_size=checked.pack_size,
        pack_unit=checked.pack_unit,
        cost_per_base_unit=checked.cost,
        effective_on=checked.effective_on,
        source=PRICE_SOURCE_MANUAL,
        created_by=scope.user_id,
    )
    scope.add(row)
    return row


# --- Reading --------------------------------------------------------------------------------


def current_prices(
    scope: VenueScope, ingredient_ids: list[uuid.UUID]
) -> dict[uuid.UUID, IngredientPrice]:
    """The current price of each ingredient, in ONE query: the live price with the latest date;
    on the same date the one saved last; and if even that is equal, the highest id (so the
    answer never depends on luck)."""
    if not ingredient_ids:
        return {}
    statement = (
        scope.select(
            IngredientPrice,
            IngredientPrice.ingredient_id.in_(ingredient_ids),
            IngredientPrice.deleted_at.is_(None),
        )
        .ext(distinct_on(IngredientPrice.ingredient_id))
        .order_by(
            IngredientPrice.ingredient_id,
            desc(IngredientPrice.effective_on),
            desc(IngredientPrice.created_at),
            desc(IngredientPrice.id),
        )
    )
    return {row.ingredient_id: row for row in scope.scalars(statement)}


# --- Routes ---------------------------------------------------------------------------------


@router.get("", response_model=list[IngredientOut], responses={401: ERRORS[401], 404: ERRORS[404]})
def list_ingredients(
    include_archived: bool = False, scope: VenueScope = Depends(venue_scope)
) -> list[IngredientOut]:
    """The venue's ingredients by name, each with its current price. The order is by the
    lower-case key in plain byte order (COLLATE "C"), so it is the same on every database;
    it is not Swedish dictionary order (ä, å and ö come after z, in the order ä, å, ö).
    Archived ones only when asked for."""
    conditions = [] if include_archived else [Ingredient.archived_at.is_(None)]
    ingredients = scope.scalars(
        scope.select(Ingredient, *conditions).order_by(
            Ingredient.name_key.collate("C"), Ingredient.id
        )
    )
    current = current_prices(scope, [i.id for i in ingredients])
    return [ingredient_out(i, current.get(i.id)) for i in ingredients]


@router.post(
    "",
    status_code=201,
    response_model=IngredientOut,
    responses={**ERRORS, 422: {"model": ErrorResponse}},
)
def create_ingredient(
    body: IngredientCreate,
    scope: VenueScope = Depends(venue_scope),
    today: date = Depends(get_today),
) -> IngredientOut:
    """Make an ingredient, optionally with its first price. Everything is checked before
    anything is saved, and the ingredient and its price are saved together or not at all."""
    name = check_name(body.name)
    checked = check_price(body.first_price, body.unit_family, today) if body.first_price else None
    ingredient = Ingredient(name=name, unit_family=body.unit_family)
    scope.add(ingredient)
    first_price = None
    with name_conflicts_are_409(scope):
        scope.flush()  # the unique name is checked here; also gives the ingredient its id
        if checked:
            first_price = new_price_row(scope, ingredient, checked)
        scope.commit()
    return ingredient_out(ingredient, first_price)


def find_ingredient(scope: VenueScope, ingredient_id: uuid.UUID) -> Ingredient:
    """One of THIS venue's ingredients. Another venue's id gets the same 404 as an unknown one."""
    found = scope.get(Ingredient, ingredient_id)
    if found is None:
        raise error(404, "not_found")
    return found


@router.get(
    "/{ingredient_id}",
    response_model=IngredientDetailOut,
    responses={401: ERRORS[401], 404: ERRORS[404]},
)
def get_ingredient(
    ingredient_id: uuid.UUID, scope: VenueScope = Depends(venue_scope)
) -> IngredientDetailOut:
    """One ingredient with its whole price history. The current price is the first row."""
    ingredient = find_ingredient(scope, ingredient_id)
    history = scope.scalars(
        scope.select(
            IngredientPrice,
            IngredientPrice.ingredient_id == ingredient.id,
            IngredientPrice.deleted_at.is_(None),
        ).order_by(
            desc(IngredientPrice.effective_on),
            desc(IngredientPrice.created_at),
            desc(IngredientPrice.id),
        )
    )
    origin = (
        scope.get(Invoice, ingredient.created_via_invoice_id)
        if ingredient.created_via_invoice_id
        else None
    )
    return IngredientDetailOut(
        **ingredient_out(ingredient, history[0] if history else None).model_dump(),
        prices=[price_out(row, ingredient.unit_family) for row in history],
        made_from_invoice_id=origin.id if origin and origin.deleted_at is None else None,
    )


@router.patch("/{ingredient_id}", response_model=IngredientOut, responses=ERRORS)
def change_ingredient(
    ingredient_id: uuid.UUID, body: IngredientPatch, scope: VenueScope = Depends(venue_scope)
) -> IngredientOut:
    """Rename, archive or restore. An archived ingredient can still be renamed. Archiving an
    archived one is fine (nothing changes). Restoring into a name a live ingredient has now is
    a 409."""
    if body.name is None and body.archived is None:
        raise error(422, "invalid_request")  # nothing to change
    ingredient = find_ingredient(scope, ingredient_id)
    if body.name is not None:
        ingredient.name = check_name(body.name)
    if body.archived is True and ingredient.archived_at is None:
        ingredient.archived_at = datetime.now(UTC)
    elif body.archived is False:
        ingredient.archived_at = None
    with name_conflicts_are_409(scope):
        scope.flush()
        scope.commit()
    return ingredient_out(ingredient, current_prices(scope, [ingredient.id]).get(ingredient.id))


@router.post(
    "/{ingredient_id}/prices", status_code=201, response_model=PriceAddedOut, responses=ERRORS
)
def add_price(
    ingredient_id: uuid.UUID,
    body: PriceIn,
    scope: VenueScope = Depends(venue_scope),
    today: date = Depends(get_today),
) -> PriceAddedOut:
    """Add a price. The API works out the cost per ml, g or piece (the browser never does)."""
    ingredient = find_ingredient(scope, ingredient_id)
    if ingredient.archived_at is not None:
        raise error(409, "ingredient_archived")  # restore it first
    checked = check_price(body, ingredient.unit_family, today)
    row = new_price_row(scope, ingredient, checked)
    scope.commit()
    current = current_prices(scope, [ingredient.id]).get(ingredient.id, row)
    return PriceAddedOut(
        price=price_out(row, ingredient.unit_family),
        current_price=price_out(current, ingredient.unit_family),
    )


@router.delete(
    "/{ingredient_id}/prices/{price_id}",
    status_code=204,
    responses={401: ERRORS[401], 404: ERRORS[404]},
)
def delete_price(
    ingredient_id: uuid.UUID, price_id: uuid.UUID, scope: VenueScope = Depends(venue_scope)
) -> None:
    """Remove a mistaken price. The row stays in the database (deleted_at) but is hidden and
    ignored for the current price. A price that belongs to another ingredient is a 404."""
    ingredient = find_ingredient(scope, ingredient_id)
    row = scope.get(IngredientPrice, price_id)
    if row is None or row.ingredient_id != ingredient.id or row.deleted_at is not None:
        raise error(404, "not_found")
    row.deleted_at = datetime.now(UTC)
    scope.commit()
