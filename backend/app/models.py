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
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    Uuid,
    desc,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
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
    # M3.4b: at Save, an invoice line whose product matches nothing makes its ingredient by itself.
    auto_add_ingredients: Mapped[bool] = mapped_column(default=False, server_default=text("false"))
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

PRICE_SOURCE_MANUAL = "manual"
PRICE_SOURCE_INVOICE = "invoice"  # M3: the price came from a confirmed invoice line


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
        CheckConstraint("source IN ('manual', 'invoice')", name="source_valid"),
        # M3.4b: an ingredient points at its invoice exactly when it was made from one.
        # created_via_invoice_id may be empty (a typed ingredient has no invoice), so it is on
        # the allow-list in tests/test_venue_reference_guard.py; this CHECK ties it to `source`.
        CheckConstraint(
            "(source = 'invoice') = (created_via_invoice_id IS NOT NULL)",
            name="invoice_iff_source",
        ),
        ForeignKeyConstraint(
            ["venue_id", "created_via_invoice_id"],
            ["invoices.venue_id", "invoices.id"],
            name="fk_ingredients_venue_id_invoices",
        ),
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
    # "manual" (typed on the ingredient page, or the quick-add button) or "invoice" (made at Save
    # by the automatic-add setting). Then created_via_invoice_id says which invoice.
    source: Mapped[str] = mapped_column(default="manual", server_default="manual")
    created_via_invoice_id: Mapped[uuid.UUID | None]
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
        CheckConstraint("source IN ('manual', 'invoice')", name="source_valid"),
        # M3: a price belongs to an invoice line exactly when its source is "invoice".
        # invoice_line_id is allowed to be empty (a manual price has no invoice), so it is on
        # the allow-list in tests/test_venue_reference_guard.py; this CHECK is what ties it to
        # the source.
        CheckConstraint(
            "(source = 'invoice') = (invoice_line_id IS NOT NULL)", name="invoice_line_iff_invoice"
        ),
        ForeignKeyConstraint(
            ["venue_id", "invoice_line_id"],
            ["invoice_lines.venue_id", "invoice_lines.id"],
            name="fk_ingredient_prices_venue_id_invoice_lines",
        ),
        # One price per invoice line (a NULL never counts as a duplicate).
        UniqueConstraint("invoice_line_id", name="uq_ingredient_prices_invoice_line_id"),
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
    invoice_line_id: Mapped[uuid.UUID | None]  # set only when source is "invoice"
    # If the person is ever deleted, the price stays (created_by becomes empty).
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = created_at_column()
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    ingredient: Mapped[Ingredient] = relationship(back_populates="prices")


# --- M3: invoices -----------------------------------------------------------------------------
# Rules and reasons: docs/M3_PLAN.md section 3. Only CONFIRMED invoices are stored (no drafts).

MAX_SUPPLIER_LENGTH = 100
MAX_INVOICE_NUMBER_LENGTH = 50
MAX_LINE_TEXT_LENGTH = 200
INVOICE_LINE_KINDS = ("ingredient", "pant", "freight", "discount", "other")
EARLIEST_INVOICE_DATE = "2000-01-01"  # the same floor as price dates (decision 0014)


class Invoice(VenueOwned, Base):
    """One confirmed supplier invoice. The header totals are kept as given, so a total that did
    not add up when it was confirmed stays visible later. Soft-deleted (deleted_at), together
    with the prices it made, when it was a mistake."""

    __tablename__ = "invoices"
    __table_args__ = (
        UniqueConstraint("venue_id", "id", name="uq_invoices_venue_id_id"),
        CheckConstraint(
            f"length(supplier_name) BETWEEN 1 AND {MAX_SUPPLIER_LENGTH}"
            " AND supplier_name = btrim(supplier_name)",
            name="supplier_valid",
        ),
        CheckConstraint("length(supplier_key) > 0", name="supplier_key_not_blank"),
        # The number and its matching key exist together, or neither does.
        CheckConstraint(
            "(invoice_number IS NULL) = (invoice_number_key IS NULL)",
            name="number_and_key_together",
        ),
        CheckConstraint(
            f"invoice_number IS NULL OR (length(invoice_number) BETWEEN 1 AND "
            f"{MAX_INVOICE_NUMBER_LENGTH} AND invoice_number = btrim(invoice_number)"
            " AND length(invoice_number_key) > 0)",
            name="number_valid",
        ),
        CheckConstraint(f"invoice_date >= DATE '{EARLIEST_INVOICE_DATE}'", name="date_not_ancient"),
        CheckConstraint("total_ex_moms >= 0", name="total_not_negative"),
        CheckConstraint("moms_total IS NULL OR moms_total >= 0", name="moms_not_negative"),
        CheckConstraint("total_to_pay IS NULL OR total_to_pay >= 0", name="to_pay_not_negative"),
        # Öresavrundning rounds to whole kronor: never a krona or more.
        CheckConstraint("rounding IS NULL OR abs(rounding) < 1", name="rounding_small"),
        # The same invoice twice: same supplier text and same number, among live invoices.
        Index(
            "uq_invoices_venue_id_supplier_key_number_key",
            "venue_id",
            "supplier_key",
            "invoice_number_key",
            unique=True,
            postgresql_where=text("invoice_number IS NOT NULL AND deleted_at IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    supplier_name: Mapped[str]
    supplier_key: Mapped[str]  # set automatically from supplier_name
    invoice_number: Mapped[str | None]
    invoice_number_key: Mapped[str | None]  # set automatically from invoice_number
    invoice_date: Mapped[date] = mapped_column(Date)
    total_ex_moms: Mapped[Decimal] = mapped_column(Numeric(14, 4))
    moms_total: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    rounding: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))  # signed
    total_to_pay: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = created_at_column()
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    lines: Mapped[list["InvoiceLine"]] = relationship(
        back_populates="invoice", order_by="InvoiceLine.position"
    )

    @validates("supplier_name")
    def _set_supplier(self, key: str, value: str) -> str:
        cleaned = clean_name(value)
        self.supplier_key = name_key(cleaned)
        return cleaned

    @validates("invoice_number")
    def _set_number(self, key: str, value: str | None) -> str | None:
        if value is None:
            self.invoice_number_key = None
            return None
        cleaned = clean_name(value)
        self.invoice_number_key = name_key(cleaned)
        return cleaned


class InvoiceLine(VenueOwned, Base):
    """One line of an invoice, in invoice order. Its kind decides what it may carry: only an
    "ingredient" line has an ingredient and amounts and can make a price. Pant and freight are
    kept and shown, but never become part of an ingredient cost."""

    __tablename__ = "invoice_lines"
    __table_args__ = (
        UniqueConstraint("venue_id", "id", name="uq_invoice_lines_venue_id_id"),
        UniqueConstraint("invoice_id", "position", name="uq_invoice_lines_invoice_id_position"),
        ForeignKeyConstraint(
            ["venue_id", "invoice_id"],
            ["invoices.venue_id", "invoices.id"],
            name="fk_invoice_lines_venue_id_invoices",
        ),
        ForeignKeyConstraint(
            ["venue_id", "ingredient_id"],
            ["ingredients.venue_id", "ingredients.id"],
            name="fk_invoice_lines_venue_id_ingredients",
        ),
        # A discount or pant line may be attached to the product line it belongs to.
        ForeignKeyConstraint(
            ["venue_id", "applies_to_line_id"],
            ["invoice_lines.venue_id", "invoice_lines.id"],
            name="fk_invoice_lines_venue_id_applies_to",
        ),
        CheckConstraint(
            "kind IN ('ingredient', 'pant', 'freight', 'discount', 'other')", name="kind_valid"
        ),
        CheckConstraint("position >= 1", name="position_positive"),
        CheckConstraint(
            f"length(text) BETWEEN 1 AND {MAX_LINE_TEXT_LENGTH} AND text = btrim(text)",
            name="text_valid",
        ),
        CheckConstraint("moms_rate IS NULL OR moms_rate BETWEEN 0 AND 100", name="moms_rate_valid"),
        # The three amounts come together or not at all.
        CheckConstraint(
            "(packs IS NULL) = (pack_size IS NULL) AND (packs IS NULL) = (pack_unit IS NULL)",
            name="amounts_together",
        ),
        CheckConstraint(
            "(packs IS NULL OR packs > 0) AND (pack_size IS NULL OR pack_size > 0)",
            name="amounts_positive",
        ),
        CheckConstraint(
            "pack_unit IS NULL OR pack_unit IN ('ml', 'cl', 'dl', 'l', 'g', 'kg', 'piece')",
            name="pack_unit_valid",
        ),
        # ingredient_id is allowed to be empty, so it is on the allow-list in
        # tests/test_venue_reference_guard.py; this CHECK ties it to the kind.
        CheckConstraint(
            "(kind = 'ingredient') = (ingredient_id IS NOT NULL)", name="ingredient_iff_kind"
        ),
        # An ingredient line has all its amounts (a price is worked out from them).
        CheckConstraint("kind <> 'ingredient' OR packs IS NOT NULL", name="ingredient_has_amounts"),
        # The sign of the total follows the kind. A discount takes off money and has no amounts.
        # Pant, freight and other may be negative (returned pant, a credit line) but not zero.
        CheckConstraint(
            "CASE kind WHEN 'ingredient' THEN line_total > 0"
            " WHEN 'discount' THEN line_total < 0 AND packs IS NULL"
            " ELSE line_total <> 0 END",
            name="total_sign_by_kind",
        ),
        # applies_to_line_id is allowed to be empty, so it is on the allow-list in
        # tests/test_venue_reference_guard.py; this CHECK ties it to the kind (and a line
        # cannot be attached to itself).
        CheckConstraint(
            "applies_to_line_id IS NULL"
            " OR (kind IN ('discount', 'pant') AND applies_to_line_id <> id)",
            name="applies_to_discount_or_pant",
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    invoice_id: Mapped[uuid.UUID]  # NOT NULL: a NULL would switch the composite key off
    position: Mapped[int]
    kind: Mapped[str]
    text: Mapped[str]  # as printed on the invoice
    packs: Mapped[int | None]
    pack_size: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    pack_unit: Mapped[str | None]
    line_total: Mapped[Decimal] = mapped_column(Numeric(14, 4))  # ex moms, signed
    moms_rate: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))  # as typed; check only
    ingredient_id: Mapped[uuid.UUID | None]  # set only when kind is "ingredient"
    applies_to_line_id: Mapped[uuid.UUID | None]  # only a discount or pant line

    invoice: Mapped[Invoice] = relationship(back_populates="lines")


class MatchMemory(VenueOwned, Base):
    """ "This invoice text means this" (M3.3): the kind, and for an ingredient line which
    ingredient, that a person confirmed the last time this text appeared. One row per text in a
    venue. Only a convenience for suggestions: nothing is ever priced from it, so a row is
    really deleted when the person forgets it."""

    __tablename__ = "match_memory"
    __table_args__ = (
        UniqueConstraint("venue_id", "text_key", name="uq_match_memory_venue_id_text_key"),
        ForeignKeyConstraint(
            ["venue_id", "ingredient_id"],
            ["ingredients.venue_id", "ingredients.id"],
            name="fk_match_memory_venue_id_ingredients",
        ),
        CheckConstraint(
            "kind IN ('ingredient', 'pant', 'freight', 'discount', 'other')", name="kind_valid"
        ),
        CheckConstraint(
            f"length(text_key) BETWEEN 1 AND {MAX_LINE_TEXT_LENGTH}", name="text_key_valid"
        ),
        # ingredient_id is allowed to be empty, so it is on the allow-list in
        # tests/test_venue_reference_guard.py; this CHECK ties it to the kind, both ways.
        CheckConstraint(
            "(kind = 'ingredient') = (ingredient_id IS NOT NULL)", name="ingredient_iff_kind"
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    text_key: Mapped[str]  # the invoice text, normalised like a name (name_key)
    kind: Mapped[str]
    ingredient_id: Mapped[uuid.UUID | None]  # set only when kind is "ingredient"
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ImportBatch(VenueOwned, Base):
    """One uploaded document that was read by an extractor (M3.5): what it proposed and, once a
    person confirmed an invoice from it, what was accepted. The accuracy record: comparing the
    two shows which fields people had to correct. It holds NO file and NO image, only the
    extracted text and numbers. A row is made BEFORE the extractor is called, so every attempt
    counts towards the daily cap, also one that failed (then proposed stays empty).
    Unconfirmed batches are deleted after 7 days (done by the next upload)."""

    __tablename__ = "import_batches"
    __table_args__ = (
        ForeignKeyConstraint(
            ["venue_id", "invoice_id"],
            ["invoices.venue_id", "invoices.id"],
            name="fk_import_batches_venue_id_invoices",
        ),
        CheckConstraint("kind IN ('invoice')", name="kind_valid"),
        CheckConstraint(
            "(accepted IS NULL) = (confirmed_at IS NULL)", name="accepted_iff_confirmed"
        ),
        # invoice_id may be empty, so it is on the allow-list in
        # tests/test_venue_reference_guard.py; this CHECK says when it may be set.
        CheckConstraint(
            "invoice_id IS NULL OR confirmed_at IS NOT NULL", name="invoice_only_when_confirmed"
        ),
        CheckConstraint(
            "(tokens_in IS NULL OR tokens_in >= 0) AND (tokens_out IS NULL OR tokens_out >= 0)",
            name="tokens_not_negative",
        ),
        Index("ix_import_batches_venue_id_created_at", "venue_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    kind: Mapped[str]  # "invoice" now, "recipe" in M5
    extractor: Mapped[str]  # name and model, so results can be compared later
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = created_at_column()
    proposed: Mapped[dict | None] = mapped_column(JSONB)
    accepted: Mapped[dict | None] = mapped_column(JSONB)
    invoice_id: Mapped[uuid.UUID | None]
    tokens_in: Mapped[int | None] = mapped_column(Integer)
    tokens_out: Mapped[int | None] = mapped_column(Integer)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
