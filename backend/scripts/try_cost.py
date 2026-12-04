"""Try the cost maths by hand, with your own numbers (nothing is saved anywhere).

Run from backend/:
    .venv/Scripts/python -m scripts.try_cost PRICE PACKS SIZE UNIT FAMILY
Example, 24 packs of 33 cl for 312 kr:
    .venv/Scripts/python -m scripts.try_cost 312 24 33 cl volume
Families: volume (ml cl dl l), weight (g kg), count (piece). Use . or , for decimals.
"""

import sys

from app.units import (
    BASE_UNIT,
    InvalidAmount,
    UnitNotInFamily,
    cost_per_base_unit,
    display_price,
    parse_pack_size,
    parse_packs,
    parse_price,
)


def main(args: list[str]) -> int:
    if len(args) != 5:
        print(__doc__)
        return 2
    price_text, packs_text, size_text, unit, family = args
    try:
        price = parse_price(price_text)
        size = parse_pack_size(size_text)
        cost = cost_per_base_unit(price, parse_packs(packs_text), size, unit, family)
    except (InvalidAmount, UnitNotInFamily) as problem:
        print(f"Not accepted: {problem}")
        return 1
    shown = display_price(cost, family)
    print(f"Cost per {BASE_UNIT[family]} (stored, 10 decimals): {cost} kr")
    print(f"Per {shown.unit}, exact: {shown.exact} kr")
    print(f"Per {shown.unit}, shown:  {shown.rounded} kr")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
