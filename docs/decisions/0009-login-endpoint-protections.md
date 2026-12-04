# 0009: How the login endpoints are protected (PROPOSED: needs the developer's approval)

**Context:** `POST /api/auth/email/request` and `/email/verify` are used before a session exists, so they cannot use a CSRF token. The M1 plan (section 3) says they "check the Origin header instead" but not what happens in the edge cases, and the email rate limits have side effects worth writing down.

**Choices made in M1.2:**

1. **Origin check.** A browser always sends an `Origin` header on a cross-site POST, so a forged request from another website is refused (403 `origin_not_allowed`). A request with **no** `Origin` header is allowed: it cannot come from a browser's cross-site request, and tools such as curl and the automated tests send none. `Origin: null` is refused.
2. **Extra development origins.** Only when `APP_ENV=development`, `http://localhost:8000` and `http://127.0.0.1:8000` are also allowed, so the API's own `/docs` page can be used for trying things by hand. In production only `APP_BASE_URL` is allowed (tested).
3. **One rate limit: 5 links per email address per hour**, counting only links that were created. A refused request is answered exactly like a successful one (202), so the form reveals nothing. The check is "count, then insert", which is not atomic, so parallel requests can overshoot the limit by a few. That is accepted.
4. **No global limit.** An earlier version also capped all emails together at 100 per hour. It was removed (2026-12-04): it is a denial-of-service risk, because one script could use up the whole cap and lock every user out of email login. The real fix against mass-mailing is a per-IP limit at the reverse proxy (M7).
5. **Side effect, accepted for now:** the per-email limit can still be used to lock out one person. Anyone can send 5 requests for a victim's address and stop that person getting a link for an hour. Until the per-IP limit exists this is temporary and only affects email-link login (Google sign-in, from M1.6, is not affected).
6. **Send failures (M7):** with a real email service, a failed send would return a 500 instead of the neutral 202. That does not reveal whether an address has an account (it fails the same for any address) but the front end must show a friendly "try again" message. The console sender cannot fail.

**Why:** these are the simplest rules that block cross-site forgery and stop mail-bombing without adding a library. They are security design choices, so they are written down for the developer to approve or change.
