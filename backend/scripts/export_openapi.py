"""Writes the API's OpenAPI description to frontend/src/api/openapi.json.

Run from backend/:  python -m scripts.export_openapi
The front end then turns that file into TypeScript types (npm run gen:api).
"""

import json
from pathlib import Path

from app.main import app

OUTPUT = Path(__file__).resolve().parents[2] / "frontend" / "src" / "api" / "openapi.json"


def openapi_text() -> str:
    """The OpenAPI description as text, with LF line endings on every operating system."""
    return json.dumps(app.openapi(), indent=2, sort_keys=True) + "\n"


if __name__ == "__main__":
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    # write_bytes avoids Windows turning "\n" into "\r\n".
    OUTPUT.write_bytes(openapi_text().encode("utf-8"))
    print(f"Wrote {OUTPUT}")
