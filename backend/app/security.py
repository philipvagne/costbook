"""Small security helpers: email cleanup and random tokens. Each rule lives here, once."""

import hashlib
import re
import secrets

# something@something.something, no spaces. Deliberately simple: the real proof that an
# address works is that the login email arrives.
_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MAX_EMAIL_LENGTH = 254  # the longest an email address can be


class InvalidEmail(ValueError):
    pass


def normalize_email(raw: str) -> str:
    """The one place where an email is cleaned up: spaces trimmed, lowercase.

    Every email entering the system (login form, Google) must pass through here, so that
    "Anna@X.se " and "anna@x.se" are the same person. The database also refuses mixed case.
    """
    email = raw.strip().lower()
    if len(email) > MAX_EMAIL_LENGTH or not _EMAIL_PATTERN.match(email):
        raise InvalidEmail("Not a valid email address")
    return email


def new_token() -> str:
    """A random secret with 256 bits of randomness. It cannot be guessed."""
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """SHA-256 of a token, as 64 hex characters. Only this is stored in the database.

    A fast hash is fine here (unlike for passwords) because the token is random and long,
    so there is nothing to guess. The point is that a leaked database holds no usable token.
    """
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def same_secret(a: str, b: str) -> bool:
    """Compare two secrets in constant time, so timing cannot reveal how much matched."""
    return secrets.compare_digest(a.encode("utf-8"), b.encode("utf-8"))
