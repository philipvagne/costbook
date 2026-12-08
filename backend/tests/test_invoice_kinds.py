"""suggest_kind: whole words, any case, the owner's lists (section 12a, Q13)."""

import pytest

from app.invoice_kinds import match_kind, suggest_kind, words_of


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("Pant", "pant"),
        ("+ Pant 24x33cl", "pant"),
        ("Returpant", "pant"),
        ("RETURPANT 1,60", "pant"),
        ("Burkpant, återlämnad", "pant"),
        ("Flaskpant 0,50", "pant"),
        ("Frakt", "freight"),
        ("Fraktavgift Stockholm", "freight"),
        ("Bränsletillägg", "freight"),
        ("Aviavgift", "freight"),
        ("Småorder", "other"),
        ("Pallavgift", "other"),
        ("Miljöavgift förpackning", "other"),
        ("Öresavrundning", "other"),
        ("Avrundning", "other"),
        ("ÖRESUTJÄMNING", "other"),
        ("Okänd rad", "other"),  # nothing matches: the owner's rule says other
        ("", "other"),
    ],
)
def test_the_kind_follows_the_owners_word_lists(text, kind):
    assert suggest_kind(text) == kind


@pytest.mark.parametrize(
    "text",
    [
        "Ljus Lager 5,0% 24x33cl BRK",
        "Vodka 70cl",
        "Pantera chips",  # contains "pant" but not as a whole word
        "Transportband",  # contains no listed word
        "Miljöavgift",  # only the whole phrase "miljöavgift förpackning" counts
        "Expedition",
    ],
)
def test_text_that_only_contains_part_of_a_word_matches_nothing(text):
    assert match_kind(text) is None


def test_a_word_inside_a_longer_text_counts_when_it_stands_alone():
    assert match_kind("Pant till vara 104822") == "pant"
    assert match_kind("Fri frakt") == "freight"


def test_pant_wins_when_a_text_has_words_from_two_lists():
    assert suggest_kind("Frakt och pant") == "pant"


def test_words_ignore_case_punctuation_and_unicode_form():
    assert words_of("+ PANT, 24x33cl!") == ("pant", "24x33cl")
    assert match_kind("Réturpant") is None  # a different word, not a typo guess
    assert match_kind("öresavrundning") == "other"  # decomposed ö is the same as ö


@pytest.mark.parametrize(
    "text",
    [
        "Ljus Lager 24x33cl inkl. pant",
        "Ljus Lager 24x33cl INKL PANT",
        "Läsk inklusive pant",
        "Öl exkl. pant",
        "Öl exklusive pant",
        "Öl utan pant",
        "Varutransport inkl. frakt",
        "Vara utan fraktavgift",
        "Burk inkl. emballage",
    ],
)
def test_a_word_right_after_inkl_exkl_or_utan_does_not_count(text):
    assert match_kind(text) is None
    assert suggest_kind(text) == "other"  # the pure function's own default; the form ignores it


def test_only_the_word_right_after_counts_as_negated():
    assert match_kind("Pant inkl. frakt") == "pant"  # the pant word is not negated
    assert match_kind("Öl inkl. pant och frakt") == "freight"  # "frakt" is not right after inkl
    assert match_kind("Öl inkl. pant, pant 1,60") == "pant"  # a second, standing pant word
    assert match_kind("Inkl. pant") is None
