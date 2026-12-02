"""Topic lifecycle: states, allowed transitions, reservations and recovery.

    discovered -> available -> selected -> generating -> generated -> awaiting_approval
               -> scheduled -> publishing -> published

Only the publishing workflow establishes `published`, and only after LinkedIn confirms
success. A failed or abandoned selection never locks a topic permanently: reservations expire,
and recovery first reconciles with the publishing queue so content that already exists is never
generated twice.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from scripts.research.date_normalizer import iso

ACTIVE = ("available", "reserve")                       # eligible for the daily pool
IN_FLIGHT = ("selected", "generating", "generated", "awaiting_approval", "scheduled", "publishing")
CLOSED = ("published", "expired", "rejected", "archived", "superseded")
TRANSITIONS = {
    "discovered": {"awaiting_verification", "available", "reserve", "selected", "rejected", "archived", "expired",
                   "superseded"},
    "awaiting_verification": {"available", "reserve", "selected", "rejected", "expired", "archived", "superseded"},
    "available": {"selected", "reserve", "expired", "archived", "superseded", "awaiting_verification", "rejected"},
    "reserve": {"available", "selected", "expired", "archived", "superseded", "awaiting_verification", "rejected"},
    "selected": {"generating", "available", "reserve", "failed", "expired", "superseded", "archived"},
    "generating": {"generated", "failed"},
    "generated": {"awaiting_approval", "failed", "available", "superseded"},
    "awaiting_approval": {"scheduled", "available", "failed", "archived", "superseded"},
    "scheduled": {"publishing", "failed", "superseded", "available"},
    "publishing": {"published", "failed"},
    "failed": {"available", "reserve", "generating", "archived", "expired"},
    "published": set(),
    "expired": {"archived", "available"},
    "rejected": {"archived", "available"},
    "archived": {"available", "superseded"},
    "superseded": {"archived"},
}
HISTORY_LIMIT = 20
# Publishing-queue state -> topic state it proves (used only to reconcile, never to publish).
QUEUE_TO_TOPIC = (("published", "published"), ("publishing", "publishing"), ("scheduled", "scheduled"),
                  ("uncertain", "publishing"))


class LifecycleError(ValueError):
    pass


def transition(row: dict, to: str, *, reason: str, now: datetime, run_id: str | None, reconcile: bool = False) -> dict:
    """A copy of `row` moved to `to`. Same-state updates are allowed. `reconcile` applies a state
    proven by the publishing queue (e.g. selected -> generated) and is recorded as such."""
    current = row.get("status") or "discovered"
    if to != current and to not in TRANSITIONS[current] and not reconcile:
        raise LifecycleError(f"{row.get('topic_id')}: {current} -> {to} is not an allowed transition")
    if current == "published" and to != "published":
        raise LifecycleError(f"{row.get('topic_id')}: published topics never change state")
    out = dict(row)
    out["status"] = to
    out["status_reason"] = reason[:500]
    if to != current:
        entry = {"from": current, "to": to, "at": iso(now), "run_id": run_id, "reason": reason[:200]}
        if reconcile:
            entry["reconciled"] = True
        out["status_history"] = (list(row.get("status_history") or []) + [entry])[-HISTORY_LIMIT:]
    if to != "selected":
        out["reserved_by_run_id"] = None
        out["reservation_expires_at"] = None
    return out


def reserve(row: dict, *, run_id: str, now: datetime, ttl_hours: int, reason: str) -> dict:
    out = transition(row, "selected", reason=reason, now=now, run_id=run_id)
    out["reserved_by_run_id"] = run_id
    out["reservation_expires_at"] = iso(now + timedelta(hours=ttl_hours))
    return out


def _instant(value):
    from scripts.selection.evaluation_validator import parse_instant
    return parse_instant(value)


def queue_state(queue_rows: list[dict]) -> str | None:
    """The topic state proven by its publishing-queue rows, or None when no live row exists."""
    live = [q for q in queue_rows if q.get("publishing_status") not in ("cancelled",)
            and q.get("approval_status") not in ("rejected",)]
    for status, topic_state in QUEUE_TO_TOPIC:
        if any(q.get("publishing_status") == status for q in live):
            return topic_state
    if any(q.get("approval_status") == "approved" for q in live):
        return "scheduled" if any(q.get("scheduled_at") for q in live) else "awaiting_approval"
    if live:
        return "awaiting_approval" if any(q.get("approval_status") == "pending" for q in live) else "generated"
    return None


def recover(row: dict, queue_rows: list[dict], *, now: datetime, run_id: str, policy: dict,
            generation_absent: bool = False) -> tuple[dict, str] | None:
    """Reconcile an in-flight or failed topic with the publishing queue. Returns (new row,
    action) when something changes, else None. Never releases a topic whose content exists."""
    status = row.get("status")
    if status not in IN_FLIGHT + ("failed",):
        return None
    proven = queue_state(queue_rows)
    if proven == "published":
        # Only Published History is authoritative; a queue claiming publication is reconciled
        # by the publishing workflow, so the topic is held, never released.
        return None if status == "publishing" else (
            transition(row, "publishing", reason="publishing queue reports publication; awaiting published history",
                       now=now, run_id=run_id, reconcile=True), "held_for_publication_record")
    if proven and proven != status:
        return transition(row, proven, reason=f"reconciled with publishing queue ({proven})", now=now,
                          run_id=run_id, reconcile=True), "reconciled"
    if proven:
        return None
    # No live queue row: content does not exist (or was cancelled / rejected by a human).
    expires = _instant(row.get("reservation_expires_at"))
    if status == "selected":
        if expires and expires > now:
            return None                                    # another run still owns it
        if not generation_absent:
            return None  # Missing queue state alone does not prove no artifact was generated.
        return transition(row, "available", reason="reservation expired without generated content; released",
                          now=now, run_id=run_id), "released_stale_reservation"
    if status == "generating":
        # An empty queue does not prove generation stopped or produced no artifact.
        # Reconciliation must establish failure before the explicit failed-state recovery.
        return None
    if status == "failed":
        if not queue_rows:
            return None  # A missing queue row cannot rule out an unexported generated artifact.
        return transition(row, "available", reason="released after failure; no content exists", now=now,
                          run_id=run_id), "recovered_failure"
    if status in ("generated", "awaiting_approval", "scheduled"):
        if not queue_rows:
            return None  # Missing queue state is not proof that existing content was cancelled.
        return transition(row, "available", reason="queue entry was cancelled or rejected; topic released",
                          now=now, run_id=run_id, reconcile=True), "released_cancelled_content"
    return None
