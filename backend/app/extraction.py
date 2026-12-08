"""Reading a document with an extractor (docs/M3_PLAN.md section 7).

The extractor is behind a small interface, so tests (and development) use a fake and the real AI
arrives in M3.6 without changing anything else. What an extractor returns is only ever a
SUGGESTION: it goes through the validation below, is shown on the review screen, and changes
nothing until a person confirms.

Safety: the document is untrusted. This file never acts on its text. Texts are cleaned of
control characters and cut to a length, amounts must be plain numbers, and anything that does
not pass becomes blank (None) instead of being guessed.
"""

import re
from datetime import date
from typing import Annotated, Literal, Protocol

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, ValidationError

from app.config import Settings
from app.models import MAX_INVOICE_NUMBER_LENGTH, MAX_LINE_TEXT_LENGTH, MAX_SUPPLIER_LENGTH
from app.units import UNITS, InvalidAmount, parse_amount

MAX_LINES = 200
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f  ]")


def _clean_text(limit: int):
    def clean(value: object) -> str | None:
        if not isinstance(value, str):
            return None
        text = " ".join(_CONTROL.sub(" ", value).split())
        return text[:limit] or None

    return clean


def _amount(signed: bool):
    """A plain number as text ("1056", "1056.00", "1056,00", and with a minus when signed).
    Anything else (words, an exponent, thousands separators, too many decimals) is blank."""

    def clean(value: object) -> str | None:
        if isinstance(value, bool) or not isinstance(value, (str, int)):
            return None  # floats are refused too: they cannot hold money exactly
        text = str(value).strip()
        negative = signed and text.startswith("-")
        try:
            number = parse_amount(text[1:] if negative else text)
        except InvalidAmount:
            return None
        return ("-" if negative and number else "") + format(number, "f")

    return clean


def _date(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value.strip()).isoformat()
    except ValueError:
        return None


def _unit(value: object) -> str | None:
    unit = value.strip().lower() if isinstance(value, str) else None
    return unit if unit in UNITS else None


Text = Annotated[str | None, BeforeValidator(_clean_text(MAX_LINE_TEXT_LENGTH))]
Amount = Annotated[str | None, BeforeValidator(_amount(signed=False))]
SignedAmount = Annotated[str | None, BeforeValidator(_amount(signed=True))]


class ExtractedLine(BaseModel):
    """One line as PRINTED. Every value may be blank: "I could not read it" is an answer."""

    model_config = ConfigDict(extra="forbid")

    text: Text = None
    quantity: Amount = None  # outer packages (cases, crates, kilos): the quantity column
    items_per_quantity: Amount = None  # the N of "24x33cl", only if printed
    size: Amount = None  # the size of one pack, as printed
    unit: Annotated[str | None, BeforeValidator(_unit)] = None
    unit_price: Amount = None  # per outer package
    line_total: SignedAmount = None  # ex moms, as on the invoice; a discount is negative
    moms_rate: Amount = None


class Usage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tokens_in: int | None = Field(default=None, ge=0)
    tokens_out: int | None = Field(default=None, ge=0)


class ExtractionResult(BaseModel):
    """What an extractor says about one document."""

    model_config = ConfigDict(extra="forbid")

    document_type: Literal["invoice", "credit_note", "other", "unreadable"]
    supplier_name: Annotated[str | None, BeforeValidator(_clean_text(MAX_SUPPLIER_LENGTH))] = None
    invoice_number: Annotated[
        str | None, BeforeValidator(_clean_text(MAX_INVOICE_NUMBER_LENGTH))
    ] = None
    invoice_date: Annotated[str | None, BeforeValidator(_date)] = None
    total_ex_moms: Amount = None
    moms_total: Amount = None
    rounding: SignedAmount = None
    total_to_pay: Amount = None
    lines: list[ExtractedLine] = Field(default_factory=list, max_length=MAX_LINES)
    usage: Usage = Field(default_factory=Usage)


class ExtractorError(Exception):
    """The extractor could not do its work (the service is down, or its answer is unusable).
    The message never contains the document or anything read from it."""


class InvoiceExtractor(Protocol):
    name: str  # name and model, stored with every batch so results can be compared later

    def extract(self, file: bytes, media_type: str) -> ExtractionResult: ...


def validated(raw: object) -> ExtractionResult:
    """Run whatever an extractor produced (a result or a plain dict) through the schema. An
    answer that does not fit (an extra field, more than 200 lines, a wrong document type) is an
    ExtractorError, never a half-used draft."""
    try:
        data = raw.model_dump() if isinstance(raw, BaseModel) else raw
        return ExtractionResult.model_validate(data)
    except ValidationError:
        raise ExtractorError("the extractor's answer did not fit the schema") from None


def build_extractor(settings: Settings) -> InvoiceExtractor:
    """Pick the extractor from the settings. Called when the app starts."""
    if settings.extractor == "fake":
        if not settings.is_development:
            raise RuntimeError(
                "EXTRACTOR=fake returns made-up invoices and is only allowed when "
                "APP_ENV=development. Set APP_ENV=development in .env for local work."
            )
        from app.fake_extractor import FakeExtractor

        return FakeExtractor()
    if settings.extractor == "anthropic":
        raise RuntimeError("EXTRACTOR=anthropic is not built yet (it comes in M3.6).")
    raise RuntimeError(f"Unknown EXTRACTOR '{settings.extractor}'. Only 'fake' exists so far.")
