"""A pretend venue table, used only by the tests.

No real business table exists yet (ingredients come in M2), so the tenant-scoping helper is
tested against this one. It lives in its own metadata, so it never shows up in the app's
migrations. Its table is created inside each test's transaction and disappears with the
rollback.
"""

import uuid

from sqlalchemy import Column, MetaData, Table, Uuid
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.tenancy import VenueOwned

probe_metadata = MetaData()

# A stand-in for the real `venues` table, only so that the foreign key in VenueOwned can be
# resolved. It is never created: the real one already exists in the test database.
Table("venues", probe_metadata, Column("id", Uuid, primary_key=True))


class ProbeBase(DeclarativeBase):
    metadata = probe_metadata


class Note(VenueOwned, ProbeBase):
    __tablename__ = "scope_probe_notes"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    text: Mapped[str]
