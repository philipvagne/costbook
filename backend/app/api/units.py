from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.api.auth import CurrentSession, require_session
from app.api.errors import ErrorResponse
from app.units import BASE_UNIT, DISPLAY_UNIT, FAMILIES, UNITS, plain

router = APIRouter(prefix="/units", tags=["units"])


class UnitOut(BaseModel):
    unit: str  # what the person picks: "cl", "kg", ...
    family: str  # "volume", "weight" or "count"
    to_base: str  # how many base units one of these is, as plain digits ("10" for cl)


class FamilyOut(BaseModel):
    family: str
    base_unit: str  # what costs are stored per: ml, g or piece
    display_unit: str  # what prices are shown per: l, kg or piece


class UnitsOut(BaseModel):
    families: list[FamilyOut]
    units: list[UnitOut]


@router.get("", response_model=UnitsOut, responses={401: {"model": ErrorResponse}})
def list_units(_: CurrentSession = Depends(require_session)) -> UnitsOut:
    """The units a person can choose, so the front end never keeps its own list."""
    return UnitsOut(
        families=[
            FamilyOut(family=f, base_unit=BASE_UNIT[f], display_unit=DISPLAY_UNIT[f])
            for f in FAMILIES
        ],
        units=[
            UnitOut(unit=name, family=unit.family, to_base=plain(unit.to_base))
            for name, unit in UNITS.items()
        ],
    )
