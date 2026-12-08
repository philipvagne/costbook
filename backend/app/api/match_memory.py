"""Suggestions and the match memory (M3.3). Docs: docs/M3_PLAN.md sections 2, 3 and 5."""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field, StringConstraints

from app import match_memory
from app.api.errors import ErrorResponse, error
from app.api.ingredients import Body
from app.api.invoices import IngredientRefOut
from app.api.venue_gate import venue_scope
from app.models import Ingredient, MatchMemory
from app.tenancy import VenueScope

router = APIRouter(prefix="/venues/{venue_id}", tags=["match memory"])

MAX_TEXTS = 200  # as many as an invoice may have lines
MAX_TEXT_CHARS = 1000  # longer text is nonsense for an invoice line
LIST_LIMIT = 500

ERRORS = {401: {"model": ErrorResponse}, 404: {"model": ErrorResponse}}


class SuggestIn(Body):
    texts: list[Annotated[str, StringConstraints(max_length=MAX_TEXT_CHARS)]] = Field(
        max_length=MAX_TEXTS
    )


class SuggestionOut(BaseModel):
    kind: str  # ingredient, pant, freight, discount or other
    source: str  # memory (a person confirmed it before), words (the word lists) or default
    ingredient: IngredientRefOut | None  # only from memory; never an archived ingredient


class SuggestOut(BaseModel):
    suggestions: list[SuggestionOut]  # one per text, in the same order


class MatchOut(BaseModel):
    id: uuid.UUID
    text: str  # the invoice text as remembered (lower case: texts match whatever the case)
    kind: str
    ingredient: IngredientRefOut | None
    updated_at: datetime


def ref(ingredient: Ingredient | None) -> IngredientRefOut | None:
    if ingredient is None:
        return None
    return IngredientRefOut(
        id=ingredient.id, name=ingredient.name, archived=ingredient.archived_at is not None
    )


@router.post("/invoices/suggest", response_model=SuggestOut, responses=ERRORS)
def suggest_for_texts(body: SuggestIn, scope: VenueScope = Depends(venue_scope)) -> SuggestOut:
    """A kind (and for a remembered text the ingredient) for each line text. Saves nothing."""
    answers = match_memory.suggest(scope, body.texts)
    return SuggestOut(
        suggestions=[
            SuggestionOut(kind=a.kind, source=a.source, ingredient=ref(a.ingredient))
            for a in answers
        ]
    )


@router.get("/match-memory", response_model=list[MatchOut], responses=ERRORS)
def list_matches(scope: VenueScope = Depends(venue_scope)) -> list[MatchOut]:
    """What this venue's invoices taught the app, newest first."""
    rows = scope.scalars(
        scope.select(MatchMemory)
        .order_by(MatchMemory.updated_at.desc(), MatchMemory.id)
        .limit(LIST_LIMIT)
    )
    ids = {row.ingredient_id for row in rows if row.ingredient_id}
    ingredients = (
        {i.id: i for i in scope.scalars(scope.select(Ingredient, Ingredient.id.in_(ids)))}
        if ids
        else {}
    )
    return [
        MatchOut(
            id=row.id,
            text=row.text_key,
            kind=row.kind,
            ingredient=ref(ingredients.get(row.ingredient_id)) if row.ingredient_id else None,
            updated_at=row.updated_at,
        )
        for row in rows
    ]


@router.delete("/match-memory/{memory_id}", status_code=204, responses=ERRORS)
def forget_match(memory_id: uuid.UUID, scope: VenueScope = Depends(venue_scope)) -> Response:
    """Forget one remembered match. It really is deleted: nothing was ever priced from it."""
    row = scope.get(MatchMemory, memory_id)
    if row is None:
        raise error(404, "not_found")
    scope.delete(row)
    scope.commit()
    return Response(status_code=204)
