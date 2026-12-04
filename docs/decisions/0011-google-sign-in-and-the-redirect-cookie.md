# 0011: Google sign-in with Authlib, and the short-lived redirect cookie

**Context:** Google login (OpenID Connect) needs three safety values (`state`, `nonce`, a PKCE verifier) to survive the few seconds the browser spends at Google. Something must hold them.

**Choice (developer picked option A, 2026-12-04):** Authlib's own mechanism. It keeps the values in a **signed cookie** made by Starlette's `SessionMiddleware`, which signs with the small package `itsdangerous` and a new secret, `SESSION_SECRET`. We keep that cookie as small as we can:
- it exists **only on `/api/auth/google/...`** (a tiny wrapper, `RedirectCookieOnGoogleRoutes`, applies the middleware to those paths only; the cookie's `Path` is the same, so the browser sends it nowhere else);
- it lives **5 minutes**;
- it is **deleted by the callback**, whatever the outcome;
- it is `HttpOnly`, `SameSite=Lax` (Lax is required: Google sends the person back by a link click) and `Secure` unless `COOKIE_SECURE=false` (development only);
- it is separate from, and much less powerful than, our real session cookie. Stealing it gives no access.

**Other decisions in M1.6:**
- **The same verified email is the same account.** Order: (1) the Google `sub` seen before gives that user (the email may have changed), (2) else an existing user with the same email gets the Google account attached, (3) else a new user. Unverified emails are refused (`email_verified` must be exactly `true`).
- **Google is behind an interface** (`GoogleLogin`), so tests use a fake. Authlib's real ID-token checks (nonce, audience, issuer, expiry, signature) are tested with a key made in the test. The real trip to Google is only checked by hand.
- **Failure is always a redirect to `/login?error=...`** with a fixed code, never Google's own message.
- **Google is off unless all three settings exist** (`GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `SESSION_SECRET`). Setting some but not all, or a `SESSION_SECRET` under 32 characters, stops the app from starting with a clear message.
- **`httpx2` moved** from `requirements-dev.txt` to `requirements.txt`: Authlib uses it at run time to talk to Google. Authlib prefers `httpx2`, so we still have one HTTP library.
- **New packages:** `authlib` (approved at the M1 plan), `itsdangerous` (approved with option A).

**Trade-off:** one more package, one more secret and a second cookie to explain, in exchange for not writing our own state-checking code. (Option B, our own `login_states` table, would have removed all three but added about 60 lines of our own security code.)

**Known limits:** the callback does a few short database calls inside an async route, which briefly blocks the server's event loop; fine at this size, revisit if it ever matters. A Google account whose email changes keeps its account (matched by `sub`), and the stored email is not updated. Merging by email relies on Google's `email_verified`: safe for normal Gmail and Workspace accounts, with one residual risk, a Workspace address that is recycled to a new person.
