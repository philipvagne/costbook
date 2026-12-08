# Costbook (working title)

A web app for bars, restaurants, cafés and bakeries. You enter ingredient prices (by hand or from supplier invoices) and build products from them. The app shows what each portion costs to make, **excluding moms**. You decide the sales price; the app never sets prices.

Status: milestone M0 (project set-up). There is no real functionality yet, only a status page that proves the front end, the API and the database work together. See [docs/PROJECT_PLAN.md](docs/PROJECT_PLAN.md) for the plan and [docs/decisions/](docs/decisions/) for why things are the way they are.

Licence: [MIT](LICENSE).

## How to start everything

All commands are for **Git Bash** on Windows, run from the repository root (`D:/costbook`).

### One time only

1. **Database.** PostgreSQL 16 or newer must be installed and running. Create a user `costbook` and two databases, `costbook` and `costbook_test`, both owned by that user.
2. **Settings.** Copy `.env.example` to `.env` and replace `CHANGE_ME` with the `costbook` user's password (in both URLs). Keep the lines `APP_ENV=development` and `COOKIE_SECURE=false` for work on your own machine: without them the API starts in its safe production mode and **refuses to start** (it says why). `.env` is ignored by git. Never commit it.
3. **Back end packages.**
   ```bash
   cd backend && py -3.15 -m venv .venv && .venv/Scripts/python -m pip install -r requirements-dev.txt && cd ..
   ```
4. **Front end packages.**
   ```bash
   cd frontend && npm install && cd ..
   ```
5. **Secret check before each commit** (once per clone):
   ```bash
   git config core.hooksPath .githooks
   ```

### Every time

Use two terminals.

```bash
./scripts/start-api.sh
```

Checks the database, brings the tables up to date, then starts the API on http://localhost:8000. Interactive API docs are at http://localhost:8000/docs.

```bash
./scripts/start-frontend.sh
```

Starts the front end on **http://localhost:5173**. This is the address to open. The dev server forwards everything starting with `/api` to the API.

You should see "Costbook", a language switch (Svenska / English) and two lines saying the application and the database are working.

### Tests and checks

| What | Command |
|---|---|
| Everything CI runs, except Docker | `./scripts/check-all.sh` |
| Back end tests only | `cd backend && .venv/Scripts/python -m pytest -q` |
| Back end lint | `cd backend && .venv/Scripts/python -m ruff check . && .venv/Scripts/python -m ruff format --check .` |
| Front end tests only | `cd frontend && npm test` |
| Front end lint and types | `cd frontend && npm run lint && npm run typecheck` |

The back end tests use the `costbook_test` database, never `costbook`.

### If the API will not start: "address already in use" (port 8000)

The API runs with `--reload`, which starts a reloader and a worker. If a terminal is closed the wrong way, the worker can survive and keep port 8000 busy, and the next start fails. The page may also keep answering with old code.

```bash
./scripts/stop-api.sh
```

It finds what is listening on port 8000 and stops it if it is a Python process (the API), then says "Port 8000 is free." Start the API again afterwards. It leaves anything that is not Python alone and tells you what it is. For another port: `./scripts/stop-api.sh 8001`.

### If the database is not running

Symptoms: `start-api.sh` prints "Cannot reach the database", or the page says the database is not responding.

1. Open **Services** (press Win+R, type `services.msc`) and look for **postgresql-x64-19**. If its status is not "Running", right-click it and choose **Start**. (If you installed another version, the number differs.)
2. Or, in an **administrator** PowerShell: `Start-Service postgresql-x64-19`.
3. If it is running but you still cannot connect, check that the password in `.env` is the `costbook` user's password and that the port is 5432.
4. If the password contains characters like `@`, `:` or `/`, they must be URL-encoded in `.env` (or pick a simpler password).

Giving up after 5 seconds is deliberate, so a stopped database shows a clear message instead of freezing.

### Signing in during development

There is no email service yet. When you ask for a login link, the API prints it in the terminal where `start-api.sh` runs (a line starting with `LOGIN LINK (development only):`). Copy the link into the browser. This only works with `APP_ENV=development`.

### When the API changes

The front end's TypeScript types are generated from the API's description, never written by hand:

```bash
cd backend && .venv/Scripts/python -m scripts.export_openapi && cd ../frontend && npm run gen:api
```

Commit the changed files in `frontend/src/api/`. A back end test and CI fail if you forget.

### Docker (optional, mainly for CI)

`docker-compose.yml` runs the database, API and front end together at http://localhost:8080 (set `POSTGRES_PASSWORD` in `.env` first). Docker is **not installed on the development machine**, so this is only verified by GitHub Actions. Normal development does not need it.

**The Docker demo stack runs in development mode over plain http (`APP_ENV=development`, cookies without `Secure`) and is not for production.** A real deployment needs its own settings (see `docs/decisions/0008-unsafe-settings-are-refused.md`).

## What works now (M2)

You can sign in, create a venue, and add ingredients by hand: each has a unit family (liquid, weight or count) and a price history. A price is typed as packs and pack size ("24 × 33 cl för 312 kr") and the app works out the cost per litre, kilo or piece, **excluding moms**. You can add and delete prices, rename, archive and restore ingredients. Known limits: no conversion between weight and volume, and no invoice or recipe upload yet. A manual test list is in `docs/M2_CHECKLIST.md`. Decision notes are in `docs/decisions/` (0012 composite keys, 0014 price storage, 0015 units).

## Folder structure

```
backend/     Python API (FastAPI), database migrations (Alembic), tests (pytest)
frontend/    React + TypeScript app (Vite), tests (Vitest)
docs/        Plan and decision notes
scripts/     Start-up and check scripts
.github/     CI (GitHub Actions)
```
