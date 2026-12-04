"""Email-link login and sessions. Plain functions that take the database session and the
current time, so they are easy to test. They commit their own work."""

from datetime import datetime, timedelta
from typing import NamedTuple

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.google_login import GoogleClaims
from app.mail import EmailSender
from app.models import LoginIdentity, LoginToken, User, UserSession
from app.security import hash_token, new_token, normalize_email

LOGIN_LINK_LIFETIME = timedelta(minutes=15)
SESSION_LIFETIME = timedelta(days=30)  # fixed: counted from login, not renewed
MAX_LINKS_PER_EMAIL_PER_HOUR = 5
# There is deliberately no limit for all emails together: one script could use it up and lock
# everybody out. The real protection is a per-IP limit at the proxy (M7), see decisions/0009.


class InvalidLoginLink(Exception):
    """The link is unknown, expired or already used (we do not say which)."""


class SignIn(NamedTuple):
    user: User
    session: UserSession
    session_token: str  # the plain token: goes into the cookie, never into the database


def request_login_link(
    db: Session, email: str, base_url: str, sender: EmailSender, now: datetime
) -> bool:
    """Create a one-time login link for an already-normalized email and send it.

    Returns False (and sends nothing) if a rate limit is hit. The caller answers the same
    way either way, so nobody can use this to learn anything.
    """
    # Check, then insert: this is NOT atomic. Several requests for the same address arriving at
    # the very same moment can all pass the check, so the limit can be overshot by a few. That
    # is accepted: the limit exists to stop mail-bombing, not to be exact.
    since = now - timedelta(hours=1)
    recent_for_this_email = db.scalar(
        select(func.count()).where(LoginToken.email == email, LoginToken.created_at > since)
    )
    if recent_for_this_email >= MAX_LINKS_PER_EMAIL_PER_HOUR:
        return False

    token = new_token()
    db.add(
        LoginToken(
            email=email,
            token_hash=hash_token(token),
            created_at=now,
            expires_at=now + LOGIN_LINK_LIFETIME,
        )
    )
    db.commit()  # saved before sending, so a link that was sent always works
    sender.send_login_link(email, f"{base_url.rstrip('/')}/login/verify?token={token}")
    return True


def sign_in_with_login_link(db: Session, token: str, now: datetime) -> SignIn:
    """Use a login link: find or create the user and start a session. All or nothing."""
    # One atomic UPDATE: "mark as used, but only if it is still unused and not expired".
    # Two people (or one double click) using the same link at once cannot both succeed.
    row = db.execute(
        update(LoginToken)
        .where(
            LoginToken.token_hash == hash_token(token),
            LoginToken.used_at.is_(None),
            LoginToken.expires_at > now,
        )
        .values(used_at=now)
        .returning(LoginToken.email)
    ).first()
    if row is None:
        db.rollback()
        raise InvalidLoginLink

    user = find_or_create_user(db, row.email)
    delete_expired(db, now)
    session, session_token = create_session(db, user, now)
    db.commit()
    return SignIn(user, session, session_token)


def sign_in_with_google(db: Session, claims: GoogleClaims, now: datetime) -> SignIn:
    """Find or create the person for checked Google claims, and start a session.

    Order matters (docs/M1_PLAN.md, 2b):
    1. This Google account (its "sub") was seen before: that user. The email may have changed.
    2. Else the same *verified* email already has an account (for example from an email link):
       attach the Google account to it. Same email, same account.
    3. Else a new user.
    The caller has already refused unverified emails (check_claims).
    """
    email = normalize_email(claims.email)  # InvalidEmail if Google sent something odd
    identity = db.scalars(
        select(LoginIdentity).where(
            LoginIdentity.provider == "google", LoginIdentity.subject == claims.subject
        )
    ).first()
    if identity is None:
        user = find_or_create_user(db, email)
        # "ON CONFLICT DO NOTHING": two parallel first logins cannot create two identity rows.
        db.execute(
            pg_insert(LoginIdentity)
            .values(user_id=user.id, provider="google", subject=claims.subject)
            .on_conflict_do_nothing(index_elements=["provider", "subject"])
        )
        identity = db.scalars(
            select(LoginIdentity).where(
                LoginIdentity.provider == "google", LoginIdentity.subject == claims.subject
            )
        ).one()
    user = db.get(User, identity.user_id)
    if user.name is None and claims.name:
        user.name = claims.name[:200]
    delete_expired(db, now)
    session, token = create_session(db, user, now)
    db.commit()
    return SignIn(user, session, token)


def find_or_create_user(db: Session, email: str) -> User:
    """The same verified email is always the same account."""
    # "ON CONFLICT DO NOTHING": if two logins for a new email race, only one row is made.
    db.execute(pg_insert(User).values(email=email).on_conflict_do_nothing(index_elements=["email"]))
    return db.scalars(select(User).where(User.email == email)).one()


def create_session(db: Session, user: User, now: datetime) -> tuple[UserSession, str]:
    """Start a session. Always a brand-new one, never reusing an old one (no session fixation)."""
    token = new_token()
    session = UserSession(
        token_hash=hash_token(token),
        csrf_token=new_token(),
        user_id=user.id,
        created_at=now,
        expires_at=now + SESSION_LIFETIME,
    )
    db.add(session)
    db.flush()
    return session, token


def find_session(db: Session, token: str, now: datetime) -> UserSession | None:
    """Look up a session from the cookie value. The cookie holds the plain token; the
    database only knows its hash, so we hash the cookie value and look that up."""
    return db.scalars(
        select(UserSession).where(
            UserSession.token_hash == hash_token(token), UserSession.expires_at > now
        )
    ).first()


def end_session(db: Session, session: UserSession) -> None:
    db.delete(session)
    db.commit()


def delete_expired(db: Session, now: datetime) -> None:
    """Housekeeping on every login, so no scheduled cleanup job is needed yet."""
    db.execute(delete(UserSession).where(UserSession.expires_at < now))
    # Login links are kept a day past expiry; the rate limit only looks back one hour.
    db.execute(delete(LoginToken).where(LoginToken.expires_at < now - timedelta(days=1)))
