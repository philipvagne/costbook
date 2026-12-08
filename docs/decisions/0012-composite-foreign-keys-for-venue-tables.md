# 0012: Composite foreign keys between venue tables, and a venue that never changes

**Context:** Decision 0010 makes every route read and write one venue's rows through `VenueScope`. That protects *queries*. It does not protect *references*: a price row could name an ingredient from another venue, if code forgot to check. From M2 on, tables reference each other (`ingredient_prices` to `ingredients`, later products to ingredients), so the gap becomes real. An independent review of M1.3 raised it.

**Choice (developer approved, 2026-12-04):**
1. **Composite foreign keys.** A table that references another venue table points at `(venue_id, id)` of it, using its **own** `venue_id`, and the referenced table has a unique constraint on `(venue_id, id)`. The **database** then refuses a row in venue A that points to venue B's row, whatever the code does.
2. **A guard test** walks all tables: every foreign key from one `VenueOwned` table to another must point at the other table's `(venue_id, id)` and its referencing columns must include `venue_id`. A plain foreign key, or one that merely happens to include `venue_id`, fails. A companion test shows the guard can fail.
3. **`venue_id` cannot change** on a saved row (checked before the change reaches the database). Moving a row between venues is never a normal operation.
4. **`VenueScope.delete`** exists and checks the venue first, like `get` and `add`.

**Why:** "remember to check in code" fails the same way "remember the WHERE" did (decision 0010). A database constraint cannot be forgotten, and the guard catches a new table that tries.

**Trade-offs:** every venue table that is referenced needs an extra unique constraint, and every referencing table writes `venue_id` into its foreign key. A beginner meets an unusual pattern, so the guard's failure message explains it. The id of a row is still globally unique (it is a UUID); the composite key is about *which venue the reference lives in*.

**Not done (still a candidate for M7):** PostgreSQL row-level security as a second layer, see `0006`.

**Limits to know:**
- The "venue never changes" check runs on changes made through Python objects (the `venue_id` column loads its old value when set, so it also works on expired rows, for example right after a commit). A hand-written bulk `UPDATE ... SET venue_id` bypasses it, so such statements must never touch `venue_id`.
- A composite foreign key whose referencing column can be NULL skips the check for that row (PostgreSQL's default matching). So every column that points at another venue table is `NOT NULL`, **with one controlled exception added in M3.1a (developer approved 2026-12-08):** a pointer that is meant to be empty in some rows (a pant line has no ingredient). The rule is now: (1) `venue_id` is NOT NULL in every reference, always; (2) any other nullable pointer must be on `ALLOWED_NULLABLE_POINTERS` in `tests/test_venue_reference_guard.py`, with a reason and a CHECK that ties it to its kind or source; (3) every entry needs a test that a **set** cross-venue pointer is refused by the database (in `tests/test_invoice_tables.py` for the first three); (4) a stale entry (column gone, no longer nullable, CHECK missing) fails the guard. The entries are `invoice_lines.ingredient_id`, `invoice_lines.applies_to_line_id` and `ingredient_prices.invoice_line_id`. Limits: the guard checks that the CHECK mentions the column, not what it says (the behaviour tests cover that), and that a cross-venue test exists is a review rule, not something the guard can see.
- The guard checks the shape of each foreign key (exactly two columns, `venue_id` paired with `venue_id`, the other pair pointing at `id`). PostgreSQL itself refuses a foreign key to columns without a unique constraint.

**How M2 used it (2026-12-08):** `ingredient_prices` points at `ingredients(venue_id, id)` with its own `venue_id`. A test inserts a price for another venue's ingredient and expects the database to refuse it, and the guard test walks every table. `created_by` is the one reference that is not composite (it points at `users`, which has no `venue_id`) and is `ON DELETE SET NULL`.
