"""Match memory (M3.3): what an invoice text meant the last time a person confirmed it.

Only suggestions come from here: nothing in this file prices anything. A remembered match
beats the word lists (docs/M3_PLAN.md section 2, point 9).
"""

import uuid
from datetime import UTC, datetime
from typing import NamedTuple

from app.invoice_kinds import match_kind
from app.models import MAX_LINE_TEXT_LENGTH, Ingredient, MatchMemory
from app.names import name_key
from app.tenancy import VenueScope

SOURCE_MEMORY = "memory"
SOURCE_WORDS = "words"
SOURCE_DEFAULT = "default"  # nothing matched: "other", as the owner's rule says


class Suggestion(NamedTuple):
    kind: str
    source: str  # memory, words or default
    ingredient: Ingredient | None  # only from memory, and never an archived one


def key_of(text: str) -> str | None:
    """The memory key of a text, or None if it cannot be remembered (blank or too long)."""
    key = name_key(text)
    return key if 1 <= len(key) <= MAX_LINE_TEXT_LENGTH else None


def suggest(scope: VenueScope, texts: list[str]) -> list[Suggestion]:
    """One suggestion per text, in the same order. Looks only inside this venue."""
    keys = [key_of(text) for text in texts]
    wanted = {key for key in keys if key is not None}
    remembered: dict[str, MatchMemory] = {}
    ingredients: dict[uuid.UUID, Ingredient] = {}
    if wanted:
        remembered = {
            row.text_key: row
            for row in scope.scalars(scope.select(MatchMemory, MatchMemory.text_key.in_(wanted)))
        }
        ids = {row.ingredient_id for row in remembered.values() if row.ingredient_id}
        if ids:
            ingredients = {
                row.id: row
                for row in scope.scalars(scope.select(Ingredient, Ingredient.id.in_(ids)))
            }
    answers = []
    for text, key in zip(texts, keys, strict=True):
        row = remembered.get(key) if key is not None else None
        if row is not None:
            ingredient = ingredients.get(row.ingredient_id) if row.ingredient_id else None
            if ingredient is not None and ingredient.archived_at is not None:
                ingredient = None  # an archived ingredient is not suggested
            answers.append(Suggestion(row.kind, SOURCE_MEMORY, ingredient))
            continue
        kind = match_kind(text)
        answers.append(
            Suggestion(kind, SOURCE_WORDS, None)
            if kind
            else Suggestion("other", SOURCE_DEFAULT, None)
        )
    return answers


def remember(scope: VenueScope, lines: list[tuple[str, str, uuid.UUID | None]]) -> None:
    """Remember (text, kind, ingredient id) for every line, in order, so a text that appears
    twice keeps its last meaning. Runs AFTER the invoice is saved, in its own transaction:
    memory is a convenience, so a failure here must never cost anyone their invoice."""
    latest: dict[str, tuple[str, uuid.UUID | None]] = {}
    for text, kind, ingredient_id in lines:
        key = key_of(text)
        if key is not None:
            latest[key] = (kind, ingredient_id if kind == "ingredient" else None)
    if not latest:
        return
    try:
        existing = {
            row.text_key: row
            for row in scope.scalars(scope.select(MatchMemory, MatchMemory.text_key.in_(latest)))
        }
        # An explicit time (not the database's now()), so rows made in one go still differ.
        now = datetime.now(UTC)
        for key, (kind, ingredient_id) in latest.items():
            row = existing.get(key)
            if row is None:
                scope.add(
                    MatchMemory(
                        text_key=key, kind=kind, ingredient_id=ingredient_id, updated_at=now
                    )
                )
            else:
                row.kind, row.ingredient_id, row.updated_at = kind, ingredient_id, now
        scope.commit()
    except Exception:  # noqa: BLE001 - convenience only; never log the texts
        scope.rollback()
