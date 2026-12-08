# 0014: How a price is stored, rounded and accepted

**Context:** An ingredient is bought in packs ("24 × 33 cl for 312 kr") but costed per litre, kilo or piece. People type prices by hand, and later an AI reads them from invoices. We need exact money, a history that stays understandable, and strict input so nothing is guessed.

**Choice (developer approved, M2 plan 2026-12-04 and M2.3 decisions 2026-12-08):**
1. **Store what was typed, and what was worked out.** A price row keeps `price` (total paid, ex moms), `packs`, `pack_size` and `pack_unit` exactly as typed, plus `cost_per_base_unit` (per ml, g or piece) as `NUMERIC(20,10)`. The history can then show "24 × 33 cl för 312 kr".
2. **The stored cost never changes** if the unit table changes later. It is the price divided by `packs × pack_size × factor`, rounded **once**, to 10 decimals, half up. Nothing is rounded again after that.
3. **Display rounding is a separate step**, in one place in the API: the stored cost times the unit's factor (per litre, kilo or piece), rounded half up to 2 decimals. The API sends both the exact and the rounded text. If a real price rounds to `0.00`, the screens say "under 0,01 kr per …", never "0,00 kr".
4. **Strict input.** Money, packs and pack size are JSON **strings**, never numbers (a JSON number is `invalid_request`). Dates are `YYYY-MM-DD` strings. Unknown fields are refused. A date before **2000-01-01** is `invalid_date`; a date after today in Sweden (Europe/Stockholm) is `date_in_future`. Numbers are sent back as plain digits (`format(x, "f")`), never with an exponent.
5. **Current price** = latest `effective_on`, ties by latest `created_at`, then `id`. Deleted prices are ignored. A price with an older date does not change the current price, and the screen says so.
6. **Soft delete.** A removed price keeps its row (`deleted_at`), so later invoice lines and "what changed" views never point at nothing.
7. **Pant (deposit) is never part of an ingredient cost**, in anything. The price field says so.

**Why:** `float` cannot hold money exactly. Keeping the typed values makes the history readable and lets a reviewer check the maths by hand. Strict strings mean a typo is refused instead of guessed.

**Trade-offs:** two numbers per row (typed and worked out) take more space, and a price entered with the wrong date has to be deleted and added again. The calculation lives only in the API, so the form cannot show the result while typing (a calculate-only endpoint is on the M6 list).

**Possible later:** a memo note on a price that is shown but never added to the cost (for example the pant). See the Next list in `docs/PROJECT_PLAN.md`.

**Pant (added in M3.2c):** a pant line can be attached to the ingredient line it belongs to. It is stored linked to its product so M4 can offer "count pant in the cost" later; today pant is never part of an ingredient's price.
