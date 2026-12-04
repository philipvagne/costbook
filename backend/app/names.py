"""Ingredient names: one place that decides what "the same name" means."""

import unicodedata

MAX_NAME_LENGTH = 100


def clean_name(raw: str) -> str:
    """What is stored and shown: Unicode-normalised (NFC), with spaces trimmed and runs of
    white space inside reduced to one space. The capital letters stay as typed."""
    return " ".join(unicodedata.normalize("NFC", raw).split())


def name_key(raw: str) -> str:
    """What decides whether two names are the same: the cleaned name, case-folded by Python.
    "Å", "å" and a decomposed "A" + ring all give the same key. Done here, not in the
    database, so the result does not depend on the database's language settings (PostgreSQL
    19 here and 16 in CI could otherwise disagree about å, ä, ö)."""
    # Normalise again after folding: casefold() can leave text un-normalised (Python docs).
    return unicodedata.normalize("NFC", clean_name(raw).casefold())
