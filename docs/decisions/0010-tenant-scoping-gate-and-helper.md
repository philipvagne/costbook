# 0010: Tenant isolation with a gate, a scoped helper and guard tests

**Context:** One venue must never see another's data (CLAUDE.md). Business tables do not exist yet (ingredients start in M2), but every later milestone will build on whatever M1.3 sets up.

**Choice:** three layers, all in application code.

1. **The gate** (`venue_scope` in `app/api/venue_gate.py`): every route under `/api/venues/{venue_id}/...` depends on it. Not signed in gives 401. Signed in but not a member gives **404**, the same answer as for a venue that does not exist (a 403 would reveal that the venue exists).
2. **The scoped helper** (`VenueScope` in `app/tenancy.py`): the gate hands routes a `VenueScope` instead of the database session. Its `get`, `list_rows` and `add` always add the venue, and refuse tables that do not inherit the `VenueOwned` marker. Every business table inherits `VenueOwned`, which gives it its `venue_id`.
3. **Guard tests:** a table with a `venue_id` that is not `VenueOwned` fails a test (`memberships` is the one named exception, since it is how access is decided); and a test tries every route the API lists under `/api/venues/{venue_id}/...` as a signed-out person (must be 401) and as a signed-in outsider (must be 404). A new route that forgets the gate fails it automatically. Both guards are shown to be able to fail.

**Why:** "remember to add a WHERE" does not survive a year of changes; here the safe way is the only easy way, and forgetting is caught by CI. Trade-offs: routes cannot run arbitrary queries on venue tables without going around the helper on purpose (visible in review), and the helper has only the methods M1.3 needs; more are added when a milestone needs them.

**Not done (candidate for M7):** PostgreSQL row-level security as a second safety net, see `0006`.
