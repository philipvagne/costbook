"""The day in Stockholm, which differs from the UTC day for one or two hours every night."""

from datetime import UTC, date, datetime

import pytest

from app.clock import get_today, stockholm_date


@pytest.mark.parametrize(
    "utc_moment, expected",
    [
        # Winter (UTC+1): Stockholm midnight is 23:00 UTC.
        (datetime(2026, 1, 15, 22, 59, 59, tzinfo=UTC), date(2026, 1, 15)),
        (datetime(2026, 1, 15, 23, 0, 0, tzinfo=UTC), date(2026, 1, 16)),
        # Summer (UTC+2): Stockholm midnight is 22:00 UTC.
        (datetime(2026, 7, 15, 21, 59, 59, tzinfo=UTC), date(2026, 7, 15)),
        (datetime(2026, 7, 15, 22, 0, 0, tzinfo=UTC), date(2026, 7, 16)),
        # The change to summer time (2026-03-29 at 01:00 UTC): no surprise around it.
        (datetime(2026, 3, 28, 23, 0, 0, tzinfo=UTC), date(2026, 3, 29)),
        (datetime(2026, 3, 29, 21, 59, 59, tzinfo=UTC), date(2026, 3, 29)),
    ],
)
def test_the_date_is_the_stockholm_date(utc_moment, expected):
    assert stockholm_date(utc_moment) == expected


def test_a_moment_without_a_time_zone_is_refused():
    with pytest.raises(ValueError):
        stockholm_date(datetime(2026, 1, 15, 12, 0))


def test_today_is_a_date():
    assert isinstance(get_today(), date)


def test_the_stockholm_time_zone_data_is_installed():
    """On a machine without system time zone data (a slim Docker image, Windows) the tzdata
    package supplies it; without it this would raise ZoneInfoNotFoundError."""
    from zoneinfo import ZoneInfo

    assert ZoneInfo("Europe/Stockholm").key == "Europe/Stockholm"
