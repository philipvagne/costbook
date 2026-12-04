# 0008: The default settings are the safe ones, and unsafe settings stop the app

**Context:** Development needs shortcuts that production must never have: login links printed in the terminal (0007) and cookies without the `Secure` flag (plain http on localhost).

**Choice:** Settings default to production behaviour (`APP_ENV=production`, `COOKIE_SECURE=true`). A developer opts in to the shortcuts in `.env` with `APP_ENV=development`. When the app starts it **refuses to run** if the console email sender is used, or `COOKIE_SECURE=false`, outside development. Tests prove both refusals and that the defaults are the safe ones.

**Why:** A forgotten or misspelled setting must fail loudly, not quietly weaken security. The price is that a fresh checkout needs three lines in `.env` (see `.env.example`); the start-up error message says which. The Docker demo stack (`docker-compose.yml`) sets development mode on purpose, since it runs on plain http at localhost, and says so in a comment.
