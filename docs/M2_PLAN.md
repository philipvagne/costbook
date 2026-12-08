# M2 plan: ingredients, units, price history

Status: **done on 2026-12-08** (M2.0 to M2.6). Approved by the developer on 2026-12-04, with the answers and changes in section 12. Work proceeds one step at a time (section 7), stopping after each.
Everything below follows `CLAUDE.md` and `docs/PROJECT_PLAN.md`. Where I had to choose, I say so and give a recommendation; the choices that are yours are collected in section 9.

**M2 is done when** (from the plan): ingredients can be added and edited by hand, unit families and conversions are tested, and price history is shown. I add: the "Carry into M2" items are done first, every new route has a "second venue gets 404" test, every new screen has Swedish and English text with loading, empty and error states, no money or quantity is ever a float, and `./scripts/check-all.sh` passes.

---

## 1. What M2 does and does not include

**In M2:** a venue's list of ingredients; for each ingredient a unit family and a **price history** (what it cost, when, per what pack); the cost per base unit worked out by the API; screens to list, add, edit and archive ingredients and to add prices.

**Not in M2 (so you can hold me to it):**
- Invoices, upload and AI (M3). CLAUDE.md says every kind of data needs a manual path *and* an upload path. For ingredient prices the upload path **is** invoice import in M3, so M2 builds the manual path and the table the upload path will fill (`source` on each price row).
- Products, portions, cost per portion, moms (M4). Moms never appears in M2: every price is entered **ex moms**, and the screens say so.
- The "what changed" view (M4). M2 only lists the history.
- Weight ↔ volume conversion, waste yield, sub-recipes, several suppliers per ingredient (all on the plan's "Next" list).

## 2. Carry into M2 (first, before the first real table)

From the independent review of M1.3. These are step **M2.0**, done and reviewed before any ingredient table exists. Items 1 to 4 are about the helper, so they are built and proven with the test-only table in `tests/probe.py`, and the real tables then inherit them.

| # | What | How it is proved |
|---|---|---|
| 1 | **References between venue tables stay inside one venue.** Design: a *composite* foreign key `(venue_id, other_id)` to `(venue_id, id)` of the other table, so the **database** refuses a cross-venue reference, whatever the code does. Needs a unique `(venue_id, id)` on the referenced table. | A test makes two probe tables, tries a cross-venue reference and expects refusal. A **guard test** walks all tables: any foreign key from one `VenueOwned` table to another must point at the other table's `(venue_id, id)` **and** its referencing columns must include `venue_id` (a plain foreign key that merely happens to include `venue_id` fails the check). A companion test shows the guard can fail. |
| 2 | **`venue_id` cannot change** once a row is saved (a SQLAlchemy check on the column). | Test: changing it on a saved row raises. |
| 3 | **`VenueScope.delete`** (checks the row is in this venue), plus tests for `commit`, and for a refused `add` leaving nothing behind (the deferred reviewer item). | Tests for each, with mutation checks. |
| 4 | **Route-gate test:** fails if any `/venues/{venue_id}/...` route depends directly on `get_db` instead of the gate (inspects each route's dependencies). | A companion test with a route that does it wrong shows the guard can fail. |
| 5 | **Role helper:** built together with the first role-limited action, not before. M2 has no role-limited action (owners only), so this stays open and is noted. | n/a |
| 5b | **Front end:** a 401 from any data request must invalidate the `['me']` query so the app drops to the login page (today only `csrf_failed` on logout does). It is built with the first data screens, in M2.5. | Screen test: a 401 from the ingredients request ends on the login page. |

Why composite foreign keys: "check the venue in code" works until someone forgets; a database constraint cannot be forgotten. The cost is that the id of a venue-owned row is only unique together with its venue for the purposes of references, which is a small, visible addition to each such table.

## 3. Money, quantity and unit rules (from CLAUDE.md, applied)

- **No float anywhere.** Python `Decimal`, PostgreSQL `NUMERIC`, and **strings** over the API. No arithmetic in the front end: it shows the strings the API gives it (with a comma for Swedish) and does not turn them into numbers.
- **Unit families:** `volume` (base unit **ml**), `weight` (**g**), `count` (**piece**). An ingredient has exactly one family, fixed when it is created.
- **Friendly units** the person can type, each with an exact factor to the base unit:

  | Family | Units | Factor to base |
  |---|---|---|
  | volume | ml, cl, dl, l | 1, 10, 100, 1000 |
  | weight | g, kg | 1, 1000 |
  | count | piece | 1 |

  All factors are whole numbers, so conversion is exact in `Decimal`.
- **Conversion only inside a family.** `to_base(quantity, unit)` and the price helpers raise a clear error if a unit does not belong to the ingredient's family. There is no code path from weight to volume (known limitation, shown in the UI where it matters, and on the "Next" list).
- **Cost per base unit** = `price ÷ (packs × size_per_pack × factor)`: the plan's pack formula, e.g. "24 × 33 cl for 312.00 kr" is `312.00 ÷ (24 × 33 × 10) = 0.0393939… kr per ml`.
- **Precision and rounding:** the cost per base unit is stored with 10 decimals (`NUMERIC(20,10)`), rounded **half up** once, when it is first calculated. The price paid is stored as typed (`NUMERIC(14,4)`). Nothing in the stored data is rounded again later. **Display is a separate step:** for every cost the API returns the exact value per display unit (per litre / kilogram / piece, a string) **and** a display string rounded half up to 2 decimals (for example `0.0393939394` per ml is `39.3939394` per litre, displayed as `39.39`). The front end only swaps `.` for `,` in Swedish and never rounds. Totals for products (M4) get their own display rule then. A test table pins both the stored values and the display strings.
- **Currency:** SEK only, not stored per row (a note in the plan's "Next"; if it ever changes, a migration adds the column).
- **Input:** price and quantities arrive as strings and are read by a **strict pattern**, not by `Decimal(...)` directly (which would accept `NaN`, `Infinity` and `1e5`): digits, then at most one `.` or `,` and more digits. **A single separator is always a decimal point**, so `1,234` means 1.234, and thousands separators or spaces are refused with a clear message. Zero, negative and absurdly large values are refused. The test table includes `NaN`, `Infinity`, `1e5`, `1,234`, `1.234,5`, empty, spaces and a leading `+`/`-`.
- **Limits** (so that a user input can never become a database error): price up to 1 000 000 kr, packs a whole number 1 to 10 000, pack size up to 100 000 in its unit, and the resulting cost per base unit must be at least `0.0000000001`; otherwise the API answers `invalid_amount` (never a 500). Tested at the edges.

## 4. Data model

Both tables are venue-owned (inherit `VenueOwned`), created by one Alembic migration `0004_...`.

**`ingredients`**
- `id` (uuid), `venue_id`, `name` (text, trimmed, 1 to 100 characters), `unit_family` (`volume`/`weight`/`count`, with a CHECK constraint), `archived_at` (nullable timestamp), `created_at`.
- Unique `(venue_id, id)` (for the composite foreign key above).
- Unique name per venue, case-insensitive, among non-archived ingredients. To avoid depending on the database's locale (local PostgreSQL 19 and CI's 16 may differ for å/ä/ö), the API stores a second column `name_key` = the name trimmed, inner whitespace collapsed, Unicode-normalised (NFC) and case-folded (`casefold()`) **by Python**, with a partial unique index on `(venue_id, name_key) where archived_at is null`. A test covers `Å`/`å`, `Ä`/`ä`, `Ö`/`ö`. Restoring an archived ingredient whose name is now taken answers `duplicate_ingredient_name`. See question 2.

**`ingredient_prices`** (the history: append-only in spirit, see question 4)
- `id`, `venue_id`, `ingredient_id` (**NOT NULL**, composite foreign key `(venue_id, ingredient_id)` to `ingredients(venue_id, id)`). M2.2 also adds a test that inserts a cross-venue price row and expects the database to refuse it.
- What the person typed, kept so the history is understandable: `price` (total paid, ex moms), `packs` (how many packs, a whole number, default 1), `pack_size` (amount per pack, `NUMERIC`), `pack_unit` (the friendly unit), so "24 × 33 cl for 312 kr" is `price 312, packs 24, pack_size 33, unit cl`.
- `deleted_at` (nullable): a price removed by mistake. Soft delete, so a row is never lost silently; M3 invoice-sourced rows and M4's "what changed" view can still refer to it.
- What the API worked out: `cost_per_base_unit` (`NUMERIC(20,10)`, CHECK > 0).
- `effective_on` (date: the invoice or price date, default today, not in the future, **judged against today's date in Sweden (Europe/Stockholm)**, not UTC, so entering today's date at 01:00 is never refused; tested at the midnight boundary), `source` (`manual` now; M3 adds `invoice` and a reference to the invoice line), `created_by` (user id, **`ON DELETE SET NULL`**: price history is never deleted with a user), `created_at`.
- Types: `price` `NUMERIC(14,4)`, `packs` `INTEGER`, `pack_size` `NUMERIC(14,4)`; CHECK constraints for positive price, packs and size. A **partial** index on `(venue_id, ingredient_id, effective_on desc, created_at desc) WHERE deleted_at IS NULL` for "current price".
- The **current price** of an ingredient is its row with the latest `effective_on` (ties: latest `created_at`). Stored cost per base unit never changes if the conversion table changes later.

Deliberately not in M2: supplier, moms rate, brand/size variants, stock.

## 5. API (OpenAPI is the contract; types are generated)

All under `/api/venues/{venue_id}/...` and therefore behind the gate (404 for non-members) and the CSRF rule for every changing request.

| Route | What |
|---|---|
| `GET /api/units` | The families and friendly units with their families (so the front end never hard-codes the list). Needs sign-in only. |
| `GET /ingredients` | The venue's ingredients (non-archived by default; `?include_archived=true`), each with its current price: cost per base unit, and the same shown per litre / kilogram / piece as exact strings, plus date. Ingredients with no price yet are included and marked. |
| `POST /ingredients` | Create (name, unit family), optionally with a first price in the same request, saved together or not at all. |
| `GET /ingredients/{id}` | One ingredient with its **full price history**, newest first. |
| `PATCH /ingredients/{id}` | Rename, or archive / restore. The unit family cannot be changed (see question 3). |
| `POST /ingredients/{id}/prices` | Add a price (price, packs, pack size, unit, date). The API checks the unit is in the ingredient's family and calculates the cost per base unit. |
| `DELETE /ingredients/{id}/prices/{price_id}` | Remove a mistaken price. **Soft delete** (sets `deleted_at`; the row stays, is hidden from the list and ignored for the current price). See question 4. |

Error codes, in the one `{"detail":{"code": ...}}` shape. **The API sends only the code; the front end turns it into a sentence from `sv.json` and `en.json`** (CLAUDE.md: no text in code). Statuses: `invalid_ingredient_name` 422, `invalid_price` 422, `invalid_packs` 422, `invalid_pack_size` 422, `invalid_date` 422, `invalid_amount` 422 (only the combined cost check), `unit_not_in_family` 422, `date_in_future` 422, `duplicate_ingredient_name` **409** (also when two requests race and the database's unique index refuses the second: the database error is mapped to this code, never a 500), `ingredient_archived` 409 (adding a price to an archived ingredient is refused; restore it first), `not_found` 404 (also for another venue's ids).

Tests for every route: the happy path, each error code, and **a second venue gets 404** (also for an ingredient id from another venue used inside the first venue's URL, and for a price id that belongs to another ingredient). The existing guard that walks every `/venues/{venue_id}/...` route covers the gate automatically.

## 6. Front end

New pages inside the venue, linked from the venue home page and a small menu:

- **`/v/:venueId/ingredients`** (list). Loading, empty ("You have no ingredients yet. Add your first one." with the add button), error with retry. Each row: name, unit family in words, current cost shown per litre / kg / piece and the date, or "No price yet". Archived ones are hidden behind a "show archived" switch (in the address as `?archived=1`). The switch is always visible and the empty text stays the same: with the switch off the API hides archived rows, so one request cannot tell an empty list from "everything is archived", and a special message for that case was dropped.
- **Add ingredient** (a form on the same page or its own route): name, family (a plain choice: "Liquid", "Weight", "Count"), optional first price.
- **`/v/:venueId/ingredients/:id`** (detail): name (editable), archive/restore, the **price history table** (date, what was typed such as "24 × 33 cl for 312.00 kr", cost per litre/kg/piece), an **add price** form, a delete button with a confirmation for a mistaken price. A visible note: "No weight to volume conversion yet" where a person might expect it.
- The result of a saved price is shown **after saving** ("= 39.39 kr per litre", worked out by the API). There is no live preview while typing, because that would need maths in the front end (question 6).
- Rules as before: one data-fetching place per screen, no hard-coded text (every string in `sv.json` and `en.json`, with a parity test), labelled inputs, keyboard use, errors announced, the 401 rule from section 2.
- Swedish decimal comma: the form accepts both and shows the API's strings with a comma in Swedish.

## 7. Steps, in order, each ending with something you can check

I stop at the end of every step for your review, run `./scripts/check-all.sh` and the reviewer, and give you beginner-style hand checks.

| Step | What | You can check |
|---|---|---|
| **M2.0** | **Carry-over items 1 to 4** (section 2): composite-reference guard, immutable `venue_id`, `VenueScope.delete` and its tests, the route-gate dependency test, each with a companion test and a mutation check. No business table yet. | `./scripts/check-all.sh`; I show each guard failing on purpose |
| **M2.1** | **Units and cost maths** (`app/units.py`), pure Python, no database: families, factors, `to_base`, `cost_per_base_unit`, parsing of typed amounts (comma, bad input), rounding rule. | The test table (exact expected values such as the 24 × 33 cl example); a 3-line command to try your own numbers |
| **M2.2** | **Tables:** migration `0004`, models, constraints, composite foreign key, partial unique name index; model/migration agreement test and constraint tests (database refuses bad rows), **including** a real cross-venue `ingredient_prices` insert that must be refused, and a test that `venue_id` set through a relationship still cannot move a saved row (from the M2.0 review). | `alembic upgrade head`; look at the tables and constraints in pgAdmin; try a bad insert and see it refused |
| **M2.3** | **API** (money and quantities are serialised with `format(x, "f")`, never `str()`, which can give exponent notation such as `1.000E-7`, from the M2.1 review): the routes in section 5, error codes, "second venue gets 404" tests, regenerated front-end types. | `/docs` page and `curl` with a cookie file in `/tmp`: create an ingredient, add prices, read the history, try another venue's id |
| **M2.4** | **Front end: ingredient list and add** (states, i18n, tests). When the 2-decimal display string is `0.00` for a real price (a very cheap ingredient), the screens show the exact value or "less than 0.01", never a plain "0.00 kr" (from the M2.1 review). | In the browser: empty state, add an ingredient, see it in the list; language switch |
| **M2.5** | **Front end: detail, price history, add/delete price, archive and restore**, the 401 rule, tests. Restoring an archived ingredient whose name is now taken by a live one gives `duplicate_ingredient_name` (409); the screen shows that message and offers a rename (API test in M2.3). | In the browser: add three prices on different dates, see the history, delete a mistaken one; sign out in another tab and see the app fall to the login page |
| **M2.6** (done) | **Hardening and write-up:** decision notes (composite keys, price storage and rounding, units), README, plan marked done, manual checklist. | `./scripts/check-all.sh`, CI green, short manual list in `docs/M2_CHECKLIST.md` |

## 8. New dependencies (for your approval)

**None planned.** `Decimal` is in Python's standard library, `NUMERIC` is PostgreSQL, and the units table is a few lines of our own code. No new npm packages: forms, tables and fetching use what is already there. If a step turns out to need one, I stop and ask first (for example, property-based tests with `hypothesis` would be nice for the unit maths, but are **not** needed; I would use tables of exact examples instead).

## 9. Questions for you (each with my recommendation)

0. **Design approvals (CLAUDE.md asks for these explicitly).** (a) The composite foreign keys and the "`venue_id` never changes" rule are a change to the tenant-scoping design (decision 0010). (b) The `ingredients` / `ingredient_prices` columns go beyond the sketch in `docs/PROJECT_PLAN.md` (`unit_family`, `archived_at`, `name_key`; on prices `packs`, `pack_size`, `pack_unit`, `source`, `created_by`, `deleted_at`, `effective_on`). Do you approve both? If yes, step M2.6 also updates the data-model line in PROJECT_PLAN to match.
1. **Bar and kitchen buying habits (yours to answer, I do not want to guess).** How do your venues actually buy? Examples I am unsure about: cases ("24 × 33 cl"), kegs and bag-in-box (30 l), spirits by 70 cl or 1 l, produce by the kilo or by the crate, and **deposit (pant)** on bottles and kegs. My plan treats pant as *not part of the ingredient cost* (you enter the price without it). Is that right for how you think about cost? Are there units a bar uses that I have left out (for example "dussin" = 12, "box", "bunch")? Recipes in M5 will also use Swedish kitchen measures (tsk, msk, krm): should those be in the unit table from the start (their sizes are exact: krm = 1 ml, tsk = 5 ml, msk = 15 ml), or later? And do you buy things like lemons by the piece or by the kilo (a count ingredient priced by weight is a weight ↔ count conversion, which M2 does not do)? M2 supports only ml/cl/dl/l, g/kg and piece; I would add more units only on your word.
2. **Names:** unique per venue ignoring upper/lower case, among non-archived ingredients (so "Lime" and "lime" cannot both exist, but you can re-create an archived one). Recommended. Alternative: allow duplicates (simpler, but confusing in M3 matching).
3. **Can the unit family change later?** Recommended: **no**, it is fixed at creation (changing it would silently invalidate every price and, later, every product using it). To fix a mistake, archive and create again. Alternative: allow it only while the ingredient has no prices.
4. **Correcting a wrong price.** Recommended: **soft delete** (with a confirmation) and never editing: a correction is "delete and add again". The row stays in the table with `deleted_at`, hidden from the list and ignored for the current price, so nothing disappears without a trace, and M3 (invoice lines) and M4 ("what changed") can still refer to it. Alternatives: (a) hard delete only for `source = manual` rows (simpler, but loses the trace and needs a rule for M3/M4), (b) strictly append-only (a mistaken price stays forever and needs a newer price to replace it).
5. **Dates:** default today (Swedish date), past dates allowed (you may enter an old invoice), **future dates refused**. Recommended.
6. **Live preview of the cost while typing?** Recommended **no** in M2 (rule: no money maths in the front end). If you want it, it needs a small API endpoint that only calculates (no saving), which is a design addition for you to approve.
7. **Which unit to show prices in.** Recommended: per **litre / kilogram / piece** everywhere in M2 (what price lists use). Bars also think "per cl" or "per 4 cl shot", but that is a product-level question for M4. Agree?
8. **Archive instead of delete for ingredients.** Recommended: archive only, never delete, because products (M4) and invoice matches (M3) will refer to ingredients. Agree?
9. **Both-path rule:** you accept that, for ingredient prices, the "upload path" is the invoice import in M3 and M2 delivers only the manual path plus the table the upload path will fill?

## 10. Risks

- **Rounding surprises.** Anything that rounds twice will drift from invoices by a few öre. Mitigation: round once (10 decimals, half up), store the result, pin it with exact-value tests, decide display rounding only in M4.
- **Composite foreign keys are unusual** for a beginner and add a column to every venue table. Mitigation: a short decision note, a guard test that explains itself when it fails, and the same pattern for every table, so it becomes routine.
- **Wrong assumptions about how bars buy** (question 1). Mitigation: you answer before M2.1, not after.
- **Decimal comma input** is easy to get subtly wrong (`1.234` could mean one thousand or 1.234). Mitigation: accept a single separator only, refuse anything ambiguous with a clear message, and test the edge cases.
- **Price history can grow**; the list shows the current price with one indexed query per page, and the detail page lists history for one ingredient only. Fine at this size.
- **Scope creep toward products and invoices.** Mitigation: section 1 lists what is out; anything new goes to the "Next" list in the plan.
- **Known limitations to show in the UI:** no weight ↔ volume conversion, no waste yield, prices are ex moms, deposits are not included.

## 11. After your review

When you approve (with answers to section 9), I will: set "Current milestone: M2 (docs/M2_PLAN.md)" in `CLAUDE.md` (it is your file, so I will only do it if you ask), then start with **M2.0** and stop after each step.

## 12. Approved answers and changes (2026-12-04)

Section 9: **0** yes to both design approvals. **1** buying habits: bottles of 70 cl and 1 l, cases, kegs and bag-in-box of 20 to 30 l, produce by the kg or the crate. **Deposit (pant) is not part of the ingredient cost**, and M3 treats a pant line on an invoice as "not an ingredient". No dussin unit (`packs` covers it). `tsk`, `msk` and `krm` arrive with M5. `oz` is out for now. Lemons bought by weight: use the workaround "1 pack of N pieces", with a **hint in the UI** next to the count family. **2** yes. **3** yes, the unit family is fixed. **4** soft delete. **5** yes. **6** no live preview in M2 (a calculate-only preview endpoint is on the M6 list). **7** yes (per litre, kilogram, piece). **8** yes (archive, never delete). **9** yes.

Changes to the plan: `created_by` is `ON DELETE SET NULL`; the current-price index is partial (`WHERE deleted_at IS NULL`); `name_key` uses `casefold()`; a per-venue cap goes on the M7 abuse-limits list; the price form and history say, in plain words, that **a price with an older invoice date does not change the current price** (the current price is the one with the latest date).


### M2.3 decisions (approved 2026-12-08)

- **Strict types.** Money, packs and pack size arrive as JSON **strings** only, and the date as a `YYYY-MM-DD` string. A JSON number, `true`/`false`, or a number where a date is expected is `invalid_request`; so is an unknown field. A string that is the wrong kind of number (`"1e2"` as packs) is the field's own code (`invalid_packs`).
- **Validation order** (first failure only): name, price, packs, pack size, unit, date, then the combined cost check. Only that last check gives `invalid_amount`. Dates: unreadable or before 2000-01-01 is `invalid_date`; after today in Europe/Stockholm is `date_in_future`. The clock is a dependency (`get_today`) that tests override.
- **Duplicate names.** `IntegrityError` becomes 409 `duplicate_ingredient_name` only when the constraint is `uq_ingredients_venue_id_name_key`; any other database error is re-raised.
- **Current price** = latest `effective_on`, ties broken by latest `created_at`, then by `id` (all descending); deleted prices are ignored. The list gets all current prices in one query and is ordered by `name_key`, then `id`.
- **Who may do what.** Any member may do every ingredient action in M2 (no role check; roles come later). Archived ingredients can be renamed, restored and have prices deleted, but refuse new prices (`ingredient_archived`). Archiving twice succeeds. A `PATCH` with no change in it is `invalid_request`. Restoring into a taken name is `duplicate_ingredient_name`.
- **Answers.** Adding a price returns the new row and the ingredient's current price. No response contains another user's name or email (`created_by` is stored but never sent).
- **Numbers in answers** have trailing zeros removed (`"312"`, `"0.0393939394"`), always plain digits, never an exponent.
- **Known gap.** Time zones need the `tzdata` data; it is present on this machine (through psycopg) and on CI's Linux, but the Docker image is unverified (see the M2.3 report).
