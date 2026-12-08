"""Venue settings (M3.4b). Only one so far: add new ingredients automatically from invoices.

Anyone in the venue may read it (the invoice screen needs it); only an owner may change it.
"""

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.api.errors import ErrorResponse, error
from app.api.ingredients import Body
from app.api.venue_gate import venue_scope
from app.models import ROLE_OWNER
from app.tenancy import VenueScope

router = APIRouter(prefix="/venues/{venue_id}/settings", tags=["settings"])

ERRORS = {401: {"model": ErrorResponse}, 404: {"model": ErrorResponse}}


class SettingsOut(BaseModel):
    auto_add_ingredients: bool
    can_change: bool  # the signed-in person may change it (owners only)


class SettingsIn(Body):
    auto_add_ingredients: bool


def settings_out(scope: VenueScope) -> SettingsOut:
    return SettingsOut(
        auto_add_ingredients=scope.venue.auto_add_ingredients,
        can_change=may_change_settings(scope.role),
    )


def may_change_settings(role: str) -> bool:
    """One place that decides who may change settings. Another role (later) is refused here."""
    return role == ROLE_OWNER


@router.get("", response_model=SettingsOut, responses=ERRORS)
def get_settings(scope: VenueScope = Depends(venue_scope)) -> SettingsOut:
    return settings_out(scope)


@router.put(
    "",
    response_model=SettingsOut,
    responses={**ERRORS, 403: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
)
def change_settings(body: SettingsIn, scope: VenueScope = Depends(venue_scope)) -> SettingsOut:
    """Set the venue's settings. 403 `not_allowed` unless the person is an owner."""
    if not may_change_settings(scope.role):
        raise error(403, "not_allowed")
    scope.venue.auto_add_ingredients = body.auto_add_ingredients
    scope.commit()
    return settings_out(scope)
