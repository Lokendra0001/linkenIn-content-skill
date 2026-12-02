"""A run prepares `days_per_run` publishing days of posts, minus the posts already waiting."""
from datetime import datetime, timezone

from scripts.persistence import backlog
from scripts.research.config_loader import build_selection_context

EARLY = datetime(2026, 12, 2, 0, 30, tzinfo=timezone.utc)        # 06:00 in Asia/Kolkata, before the 10:00 slot
WAITING = {"post_id": "run/post-001", "topic_id": "tp-1", "publishing_status": "ready_to_publish",
           "approval_status": "approved"}


def slots(queue=(), published=(), now=EARLY, days=3):
    ctx = build_selection_context()
    ctx["selection"]["publishing"]["frequency"]["days_per_run"] = days
    return backlog.slot_context(ctx, {"queue": list(queue), "published": list(published)}, now, [])


def dates(s):
    return [t[:10] for t in s["publish_slots"]]


def test_an_empty_queue_gets_three_days_of_posts():
    s = slots()
    assert s["selection_limit"] == 3 and dates(s) == ["2026-12-02", "2026-12-03", "2026-12-04"]


def test_every_run_makes_three_new_posts_after_the_waiting_ones():
    # waiting posts take the earliest days; the run still makes a full batch of 3 new posts after them
    s = slots(queue=[WAITING])
    assert s["selection_limit"] == 3 and dates(s) == ["2026-12-03", "2026-12-04", "2026-12-05"]
    s = slots(queue=[WAITING, {**WAITING, "post_id": "run/post-002"}, {**WAITING, "post_id": "run/post-003"}])
    assert s["selection_limit"] == 3 and dates(s) == ["2026-12-05", "2026-12-06", "2026-12-07"]


def test_after_todays_post_is_out_the_batch_starts_tomorrow():
    out = [{"post_id": "old/post-001", "published_at": "2026-12-02T04:30:00Z"}]
    s = slots(published=out, now=datetime(2026, 12, 2, 5, 0, tzinfo=timezone.utc))      # 10:30 local
    assert s["selection_limit"] == 3 and dates(s) == ["2026-12-03", "2026-12-04", "2026-12-05"]


def test_one_day_per_run_prepares_one_post():
    s = slots(days=1)
    assert s["selection_limit"] == 1 and dates(s) == ["2026-12-02"]
