"""What the creator has already exported and published, and how it performed, for Steps 04-07.

Read from the configured state store (Publishing Queue and Published History), which Step 10 writes and the
Content-tab sync updates from n8n (Uploaded, and optional metric columns). Used for variety (hooks, titles,
formats, topics) and, once enough real measurements exist, as a secondary performance signal.

Rules: no number is estimated or invented; a group (format or category) is compared only when at least
`performance.min_posts_per_group` posts have real impressions; a single post never makes a trend.
"""

from __future__ import annotations

from statistics import median

from scripts.persistence.store import StorageConflict, StorageUnavailable, open_store

METRICS = ("impressions", "reactions", "comments", "reposts")
NOTE = ("Performance is a secondary signal: use it only to break ties between equally strong options, never to "
        "override factual quality, audience value or format suitability, and never from a single post.")


def _first_line(text) -> str | None:
    for line in str(text or "").splitlines():
        if line.strip():
            return line.strip()[:200]
    return None


def _rate(h: dict) -> float | None:
    if not h.get("impressions"):
        return None
    return round(sum(h.get(k) or 0 for k in ("reactions", "comments", "reposts")) / h["impressions"], 4)


def performance(published: list[dict], backlog: dict, min_posts: int) -> dict:
    measured = [h for h in published if h.get("impressions")]
    out = {"measured_posts": len(measured), "min_posts_per_group": min_posts, "note": NOTE, "by_format": {},
           "by_category": {}}
    for key, field in (("by_format", "post_format"), ("by_category", "category")):
        groups: dict[str, list[dict]] = {}
        for h in measured:
            g = h.get(field) or (backlog.get(h.get("topic_id")) or {}).get(field)
            groups.setdefault(g or "unknown", []).append(h)
        for g, hs in sorted(groups.items()):
            if len(hs) < min_posts:
                out[key][g] = {"posts": len(hs), "status": "insufficient_data"}
            else:
                out[key][g] = {"posts": len(hs), "status": "measured",
                               "median_impressions": median(h["impressions"] for h in hs),
                               "median_engagement_rate": median(_rate(h) for h in hs)}
    if not measured:
        out["status"] = "no_measurements"
    return out


def history(persistence_cfg: dict, *, store=None, limit: int = 20) -> dict:
    """{source, exported (recent posts: title, format, opening line, status), performance}; never raises."""
    try:
        store = store or open_store(persistence_cfg)
        data = store.read_many(["topic_backlog", "publishing_queue", "published_history"])
    except (StorageUnavailable, StorageConflict) as e:
        return {"source": {"source": "state_store", "status": "not_read", "note": str(e)[:300]},
                "exported": [], "performance": {"status": "not_read"}}
    creator = persistence_cfg.get("creator_id")
    mine = lambda rows: [r for r in rows if r.get("creator_id") in (None, creator)]  # noqa: E731
    backlog = {r["topic_id"]: r for r in mine(data["topic_backlog"])}
    published = {h["post_id"]: h for h in mine(data["published_history"])}
    exported = []
    for q in sorted(mine(data["publishing_queue"]), key=lambda q: q.get("exported_at") or q.get("created_at") or ""):
        if q.get("publishing_status") in ("draft", "cancelled"):
            continue
        b = backlog.get(q.get("topic_id")) or {}
        exported.append({"post_id": q["post_id"], "topic_title": q.get("topic_title") or b.get("normalized_title"),
                         "category": q.get("topic_category") or b.get("category"), "post_title": q.get("post_title"),
                         "post_format": q.get("post_format"), "opening_line": _first_line(q.get("post_content")),
                         "status": "published" if q["post_id"] in published else q.get("publishing_status"),
                         "exported_at": q.get("exported_at")})
    min_posts = int((persistence_cfg.get("performance") or {}).get("min_posts_per_group") or 5)
    return {"source": {"source": f"state_store:{store.provider}", "status": "read",
                       "exported_posts": len(exported), "published_posts": len(published)},
            "exported": exported[-limit:],
            "performance": performance(list(published.values()), backlog, min_posts)}
