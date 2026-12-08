"""One venue must never see another venue's data. This file is where that is enforced.

Two pieces work together:
- `VenueOwned`: a marker that every business table (ingredients, products, ...) inherits.
  It gives the table a `venue_id` column.
- `VenueScope`: the only way venue routes read and write those tables. Every query it makes
  is limited to one venue, so a route cannot forget the "WHERE venue_id = ..." part.

Who may enter a venue at all is decided before this, by the gate in app/api/venue_gate.py.
"""

import uuid
from typing import TYPE_CHECKING, Any

from sqlalchemy import ForeignKey, Select, event, select
from sqlalchemy.orm import Mapped, Mapper, Session, attributes, mapped_column

if TYPE_CHECKING:  # only for the type hints; importing models here would be circular
    from app.models import Venue


class VenueOwned:
    """Put this in front of the base class of every table that belongs to one venue:

        class Ingredient(VenueOwned, Base): ...

    Never use it for `venues` itself or for tables that decide who has access (memberships).
    """

    # active_history=True: when venue_id is set, SQLAlchemy first loads the old value, even if
    # the row was expired (for example right after a commit). Without it the check that
    # venue_id never changes (below) could not see the old value and would let a move through.
    venue_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("venues.id", ondelete="CASCADE"), index=True, active_history=True
    )


class VenueScope:
    """Reads and writes limited to one venue. Routes get this instead of the raw database
    session, so there is no way to fetch another venue's row by id by accident."""

    def __init__(
        self, db: Session, venue: "Venue", role: str, user_id: uuid.UUID | None = None
    ) -> None:
        self._db = db
        self.venue = venue  # the venue itself
        self.role = role  # the signed-in user's role in it
        self.user_id = user_id  # who is signed in (for "created by"), set by the gate

    @property
    def venue_id(self) -> uuid.UUID:
        return self.venue.id

    def get(self, model: type[VenueOwned], id: uuid.UUID) -> Any | None:
        """The row with this id, but only if it belongs to this venue. Otherwise None, which
        routes turn into a 404, exactly as for an id that does not exist."""
        _require_venue_owned(model)
        return self._db.scalars(
            select(model).where(model.id == id, model.venue_id == self.venue_id)  # type: ignore[attr-defined]
        ).first()

    def list_rows(
        self, model: type[VenueOwned], *conditions: Any, order_by: Any = None
    ) -> list[Any]:
        """All rows of this venue, optionally narrowed with extra conditions."""
        _require_venue_owned(model)
        statement = select(model).where(model.venue_id == self.venue_id, *conditions)
        if order_by is not None:
            statement = statement.order_by(order_by)
        return list(self._db.scalars(statement))

    def select(self, model: type[VenueOwned], *conditions: Any) -> Select:
        """A query on one table, already limited to this venue, for lists that need more than
        list_rows (joins, ordering by several columns, DISTINCT ON). Run it with scalars()."""
        _require_venue_owned(model)
        return select(model).where(model.venue_id == self.venue_id, *conditions)

    def scalars(self, statement: Select) -> list[Any]:
        """Run a query made by select()."""
        return list(self._db.scalars(statement))

    def add(self, row: VenueOwned) -> None:
        """Save a new row into this venue. The venue is set here, not by the caller."""
        _require_venue_owned(type(row))
        if row.venue_id is not None and row.venue_id != self.venue_id:
            raise ValueError("This row belongs to another venue")
        row.venue_id = self.venue_id
        self._db.add(row)

    def delete(self, row: VenueOwned) -> None:
        """Delete a row of this venue. A row of another venue is refused, like in add()."""
        _require_venue_owned(type(row))
        if row.venue_id != self.venue_id:
            raise ValueError("This row belongs to another venue")
        self._db.delete(row)

    def flush(self) -> None:
        """Send pending changes to the database now, so its rules (unique names) are checked."""
        self._db.flush()

    def savepoint(self) -> Any:
        """A step inside the transaction that can fail and be undone ON ITS OWN, so the rest of
        the transaction stays usable: `with scope.savepoint(): ...`."""
        return self._db.begin_nested()

    def lock_venue(self) -> None:
        """Wait for any other request that has locked THIS venue, then hold the lock until the
        next commit or rollback. Used to count something against a limit without two requests
        both slipping under it."""
        self._db.execute(
            select(type(self.venue).id)
            .where(type(self.venue).id == self.venue_id)
            .with_for_update()
        )

    def rollback(self) -> None:
        self._db.rollback()

    def commit(self) -> None:
        self._db.commit()


class VenueChangeError(ValueError):
    """Someone tried to move a saved row to another venue."""


@event.listens_for(Mapper, "before_update")
def _venue_id_never_changes(mapper: Mapper, connection: Any, row: Any) -> None:
    """Runs just before any saved row is updated. A row never moves between venues: that is
    how a bug (or an attack) would otherwise hand one venue's data to another.

    Limit: this sees changes made through the objects. A hand-written bulk UPDATE statement
    bypasses it, so such statements must never touch venue_id (reviewers: look for it).
    """
    if not isinstance(row, VenueOwned):
        return
    history = attributes.get_history(row, "venue_id")
    if history.deleted and history.added and history.deleted[0] != history.added[0]:
        raise VenueChangeError("A row cannot be moved to another venue")


def _require_venue_owned(model: type) -> None:
    """Refuse tables that are not venue data (users, venues, ...): the scope has nothing
    sensible to say about them, and silently returning rows would hide a mistake."""
    if not (isinstance(model, type) and issubclass(model, VenueOwned)):
        raise TypeError(f"{model!r} is not a venue table (it does not inherit VenueOwned)")
