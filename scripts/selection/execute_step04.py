"""Step 04 — Intelligent Topic Selection entry point.

    prepare   --run-id ID [--rerun]                     check Step 03 eligibility, inspect content
                                                        history, write the context Claude evaluates
    finalize  --run-id ID --evaluations FILE [--rerun]  validate Claude's scores and dispositions,
                                                        rank, build the claims handoff, write outputs

Scripts never judge a topic's value. Claude scores every criterion, assesses brand safety and
duplicates, and chooses the selection. The scripts check eligibility, ranges, arithmetic,
thresholds, limits and traceability; they rank, then write and report.

Step 04 makes no network requests. Outputs go to runs/<run-id>/step-04/.
Exit codes:
- 0: prepared, success, success_with_warnings or no_suitable_topics;
- 1: failed, including evaluations that were refused;
- 2: blocked.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import shutil
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.research.config_loader import ConfigError, DEFAULT_CONFIG_DIR, build_selection_context  # noqa: E402
from scripts.research.date_normalizer import iso, parse_date, utcnow  # noqa: E402
from scripts.research.schema import validate_document  # noqa: E402
from scripts.selection import eligibility_validator, history_checker, result_validator, topic_ranker  # noqa: E402
from scripts.selection.evaluation_validator import EvaluationError, check_evaluations, ineligible_record  # noqa: E402
from scripts.utils.run_log import attach_log  # noqa: E402
from scripts.utils.run_paths import (DEFAULT_RUNS_DIR, read_json, resolve_run, step_data_dir,  # noqa: E402
                                     step_file_hashes, update_step_status, write_json)

STEP = "04"
SCHEMA_VERSION = "1.0"
SCHEMA = "topic.schema.json"
EXIT_CODES = {"prepared": 0, "success": 0, "success_with_warnings": 0, "no_suitable_topics": 0, "failed": 1,
              "blocked": 2}
STEP03_OK = ("success", "success_with_warnings", "no_verified_topics")
PREPARE_FILES = ("selection_context.json", "eligible_topics.json", "execution_state.json")
FINALIZE_FILES = ("topic_evaluations.json", "topic_scores.json", "ranked_topics.json", "selected_topics.json",
                  "reserve_topics.json", "rejected_topics.json", "selection_report.json", "validation_report.json")
MAX_WINDOWS_SHOWN = 6
log = logging.getLogger("selection.step04")


class BlockedError(RuntimeError):
    pass


# --------------------------------------------------------------------------- files
def sha256_file(path: Path) -> str:
    return "sha256:" + hashlib.sha256(Path(path).read_bytes()).hexdigest()


def previous_step_hashes(run_dir: Path) -> dict[str, str]:
    return step_file_hashes(run_dir, ("02", "03"))


def changed_files(run_dir: Path, hashes: dict[str, str]) -> list[str]:
    now = previous_step_hashes(run_dir)
    return ([f"{n} changed since prepare" for n, h in hashes.items() if now.get(n) != h]
            + [f"{n} was added since prepare" for n in sorted(set(now) - set(hashes))])


def archive(step_dir: Path, names: tuple[str, ...], phase: str) -> None:
    dest = step_dir / "history" / f"{phase}-{utcnow():%Y%m%d%H%M%S}"
    present = [step_dir / n for n in names if (step_dir / n).exists()]
    if not present:
        return
    dest.mkdir(parents=True, exist_ok=True)
    for p in present:
        shutil.move(str(p), str(dest / p.name))


def step_log(step_dir: Path):
    return attach_log(step_dir / "execution.log", "selection")


def load_step03(run_dir: Path) -> tuple[dict, dict]:
    step03 = step_data_dir(run_dir, "03")
    try:
        verified = read_json(step03 / "verified_topics.json")
        validation = read_json(step03 / "validation_report.json")
    except FileNotFoundError as e:
        raise BlockedError(f"Step 03 output missing: {e.filename}")
    if not validation.get("passed") or validation.get("outcome") not in STEP03_OK:
        raise BlockedError(f"Step 03 validation did not pass (outcome {validation.get('outcome')!r})")
    errors = validate_document(verified, "verified_topics", "verification.schema.json")
    if errors:
        raise BlockedError(f"Step 03 verified_topics.json is invalid: {errors[0]}")
    ids = [t["event_id"] for t in verified["topics"]]
    if len(ids) != len(set(ids)):
        raise BlockedError("Step 03 verified_topics.json repeats event IDs")
    return verified, validation


def upcoming_windows(publishing: dict, now: datetime) -> list[str]:
    """The next configured publishing window starts (informational; n8n assigns times)."""
    tz = ZoneInfo(publishing["timezone"])
    local = now.astimezone(tz)
    days = int(publishing["frequency"]["max_advance_days"])
    starts = []
    for d in range(days + 1):
        day = (local + timedelta(days=d)).date()
        for w in publishing["publishing_windows"]:
            hh, mm = map(int, w["start"].split(":"))
            start = datetime(day.year, day.month, day.day, hh, mm, tzinfo=tz)
            if start > local:
                starts.append(start)
    return [s.isoformat() for s in sorted(starts)[:MAX_WINDOWS_SHOWN]]


# --------------------------------------------------------------------------- prepare
def topic_view(t: dict, eligibility: dict, history: dict, related: list[dict]) -> dict:
    """What Claude needs to evaluate one eligible topic, taken from the Step 03 record."""
    keep = ("event_id", "normalized_title", "original_titles", "headline_accuracy", "category", "event_summary",
            "original_event_date", "primary_source", "supporting_sources", "independent_source_count",
            "independent_credible_source_count", "source_credibility", "verification_status",
            "verification_confidence", "confidence_basis", "verification_reason", "corrections", "new_development",
            "limitations")
    return {**{k: t.get(k) for k in keep},
            "freshness_at_selection": eligibility["freshness_now"],
            "claims": [{"claim_id": c["claim_id"], "text": c["text"], "claim_type": c["claim_type"],
                        "assertion_type": c["assertion_type"], "central": c["central"], "status": c["status"],
                        "explanation": c.get("explanation"), "evidence_ids": [e["evidence_id"] for e in c["evidence"]]}
                       for c in eligibility_validator.all_claims(t)],
            "review_flags": eligibility["review_flags"],
            "history": history, "related_topics": related}


def prepare(run_dir: Path, ctx: dict, *, runs_dir: Path = DEFAULT_RUNS_DIR, rerun: bool = False,
            now: datetime | None = None) -> dict:
    step_dir = step_data_dir(run_dir, "04")
    verified, step03_validation = load_step03(run_dir)
    if (step_dir / "selection_context.json").exists():
        if not rerun:
            raise FileExistsError("Step 04 was already prepared; pass --rerun to supersede it")
        archive(step_dir, PREPARE_FILES + FINALIZE_FILES, "prepare")
    now = now or utcnow()
    with step_log(step_dir):
        update_step_status(run_dir, STEP, "running", stage="prepare")
        sel = ctx["selection"]
        topics = verified["topics"]
        eligibility = {}
        for t in topics:
            path = step_data_dir(run_dir, "03") / (t.get("evidence_file") or "")
            ids = ({d["evidence_id"] for d in read_json(path).get("documents", [])}
                   if t.get("evidence_file") and path.is_file() else None)
            eligibility[t["event_id"]] = {**eligibility_validator.check_topic(t, ids, now, ctx),
                                          "review_flags": eligibility_validator.review_flags(t)}
        eligible = [t for t in topics if eligibility[t["event_id"]]["eligibility_status"] == "eligible"]

        records, coverage = history_checker.collect_history(runs_dir, run_dir.name)
        status = history_checker.history_check_status(coverage)
        history = {}
        for t in eligible:
            matches = history_checker.match_history(t, records)
            history[t["event_id"]] = {"signal": history_checker.duplicate_signal(matches), "matches": matches}
        related = history_checker.related_topics(eligible)
        step03_rejected = len((read_json(step_data_dir(run_dir, "03") / "rejected_topics.json") if
                               (step_data_dir(run_dir, "03") / "rejected_topics.json").is_file() else {"topics": []})["topics"])

        head = {"schema_version": SCHEMA_VERSION, "run_id": run_dir.name, "generated_at": iso(now)}
        context = {
            **head,
            "creator": {**ctx["creator"], **sel["creator"]},
            "content_preferences": sel["content_preferences"],
            "scoring": {"criteria": sel["criteria"], "max_total_score": sel["max_total_score"],
                        "thresholds": sel["thresholds"], "minimum_selection_score": sel["minimum_selection_score"],
                        "scoring_rules": sel["scoring_rules"], "hard_rejections": sel["hard_rejections"],
                        "tie_break_rule": topic_ranker.tie_break_rule(sel["criteria"])},
            "generation": sel["generation"],
            "content_mix": sel["content_mix"],
            "freshness_policy": ctx["freshness"],
            "publishing": {**sel["publishing"], "upcoming_windows": upcoming_windows(sel["publishing"], now)},
            "history": {"check_status": status, "sources": coverage,
                        "previous_selections_by_category": history_checker.category_history(records)},
            "step03": {"outcome": step03_validation["outcome"], "input_topics": len(topics),
                       "rejected_events_not_input": step03_rejected},
            "counts": {"input_topics": len(topics), "eligible_topics": len(eligible),
                       "ineligible_topics": len(topics) - len(eligible)},
        }
        eligible_doc = {
            **head,
            "topics": [topic_view(t, eligibility[t["event_id"]], history[t["event_id"]], related[t["event_id"]])
                       for t in eligible],
            "ineligible": [{"event_id": t["event_id"], "normalized_title": t.get("normalized_title"),
                            "reasons": eligibility[t["event_id"]]["reasons"]}
                           for t in topics if eligibility[t["event_id"]]["eligibility_status"] == "ineligible"],
        }
        finished = utcnow()
        state = {
            **head, "step": STEP, "prepared_at": iso(now),
            "selection_config_fingerprint": sel["config_fingerprint"],
            "previous_step_files": previous_step_hashes(run_dir),
            "input_ids": [t["event_id"] for t in topics],
            "eligibility": eligibility, "history": history, "history_check_status": status,
            "history_coverage": coverage, "step03_rejected_events": step03_rejected,
            "phases": {"prepare": {"started_at": iso(now), "finished_at": iso(finished),
                                   "duration_seconds": round((finished - now).total_seconds(), 1)}},
        }
        for name, doc, definition in (("selection_context.json", context, "selection_context"),
                                      ("eligible_topics.json", eligible_doc, "eligible_topics")):
            errors = validate_document(doc, definition, SCHEMA)
            if errors:
                raise RuntimeError(f"{name} does not match its schema: {errors[0]}")
            write_json(step_dir / name, doc)
        write_json(step_dir / "execution_state.json", state)
        update_step_status(run_dir, STEP, "prepared", eligible_topics=len(eligible), input_topics=len(topics))
        log.info("step 04 prepared", extra={"input": len(topics), "eligible": len(eligible),
                                            "history_status": status})
        return {"run_id": run_dir.name, "status": "prepared", "counts": context["counts"],
                "history_check_status": status,
                "ineligible": eligible_doc["ineligible"], "step_dir": str(step_dir)}


# --------------------------------------------------------------------------- finalize
def finalize(run_dir: Path, evaluations: dict, ctx: dict, *, rerun: bool = False, now: datetime | None = None) -> dict:
    step_dir = step_data_dir(run_dir, "04")
    try:
        state = read_json(step_dir / "execution_state.json")
    except FileNotFoundError:
        raise BlockedError("run `prepare` first (execution_state.json missing)")
    changed = changed_files(run_dir, state["previous_step_files"])
    if changed:
        raise BlockedError(f"previous step outputs changed since prepare ({changed[0]}); rerun prepare")
    verified, _ = load_step03(run_dir)
    topics = {t["event_id"]: t for t in verified["topics"]}
    eligibility = state["eligibility"]
    prepared = {"run_id": run_dir.name, "eligibility": eligibility, "history": state["history"],
                "history_check_status": state["history_check_status"],
                "eligible": {eid: topics[eid] for eid in state["input_ids"]
                             if eligibility[eid]["eligibility_status"] == "eligible"},
                "ineligible_ids": {eid for eid in state["input_ids"]
                                   if eligibility[eid]["eligibility_status"] == "ineligible"}}
    now = now or utcnow()
    generated_at = iso(now)
    ranked, evaluation_checks = check_evaluations(evaluations, prepared=prepared, ctx=ctx, now=now,
                                                  selected_at=generated_at)
    if any(evaluation_checks.values()):
        raise EvaluationError(evaluation_checks)
    if (step_dir / "selected_topics.json").exists():
        if not rerun:
            raise FileExistsError("Step 04 was already finalized; pass --rerun to supersede it")
        archive(step_dir, FINALIZE_FILES, "finalize")

    with step_log(step_dir):
        update_step_status(run_dir, STEP, "running", stage="finalize")
        sel = ctx["selection"]
        ineligible = [ineligible_record(topics[eid], eligibility[eid]) for eid in state["input_ids"]
                      if eid in prepared["ineligible_ids"]]
        by_status = lambda *s: [r for r in ranked if r["selection_status"] in s]  # noqa: E731
        selected = by_status("selected")
        head = {"schema_version": SCHEMA_VERSION, "run_id": run_dir.name, "generated_at": generated_at}
        reasoning = evaluations["selection_reasoning"].strip()
        outputs = {
            "topic_evaluations.json": ({**head, "evaluated_by": evaluations.get("evaluated_by") or "claude",
                                        "selection_reasoning": reasoning,
                                        "evaluations": evaluations["evaluations"]}, "topic_evaluations"),
            "topic_scores.json": ({**head, "criteria": sel["criteria"], "max_total_score": sel["max_total_score"],
                                   "thresholds": sel["thresholds"],
                                   "minimum_selection_score": sel["minimum_selection_score"],
                                   "scores": [{k: r[k] for k in ("event_id", "normalized_title", "scoring_breakdown",
                                                                 "score_justifications", "total_score", "score_band")}
                                              for r in ranked]}, "topic_scores"),
            "ranked_topics.json": ({**head, "tie_break_rule": topic_ranker.tie_break_rule(sel["criteria"]),
                                    "topics": ranked}, "ranked_topics"),
            "selected_topics.json": ({**head, "step": STEP, "selection_reasoning": reasoning, "topics": selected},
                                     None),
            "reserve_topics.json": ({**head, "topics": by_status("reserve")}, "reserve_topics"),
            "rejected_topics.json": ({**head, "topics": by_status(*result_validator.REJECTED) + ineligible},
                                     "rejected_topics"),
        }

        warnings = []
        if state["history_check_status"] != "complete":
            warnings.append(f"content history check is {state['history_check_status']}: "
                            + "; ".join(m for c in state["history_coverage"] for m in c["limitations"][:1]))
        fingerprint = {"prepare": state["selection_config_fingerprint"], "finalize": sel["config_fingerprint"],
                       "changed_since_prepare": state["selection_config_fingerprint"] != sel["config_fingerprint"]}
        if fingerprint["changed_since_prepare"]:
            warnings.append("configuration changed between prepare and finalize (config_fingerprint differs)")
        if prepared["ineligible_ids"]:
            warnings.append(f"{len(prepared['ineligible_ids'])} input topics are ineligible")
        related = history_checker.related_topics([topics[r["event_id"]] for r in selected])
        pairs = sorted({tuple(sorted((eid, o["event_id"]))) for eid, rel in related.items() for o in rel})
        for a, b in pairs:
            warnings.append(f"selected topics {a} and {b} look related; confirm they offer distinct value")

        unchanged = changed_files(run_dir, state["previous_step_files"])
        checks = result_validator.validate_outputs(
            outputs=outputs, input_ids=state["input_ids"], ranked=ranked, ineligible=ineligible,
            evaluation_checks=evaluation_checks, unchanged=unchanged, coverage=state["history_coverage"], ctx=ctx)
        outcome = result_validator.decide_outcome(checks=checks, selected=len(selected), warnings=warnings,
                                                  blocked=False)
        finished = utcnow()
        phases = {**state["phases"], "finalize": {"started_at": generated_at, "finished_at": iso(finished),
                                                  "duration_seconds": round((finished - now).total_seconds(), 1)}}
        started = state["phases"]["prepare"]["started_at"]
        report = result_validator.build_report(
            run_id=run_dir.name, outcome=outcome, started_at=started, finished_at=iso(finished),
            duration=round((finished - parse_date(started, now=finished)).total_seconds(), 1), phases=phases,
            input_ids=state["input_ids"], ranked=ranked, ineligible=ineligible, coverage=state["history_coverage"],
            history_status=state["history_check_status"], reasoning=reasoning, warnings=warnings, errors=[],
            ctx=ctx, step03_rejected=state["step03_rejected_events"], fingerprint=fingerprint)
        report_errors = validate_document(report, "selection_report", SCHEMA)
        checks.append(result_validator.check("schema:selection_report.json", report_errors))
        if report_errors:
            report["outcome"] = outcome = "failed"
        validation = {"schema_version": SCHEMA_VERSION, "run_id": run_dir.name, "stage": "finalized",
                      "validated_at": iso(utcnow()), "outcome": outcome,
                      "passed": all(c["passed"] for c in checks), "checks": checks,
                      "semantic_review": "required: Claude reviews the editorial quality of the final selection; "
                                         "schema validity and arithmetic do not establish it"}
        for name, (doc, _) in outputs.items():
            write_json(step_dir / name, doc)
        write_json(step_dir / "selection_report.json", report)
        write_json(step_dir / "validation_report.json", validation)
        state["phases"] = phases
        write_json(step_dir / "execution_state.json", state)
        update_step_status(run_dir, STEP, outcome, stage="finalize", selected_topics=len(selected),
                           evaluated_topics=len(ranked))
        log.info("step 04 finished", extra={"outcome": outcome, "evaluated": len(ranked), "selected": len(selected)})
        return report


# --------------------------------------------------------------------------- CLI
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["prepare", "finalize"])
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--evaluations", type=Path, help="Claude's topic evaluations JSON (finalize)")
    ap.add_argument("--rerun", action="store_true", help="supersede earlier output of this command")
    ap.add_argument("--config-dir", type=Path, default=DEFAULT_CONFIG_DIR)
    ap.add_argument("--runs-dir", type=Path, default=DEFAULT_RUNS_DIR)
    args = ap.parse_args(argv)

    def emit(obj, code):
        print(json.dumps(obj, indent=2, ensure_ascii=False))
        return code

    try:
        ctx = build_selection_context(args.config_dir)
        run_dir = resolve_run(args.run_id, args.runs_dir)
    except (ConfigError, ValueError, FileNotFoundError) as e:
        return emit({"run_id": args.run_id, "outcome": "blocked", "error": str(e)}, 2)
    try:
        if args.command == "prepare":
            out = prepare(run_dir, ctx, runs_dir=args.runs_dir, rerun=args.rerun)
            return emit(out, EXIT_CODES[out["status"]])
        if not args.evaluations:
            raise SystemExit("finalize needs --evaluations")
        report = finalize(run_dir, json.loads(args.evaluations.read_text()), ctx, rerun=args.rerun)
        return emit({k: report[k] for k in ("run_id", "outcome", "counts", "dispositions", "score_distribution",
                                            "selected", "duration_seconds", "external_api_charges", "warnings")}
                    | {"step_dir": str(step_data_dir(run_dir, "04"))}, EXIT_CODES[report["outcome"]])
    except BlockedError as e:
        update_step_status(run_dir, STEP, "blocked", error=str(e))
        return emit({"run_id": args.run_id, "outcome": "blocked", "error": str(e)}, 2)
    except EvaluationError as e:
        return emit({"run_id": args.run_id, "outcome": "failed", "evaluation_errors": e.checks}, 1)
    except (FileExistsError, json.JSONDecodeError) as e:
        return emit({"run_id": args.run_id, "outcome": "failed", "error": str(e)}, 1)


if __name__ == "__main__":
    sys.exit(main())
