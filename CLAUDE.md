# CLAUDE.md

## What this project is
Costbook (working title) is a web app for small businesses that buy ingredients, make products from them and sell them: bars, restaurants, cafés, bakeries, ice cream shops. Users get their ingredient prices in by hand or by uploading supplier invoices (PDF or photo, read by AI and reviewed by the user). They build products (drinks, dishes, baked goods) from ingredients, by hand or by uploading recipe documents, and see what each portion costs to make, **ex moms**. The owner decides the sales price. The app never sets prices.

The full plan is in `docs/PROJECT_PLAN.md`. Read it before starting any milestone. Work on one milestone at a time, in order.

Current milestone: M3: plan not written yet, use docs/PROJECT_PLAN.md

## Who you are working with
- A self-taught developer learning with AI. Comfortable with Python, some Java and Rust, Docker, PostgreSQL. **New to React/TypeScript**, so explain front-end choices a bit more.
- This is a learning and portfolio project. **He must be able to explain every part of it in an interview.** So:
  - Prefer simple, readable code over clever code. No abstractions "for later".
  - Explain non-obvious decisions in one or two sentences, and record important ones in `docs/decisions/` (short notes: context, choice, why).
  - When something is a trade-off, say so and let him choose.
- He worked 12+ years in bars. For anything about how a bar works, **ask him rather than guessing**. For food and bakery workflows, don't assume: ask or flag the uncertainty. The product's users are non-technical.

## Stack (change only by agreement)
- `backend/`: Python 3.15, FastAPI (JSON API), PostgreSQL 16 or newer, SQLAlchemy 2, Alembic, pytest, ruff.
- `frontend/`: React, TypeScript (strict), Vite, React Router, TanStack Query, react-i18next, Vitest + React Testing Library, Playwright (few end-to-end tests), ESLint, Prettier.
- Login: Google sign-in (OpenID Connect) plus email link, built with Authlib, cookie sessions.
- AI extraction through the Anthropic API behind a small interface.
- Local development runs natively: PostgreSQL is installed on the developer's machine, and disk space on C: is limited, so **do not assume Docker is available locally**. Dockerfiles and `docker-compose.yml` are still maintained and verified by GitHub Actions CI.
- The machine has Python 3.15, PostgreSQL 19 and Node 24 installed. We use Python 3.15 everywhere (see `docs/decisions/0003-versions-python-postgres.md`). CI runs PostgreSQL 16.
- Add libraries only when a milestone needs them, and **ask before adding any dependency** (Python or npm), saying why.

## Commands
Keep this section up to date as the project grows. Shell is Git Bash on Windows; run from the repo root. The back end uses its virtual environment at `backend/.venv` (use `.venv/Scripts/python -m ...`).
- Run the API (checks the database, migrates, starts): `./scripts/start-api.sh` (API on port 8000)
- Stop the API (if port 8000 is stuck): `./scripts/stop-api.sh`
- Run the front end: `./scripts/start-frontend.sh` (open http://localhost:5173)
- All CI checks except Docker: `./scripts/check-all.sh`
- Docker (verified in CI, optional locally): `docker compose up --build` (needs `POSTGRES_PASSWORD`; http://localhost:8080)
- API tests: `cd backend && .venv/Scripts/python -m pytest -q`
- API lint: `cd backend && .venv/Scripts/python -m ruff check . && .venv/Scripts/python -m ruff format --check .`
- Migrate: `cd backend && .venv/Scripts/python -m alembic upgrade head`
- New migration: write it in `backend/alembic/versions/` (numbered, e.g. `0002_...py`)
- Front-end tests: `cd frontend && npm test`
- Front-end lint and types: `cd frontend && npm run lint && npm run typecheck`
- Regenerate API types for the UI (after any API change): `cd backend && .venv/Scripts/python -m scripts.export_openapi && cd ../frontend && npm run gen:api`, then commit `frontend/src/api/`
- Secret check: `git config core.hooksPath .githooks` once per clone; baseline in `.secrets.baseline`
- If the database is not running: see README.md ("If the database is not running")

## Rules

### Money, quantities and units
- **Never use float for money, costs or quantities.** Use `Decimal` in Python and `NUMERIC` in the database. Send them to the browser as **strings**, and never do money maths in the front end. All calculations live in the API.
- All costs are **ex moms**. Moms appears only when comparing against a menu price. Don't hard-code moms rates in logic; keep them configurable per product and flagged "verify with Skatteverket".
- Every ingredient has one unit family (volume, weight or count) and its cost is stored per base unit (ml, g, piece). Convert **only within a family**. Never silently convert between weight and volume.
- Cost per portion = total ingredient cost ÷ the product's portions.

### Two ways in, one review pattern
- Every kind of data (ingredient prices, products/recipes) must have a **manual path** and an **upload path** (AI draft + user review). Neither is optional.
- All AI imports use the same flow: upload → AI draft → review table → confirm. Reuse the shared review component; don't build a new one per import.
- Never guess vague input ("a splash", unclear units). Leave it blank and let the user fill it in.

### API and front end
- The API's OpenAPI description is the contract. Generate the TypeScript types from it; don't hand-write types for API data.
- Keep front-end components small, with data fetching in one place per screen. No business logic in components.
- **No text hard-coded in components.** Every visible string goes through i18n with both a Swedish and an English entry.
- Handle loading, empty and error states on every screen, with messages a non-technical person understands.
- Accessibility basics: labels on inputs, keyboard use, readable contrast.

### Multi-tenancy (one venue must never see another's data)
- Every business table has `venue_id`. Fetch records only through the shared tenant-scoped helper, never with a bare `get(id)`.
- Every new endpoint gets a test proving a second venue gets a 404.

### Security and privacy
- **The repository is public.** Never commit secrets, real invoices, real recipes or personal data. `.env` stays git-ignored, `.env.example` has placeholders only. If a secret is ever committed, say so immediately so it can be revoked.
- No login tokens in `localStorage` or any JavaScript-readable storage. Sessions are HttpOnly, Secure, SameSite cookies set by the API. State-changing requests need a CSRF token.
- Login: verify Google tokens properly (state, nonce, verified email). Email-link tokens: store only a hash, one-time use, short expiry, rate limited. The same verified email is the same account.
- Never log invoice or recipe contents, tokens or email addresses. The one exception: in development only, the console email sender prints the login link (no address), see `docs/decisions/0007-dev-login-link-in-console.md`; the app refuses to start with it in any other environment.
- Validate uploads (type and size). Don't store uploaded files unless the plan says so.
- Sample documents used for tests and evaluation must be synthetic.

### AI extraction
- The AI's output is a **suggestion**. Nothing changes prices or products until the user confirms on the review screen.
- Use structured output (tool/JSON schema) and validate the result in code before showing it.
- Keep the provider behind an interface so tests use a fake. No real API calls in the normal test run.
- Keep the sample-document evaluation sets (invoices and recipes) up to date and report accuracy when an extractor changes.

### UI copy
- Plain language for non-technical people. No jargon, no unexplained percentages or abbreviations.
- Every label should make sense to a tired manager without help. Swedish strings first, English second.
- Show known limitations (no waste yield, no sub-recipes yet) where they affect the numbers.

### Code and tests
- Write tests with the code. Money/unit maths and tenant isolation are never skipped.
- Database changes go through Alembic migrations, never by editing tables by hand.
- Small commits with clear messages. One concern per commit.

### Review loop (every sub-step of a milestone)
1. Implement the sub-step, with tests, in small commits.
2. Run `./scripts/check-all.sh`. Fix failures first.
3. Call the `reviewer` agent (`.claude/agents/reviewer.md`). It is read-only and reports a verdict, "Must fix", "Should fix", an explanation and a hand-check list. **Always tell it the sub-step name (and the commits) and any decisions made in conversation that are not in the repo**: it starts with no memory of the chat. The reviewer reviews every commit since the local tag `last-reviewed`; after each review, move the tag to the reviewed commit (`git tag -f last-reviewed <sha>`). After every reviewer run, run `git status --short` and tell the developer whether the reviewer changed any files (it must not).
4. Fix every "Must fix" item and re-run steps 2 and 3. **At most 2 fix rounds.** If the reviewer still does not approve, stop and tell the developer exactly what is unresolved. Do not loop further and do not argue a finding away: if you disagree with it, say so and let the developer decide.
5. "Should fix" items: fix the cheap ones; list the rest for the developer.
6. **Never push.** The developer pushes.
7. End each report with the reviewer's verdict and its "What to check by hand" list, plus anything you are unsure about or could not verify.
8. "What to check by hand" must be written for a beginner: one step at a time, saying
which window to use (Git Bash, pgAdmin, browser), the exact command, what the result
should look like, and what to do if it doesn't. Don't use <placeholders> where a value
can be copied from earlier output; tell me where to find it. Keep it to the checks that
need a human, and say which are optional. Cookie files saved by curl go in `/tmp/` (for example `curl -c /tmp/anna-cookies.txt`), never in the repo folder, and the steps must end by deleting them.

**Always stop and ask the developer before:** adding a dependency (Python or npm); changing the plan or the data model beyond what the plan says; any security design change (sessions, cookies, CSRF, token handling, login rules, tenant scoping); deleting files; anything touching deployment, CI secrets, `.env` or other secrets. Approval for one of these does not carry over to the next.

### Process
- For anything larger than a small fix: propose a short plan first, then build after he agrees.
- Don't expand scope. If you notice a good idea outside the current milestone, add it to the "Next" list in the plan instead of building it.
- A milestone is done only when its "done when" line in the plan is true and tests pass.
- Be honest about what was not tested or could not be verified.
