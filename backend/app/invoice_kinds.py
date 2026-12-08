"""Guessing what kind of invoice line a text is (pant, freight, other). Only a SUGGESTION: the
person can change every kind. Pure code, no database. The word lists come from the owner
(docs/M3_PLAN.md section 12a, question 13) and are assumptions from research, not yet checked
against a real invoice."""

import re
import unicodedata

PANT_WORDS = "pant, pantavgift, returpant, burkpant, flaskpant, backpant, returback, fatpant"
FREIGHT_WORDS = (
    "frakt, fraktavgift, leveransavgift, utkörningsavgift, bränsletillägg, drivmedelstillägg,"
    " miljötillägg, klimatavgift, kylfrakt, aviavgift"
)
OTHER_WORDS = (
    "småorder, orderavgift, expeditionsavgift, emballage, pallavgift, fakturaavgift,"
    " administrationsavgift, miljöavgift förpackning, öresavrundning, avrundning, öresutjämning"
)


def _phrases(text: str) -> list[tuple[str, ...]]:
    return [tuple(phrase.split()) for phrase in text.split(", ")]


# Checked in this order, so "Pant" wins over a fee word in the same text.
WORD_LISTS = (
    ("pant", _phrases(PANT_WORDS)),
    ("freight", _phrases(FREIGHT_WORDS)),
    ("other", _phrases(OTHER_WORDS)),
)


def words_of(text: str) -> tuple[str, ...]:
    """The words of a text, lower case, without punctuation: "+ Pant 24x33cl" -> pant, 24x33cl."""
    folded = unicodedata.normalize("NFC", text).casefold()
    return tuple(re.findall(r"\w+", folded))


# A word list match right after one of these does not count: "24x33cl inkl. pant" is a product
# whose price includes pant, not a pant line. ("inkl." loses its dot in words_of.)
NEGATIONS = ("inkl", "inklusive", "exkl", "exklusive", "utan")


def _contains(words: tuple[str, ...], phrase: tuple[str, ...]) -> bool:
    size = len(phrase)
    for i in range(len(words) - size + 1):
        if words[i : i + size] == phrase and not (i > 0 and words[i - 1] in NEGATIONS):
            return True
    return False


def match_kind(text: str) -> str | None:
    """The kind whose word list matches WHOLE words of the text, or None if nothing matches."""
    words = words_of(text)
    for kind, phrases in WORD_LISTS:
        if any(_contains(words, phrase) for phrase in phrases):
            return kind
    return None


def suggest_kind(text: str) -> str:
    """A kind for this text: a word-list match, otherwise "other" (the owner's rule)."""
    return match_kind(text) or "other"
