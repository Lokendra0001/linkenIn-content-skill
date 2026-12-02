"""Deterministic preliminary filters. No scoring or ranking happens here.

Every removal is recorded with a reason so the report can account for each candidate.
"""

from __future__ import annotations

from scripts.research.date_normalizer import parse_date
from scripts.research.duplicate_detector import is_valid_url

# Field order used to prove an item is old. Each is a lower bound on the item's age:
# updated_at >= published_at, and an HN submission happens after the article existed.
AGE_FIELDS = ("published_at", "updated_at", "first_seen_at")


def removal(c: dict, reason: str, detail: str | None = None) -> dict:
    return {"candidate_id": c.get("candidate_id"), "title": c.get("title"),
            "provider": c.get("discovery_provider"), "url": c.get("original_url") or c.get("discovery_url"),
            "reason": reason, "detail": detail}


def remove_malformed(candidates: list[dict]) -> tuple[list[dict], list[dict]]:
    kept, removed = [], []
    for c in candidates:
        if not c.get("title") or len(c["title"]) < 4:
            removed.append(removal(c, "malformed", "empty or too short title"))
        elif not is_valid_url(c.get("discovery_url")):
            removed.append(removal(c, "invalid_url", "discovery URL is not a valid http(s) URL"))
        elif c.get("original_url") and not is_valid_url(c["original_url"]):
            removed.append(removal(c, "invalid_url", "original URL is not a valid http(s) URL"))
        else:
            kept.append(c)
    return kept, removed


def effective_window(c: dict, caps: dict, hard_cap: float) -> float:
    window = c.get("freshness_window_hours")
    cls_cap = caps.get(c.get("freshness_class") or "recent_news", caps.get("recent_news", 72))
    if window is None:
        window = cls_cap
    return min(float(window), float(cls_cap), float(hard_cap))


def filter_outdated(candidates: list[dict], now, caps: dict, hard_cap: float) -> tuple[list[dict], list[dict]]:
    """Remove items provably older than their freshness window. Undated items are kept
    and flagged; they are never assumed to be recent or old."""
    kept, removed = [], []
    for c in candidates:
        window = effective_window(c, caps, hard_cap)
        c["freshness_window_hours"] = window
        ref = next((f for f in AGE_FIELDS if parse_date(c.get(f), now=now)), None)
        if ref is None:
            if "undated" not in c["date_flags"]:
                c["date_flags"].append("undated")
            kept.append(c)
            continue
        age = (now - parse_date(c[ref], now=now)).total_seconds() / 3600
        if age > window:
            removed.append(removal(c, "outdated", f"{ref} is {age:.0f}h old; window {window:.0f}h"))
        else:
            if ref != "published_at" and "freshness_from_" + ref not in c["date_flags"]:
                c["date_flags"].append("freshness_from_" + ref)
            kept.append(c)
    return kept, removed


def cap_round_robin(candidates: list[dict], limit: int) -> tuple[list[dict], list[dict]]:
    """Keep at most `limit` candidates, taking one per (provider, query) bucket in turn so no
    single query or provider crowds out the rest. Not a ranking: order within a bucket is the
    provider's own order."""
    if len(candidates) <= limit:
        return candidates, []
    buckets: dict[tuple, list[dict]] = {}
    for c in candidates:
        buckets.setdefault((c["discovery_provider"], c.get("research_query_id")), []).append(c)
    queues = list(buckets.values())
    chosen_ids, i = set(), 0
    while len(chosen_ids) < limit and any(queues):
        q = queues[i % len(queues)]
        if q:
            chosen_ids.add(id(q.pop(0)))
        i += 1
    kept = [c for c in candidates if id(c) in chosen_ids]
    removed = [removal(c, "raw_cap", f"exceeded max_raw_candidates={limit}") for c in candidates
               if id(c) not in chosen_ids]
    return kept, removed


def ensure_unique_ids(candidates: list[dict]) -> None:
    seen: dict[str, int] = {}
    for c in candidates:
        base = c["candidate_id"]
        if base in seen:
            seen[base] += 1
            c["candidate_id"] = f"{base}-{seen[base]}"
        else:
            seen[base] = 0
