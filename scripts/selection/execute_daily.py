"""Persistent Step 04: init, prepare, finalize and recover an interrupted write.

Claude supplies the semantic evaluations between prepare and finalize. The provider is
explicitly configured; an unavailable provider always blocks selection. A scheduler must
serialize entire executions per creator, including the editorial evaluation interval.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.persistence import backlog, identity
from scripts.persistence import content_history, content_sheet
from scripts.persistence.store import open_store, StorageConflict, StorageUnavailable
from scripts.research.config_loader import build_selection_context, ConfigError
from scripts.research.date_normalizer import iso, utcnow, parse_date
from scripts.research.schema import validate_document
from scripts.selection import eligibility_validator as eligibility, history_checker, topic_ranker, result_validator
from scripts.selection.evaluation_validator import check_evaluations, EvaluationError, parse_instant
from scripts.selection.execute_step04 import (BlockedError, load_step03, previous_step_hashes, changed_files,
                                              topic_view)
from scripts.utils.run_paths import DEFAULT_RUNS_DIR, SKILL_ROOT, read_json, resolve_run, step_data_dir, write_json


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def log_event(out, event, **details):
    out.mkdir(parents=True, exist_ok=True)
    with (out / "execution.log").open("a", encoding="utf-8") as log:
        log.write(json.dumps({"at": iso(utcnow()), "event": event, **details}, ensure_ascii=False) + "\n")


def evidence_store(ctx, runs_dir):
    root = Path(ctx["persistence"]["evidence_storage"]["root"])
    return backlog.EvidenceStore(runs_dir if root == Path("runs") else root if root.is_absolute() else SKILL_ROOT / root)


def prepare(run_dir, ctx, store, *, runs_dir=DEFAULT_RUNS_DIR, now=None):
    now = now or utcnow()
    out = step_data_dir(run_dir, "04")
    if out.exists():
        raise FileExistsError(f"{out} already exists; use a new run")
    verified, _ = load_step03(run_dir)
    snapshot = backlog.load_snapshot(store, ctx["persistence"]["creator_id"])
    evidence = evidence_store(ctx, runs_dir)
    def check(topic, ids):
        return {**eligibility.check_topic(topic, ids, now, ctx), "review_flags": eligibility.review_flags(topic)}
    checks = {t["event_id"]: check(t, evidence.evidence_ids(backlog.EvidenceStore.reference(run_dir.name, t)))
              for t in verified["topics"]}
    verified_at = parse_date(verified.get("generated_at"), now=now)
    for topic in verified["topics"]:
        result = checks[topic["event_id"]]
        cls = (topic.get("freshness_status") or {}).get("freshness_class")
        max_days = ctx["persistence"]["reverification_after_days"].get(cls)
        if verified_at is None or (max_days and now - verified_at > timedelta(days=max_days)):
            result["reasons"].append("Step 03 verification is undated or exceeds the configured reverification interval")
            result["eligibility_status"] = "ineligible"
    rejected_path = step_data_dir(run_dir, "03") / "rejected_topics.json"
    rejected = read_json(rejected_path).get("topics", []) if rejected_path.exists() else []
    pool = backlog.build_pool(run_id=run_dir.name, current=verified["topics"], current_rejected=rejected,
                              eligibility=checks, check=check, snapshot=snapshot, ctx=ctx, now=now,
                              evidence=evidence, current_verified_at=verified.get("generated_at"))
    if any("without an execution log" in warning for warning in pool["warnings"]):
        raise StorageConflict("an earlier persistence write may be incomplete; reconcile it before preparing")
    if pool["content_review_required"]:
        write_json(out / "content_review_required.json", {"run_id": run_dir.name,
                   "items": pool["content_review_required"],
                   "reason": "New verification affects in-flight content; reconcile it before selection."})
        raise StorageConflict("new verification affects in-flight content; reconcile the publishing queue before selection")
    slots = backlog.slot_context(ctx, snapshot, now, pool["in_flight"])
    records, persistent_coverage = backlog.history_records(snapshot)
    local_records, local_coverage = history_checker.local_run_history(runs_dir, run_dir.name)
    records += local_records
    coverage = [persistent_coverage, local_coverage]
    topics = [e["topic"] for e in pool["entries"]]
    related = history_checker.related_topics(topics)
    histories = {}
    views = []
    for e in pool["entries"]:
        eid = e["pool_id"]
        matches = history_checker.match_history(e["topic"], records)
        covering = [m for m in matches if not (m["source"] == "local_runs" and m["kind"] == "selected")]
        signal = history_checker.duplicate_signal(covering)
        if signal == "none" and matches:
            signal = "discovered_before"
        h = {"signal": signal, "matches": matches}
        histories[eid] = h
        views.append({**topic_view(e["topic"], e["eligibility"], h, related[eid]),
                      "topic_id": e["topic_id"], "origin": e["origin"],
                      "previous_score": (e["row"] or {}).get("latest_score"),
                      "possible_matches": e["possible_matches"], "evidence_reference": e["evidence_reference"]})
    head = {"schema_version": "1.0", "run_id": run_dir.name, "generated_at": iso(now)}
    state = {**head, "started_at": iso(utcnow()), "config_fingerprint": ctx["selection"]["config_fingerprint"],
             "previous_step_files": previous_step_hashes(run_dir), "snapshot_digest": digest(snapshot),
             "local_history_digest": digest({"records": local_records, "coverage": local_coverage}),
             "pool": pool, "history": histories, "coverage": coverage, "slots": slots,
             "current_checks": checks}
    sel = ctx["selection"]
    ineligible = [{"event_id": t["event_id"], "normalized_title": t.get("normalized_title"),
                   "reasons": checks[t["event_id"]]["reasons"]} for t in verified["topics"]
                  if checks[t["event_id"]]["eligibility_status"] != "eligible"]
    context = {**head, "creator": {**ctx["creator"], **sel["creator"]},
               "content_preferences": sel["content_preferences"],
               "scoring": {k: sel[k] for k in ("criteria", "max_total_score", "thresholds", "minimum_selection_score",
                                                  "scoring_rules", "hard_rejections")}
                          | {"tie_break_rule": topic_ranker.tie_break_rule(sel["criteria"])},
               "generation": sel["generation"], "content_mix": sel["content_mix"], "freshness_policy": ctx["freshness"],
               "publishing": {**sel["publishing"], "upcoming_windows": slots["upcoming_windows"], "slot_context": slots},
               "history": {"check_status": "partial", "sources": coverage,
                           "previous_selections_by_category": history_checker.category_history(
                               [r for r in records if r["source"] != "local_runs"]),
                           # real LinkedIn results by category, only once enough posts are measured; a tie-breaker
                           "performance": content_history.history(ctx["persistence"], store=store)["performance"]},
               "step03": {"input_topics": len(verified["topics"])},
               "counts": {"input_topics": len(verified["topics"]) + sum(e["origin"] == "backlog" for e in pool["entries"]),
                          "eligible_topics": len(views), "ineligible_topics": len(ineligible)}}
    eligible_doc = {**head, "topics": views, "ineligible": ineligible}
    for name, doc, definition in (("selection_context.json", context, "selection_context"),
                                  ("eligible_topics.json", eligible_doc, "eligible_topics")):
        errors = validate_document(doc, definition, "topic.schema.json")
        if errors:
            raise ValueError(f"{name} schema: {errors[0]}")
    write_json(out / "selection_context.json", context)
    write_json(out / "eligible_topics.json", eligible_doc)
    write_json(out / "backlog_snapshot.json", snapshot)
    write_json(out / "combined_topic_pool.json", {**head, "topics": views})
    write_json(out / "cross_run_duplicates.json", pool["duplicates"])
    write_json(out / "expired_topics.json", pool["expired"])
    write_json(out / "pool_exclusions.json", {"ineligible_current": [checks[t["event_id"]] for t in verified["topics"]
                                                             if checks[t["event_id"]]["eligibility_status"] != "eligible"],
                                              "other_exclusions": pool["excluded"],
                                              "awaiting_reverification": pool["reverification"],
                                              "not_offered_due_to_limit": pool["not_offered"]})
    write_json(out / "publishing_slot_context.json", slots)
    write_json(out / "execution_state.json", state)
    log_event(out, "prepared", eligible=len(views), selection_limit=slots["selection_limit"], provider=store.provider)
    return {"status": "prepared", "pool_size": len(views), "selection_limit": slots["selection_limit"],
            "warnings": pool["warnings"], "output_dir": str(out)}


def finalize(run_dir, ctx, store, evaluations, *, now=None):
    now = now or utcnow()
    out = step_data_dir(run_dir, "04")
    state = read_json(out / "execution_state.json")
    if (out / "backlog_updates.json").exists():
        raise FileExistsError("finalization already started; reconcile or sync the saved update plan")
    if state["config_fingerprint"] != ctx["selection"]["config_fingerprint"]:
        raise StorageConflict("configuration changed since preparation")
    if changed_files(run_dir, state["previous_step_files"]):
        raise StorageConflict("previous step files changed since preparation")
    local_records, local_coverage = history_checker.local_run_history(run_dir.parent, run_dir.name)
    if digest({"records": local_records, "coverage": local_coverage}) != state["local_history_digest"]:
        raise StorageConflict("local history changed since preparation; prepare a new run")
    snapshot = backlog.load_snapshot(store, ctx["persistence"]["creator_id"])
    if digest(snapshot) != state["snapshot_digest"]:
        raise StorageConflict("persistent state changed since preparation; prepare a new run")
    entries = state["pool"]["entries"]
    eligible = {e["pool_id"]: e["topic"] for e in entries}
    checked = {}
    evidence = evidence_store(ctx, run_dir.parent)
    for e in entries:
        checked[e["pool_id"]] = {**eligibility.check_topic(e["topic"], evidence.evidence_ids(e["evidence_reference"]), now, ctx),
                                  "review_flags": eligibility.review_flags(e["topic"])}
        verified_time = e.get("verified_at") or (e.get("row") or {}).get("last_verified_at")
        verified_time = parse_date(verified_time, now=now) if verified_time else None
        cls = (e["topic"].get("freshness_status") or {}).get("freshness_class")
        days = ctx["persistence"]["reverification_after_days"].get(cls)
        if verified_time is None or (days and now - verified_time > timedelta(days=days)):
            raise StorageConflict(f"{e['pool_id']} requires reverification before selection")
        if checked[e["pool_id"]]["eligibility_status"] != "eligible":
            raise StorageConflict(f"{e['pool_id']} is no longer eligible; prepare a new run")
    prepared = {"run_id": run_dir.name, "eligible": eligible, "eligibility": checked,
                "history": state["history"], "ineligible_ids": set(), "history_check_status": "partial"}
    evaluation_ctx = copy.deepcopy(ctx)
    if state["slots"]["selection_limit"] == 0:
        # Capacity is a hard constraint even when ordinary runs should not be skipped.
        evaluation_ctx["selection"]["generation"]["allow_skip_run"] = True
    ranked, checks = check_evaluations(evaluations, prepared=prepared, ctx=evaluation_ctx, now=now, selected_at=iso(now))
    selected = [r for r in ranked if r["selection_status"] == "selected"]
    if len(selected) > state["slots"]["selection_limit"]:
        checks["selection_limit"].append("selected topics exceed the publishing slots this run may fill")
    publish_slots = state["slots"]["publish_slots"]
    for i, result in enumerate(selected):          # published in this order, one slot each
        deadline = parse_instant(result["freshness_assessment"].get("use_by"))
        slot = parse_instant(publish_slots[i]) if i < len(publish_slots) else None
        if deadline and slot and deadline <= max(now, slot):
            checks["freshness_constraints"].append(f"{result['event_id']}: expires before the publishing opportunity")
        topic = eligible[result["event_id"]]
        cls = checked[result["event_id"]]["freshness_now"]["freshness_class"]
        expiry = backlog._expiry((topic.get("original_event_date") or {}).get("value"), cls,
                                result["freshness_assessment"].get("use_by"), now, ctx)
        expiry_time = parse_instant(expiry)
        if expiry_time and slot and expiry_time <= max(now, slot):
            checks["freshness_constraints"].append(f"{result['event_id']}: configured freshness expires before publishing")
    eval_by_id = {e["event_id"]: e for e in evaluations.get("evaluations", [])}
    for e in entries:
        old = (e["row"] or {}).get("latest_score")
        result = next((r for r in ranked if r["event_id"] == e["pool_id"]), None)
        if result and old is not None and abs(result["total_score"] - old) >= ctx["persistence"]["backlog"]["significant_score_change"]:
            if not (eval_by_id[e["pool_id"]].get("score_change_reason") or "").strip():
                checks["justifications_present"].append(f"{e['pool_id']}: significant score change needs a reason")
    if any(checks.values()):
        raise EvaluationError(checks)
    for r in ranked:
        entry = next(e for e in entries if e["pool_id"] == r["event_id"])
        r["step03_reference"]["run_id"] = entry["source_run_id"]
        r["topic_id"] = entry["topic_id"]
        r["persistence"] = {"topic_id": entry["topic_id"], "origin": entry["origin"],
                            "previous_score": (entry["row"] or {}).get("latest_score"),
                            "score_change_reason": eval_by_id[r["event_id"]].get("score_change_reason")}
    head = {"schema_version": "1.0", "run_id": run_dir.name, "generated_at": iso(now)}
    selected_doc = {**head, "step": "04", "selection_reasoning": evaluations["selection_reasoning"], "topics": selected}
    errors = validate_document(selected_doc, None, "topic.schema.json")
    if errors:
        raise ValueError(f"selected topics schema: {errors[0]}")
    slot_blocked = state["slots"]["selection_limit"] == 0
    outcome = "success_with_warnings" if selected or slot_blocked else "no_suitable_topics"
    warnings = list(state["pool"]["warnings"])
    if slot_blocked:
        warnings.append("No publishing slot is free in this run's batch; suitable topics may remain in the backlog.")
    finished = utcnow()
    started_at = state.get("started_at", state["generated_at"])
    duration = round((finished - datetime.fromisoformat(started_at.replace("Z", "+00:00"))).total_seconds(), 3)
    rejected_path = step_data_dir(run_dir, "03") / "rejected_topics.json"
    rejected_count = len(read_json(rejected_path).get("topics", [])) if rejected_path.exists() else 0
    report = result_validator.build_report(
        run_id=run_dir.name, outcome=outcome, started_at=started_at, finished_at=iso(finished), duration=duration,
        phases={}, input_ids=[e["pool_id"] for e in entries], ranked=ranked, ineligible=[],
        coverage=state["coverage"], history_status="partial", reasoning=evaluations["selection_reasoning"],
        warnings=warnings, errors=[], ctx=ctx, step03_rejected=rejected_count,
        fingerprint={"prepare": state["config_fingerprint"], "finalize": ctx["selection"]["config_fingerprint"],
                     "changed_since_prepare": False})
    report["external_api_charges"]["note"] = ("No paid research API was used by this path; "
                                                "Google Sheets quota and Claude execution costs are excluded.")
    updates = backlog.plan_updates(run_id=run_dir.name, pool=state["pool"], ranked=ranked,
                                   evaluations=evaluations, ctx=ctx, now=now, report=report,
                                   research_candidates=None, current_verified=len(load_step03(run_dir)[0]["topics"]))
    scoring = ctx["selection"]
    ranked_by_id = {r["event_id"]: r for r in ranked}
    exclusions = {e["event_id"]: e for e in state["pool"]["excluded"] if e.get("event_id")}
    dispositions = []
    for event_id, check in state["current_checks"].items():
        if event_id in ranked_by_id:
            r = ranked_by_id[event_id]
            dispositions.append({"event_id": event_id, "selection_status": r["selection_status"],
                                 "reason": r["selection_reason"]})
        else:
            exclusion = exclusions.get(event_id, {})
            reason = exclusion.get("reason") or "; ".join(check["reasons"]) or "excluded during backlog preparation"
            status = "rejected_duplicate" if reason in ("already_published", "already_committed", "same event as another current candidate") else "ineligible"
            dispositions.append({"event_id": event_id, "selection_status": status, "reason": reason})
    bundle = {"topic_evaluations.json": {**head, "evaluated_by": evaluations.get("evaluated_by") or "claude",
                                         "selection_reasoning": evaluations["selection_reasoning"],
                                         "evaluations": evaluations["evaluations"]},
              "ranked_topics.json": {**head, "tie_break_rule": topic_ranker.tie_break_rule(scoring["criteria"]),
                                     "topics": ranked},
              "topic_scores.json": {**head, "criteria": scoring["criteria"], "max_total_score": scoring["max_total_score"],
                                    "thresholds": scoring["thresholds"],
                                    "minimum_selection_score": scoring["minimum_selection_score"],
                                    "scores": [{k: r[k] for k in ("event_id", "normalized_title", "scoring_breakdown",
                                                                  "score_justifications", "total_score", "score_band")}
                                               for r in ranked]},
              "reserve_topics.json": {**head, "topics": [r for r in ranked if r["selection_status"] == "reserve"]},
              "rejected_topics.json": {**head, "topics": [r for r in ranked if r["selection_status"].startswith("rejected_")]},
              "topic_reservations.json": [r for r in updates["backlog_rows"] if r["status"] == "selected"],
              "input_dispositions.json": {**head, "topics": dispositions},
              "selection_report.json": report,
              "selected_topics.json": selected_doc}
    definitions = {"topic_evaluations.json": "topic_evaluations", "ranked_topics.json": "ranked_topics",
                   "topic_scores.json": "topic_scores", "reserve_topics.json": "reserve_topics",
                   "rejected_topics.json": "rejected_topics", "selected_topics.json": None,
                   "selection_report.json": "selection_report"}
    schema_errors = {name: validate_document(bundle[name], definition, "topic.schema.json")
                     for name, definition in definitions.items()}
    if any(schema_errors.values()):
        raise ValueError(f"output schema validation failed: {schema_errors}")
    bundle["validation_report.json"] = {"schema_version": report.get("schema_version"), "run_id": run_dir.name,
                                         "stage": "finalized", "outcome": report["outcome"],
                                         "passed": True, "scope": "evaluation checks and listed topic output schemas",
                                         "checks": checks, "schema_errors": schema_errors,
                                         "semantic_review": "Claude evaluation required"}
    write_json(out / "pending_outputs.json", bundle)
    write_json(out / "backlog_updates.json", updates)
    def verify_snapshot():
        current = backlog.load_snapshot(store, ctx["persistence"]["creator_id"])
        if digest(current) != state["snapshot_digest"]:
            raise StorageConflict("persistent state changed before commit; prepare a new run")
        local, coverage = history_checker.local_run_history(run_dir.parent, run_dir.name)
        if digest({"records": local, "coverage": coverage}) != state["local_history_digest"]:
            raise StorageConflict("local history changed before commit; prepare a new run")
    result = backlog.apply_updates(store, updates, lock_dir=run_dir.parent / ".locks", verify_snapshot=verify_snapshot)
    publish_outputs(out, bundle, result)
    log_event(out, "finalized", outcome=outcome, selected=len(selected))
    return report


def publish_outputs(out, bundle, result):
    """The selected file is written last, after persistence has succeeded."""
    for name, doc in bundle.items():
        if name != "selected_topics.json":
            write_json(out / name, doc)
    write_json(out / "persistence_report.json", result)
    write_json(out / "selected_topics.json", bundle["selected_topics.json"])


def sync(run_dir, ctx, store):
    """Resume this run's staged idempotent writes after inspecting any partial failure."""
    out = step_data_dir(run_dir, "04")
    if (out / "selected_topics.json").exists():
        raise FileExistsError("this run is already finalized")
    updates = read_json(out / "backlog_updates.json")
    bundle = read_json(out / "pending_outputs.json")
    state = read_json(out / "execution_state.json")
    original = read_json(out / "backlog_snapshot.json")
    changed_ids = {r["topic_id"] for r in updates["backlog_rows"]}
    archive_ids = {r["topic_id"] for r in updates["archive_rows"]}
    def stable_parts(snapshot):
        return {"queue": snapshot["queue"], "published": snapshot["published"],
                "backlog": [r for r in snapshot["backlog"] if r["topic_id"] not in changed_ids],
                "archive": [r for r in snapshot["archive"] if r["topic_id"] not in archive_ids],
                "logs": [r for r in snapshot["logs"] if r["run_id"] != run_dir.name]}
    def verify_snapshot():
        local, coverage = history_checker.local_run_history(run_dir.parent, run_dir.name)
        if digest({"records": local, "coverage": coverage}) != state["local_history_digest"]:
            raise StorageConflict("local history changed; manually reconcile this run")
        current = backlog.load_snapshot(store, ctx["persistence"]["creator_id"])
        if digest(stable_parts(current)) != digest(stable_parts(original)):
            raise StorageConflict("history or unrelated persistent rows changed; manually reconcile this run")
        before_archive = {r["topic_id"]: r for r in original["archive"]}
        planned_archive = {r["topic_id"]: r for r in updates["archive_rows"]}
        current_archive = {r["topic_id"]: r for r in current["archive"]}
        if any(tid in before_archive and tid not in current_archive for tid in archive_ids):
            raise StorageConflict("an archive row was removed after preparation")
        for row in current["archive"]:
            tid = row["topic_id"]
            if tid in archive_ids and row != before_archive.get(tid) and any(
                    row.get(k) != value for k, value in planned_archive[tid].items()):
                raise StorageConflict(f"archive row {tid} changed after preparation")
        for row in current["logs"]:
            if row["run_id"] == run_dir.name and any(
                    row.get(k) != value for k, value in updates["execution_log_row"].items()):
                raise StorageConflict("execution log changed after preparation")
    result = backlog.apply_updates(store, updates, lock_dir=run_dir.parent / ".locks", verify_snapshot=verify_snapshot)
    publish_outputs(out, bundle, result)
    log_event(out, "recovered", run_id=run_dir.name)
    return {"status": "recovered", "run_id": run_dir.name, "persistence": result}


STORABLE = ("discovered", "awaiting_verification", "available", "reserve")


def adopt(run_dir, ctx, store, *, now=None):
    """Store a finished run-local Step 04 in the workbook, once: every ranked topic goes to the Topic Backlog
    (unused picks and reserves as available/reserve, rejections to Rejected and Archived) and the run gets its
    Execution Logs row. Topics already further along in the sheet (queued, published, ...) are left alone."""
    now = now or utcnow()
    out = step_data_dir(run_dir, "04")
    marker = out / "sheets_adoption.json"
    if marker.exists():
        return {"status": "already_adopted", **read_json(marker)}
    if (out / "backlog_updates.json").exists():
        raise ValueError("this run's Step 04 already ran against the workbook (execute_daily finalize)")
    ranked = read_json(out / "ranked_topics.json")["topics"]
    evaluations = read_json(out / "topic_evaluations.json")
    report = read_json(out / "selection_report.json")
    verified, _ = load_step03(run_dir)
    step03 = {t["event_id"]: t for t in verified["topics"]}
    posted = {read_json(p).get("event_id") for p in (step_data_dir(run_dir, "07") / "posts").glob("*/content.json")}
    creator = ctx["persistence"]["creator_id"]
    snapshot = backlog.load_snapshot(store, creator)
    rows = {r["topic_id"]: r for r in snapshot["backlog"]}
    entries, chosen, kept, skipped = [], [], [], []
    for r in ranked:
        t = step03.get(r["event_id"])
        if not t:
            skipped.append({"event_id": r["event_id"], "reason": "no Step 03 record"})
            continue
        tid = identity.new_topic_id(creator, identity.topic_item(t)["fingerprint"],
                                    (t.get("primary_source") or {}).get("url"))       # as Step 05 derives it
        row = rows.get(tid)
        if row and row.get("status") not in STORABLE:
            kept.append({"event_id": r["event_id"], "topic_id": tid, "status": row["status"]})
            continue
        r = copy.deepcopy(r)
        if r["selection_status"] == "selected" and r["event_id"] not in posted:
            r["selection_status"] = "reserve"          # picked, but no post was made: back to the backlog
            r["selection_reason"] = ("selected by the run-local Step 04 but no post was generated; kept in the "
                                     "backlog. " + r["selection_reason"])[:1000]
        entries.append({"pool_id": r["event_id"], "topic": t, "topic_id": tid, "origin": "current", "row": row,
                        "source_run_id": run_dir.name, "verified_at": t.get("verified_at"),
                        "evidence_reference": backlog.EvidenceStore.reference(run_dir.name, t)})
        chosen.append(r)
    pool = {"entries": entries, "changes": {}, "rows": rows, "duplicates": [], "expired": [],
            "expected": {tid: r.get("updated_at") for tid, r in rows.items()}}
    report = {**report, "warnings": [w for w in report.get("warnings") or [] if "not implemented" not in w]}
    updates = backlog.plan_updates(run_id=run_dir.name, pool=pool, ranked=chosen, evaluations=evaluations, ctx=ctx,
                                   now=now, report=report, research_candidates=None,
                                   current_verified=len(verified["topics"]))
    old_log = next((r for r in snapshot["logs"] if r.get("run_id") == run_dir.name), None) or {}
    updates["execution_log_row"] = {**old_log, **updates["execution_log_row"],
                                    "execution_date": old_log.get("execution_date")
                                    or updates["execution_log_row"]["execution_date"],
                                    "generated_posts": len(posted - {None})}
    result = backlog.apply_updates(store, updates, lock_dir=run_dir.parent / ".locks")
    summary = {"run_id": run_dir.name, "adopted_at": iso(now), "provider": store.provider,
               "topics_written": len(updates["backlog_rows"]), "archived": len(updates["archive_rows"]),
               "by_status": {s: sum(r["status"] == s for r in updates["backlog_rows"])
                             for s in sorted({r["status"] for r in updates["backlog_rows"]})},
               "left_unchanged": kept, "skipped": skipped}
    write_json(out / "backlog_updates.json", updates)
    write_json(marker, summary)
    log_event(out, "adopted_to_sheets", topics=summary["topics_written"])
    return {"status": "adopted", **summary, "writes": result["writes"]}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("command", choices=("init", "prepare", "finalize", "sync", "adopt"))
    ap.add_argument("--run-id")
    ap.add_argument("--runs-dir", type=Path, default=DEFAULT_RUNS_DIR)
    ap.add_argument("--persistence", choices=("local", "google_sheets"))
    ap.add_argument("--local-dir", type=Path)
    ap.add_argument("--evaluations", type=Path)
    args = ap.parse_args()
    try:
        ctx = build_selection_context()
        store = open_store(ctx["persistence"], args.persistence, local_dir=args.local_dir)
        if args.command == "init":
            result = store.ensure_worksheets(layout=True)
            result["content_sheet"] = content_sheet.sync_configured(ctx["persistence"], store, now=utcnow())
        else:
            run = resolve_run(args.run_id, args.runs_dir)
            if args.command == "prepare":
                # Uploaded from the Content tab must be known before topics are reserved.
                pulled = content_sheet.sync_configured(ctx["persistence"], store, now=utcnow())
                result = prepare(run, ctx, store, runs_dir=args.runs_dir)
                result = {**result, "content_sheet": pulled} if isinstance(result, dict) else result
            elif args.command == "sync":
                result = sync(run, ctx, store)
            elif args.command == "adopt":
                result = adopt(run, ctx, store)
            else:
                if not args.evaluations:
                    raise ValueError("finalize requires --evaluations")
                result = finalize(run, ctx, store, read_json(args.evaluations))
            if args.command in ("finalize", "adopt", "sync") and isinstance(result, dict):
                try:
                    result["content_sheet"] = content_sheet.sync_configured(ctx["persistence"], store, now=utcnow())
                except (StorageUnavailable, StorageConflict) as e:   # local state is saved; rerun to retry the tab
                    result["content_sheet"] = {"status": "failed", "error": str(e),
                                               "retry": "python scripts/persistence/content_sheet.py sync"}
        print(json.dumps(result, indent=2))
        return 0
    except (StorageUnavailable, StorageConflict, ConfigError, FileNotFoundError, FileExistsError, ValueError,
            BlockedError) as e:
        print(json.dumps({"status": "blocked", "error": str(e)}, indent=2))
        return 2


if __name__ == "__main__":
    sys.exit(main())
