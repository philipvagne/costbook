# 0003: Python 3.15 and PostgreSQL 16 or newer

**Context:** The plan said Python 3.13 and PostgreSQL 16. The developer's machine has Python 3.15 and PostgreSQL 19.

**Choice:** Python 3.15 everywhere (local, Dockerfile, CI). PostgreSQL 16 or newer: local runs 19, CI runs 16.

**Why:** All backend dependencies have Python 3.15 wheels (checked 2026-12-03). Running CI on the oldest supported Postgres keeps us from using version-specific features. Fallback: if no official Python 3.15 Docker image exists, Docker and CI use 3.13 and we say so here.
