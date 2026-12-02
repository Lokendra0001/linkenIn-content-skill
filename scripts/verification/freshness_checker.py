"""Event-date freshness under the configured freshness policy.

Freshness is judged on the *actual event date* (announcement, release, submission), not on
the date a later article was published. A date-only value counts from the end of that day,
so age is a lower bound and an event is never called stale on a rounding artefact.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta

from scripts.research.date_normalizer import parse_date

DATE_ONLY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
# An event this much older than its earliest coverage is an old announcement being re-covered.
RECOVERAGE_GAP = timedelta(hours=48)


def parse_event_date(value: str | None, now: datetime) -> tuple[datetime | None, bool]:
    """(latest possible instant, is_date_only). None when missing, unparseable or in the future."""
    if not value:
        return None, False
    dt = parse_date(value, now=now)
    if dt is None:
        return None, False
    if DATE_ONLY.match(value.strip()):
        return dt + timedelta(days=1) - timedelta(seconds=1), True
    return dt, False


def evergreen_classes(freshness: dict) -> set[str]:
    """Classes with no age limit and no default discovery window (educational, evergreen)."""
    return {cls for cls, rule in freshness.items()
            if not (rule or {}).get("preferred_max_age_hours") and not (rule or {}).get("discovery_window_hours")}


def assess(event_date: str | None, freshness_class: str, now: datetime, ctx: dict) -> dict:
    """{status: current|stale|evergreen|unknown, freshness_class, age_hours_min, max_age_hours, reference}."""
    rule = ctx["freshness"].get(freshness_class) or {}
    evergreen = freshness_class in evergreen_classes(ctx["freshness"])
    max_age = None if evergreen else (rule.get("preferred_max_age_hours") or rule.get("discovery_window_hours")
                                      or ctx["freshness_caps"].get(freshness_class))
    latest, date_only = parse_event_date(event_date, now)
    age = round(max(0.0, (now - latest).total_seconds() / 3600), 1) if latest else None
    if evergreen:
        status = "evergreen"
    elif age is None:
        status = "unknown"
    else:
        status = "current" if age <= max_age else "stale"
    return {"status": status, "freshness_class": freshness_class, "age_hours_min": age,
            "max_age_hours": float(max_age) if max_age is not None else None,
            "reference": "original_event_date" + (" (date only; counted from end of day)" if date_only else "")}


def date_notes(event_date: str | None, publication_dates: list[str | None], now: datetime) -> list[str]:
    """Deterministic observations about the event date versus its coverage."""
    latest, _ = parse_event_date(event_date, now)
    pubs = sorted(d for d in (parse_date(p, now=now) for p in publication_dates) if d)
    if latest is None or not pubs:
        return []
    notes = []
    if pubs[0] - latest > RECOVERAGE_GAP:
        days = (pubs[0] - latest).days
        notes.append(f"event predates its earliest coverage by about {days} days: the coverage reports an "
                     "older announcement")
    if latest - pubs[0] > RECOVERAGE_GAP:
        notes.append("event date is later than coverage published before it: check for a scheduled or "
                     "planned event reported in advance")
    return notes
