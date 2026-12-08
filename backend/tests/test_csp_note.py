"""The own file is shown next to an uploaded invoice through a blob: address (an object URL).

There is NO Content-Security-Policy yet (not in nginx.conf, not in the Vite dev server, not in
index.html); one is planned for M7. This test fails the moment someone adds one that forgets
blob:, which would silently blank the file preview (docs/M3_PLAN.md section 6).

A note-test, not a guarantee: it reads single lines of three files. A policy split over lines or
set elsewhere (a back-end header, a compose file) is not seen."""

from pathlib import Path

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
PLACES = ["nginx.conf", "vite.config.ts", "index.html"]


def policy_lines(name: str) -> list[str]:
    text = (FRONTEND / name).read_text(encoding="utf-8")
    return [line for line in text.splitlines() if "content-security-policy" in line.lower()]


def test_any_content_security_policy_allows_blob_for_the_file_preview():
    for name in PLACES:
        for line in policy_lines(name):
            assert "blob:" in line, f"{name}: the policy must allow blob: for the file preview"
            for directive in ("img-src", "frame-src"):
                assert directive in line, f"{name}: the policy needs {directive} with blob:"


def test_the_places_checked_exist():
    for name in PLACES:
        assert (FRONTEND / name).is_file(), name
