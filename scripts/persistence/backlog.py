"""Persistent topic backlog for Step 04.

prepare (read-only on persistent storage):
    load_snapshot -> recover reservations -> resolve identities of this run's topics ->
    apply verification changes -> reconstruct active backlog topics -> expire / flag for
    reverification -> bounded combined pool + publishing-slot context

finalize:
    plan_updates (every evaluated topic -> lifecycle state, scores, archive records, run log) ->
    apply_updates (compare-and-write: refuses when rows changed since prepare)

Claude still scores every topic. These functions decide nothing about value; they keep
identity, lifecycle, expiry and capacity rules deterministic and auditable.
"""

from __future__ import annotations

import copy
import os
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from scripts.persistence import identity, lifecycle
from scripts.persistence.store import StorageConflict, Store
from scripts.research.date_normalizer import iso, parse_date
from scripts.utils.run_paths import read_json, resolve_step_path
from scripts.verification.freshness_checker import assess, parse_event_date

SHEET_NAMES = ("topic_backlog", "publishing_queue", "published_history", "execution_logs", "archive")
TOPIC_FILE = "step-03/verified_topics.json"
DISPOSITION_STATE = {"rejected_low_score": "archived", "rejected_insufficient_value": "archived",
                     "rejected_brand_risk": "archived", "rejected_stale": "expired",
                     "rejected_duplicate": "superseded"}
STEP03_STATUS_STATE = {"contradicted": "rejected", "outdated": "expired", "unverified": "awaiting_verification",
                       "partially_verified": "awaiting_verification", "insufficient_evidence": "awaiting_verification"}
QUEUE_DONE = ("cancelled", "failed")


# --------------------------------------------------------------------------- evidence references
class EvidenceStore:
    """Resolves evidence references (`<run_id>/step-03/...`) against a root that holds run
    directories. A shared or synced copy of runs/ makes references portable across machines."""

    def __init__(self, root: Path):
        self.root = Path(root)
        self._cache: dict[str, dict] = {}

    @staticmethod
    def reference(run_id: str, topic: dict) -> dict:
        return {"run_id": run_id, "topic_file": TOPIC_FILE, "event_id": topic["event_id"],
                "evidence_file": f"step-03/{topic['evidence_file']}"}

    def _doc(self, rel: str) -> dict | None:
        if rel not in self._cache:
            run_id, _, inner = rel.partition("/")
            p = resolve_step_path(self.root / run_id, inner)
            try:
                self._cache[rel] = read_json(p) if p.is_file() else None
            except (OSError, ValueError):
                self._cache[rel] = None
        return self._cache[rel]

    def load_topic(self, ref: dict | None) -> dict | None:
        if not ref:
            return None
        doc = self._doc(f"{ref['run_id']}/{ref['topic_file']}")
        found = [t for t in (doc or {}).get("topics", []) if t.get("event_id") == ref["event_id"]]
        return copy.deepcopy(found[0]) if found else None

    def evidence_ids(self, ref: dict) -> set[str] | None:
        doc = self._doc(f"{ref['run_id']}/{ref['evidence_file']}")
        return None if doc is None else {d["evidence_id"] for d in doc.get("documents", [])}

    def generation_absent(self, row: dict) -> bool:
        """Only a readable owner run with a known post ID can establish no local artifacts."""
        owner = row.get("reserved_by_run_id")
        related = row.get("related_post_id") or ""
        if not owner or not related.startswith(owner + "/"):
            return False
        post_id = related[len(owner) + 1:]
        if not post_id or "/" in post_id or ".." in post_id:
            return False
        run_dir = self.root / owner
        if not run_dir.is_dir() or not os.access(run_dir, os.R_OK | os.X_OK):
            return False
        posts = run_dir / "posts"
        if posts.exists() and (not posts.is_dir() or not os.access(posts, os.R_OK | os.X_OK)):
            return False
        return not (posts / post_id).exists()


# --------------------------------------------------------------------------- snapshot
def load_snapshot(store: Store, creator_id: str) -> dict:
    """All five worksheets in one batch read, filtered to this creator."""
    rows = store.read_many(list(SHEET_NAMES))
    mine = lambda rs: [r for r in rs if r.get("creator_id") in (None, creator_id)]  # noqa: E731
    return {"provider": store.provider, "backlog": mine(rows["topic_backlog"]),
            "queue": mine(rows["publishing_queue"]), "published": mine(rows["published_history"]),
            "logs": mine(rows["execution_logs"]), "archive": rows["archive"]}


def history_records(snapshot: dict) -> tuple[list[dict], dict]:
    """Covering history from persistent storage, in the shape history_checker matches against."""
    records = []
    for p in snapshot["published"]:
        records.append({"source": "published_history", "kind": "published", "run_id": p.get("run_id"),
                        "event_id": p.get("related_event_id"), "topic_id": p.get("topic_id"),
                        "title": p.get("post_title"), "content_category": p.get("category"),
                        "urls": sorted(identity.canonical_urls([p.get("primary_source_url")])),
                        "recorded_at": p.get("published_at"), "file": "Published History"})
    backlog = {r["topic_id"]: r for r in snapshot["backlog"]}
    for q in snapshot["queue"]:
        if q.get("publishing_status") in QUEUE_DONE or q.get("approval_status") == "rejected":
            continue
        b = backlog.get(q.get("topic_id")) or {}
        records.append({"source": "publishing_queue", "kind": "scheduled", "run_id": q.get("run_id"),
                        "event_id": None, "topic_id": q.get("topic_id"), "title": q.get("post_title")
                        or b.get("normalized_title"), "content_category": b.get("content_type"),
                        "urls": sorted(identity.canonical_urls(q.get("source_urls") or [])),
                        "recorded_at": q.get("scheduled_at") or q.get("created_at"), "file": "Publishing Queue"})
    coverage = {"source": f"persistent_storage:{snapshot['provider']}", "status": "available",
                "kinds": ["scheduled", "published"], "runs_inspected": len({r.get("run_id") for r in snapshot["logs"]}),
                "files_inspected": ["Topic Backlog", "Publishing Queue", "Published History"],
                "records": len(records), "errors": [],
                "limitations": ["only records already present in the configured store were inspected; earlier "
                                "or external publishing history may be missing",
                                "semantic equivalence beyond URL and title signals is judged by Claude"]}
    return records, coverage


# --------------------------------------------------------------------------- slots
def _local_time(day, hhmm: str, tz) -> datetime:
    hh, mm = map(int, hhmm.split(":"))
    return datetime(day.year, day.month, day.day, hh, mm, tzinfo=tz)


def slot_context(ctx: dict, snapshot: dict, now: datetime, in_flight: list[dict]) -> dict:
    """How many topics may be selected for generation in this run, and when each is expected to go out. Every run
    makes a full batch of new posts (`days_per_run` publishing days × `default_posts_per_day`, i.e. 3), whatever
    is already waiting; the new posts are expected after the waiting ones, one publishing day each."""
    pub = ctx["selection"]["publishing"]
    tz = ZoneInfo(pub["timezone"])
    local = now.astimezone(tz)
    per_day = int(pub["frequency"]["default_posts_per_day"])
    windows = []
    for d in range(int(pub["frequency"]["max_advance_days"]) + 1):
        day = (local + timedelta(days=d)).date()
        for w in pub["publishing_windows"]:
            end = _local_time(day, w["end"], tz)
            if end > local:
                windows.append({"window_id": w.get("id"), "date": day.isoformat(),
                                "slot_time": _local_time(day, w.get("preferred_time") or w["start"], tz).isoformat(),
                                "end": end.isoformat()})
    target = windows[0]["date"] if windows else None

    def local_date(value):
        dt = parse_date(value, now=now + timedelta(days=400)) if value else None
        return dt.astimezone(tz).date().isoformat() if dt else None

    live_queue = [q for q in snapshot["queue"] if q.get("publishing_status") not in QUEUE_DONE
                  and q.get("approval_status") != "rejected"]
    # every post not yet published takes one publishing day of the batch, scheduled or not
    scheduled = [q["post_id"] for q in live_queue if q.get("scheduled_at") and q.get("publishing_status") != "published"]
    unscheduled = [q["post_id"] for q in live_queue if not q.get("scheduled_at")
                   and q.get("publishing_status") != "published"]
    published_today = [p["post_id"] for p in snapshot["published"] if local_date(p.get("published_at")) == target
                       and p["post_id"] not in scheduled]
    queued_topics = {q.get("topic_id") for q in live_queue}
    pending_topics = [r["topic_id"] for r in in_flight if r["topic_id"] not in queued_topics
                      and r.get("status") != "published"]
    waiting = len(scheduled) + len(unscheduled) + len(pending_topics)
    committed = waiting + len(published_today)
    first_slot = {}                               # date -> the first publishing time still open that day
    for w in windows:
        first_slot.setdefault(w["date"], w["slot_time"])
    dates = list(first_slot)
    room_today = max(0, per_day - len(published_today))
    if not room_today:                            # today's posts are out: the batch starts tomorrow
        dates, room_today = dates[1:], per_day
    new_posts = int(pub["frequency"]["days_per_run"]) * per_day
    slots = [first_slot[d] for i, d in enumerate(dates) for _ in range(room_today if i == 0 else per_day)]
    open_slots = slots[waiting:waiting + new_posts]   # posts already waiting take the earliest slots
    available = len(open_slots)
    gen_max = int(ctx["selection"]["generation"]["max_posts_per_run"])
    slots_cfg = ctx["persistence"]["slots"]
    advance = int(slots_cfg.get("max_advance_evergreen_posts") or 0) if slots_cfg.get("prepare_evergreen_in_advance") else 0
    limit = min(gen_max, available)
    return {
        "timezone": pub["timezone"], "evaluated_at": local.isoformat(), "target_date": target,
        "default_posts_per_day": per_day, "days_per_run": int(pub["frequency"]["days_per_run"]),
        "max_posts_per_run": gen_max,
        "publish_slots": open_slots[:limit],          # expected publishing time of each newly selected topic
        "upcoming_windows": windows[:6],
        "commitments": {"scheduled_in_queue": scheduled, "unscheduled_in_queue": unscheduled,
                        "published_on_target_date": published_today, "selected_or_generating_topics": pending_topics,
                        "total": committed},
        "available_slots": available,
        "selection_limit": limit,
        "advance_evergreen_limit": min(advance, gen_max - limit),
        "note": ("selection_limit counts topics for this run's batch; more may be selected only as "
                 "evergreen advance preparation when enabled. n8n assigns publishing times."),
    }


# --------------------------------------------------------------------------- pool
def _expiry(row_or_topic_date: str | None, freshness_class: str, use_by: str | None, now, ctx) -> str | None:
    f = assess(row_or_topic_date, freshness_class, now, ctx)
    candidates = []
    if f["max_age_hours"] is not None and row_or_topic_date:
        dt, _ = parse_event_date(row_or_topic_date, now)
        if dt:
            candidates.append(dt + timedelta(hours=f["max_age_hours"]))
    from scripts.selection.evaluation_validator import parse_instant
    if parse_instant(use_by):
        candidates.append(parse_instant(use_by))
    return iso(min(candidates)) if candidates else None


def _earliest(a: str | None, b: str | None, now) -> str | None:
    da, db = (parse_date(a, now=now) if a else None), (parse_date(b, now=now) if b else None)
    if da and db:
        return a if da <= db else b
    return a or b


def _source_urls(topic: dict) -> list[str]:
    return [u for u in [(topic.get("primary_source") or {}).get("url")]
            + [s.get("url") for s in topic.get("supporting_sources") or []] if u]


def build_pool(*, run_id: str, current: list[dict], current_rejected: list[dict], eligibility: dict, check,
               snapshot: dict, ctx: dict, now: datetime, evidence: EvidenceStore,
               current_verified_at: str | None = None) -> dict:
    """The combined candidate pool.

    current: this run's Step 03 verified topics; eligibility: event_id -> check result for them;
    check(topic, evidence_ids) -> a fresh eligibility result (used for stored topics and for
    rediscovered topics whose first known event date is earlier).
    """
    pcfg = ctx["persistence"]
    creator = pcfg["creator_id"]
    rows = {r["topic_id"]: dict(r) for r in snapshot["backlog"]}
    expected = {tid: r.get("updated_at") for tid, r in rows.items()}
    archive = {a["topic_id"]: a for a in snapshot["archive"]}
    published_ids = {p.get("topic_id") for p in snapshot["published"] if p.get("topic_id")}
    queue_by_topic: dict[str, list] = {}
    for q in snapshot["queue"]:
        queue_by_topic.setdefault(q.get("topic_id"), []).append(q)
    queued_ids = {q.get("topic_id") for q in snapshot["queue"] if q.get("topic_id")
                  and q.get("publishing_status") not in QUEUE_DONE
                  and q.get("approval_status") != "rejected"}
    changes: dict[str, tuple[dict, str]] = {}          # topic_id -> (row, why)
    out = {"entries": [], "excluded": [], "expired": [], "reverification": [], "duplicates": [], "recovered": [],
           "verification_changes": [], "content_review_required": [], "not_offered": [], "warnings": []}

    def change(row, why):
        rows[row["topic_id"]] = row
        changes[row["topic_id"]] = (row, why)

    # 1. reservations and failures: reconcile with the queue before anything else
    for tid, row in list(rows.items()):
        if tid in published_ids and row.get("status") != "published":
            published = lifecycle.transition(row, "published", reason="confirmed in published history",
                                             now=now, run_id=run_id, reconcile=True)
            change(published, "confirmed publication")
            continue
        rec = lifecycle.recover(row, queue_by_topic.get(tid, []), now=now, run_id=run_id,
                                policy=pcfg["replacement_policy"], generation_absent=evidence.generation_absent(row))
        if rec:
            change(rec[0], rec[1])
            out["recovered"].append({"topic_id": tid, "title": row["normalized_title"], "from": row["status"],
                                     "to": rec[0]["status"], "action": rec[1]})

    # partial writes: rows written by a run that never recorded its execution log
    logged = {r["run_id"] for r in snapshot["logs"]}
    partial = sorted({r.get("last_run_id") for r in rows.values() if r.get("last_run_id")
                      and r["last_run_id"] not in logged and r["last_run_id"] != run_id})
    if partial:
        out["warnings"].append(f"backlog rows were written by runs without an execution log ({', '.join(partial)}): "
                               "an earlier write may be incomplete; run `execute_step04.py sync` for those runs")

    stored = [r for r in rows.values()]
    published_rows = snapshot["published"]
    claimed: dict[str, str] = {}                        # topic_id -> pool event_id of this run

    # 2. this run's verified topics
    for t in current:
        eid = t["event_id"]
        if eligibility[eid]["eligibility_status"] != "eligible":
            continue
        item = identity.topic_item(t)
        same_run = next(((e, identity.compare(item, identity.topic_item(e["topic"])))
                         for e in out["entries"]
                         if (identity.compare(item, identity.topic_item(e["topic"])) or {}).get("signal") in identity.STRONG), None)
        if same_run:
            earlier, match = same_run
            earlier["extra_urls"] = sorted(set(earlier.get("extra_urls") or []) | set(_source_urls(t)))
            out["excluded"].append({"event_id": eid, "title": t["normalized_title"],
                                    "reason": "same event as another current candidate", "match": match})
            out["duplicates"].append({"event_id": eid, "kind": "same_event_in_run", "topic_id": earlier["topic_id"]})
            continue
        b_matches = identity.match(item, stored, "topic_id")
        p_matches = identity.match(item, published_rows, "post_id", title_key="post_title")
        b_strong = identity.strong(b_matches)
        if len(b_strong) > 1:
            raise StorageConflict(f"{eid}: multiple stored topics match the same event; reconcile identities first")
        possible = [m for m in b_matches + p_matches if m["signal"] == "possible"]
        if identity.strong(p_matches) or (b_strong and (b_strong[0]["topic_id"] in published_ids
                                                        or rows[b_strong[0]["topic_id"]]["status"] == "published")):
            m = (identity.strong(p_matches) or b_strong)[0]
            out["excluded"].append({"event_id": eid, "title": t["normalized_title"], "reason": "already_published",
                                    "match": m})
            out["duplicates"].append({"event_id": eid, "kind": "already_published", "match": m})
            continue
        entry = {"pool_id": eid, "origin": "current_run", "source_run_id": run_id, "topic": t, "row": None,
                 "eligibility": eligibility[eid], "possible_matches": possible, "evidence_reference":
                 EvidenceStore.reference(run_id, t), "verified_at": current_verified_at}
        if b_strong:
            row = rows[b_strong[0]["topic_id"]]
            tid = row["topic_id"]
            merged = dict(row)
            merged["supporting_source_urls"] = sorted(set(row.get("supporting_source_urls") or [])
                                                      | set(_source_urls(t)))
            merged["last_discovered_at"] = iso(now)
            merged["discovery_run_ids"] = sorted(set(row.get("discovery_run_ids") or []) | {run_id})
            if tid in claimed:
                out["excluded"].append({"event_id": eid, "title": t["normalized_title"], "reason":
                                        f"same stored event as {claimed[tid]} in this run", "match": b_strong[0]})
                out["duplicates"].append({"event_id": eid, "kind": "same_event_in_run", "topic_id": tid})
                change(merged, "additional source for a stored event")
                continue
            status = row["status"]
            reconsider = (archive.get(tid) or {}).get("reconsideration_allowed")
            if status in lifecycle.IN_FLIGHT or tid in queued_ids:
                change(merged, "rediscovered while content is in progress: sources recorded")
                out["excluded"].append({"event_id": eid, "title": t["normalized_title"], "reason": "already_committed",
                                        "topic_id": tid, "status": status})
                out["duplicates"].append({"event_id": eid, "kind": "already_committed", "topic_id": tid})
                continue
            if status in lifecycle.CLOSED + ("awaiting_verification",) and not (
                    status in ("archived", "rejected", "expired", "awaiting_verification")
                    and (reconsider or status == "awaiting_verification")):
                change(merged, f"rediscovered; stays {status} (reconsideration not allowed)")
                out["excluded"].append({"event_id": eid, "title": t["normalized_title"], "reason": f"stored_{status}",
                                        "topic_id": tid})
                out["duplicates"].append({"event_id": eid, "kind": f"stored_{status}", "topic_id": tid})
                continue
            # same event: keep the stored identity and its first known event date
            first = _earliest(row.get("event_date"), item["event_date"], now)
            if first != item["event_date"] and first:
                t = copy.deepcopy(t)
                t["original_event_date"] = {**(t.get("original_event_date") or {}), "value": first,
                                            "note": "earliest event date already stored for this topic"}
                entry["topic"] = t
                entry["eligibility"] = check(t, evidence.evidence_ids(entry["evidence_reference"]))
                if entry["eligibility"]["eligibility_status"] != "eligible":
                    expired = lifecycle.transition(merged, "expired", reason="rediscovered, but the event is no longer "
                                                   "fresh from its first known date", now=now, run_id=run_id)
                    change(expired, "expired")
                    out["expired"].append({"topic_id": tid, "title": row["normalized_title"],
                                           "reason": "; ".join(entry["eligibility"]["reasons"])})
                    continue
            entry.update(origin="rediscovered", row=merged, topic_id=tid)
            claimed[tid] = eid
            out["duplicates"].append({"event_id": eid, "kind": "rediscovered", "topic_id": tid,
                                      "match": b_strong[0]})
            changes.pop(tid, None)        # finalize writes the evaluated row
        else:
            fp = item["fingerprint"]
            tid = identity.new_topic_id(creator, fp, (t.get("primary_source") or {}).get("url"))
            if tid in rows or tid in claimed:
                tid = identity.new_topic_id(creator, fp + "|" + run_id + eid, None)
            entry["topic_id"] = tid
            claimed[tid] = eid
        out["entries"].append(entry)

    # 3. this run's rejected topics that contradict or outdate a stored topic
    for t in current_rejected:
        new_state = STEP03_STATUS_STATE.get(t.get("verification_status"))
        if not new_state:
            continue
        for m in identity.strong(identity.match(identity.topic_item(t), list(rows.values()), "topic_id")):
            row = rows[m["topic_id"]]
            if row["status"] in lifecycle.IN_FLIGHT:
                out["content_review_required"].append({"topic_id": row["topic_id"], "status": row["status"],
                                                       "reason": f"new verification is {t['verification_status']}"})
                continue
            if row["status"] not in lifecycle.ACTIVE:
                continue
            updated = lifecycle.transition({**row, "verification_status": t["verification_status"]}, new_state,
                                           reason=f"Step 03 of {run_id} found the event {t['verification_status']}: "
                                                  f"{(t.get('verification_reason') or '')[:200]}",
                                           now=now, run_id=run_id)
            change(updated, "verification changed")
            out["verification_changes"].append({"topic_id": row["topic_id"], "title": row["normalized_title"],
                                                "verification_status": t["verification_status"], "to": new_state})

    # A rejected verification for an event must win over an eligible duplicate from this run.
    invalidated = {c["topic_id"] for c in out["verification_changes"]}
    retained = []
    for entry in out["entries"]:
        if entry["topic_id"] in invalidated:
            out["excluded"].append({"event_id": entry["pool_id"], "topic_id": entry["topic_id"],
                                    "reason": "new verification invalidated stored event"})
        else:
            retained.append(entry)
    out["entries"] = retained

    # 4. stored active topics not seen in this run
    taken = {e.get("topic_id") for e in out["entries"]}
    reverify = pcfg["reverification_after_days"]
    candidates = []
    for tid, row in rows.items():
        if tid in taken or row["status"] not in lifecycle.ACTIVE or tid in published_ids or tid in queued_ids:
            continue
        cls = row.get("freshness_class") or ""
        fresh = assess(row.get("event_date"), cls, now, ctx)
        from scripts.selection.evaluation_validator import parse_instant
        expires = parse_instant(row.get("expires_at"))
        if fresh["status"] == "stale" or (expires and expires <= now):
            why = (f"freshness window ended (age {fresh['age_hours_min']}h, limit {fresh['max_age_hours']}h)"
                   if fresh["status"] == "stale" else f"use-by time {row['expires_at']} passed")
            change(lifecycle.transition(row, "expired", reason=why, now=now, run_id=run_id), "expired")
            out["expired"].append({"topic_id": tid, "title": row["normalized_title"], "reason": why})
            continue
        verified = parse_date(row.get("last_verified_at"), now=now) if row.get("last_verified_at") else None
        days = reverify.get(cls)
        if verified is None or (days and now - verified > timedelta(days=days)):
            why = (f"verification from {row.get('last_verified_at')} is older than {days} days for {cls}; "
                   "re-verify in Step 03 before automatic selection")
            change(lifecycle.transition(row, "awaiting_verification", reason=why, now=now, run_id=run_id),
                   "reverification required")
            out["reverification"].append({"topic_id": tid, "title": row["normalized_title"], "reason": why,
                                          "evidence_reference": row.get("evidence_reference")})
            continue
        ref = row.get("evidence_reference")
        topic = evidence.load_topic(ref)
        if topic is None:
            out["excluded"].append({"topic_id": tid, "title": row["normalized_title"],
                                    "reason": "evidence_unavailable", "evidence_reference": ref})
            out["warnings"].append(f"{tid}: stored evidence {ref and ref.get('run_id')} is not readable from the "
                                   "evidence root; the topic was not offered")
            continue
        topic["source_event_id"] = topic["event_id"]
        topic["event_id"] = tid
        topic["original_event_date"] = {**(topic.get("original_event_date") or {}), "value": row.get("event_date")}
        elig = check(topic, evidence.evidence_ids(ref))
        if elig["eligibility_status"] != "eligible":
            why = "; ".join(elig["reasons"])
            change(lifecycle.transition(row, "awaiting_verification", reason=why, now=now, run_id=run_id),
                   "no longer eligible")
            out["reverification"].append({"topic_id": tid, "title": row["normalized_title"], "reason": why,
                                          "evidence_reference": ref})
            continue
        candidates.append({"pool_id": tid, "topic_id": tid, "origin": "backlog", "source_run_id": ref["run_id"],
                           "topic": topic, "row": row, "eligibility": elig, "possible_matches": [],
                           "evidence_reference": ref})
    candidates.sort(key=lambda e: (-(e["row"].get("latest_score") or 0), e["topic_id"]))
    limit = pcfg["backlog"]["max_pool_backlog_topics"]
    out["entries"] += candidates[:limit]
    out["not_offered"] = [{"topic_id": e["topic_id"], "title": e["row"]["normalized_title"],
                           "latest_score": e["row"].get("latest_score"), "reason": "pool limit"}
                          for e in candidates[limit:]]
    out["changes"] = changes
    out["expected"] = expected
    out["rows"] = rows
    out["in_flight"] = [r for r in rows.values() if r["status"] in lifecycle.IN_FLIGHT]
    return out


# --------------------------------------------------------------------------- finalize planning
def _archive_row(row: dict, reason: str, now: datetime, reconsider: bool) -> dict:
    return {"topic_id": row["topic_id"], "event_fingerprint": row.get("event_fingerprint"),
            "normalized_title": row.get("normalized_title"), "category": row.get("category"),
            "last_score": row.get("latest_score"), "previous_status": (row.get("status_history") or [{}])[-1].get("from")
            if row.get("status_history") else None, "archive_reason": reason[:500],
            "verification_status": row.get("verification_status"),
            "source_urls": sorted({u for u in [row.get("primary_source_url")] + list(row.get("supporting_source_urls")
                                                                                       or []) if u}),
            "evidence_reference": row.get("evidence_reference"), "first_discovered_at": row.get("first_discovered_at"),
            "archived_at": iso(now), "source_run_id": row.get("source_run_id"), "reconsideration_allowed": reconsider}


def _new_row(entry: dict, creator: str, now: datetime) -> dict:
    t = entry["topic"]
    date = (t.get("original_event_date") or {}).get("value")
    return {"topic_id": entry["topic_id"], "creator_id": creator,
            "event_fingerprint": identity.event_fingerprint(t["normalized_title"], date, t.get("category")),
            "normalized_title": t["normalized_title"], "status": "discovered", "source_run_id": entry["source_run_id"],
            "first_discovered_at": iso(now), "created_at": iso(now), "event_date": date,
            "discovery_run_ids": [entry["source_run_id"]], "status_history": []}


def plan_updates(*, run_id: str, pool: dict, ranked: list[dict], evaluations: dict, ctx: dict, now: datetime,
                 report: dict, research_candidates: int | None, current_verified: int) -> dict:
    """Rows to write after a successful finalize. Nothing is written here."""
    pcfg = ctx["persistence"]
    creator = pcfg["creator_id"]
    minimum = ctx["selection"]["minimum_selection_score"]
    evs = {e["event_id"]: e for e in evaluations["evaluations"]}
    entries = {e["pool_id"]: e for e in pool["entries"]}
    rows = {tid: row for tid, (row, _) in pool["changes"].items()}
    archive_rows = {}
    for tid, (row, why) in pool["changes"].items():
        if row["status"] in ("expired", "rejected", "archived", "superseded"):
            archive_rows[tid] = _archive_row(row, row.get("status_reason") or why, now,
                                             reconsider=row["status"] == "rejected")
    merges: dict[str, set] = {}
    for r in ranked:
        e = entries[r["event_id"]]
        ev = evs[r["event_id"]]
        t = e["topic"]
        base = dict(e["row"]) if e["row"] else _new_row(e, creator, now)
        status = r["selection_status"]
        dup = ev["duplicate_assessment"]
        if status == "rejected_duplicate" and e["origin"] != "backlog" and (dup.get("duplicate_of") or "").startswith("tp-"):
            merges.setdefault(dup["duplicate_of"], set()).update(_source_urls(t))
            continue                                   # the stored topic absorbs this coverage
        date = (t.get("original_event_date") or {}).get("value")
        fresh = r["freshness_assessment"]
        row = {**base,
               "creator_id": creator, "normalized_title": t["normalized_title"],
               "event_summary": (t.get("event_summary") or "")[:1000], "category": t.get("category"),
               "content_type": r["content_mix"], "freshness_class": fresh["freshness_at_selection"]["freshness_class"],
               "event_date": _earliest(base.get("event_date"), date, now),
               "last_evaluated_at": iso(now),
               "expires_at": _expiry(_earliest(base.get("event_date"), date, now),
                                     fresh["freshness_at_selection"]["freshness_class"], fresh.get("use_by"), now, ctx),
               "verification_status": t["verification_status"], "verification_confidence": t["verification_confidence"],
               "primary_source_url": (t.get("primary_source") or {}).get("url") or base.get("primary_source_url"),
               "supporting_source_urls": sorted(set(base.get("supporting_source_urls") or []) | set(_source_urls(t))
                                                | set(e.get("extra_urls") or [])),
               "evidence_reference": e["evidence_reference"],
               "previous_score": base.get("latest_score"), "latest_score": r["total_score"],
               "score_breakdown": {k: v["score"] for k, v in r["scoring_breakdown"].items()},
               "score_change_reason": (ev.get("score_change_reason") or "").strip() or None,
               "selection_priority": r["rank"], "content_opportunity": r["content_opportunity"][:1000],
               "last_run_id": run_id, "time_sensitivity": fresh["time_sensitivity"],
               "related_topic_id": dup.get("related_topic_id") or base.get("related_topic_id")}
        if e["origin"] != "backlog":
            row["last_discovered_at"] = iso(now)
            row["last_verified_at"] = t.get("verified_at") or e.get("verified_at")
            row["discovery_run_ids"] = sorted(set(base.get("discovery_run_ids") or []) | {run_id})
        reason = r["selection_reason"]
        if status == "selected":
            row = lifecycle.reserve(row, run_id=run_id, now=now, ttl_hours=pcfg["reservations"]["ttl_hours"],
                                    reason=reason)
            row["related_post_id"] = f"{run_id}/{r['post_id']}" if r.get("post_id") else None
        elif status == "reserve":
            target = "available" if r["total_score"] >= minimum else "reserve"
            row = lifecycle.transition(row, target, reason=reason, now=now, run_id=run_id)
        else:
            target = DISPOSITION_STATE[status]
            row = lifecycle.transition(row, target, reason=reason, now=now, run_id=run_id)
            policy = pcfg["backlog"]["archive_dispositions"].get(status) or {}
            archive_rows[row["topic_id"]] = _archive_row(row, f"{status}: {reason}", now,
                                                         bool(policy.get("reconsideration_allowed")))
        rows[row["topic_id"]] = row

    for tid, urls in merges.items():
        target = rows.get(tid) or dict(pool["rows"].get(tid) or {})
        if target:
            target["supporting_source_urls"] = sorted(set(target.get("supporting_source_urls") or []) | urls)
            target["last_discovered_at"] = iso(now)
            rows[tid] = target

    # capacity: archive the weakest active topics above the configured maximum
    active = [r for r in {**pool["rows"], **rows}.values() if r["status"] in lifecycle.ACTIVE]
    excess = len(active) - pcfg["backlog"]["max_active_topics"]
    if excess > 0:
        for r in sorted(active, key=lambda r: (r.get("latest_score") or 0, r["topic_id"]))[:excess]:
            archived = lifecycle.transition(r, "archived", reason="backlog capacity: lowest current score",
                                            now=now, run_id=run_id)
            rows[r["topic_id"]] = archived
            archive_rows[r["topic_id"]] = _archive_row(archived, "backlog capacity", now, True)

    for row in rows.values():
        row["updated_at"] = iso(now)
        row.setdefault("creator_id", creator)
        row["last_run_id"] = run_id
    counts = report["counts"]
    log_row = {
        "run_id": run_id, "creator_id": creator, "execution_date": now.astimezone(
            ZoneInfo(ctx["selection"]["publishing"]["timezone"])).date().isoformat(),
        "started_at": report["started_at"], "finished_at": report["finished_at"],
        "duration_seconds": report["duration_seconds"], "new_research_candidates": research_candidates,
        "new_verified_topics": current_verified,
        "existing_backlog_topics": sum(1 for e in pool["entries"] if e["origin"] == "backlog"),
        "combined_eligible_topics": counts["eligible_topics"],
        "duplicate_topics": len(pool["duplicates"]) + sum(1 for r in ranked if r["selection_status"] == "rejected_duplicate"),
        "expired_topics": len(pool["expired"]), "selected_topics": counts["selected_topics"],
        "reserve_topics": counts["reserve_topics"], "rejected_topics": counts["rejected_topics"],
        "generated_posts": 0, "execution_status": report["outcome"],
        "additional_api_cost": report["external_api_charges"]["estimated_usd"],
        "warnings": report["warnings"][:20], "errors": [], "run_reference": f"runs/{run_id}",
    }
    return {"run_id": run_id, "generated_at": iso(now),
            "backlog_rows": sorted(rows.values(), key=lambda r: r["topic_id"]),
            "archive_rows": sorted(archive_rows.values(), key=lambda r: r["topic_id"]),
            "execution_log_row": log_row,
            "expected_versions": {tid: pool["expected"].get(tid) for tid in rows}}


# --------------------------------------------------------------------------- writing
class RunLock:
    """Single-writer guard on this machine (the scheduler must still serialise runs across machines)."""

    def __init__(self, path: Path, stale_seconds: int = 3600):
        self.path, self.stale = Path(path), stale_seconds

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            raise StorageConflict(f"{self.path.name} exists; reconcile its owner before removing it. "
                                  "Runs for one creator must not overlap")
        os.write(fd, f"{os.getpid()} {iso(datetime.now().astimezone())}".encode())
        os.close(fd)
        return self

    def __exit__(self, *exc):
        self.path.unlink(missing_ok=True)


def apply_updates(store: Store, updates: dict, *, lock_dir: Path, verify_snapshot=None) -> dict:
    """Write the planned rows: backlog first, archive second, run log last (its presence marks a
    complete write). Refuses when a stored row changed since prepare, unless this run wrote it."""
    run_id = updates["run_id"]
    with RunLock(Path(lock_dir) / f"{updates['execution_log_row']['creator_id']}.lock"):
        if verify_snapshot is not None:
            verify_snapshot()
        current = {r["topic_id"]: r for r in store.read("topic_backlog")}
        planned = {r["topic_id"]: r for r in updates["backlog_rows"]}
        expected = {}
        for tid, seen in updates["expected_versions"].items():
            now_row = current.get(tid)
            if now_row is not None and now_row.get("last_run_id") == run_id:
                if any(now_row.get(k) != value for k, value in planned[tid].items()):
                    raise StorageConflict(f"Topic Backlog row {tid} was changed after this run's partial write")
                expected[tid] = now_row.get("updated_at")          # our own earlier (partial) write
            elif (now_row.get("updated_at") if now_row else None) != seen:
                raise StorageConflict(f"Topic Backlog row {tid} changed since prepare; rerun prepare")
            else:
                expected[tid] = seen
        results = [store.upsert("topic_backlog", updates["backlog_rows"], expected=expected),
                   store.upsert("archive", updates["archive_rows"]),
                   store.upsert("execution_logs", [updates["execution_log_row"]])]
    return {"provider": store.provider, "writes": results}
