# 0016: Adding new ingredients automatically from invoices

**Context:** A venue that buys many products meets many names that are not yet ingredients. Making each one by hand (the quick-add button) is slow, but making ingredients without being asked can fill the list with junk from typos.

**Choice (developer approved, 2026-12-08):**
1. A **per-venue setting**, off by default, stored as a column on `venues` (`auto_add_ingredients`). One setting does not justify a settings table. Only an owner can change it (the role check is one function, so a later role cannot change it by accident).
2. The **screen sends the name** (`new_ingredient_name` on an ingredient line with no ingredient). The name the person sees is exactly the one made, and the API stays free of guessing. The check answer lists what Save will create.
3. The ingredients are made **inside the invoice's own transaction**, each in a SAVEPOINT. The unique name index decides races; the loser links to the ingredient that is there (same family) or the whole save is refused (409). Nothing is left behind when a save fails.
4. An existing live name is linked, never duplicated. An archived name is refused, never recreated. At most 30 new ingredients per invoice.
5. The ingredient remembers where it came from: `source` (`manual` or `invoice`) and `created_via_invoice_id`, a composite foreign key (decision 0012) with a CHECK that ties the two together. The invoice page tags it "ny".

**Why:** Off by default keeps the old, careful behaviour. A savepoint means a lost race does not poison the transaction. A stored origin lets the person find and archive a typo afterwards.

**Trade-offs:** a typo makes a junk ingredient (visible with "ny", archivable). The name rule is written twice (Python `name_key`, TypeScript `nameKey`), with the API as the judge. `ingredients` now points at `invoices`, so deleting a venue relies on one statement removing every row (tested).

**Later:** for scanned drafts (M3.5) the suggested name has pack text such as `24x33cl` removed; that function is built and evaluated there.

**Note on `created_here`:** the invoice answer marks an ingredient with `created_here` (this invoice made it) so the invoice page can show "ny". The match-memory list shares the same ingredient shape, so there the field is always false and means nothing; a separate shape was not worth a second type.
