# M1 plan: login and venues

Status: **approved 2026-12-03** (with the decisions in section 10). Work proceeds one sub-step at a time, with a stop for review after each.
Source: `docs/PROJECT_PLAN.md` (M1 row and "Login options") and `CLAUDE.md` (security rules).

**M1 is done when** (from the plan): Google sign-in and email link both work, accounts with the same email merge, the venue-scoping helper exists, and the isolation tests pass. I add: CI is green, every new screen has Swedish and English text with loading, empty and error states, and no login token is ever stored in JavaScript-readable storage.

---

## 1. Data model

All new tables get an Alembic migration (one migration per step, numbered `0002`, `0003`, ...). Times are stored as `timestamptz` (UTC). IDs are **UUIDs** (see open question 1).

| Table              | Columns (main ones)                                                                                                                                  | What it is for                                                                                                                                                                            |
| ------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `users`            | `id`, `email` (unique, stored lowercase), `name` (nullable), `created_at`                                                                            | One row per person. The email is always a **verified** email, because a user row is only created after the person proved they own it (Google says so, or they clicked a link we emailed). |
| `login_identities` | `id`, `user_id`, `provider` (`google`), `subject` (Google's stable id for the person, called `sub`), `created_at`; unique on (`provider`, `subject`) | Remembers "this Google account is this user". Only Google needs a row. Email-link login needs nothing extra, because the email is already on `users`.                                     |
| `login_tokens`     | `id`, `email`, `token_hash`, `created_at`, `expires_at`, `used_at`                                                                                   | The one-time email links. **Only a hash of the token is stored**, never the token itself.                                                                                                 |
| `sessions`         | `id`, `token_hash`, `csrf_token`, `user_id`, `created_at`, `expires_at`                                                                              | Server-side sessions: "this browser is signed in as this user". Details in section 3.                                                                                                     |
| `venues`           | `id`, `name`, `created_at`                                                                                                                           | A bar, café, bakery. This is the "tenant" everything else will hang on.                                                                                                                   |
| `memberships`      | `id`, `user_id`, `venue_id`, `role`, `created_at`; unique on (`user_id`, `venue_id`)                                                                 | Who may use which venue. A user can in principle belong to several venues, and a venue to several users.                                                                                  |

Choices explained:

- **Why a separate `memberships` table instead of `users.venue_id`?** It costs one extra table and means we never have to redo the model when a second staff member or a second venue shows up. The plan's "each user belongs to a venue" is simply "each user has one membership" in the M1 screens.
- **Why store the email only once, on `users`?** "The same verified email is the same account" (CLAUDE.md). One unique column enforces that rule in the database itself, so no code path can create two accounts for one email.
- **`role`**: a plain text column (not a database enum, so adding a role later needs no migration). M1 only creates `owner`. Candidate roles for later, **not built now**: `owner`; `manager`; `staff` (sees recipes and costs, not supplier prices); `accountant` (read-only invoices). Each will need its own rules about what it may see, decided when invites are built.
- **Business tables do not exist yet** (ingredients start in M2). They will all carry `venue_id`, as CLAUDE.md requires.

`users`, `login_identities`, `login_tokens` and `sessions` do **not** carry `venue_id` (the plan's rule: "every table except users, identities and tokens"). `sessions` is the same kind of table as those.

## 2. Login methods

### 2a. Email link (built first: needs no outside setup)

1. The user types their email on the login page. The page calls `POST /api/auth/email/request`.
2. The API creates a random token (32 random bytes, URL-safe) and stores only its **SHA-256 hash** with an expiry of **15 minutes**. It sends the link `.../login/verify?token=...` by email.
3. **The API always answers the same thing** ("if the address is valid, a link is on its way"), whether or not the address is known, so nobody can use the form to find out who has an account. (Accounts are created on first login anyway, so this mostly matters for the timing and for rate limits.)
4. The link opens a **front-end page with a "Sign in" button**. The button calls `POST /api/auth/email/verify` with the token. We do not sign in on the plain link click: many email programs and virus scanners open links automatically, which would use up the one-time token before the person arrives. A button click is something only a human does.
5. The API checks the token with one atomic database update ("mark used, but only if not used and not expired"). If it succeeded, it finds or creates the user by email, creates a session, and sets the cookie.

Why hashing a token with plain SHA-256 is fine here (an interview question): password hashes are slow on purpose because people choose weak passwords. Our token is 256 bits of randomness, which cannot be guessed, so a fast hash is enough. Its only job is that a database leak does not hand out working links.

**Rate limits** (stored in the database, so no new library): at most 5 link requests per email per hour (there is no global cap: one script could use it up and lock everyone out, see decision 0009). Over the limit the API still answers with the same neutral message but sends nothing. There is no per-IP limit in M1 (see risks).

**Email in development.** An `EmailSender` interface with two implementations, picked by config: `ConsoleEmailSender` (dev and tests: prints the login link in the API terminal) and a real one later (M7). Tests use a fake that remembers the message. This is the same "behind an interface so tests use a fake" idea CLAUDE.md asks for with the AI provider. **Conflict with a rule, needs your OK:** CLAUDE.md says never log tokens. The console sender necessarily prints a token, so I propose: it prints only the link (not the email address), only when `APP_ENV=development`, and the app refuses to start with the console sender in production. See open question 2.

### 2b. Google sign-in (OpenID Connect with Authlib)

The **API** handles the whole redirect dance. The browser never holds a Google token.

1. The login page's "Sign in with Google" button is a plain link to `GET /api/auth/google/login`.
2. The API creates three safety values and sends the browser to Google: `state` (proves the answer belongs to _our_ request, blocks forged callbacks), `nonce` (ties the ID token to this request, blocks replayed tokens) and a PKCE code challenge (extra protection for the code exchange). Authlib keeps them in a short-lived **signed cookie** for the few seconds of the redirect (it needs Starlette's `SessionMiddleware` for that, signed with `SESSION_SECRET`). This cookie is separate from, and much less important than, our real session.
3. Google sends the person back to `GET /api/auth/google/callback?code=...&state=...`.
4. The API exchanges the code for an ID token, and **checks it properly** (CLAUDE.md): signature against Google's published keys, issuer, audience (is it for _our_ client id), expiry, `nonce`, and **`email_verified` must be true**. Otherwise login is refused with a friendly message.
5. **Finding the user**, in this order:
   1. A `login_identities` row for (`google`, `sub`) exists: that user.
   2. Else a user with that verified email exists (they used an email link before): attach a new Google identity row to them. **This is the "same email is the same account" merge.**
   3. Else create a new user and identity.
6. Create the session, set the cookie, redirect to the front end home page.

Why `sub` and not email as the main key: a Google account can change its email address, but its `sub` never changes.

**Google is behind a small interface** (`GoogleLogin.start()` / `GoogleLogin.finish()` returning verified claims). The real class uses Authlib. Tests use a fake that returns chosen claims, plus separate unit tests for the claim checks (unverified email rejected, wrong nonce rejected, wrong audience rejected). The real Google round-trip can only be tested by hand, with your Google client (section 8).

**Redirect address in development.** Google must send people back to `http://localhost:5173/api/auth/google/callback`, i.e. through the Vite dev server (it forwards `/api` to the API). That way the session cookie is set on the same address the browser uses for the app, and no cross-site setup is needed.

## 3. Sessions, cookies, CSRF, logout

**Server-side sessions.** After login the API creates a random 256-bit session token, stores its **hash** in `sessions`, and puts the plain token in a cookie. On each request the API hashes the cookie value and looks the session up. Why not a signed "JWT" login token that needs no database lookup? With a server-side row, **logout and "sign out everywhere" really work** (delete the row), and there is nothing for an attacker to forge. The cost is one cheap indexed lookup per request.

**The cookie:** `HttpOnly` (JavaScript cannot read it, so a script injected into the page cannot steal it), `Secure` (only sent over HTTPS), `SameSite=Lax` (not sent on cross-site POSTs; **Lax rather than Strict** because Strict would make a person who arrives from the Google redirect or from a link in their email look signed out on the first page), `Path=/`, no `Domain` (bound to our host only), `__Host-` name prefix (browsers enforce the rules above). In development over plain `http://localhost` the `Secure` flag is switched off by config (`COOKIE_SECURE=false`); the app refuses to start in production with it off.

**Expiry:** a session lasts **30 days from login** (the plan says "about 30 days per device"). A fixed lifetime is simpler than a sliding one and is easy to explain; the price is one fresh sign-in a month. Expired rows are deleted during later logins, so no scheduled cleanup job is needed yet. A new session is created at every login (never reused), which blocks "session fixation".

**CSRF** (a malicious site making your browser send a request to us while you are signed in). Two layers:

1. `SameSite=Lax` already stops the browser attaching the cookie to most cross-site requests.
2. Every state-changing request (`POST`, `PUT`, `PATCH`, `DELETE`) must also carry an `X-CSRF-Token` header whose value matches the one stored in the session row. The front end gets this value from `GET /api/auth/me` and keeps it **in memory only** (not in storage). A foreign site cannot read our API's answers, so it cannot know the value.
3. The login endpoints (no session exists yet) check the `Origin` header instead.

**What happens after a page refresh?** The CSRF value is not lost, because the browser never was its home: the **server** keeps it in the `sessions` row. "In memory only" means only that the _browser_ does not save it anywhere (no storage, no cookie it can read). After a refresh the page starts empty, and on start-up it calls `GET /api/auth/me` anyway (it has to, to learn whether anyone is signed in). The browser sends the HttpOnly session cookie automatically, the API finds the session and returns the stored CSRF value in the answer, and the front end puts it back in memory. So there is one start-up call, and every tab does the same. Details:

- `/me` is sent with `Cache-Control: no-store`, so the value is never cached.
- If a state-changing request is ever refused for a missing or wrong CSRF value (for example the session was replaced in another tab), the API client calls `/me` once to refresh it and retries once. If that also fails, the person is shown the sign-in page.
- Returning the value in an answer is safe because another website cannot read our API's answers (browsers' same-origin rule, and we send no CORS permission headers).

**Logout:** `POST /api/auth/logout` deletes the session row and clears the cookie.

**No tokens in `localStorage`** or any JavaScript-readable place. The only thing the front end stores is the language choice, as now.

## 4. Venues and the scoping helper (the part to understand best)

**The rule (CLAUDE.md):** one venue must never see another venue's data. The goal is that forgetting to scope a query is _hard to do and caught by tests_, not "remember to add a WHERE".

**URL shape:** every venue endpoint is `/api/venues/{venue_id}/...`. The venue is named in the address, not stored as "current venue" in the session. This is stateless, makes every request self-describing, and is simple to test.

**Three layers:**

1. **Membership gate (one dependency, `venue_scope`).** FastAPI runs it before any venue route. It takes the signed-in user and the `venue_id` from the address and looks for a membership. If there is none, it answers **404 Not Found, the same answer as for a venue that does not exist** (not 403, which would reveal that the venue exists). Not signed in is 401.
2. **A scoped data helper.** `venue_scope` returns a `VenueScope` object, and that is the _only_ thing venue routes receive for data access. It has `get(Model, id)`, `select(Model)`, `add(obj)`, and each one automatically adds `venue_id = <this venue>` (and `add` stamps the `venue_id` itself). Routes for venue data never get the raw database session, so there is no way to write a bare `get(id)` by accident without going around the helper on purpose.
3. **Guard tests that make the rules checkable by machine:**
   - Every table that has a `venue_id` column must be a class that inherits a `VenueOwned` marker base (the helper only accepts those). A test walks the database metadata and fails if one is missing.
   - A test walks every route under `/api/venues/{venue_id}` and fails if it does not depend on `venue_scope`. A new route added in M2 without the gate fails CI.

**The tests that prove isolation** (CLAUDE.md: every endpoint gets one):

- User A signs in, owns venue A. User B owns venue B.
- A requests B's venue: **404**, and the body is identical to requesting a made-up id.
- A user with no membership at all: 404. Not signed in: 401.
- Helper-level: with a small test-only table that carries `venue_id` (it lives in the tests, not in the app), `scope.get` for a row in the other venue returns nothing, `scope.select` never lists it, and `scope.add` cannot write into another venue.
- Since M1 has no business tables yet, this test table is how we prove the helper works _before_ M2 depends on it.

**Postgres row-level security** would add a database-level safety net (the database itself refuses cross-venue rows even if the code is wrong). It is the stronger option but adds setup that is hard to explain and test, so I propose to leave it out of M1 and note it under "Next". See open question 6.

**Endpoints in M1:**

| Endpoint                                                      | Purpose                                                |
| ------------------------------------------------------------- | ------------------------------------------------------ |
| `POST /api/auth/email/request`                                | Ask for a login link                                   |
| `POST /api/auth/email/verify`                                 | Use the link, get a session                            |
| `GET /api/auth/google/login`, `GET /api/auth/google/callback` | Google redirect flow                                   |
| `GET /api/auth/me`                                            | Who am I, my venues, my CSRF value (401 if signed out) |
| `POST /api/auth/logout`                                       | Sign out                                               |
| `POST /api/venues`                                            | Create a venue; I become its `owner`                   |
| `GET /api/venues/{venue_id}`                                  | The venue (behind the gate; used by the home page)     |

## 5. Front end

New dependency: `react-router-dom` (approved for M1). Screens:

| Route           | Screen                                                                        |
| --------------- | ----------------------------------------------------------------------------- |
| `/login`        | Google button, email field, "check your inbox" confirmation, error messages   |
| `/login/verify` | Reads the token from the address, shows a "Sign in" button, then redirects    |
| `/welcome`      | "Create your first venue": one field (name). Shown when you have no venue     |
| `/v/:venueId`   | The signed-in home page: venue name, a short hello, sign out, language switch |
| anything else   | A friendly "page not found"                                                   |

How it fits together (React explained as before):

- **Router**: React Router maps addresses to components and handles links and redirects without reloading the page.
- **One place for the signed-in state:** a `useMe()` hook around TanStack Query's `['me']` call. Loading means a short spinner screen, `401` means "signed out".
- **A "protected route" component** wraps screens that need a signed-in user and redirects to `/login` otherwise. Components contain no business logic; the _API_ decides who may see what, the front end only shows the result.
- **One API client module** is the only place that calls `fetch`. It adds the `X-CSRF-Token` header and sends cookies, so no screen can forget them. I suggest `openapi-fetch` for this (see section 7), which gives typed calls straight from the generated schema.
- **Strings:** every visible text in `sv.json` and `en.json`, including error messages in plain language ("Länken har gått ut. Be om en ny." / "The link has expired. Ask for a new one."). Loading, empty and error states on every screen.
- **Accessibility:** labelled inputs, buttons usable by keyboard, error text announced to screen readers, focus moved sensibly after navigation.
- **Types:** regenerated from the API with `npm run gen:api` after every API change (CI already checks this).
- **Tests (Vitest):** login form states, the verify page, the protected route redirect, create-venue form validation.

### M1.4 notes: keeping the login link safe in the browser

The login link carries a one-time secret in its address (`/login/verify?token=...`). Addresses end up in browser history, in the address bar, and in the `Referer` header of any request the page makes. So the verify page:

- **reads the token once and removes it from the address** (the address becomes `/login/verify`) and keeps it only in memory until the person presses "Sign in";
- is served with **`Referrer-Policy: no-referrer`**, so no other site or service is ever told the address the visitor came from (done with a `<meta name="referrer">` tag in `index.html`, plus the same header from the Vite dev server);
- **to consider (not built, needs your decision):** showing _which email address_ the link will sign in as, before the "Sign in" button, so a person who opens a forwarded link notices. It needs one extra back end endpoint that looks a token up without using it, so it is a design change: say if you want it.

Also decided while building M1.4: if a changing request is refused with `csrf_failed`, the front end refreshes `/me` and shows a "something changed, try again" message, instead of silently retrying the request (simpler, and nothing is ever sent twice without the person knowing).

## Carry into M2 (do these at the start of M2, before the first real business table)

From the independent review of M1.3 (approved, no must-fix). Each item is done with its test, and the reviewer is run on them.

1. **References between venue tables must stay inside one venue.** Use a composite foreign key `(venue_id, id)` or a `scope.get()` check. Test: try a cross-venue reference and expect it to be refused.
2. **`venue_id` cannot change** on a `VenueOwned` row (a mapper check). Test: changing it fails.
3. **`VenueScope.delete`** (checks the venue first), plus tests for `commit`, and for a refused `add` leaving nothing behind (the deferred reviewer item).
4. **Route-gate test:** fails if any `/venues/{venue_id}/...` route depends directly on `get_db` instead of the gate (inspect the route's dependencies). Add a companion test showing it can fail.
5. **Note:** the role-enforcement helper is built together with the first role-limited action (M1 has owners only).
   5b. **Front end:** a 401 from any data request must also invalidate the `['me']` query, so the app drops to the login page. Today only `csrf_failed` on logout does this (`useMe` has a 30 s `staleTime`, so a session ended elsewhere can show as signed in for up to 30 s).

## 6. Steps, in order, each ending with something you can check

| #    | Step                                                                                                                                                                                                                                                 | You can check                                                                                                              |
| ---- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------- |
| M1.1 | **Tables.** Migrations for `users`, `login_identities`, `login_tokens`, `sessions`, `venues`, `memberships` (+ models, up/down migration test)                                                                                                       | `alembic upgrade head`; look at the new tables in pgAdmin; tests pass                                                      |
| M1.2 | **Email-link login and sessions (back end).** `EmailSender` interface + console sender, request/verify endpoints, rate limits, session cookie, `me`, logout, CSRF check. Tests: expired, reused, wrong and rate-limited tokens; CSRF missing; logout | In the API's `/docs` page and with `curl`, request a link, copy it from the terminal, sign in, call `/me`, sign out        |
| M1.3 | **Venues and the scoping helper.** `POST /api/venues`, `GET /api/venues/{id}`, `venue_scope`, `VenueScope`, guard tests, isolation tests                                                                                                             | Run the isolation tests; try venue B's id as user A in `/docs` and see 404                                                 |
| M1.4 | **Front end: login and signed-in shell.** Router, API client, `useMe`, login page (email link only), verify page, protected route, sv/en                                                                                                             | In the browser: ask for a link, copy it from the API terminal, click it, press "Sign in", see the signed-in page, sign out |
| M1.5 | **Front end: first venue.** `/welcome` create-venue flow, venue home page, empty/error states, tests                                                                                                                                                 | New user lands on "create your first venue", then on the venue home                                                        |
| M1.6 | **Google sign-in.** `GoogleLogin` interface, Authlib implementation, callback, merge logic, claim-check tests, Google button. **Needs your Google client first (section 8)**                                                                         | Sign in with Google; then sign in by email link with the same address and confirm it is the _same_ account (same venue)    |
| M1.7 | **Hardening and write-up.** Cookie flags check, `COOKIE_SECURE`/console-sender production guards, decision notes, README and CLAUDE.md commands, `.env.example`, CI green, plan marked done                                                          | `./scripts/check-all.sh` and CI green; a short manual checklist (below)                                                    |

You can do the Google setup (section 8) at any time before M1.6, for example while M1.2 to M1.5 are being built.

Manual check list for M1.7: cookie shows `HttpOnly` and `SameSite=Lax` in the browser's developer tools; nothing token-like in Local Storage or Session Storage; reusing a login link says it has been used; a request without the CSRF header is refused; user A cannot open user B's venue address.

Each step is a few small commits, and I stop at the end of each step for your review, as in M0.

## 7. New dependencies (approved: `react-router-dom`, `openapi-fetch`, `authlib`; each is added in the step that needs it, not before)

**Back end (Python), added at M1.6:**

| Package   | Why                                                                                                                                                                                                                                                                                                         |
| --------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `authlib` | The OpenID Connect client for Google (planned in CLAUDE.md). Does the redirect, token exchange and ID-token checks so we do not hand-write security code. It brings `cryptography`, `cffi`, `joserfc` and `pycparser` with it (checked: all have ready-made packages for Python 3.15 on Windows and Linux). |

**Checked, answer to "does Authlib need plain `httpx` next to `httpx2`?": No.** Authlib 1.9.11 (the current version) imports `httpx2` first and only falls back to `httpx` with a deprecation warning. So we keep **one** HTTP library, `httpx2`. One consequence: `httpx2` moves from `requirements-dev.txt` to `requirements.txt`, because the app itself (not just tests) will use it at run time. I will say so in a decision note when it happens.

**`itsdangerous`: what it is, and whether we need it.** It is a small library that **signs** a piece of text so that nobody can change it without being noticed (the signature is a keyed hash). Our own sessions do **not** need it: they are random tokens looked up in the database. The only reason it appears is that Authlib's Starlette integration keeps the short-lived Google login values (`state`, `nonce`, PKCE verifier) in Starlette's `SessionMiddleware`, and that middleware signs its cookie with `itsdangerous`. So the real question is how to hold those values for the few seconds of the Google redirect:

- **A. Authlib's default (needs `itsdangerous` + `SESSION_SECRET`).** Less security code written by us, the same mechanism most Authlib examples use. Drawback: one more package, one more secret, and a second kind of cookie to explain.
- **B. Our own table `login_states`** (a random cookie that points to a database row with the values and a 10-minute expiry, the same idea as our sessions). Removes `itsdangerous` and `SESSION_SECRET`, and gives one mechanism to explain. Drawback: about 60 more lines of our own security-relevant code and a table.

I lean towards **A** (a vetted library doing the state checks is the safer bet for a beginner), but both are defensible and this only matters at M1.6, so **we decide then**. Nothing is added now.

I am **not** adding: an email-validation library (I do simple checks; the real validation is that the email arrives), a rate-limit library (database counts are enough for now), or a JWT library (we use random session tokens, not JWTs).

**Front end (npm):**

| Package            | Why                                                                                                                                                                                                                   |
| ------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `react-router-dom` | Screens and links. Added in M1.4.                                                                                                                                                                                     |
| `openapi-fetch`    | A tiny typed `fetch` wrapper from the same authors as `openapi-typescript`. Paths, request bodies and answers are checked against the generated schema, and one place adds the cookie and CSRF header. Added in M1.4. |

## 8. What you must do by hand: Google OAuth client

Needed only for M1.6. Google changes its console's menu names from time to time, so the names below may differ slightly; the ideas stay the same.

1. Sign in at https://console.cloud.google.com with the Google account you want to own the project (your normal one is fine for a learning project).
2. **Create a project**: top bar project picker, **New project**, name it "Costbook dev".
3. **Set up the consent screen** (the page people see: "Costbook wants to know your name and email"). Find it under **APIs & Services > OAuth consent screen**, or **Google Auth Platform** in newer versions.
   - User type: **External**.
   - App name: Costbook. User support email and developer contact: your email.
   - Scopes: only `openid`, `email`, `profile`. These are not sensitive, so no Google review is needed.
   - Publishing status: leave as **Testing**. Add your own Google address (and any friend you want to test with) under **Test users**. Only test users can sign in while it is in Testing mode.
4. **Create the client**: **APIs & Services > Credentials > Create credentials > OAuth client ID**.
   - Application type: **Web application**. Name: "Costbook dev".
   - **Authorized redirect URIs**: add exactly `http://localhost:5173/api/auth/google/callback`. (It must match character for character. Leave "Authorized JavaScript origins" empty; we do not use Google's browser script.)
   - Create. Google shows a **client ID** and a **client secret**.
5. Put them in your **`.env`** (never in git, never in chat):

| `.env` name            | Value                                                                                                                                                                                 |
| ---------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `GOOGLE_CLIENT_ID`     | the client ID (ends in `.apps.googleusercontent.com`)                                                                                                                                 |
| `GOOGLE_CLIENT_SECRET` | the client secret                                                                                                                                                                     |
| `SESSION_SECRET`       | **only if we choose option A in section 7.** A long random string for signing the short redirect cookie. Make one with `python -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `APP_ENV`              | `development`                                                                                                                                                                         |
| `APP_BASE_URL`         | `http://localhost:5173`                                                                                                                                                               |
| `COOKIE_SECURE`        | `false` (development only)                                                                                                                                                            |

I will add the same names with placeholder values to `.env.example`. CI needs none of the Google values, because it uses the fake.

6. If the secret ever lands in git or in a chat: in the same Credentials page, reset the secret and tell me. (The secret check hook and GitHub's push protection should stop it, but they are not perfect.)

For real users later: switch the consent screen to **In production**. With these basic scopes Google does not need a review, but it asks for a privacy-policy link and a verified domain, which fits the plan's "write a short privacy policy before real users" (M7). Add the production redirect address then.

## 9. Risks

- **Authlib on Python 3.15:** Authlib supports `httpx2` (checked), and its dependencies have Python 3.15 packages, but its listed supported Python versions stop at 3.14. It is pure Python, so I expect no problem, and I will run its tests in our suite at M1.6 before relying on it.
- **Secure cookies on `http://localhost`:** browsers accept them on localhost in most cases, but behaviour differs a little between browsers, which is why `COOKIE_SECURE` is configurable. The `__Host-` name prefix may need a development exception. I will verify in your browser.
- **No cap on how many venues one person can create** (and no rate limit on `POST /api/venues`). Low risk now; add a cap and a per-IP limit with the other abuse limits in M7.
- **The per-email rate limit can lock one person out** (5 requests for someone's address block their link for an hour). See `docs/decisions/0009-login-endpoint-protections.md`.
- **No per-IP rate limit.** One attacker can still ask for many links for different addresses, which only a per-IP limit at the reverse proxy (M7) stops. The limit check is also not atomic, so parallel requests can overshoot it by a few.
- **Email scanners opening links** are handled by the "Sign in" button page. Corporate scanners that _click buttons_ are very rare.
- **Google "Testing" mode** limits who can sign in to the test users you list. Fine for development.
- **The real Google flow is only tested by hand.** Automated tests use a fake and test the checks separately. I will say so in the write-up, as CLAUDE.md asks me to be honest about what is untested.
- **Account deletion** ("a way to delete a venue's data", from the security checklist) is not in M1. It goes on the "Next" list.
- **Login CSRF and open redirects:** after login I only redirect to paths inside our own app (never to an address taken from the request), so the "return to where you were" feature cannot send people to a bad site.
- **Scope:** invites, password login, avatar, user settings and venue editing are out of M1 on purpose.

## 10. Decisions made (2026-12-03)

| Question                                | Decision                                                                                                                                                                                                                                                                                                                                      |
| --------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| IDs                                     | UUIDs                                                                                                                                                                                                                                                                                                                                         |
| Dev-only login link in the API terminal | Yes, with guardrails: only when `APP_ENV=development`; the app **refuses to start** with the console sender in any other environment; **a test proves the refusal**. The link is printed without the email address. Recorded in `docs/decisions/0007-dev-login-link-in-console.md`; `CLAUDE.md` gets a pointer to it when it is built (M1.2). |
| Roles                                   | Only `owner` in M1; `role` is a plain text column. Candidates for later (not built): owner, manager, staff, accountant (see section 1)                                                                                                                                                                                                        |
| Venue switcher                          | None in M1; after login you go to your first venue                                                                                                                                                                                                                                                                                            |
| Session length                          | Fixed 30 days from login                                                                                                                                                                                                                                                                                                                      |
| Postgres row-level security             | Not now. Recorded as a candidate hardening step for M7 in `docs/decisions/0006-row-level-security-candidate.md`                                                                                                                                                                                                                               |
| `openapi-fetch`                         | Yes (added in M1.4)                                                                                                                                                                                                                                                                                                                           |
| Dependencies                            | `react-router-dom`, `openapi-fetch`, `authlib` approved. `itsdangerous` open: decide at M1.6 (section 7)                                                                                                                                                                                                                                      |
