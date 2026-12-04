# Costbook: Project Plan (working title)

Status: draft v3.1, written before any code. Update it as decisions are made.
**Progress: M0 done (2026-12-03). M1 is next; see docs/M1_PLAN.md.**
Changes since v2: React + TypeScript front end with a separate Python API; Swedish/English built in from the start; public repository from day one (with safeguards); decisions list updated.
Changes since v3: local development uses a native PostgreSQL install (the developer's machine has little free space on C:), so Docker is not required locally. The Docker setup is still written, and verified in CI.

## 1. What it is

A small web app for businesses that **buy ingredients, make something from them, and sell the finished product**: bars, restaurants, cafés, bakeries, ice cream shops and similar.

The user uploads a supplier invoice (PDF or photo), or types prices in by hand. The venue's ingredient prices update. The user then builds products (a drink, a dish, a batch of buns) from those ingredients, and the app shows what each **portion costs to make, ex moms**.

**The app tells you what a product costs to make. The owner decides what to charge.** That is how it worked in real bars, and it keeps the product simple and honest.

### Who it is for

Owners and managers of small independent food and drink businesses. Not technical. They already juggle spreadsheets and paper. The tool must be easier than the spreadsheet or it loses.

### Focus

The data model is general, but the demo data, wording and screenshots start with hospitality. Drinks are the simplest case (a pour of liquid), so they are built and tested first. Food adds complications (see section 3), which are handled in stages.

### Why a tool and not just an AI chat

Reading one invoice is easy for any AI chat, so the reading is not the product. The value is what happens after:

- **Prices stay current.** One new invoice re-costs every product that uses the changed ingredient.
- **History.** You can see what each ingredient cost over time and when it changed.
- **Consistent maths.** The same calculation every time, the same numbers for the whole team.
- **Manual oversight.** Nothing changes until the user confirms it.
- **No prompting skills needed.**

This advantage is real but not permanent, because chat tools keep getting better at memory. Treat the project as learning and portfolio work first, and a possible business second.

### What it is not

Not a POS, not accounting, not an ordering system (ordering stays on the suppliers' sites), not a price-setting tool, not a staff scheduler.

## 2. Principles

1. **The user is in control.** AI output is always a suggestion shown for review before it changes anything.
2. **Two ways in for everything.** Every kind of data can be entered **by hand** or **uploaded and read by AI, then reviewed**. Neither path is second-class.
3. **Plain language.** No jargon in the UI. A tired manager at 15:00 should understand every label. (The prototype's "20% ingredients" wording failed this test.)
4. **Costs are always ex moms.** Businesses get purchase moms back, so it is not a real cost. Moms only appears when comparing against a menu price.
5. **Correct numbers over clever features.** Money and quantities use exact decimals, never floats. All calculations happen on the server, so there is one source of truth.
6. **One venue never sees another's data.** Enforced in one place and tested.
7. **Swedish and English from the start.** No text hard-coded in screens.
8. **Small and finished beats big and half-done.**

## 3. Domain notes

- **moms** = Swedish VAT. As far as I know alcohol served on premises is 25% and food 12%, but rates can differ by product and situation. **Verify with Skatteverket**, and let the user pick the rate per product.
- Supplier prices differ per customer (negotiated deals), so prices must come from the venue's own invoices, not public price lists.
- Invoice lines can be a single item or a pack ("24 x 20cl", "5 kg sack"). Cost per base unit = price ÷ (items per pack x size per item).
- Invoice text varies by supplier ("ABSOLUT VODKA 40% 70cl" vs "Absolut Vodka 70 cl"), so matching text to ingredients needs a human to confirm once, after which the app remembers.

### Units (needed once food is included)

- Every ingredient belongs to one **unit family**: volume (ml), weight (g) or count (pieces). Cost is stored per base unit (per ml, per g, per piece).
- Users see and type friendly units (cl, dl, l, g, kg, pieces). Conversion happens **within a family only**.
- **No weight ↔ volume conversion in v1.** "2 dl flour" against a price per kg needs a density; this is a known limitation and a "Next" item (an optional "grams per dl" on an ingredient).
- A product has a **yield**: how many portions it makes. A cocktail makes 1; a batch of 12 buns makes 12. Cost per portion = total ingredient cost ÷ portions.

### Known limitations of food costing in v1 (say so in the UI and README)

- **No waste/trim yield** (peeling, trimming, cooking loss). Costs for produce and meat will be understated. Next.
- **No sub-recipes** (dough, sauce, syrup used inside other products). Next.
- Packaging, labour and overhead are not included.

## 4. Scope

### v1 (the portfolio-ready core)

1. **Login:** Sign in with Google, or an email link. Each user belongs to a venue.
2. **Ingredients:** add and edit by hand, or created from invoices. Units as above. **Price history** per ingredient.
3. **Invoice import:** upload a PDF or photo, AI extracts lines, user reviews and confirms. **Also fully manual:** type or paste lines yourself.
4. **Match memory:** "this invoice text = this ingredient", remembered after the first confirmation.
5. **Products** (drinks, dishes, baked goods) with ingredients, amounts and portions:
   - **Build by hand** in a simple form, or
   - **Upload a document or photo** (a recipe sheet, a menu with ingredient lists, a photo of a handwritten recipe, a spreadsheet). AI drafts the products, the user reviews and confirms.
6. **Cost per portion ex moms**, recomputed automatically when an ingredient price changes, with a "what changed" view.
7. **Optional price helper:** enter a menu price (incl. moms) and see how much goes to ingredients, in clear wording.
8. **Swedish and English UI** (Swedish first), switchable by the user.

### Imports share one pattern

Both imports (invoices, recipes) work the same way: **upload → AI draft → review table → confirm**. Build one shared review component and reuse it.

- Recipe import: an ingredient that doesn't exist yet is created **without a price** and flagged until an invoice or manual entry provides one.
- Vague amounts ("a splash", "to taste") are left blank for the user to fill in, never guessed.

### Next

Waste/trim yield, sub-recipes, weight↔volume conversion, price-change alerts, several suppliers per ingredient, Excel/CSV price-list import, stock counts, notes on competitor prices, more login providers (Apple, Microsoft), BankID.

### Out of scope

Ordering, scheduling, POS integration, accounting integration.

## 5. Architecture

Two parts: a **Python API** that holds all the logic and data, and a **React front end** that is only the screens. Recommended defaults (change by agreement, record in docs/decisions; ask before adding any library):

| Part                 | Choice                                                                                                                  | Why                                                                      |
| -------------------- | ----------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------ |
| API                  | Python 3.15, FastAPI (JSON)                                                                                             | You know Python; FastAPI produces an OpenAPI description automatically   |
| Database             | PostgreSQL 16 or newer, SQLAlchemy 2, Alembic migrations                                                                | You know Postgres; migrations from day one                               |
| Money and quantities | `NUMERIC` / `Decimal` (sent to the browser as strings)                                                                  | Never float, also across the API                                         |
| Front end            | React + TypeScript (strict), Vite                                                                                       | Most common in job ads                                                   |
| Front-end helpers    | React Router, TanStack Query (server data), react-i18next (Swedish/English)                                             | Standard choices; each is added only when the milestone needs it         |
| API ↔ UI contract    | TypeScript types generated from the API's OpenAPI description                                                           | One source of truth; catches mismatches at build time; good resume point |
| Auth                 | Google sign-in (OpenID Connect) + email link, via Authlib; cookie sessions                                              | See below                                                                |
| AI                   | Anthropic API behind a small interface, structured output                                                               | Swappable; easy to test with a fake                                      |
| Tests                | pytest (API), Vitest + React Testing Library (UI), Playwright for 2-3 end-to-end flows, sample documents for extraction |                                                                          |
| Tooling              | ruff, ESLint, Prettier, Docker Compose, GitHub Actions CI                                                               | Looks professional on a resume                                           |
| Styling              | Decide at M0 (see section 9)                                                                                            |                                                                          |

### Repository layout

```
backend/     FastAPI app, Alembic migrations, pytest tests
frontend/    React + TypeScript (Vite) app, Vitest tests
docs/        PROJECT_PLAN.md, decisions/ (short decision notes)
CLAUDE.md
docker-compose.yml
```

In development the front-end dev server forwards `/api` to the backend. In production both are served from **one domain**, so there is no cross-site traffic, no CORS setup, and cookies stay simple.

### Local development setup

The developer's machine has limited disk space on C:, so local development does **not** depend on Docker:

- PostgreSQL is installed natively (on D:). The API connects to it through `DATABASE_URL` in `.env`.
- The Python virtual environment and `node_modules` live inside the project folder (on D:).
- The Dockerfiles and `docker-compose.yml` are still written and kept working, and **CI builds and runs the images**, so they are verified even though they are not run locally. Docker Desktop can be added later, installed with its program and data on D:.

Lessons from M0 (kept here so they are not learned twice):

- **Run Alembic as `python -m alembic`, not plain `alembic`.** The plain command puts only its own install folder on Python's import path, so `from app import models` in `alembic/env.py` fails with `No module named 'app'`. It passed locally (where we always used `python -m`) and crashed inside the Docker image. The `-m` form adds the current folder, which is where `app/` lives.
- **Docker could only be tested in CI**, so the CI job prints the container state and the back end log when the health check fails. Keep that.
- **nginx looks up the `backend` host name per request**, so the front end container starts even if the API is down and answers 502 instead of refusing to start.

### Login options (what you see on most sites, and what we do)

| Option                  | v1?     | Notes                                                                                                                                            |
| ----------------------- | ------- | ------------------------------------------------------------------------------------------------------------------------------------------------ |
| **Sign in with Google** | **Yes** | One click for most users. Needs a free Google Cloud OAuth setup. Good resume skill (OpenID Connect).                                             |
| **Email link**          | **Yes** | For people without or not wanting Google, and the account-recovery path.                                                                         |
| Email + password        | No      | Adds password hashing, reset flow, brute-force protection and breach risk. The email link already covers "I can't get in". Revisit if users ask. |
| Apple / Microsoft       | Later   | Cheap to add once Google works, same code path.                                                                                                  |
| BankID                  | Later   | The Swedish standard, but needs a paid provider and agreement.                                                                                   |
| Passkeys                | Later   |                                                                                                                                                  |

How it behaves:

- You are **not** emailed on every login. The session keeps you signed in for about 30 days per device. An email link is only needed on a new device or after expiry. Google users never need it.
- Same verified email address = same account, whichever method is used.
- Only accept Google accounts with a verified email. Check the `state` and `nonce` values.
- **The browser never holds login tokens in JavaScript-readable storage.** The API sets an HttpOnly, Secure, SameSite session cookie after login, and the Google redirect flow is handled by the API. State-changing requests also need a CSRF token header.

### Data model (sketch)

`venues`, `users`, `login_identities` (google / email link per user), `login_tokens`, `ingredients` (unit family, base unit), `ingredient_prices` (history: cost per base unit, source line, date), `invoices`, `invoice_lines`, `match_memory` (invoice text → ingredient), `products` (name, portions, moms rate, optional menu price), `product_ingredients` (amount + unit), `import_batches` (what was uploaded and what the user accepted, for accuracy tracking). **Every table except users, identities and tokens carries `venue_id`.**

### Invoice flow

upload → validate type/size → extract (AI, structured output) → review screen (user fixes/matches/skips) → confirm → new `ingredient_prices` rows → product costs recompute.

### Recipe flow

upload → validate → extract (AI, structured output) → review screen (match each ingredient, fix amounts and units, set portions) → confirm → products created.

### Security and privacy checklist

- Tenant isolation through one helper, tested for every route
- Hashed login tokens, expiry, rate limiting, HttpOnly secure cookies, CSRF protection
- Upload validation (type, size); decide whether originals are stored (default: no)
- EU hosting; check the AI provider's data-handling terms; write a short privacy policy before real users
- Never log invoice or recipe contents, or tokens
- Backups, and a way to delete a venue's data

### Public repository rules

The repo is public from day one, so:

- **No secrets, ever.** `.env` is git-ignored, `.env.example` holds placeholders only. Turn on GitHub secret scanning and push protection (free for public repos) and add a pre-commit secret check.
- **No real invoices, recipes or personal data in the repo.** Sample documents are synthetic and say so.
- If a key is ever committed, treat it as leaked: revoke it first, then clean up.
- Choose a licence on purpose (see decisions).
- Keep the commit history tidy: small, meaningful commits are part of the portfolio.

## 6. Milestones

Each milestone includes **both** the API and the screens, with Swedish and English strings. Each has a definition of done. Do them in order.

| #             | Milestone                                                                                                                                                                         | Done when                                                                                                                                                                                          |
| ------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| M0 (**done**) | Repo, tooling, CI, Dockerfiles + Docker Compose (verified in CI), empty API + empty React app talking to each other, i18n set up, generated API types, secret scanning, CLAUDE.md | Starting the API and the front end locally (native PostgreSQL) shows a page that loads data from the API in both languages; CI is green and builds the Docker images; one test passes in each part |
| M1            | Login and venues                                                                                                                                                                  | Google sign-in and email link both work, same-email accounts merge, tenant helper exists, isolation tests pass                                                                                     |
| M2            | Ingredients, units, price history                                                                                                                                                 | Add/edit by hand, unit families and conversions tested, history shown                                                                                                                              |
| M3            | Invoices                                                                                                                                                                          | Manual line entry first, then upload + extraction (fake first, then real), shared review screen, match memory                                                                                      |
| M4            | Products and costing                                                                                                                                                              | Manual product builder with portions, cost per portion, recompute on price change, "what changed" view                                                                                             |
| M5            | Recipe import                                                                                                                                                                     | Upload a recipe document/photo, review screen reused from M3, unknown ingredients flagged                                                                                                          |
| M6            | Plain-language UX pass                                                                                                                                                            | Labels reviewed in both languages, tried on a non-technical person if possible, key flows covered by end-to-end tests                                                                              |
| M7            | Deploy                                                                                                                                                                            | Live URL on EU hosting, real email sending, backups                                                                                                                                                |
| M8            | Portfolio write-up                                                                                                                                                                | README with screenshots, decision log, architecture diagram, what you would do next                                                                                                                |

### M7 checklist (collected as we go)

- Per-IP rate limit for login-link requests at the reverse proxy (replaces the removed global limit), plus a cap on venues per person (decisions/0009, M1_PLAN risks).
- Do not log query strings on `/login/verify` (the login token is in the address). Check the proxy's access log format too.
- Send login emails in the background and handle send failures (retry or a friendly "try again" message), so a slow or failing email service neither blocks the request nor changes the answer.
- Send `Referrer-Policy: no-referrer` as a real header from the proxy as well (M1.4 only uses a meta tag and the dev-server header).
- Consider PostgreSQL row-level security as a second tenant-isolation layer (decisions/0006).
- Production settings: `APP_ENV=production`, `COOKIE_SECURE=true`, a real email sender (decisions/0008).

## 7. Testing and quality

- Unit tests for all maths: pack sizes, unit conversion within families, portions, rounding, moms
- API tests for every endpoint, including "venue B cannot reach venue A's data"
- Login tests: expired/reused links, unverified Google emails, account merging
- UI tests for the review screens and forms; a few end-to-end flows (login, invoice review, product cost)
- **Extraction evaluation (two sets):** sample invoices and sample recipe documents, each with the correct answers. Run the extractor and report how many lines/ingredients are right. This turns "I used AI" into something measurable on a resume.
- Measure AI cost per document and put it in the README

## 8. Risks and open questions

- **More work than the HTMX route.** A separate front end means an API contract, more tooling and more to test. Mitigation: keep screens simple, generate types from the API, and don't add UI features outside the milestone.
- **Scope creep from "works for everything".** Mitigation: generic data model, but milestones stay in order and hospitality stays the focus; food complications stay on the "Next" list until v1 is done.
- **No access to real invoices, recipes or industry people.** Mitigation: build realistic synthetic documents in several layouts, and use any real paper you have (without committing it); say in the write-up that testing was on samples.
- **Recipes are messier than invoices** (handwriting, vague amounts, mixed units). The review screen is the safety net; measure and report real accuracy.
- **Food costing without waste yield can mislead.** Show the limitation clearly until it is built.
- **Market:** existing tools such as MarketMan already do this. Position as a learning project, not a funded product.
- **Chat tools improving** may erode the advantage over time.

## 9. Decisions

### Made

| Decision   | Choice                                               |
| ---------- | ---------------------------------------------------- |
| Front end  | React + TypeScript, separate from a Python API       |
| Languages  | Swedish and English from day one                     |
| Repository | Public from day one, with the safeguards above       |
| Login      | Google + email link, built with Authlib              |
| Styling    | Plain CSS Modules (decisions/0001)                   |
| Licence    | MIT (decisions/0002)                                 |
| Versions   | Python 3.15, PostgreSQL 16 or newer (decisions/0003) |

### Still open (and when to decide)

| Decision                                                                | Decide at                                            |
| ----------------------------------------------------------------------- | ---------------------------------------------------- |
| AI model for extraction (cost vs accuracy, measured on the sample sets) | M3                                                   |
| Email sending service                                                   | M1 (dev can show the link on screen), required by M7 |
| Hosting provider (EU region)                                            | M7                                                   |
| Final name ("Barcost" no longer fits; needs a general name)             | Before M7                                            |

## 10. Resume checklist

- [ ] Live at a real URL
- [ ] Tests + CI badge, front end and back end
- [ ] README: problem, screenshots, architecture, how to run
- [ ] Decision log explaining the trade-offs
- [ ] Measured extraction accuracy and cost per document
- [ ] No secrets or real data in the public history
- [ ] You can explain every file in an interview
