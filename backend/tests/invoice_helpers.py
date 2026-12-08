"""Shared set-up for the invoice API tests. Builds on the ingredient helpers (anna, bo)."""

from sqlalchemy import func, select, text

from app.db import Base
from tests.helpers import csrf


def invoices_url(venue, path="") -> str:
    return f"/api/venues/{venue.id}/invoices{path}"


def check(venue, body):
    return venue.client.post(invoices_url(venue, "/check"), json=body, headers=csrf(venue.me))


def confirm(venue, body):
    return venue.client.post(invoices_url(venue), json=body, headers=csrf(venue.me))


def problems(response) -> list[tuple]:
    """The problems of a 422 invalid_invoice answer as (line, field, code) tuples."""
    assert response.status_code == 422, response.text
    detail = response.json()["detail"]
    assert detail["code"] == "invalid_invoice", detail
    return [(p["line"], p["field"], p["code"]) for p in detail["problems"]]


def ingredient_line(ingredient_id, /, **changes) -> dict:
    """4 cases of 24 x 33 cl for 1056 kr: 96 cans of 33 cl."""
    line = {
        "kind": "ingredient",
        "text": "Läsk 24x33cl BRK",
        "line_total": "1056",
        "packs": "96",
        "pack_size": "33",
        "pack_unit": "cl",
        "ingredient_id": ingredient_id,
    }
    return {**line, **changes}


def pant_line(**changes) -> dict:
    return {"kind": "pant", "text": "Pant 24x33cl", "line_total": "96,00", **changes}


def freight_line(**changes) -> dict:
    return {"kind": "freight", "text": "Fraktavgift", "line_total": "150", **changes}


def discount_line(for_line=None, **changes) -> dict:
    line = {"kind": "discount", "text": "Rabatt", "line_total": "-15,00"}
    if for_line is not None:
        line["attaches_to_line"] = for_line
    return {**line, **changes}


def invoice(lines, total_ex_moms=None, **changes) -> dict:
    """A draft invoice. The header total is the sum of the lines unless one is given."""
    if total_ex_moms is None:
        from decimal import Decimal

        total_ex_moms = str(sum(Decimal(x["line_total"].replace(",", ".")) for x in lines))
    body = {
        "supplier_name": "Dryckesgrossisten AB",
        "invoice_number": "2026-0042",
        "invoice_date": "2026-06-10",
        "total_ex_moms": total_ex_moms,
        "lines": lines,
    }
    return {**body, **changes}


def row_counts(db) -> dict[str, int]:
    """How many rows every table of the program holds. Used to prove a call wrote nothing."""
    return {
        table.name: db.scalar(select(func.count()).select_from(text(table.name)))
        for table in Base.metadata.sorted_tables
    }


def memory_url(venue, path="") -> str:
    return f"/api/venues/{venue.id}/match-memory{path}"


def suggest(venue, texts):
    return venue.client.post(
        invoices_url(venue, "/suggest"), json={"texts": texts}, headers=csrf(venue.me)
    )


def imports_url(venue, path="/invoices") -> str:
    return f"/api/venues/{venue.id}/imports{path}"


def pdf(*words: str, size: int = 0) -> bytes:
    """A (not really valid, but recognised) PDF holding the given words, padded to `size`."""
    body = b"%PDF-1.4 " + " ".join(words).encode()
    return body + b" " * max(0, size - len(body))


def upload(venue, content: bytes, content_type="application/pdf", **kw):
    """Send a file as the raw request body, the way the browser does (no file name at all)."""
    headers = {**csrf(venue.me), "Content-Type": content_type}
    return venue.client.post(imports_url(venue), content=content, headers=headers, **kw)
