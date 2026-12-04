import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    Uuid,
    desc,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from app.db import Base
from app.names import MAX_NAME_LENGTH, clean_name, name_key
from app.tenancy import VenueOwned

# Every id is a UUID: random, so ids can't be guessed or counted. The database also fills one
# in (gen_random_uuid) if a row is ever inserted without an id.
UUID_DEFAULT = text("gen_random_uuid()")


def uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(Uuid, primary_key=True, default=uuid.uuid4, server_default=UUID_DEFAULT)


def created_at_column() -> Mapped[datetime]:
    """A timestamp with time zone (stored as UTC), set by the database when the row is made."""
    return mapped_column(DateTime(timezone=True), server_default=func.now())


class AppInfo(Base):
    """A tiny key/value table. It only exists so M0 can prove migrations work."""

    __tablename__ = "app_info"

    key: Mapped[str] = mapped_column(primary_key=True)
    value: Mapped[str]


class User(Base):
    """One person. The email is always verified: a user only exists after proving it."""

    __tablename__ = "users"
    __table_args__ = (
        # The database itself refuses mixed-case emails, so "Anna@x.se" and "anna@x.se" can
        # never become two accounts.
        CheckConstraint("email = lower(email)", name="email_lowercase"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    email: Mapped[str] = mapped_column(String, unique=True)
    name: Mapped[str | None]
    created_at: Mapped[datetime] = created_at_column()


class LoginIdentity(Base):
    """Remembers "this Google account is this user". Email-link login needs no row here."""

    __tablename__ = "login_identities"
    __table_args__ = (UniqueConstraint("provider", "subject"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    provider: Mapped[str]  # for now only "google"
    subject: Mapped[str]  # the provider's own stable id for the person (Google's "sub")
    created_at: Mapped[datetime] = created_at_column()


class LoginToken(Base):
    """A one-time email login link. Only a hash of the token is stored, never the token."""

    __tablename__ = "login_tokens"
    __table_args__ = (
        # Used to count recent requests per email (rate limiting).
        Index("ix_login_tokens_email_created_at", "email", "created_at"),
        # Same rule as users.email: otherwise "Anna@x.se" and "anna@x.se" would be counted as
        # two different people by the rate limit.
        CheckConstraint("email = lower(email)", name="email_lowercase"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    email: Mapped[str]
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)  # SHA-256, as hex
    created_at: Mapped[datetime] = created_at_column()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class UserSession(Base):
    """A signed-in browser. The cookie holds a random token; only its hash is stored here."""

    __tablename__ = "sessions"

    id: Mapped[uuid.UUID] = uuid_pk()
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)  # SHA-256, as hex
    csrf_token: Mapped[str]
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    created_at: Mapped[datetime] = created_at_column()
    # Indexed so that deleting expired sessions does not have to read the whole table.
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class Venue(Base):
    """A bar, café or bakery: the "tenant" that all business data will belong to."""

    __tablename__ = "venues"
    __table_args__ = (CheckConstraint("length(btrim(name)) > 0", name="name_not_blank"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    name: Mapped[str]
    created_at: Mapped[datetime] = created_at_column()


# The roles the app accepts. Only "owner" for now. The database column is plain text, so
# adding a role later means adding it here, with no migration.
ROLE_OWNER = "owner"
ALLOWED_ROLES = (ROLE_OWNER,)


class Membership(Base):
    """Who may use which venue, and in what role. A user can have several, and so can a venue."""

    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("user_id", "venue_id"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    venue_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("venues.id", ondelete="CASCADE"), index=True
    )
    # Plain text on purpose, so new roles need no migration. Only "owner" is used in M1.
    role: Mapped[str]
    created_at: Mapped[datetime] = created_at_column()

    @validates("role")
    def _check_role(self, key: str, role: str) -> str:
        """Runs whenever a role is set on a Membership, wherever in the app that happens."""
        if role not in ALLOWED_ROLES:
            raise ValueError(f"Unknown role {role!r}. Allowed: {', '.join(ALLOWED_ROLES)}")
        return role


# --- M2: ingredients and their price history ---------------------------------------------------
# Rules and reasons: docs/M2_PLAN.md section 4 and decision 0012 (composite foreign keys).

UNIT_FAMILIES = ("volume", "weight", "count")
UNITS = ("ml", "cl", "dl", "l", "g", "kg", "piece")  # same list as app/units.py (tested)
PRICE_SOURCE_MANUAL = "manual"


class Ingredient(VenueOwned, Base):
    """Something a venue buys. It has ONE unit family, fixed when it is made. Never deleted,
    only archived, because products and invoices will refer to it later."""

    __tablename__ = "ingredients"
    __table_args__ = (
        # Needed so that other venue tables can point at (venue_id, id): the composite key.
        UniqueConstraint("venue_id", "id", name="uq_ingredients_venue_id_id"),
        CheckConstraint("unit_family IN ('volume', 'weight', 'count')", name="unit_family_valid"),
        CheckConstraint(
            f"length(name) BETWEEN 1 AND {MAX_NAME_LENGTH} AND name = btrim(name)",
            name="name_valid",
        ),
        CheckConstraint("length(name_key) > 0", name="name_key_not_blank"),
        # One live ingredient per name in a venue (archived ones may share a name).
        Index(
            "uq_ingredients_venue_id_name_key",
            "venue_id",
            "name_key",
            unique=True,
            postgresql_where=text("archived_at IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    name: Mapped[str]
    name_key: Mapped[str]  # set automatically from name, see _set_name
    unit_family: Mapped[str]
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_column()

    prices: Mapped[list["IngredientPrice"]] = relationship(back_populates="ingredient")

    @validates("name")
    def _set_name(self, key: str, value: str) -> str:
        """The stored name is the cleaned one, and the matching key always follows it."""
        cleaned = clean_name(value)
        self.name_key = name_key(cleaned)
        return cleaned


class IngredientPrice(VenueOwned, Base):
    """One price an ingredient had: what was typed (price, packs, pack size, unit) and what
    the API worked out from it (cost per base unit). A mistaken price is soft-deleted
    (deleted_at), never removed, so the history is never silently lost."""

    __tablename__ = "ingredient_prices"
    __table_args__ = (
        # The composite foreign key: a price can only point at an ingredient of its OWN venue.
        # No ON DELETE rule: price history must not disappear when something else is deleted.
        ForeignKeyConstraint(
            ["venue_id", "ingredient_id"],
            ["ingredients.venue_id", "ingredients.id"],
            name="fk_ingredient_prices_venue_id_ingredients",
        ),
        CheckConstraint("price > 0", name="price_positive"),
        CheckConstraint("packs > 0", name="packs_positive"),
        CheckConstraint("pack_size > 0", name="pack_size_positive"),
        CheckConstraint("cost_per_base_unit > 0", name="cost_positive"),
        CheckConstraint(
            "pack_unit IN ('ml', 'cl', 'dl', 'l', 'g', 'kg', 'piece')", name="pack_unit_valid"
        ),
        CheckConstraint("source IN ('manual')", name="source_valid"),
        # "Current price" lookup: the live prices of one ingredient, newest first.
        Index(
            "ix_ingredient_prices_current",
            "venue_id",
            "ingredient_id",
            desc("effective_on"),
            desc("created_at"),
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    ingredient_id: Mapped[uuid.UUID]  # NOT NULL: a NULL would switch the composite key off
    price: Mapped[Decimal] = mapped_column(Numeric(14, 4))  # what was paid, ex moms
    packs: Mapped[int]
    pack_size: Mapped[Decimal] = mapped_column(Numeric(14, 4))
    pack_unit: Mapped[str]
    cost_per_base_unit: Mapped[Decimal] = mapped_column(Numeric(20, 10))  # per ml, g or piece
    effective_on: Mapped[date] = mapped_column(Date)
    source: Mapped[str] = mapped_column(default=PRICE_SOURCE_MANUAL)
    # If the person is ever deleted, the price stays (created_by becomes empty).
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = created_at_column()
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    ingredient: Mapped[Ingredient] = relationship(back_populates="prices")
