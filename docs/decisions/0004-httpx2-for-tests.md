# 0004: httpx2 as the test-client package

**Context:** FastAPI's `TestClient` comes from Starlette. Starlette 1.10 prints a deprecation warning when it finds plain `httpx`.

**Choice:** Use `httpx2` (pinned in `backend/requirements-dev.txt`) instead of `httpx`.

**Why:** Starlette's own testclient docs say the `TestClient` is built on `httpx2` and plain `httpx` is deprecated. The package is published on PyPI by the pydantic organisation (github.com/pydantic/httpx2), with Tom Christie, the httpx author, as listed author. Dev-only dependency, so it never ships.
