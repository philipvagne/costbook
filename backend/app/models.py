import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, validates

from app.db import Base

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
