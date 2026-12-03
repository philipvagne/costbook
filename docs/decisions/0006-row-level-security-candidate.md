# 0006: Postgres row-level security is a candidate hardening step (M7), not built in M1

**Context:** One venue must never see another's data. In M1 this is enforced in application code: a membership gate that answers 404, and a scoped helper that adds `venue_id` to every query, plus tests that fail if a route or table skips them.

**Choice:** Do not use PostgreSQL row-level security (RLS) now. Record it as a candidate extra safety net to consider at M7 (deployment).

**Why:** RLS makes the database itself refuse cross-venue rows even if application code is wrong, which is stronger. But it needs a per-request database setting, a database role that is not allowed to bypass the rules, and careful testing, and it is harder to explain and debug for someone new to it. The application-level helper plus guard tests is enough for M1 to M6. Revisit before real users: if added, it would sit *under* the existing helper, not replace it.
