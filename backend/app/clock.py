"""What day is it, for the person using the app? Sweden's day, not the server's.

A price dated "tomorrow" is refused, and tomorrow starts at midnight in Stockholm, not at
midnight UTC. The clock is a FastAPI dependency (get_today) so tests can fix the day.
"""

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

STOCKHOLM = ZoneInfo("Europe/Stockholm")


def stockholm_date(moment: datetime) -> date:
    """The calendar date in Stockholm at this moment (which must carry a time zone)."""
    if moment.tzinfo is None:
        raise ValueError("a moment without a time zone has no date in Stockholm")
    return moment.astimezone(STOCKHOLM).date()


def get_today() -> date:
    return stockholm_date(datetime.now(UTC))
