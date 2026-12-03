"""Writes the API's OpenAPI description to frontend/src/api/openapi.json.

Run from backend/:  python -m scripts.export_openapi
The front end then turns that file into TypeScript types (npm run gen:api).
"""

import json
from pathlib import Path

from app.main import app

OUTPUT = Path(__file__).resolve().parents[2] / "frontend" / "src" / "api" / "openapi.json"

OUTPUT.parent.mkdir(parents=True, exist_ok=True)
OUTPUT.write_text(json.dumps(app.openapi(), indent=2, sort_keys=True) + "\n", encoding="utf-8")
print(f"Wrote {OUTPUT}")
