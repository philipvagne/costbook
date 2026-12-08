# 0013: Archiving an ingredient needs no confirmation (for now)

## Context
In M2.5 a person can archive an ingredient on its detail page. Archiving hides it from the list but loses nothing, and "Återställ" brings it back at once.

## Choice
Archive happens on one click, with no "are you sure?" question. Deleting a price is different: it is not undoable, so it has a two-step question.

## Why
Because it can be undone in one click, a question would only slow people down.

## Later
In M4, products will use ingredients. Archiving an ingredient that a product uses must then warn first, saying which products use it (noted in `docs/PROJECT_PLAN.md`, M4). This decision applies only while no product uses ingredients.
