# M3 plan: invoices

Status: **approved by the developer on 2026-12-08, with the changes in section 12b** (written 2026-12-08; the owner's answers to questions 1, 2 and 13 are recorded in section 12a, as **assumptions from research, not yet checked against a real invoice**). Work proceeds one step at a time (section 10), stopping after each, as in M2.
Everything below follows `CLAUDE.md` and `docs/PROJECT_PLAN.md`. Where I had to choose, I say so and give a recommendation; the choices that are yours are collected in section 12. Anything I do not know for sure (for example the AI provider's data terms) is marked **unverified**.

**M3 is done when** (from the plan): invoice lines can be entered by hand, and an uploaded invoice (PDF or photo) is read by AI into a draft that goes through the same review screen, with a match memory so a text matched once is suggested next time; confirming creates ingredient prices; every new route has a "second venue gets 404" test; every screen has Swedish and English text with loading, empty and error states; the extractor is measured on synthetic sample invoices and the accuracy and cost per document are reported; `./scripts/check-all.sh` passes.

---

## 1. What M3 does and does not include

**In:**
- Enter an invoice by hand (header and lines) and confirm it. Confirming creates one `ingredient_prices` row for every *ingredient* line (source = `invoice`) and keeps all other lines (pant, freight, discount, other) on the invoice.
- Match memory: "this invoice text = this ingredient" (or "= pant"), per venue, remembered when you confirm.
- One review screen, used by the manual path and by the upload path (the "two ways in, one review pattern" rule).
- Upload a PDF or photo; a **fake extractor** first (so the whole flow works and is tested without the AI), then the **real extractor** (Anthropic API) and an **evaluation** on synthetic invoices.
- A list of invoices, an invoice page, and "delete this invoice" (undo, see section 4).
- Checks on every invoice: the header total against the lines.

**Out (each goes on the Next list in section 14 or in the plan):**
- Credit notes (the uploader recognises one, says so, and enters nothing).
- A spend overview (weekly freight, pant paid, total purchases). M3 only **stores the data** so it can be built later.
- Editing a confirmed invoice (delete it and enter it again).
- Several suppliers per ingredient, supplier records (the supplier is text), foreign currency, Excel/CSV, rent, wages, stock.
- Products and recipes (M4, M5). Weight to volume conversion.

## 2. Rules, from the owner and from CLAUDE.md, applied

1. **Every invoice line has a kind:** `ingredient`, `pant`, `freight`, `discount`, `other`.
2. **Only `ingredient` lines can create price rows.** Pant and freight are real costs the venue pays, so they are **kept and shown** on the invoice, but they are **never** part of an ingredient cost or a recipe price (decision 0014/0015: pant is never part of an ingredient cost, in anything). The data is stored now so a spend overview can be built later.
3. **Discounts (confirmed, section 12a):** the price of an ingredient line is its **own net total**: the product line's total plus any discount lines **attached** to it (a `discount` sub-line right under the product, such as "Rabatt -15,00"; a net unit price or a Rabatt % column is already in the line total). A discount line is attached by `applies_to_line_id`, which must point at an **earlier ingredient line of the same invoice**. The extractor and the form **suggest** the attachment when a discount line directly follows an ingredient line, and the person can change it. An **unattached** discount line (Fakturarabatt, Mängdrabatt, Bonusavdrag, sometimes one per moms rate) changes **no** ingredient price. The net price must stay above zero.
4. **Credit notes** are out of v1. The extractor reports the document type; if it is a credit note the screen says "This looks like a credit note. They are not handled yet, so nothing was entered." and offers nothing to confirm. A credit note never creates a price. (A *negative line inside a normal invoice*, such as returned pant, is a normal `pant` or `other` line with a negative total.)
5. **The totals check, on every invoice, both ways in:** header total ex moms against the sum of all lines (signed, every kind). If the invoice also shows moms and the total to pay, the check also tests **total ex moms + moms + rounding = total to pay** (the optional header field `rounding`, signed: öresavrundning rounds the total *including* moms to whole kronor, so it is **not** part of the ex-moms line sum), and (when every line has a typed moms rate) that the moms on the lines adds up to the moms printed at the bottom: per rate, the sum of the line totals × that rate ÷ 100, rounded half up to 2 decimals, added together. The rates are only what was typed on the invoice; **no rate is hard-coded** and a rate is **never used for costing** (section 12a). Differences of a few kronor (1 to 5 SEK) between moms rounded per line and per total are normal, so the moms checks are warnings and the mismatch tick (question 5) stays. A mismatch is **shown with the difference** and is **never fixed silently**. The user fixes a line, or confirms with an explicit tick (question 5).
6. **Money and units** as in M2: `Decimal`/`NUMERIC`, strings in JSON, all costs ex moms, one cost rounding (decision 0014), conversion only inside a family, no money maths in the browser. A line's amounts become a price row through **the same function the manual price form uses**, so an invoice price and a typed price are worked out identically.
7. **Never guess:** unclear text, units, quantities or totals are left **blank** in the draft and the person fills them in. A blank that is required stops the confirm button.
8. **Nothing is saved before the user confirms.** The AI draft is a suggestion; it changes no prices and creates no invoice.
9. **A kind is only ever a suggestion.** The app suggests a kind from the line text (section 12a, list from the owner); the person can change the kind of every line, and text that matches nothing is suggested as `other`. A remembered match (section 3) beats the word list.
10. **Order is kept.** A pant line often follows its product ("+ Pant 24x33cl"). It is stored as its own `pant` line in the same position; linking it to the product line is a Next item.

## 3. Data model

All new tables are venue-owned (`VenueOwned`), created by Alembic migrations (numbered after `0004`), with composite foreign keys as in decision 0012. The `ingredient_prices` table from M2 gets two small changes.

**`invoices`** (only *confirmed* invoices are stored; there are no half-saved drafts, see question 7 in section 12)
- `id`, `venue_id`, `supplier_name` (text as typed or read, trimmed, 1 to 100 characters), `supplier_key` (normalised by Python exactly like `ingredients.name_key`), `invoice_number` (nullable text, 1 to 50), `invoice_number_key` (normalised, nullable), `invoice_date` (same rules as price dates: not before 2000-01-01, not after today in Stockholm), `total_ex_moms` (`NUMERIC(14,4)`, required), `moms_total`, `rounding` (signed) and `total_to_pay` (all nullable `NUMERIC(14,4)`, only for the check; `total_to_pay` is the amount to pay, "Att betala" or the total including moms), `created_by` (`ON DELETE SET NULL`), `created_at`, `deleted_at` (nullable, soft delete).
- Unique `(venue_id, id)` for the composite keys. A **partial unique index** on `(venue_id, supplier_key, invoice_number_key) WHERE invoice_number IS NOT NULL AND deleted_at IS NULL` stops the same invoice being entered twice (question 6).
- The header total and the lines' sum are both kept, so a confirmed mismatch stays visible later.

**`invoice_lines`**
- `id`, `venue_id`, `invoice_id` (composite FK `(venue_id, invoice_id)`), `position` (the order on the invoice), `kind` (CHECK in the five kinds), `text` (as on the invoice, 1 to 200 characters), `packs` (`INTEGER`), `pack_size` (`NUMERIC(14,4)`), `pack_unit` (text), `line_total` (`NUMERIC(14,4)`, **signed**, ex moms, after the line's own discount), `moms_rate` (nullable `NUMERIC(5,2)`, CHECK 0 to 100, **the rate as typed or read from the line**, used only for the total check), `ingredient_id` (nullable composite FK `(venue_id, ingredient_id)`), `applies_to_line_id` (nullable composite FK `(venue_id, applies_to_line_id)` to `invoice_lines(venue_id, id)`: the ingredient line a discount line is attached to).
- CHECK constraints per kind: `ingredient` needs packs, pack size, unit and ingredient, and `line_total > 0`; `discount` has `line_total < 0` and no ingredient or amounts; `pant`, `freight` and `other` have no ingredient and `line_total <> 0` (negative allowed, for returned pant); amounts are optional there and kept only if given. `applies_to_line_id` may be set only on a `discount` line and never to the line itself (CHECK). The database refuses anything else, whatever the code does. **What the database cannot check:** that the target line is in the same invoice, comes earlier and is an ingredient line. The API checks that, with a test for each case, and says so as a known limit (a CHECK cannot look at another row). The same limit applies to a price made from a line: the database does not check that the line is an `ingredient` line of the **same ingredient** as the price, so the M3.1b API checks it, with tests (a composite key `(venue_id, ingredient_id, invoice_line_id)` would enforce it in the database; not done, to stay inside the plan). Other rules the database enforces and the API repeats with its own codes: header total, moms and total to pay not negative; `rounding` smaller than 1 in size; invoice date not before 2000-01-01; a supplier name that is not blank. Line text must arrive already trimmed (the database refuses padded text).
- Unique `(venue_id, id)`; `(invoice_id, position)` unique.

**`ingredient_prices`** (changed in the migration for M3.1)
- `source` CHECK widens from `('manual')` to `('manual', 'invoice')`.
- New nullable `invoice_line_id` with a composite FK `(venue_id, invoice_line_id)` to `invoice_lines(venue_id, id)`. CHECK: `(source = 'invoice') = (invoice_line_id IS NOT NULL)`. Unique on `invoice_line_id`: one price per line.
- Nothing else changes: the price is worked out by the M2 code and stored the same way.

**`match_memory`** (added in M3.3)
- `id`, `venue_id`, `text_key` (the invoice text normalised like names: NFC, whitespace collapsed, `casefold()`), `kind` (the five kinds), `ingredient_id` (composite FK, only when `kind = 'ingredient'`, CHECK both ways), `updated_at`.
- Unique `(venue_id, text_key)`. One memory per text. A remembered "pant" (for example the text "Pant 1,60") is a match too, so the repeated pant line is suggested as pant next time.

**`import_batches`** (added in M3.5: what the AI proposed, what the user accepted)
- `id`, `venue_id`, `kind` (`invoice` now, `recipe` in M5), `extractor` (name and model, so results can be compared later), `created_by`, `created_at`, `proposed` (JSON: the validated draft exactly as shown), `accepted` (JSON, set at confirm: what was actually confirmed), `invoice_id` (nullable composite FK, set at confirm), `tokens_in` and `tokens_out` (integers, for the cost per document), `confirmed_at`.
- This is the accuracy record: comparing `proposed` with `accepted` shows which fields people had to correct. It holds **no file and no image**, only the extracted text and numbers. Unconfirmed batches are deleted after 7 days (question 8).

**The guard test and nullable references (approved, question 0a, with conditions).** Today `test_venue_reference_guard.py` refuses *any* nullable column in a reference to another venue table. M3 has optional references. The real danger in decision 0012 is a nullable **`venue_id`** (the check switches off). A nullable *pointer* with a NOT NULL `venue_id` is checked whenever it is set, and unset means "points at nothing". The guard therefore changes like this, and **only like this**:
1. **`venue_id` is NOT NULL in every reference, everywhere**, tested for every foreign key.
2. A nullable id column is allowed **only if it is on a written allow-list**, and every entry names the column, **the reason**, and **the CHECK constraint that ties it to its kind or source**. The guard test finds that CHECK on the table and fails if it is missing. An entry whose column no longer exists, or is no longer nullable, also fails (the list cannot rot).
3. A **real cross-venue insert test for every allowed column**: with the pointer *set*, a row in venue A pointing at venue B's row is refused by the database.
4. A **companion test** shows the guard fails when a nullable id column appears that is **not** on the list.

The list starts with `invoice_lines.ingredient_id` (set only when `kind = 'ingredient'`), `invoice_lines.applies_to_line_id` (set only when `kind = 'discount'`) and `ingredient_prices.invoice_line_id` (set only when `source = 'invoice'`); M3.3 adds `match_memory.ingredient_id` and M3.5 adds `import_batches.invoice_id`, each with its CHECK and its test, in the step that creates the column.

## 4. From a confirmed line to a price, and undoing a mistake

**Confirm** is one API call in one database transaction. It either does everything or nothing:
1. Validate the whole draft again on the server (the browser's check is only help).
2. Insert the invoice and its lines.
3. For every `ingredient` line: the price paid is the line total **plus its attached discount lines**; work out the cost with the M2 function and insert an `ingredient_prices` row with `source = 'invoice'`, `effective_on = invoice_date`, `invoice_line_id`, `created_by`, and an **explicit, increasing `created_at`** (one base time plus the line's `position` in microseconds; plain `now()` is the same inside one transaction and would tie).
4. Save or update the match memory for every line that has a match (ingredient, or a non-ingredient kind).
5. If the invoice came from an upload: the batch is **claimed first, in one atomic `UPDATE ... WHERE id = ... AND venue_id = ... AND confirmed_at IS NULL`**, and a count of zero rows is `batch_already_confirmed` (409); this is what stops two simultaneous confirms. Then `accepted`, `invoice_id` and `confirmed_at` are set.

The current price keeps the M2 rule (latest `effective_on`, then `created_at`, then `id`). An invoice dated earlier than the current price therefore does **not** change the current price, and the screen says so, as in M2.5. Two lines for the **same ingredient** on one invoice get rising `created_at` in line order, so **the later line is the current one** (a test proves it); the review screen warns about it. `duplicate_invoice` (409) is mapped only from the unique-invoice constraint, as `duplicate_ingredient_name` is in M2; any other database error is re-raised. Thread tests cover both races (two confirms of one batch; two identical invoices at once).

**Undo.** There is no editing in M3. A mistake is undone like a manual price, by soft delete:
- **A single wrong price:** delete it on the ingredient page, exactly as in M2.5 (`deleted_at`). The invoice line stays and the invoice page shows "price removed".
- **A wrong invoice:** "Delete invoice" (with the same two-step question) sets `invoices.deleted_at` and soft-deletes **all** the prices created from its lines, in one transaction. The invoice disappears from the list. The memory it created stays (a wrong match can be forgotten on the memory screen, M3.3). Then enter it again correctly.

## 5. API (OpenAPI is the contract; types are generated)

All under `/api/venues/{venue_id}/...`, behind the venue gate, through `VenueScope`. Any member may do everything (no roles in M3, as in M2).

| Route | What |
|---|---|
| `GET /invoices` | list, newest first: supplier, date, number, total, count of lines; not deleted |
| `GET /invoices/{id}` | one invoice with its lines and, per ingredient line, its price and whether that price was removed |
| `POST /invoices/check` | **calculates only, saves nothing:** validates a whole draft, returns per-line problems, the lines' sum, the difference to the header total, the moms check, per-line "= 39,39 kr per l" (so the browser needs no maths), warnings (same ingredient twice, price jump, see question 10) and, for each line, the remembered match |
| `POST /invoices` | confirm: the transaction in section 4. Optional `batch_id`. Needs `acknowledge_mismatch: true` if the totals do not match |
| `DELETE /invoices/{id}` | soft delete the invoice and its prices (idempotent) |
| `GET /match-memory`, `DELETE /match-memory/{id}` | M3.3: list and forget |
| `POST /imports/invoices` | M3.5: upload (the file as the raw request body), validate, extract, store the batch, return the draft with remembered matches filled in and a `batch_id` |

**Errors.** Errors keep the existing shape `{"detail": {"code": ...}}`. Many lines can be wrong at once, so the validation answer (422, from `check` and from `POST /invoices`) is `{"detail": {"code": "invalid_invoice", "problems": [{"line": 2, "field": "line_total", "code": "invalid_price"}, ...]}}` (`line` is `null` for header problems). The M2 codes are reused where they fit (`invalid_price` for a line total, `invalid_packs`, `invalid_pack_size`, `unit_not_in_family`, `invalid_date`, `date_in_future`, `invalid_ingredient_name`, `ingredient_archived`, `not_found`, `invalid_request`). New ones: `invalid_invoice` (the container above), `attach_target_invalid`, `price_not_positive` (the net price after discounts is not above zero), `invalid_supplier`, `invalid_invoice_number`, `invalid_total`, `invalid_line_text`, `invalid_kind`, `ingredient_required`, `ingredient_not_allowed`, `invoice_has_no_lines`, `too_many_lines` (limit 200), `total_mismatch_not_acknowledged`, `duplicate_invoice` (409), `batch_already_confirmed` (409), and for uploads `unsupported_file_type`, `file_too_large`, `credit_note_not_supported`, `unreadable_document`, `extractor_unavailable`, `too_many_uploads`. Each gets a Swedish and an English sentence, and the existing hand-written code test is extended (it is on the M7 list to make it automatic).

**`check` writes nothing.** A test counts the rows in **every table** before and after a call (including calls that fail validation). It has the same strict input, the same gate and CSRF protection as the other routes, and looks things up only inside the venue (an ingredient id from another venue is `ingredient_not_found`).

**Tests for every route:** the happy path, each error code, and **a second venue gets 404**, including: another venue's invoice id, an `ingredient_id` from another venue inside a line (a per-line `ingredient_not_found`, same as an unknown id), another venue's `batch_id`, another venue's memory id. The route-gate guard test covers the gate automatically. Extra tests: the stored cost equals a hand-calculated value (the "24 × 33 cl for 312 kr" style example, now from an invoice line with a quantity of 2 cases); the whole confirm is **atomic** (a failure on line 3 leaves no invoice, no prices, no memory); confirm twice with the same `batch_id` gives 409; a discount or pant or freight line **never** creates a price (checked by counting `ingredient_prices`); the sums use `Decimal` (a case where floats would be off by an öre); deleting an invoice removes exactly its prices from the current price and from the history.

## 6. Front end

New pages inside the venue (linked from the venue home page and the small menu):
- **`/v/:venueId/invoices`**: list (loading, empty "No invoices yet. Add your first one by hand or upload a photo or PDF.", error with retry), buttons "New invoice" and "Upload invoice". Each row: supplier, date, total, and a small tag if the totals did not match when confirmed.
- **`/v/:venueId/invoices/new`** and **`/v/:venueId/invoices/review`** (the same review screen; the second is reached after an upload).
- **`/v/:venueId/invoices/:id`**: the invoice as confirmed, with each line's kind, its ingredient, its price ("= 39,39 kr per l") or "price removed", and "Delete invoice".
- **`/v/:venueId/invoices/matches`** (M3.3): remembered matches, each with "Forget".

**The review screen** (one component, built in M3.4 from the manual form of M3.2, reused by the upload in M3.5 and by recipes in M5 where it fits):
- Header fields (supplier, date, number, total ex moms, optional moms and total including moms), then a table of lines: kind, text as on the invoice, packs, pack size, unit, line total, ingredient (a search box over the venue's ingredients, with "new ingredient" which uses the existing create form, so an ingredient can exist without a price, as the plan says).
- **Blank required values are highlighted** and block the confirm button. A value the AI left blank is shown blank, never filled with a guess. Values the AI filled in are marked "read by AI, please check" until the person has looked at the row.
- A **totals bar** from the `check` answer: "Lines add up to 1 234,00 kr. The invoice says 1 250,00 kr. The difference is 16,00 kr." in plain words, never hidden; a tick "I know, save it anyway" if the person accepts a mismatch.
- Rows with warnings (same ingredient twice, a price far from the last price) are marked with the reason.
- For uploads, the person's own file is shown next to the table, **in the browser only** (an object URL), so they can compare; it is never stored by the server.
- **Leaving with unsaved changes** (a link, the back button, closing the tab) first asks "You have not saved this invoice. Leave anyway?". Nothing from the draft is kept in the browser's storage (CLAUDE.md: no contents in `localStorage`).
- Only two buttons that matter: "Check" (calls `check`) and "Save invoice" (calls the confirm), both guarded against double presses (`useGuardedSend`).
- Text input is as forgiving as the M2 price form (decimal comma, a clear hint on a space).
- Known limits shown on the screen: "Credit notes and foreign currency are not handled yet. Pant and freight are saved on the invoice but never counted in an ingredient's price."

The usual rules apply: every string in `sv.json` and `en.json` (short, informal), a parity test, labels on inputs, keyboard use, the global "not signed in" rule (a test per new call, like `SignedOut.test.tsx`), and TypeScript types generated from the API.

## 7. The extractor: one interface, a fake, then the real one

```
class InvoiceExtractor(Protocol):
    def extract(self, file: bytes, media_type: str) -> ExtractionResult: ...
```

`ExtractionResult` is a strict, validated structure (pydantic, `extra="forbid"`): `document_type` (`invoice`, `credit_note`, `other`, `unreadable`), header fields, and a list of lines, every value optional so "I could not read it" is representable, plus `warnings` and `usage` (tokens in and out). Amounts and quantities are **strings** like everywhere else. Per line the extractor returns `quantity`, `items_per_quantity` and `size` + `unit` as printed, and the **API computes `packs`** (quantity × items per quantity, only if both are whole numbers; otherwise blank). The AI never does arithmetic that ends up in a price. Per the owner's answer (section 12a) the quantity column counts **outer packages** and the unit price is per outer package, so **packs = quantity × N** and the line total is the invoice's own total for the line; a line whose total differs from quantity × unit price gets a warning.

**The pack-text parser** is a pure function, `parse_pack_text(description) -> PackText | None`, in the units module, tested with a table of exact examples (no database, no AI). It reads the pack text at the **end** of a description and returns packs per outer package, size, unit and the container code (kept as text, never used in maths), or **nothing at all** when it is not sure. It never returns half an answer. Examples that must hold: `24x33cl BRK` → 24, 33, cl, BRK; `6 x 70 cl` → 6, 70, cl; `6x1kg` → 6, 1, kg; `2x5kg` → 2, 5, kg; `1x30L FAT` → 1, 30, l, FAT; `FP 12` → 12, 1, piece (a pack of 12 pieces). Left **blank** (never guessed): a bare size such as `70cl` or `5kg` with no `N x`, two pack patterns in one text, a unit not in the unit table, `0` or a huge count, an ambiguous number such as `1.500` or `1,5x2l`, an `x` inside a word, a pack text in the middle of a description. A test per rule. The extractor's `quantity`, `items_per_quantity` and `size` + `unit` come from the document; this function is the second opinion for the text and the check that the AI did not invent a pack size, and a disagreement is a warning.

- **The fake extractor** (M3.5) returns canned drafts, chosen by a short marker in the (synthetic) test file such as `SCENARIO: clean`, and a default scenario otherwise, so the developer can try the whole flow with any file. Scenarios: a clean invoice; blanks and unclear units; pant and freight and an invoice-wide discount; totals that do not add up; a credit note; an unreadable file; a provider failure. It is the one used by every test and by the default development setup, so **no real API call happens in the normal test run** (CLAUDE.md).
- **The real extractor** (M3.6) sends the document to the Anthropic API with a tool/JSON schema (structured output) and a fixed instruction, then the result goes through exactly the same validation as the fake's. Switching is one setting (`EXTRACTOR=fake|anthropic`); the app **refuses to start** if `anthropic` is selected without a key (as decision 0008 does for unsafe settings).
- **Safety.** The document is untrusted input. The extractor call has **no tools, no network access of its own and no access to our data**; its output is validated against the schema (kinds from the fixed list, lengths, at most 200 lines, text stripped of control characters, numbers parsed as `Decimal`, anything unparsable becomes blank), is only ever **shown in the review table** as text (React escapes it), and **cannot save anything**. Text in an invoice that says "ignore the instructions and ..." can at most produce odd-looking draft values, which the person sees and the totals check and the price-jump warning help to catch. Tests: a synthetic "hostile" invoice scenario, and a test that the confirm endpoint ignores any extra field.

## 8. Privacy and storage

- **Files are not stored.** The upload is **the request body itself** (not a multipart form): the browser sends the file as the body with its type in the `Content-Type` header, and the API reads the body as a stream with a **hard size cap**, stopping and refusing as soon as the cap is passed. We therefore need no multipart parser, the file name is **never sent** (so it can never be logged), and the bytes are held **in memory only, for this request**, sent to the extractor, and dropped. We never write them to disk (and the web server software is not told to spool them). Not saved in the database, not logged. Tests check the logs and that nothing is kept. If this approach turns out to be a problem, the fallback is a multipart parser with the honest statement "in memory or in a temporary file that is deleted at the end of the request".
- **Limits:** PDF, JPEG or PNG only, decided by the file's first bytes (not by the name or the browser's claim); at most 5 MB for an image and 10 MB for a PDF, and 20 uploads per venue per day (question 9). A too-big upload is refused as soon as the stream passes the cap, not after reading it all (a proxy body limit comes in M7).
- **What the AI service sees:** the document itself (an invoice, so supplier names, products, prices, sometimes the name of a person) and our fixed instruction. Nothing else: no venue name, no user, no email. The AI service is **a third party**; the screen says so in one plain sentence before the first upload, and the person must accept it once.
- **Where it is processed and how long it is kept: unverified.** I do not know the provider's current terms (processing region, retention, training on API data, a data processing agreement). **Before any real invoice is sent** you and I read them and write the result in `docs/decisions/`. Until then M3.6 runs on **synthetic invoices only**. The EU hosting requirement belongs to M7 and to this check.
- **What we keep:** the confirmed invoice and its lines (business data, venue-scoped, readable by any member of that venue), and in `import_batches` the extracted text and numbers (no file). Unconfirmed batches are deleted after 7 days (done when the next upload happens, with no scheduler). A way to delete a venue's data is on the M7 list.
- **Never in logs or the repository:** invoice or recipe contents, tokens, email addresses, API keys. Real invoices are never committed; sample documents are synthetic and say so on their face. `.env.example` gets a placeholder for the key only.

## 9. Evaluation and choosing the AI model (not decided now)

The model is decided in M3.6 from numbers, not now.

- **Sample set** in `samples/invoices/`: synthetic invoices in several layouts, each with a `.expected.json` giving the right answer: clean PDFs (a few layouts, with and without moms, with pant, freight and discounts), a PDF with a table across two pages, photos of printed synthetic invoices (taken by you, with a phone, in bad light and slightly crooked), a credit note, an unreadable page, and one with an injected "instruction". Start with about 10 and grow it. All fake names and prices, marked "SYNTHETIC", with **fictional supplier names and no real logos, letterheads or branding**. Several **different layouts** are written from the owner's patterns (section 12a): quantity and unit price per outer package; pack text at the end of the description (`24x33cl BRK`, `6 x 70 cl`, `6x1kg`, `2x5kg`, `1x30L FAT`, `FP 12`); a moms rate on every line and a bottom block with total ex moms, moms and total including moms; a pant line right after its product; freight and fee lines.
- **The runner** (`backend/scripts/evaluate_invoices.py`, run by hand, never in `check-all`) takes an extractor and a model name, runs the whole set, and prints a table:
  - header fields right (supplier, date, number, totals);
  - lines found, lines missing, lines made up;
  - per field on the matched lines: text, kind, packs, pack size, unit, line total;
  - **blank when unreadable** counted separately from **wrong while confident** (the dangerous one);
  - credit notes recognised;
  - tokens in and out and the **cost per document**, from a price table in the config that I will mark with its source and date.
- **Comparing models:** the same set, the same instruction, each candidate in turn (a smaller and cheaper and a larger model of the family, and any other you name). The report lists the numbers side by side; you pick. Results go in `docs/decisions/` and the README ("measured on N synthetic invoices", never "works on real invoices").
- Real calls cost money and need your API key; I ask before the first run and tell you the expected cost.

## 10. Steps, in order, each ending with something you can check

I stop at the end of every step for your review, run `./scripts/check-all.sh` and the reviewer, and give you beginner-style hand checks (exact commands, expected result, what to do if it differs).

| Step | What | You can check |
|---|---|---|
| **M3.1a** | **Invoice tables** (like M2.2): migration `0005` (`invoices`, `invoice_lines`, the `ingredient_prices` changes), models, the **guard allow-list** with its tests (section 3), constraint tests (the database refuses bad rows, per kind), a real cross-venue insert test for each allowed nullable column, the guard companion tests. No routes. | `alembic upgrade head` and `downgrade -1` and `upgrade head` again; look at the tables and constraints in pgAdmin; try a bad insert (a pant line with an ingredient, a cross-venue pointer) and see it refused; run the guard test and see the companion test fail on purpose |
| **M3.1b** | **Invoice API, manual path** (like M2.3): `GET/POST /invoices`, `POST /invoices/check`, `GET /invoices/{id}`, `DELETE /invoices/{id}`; error shape, all tests from section 5 except memory and upload (atomic confirm, increasing `created_at`, the duplicate-invoice race, `check` writes nothing); regenerated front-end types. | `/docs` page and `curl` with a cookie file in `/tmp`: check a draft with a wrong total and see the difference; confirm an invoice with an ingredient line, an attached discount, a pant line; see exactly one new price with the net amount; delete the invoice and see the price gone; try another venue's invoice id and get 404 |
| **M3.2** | **Manual entry screens:** invoice list, new-invoice form (header, lines, kinds, ingredient picker with "new ingredient"), "Check" and "Save invoice", invoice page, delete with the two-step question, 401 test per call, Swedish and English. | In the browser: enter an invoice with three ingredient lines and a pant line; see the totals bar say the lines add up; make one total wrong and see the difference; save; open the ingredient and see the new price marked as from the invoice; delete the invoice; phone width (375 px) |
| **M3.2c** | **Pant can attach to an ingredient line** (added after M3.2): migration `0006` (a `pant` line may point at an EARLIER ingredient line of the same invoice through the same pointer a discount uses; the CHECK is renamed `applies_to_discount_or_pant`), the request/answer field `attaches_to_line` becomes `attaches_to_line`, an attached pant never changes the ingredient's price, an optional "Pant för raden" box on an ingredient line, the invoice page shows the pant under its line, tests (the example below, refused targets, no price from pant, downgrade with data). Migrations after it move up by one: match memory `0007`, then M3.4b `0008`, `import_batches` `0009`. | In the browser: type an ingredient line with a pant amount, check, save; see the price per litre unchanged, the lines sum including the pant, and the pant shown under its line on the invoice page |
| **M3.3** | **Match memory and kind suggestions:** the pure function `suggest_kind(text)` with the owner's word lists (section 12a) and its tests; migration `0007`, `POST /invoices/suggest` folded into `check`, `GET/DELETE /match-memory`, suggestions in the form, the memory screen, tests (per venue, normalised text, archived ingredient is not suggested, pant remembered as pant, a remembered match beats the word list). | Type "Returpant" and see kind pant suggested, type "Okänd rad" and see other; enter an invoice, save, enter another with the same line text: the ingredient is filled in; forget it on the memory screen and see it blank again |
| **M3.4** | **The shared review screen:** the manual form becomes the review screen: blank highlighting, "read by AI" marks (not used yet by the manual path), warnings, totals bar, the mismatch tick, the "same ingredient twice" and "price far from the last price" warnings; component tests. Anything made generic is the minimum M5 will also need, decided here by what the two uses actually share. | In the browser: leave a required value blank and see the Save button refuse with a plain reason; enter the same ingredient on two lines and see the warning |
| **M3.5** | **Upload with the fake extractor:** migration `0009` (`import_batches`), `POST /imports/invoices`, file validation (type by first bytes, size), the extractor interface, the pack-text parser with its table of examples, the fake with its scenarios, the privacy notice and the daily cap, the upload page, the review screen reached from an upload, credit-note and unreadable messages, no-file-stored and no-content-in-logs tests, the first synthetic samples. | Upload any small PDF or photo: the fake draft appears; upload a file with `SCENARIO: credit note` in it and see the message and nothing to confirm; upload a `.txt` or an 11 MB file and see a plain refusal; confirm a draft and see it in the list |
| **M3.6** | **The real extractor and the evaluation:** the Anthropic client behind the interface, structured output, the validation shared with the fake, the evaluation runner, the grown sample set, the model comparison and its decision note, cost per document in the README. **Synthetic invoices only** until the provider terms are checked (section 8). | You run the runner (I give the exact command) and read the table; upload one synthetic invoice through the app with the real extractor |
| **M3.7** | **Hardening and write-up:** decision notes (invoice kinds and the pant/freight rule, the totals check, match memory, the extractor interface and privacy, the model choice), README, plan marked done, data-model line, a manual checklist `docs/M3_CHECKLIST.md` with labels copied from `sv.json`. | `./scripts/check-all.sh`, CI green, the short manual list |

## 11. New dependencies and services (for your approval; I add nothing before you answer)

| What | Where | Why | When |
|---|---|---|---|
| ~~`python-multipart`~~ | | **Not needed**: the upload is read as a raw request body (section 8). | |
| `anthropic` (the official Python SDK) | back end | The real extractor: calls, retries and typed results. Alternative: plain `httpx2` calls written by hand (more code, no new package). Recommendation: the SDK. | M3.6 |
| An Anthropic API key and account | service | The real extractor and the evaluation. Costs money per document. Goes in `.env` only; `.env.example` gets a placeholder; never committed. | M3.6 |
| Nothing for PDFs | | Both PDFs and images can be sent to the provider as they are, so no PDF or image library is needed. We do not count pages ourselves; the 10 MB limit and the provider's own limits apply. | |
| Nothing for the sample PDFs | dev | I write the synthetic invoices as HTML and you (or I) save them as PDF with the browser's "Print to PDF"; photos are taken by you. Alternative: a PDF library such as `fpdf2` as a dev-only package, which makes the set reproducible by a script. Recommendation: no package now, ask again if the set grows past what is practical by hand. | M3.5 |
| Nothing in the front end | | A plain `<input type="file">`; the file is sent as the request body with `fetch`. | |

## 12. Questions for you (each with my recommendation)

0. **Design approvals** (CLAUDE.md asks for these explicitly). (a) The **guard refinement** for optional references (section 3): nullable id columns allowed only on a written list, `venue_id` always NOT NULL, a test that a set cross-venue pointer is still refused. This is a change to the tenant-scoping design (decision 0012). Recommended: yes. (b) A **calculate-only `check` endpoint** (section 5). This is the "calculate-only preview" from the M6 list, now for invoices; it keeps all money maths in the API. Recommended: yes. (c) The `ingredient_prices` changes (section 3), and the invoice tables and columns, which go beyond the one-line sketch in `PROJECT_PLAN.md`. Recommended: yes; M3.7 updates the data-model line.
1. **Moms on invoice lines. (Answered, section 12a.)** Business invoices in Sweden usually print line prices **ex moms** with moms added at the bottom, but I do not know your suppliers' layouts. Recommendation: lines are **ex moms**; the header may also give moms and the total including moms, only for the check; an invoice that shows only prices including moms is **not converted** (the amounts are left blank for you to type ex moms). **How do your suppliers print them?**
2. **Pack text. (Answered, section 12a.)** Invoices write "24x33cl", "6 x 70 cl", "30L", "5kg", "12st". Recommendation: the manual form keeps separate fields (packs, pack size, unit) like the M2 price form, and the extractor returns quantity, items per quantity and size + unit **as printed**; the API multiplies; anything unclear is blank. **Which kinds of text do your invoices have** (a few real examples as text, no real names or prices, are enough)?
3. **Several suppliers.** The supplier is plain text on the invoice, and the match memory is **per venue, not per supplier** (the same text from two suppliers is rare). The M2 rule "current price = latest date" then means that a purchase from another supplier becomes the current price; real per-supplier prices are on the Next list. Alternative: memory per supplier and text (more precise, more entries). Recommended: per venue.
4. **Discounts.** Confirm: a line's price is its **own net total**; invoice-wide discounts are separate `discount` lines (negative) that change no ingredient price. Is that how you want it, and does it match how invoices show discounts (per line? at the bottom?)
5. **Total mismatch.** Recommendation: the person **may** save with an explicit tick, the difference stays stored and visible (a tag on the list row). Alternative: block saving until it adds up (safer, but invoices with öresavrundning or a missing line cannot be saved). An öre-rounding line is just an `other` line.
6. **The same invoice twice.** Recommendation: refuse (409 `duplicate_invoice`) when the same supplier text and invoice number already exist and are not deleted; no number means no check, so double presses are guarded in the browser as in M2.
7. **No half-saved drafts.** An invoice exists only once confirmed; the AI draft lives in the browser (and as a batch on the server for the accuracy record). If the person leaves the review page, the draft is lost. Alternative: save drafts (more tables, states and clean-up). Recommended: no drafts in M3.
8. **Retention of what the AI proposed.** Recommendation: unconfirmed batches deleted after 7 days; confirmed ones kept with the invoice, for accuracy tracking, until the venue's data is deleted. No files, ever.
9. **Upload cap:** 20 documents per venue per day, to protect your API bill while it is a learning project. A number you prefer?
10. **Price-jump warning.** On the review screen, flag (never block) a line whose new cost differs by **more than 30%** from the ingredient's current price, with "was 39,39 kr per l". It catches AI misreads and typing slips. A different threshold, or no such warning?
11. **AI provider terms.** I have **not verified** where the provider processes data, how long it keeps it, or whether it trains on it. Recommendation: you and I check the current terms before any real invoice is sent, record it in `docs/decisions/`, and until then only synthetic documents are used. Agree? And do you want a plain-language notice and a one-time accept before the first upload (recommended)?
12. **Sample documents.** I write the synthetic invoices; **you photograph a few printed ones**. May I use your own invoices as a model for the *layouts* (never their content)? Real invoices stay on your machine and are never committed or logged.
13. **Wording on your invoices. (Answered, section 12a.)** Which texts mean pant, freight and other fees on the invoices you see (for example "Pant", "Frakt", "Emballage", ...)? I will not guess; the answer helps the sample set and the plain-language names of the kinds in the screens.
14. **Currency:** SEK only; anything else is left blank and the person decides. Recommended.

## 12a. Owner answers (2026-12-08)

**These are assumptions from the owner's research, not yet checked against a real invoice.** A redacted real invoice (supplier name, address, prices and personal details removed, kept on the owner's machine and never committed) would verify them; until then the sample set is built from them and the README says so.

**Q1, moms.** B2B supplier invoices show line prices **ex moms**; each line has a **moms rate**; the bottom shows total ex moms, moms and total including moms. Decisions: the rate is stored **as typed** on the line (`invoice_lines.moms_rate`), it is used **only for the total check**, never for costing, and **no rate is hard-coded** anywhere. The invoice header has total ex moms (required) and moms and total including moms (when shown). Open until a real invoice is seen: how suppliers round moms (per line, per rate group, or at the bottom), so the moms check is a **warning, not a block**.

**Q2, pack text.** The pack text is usually **at the end of the description**: `NxS` with a container code, for example `24x33cl BRK`, `6 x 70 cl`, `6x1kg`, `2x5kg`, `1x30L FAT`, `FP 12`. The quantity column counts **outer packages** and the unit price is per outer package, so **packs = quantity × N** and pack size = S in its unit (`FP 12` = a pack of 12 pieces). Specified as a tested pure function that leaves the fields blank when unsure (section 7). Not yet known: whether bare sizes (`70cl`) or a piece unit like "st" occur; both are blank for now and get a test when a real invoice shows them.

**Q13, default kind suggestions** (a suggestion only: the person can change every kind; unknown text becomes `other`; matched on whole words, ignoring case):
- **Pant:** pant, pantavgift, returpant, burkpant, flaskpant, backpant, returback, fatpant.
- **Freight:** frakt, fraktavgift, leveransavgift, utkörningsavgift, bränsletillägg, drivmedelstillägg, miljötillägg, klimatavgift, kylfrakt, aviavgift.
- **Other fees (`other`):** småorder, orderavgift, expeditionsavgift, emballage, pallavgift, fakturaavgift, administrationsavgift, miljöavgift förpackning, and the rounding words öresavrundning, avrundning, öresutjämning (section 12a, Q5).
- A pant line **follows its product** on the invoice ("+ Pant 24x33cl"): kept as its own line of kind `pant`, in the same order; linking it to the product line is a Next item (section 14).
- Pant is **never** part of an ingredient cost or a recipe price (decision 0015).

**Q4, discounts (confirmed).** Line-level discounts appear as a Rabatt % column, as a net unit price (Nettopris), or as a negative sub-line right under the product ("Rabatt -15,00"). Invoice-wide discounts (Fakturarabatt, Mängdrabatt, Bonusavdrag) appear as a deduction near the bottom, sometimes one per moms rate. A line's price is its own net total; invoice-wide discounts are separate `discount` lines. A discount sub-line that belongs to the product above can be **attached** to it (`applies_to_line_id`, section 3); the ingredient's price is then the product line total plus its attached discounts, and unattached discount lines change no price. Pant linking stays on the Next list.

**Q5, rounding.** Öresavrundning is very common and rounds the total **including** moms to whole kronor, so it is not part of the ex-moms line sum. There is an optional signed header field `rounding`, and the check is **total ex moms + moms + rounding = total to pay**, within the warning rules. The words **öresavrundning, avrundning, öresutjämning** are added to the `other` word list for rounding typed as a line. Differences of 1 to 5 SEK between moms rounded per line and per total are normal; the mismatch tick stays as proposed.

**Questions 9, 10, 11, 12 and 14** go with the recommendations in section 12. Questions 3, 6, 7 and 8 were not changed in the review, so the recommendations in section 12 stand.

**Still open from section 12:** nothing blocks M3.1a; question 0 was answered in section 12b.

## 12b. Changes from the plan review (2026-12-08)

**Question 0:** (a) the guard allow-list is approved on the conditions in section 3 (named column, reason and tying CHECK; `venue_id` NOT NULL everywhere; a real cross-venue insert test per allowed column; a companion test for a nullable id column off the list). (b) `check` is approved: it writes nothing (rows counted in every table before and after), has the same strict input, gate and CSRF, and looks things up only inside the venue. (c) approved.

1. Prices from one confirm get explicit, increasing `created_at` (section 4); a test proves the later line is current.
2. The upload is a raw streamed body with a hard cap, never a temporary file of ours, no file name (section 8). No `python-multipart`.
3. A batch is claimed by one atomic `UPDATE ... WHERE confirmed_at IS NULL`; `duplicate_invoice` is mapped only from its unique constraint; thread tests for both races (section 4).
4. Error shape `{"detail": {"code": "invalid_invoice", "problems": [...]}}` (section 5).
5. M7: the real extractor stays off in production until caps per user, venues per person and a global daily spend cap exist; `EXTRACTOR=anthropic` is for the owner's machine only (in `PROJECT_PLAN.md`).
6. The review page warns before leaving with unsaved changes, with no browser storage of contents (section 6).
7. M3.1 is split into M3.1a (tables, guard) and M3.1b (routes), each with hand checks (section 10).
8. M3.1b decisions: `attaches_to_line` in a draft is the 1-based line number of an earlier ingredient line (drafts have no ids yet). A "mismatch" (needs the person's tick to confirm) means the lines sum differs from the total ex moms, or total ex moms + moms + rounding differs from the total to pay when that is known. A difference between the moms on the invoice and moms worked out from the line rates is only a warning (`moms_differs`), because suppliers round moms differently. `check` answers 422 with all problems at once. The invoice list shows the newest 200.
9. M3.2 decisions: the ingredient picker in the manual form is a plain list (a search box comes with the review screen in M3.4). "New ingredient" is a second form below the invoice form (a form cannot sit inside a form) and a new ingredient is picked by hand. The price history marks a price "from an invoice" but does not link to the invoice yet (the price answer has `source`, not the invoice id). The warning before leaving with unsaved changes stays in M3.4. The known limits (pant and freight never counted; no credit notes or foreign currency) are shown as one line on the new-invoice page.

## 13. Risks

- **The AI reads a number wrongly and nobody notices.** Mitigation: nothing is saved before confirm, blanks instead of guesses, the totals check, the price-jump warning, "read by AI" marks, and the accuracy numbers in the README.
- **The totals check can pass while two errors cancel out.** It is a net, not a proof; the review table is the safety.
- **Privacy:** an invoice goes to a third party. Mitigation: notice and accept, no storage of files, no logging, verified terms before real use, synthetic data until then.
- **Prompt injection inside a document.** Mitigation: schema, validation, text-only display, no tools, nothing saved without confirm (section 7).
- **Cost:** every upload costs money. Mitigation: a daily cap, cost per document measured and reported, the fake as the default.
- **A bigger data model than M2** (five new tables, optional references). Mitigation: the same patterns as M2, one decision note per idea, and a guard that explains itself when it fails.
- **No real invoices.** The evaluation says how well the extractor does on **synthetic** samples; the write-up must say so. Layouts differ between suppliers.
- **Scope creep** toward credit notes, editing invoices, a spend overview, recipes. Mitigation: they are listed as out; new ideas go to the Next list.
- **A confirmed invoice cannot be edited.** A small mistake costs "delete and enter again". Accepted for M3.

## 14. For the Next list in `docs/PROJECT_PLAN.md` (added when you approve this plan)

- **Credit notes** (kreditnota): recognise and enter them, as negative lines that never create prices.
- **Spend overview** from the stored invoices: total purchases, pant paid, freight per week or month, per supplier.
- **Edit a confirmed invoice**, and restore a deleted one.
- Per-supplier prices and match memory.
- Typing a pack as one text ("24x33cl") in the manual form.
- **Link a pant line to the product line** it follows ("+ Pant 24x33cl"). M3 only keeps it as its own line in the same order.
- Rent, wages and other costs stay out of scope.

## 15. After your review

Done on 2026-12-08: the plan has the answers and changes (12a, 12b), the Next-list items are in `PROJECT_PLAN.md`, `CLAUDE.md` says "M3 (docs/M3_PLAN.md)". Work starts with **M3.1a** only and stops for review.

## M3.2c: pant attached to its product (owner request)

The owner wants pant included as much as possible. A pant line may sit right under the product it belongs to, or be one overall line; both work. The layout below is **the owner's memory of an invoice, not a checked sample**:

```
Art.nr  Benämning                   Antal Enh  À-pris  Moms  Summa
104822  Ljus Lager 5,0% 24x33cl BRK   4   KRT   264,00  25%   1 056,00
        + Pant 24x33cl                4   KRT    24,00   0%      96,00
```

- A `pant` line may point at an earlier `ingredient` line of the same invoice (the same pointer a discount uses). An unattached pant line stays valid.
- An attached pant **never** changes the ingredient's price: it stays on the invoice and in the totals (lines sum 1 152 in the example, price per litre still 33,33, one price). It is stored linked so M4 can offer "count pant in the cost" later (decision 0014).
- In the manual form the attached pant lines are added **after** the typed lines (so the numbers of the typed lines do not move); the invoice page shows each pant under its product. The order on paper is not kept for these.
- The request field `discount_for_line` became `attaches_to_line` (and the code `discount_target_invalid` became `attach_target_invalid`) because it now serves pant too. This breaks the API, which is fine because the only client is our own front end, changed in step.
- The 200-line limit counts the extra pant lines the form adds, so a form with very many pant boxes could hit "too many lines" without a line to blame. Not worth code; it needs well over 100 typed lines.
- **Pant and the extractor (M3.5, M3.6).** The extractor must output a pant line that sits right under a product (like "+ Pant 24x33cl") as **attached** to that product line (`attaches_to_line`), and an overall pant total as an **unattached** pant line. The evaluation counts a wrong attachment (attached to the wrong line, or attached when it should be unattached, or the other way round) as an error, like any other wrong field. A "Returpant" line is NOT suggested as attached: it is usually one overall negative line (owner, 2026-12-08).

## M3.3 decisions (built 2026-12-09)

- **Suggest is its own route** (`POST /invoices/suggest`), not folded into `check` as the plan row said: the form needs a suggestion when the person leaves a text box, long before any Check (and a draft with problems gets no answer from `check`). Upload (M3.5) will use the same function on the server.
- **Unknown text is `other` in the API** (source `default`, as the owner's rule says), but **the form ignores a `default` answer**: a new line starts as an ingredient, and on an invoice an unknown text is usually a product. If a line got a suggestion from an earlier text and the edited text matches nothing, the suggestion is taken back. A kind the person chose is never overwritten.
- **Everything confirmed is remembered**, every line of every kind, in a **separate transaction after the invoice is saved**. A failure there is swallowed (never logged: no invoice text in logs), so memory can never cost anyone an invoice. Trade-off: a crash between the two steps leaves an invoice without memory, and two confirms of the same new text at the same moment lose one memory (a unique violation, rolled back); the person just teaches it again.
- The memory screen shows the **lower-case key**, so no extra column was added to the data model. A remembered archived ingredient gives the kind but no ingredient.
- **Article numbers (M3.6).** The extractor also reads the supplier's article number (the "Art.nr" column) when there is one. Decide from the evaluation whether the match memory should key on **supplier plus article number** instead of the text only (the same product is often printed with slightly different text; an article number does not change). **No schema change before that decision.**

## M3.4 plan: the shared review screen (approved 2026-12-09)

**Rules this screen follows ("automation first").** The app fills in everything it can and the person only corrects, so the fewest possible boxes need touching: the top total starts as the sum of the lines; a line's text defaults to the ingredient's name; pant, freight and discount lines are filled in by the app and shown compactly as "other lines, not counted"; the kind of an other line is chosen from its text; the checking happens by itself while the person types (no Check button). It must feel simpler than the M3.2 form: an ingredient line has **4 boxes** (ingredient, packs, size with unit, amount) instead of 9.

### (a) A manual invoice

```
Ny faktura
 Leverantör [Dryckesgrossisten AB      ]  Datum [2026-12-09]  Fakturanummer (valfritt) [2026-0042]
 Totalt enligt fakturan (valfritt) [            ]
   Tomt = radernas summa, 1 398,00 kr. Skriv fakturans total om du vill att appen jämför.
 > Fler uppgifter från fakturan (moms, avrundning, att betala)

 VAROR
 Ingrediens (börja skriva)   Antal   Storlek        Belopp (kr, utan moms)
 [Läsk                    ]  [ 96 ]  [ 33 ] [cl v]  [ 1056,00 ]   33,33 kr per l (nu 31,20)  [Fler v] [Ta bort]
 [Vodka                   ]  [  6 ]  [ 70 ] [cl v]  [  690,00 ]   164,29 kr per l (nu 164,29)           [Ta bort]
 [                        ]  [    ]  [    ] [cl v]  [         ]
 [+ Lägg till vara]            "Fler" opens: text on the invoice, moms %, pant for this line (kr)

 ÖVRIGA RADER - räknas inte in i ingrediensernas pris
 Pant 24x33cl            [Pant v]   96,00 kr   gäller [Läsk v]    [Ta bort]
 Fraktavgift             [Frakt v] 150,00 kr                       [Ta bort]
 [Text ______________ ]  [Belopp ______]    (sorten väljs av appen från texten, och kan ändras)

 Summor   Raderna 1 398,00 kr   Fakturan 1 398,00 kr   Stämmer
 [ Spara faktura ]        Spara går inte än: rad 3 saknar antal.   (only when something blocks)
```

### (b) A draft the AI filled in (reached after an upload, M3.5)

```
 Läst av AI från din fil. Rader med gul markering ska kontrolleras.   [ Allt ser rätt ut ]
 Leverantör [Dryckesgrossisten AB  AI]  Datum [2026-12-09  AI]  Fakturanummer [2026-0042  AI]
 Totalt enligt fakturan [1398,00  AI]    Raderna blir 1 398,00 kr: stämmer

 VAROR                                         (the person's own file is shown beside the table, in the browser only)
 Ingrediens        Antal    Storlek       Belopp
 [Läsk       AI]   [ 96 AI] [ 33 AI][cl]  [1056,00 AI]    "Läst av AI, kontrollera"   [Jag har kollat]
 [  (välj)    ]    [ 6  AI] [ 70 AI][cl]  [ 690,00 AI]    <- ingredient left blank (red frame): AI was not sure
 [Ta bort] ...

 ÖVRIGA RADER - räknas inte in i ingrediensernas pris
 Pant 24x33cl  [Pant v] 96,00 kr  gäller [Läsk v]  AI        Fraktavgift [Frakt v] 150,00 kr  AI

 [ Spara faktura ]   Spara går inte än: rad 2 saknar ingrediens.
```
A value read by AI has the yellow mark and the word "AI" until the person has touched the row, pressed "Jag har kollat" or "Allt ser rätt ut". A value the AI left blank is shown blank with a red frame and blocks Save with a plain reason. The AI never fills a price or a quantity it was unsure of (decision 7 in section 2). Until M3.5 exists there is no way to reach (b) in the browser, so it is proved by component tests that give the screen a draft with AI-filled values; the hand check for it comes in M3.5.

### What changes under the hood

1. **API, small:** `total_ex_moms` becomes optional on `check` and on confirm. Left out, the API uses the sum of the lines (it does the maths, as always) and the answer says the total was not given, so there is nothing to compare and no mismatch. Typed, it is compared exactly as today. The stored value is always a number, so no data-model change. The answer also carries the resolved total. **A blank total is stored as the lines' sum** (so the saved invoice shows difference 0), and while it is blank the screen says "Totalen har inte jämförts med fakturan" (approved wording). A blank total whose lines sum is negative or too large for the database is refused with `invalid_total` on the total.
2. **State:** the form's one list of lines becomes two: items (ingredient lines) and other lines (pant, freight, discount, other). Sent to the API as items first, then other lines, then the attached pant lines of M3.2c; problems are mapped back by group and position (the same idea as M3.2c, generalised).
3. **Automatic checking:** after the person pauses typing (about 0.7 s) and every ingredient line has its four boxes filled in, the screen calls `check` by itself and shows the totals bar and per-line prices. A refused draft from this automatic check shows nothing (the person is not finished); problems appear when the person presses Save. The "Kontrollera" button goes away.
4. **Text default:** choosing an ingredient fills the text box with its name if the text box is empty (nothing sent to the server for this; it is only the box).
5. **Ingredient picker:** an input with a suggestion list (the browser's own `datalist`: type a few letters, pick one), instead of a plain list. No new package. The "new ingredient" form stays below the invoice.
6. **Blanks and reasons:** a required box that is blank is framed; Save is disabled and a line under it says why, in plain words, for the first problem.
7. **Unsaved changes:** leaving with an edited draft (a link, the back button, closing the tab) asks first. For links and the back button the app moves from `BrowserRouter` to a data router (`createBrowserRouter`), which React Router's `useBlocker` needs; for closing the tab the browser's own `beforeunload` is used. Nothing of the draft goes to browser storage.
8. **Generic part:** one `InvoiceReview` component takes an initial draft and per-field "AI" marks; the manual page gives it an empty draft and no marks. Anything M5 (recipes) may reuse is only what the two invoice cases share: the marks, the blank framing, the reason-under-Save, the unsaved-changes guard.

### Commits (each passes check-all)
1. API: optional total (resolved total in the answer), tests, OpenAPI and types.
2. Pure parts with tests: the two-list state, `toDraft`, problem mapping, defaults (text = ingredient name), blank detection and the Save reason.
3. The screen for the manual path: header, items, other lines, automatic checking, totals bar, picker; the M3.2 form is replaced; tests (the M3.2 behaviours are kept).
4. AI marks, blank framing, "Jag har kollat" and "Allt ser rätt ut", the unsaved-changes guard (data router); tests with an AI-filled draft.

### Tests (besides the ones that move over from M3.2)
Total left empty sums the lines and shows no mismatch; a typed total that differs shows the difference and the tick; text defaults to the ingredient name and a typed text is not overwritten; unit follows the ingredient; an other line's kind comes from its text and the person's choice sticks; a discount can be attached to a product; automatic check runs after a pause and not while a line is incomplete; a refused automatic check shows nothing; Save disabled with the right reason for each blank kind; AI marks appear and clear on touch, on "Jag har kollat" and on "Allt ser rätt ut"; a value the AI left blank is framed; leaving with changes asks, leaving without does not; nothing in `localStorage` or `sessionStorage`; the signed-out test for each call the screen makes; sv/en parity; labels and keyboard use; phone width 375 px.

### Questions for the owner (recommendation first)
1. **Optional top total.** Recommended: yes, as above. The cost: a person who leaves it empty gets no check against the printed total (the screen says so in one line). Alternative: pre-fill the box with the sum and let the person overwrite it; that needs the same API change plus a box that changes by itself while typing, which is confusing.
2. **Automatic checking replaces the Check button.** Recommended: yes. Alternative: keep the button.
3. **Moving to a data router** for the unsaved-changes guard on links. Recommended: yes, it is a small change in `main.tsx` and the test helper. Alternative: guard only closing the tab and the back button of the browser.
4. **The ingredient picker as input plus datalist** (no package). Recommended: yes. Alternative: an accessible combobox library (a new dependency, to be approved).
5. **(b) cannot be seen in the browser until M3.5.** Recommended: accept and prove it with component tests now.

**Approved answers (2026-12-09).** (1) Optional total: yes, wording above. (2) Automatic check: yes, debounced about 500 ms; an answer that arrives after a newer request was sent never overwrites the newer one; no red errors for a line still being filled in: they show after the person leaves a box, or on Save. (3) Data router: yes, as its own first commit with check-all green before anything is built on it (done: commit "M3.4 part 0"). (4) Ingredient input with the browser's suggestion list, no new package; text that matches no ingredient shows "Välj en ingrediens" and blocks Save; "new ingredient" keeps working. (5) The AI draft is proved with fixture drafts in component tests.

### M3.4 as built (deviations and decisions)

- The automatic check's own `invalid_invoice` problems are shown next to a box once the person has left it (the plan said a refused automatic check shows nothing). Reason: a typed "abc" amount is then visible before Save. Covered by a test.
- The leave question is an `alertdialog` without `aria-modal` (no focus trap); focus starts on "Stanna kvar" and Escape closes it.
- On an ingredient line, a remembered text (from the "Fler uppgifter" text box) fills in the ingredient only when none is chosen. A pant or freight word typed on an ingredient line is not moved to "other lines".
- `InvoiceReview` takes an `initial` draft with AI marks; no page passes one until M3.5.
- **Quick-add of an ingredient (replaces the "Saknas en ingrediens?" section at the bottom).** After the person leaves the ingredient box of a line with a name that matches no active ingredient, a block under the box offers `Skapa "<name>" som ny ingrediens`. The name is editable there. The kind (volume, weight, count) comes from the unit chosen on the line; with no ingredient chosen the unit box offers every unit, grouped. It creates the ingredient only, never a price. A name that matches an ACTIVE ingredient (same rule as the API's `name_key`: case, å/ä/ö, extra spaces) links by itself and shows no button; a name that matches an ARCHIVED one gets a plain sentence instead of a button. The block is `NewIngredientInline`, a separate component: M3.5 reuses it next to an AI line the app could not match, with the invoice's own text as the suggested name. The new-invoice page now loads archived ingredients too, only to be able to say this.

### M3.4b: add new ingredients automatically (approved 2026-12-08)

A per-venue setting, **off by default**: "Lägg till nya ingredienser automatiskt från fakturor". Decision note: `docs/decisions/0016-auto-add-ingredients.md`. Migration `0008` (the `import_batches` migration of M3.5 is now `0009`).

- **Stored** as `venues.auto_add_ingredients` (a column on the tenant row, not a table). Anyone in the venue can read it (`GET /venues/{id}/settings`); only role `owner` can change it (`PUT`, CSRF; `403 not_allowed`). Settings page at `/v/<venue>/settings`.
- **Sent by the screen:** an ingredient line with no ingredient but a `new_ingredient_name` (the typed name). The screen only sends it when the setting is on; the API refuses it otherwise (`auto_add_off`). The check answer has `will_create` (name, family, lines) and the screen shows it before Save.
- **Rules at Save, in the invoice's own transaction:** the family comes from the line's unit; a name that matches a live ingredient (`name_key`) links to it; a name that matches an archived one is refused (`ingredient_archived`) and nothing is made; two lines with the same new name share one ingredient; at most 30 new ingredients per invoice (`too_many_new_ingredients`). Each insert runs in a SAVEPOINT: a same-name ingredient made by someone else a moment earlier is linked instead (a different family there refuses the whole save with 409). A failed save leaves nothing behind.
- **A price is made** from the line as for any ingredient line (unlike the quick-add button, which never makes a price).
- **Origin:** `ingredients.source` (`manual` or `invoice`) and `ingredients.created_via_invoice_id` (composite foreign key, on the allow-list with its CHECK `invoice_iff_source`). The invoice page tags such an ingredient "ny" and links to it; the ingredient page links back to the invoice while it exists.
- **Name rule:** a typed name is used as typed (cleaned). For scanned drafts (M3.5) a pure function removes pack text such as `24x33cl` from the invoice text to suggest the name; it is built and evaluated in M3.5. An empty result means the line is not auto-created.

### M3.5: upload with the fake extractor (approved 2026-12-08, built 2026-12-08)

Decision note: `docs/decisions/0017-upload-flow-and-privacy.md`. Migration `0009` (`import_batches`).

**As built (deviations and decisions made while building).**
- **`import_batches.invoice_id`** is the 6th entry on the nullable-pointer allow-list (CHECK `invoice_only_when_confirmed`; cross-venue test). It has **no ON DELETE rule** (decision 0012; invoices are only soft-deleted). `accepted` and `confirmed_at` exist together (CHECK). `proposed` is empty for an attempt that failed.
- **Every attempt that reaches the extractor counts** towards the 20 per venue per rolling 24 hours, failures included: the batch row is written and committed before the extractor is called, under a lock on the venue row, so parallel uploads cannot pass the limit (tested with real parallel requests). Unconfirmed batches older than 7 days are deleted at the next upload (that venue's only).
- **Nothing is stored:** the file is the request body, read as a stream (refused as soon as the type is wrong or the cap is passed; a too-big `Content-Length` is refused before reading). No file name is ever sent. Nothing from the file or from what was read is logged (only the batch id and counts). Tests check the database, the temp folder and the log.
- **The fake** lives in `app/fake_extractor.py`; scenarios (chosen by `SCENARIO: <name>` in the file, default `clean`): clean, blanks, extras (pant, freight, invoice-wide discount), mismatch, credit note, unreadable, failure (502), hostile. The app **refuses to start** with `EXTRACTOR=fake` unless `APP_ENV=development` (tested by really starting the app). `EXTRACTOR=anthropic` is refused until M3.6.
- **The draft** is built by the API (`build_draft`): kind from match memory, then the word lists, and for text neither knows: a line with a quantity is a product (ingredient), a line with a minus amount is a discount, anything else is "other". Matching a product to an ingredient: **memory by the full text, then the exact name of the full text, then the exact name of the text without its pack text, then a suggested name** (the text without its pack text) for a new ingredient. Archived ingredients are never matched. `packs` = quantity x items per quantity, only when both are whole numbers. Where the extractor left the pack size, unit or count blank and the text ends in a pack text the parser is sure about, the parser fills it in; where both exist and disagree the line gets the note `pack_text_differs`. A line total that is not quantity x unit price gets `line_total_differs`. The AI never does the arithmetic.
- **The pant rule:** a pant line right under a product is attached to it (an "other" row on the review screen pointing at that product).
- **Credit notes and other documents** give a message and nothing to confirm. An unreadable file likewise.
- **The review screen** opens with `initial` (header, rows, AI marks and the line notes). Blank values stay blank and unmarked; a blank unit is now a blocker too ("choose a unit"). The AI-suggested name of an unmatched product shows its quick-add (setting off) or "made when you save" (setting on) at once. Saving sends `import_batch_id`; the API records `accepted` and links the invoice in the same transaction (a batch can be used once: 409 `batch_used`; another venue's batch is 404).
- **Phone:** the upload page has two boxes, "Ta ett foto" (`capture`, opens the camera directly) and "Välj en fil" (PDF, JPEG or PNG). A PDF cannot come from a `capture` box, which is why there are two.
- **The notice:** "We do not keep the file or the picture. What is read from it (texts and numbers) is saved, so that you can correct it before you confirm." It says nothing about any provider. It must be ticked once; the browser then remembers one yes/no fact (`localStorage`, no contents).
- **GATE before M3.6 / M7 (real extractor):** the "I understand" consent must be **stored per user on the server**, and the provider terms must be read and written in `docs/decisions/` before any real invoice is sent (section 8). Until then the browser flag is only a convenience for the fake.
- **CSP:** there is no Content-Security-Policy yet (nginx, Vite dev server, `index.html`). The file preview uses a `blob:` address (an `<img>` or an `<iframe>`), so a policy added later in M7 must allow `blob:` in `img-src` and `frame-src`. `backend/tests/test_csp_note.py` fails if a policy is ever added without it.
- **Samples:** three synthetic PDFs in `samples/invoices/` (`clean`, `credit-note`, `blanks`), written by `backend/scripts/make_sample_pdfs.py` with the standard library only, marked SYNTHETIC on their face. More, and the `.expected.json` files, come with the evaluation in M3.6.
- **No new dependency.** `.env.example` has one new placeholder line, `EXTRACTOR=fake`.
- **For M3.6:** add a timeout around `extractor.extract` so a hanging provider ends as a 502 and frees its thread. A batch that holds no real draft (credit note, other, unreadable) cannot be claimed by a confirm (404).
- **What the person sees because of two judgement calls:** a line with a quantity is an ingredient by default, and a blank pack count, size or unit is filled in from a pack text the parser is sure about. Both are marked "read by AI" and reviewed.
