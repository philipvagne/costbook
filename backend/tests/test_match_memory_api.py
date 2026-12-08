"""M3.3: suggestions, the match memory, and remembering on confirm."""

# ruff: noqa: F811  (the fixtures anna and bo are imported, then used as arguments)

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.main import app
from app.models import MatchMemory
from tests.helpers import csrf
from tests.ingredient_helpers import NOT_FOUND, anna, bo, code  # noqa: F401
from tests.invoice_helpers import (
    confirm,
    discount_line,
    freight_line,
    ingredient_line,
    invoice,
    invoices_url,
    memory_url,
    pant_line,
    row_counts,
    suggest,
)


@pytest.fixture
def cola(anna) -> str:
    return anna.make("Läsk", "volume")["id"]


def answers(response) -> list[tuple]:
    assert response.status_code == 200, response.text
    return [
        (s["kind"], s["source"], s["ingredient"] and s["ingredient"]["name"])
        for s in response.json()["suggestions"]
    ]


def memories(db) -> list[MatchMemory]:
    return list(db.scalars(select(MatchMemory).order_by(MatchMemory.text_key)))


# --- Suggesting from the word lists -----------------------------------------------------------


def test_the_word_lists_suggest_a_kind_and_unknown_text_is_other(anna):
    got = answers(suggest(anna, ["Returpant", "Fraktavgift", "Öresavrundning", "Okänd rad", ""]))
    assert got == [
        ("pant", "words", None),
        ("freight", "words", None),
        ("other", "words", None),
        ("other", "default", None),
        ("other", "default", None),
    ]


def test_an_empty_list_gives_an_empty_answer(anna):
    assert suggest(anna, []).json() == {"suggestions": []}


def test_suggest_saves_nothing(anna, db, cola):
    before = row_counts(db)
    suggest(anna, ["Pant", "Läsk 24x33cl"])
    assert row_counts(db) == before


# --- Remembering on confirm ---------------------------------------------------------------------


def lines_of_the_example(cola):
    return [ingredient_line(cola, text="Ljus Lager 24x33cl BRK"), pant_line(text="Pant 24x33cl")]


def test_confirming_remembers_every_line_and_the_next_suggestion_uses_it(anna, db, cola):
    assert confirm(anna, invoice(lines_of_the_example(cola))).status_code == 201
    assert [(m.text_key, m.kind) for m in memories(db)] == [
        ("ljus lager 24x33cl brk", "ingredient"),
        ("pant 24x33cl", "pant"),
    ]
    got = answers(suggest(anna, ["Ljus Lager 24x33cl BRK", "  PANT   24x33CL "]))
    assert got == [("ingredient", "memory", "Läsk"), ("pant", "memory", None)]  # case and spaces


def test_a_remembered_match_beats_the_word_list(anna, cola):
    """ "Frakt" is a freight word, but this person once confirmed it as an ingredient."""
    confirm(anna, invoice([ingredient_line(cola, text="Frakt")]))
    assert answers(suggest(anna, ["frakt"])) == [("ingredient", "memory", "Läsk")]


def test_a_pant_text_is_remembered_as_pant(anna):
    confirm(anna, invoice([pant_line(text="Pant 1,60")]))
    assert answers(suggest(anna, ["Pant 1,60"])) == [("pant", "memory", None)]


def test_the_latest_confirmation_wins_and_there_is_one_row_per_text(anna, db, cola):
    other = anna.make("Juice", "volume")["id"]
    confirm(anna, invoice([ingredient_line(cola, text="Dryck")], invoice_number="1"))
    confirm(anna, invoice([ingredient_line(other, text="DRYCK")], invoice_number="2"))
    assert len(memories(db)) == 1
    assert answers(suggest(anna, ["dryck"])) == [("ingredient", "memory", "Juice")]


def test_the_same_text_twice_in_one_invoice_keeps_the_last_meaning(anna, db, cola):
    other = anna.make("Juice", "volume")["id"]
    lines = [ingredient_line(cola, text="Dryck"), ingredient_line(other, text="Dryck")]
    assert confirm(anna, invoice(lines)).status_code == 201
    assert answers(suggest(anna, ["dryck"])) == [("ingredient", "memory", "Juice")]


def test_an_archived_ingredient_is_not_suggested_but_the_kind_still_is(anna, cola):
    confirm(anna, invoice([ingredient_line(cola, text="Läsk 33cl")]))
    anna.patch(f"/{cola}", {"archived": True})
    assert answers(suggest(anna, ["Läsk 33cl"])) == [("ingredient", "memory", None)]


def test_discount_and_freight_lines_are_remembered_with_their_kind(anna, cola, db):
    confirm(anna, invoice([ingredient_line(cola), discount_line(1), freight_line()]))
    kinds = {m.text_key: m.kind for m in memories(db)}
    assert kinds["rabatt"] == "discount" and kinds["fraktavgift"] == "freight"


def test_a_refused_confirm_remembers_nothing(anna, db, cola):
    before = row_counts(db)
    response = confirm(anna, invoice([ingredient_line(cola, packs="0")]))
    assert response.status_code == 422
    assert row_counts(db) == before


def test_check_remembers_nothing(anna, db, cola):
    from tests.invoice_helpers import check

    before = row_counts(db)
    assert check(anna, invoice(lines_of_the_example(cola))).status_code == 200
    assert row_counts(db) == before


def test_deleting_an_invoice_keeps_what_it_taught(anna, db, cola):
    saved = confirm(anna, invoice(lines_of_the_example(cola))).json()
    anna.client.delete(invoices_url(anna, f"/{saved['id']}"), headers=csrf(anna.me))
    assert len(memories(db)) == 2


def test_remember_swallows_its_own_failure_and_rolls_back():
    from app.match_memory import remember

    class BrokenScope:
        rolled_back = False

        def select(self, *args):
            raise RuntimeError("boom")

        def rollback(self):
            self.rolled_back = True

    scope = BrokenScope()
    remember(scope, [("Pant", "pant", None)])  # type: ignore[arg-type]  # does not raise
    assert scope.rolled_back


def test_the_invoice_is_saved_before_remembering_starts(anna, db, cola, monkeypatch):
    from app.models import Invoice

    # remember() catches its own failures; here prove the invoice is saved BEFORE it runs.
    seen = {}
    real = __import__("app.match_memory", fromlist=["remember"]).remember

    def spy(scope, lines):
        seen["invoices"] = db.scalar(select(func.count()).select_from(Invoice))
        return real(scope, lines)

    monkeypatch.setattr("app.api.invoices.match_memory.remember", spy)
    assert confirm(anna, invoice(lines_of_the_example(cola))).status_code == 201
    assert seen["invoices"] == 1


# --- The memory list and forgetting -------------------------------------------------------------


def test_the_list_shows_what_was_learned_newest_first(anna, cola):
    confirm(anna, invoice([ingredient_line(cola, text="Läsk A")], invoice_number="1"))
    confirm(anna, invoice([pant_line(text="Pant B")], invoice_number="2"))
    rows = anna.client.get(memory_url(anna)).json()
    assert [(r["text"], r["kind"]) for r in rows] == [("pant b", "pant"), ("läsk a", "ingredient")]
    assert rows[1]["ingredient"] == {
        "id": cola,
        "name": "Läsk",
        "archived": False,
        "created_here": False,
    }
    assert rows[0]["ingredient"] is None


def test_an_empty_list_is_an_empty_list(anna):
    assert anna.client.get(memory_url(anna)).json() == []


def test_forgetting_a_match_removes_it_and_the_suggestion_goes_back_to_the_word_list(anna, db):
    confirm(anna, invoice([freight_line(text="Pant special")]))  # remembered as freight
    [row] = anna.client.get(memory_url(anna)).json()
    assert answers(suggest(anna, ["Pant special"])) == [("freight", "memory", None)]
    deleted = anna.client.delete(memory_url(anna, f"/{row['id']}"), headers=csrf(anna.me))
    assert deleted.status_code == 204
    assert memories(db) == []
    assert answers(suggest(anna, ["Pant special"])) == [("pant", "words", None)]
    again = anna.client.delete(memory_url(anna, f"/{row['id']}"), headers=csrf(anna.me))
    assert (again.status_code, code(again)) == (404, "not_found")


# --- Another venue, CSRF, signed out, strict input ------------------------------------------------


def test_each_venue_has_its_own_memory(anna, bo, cola):
    confirm(anna, invoice([ingredient_line(cola, text="Läsk 33cl")]))
    assert answers(suggest(bo, ["Läsk 33cl"])) == [("other", "default", None)]
    assert bo.client.get(memory_url(bo)).json() == []
    confirm(bo, invoice([pant_line(text="Läsk 33cl")]))  # bo teaches the same text differently
    assert answers(suggest(anna, ["Läsk 33cl"])) == [("ingredient", "memory", "Läsk")]
    assert answers(suggest(bo, ["Läsk 33cl"])) == [("pant", "memory", None)]


def test_a_second_venue_gets_404_on_every_route(anna, bo, cola):
    confirm(anna, invoice([ingredient_line(cola, text="Läsk 33cl")]))
    [row] = anna.client.get(memory_url(anna)).json()
    for method, url, body in [
        ("get", memory_url(anna), None),
        ("delete", memory_url(anna, f"/{row['id']}"), None),
        ("post", invoices_url(anna, "/suggest"), {"texts": ["x"]}),
    ]:  # bo knocks on anna's venue
        kwargs = {"headers": csrf(bo.me)}
        if body is not None:
            kwargs["json"] = body
        response = getattr(bo.client, method)(url, **kwargs)
        assert (response.status_code, response.json()) == (404, NOT_FOUND), (method, url)
    # anna's memory id inside bo's own venue is just as unknown, and nothing was touched
    assert bo.client.delete(memory_url(bo, f"/{row['id']}"), headers=csrf(bo.me)).status_code == 404
    assert len(anna.client.get(memory_url(anna)).json()) == 1


def test_changes_need_the_csrf_header(anna, cola):
    confirm(anna, invoice([ingredient_line(cola)]))
    [row] = anna.client.get(memory_url(anna)).json()
    for response in (
        anna.client.post(invoices_url(anna, "/suggest"), json={"texts": []}),
        anna.client.delete(memory_url(anna, f"/{row['id']}")),
    ):
        assert (response.status_code, code(response)) == (403, "csrf_failed")
    assert len(anna.client.get(memory_url(anna)).json()) == 1


def test_signed_out_is_401_on_every_route(anna):
    browser = TestClient(app)
    assert browser.get(memory_url(anna)).status_code == 401
    assert (
        browser.delete(memory_url(anna, "/00000000-0000-0000-0000-000000000000")).status_code == 401
    )
    assert browser.post(invoices_url(anna, "/suggest"), json={"texts": []}).status_code == 401


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"texts": "Pant"},
        {"texts": [1]},
        {"texts": ["x"], "extra": 1},
        {"texts": ["x"] * 201},
        {"texts": ["x" * 1001]},
    ],
)
def test_suggest_refuses_a_malformed_body(anna, body):
    response = anna.client.post(invoices_url(anna, "/suggest"), json=body, headers=csrf(anna.me))
    assert (response.status_code, code(response)) == (422, "invalid_request")


def test_a_bad_id_in_the_address_is_invalid_request(anna):
    response = anna.client.delete(memory_url(anna, "/not-an-id"), headers=csrf(anna.me))
    assert code(response) == "invalid_request"
