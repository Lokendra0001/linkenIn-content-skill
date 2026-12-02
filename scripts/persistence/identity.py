"""Persistent topic identity across runs.

Run-scoped IDs (`event-012`, candidate IDs) are never cross-run identities. A real-world event
gets a stable `topic_id` (`tp-` + 12 hex) the first time it is stored; later discoveries are
matched to it and keep that ID.

Matching signals, strongest first:

| Signal | Meaning |
|---|---|
| `shared_url` | a canonical source URL already belongs to the stored topic |
| `same_fingerprint` | same category, event day and significant title terms |
| `possible` | similar title: Claude decides whether it is the same event |
| `possible` | similar title within 7 days: Claude decides (duplicate, new development or distinct) |

Exact source and fingerprint matches are treated as the same event. `possible` is never merged by a
script. A new release, price change or incident with its own date and sources is a distinct event
even when it names the same company.
"""

from __future__ import annotations

import hashlib
from datetime import datetime

from scripts.research.date_normalizer import parse_date
from scripts.research.duplicate_detector import normalize_url, title_similarity, title_tokens

STRONG = ("shared_url", "same_fingerprint")
POSSIBLE = 0.5
POSSIBLE_DAYS = 7


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def event_day(value: str | None, now: datetime | None = None) -> str | None:
    dt = parse_date(value, now=now) if value else None
    return dt.date().isoformat() if dt else None


def event_fingerprint(title: str, event_date: str | None, category: str | None) -> str:
    terms = " ".join(sorted(set(title_tokens(title))))
    return "ef-" + _sha(f"{category or ''}|{event_day(event_date) or ''}|{terms}")[:16]


def new_topic_id(creator_id: str, fingerprint: str, primary_url: str | None) -> str:
    return "tp-" + _sha(f"{creator_id}|{fingerprint}|{normalize_url(primary_url) or ''}")[:12]


def canonical_urls(urls) -> set[str]:
    return {u for u in (normalize_url(x) for x in urls or [] if x) if u}


def topic_item(topic: dict) -> dict:
    """Identity view of a Step 03 topic."""
    urls = [(topic.get("primary_source") or {}).get("url")] + [s.get("url") for s in topic.get("supporting_sources") or []]
    date = (topic.get("original_event_date") or {}).get("value")
    return {"title": topic.get("normalized_title"), "urls": canonical_urls(urls), "event_date": date,
            "category": topic.get("category"),
            "fingerprint": event_fingerprint(topic.get("normalized_title") or "", date, topic.get("category"))}


def row_item(row: dict, title_key: str = "normalized_title") -> dict:
    urls = [row.get("primary_source_url")] + list(row.get("supporting_source_urls") or row.get("source_urls") or [])
    return {"title": row.get(title_key) or row.get("post_title"), "urls": canonical_urls(urls),
            "event_date": row.get("event_date") or row.get("published_at"), "category": row.get("category"),
            "fingerprint": row.get("event_fingerprint")}


def _days_apart(a: str | None, b: str | None) -> float | None:
    da, db = parse_date(a) if a else None, parse_date(b) if b else None
    if not da or not db:
        return None
    return abs((da - db).total_seconds()) / 86400


def compare(item: dict, other: dict) -> dict | None:
    """The strongest identity signal between two items, or None."""
    shared = sorted(item["urls"] & other["urls"])
    sim = round(title_similarity(item["title"], other["title"]), 2)
    days = _days_apart(item["event_date"], other["event_date"])
    same_category = bool(item.get("category")) and item.get("category") == other.get("category")
    if shared:
        # A page can be updated to describe a later development; hold ambiguous cases
        # for editorial review instead of silently merging separate events.
        signal = "possible" if (days is not None and days > POSSIBLE_DAYS) or sim < POSSIBLE else "shared_url"
    elif other.get("fingerprint") and item["fingerprint"] == other["fingerprint"]:
        signal = "same_fingerprint"
    elif sim >= POSSIBLE and same_category and (days is None or days <= POSSIBLE_DAYS):
        signal = "possible"
    else:
        return None
    return {"signal": signal, "shared_urls": shared, "title_similarity": sim,
            "days_apart": round(days, 1) if days is not None else None}


def match(item: dict, rows: list[dict], key: str, title_key: str = "normalized_title") -> list[dict]:
    """Matches against stored rows, strongest first: [{key value, signal, ...}]."""
    out = []
    for r in rows:
        m = compare(item, row_item(r, title_key))
        if m:
            out.append({key: r.get(key), "status": r.get("status"), "title": r.get(title_key) or r.get("post_title"),
                        **m})
    order = {s: i for i, s in enumerate(STRONG + ("possible",))}
    return sorted(out, key=lambda m: (order[m["signal"]], -m["title_similarity"]))


def strong(matches: list[dict]) -> list[dict]:
    return [m for m in matches if m["signal"] in STRONG]
