from app.units import UNITS
from tests.helpers import sign_in


def test_units_need_a_signed_in_person(client):
    response = client.get("/api/units")
    assert response.status_code == 401
    assert response.json() == {"detail": {"code": "not_signed_in"}}


def test_units_lists_every_unit_and_family_the_app_knows(client, outbox):
    sign_in(client, outbox)
    body = client.get("/api/units").json()
    assert body["families"] == [
        {"family": "volume", "base_unit": "ml", "display_unit": "l"},
        {"family": "weight", "base_unit": "g", "display_unit": "kg"},
        {"family": "count", "base_unit": "piece", "display_unit": "piece"},
    ]
    assert {u["unit"] for u in body["units"]} == set(UNITS)
    cl = next(u for u in body["units"] if u["unit"] == "cl")
    assert cl == {"unit": "cl", "family": "volume", "to_base": "10"}  # a string, never a number
