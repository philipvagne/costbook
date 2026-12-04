import uuid

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.auth import CurrentSession, VenueOut, require_session
from app.api.errors import ErrorResponse, error
from app.api.venue_gate import venue_scope
from app.db import get_db
from app.models import ROLE_OWNER, Membership, Venue
from app.tenancy import VenueScope

router = APIRouter(prefix="/venues", tags=["venues"])

MAX_VENUE_NAME_LENGTH = 100


class VenueCreate(BaseModel):
    name: str


@router.post(
    "",
    status_code=201,
    response_model=VenueOut,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
)
def create_venue(
    body: VenueCreate,
    db: Session = Depends(get_db),
    current: CurrentSession = Depends(require_session),
) -> VenueOut:
    """Create a venue. The person who creates it becomes its owner."""
    name = body.name.strip()
    if not name or len(name) > MAX_VENUE_NAME_LENGTH:
        raise error(422, "invalid_venue_name")
    venue = Venue(name=name)
    db.add(venue)
    db.flush()  # gives the venue its id
    db.add(Membership(user_id=current.user.id, venue_id=venue.id, role=ROLE_OWNER))
    db.commit()  # venue and membership are saved together, or not at all
    return VenueOut(id=venue.id, name=venue.name, role=ROLE_OWNER)


@router.get(
    "/{venue_id}",
    response_model=VenueOut,
    responses={401: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)
def get_venue(venue_id: uuid.UUID, scope: VenueScope = Depends(venue_scope)) -> VenueOut:
    """One of my venues. For any venue that is not mine: 404 (decided by the gate)."""
    return VenueOut(id=scope.venue.id, name=scope.venue.name, role=scope.role)
