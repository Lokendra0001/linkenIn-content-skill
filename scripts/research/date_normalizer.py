"""Date parsing and freshness helpers. Unknown dates stay None — never 'now'."""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from dateutil import parser as date_parser

MAX_FUTURE_SKEW = timedelta(hours=24)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def local_now(tz_name: str) -> datetime:
    return datetime.now(ZoneInfo(tz_name))


def parse_date(value, *, now: datetime | None = None) -> datetime | None:
    """Parse struct_time / epoch / ISO / RFC 2822 strings into aware UTC datetimes.

    Returns None for empty, unparseable or implausibly future values. Naive values are
    treated as UTC.
    """
    if value is None or value == "":
        return None
    try:
        if isinstance(value, time.struct_time):
            dt = datetime(*value[:6], tzinfo=timezone.utc)
        elif isinstance(value, datetime):
            dt = value
        elif isinstance(value, (int, float)) and not isinstance(value, bool):
            ts = value / 1000 if value > 1e12 else value
            dt = datetime.fromtimestamp(ts, tz=timezone.utc)
        elif isinstance(value, str):
            dt = date_parser.parse(value.strip())
        else:
            return None
    except (ValueError, OverflowError, TypeError, OSError):
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    dt = dt.astimezone(timezone.utc)
    if dt > (now or utcnow()) + MAX_FUTURE_SKEW:
        return None
    return dt


def iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def to_iso(value, *, now: datetime | None = None) -> str | None:
    return iso(parse_date(value, now=now))


def age_hours(value, now: datetime) -> float | None:
    dt = parse_date(value, now=now) if not isinstance(value, datetime) else value
    if dt is None:
        return None
    return (now - dt).total_seconds() / 3600
