"""Step 06 — Format Selection entry point.

    prepare   --run-id ID [--rerun]                     load the ready Step 05 strategy, inspect generation
                                                        capabilities, write the context Claude decides from
    finalize  --run-id ID --decisions FILE [--rerun]    validate Claude's format decisions, compute score totals,
                                                        write per-post format artifacts and the report

Claude evaluates every format, judges visual necessity and content density, and chooses the
publishing format, creative asset subtype, production approach and fallback. Scripts load inputs,
inspect capabilities (locally, calling no provider), check ranges, mapping, feasibility, claims and
identities, add the totals, then write and report. No LLM or generation API is called; no network.

Outputs go to runs/<run-id>/step-06/ (per post under posts/<post-id>/). Earlier steps are read only.
Exit codes: 0 prepared, success, success_with_warnings, no_work or no_format_selected;
1 failed (including refused decisions); 2 blocked.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import sys
from datetime import datetime
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from scripts.persistence import content_history  # noqa: E402
from scripts.generation.format import capability_checker  # noqa: E402
from scripts.generation.format.format_config import load_format_config  # noqa: E402
from scripts.generation.format.result_validator import DecisionError, check_decisions  # noqa: E402
from scripts.generation.strategy.execute_step05 import archive  # noqa: E402
from scripts.research.config_loader import ConfigError, DEFAULT_CONFIG_DIR, build_selection_context  # noqa: E402
from scripts.research.date_normalizer import iso, utcnow  # noqa: E402
from scripts.research.schema import validate_document  # noqa: E402
from scripts.selection.evaluation_validator import parse_instant  # noqa: E402
from scripts.utils.run_log import attach_log  # noqa: E402
from scripts.utils.run_paths import (DEFAULT_RUNS_DIR, RUN_ID_RE, SKILL_ROOT, read_json, resolve_run,  # noqa: E402
                                     step_data_dir, step_file_hashes, update_step_status, write_json)

STEP = "06"
SCHEMA_VERSION = "1.0"
SCHEMA = "format.schema.json"
STEP05_OK = ("success", "success_with_warnings")
STEP05_EMPTY = ("no_work", "no_ready_strategy")
EXIT_CODES = {"prepared": 0, "success": 0, "success_with_warnings": 0, "no_work": 0, "no_format_selected": 0,
              "failed": 1, "blocked": 2}
PREPARE_FILES = ("format_context.json", "execution_state.json")
FINALIZE_FILES = ("format_decisions.json", "format_selection_report.json", "validation_report.json")
POST_FILES = ("format_evaluation.json", "capability_assessment.json", "asset_requirements.json",
              "format_decision.json", "validation_report.json")
STRATEGY_KEYS = ("normalized_topic_title", "category", "topic_analysis", "information_selection", "primary_objective", "secondary_objective", "primary_audience",
                 "secondary_audience", "selected_angle", "primary_message", "supporting_messages", "audience_takeaway",
                 "practical_implications", "content_structure", "hook_strategy", "cta_strategy", "tone_direction",
                 "technical_complexity", "content_depth", "visual_opportunities", "approved_claims",
                 "required_attributions", "factual_limitations", "excluded_claims", "supporting_evidence",
                 "brand_risks", "freshness_constraints")
log = logging.getLogger("format.step06")


class BlockedError(RuntimeError):
    pass


def previous_step_hashes(run_dir: Path) -> dict[str, str]:
    return step_file_hashes(run_dir, ("02", "03", "04", "05"))


def changed_files(run_dir: Path, hashes: dict[str, str]) -> list[str]:
    now = previous_step_hashes(run_dir)
    return ([f"{n} changed since prepare" for n, h in hashes.items() if now.get(n) != h]
            + [f"{n} was added since prepare" for n in sorted(set(now) - set(hashes))])


def step_log(step_dir: Path):
    return attach_log(step_dir / "execution.log", "format")


def check(name: str, errors: list[str]) -> dict:
    return {"name": name, "passed": not errors, "errors": errors}


# --------------------------------------------------------------------------- inputs
def load_step05(run_dir: Path) -> tuple[dict, list[dict]]:
    """The Step 05 report and every content strategy it lists, validated. Blocks on anything missing."""
    step05 = step_data_dir(run_dir, "05")
    try:
        report = read_json(step05 / "strategy_report.json")
        validation = read_json(step05 / "validation_report.json")
    except FileNotFoundError as e:
        raise BlockedError(f"Step 05 output missing: {e.filename}; run Step 05 first")
    if not validation.get("passed") or report.get("outcome") not in STEP05_OK + STEP05_EMPTY:
        raise BlockedError(f"Step 05 did not complete successfully (outcome {report.get('outcome')!r}, "
                           f"validation passed {validation.get('passed')!r})")
    if report.get("run_id") != run_dir.name:
        raise BlockedError("Step 05 strategy_report.json belongs to another run")
    strategies = []
    for p in report.get("posts") or []:
        path = step05 / "posts" / p["post_id"] / "content_strategy.json"
        try:
            s = read_json(path)
        except FileNotFoundError:
            raise BlockedError(f"Step 05 content strategy missing: {path.relative_to(run_dir)}")
        errors = validate_document(s, None, "strategy.schema.json")
        if errors:
            raise BlockedError(f"{path.relative_to(run_dir)} is invalid: {errors[0]}")
        if (s["run_id"], s["post_id"]) != (run_dir.name, p["post_id"]):
            raise BlockedError(f"{path.relative_to(run_dir)}: run_id or post_id does not match the report")
        strategies.append(s)
    return report, strategies


def density_facts(s: dict) -> dict:
    """Countable facts about the strategy; Claude interprets them."""
    points = [p for sec in s["content_structure"]["sections"] for p in sec["points"]]
    by_type: dict[str, int] = {}
    for p in points:
        by_type[p["type"]] = by_type.get(p["type"], 0) + 1
    return {"approved_claims": len(s["approved_claims"]),
            "claims_with_numbers": [c["claim_id"] for c in s["approved_claims"] if any(ch.isdigit() for ch in c["text"])],
            "sections": len(s["content_structure"]["sections"]), "points": len(points), "points_by_type": by_type,
            "supporting_messages": len(s["supporting_messages"]),
            "visual_opportunities": [v["kind"] for v in s["visual_opportunities"]],
            "key_concepts": s["content_depth"]["key_concepts"], "logical_stages": s["content_depth"]["logical_stages"],
            "evidence_urls": [e["url"] for e in s["supporting_evidence"]],
            "required_attributions": len(s["required_attributions"]),
            "note": "claims_with_numbers includes dates; a chart needs comparable values, not dates"}


def freshness(s: dict, at: datetime) -> dict:
    fc = s["freshness_constraints"]
    use_by = parse_instant(fc.get("use_by"))
    hours = round((use_by - at).total_seconds() / 3600, 1) if use_by else None
    return {"use_by": fc.get("use_by"), "time_sensitivity": fc.get("time_sensitivity"), "evaluated_at": iso(at),
            "hours_until_use_by": hours, "usable": hours is None or hours > 0}


def local_format_history(runs_dir: Path, run_id: str) -> tuple[list[dict], dict]:
    """Formats chosen in earlier runs' Step 06, for diversity. Not a publication record."""
    records, errors = [], []
    runs = sorted(p for p in Path(runs_dir).iterdir() if p.is_dir() and RUN_ID_RE.match(p.name)
                  and p.name != run_id) if Path(runs_dir).is_dir() else []
    for run in runs:
        for path in sorted((step_data_dir(run, "06") / "posts").glob("*/format_decision.json")):
            try:
                fd = read_json(path)
            except (OSError, ValueError) as e:
                errors.append(f"{path.relative_to(runs_dir)}: unreadable ({type(e).__name__})")
                continue
            if fd.get("format_selection_status") == "selected":
                records.append({**{k: fd.get(k) for k in ("run_id", "post_id", "topic_id", "selected_format",
                                                          "selected_publishing_format", "creative_asset_subtype",
                                                          "created_at")},
                                "format_totals": {e["format_id"]: e.get("total")
                                                  for e in fd.get("evaluated_formats") or []}})
    return records, {"source": "local_runs", "runs_inspected": len(runs), "decisions_found": len(records),
                     "errors": errors}


def history_block(runs_dir: Path, run_id: str, ctx: dict) -> dict:
    records, local = local_format_history(runs_dir, run_id)
    stored = content_history.history(ctx["persistence"])
    limitations = ["local history lists formats chosen in earlier runs; exported_content shows what was actually "
                   "exported or published, and performance compares formats only with enough real measurements"]
    if stored["source"]["status"] != "read":
        limitations.append("the state store could not be read: " + stored["source"].get("note", ""))
    return {"check_status": "complete" if stored["source"]["status"] == "read" else "partial",
            "sources": [local, stored["source"]], "recent_formats": records[-20:],
            "exported_content": stored["exported"], "performance": stored["performance"], "limitations": limitations}


# --------------------------------------------------------------------------- prepare
def prepare(run_dir: Path, ctx: dict, fcfg: dict, *, runs_dir: Path = DEFAULT_RUNS_DIR, rerun: bool = False,
            now: datetime | None = None, env=None, root: Path = SKILL_ROOT) -> dict:
    step_dir = step_data_dir(run_dir, "06")
    step05_report, strategies = load_step05(run_dir)
    if (step_dir / "format_context.json").exists():
        if not rerun:
            raise FileExistsError("Step 06 was already prepared; pass --rerun to supersede it")
        archive(step_dir, PREPARE_FILES + FINALIZE_FILES + ("posts",), "prepare")
    now = now or utcnow()
    limit = int(ctx["selection"]["publishing"]["frequency"]["posts_per_run"])
    with step_log(step_dir):
        update_step_status(run_dir, STEP, "running", stage="prepare")
        cap = capability_checker.assessment(fcfg, env=env, root=root)
        posts, views = [], []
        not_processed = [{"post_id": n.get("post_id"), "reason": "Step 05 did not plan it: " + n.get("reason", "")}
                         for n in step05_report.get("not_processed") or []]
        for s in sorted(strategies, key=lambda s: s["post_id"]):
            base = {"post_id": s["post_id"], "event_id": s["event_id"], "topic_id": s["topic_id"],
                    "strategy_id": s["strategy_id"]}
            fresh = freshness(s, now)
            if s["strategy_status"] != "ready":
                not_processed.append({**base, "reason": f"strategy blocked in Step 05: {s.get('blocked_reason')}"})
            elif not fresh["usable"]:
                not_processed.append({**base, "reason": f"expired: use_by {fresh['use_by']} has passed"})
            elif len(posts) >= limit:
                not_processed.append({**base, "reason": f"deferred: this run prepares {limit} post(s) (posts_per_run)"})
            else:
                posts.append({**base, "persistence": s["persistence"], "freshness": fresh})
                views.append({**base, "strategy_file": f"step-05/posts/{s['post_id']}/content_strategy.json",
                              "strategy": {k: s.get(k) for k in STRATEGY_KEYS}, "density_facts": density_facts(s),
                              "freshness": fresh, "persistence": s["persistence"]})

        head = {"schema_version": SCHEMA_VERSION, "run_id": run_dir.name, "generated_at": iso(now)}
        history = history_block(runs_dir, run_dir.name, ctx)
        context = {**head, "formats": fcfg["formats"], "asset_subtypes": fcfg["asset_subtypes"],
                   "publishing_media_types": fcfg["publishing_media_types"], "scoring": fcfg["scoring"],
                   "capabilities": cap, "creative_freedom": fcfg["creative_freedom"],
                   "selection_factors": fcfg["selection_factors"], "history": history, "posts": views,
                   "not_processed": not_processed,
                   "limits": {"posts_per_run": limit, "ready_strategies_in_step05": sum(
                       1 for s in strategies if s["strategy_status"] == "ready")}}
        errors = validate_document(context, "format_context", SCHEMA)
        if errors:
            raise RuntimeError(f"format_context.json does not match its schema: {errors[0]}")
        finished = utcnow()
        state = {**head, "step": STEP, "previous_step_files": previous_step_hashes(run_dir), "posts": posts,
                 "not_processed": not_processed, "capabilities": cap, "history_check_status": history["check_status"],
                 "phases": {"prepare": {"started_at": iso(now), "finished_at": iso(finished),
                                        "duration_seconds": round((finished - now).total_seconds(), 1)}}}
        write_json(step_dir / "format_context.json", context)
        write_json(step_dir / "execution_state.json", state)
        status = "prepared" if posts else "no_work"
        if not posts:
            write_report(run_dir, state, outcome="no_work", posts_out=[], warnings=[], checks=[], now=finished)
        update_step_status(run_dir, STEP, status, posts=len(posts), not_processed=len(not_processed))
        log.info("step 06 prepared", extra={"posts": [p["post_id"] for p in posts]})
        return {"run_id": run_dir.name, "status": status,
                "posts": [{k: p[k] for k in ("post_id", "event_id", "topic_id", "strategy_id")}
                          | {"hours_until_use_by": p["freshness"]["hours_until_use_by"]} for p in posts],
                "not_processed": not_processed,
                "capabilities": {c["capability_id"]: c["status"] for c in cap["capabilities"]},
                "format_feasibility": {f: v["status"] for f, v in cap["formats"].items()},
                "history_check_status": history["check_status"], "step_dir": str(step_dir)}


# --------------------------------------------------------------------------- finalize
def format_decision_id(run_id: str, post_id: str, strategy_id: str) -> str:
    return "fd-" + hashlib.sha256(f"{run_id}|{post_id}|{strategy_id}".encode()).hexdigest()[:12]


def post_documents(head: dict, post: dict, strategy: dict, result: dict, cap: dict, fcfg: dict,
                   history_status: str, created_at: str) -> dict[str, dict]:
    d, totals = result["decision"], result["totals"]
    ident = {"post_id": post["post_id"], "event_id": post["event_id"], "topic_id": post["topic_id"],
             "strategy_id": post["strategy_id"]}
    base = {**head, **ident}
    record = {"schema_version": SCHEMA_VERSION,
              "format_decision_id": format_decision_id(head["run_id"], post["post_id"], post["strategy_id"]),
              "run_id": head["run_id"], **ident, "format_selection_status": d["format_selection_status"],
              "blocked_reason": d.get("blocked_reason"), "history_check_status": history_status,
              "history_assessment": d.get("history_assessment"),
              "persistence": {**post["persistence"],
                              "note": "the format is part of this post's generation state in the run directory; "
                                      "Step 06 writes nothing to Google Sheets or the publishing queue"},
              "created_at": created_at}
    statuses = {c["capability_id"]: c for c in cap["capabilities"]}
    if d["format_selection_status"] != "selected":
        return {"format_decision.json": record,
                "capability_assessment.json": {**base, **cap},
                "format_evaluation.json": {**base, "format_selection_status": "blocked",
                                           "blocked_reason": d["blocked_reason"]},
                "asset_requirements.json": {**base, "format_selection_status": "blocked", "required_assets": []}}

    sel, pub, sub = d["selected_format"], d["selected_publishing_format"], d["creative_asset_subtype"]
    evals = d["evaluations"]
    feas = {e["format_id"]: (capability_checker.ROUTE_STATUS[2] if not e["proposed_subtype"] else
                             ((cap["formats"].get(e["format_id"]) or {}).get("subtypes", {})
                              .get(e["proposed_subtype"]) or {}).get("status", "unavailable")) for e in evals}
    ranked = sorted(evals, key=lambda e: (totals[e["format_id"]] is None, -(totals[e["format_id"]] or 0)))
    evaluated = [{"format_id": e["format_id"], "eligible": e["eligible"],
                  "proposed_publishing_format": e["proposed_publishing_format"],
                  "proposed_subtype": e["proposed_subtype"], "total": totals[e["format_id"]],
                  "rank": i + 1 if totals[e["format_id"]] is not None else None,
                  "feasibility": feas[e["format_id"]], "selected": e["format_id"] == sel}
                 for i, e in enumerate(ranked)]
    breakdown = [{"format_id": e["format_id"], "scores": e["scores"], "total": totals[e["format_id"]],
                  "max_total": fcfg["scoring"]["max_total_score"], "strengths": e["strengths"],
                  "weaknesses": e["weaknesses"]} for e in ranked]
    rejected = [{"format_id": e["format_id"], "total": totals[e["format_id"]], "reason": e["rejection_reason"]}
                for e in ranked if e["format_id"] != sel]
    route = d["generation_approach"]["route"]
    fb = d["fallback"]
    needed = sorted(set(route) | set((fb or {}).get("route") or []))
    cap_reqs = [{"capability_id": c, "status": statuses[c]["status"], "cost_class": statuses[c]["cost_class"],
                 "used_by": [w for w, r in (("primary", route), ("fallback", (fb or {}).get("route") or []))
                             if c in r]} for c in needed]
    outstanding = [c for c in cap_reqs if c["status"] != "available"]
    assets = {"required_assets": d["required_assets"], "required_source_assets": d["required_source_assets"],
              "suggested_asset_count": d["suggested_asset_count"],
              "suggested_duration_range": d["suggested_duration_range"],
              "suggested_document_page_count": d["suggested_document_page_count"]}
    record.update({
        "evaluated_formats": evaluated, "format_score_breakdown": breakdown, "selected_format": sel,
        "selected_publishing_format": pub,
        "linkedin_content_type": fcfg["publishing_media_types"][pub]["linkedin_content"],
        "creative_asset_subtype": sub, "selection_reason": d["selection_reason"],
        "subtype_reason": d["subtype_reason"], "repeat_format_reason": d.get("repeat_format_reason"),
        "mix_reason": d.get("mix_reason"),
        "communication_benefits": d["communication_benefits"], "rejected_alternatives": rejected,
        "strategy_understanding": d["strategy_understanding"],
        "visual_necessity": d["visual_necessity"], "content_density": d["content_density"],
        "production_complexity": d["production_complexity"],
        "production_feasibility": {"status": result["route_status"], "route": route,
                                   "note": "capabilities detected locally, not test-rendered; Step 08 confirms "
                                           "production" if route else "no generated assets are needed"},
        "generation_approach": d["generation_approach"], **assets,
        "content_structure_requirements": d["format_requirements"],
        "approved_claim_references": d["approved_claim_references"], "factual_constraints": d["factual_constraints"],
        "factual_limitations": strategy["factual_limitations"], "excluded_claims": strategy["excluded_claims"],
        "required_attributions": strategy["required_attributions"],
        "accessibility_requirements": d["accessibility_requirements"], "synthetic_imagery": d["synthetic_imagery"],
        "capability_requirements": cap_reqs, "outstanding_capability_requirements": outstanding,
        "provider_availability_status": {c["capability_id"]: c["status"] for c in cap["capabilities"]},
        "fallback_format": fb, "fallback_conditions": (fb or {}).get("conditions") or [],
        "freshness": post["freshness"],
        "files": {n: n for n in POST_FILES if n != "format_decision.json"},
    })
    return {
        "format_evaluation.json": {**base, "strategy_understanding": d["strategy_understanding"],
                                   "content_density": d["content_density"], "visual_necessity": d["visual_necessity"],
                                   "scoring": fcfg["scoring"], "evaluated_formats": evaluated,
                                   "format_score_breakdown": breakdown, "selected_format": sel,
                                   "selection_reason": d["selection_reason"], "rejected_alternatives": rejected,
                                   "note": "scores are reasoned editorial assessments, not measured engagement"},
        "capability_assessment.json": {**base, **cap, "selected_route": {"route": route,
                                                                         "status": result["route_status"]},
                                       "fallback_route": fb and {"route": fb["route"], "format_id": fb["format_id"]},
                                       "capability_requirements": cap_reqs},
        "asset_requirements.json": {**base, "selected_format": sel, "selected_publishing_format": pub,
                                    "creative_asset_subtype": sub, **assets,
                                    "content_structure_requirements": d["format_requirements"],
                                    "approved_claim_references": d["approved_claim_references"],
                                    "required_attributions": strategy["required_attributions"],
                                    "factual_constraints": d["factual_constraints"],
                                    "accessibility_requirements": d["accessibility_requirements"],
                                    "synthetic_imagery": d["synthetic_imagery"],
                                    "creative_freedom": fcfg["creative_freedom"],
                                    "note": "requirements only: no prompts, layouts, palettes or typography; Step 08 "
                                            "designs and produces the assets"},
        "format_decision.json": record,
    }


def write_report(run_dir: Path, state: dict, *, outcome: str, posts_out: list[dict], warnings: list[str],
                 checks: list[dict], now: datetime) -> dict:
    step_dir = step_data_dir(run_dir, "06")
    started = state["phases"]["prepare"]["started_at"]
    selected = [p for p in posts_out if p["format_selection_status"] == "selected"]
    cap = state["capabilities"]
    report = {"schema_version": SCHEMA_VERSION, "run_id": run_dir.name, "step": STEP, "outcome": outcome,
              "started_at": started, "finished_at": iso(now),
              "duration_seconds": round(sum(ph.get("duration_seconds", 0) for ph in state["phases"].values()), 1),
              "duration_note": "script time of prepare and finalize; Claude's evaluation time between them is not "
                               "included",
              "phases": state["phases"],
              "counts": {"prepared_posts": len(state["posts"]), "selected": len(selected),
                         "blocked": len(posts_out) - len(selected), "not_processed": len(state["not_processed"])},
              "posts": posts_out, "not_processed": state["not_processed"],
              "capabilities": {c["capability_id"]: c["status"] for c in cap["capabilities"]},
              "history_check_status": state["history_check_status"],
              "external_api_charges": {"estimated_usd": 0.0, "paid_providers_used": [],
                                       "note": "Step 06 calls no API and makes no network request. Claude execution "
                                               "costs are not included."},
              "warnings": warnings, "errors": []}
    report_errors = validate_document(report, "format_selection_report", SCHEMA)
    checks = checks + [check("schema:format_selection_report.json", report_errors)]
    if report_errors:
        report["outcome"] = outcome = "failed"
    validation = {"schema_version": SCHEMA_VERSION, "run_id": run_dir.name,
                  "stage": "finalized" if posts_out else "prepared", "validated_at": iso(utcnow()),
                  "outcome": outcome, "passed": all(c["passed"] for c in checks), "checks": checks,
                  "semantic_review": "required: Claude rereads each format_decision.json as an editor; schema "
                                     "validity and score arithmetic do not establish that the format suits the "
                                     "strategy"}
    write_json(step_dir / "format_selection_report.json", report)
    write_json(step_dir / "validation_report.json", validation)
    return report


def finalize(run_dir: Path, decisions: dict, ctx: dict, fcfg: dict, *, rerun: bool = False,
             now: datetime | None = None) -> dict:
    step_dir = step_data_dir(run_dir, "06")
    try:
        state = read_json(step_dir / "execution_state.json")
    except FileNotFoundError:
        raise BlockedError("run `prepare` first (execution_state.json missing)")
    if not state["posts"]:
        raise BlockedError("prepare found no post to format (outcome no_work); there is nothing to finalize")
    changed = changed_files(run_dir, state["previous_step_files"])
    if changed:
        raise BlockedError(f"previous step outputs changed since prepare ({changed[0]}); rerun prepare")
    now = now or utcnow()
    _, strategies = load_step05(run_dir)
    by_post = {s["post_id"]: s for s in strategies}
    posts = {p["post_id"]: p for p in state["posts"]}
    cap = state["capabilities"]
    try:
        recent = read_json(step_dir / "format_context.json")["history"]["recent_formats"]
    except (FileNotFoundError, KeyError):
        recent = []
    results, checks = check_decisions(decisions, run_id=run_dir.name,
                                      posts={pid: {"strategy": by_post[pid]} for pid in posts}, fcfg=fcfg, cap=cap,
                                      history_status=state["history_check_status"], recent_formats=recent)
    checks["freshness"] = [f"{pid}: use_by {by_post[pid]['freshness_constraints']['use_by']} passed after prepare"
                           for pid in posts if results.get(pid) and
                           results[pid]["decision"]["format_selection_status"] == "selected"
                           and not freshness(by_post[pid], now)["usable"]]
    if any(checks.values()):
        raise DecisionError(checks)
    if (step_dir / "format_selection_report.json").exists() and (step_dir / "posts").exists():
        if not rerun:
            raise FileExistsError("Step 06 was already finalized; pass --rerun to supersede it")
        archive(step_dir, FINALIZE_FILES + ("posts",), "finalize")

    with step_log(step_dir):
        update_step_status(run_dir, STEP, "running", stage="finalize")
        created_at = iso(now)
        head = {"schema_version": SCHEMA_VERSION, "run_id": run_dir.name, "generated_at": created_at}
        write_json(step_dir / "format_decisions.json", decisions)
        posts_out, all_checks, warnings = [], [check(f"decisions:{k}", v) for k, v in checks.items()], []
        for pid, post in posts.items():
            strategy = by_post[pid]
            docs = post_documents(head, post, strategy, results[pid], cap, fcfg, state["history_check_status"],
                                  created_at)
            rec = docs["format_decision.json"]
            post_checks = [check("schema:format_decision.json", validate_document(rec, None, SCHEMA))]
            ids = (rec["post_id"], rec["event_id"], rec["topic_id"], rec["strategy_id"])
            post_checks.append(check("identity_preserved", [] if ids == (pid, strategy["event_id"],
                                                                         strategy["topic_id"],
                                                                         strategy["strategy_id"])
                                     else [f"identity changed: {ids}"]))
            if rec["format_selection_status"] == "selected":
                post_checks.append(check("attributions_preserved", [] if rec["required_attributions"] ==
                                         strategy["required_attributions"] else ["required_attributions differ"]))
                post_checks.append(check("limitations_preserved", [] if rec["factual_limitations"] ==
                                         strategy["factual_limitations"] else ["factual_limitations differ"]))
                post_checks.append(check("exclusions_preserved", [] if rec["excluded_claims"] ==
                                         strategy["excluded_claims"] else ["excluded_claims differ"]))
            post_ok = all(c["passed"] for c in post_checks)
            post_dir = step_dir / "posts" / pid
            for name, doc in docs.items():
                write_json(post_dir / name, doc)
            write_json(post_dir / "validation_report.json",
                       {**head, "post_id": pid, "passed": post_ok,
                        "format_selection_status": rec["format_selection_status"], "checks": post_checks})
            all_checks += [{**c, "name": f"{pid}:{c['name']}"} for c in post_checks]
            if rec["format_selection_status"] == "selected":
                if rec["outstanding_capability_requirements"]:
                    warnings.append(f"{pid}: capabilities not confirmed available: "
                                    f"{[c['capability_id'] for c in rec['outstanding_capability_requirements']]}")
                if rec["synthetic_imagery"]["used"]:
                    warnings.append(f"{pid}: uses AI-generated imagery; disclosure: "
                                    f"{rec['synthetic_imagery']['note']}")
            if post["persistence"].get("topic_id_source") == "derived_run_local":
                warnings.append(f"{pid}: run-local selection; topic_id is derived and no persistent reservation "
                                "exists")
            posts_out.append({"post_id": pid, "event_id": post["event_id"], "topic_id": post["topic_id"],
                              "strategy_id": post["strategy_id"], "format_decision_id": rec["format_decision_id"],
                              "format_selection_status": rec["format_selection_status"],
                              "blocked_reason": rec["blocked_reason"], "selected_format": rec.get("selected_format"),
                              "selected_publishing_format": rec.get("selected_publishing_format"),
                              "creative_asset_subtype": rec.get("creative_asset_subtype"),
                              "total_score": results[pid]["totals"].get(rec.get("selected_format")),
                              "fallback_format": (rec.get("fallback_format") or {}).get("format_id"),
                              "validation_passed": post_ok, "dir": f"step-06/posts/{pid}"})
        if state["history_check_status"] != "complete":
            warnings.append("history check is partial: no publishing history exists yet; only local Step 06 "
                            "decisions were inspected")
        all_checks.append(check("previous_steps_unchanged", changed_files(run_dir, state["previous_step_files"])))
        selected = [p for p in posts_out if p["format_selection_status"] == "selected"]
        passed = all(c["passed"] for c in all_checks)
        outcome = ("failed" if not passed else "no_format_selected" if not selected
                   else "success_with_warnings" if warnings else "success")
        finished = utcnow()
        state["phases"]["finalize"] = {"started_at": created_at, "finished_at": iso(finished),
                                       "duration_seconds": round((finished - now).total_seconds(), 1)}
        write_json(step_dir / "execution_state.json", state)
        report = write_report(run_dir, state, outcome=outcome, posts_out=posts_out, warnings=warnings,
                              checks=all_checks, now=finished)
        update_step_status(run_dir, STEP, report["outcome"], stage="finalize", selected=len(selected),
                           blocked=len(posts_out) - len(selected))
        log.info("step 06 finished", extra={"outcome": report["outcome"], "selected": len(selected)})
        return report


# --------------------------------------------------------------------------- CLI
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["prepare", "finalize"])
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--decisions", type=Path, help="Claude's format decisions JSON (finalize)")
    ap.add_argument("--rerun", action="store_true", help="supersede earlier output of this command")
    ap.add_argument("--config-dir", type=Path, default=DEFAULT_CONFIG_DIR)
    ap.add_argument("--runs-dir", type=Path, default=DEFAULT_RUNS_DIR)
    args = ap.parse_args(argv)

    def emit(obj, code):
        print(json.dumps(obj, indent=2, ensure_ascii=False))
        return code

    try:
        ctx = build_selection_context(args.config_dir)
        fcfg = load_format_config(args.config_dir)
        run_dir = resolve_run(args.run_id, args.runs_dir)
    except (ConfigError, ValueError, FileNotFoundError) as e:
        return emit({"run_id": args.run_id, "outcome": "blocked", "error": str(e)}, 2)
    try:
        if args.command == "prepare":
            out = prepare(run_dir, ctx, fcfg, runs_dir=args.runs_dir, rerun=args.rerun)
            return emit(out, EXIT_CODES[out["status"]])
        if not args.decisions:
            raise ValueError("finalize needs --decisions")
        report = finalize(run_dir, json.loads(args.decisions.read_text()), ctx, fcfg, rerun=args.rerun)
        return emit({k: report[k] for k in ("run_id", "outcome", "counts", "posts", "not_processed",
                                            "duration_seconds", "external_api_charges", "warnings")}
                    | {"step_dir": str(step_data_dir(run_dir, "06"))}, EXIT_CODES[report["outcome"]])
    except BlockedError as e:
        update_step_status(run_dir, STEP, "blocked", error=str(e))
        return emit({"run_id": args.run_id, "outcome": "blocked", "error": str(e)}, 2)
    except DecisionError as e:
        return emit({"run_id": args.run_id, "outcome": "failed", "decision_errors": e.checks}, 1)
    except (FileExistsError, ValueError, json.JSONDecodeError) as e:
        return emit({"run_id": args.run_id, "outcome": "failed", "error": str(e)}, 1)


if __name__ == "__main__":
    sys.exit(main())
