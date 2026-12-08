"""Upload a document and get a draft (M3.5). Docs: docs/M3_PLAN.md sections 7 and 8.

The file is the request body itself, not a form: its type is decided by its first bytes, its
size is capped while it streams in, and it only ever lives in memory for this one request. It is
never written to disk or to the database, and neither it nor anything read from it is logged.
"""

import logging
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from app import match_memory
from app.api.errors import ErrorResponse, error
from app.api.invoices import IngredientRefOut
from app.api.venue_gate import venue_scope
from app.extraction import ExtractionResult, ExtractorError, InvoiceExtractor, validated
from app.models import ImportBatch, Ingredient
from app.names import MAX_NAME_LENGTH, clean_name, name_key
from app.tenancy import VenueScope
from app.units import InvalidAmount, check_packs, parse_pack_text, strip_pack_text

log = logging.getLogger("costbook.imports")

router = APIRouter(prefix="/venues/{venue_id}/imports", tags=["imports"])

MAX_PDF_BYTES = 10 * 1024 * 1024
MAX_IMAGE_BYTES = 5 * 1024 * 1024
DAILY_LIMIT = 20  # uploads per venue in any 24 hours (every attempt that reaches the extractor)
KEEP_UNCONFIRMED = timedelta(days=7)
CHUNK_LOOKAHEAD = 8  # bytes needed to recognise every accepted type

ERRORS = {
    401: {"model": ErrorResponse},
    404: {"model": ErrorResponse},
    413: {"model": ErrorResponse},
    415: {"model": ErrorResponse},
    429: {"model": ErrorResponse},
    502: {"model": ErrorResponse},
}

# What the first bytes say. The file's name and the browser's claim about its type are never used.
SIGNATURES = (
    (b"%PDF-", "application/pdf"),
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"\x89PNG\r\n\x1a\n", "image/png"),
)


def sniff(first_bytes: bytes) -> str | None:
    for signature, media_type in SIGNATURES:
        if first_bytes.startswith(signature):
            return media_type
    return None


def cap_for(media_type: str) -> int:
    return MAX_PDF_BYTES if media_type == "application/pdf" else MAX_IMAGE_BYTES


async def read_capped(chunks: AsyncIterator[bytes]) -> tuple[bytes, str]:
    """Read the body piece by piece. Refuses the moment the type is not accepted or the size
    passes its cap, WITHOUT reading the rest. Returns the bytes and the media type."""
    body = bytearray()
    media_type: str | None = None
    async for chunk in chunks:
        body += chunk
        if media_type is None and len(body) >= CHUNK_LOOKAHEAD:
            media_type = sniff(bytes(body[:CHUNK_LOOKAHEAD]))
            if media_type is None:
                raise error(415, "unsupported_file")
        if len(body) > (cap_for(media_type) if media_type else MAX_PDF_BYTES):
            raise error(413, "file_too_big")
    if media_type is None:
        media_type = sniff(bytes(body))  # a tiny file
    if media_type is None:
        raise error(415, "unsupported_file")
    return bytes(body), media_type


# --- The draft the review screen opens with ------------------------------------------------


class DraftLineOut(BaseModel):
    kind: str  # ingredient, pant, freight, discount or other
    kind_source: str  # memory, words or default
    text: str
    line_total: str | None
    packs: str | None  # quantity x items per quantity, only for an ingredient line
    pack_size: str | None
    pack_unit: str | None
    moms_rate: str | None
    ingredient: IngredientRefOut | None  # an existing ingredient this line was matched to
    match: Literal["memory", "name", "stripped_name", "none"]  # how, for an ingredient line
    suggested_name: str | None  # an unmatched ingredient line: a name for a NEW ingredient
    attaches_to_line: int | None  # a pant line right under its product: the product's number
    warnings: list[str]  # pack_text_differs, line_total_differs


class DraftOut(BaseModel):
    supplier_name: str | None
    invoice_number: str | None
    invoice_date: str | None
    total_ex_moms: str | None
    moms_total: str | None
    rounding: str | None
    total_to_pay: str | None
    lines: list[DraftLineOut]


class UploadOut(BaseModel):
    batch_id: uuid.UUID
    document_type: Literal["invoice", "credit_note", "other", "unreadable"]
    draft: DraftOut | None  # only for an invoice: nothing to confirm for the other types


def _decimal(text: str | None) -> Decimal | None:
    try:
        return Decimal(text) if text is not None else None
    except InvalidOperation:
        return None


def _whole(value: Decimal | None) -> int | None:
    return int(value) if value is not None and value == value.to_integral_value() else None


def _packs(quantity: str | None, per: int | None) -> str | None:
    """All packs on the line: quantity x items per outer package. Only when both are whole
    numbers and the result is a usable pack count; otherwise blank (the person fills it in)."""
    count = _whole(_decimal(quantity))
    if count is None or per is None:
        return None
    try:
        return str(check_packs(count * per))
    except InvalidAmount:
        return None


def _line_warnings(line, found) -> list[str]:
    warnings = []
    if found is not None:  # the second opinion: only when it is sure
        said_per = _whole(_decimal(line.items_per_quantity))
        said_size = _decimal(line.size)
        if (
            (said_per is not None and said_per != found.packs)
            or (said_size is not None and said_size != found.size)
            or (line.unit is not None and line.unit != found.unit)
        ):
            warnings.append("pack_text_differs")
    quantity, price, total = (
        _decimal(line.quantity),
        _decimal(line.unit_price),
        _decimal(line.line_total),
    )
    if (
        quantity is not None
        and price is not None
        and total is not None
        and quantity * price != total
    ):
        warnings.append("line_total_differs")
    return warnings


def build_draft(scope: VenueScope, result: ExtractionResult) -> DraftOut:
    """Turn what the extractor read into a draft the review screen can open. Nothing is saved.

    Kind and ingredient: match memory first (the full text), then the venue's ingredients by
    exact name (the full text, then the text without its pack text), and what is still
    unmatched gets a suggested name for a NEW ingredient. A pant line right under a product is
    attached to it. Blank stays blank; nothing is guessed.
    """
    texts = [line.text or "" for line in result.lines]
    suggestions = match_memory.suggest(scope, texts)
    live = {
        row.name_key: row
        for row in scope.scalars(scope.select(Ingredient, Ingredient.archived_at.is_(None)))
    }
    lines: list[DraftLineOut] = []
    for number, (line, text, suggestion) in enumerate(
        zip(result.lines, texts, suggestions, strict=True), start=1
    ):
        kind, kind_source = suggestion.kind, suggestion.source
        if kind_source == match_memory.SOURCE_DEFAULT:
            # Nothing in memory or the word lists. A line with a quantity is a product, and a
            # line with a minus amount is a discount (only a discount may be negative).
            if line.quantity is not None:
                kind = "ingredient"
            elif line.line_total is not None and line.line_total.startswith("-"):
                kind = "discount"
        ingredient, match, suggested = None, "none", None
        packs = size = unit = None
        found = parse_pack_text(text)
        if kind == "ingredient":
            ingredient, match = suggestion.ingredient, "memory"
            stripped = strip_pack_text(text)
            if ingredient is None:
                for how, candidate in (("name", text), ("stripped_name", stripped)):
                    ingredient = live.get(name_key(candidate)) if candidate else None
                    if ingredient is not None:
                        match = how
                        break
                else:
                    match = "none"
            if ingredient is None:
                name = clean_name(stripped)
                suggested = name if 0 < len(name) <= MAX_NAME_LENGTH else None
            per = _whole(_decimal(line.items_per_quantity)) or (found.packs if found else None)
            size = line.size or (format(found.size, "f") if found else None)
            unit = line.unit or (found.unit if found else None)
            packs = _packs(line.quantity, per)
        warnings = _line_warnings(line, found) if kind == "ingredient" else []
        previous = lines[-1] if lines else None
        attaches = (
            number - 1 if kind == "pant" and previous and previous.kind == "ingredient" else None
        )
        lines.append(
            DraftLineOut(
                kind=kind,
                kind_source=kind_source,
                text=text,
                line_total=line.line_total,
                packs=packs,
                pack_size=size,
                pack_unit=unit,
                moms_rate=line.moms_rate,
                ingredient=(
                    IngredientRefOut(id=ingredient.id, name=ingredient.name, archived=False)
                    if ingredient
                    else None
                ),
                match=match,  # type: ignore[arg-type]
                suggested_name=suggested,
                attaches_to_line=attaches,
                warnings=warnings,
            )
        )
    return DraftOut(
        supplier_name=result.supplier_name,
        invoice_number=result.invoice_number,
        invoice_date=result.invoice_date,
        total_ex_moms=result.total_ex_moms,
        moms_total=result.moms_total,
        rounding=result.rounding,
        total_to_pay=result.total_to_pay,
        lines=lines,
    )


# --- The upload ----------------------------------------------------------------------------


def get_extractor(request: Request) -> InvoiceExtractor:
    """The extractor chosen at start-up (tests replace this)."""
    return request.app.state.extractor


def start_batch(scope: VenueScope, extractor: InvoiceExtractor) -> ImportBatch:
    """Clean up old unconfirmed batches, check the daily limit and record this attempt, all
    BEFORE the extractor is called, so a failing or slow extractor still counts. The venue is
    locked while counting, so two uploads at once cannot both take the last place."""
    scope.lock_venue()
    now = datetime.now(UTC)
    for old in scope.list_rows(
        ImportBatch,
        ImportBatch.confirmed_at.is_(None),
        ImportBatch.created_at < now - KEEP_UNCONFIRMED,
    ):
        scope.delete(old)
    scope.flush()
    recent = scope.scalars(
        scope.select(ImportBatch, ImportBatch.created_at >= now - timedelta(hours=24))
    )
    if len(recent) >= DAILY_LIMIT:
        scope.rollback()
        raise error(429, "daily_limit")
    batch = ImportBatch(kind="invoice", extractor=extractor.name, created_by=scope.user_id)
    scope.add(batch)
    scope.commit()  # releases the lock; the attempt now counts
    return batch


def read_document(
    scope: VenueScope, extractor: InvoiceExtractor, file: bytes, media_type: str
) -> UploadOut:
    batch = start_batch(scope, extractor)
    batch_id = batch.id
    try:
        result = validated(extractor.extract(file, media_type))
    except ExtractorError:
        log.warning("extractor failed for batch %s", batch_id)  # never the file or its text
        raise error(502, "extractor_failed") from None
    except Exception:  # noqa: BLE001 - a provider can fail in many ways; none may leak content
        log.warning("extractor crashed for batch %s", batch_id)
        raise error(502, "extractor_failed") from None
    draft = build_draft(scope, result) if result.document_type == "invoice" else None
    batch = scope.get(ImportBatch, batch_id)
    batch.proposed = (
        draft.model_dump(mode="json") if draft else {"document_type": result.document_type}
    )
    batch.tokens_in, batch.tokens_out = result.usage.tokens_in, result.usage.tokens_out
    scope.commit()
    log.info("read batch %s: %s, %d lines", batch_id, result.document_type, len(result.lines))
    return UploadOut(batch_id=batch_id, document_type=result.document_type, draft=draft)


@router.post(
    "/invoices",
    response_model=UploadOut,
    responses=ERRORS,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                media_type: {"schema": {"type": "string", "format": "binary"}}
                for _, media_type in SIGNATURES
            },
        }
    },
)
async def upload_invoice(
    request: Request,
    scope: VenueScope = Depends(venue_scope),
    extractor: InvoiceExtractor = Depends(get_extractor),
) -> UploadOut:
    """Read an invoice (PDF, JPEG or PNG, sent as the request body) and answer with a draft for
    the review screen. Nothing is saved except a record of the attempt (no file, no image)."""
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > MAX_PDF_BYTES:
        raise error(413, "file_too_big")  # refused before reading a byte
    file, media_type = await read_capped(request.stream())
    return await run_in_threadpool(read_document, scope, extractor, file, media_type)
