import uuid

from fastapi import Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.auth import CurrentSession, require_session
from app.api.errors import error
from app.db import get_db
from app.models import Membership, Venue
from app.tenancy import VenueScope


def venue_scope(
    venue_id: uuid.UUID,
    db: Session = Depends(get_db),
    current: CurrentSession = Depends(require_session),
) -> VenueScope:
    """The gate for every route under /api/venues/{venue_id}/...

    Signed in? (401 otherwise.) A member of this venue? If not, the answer is 404, the very
    same one as for a venue that does not exist, so nobody can tell the two apart (a 403
    would reveal that the venue exists). Routes then get a VenueScope, not the raw session.
    """
    found = db.execute(
        select(Venue, Membership.role)
        .join(Membership, Membership.venue_id == Venue.id)
        .where(Membership.user_id == current.user.id, Venue.id == venue_id)
    ).first()
    if found is None:
        raise error(404, "not_found")
    venue, role = found
    return VenueScope(db, venue, role, current.user.id)
