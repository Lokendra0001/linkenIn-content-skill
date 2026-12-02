"""Step 05 — Content Strategy entry point.

    prepare   --run-id ID [--rerun] [--as-of TIME]       pick the reserved topic(s), check freshness and identity,
                                                         write the context Claude plans from
    collect   --run-id ID --requests FILE [--rerun]      optional: fetch a few extra evidence pages (free, capped)
    finalize  --run-id ID --decisions FILE [--rerun]     validate Claude's strategy decisions, build the claim
                                                         policy, write per-post strategy artifacts and the report

Claude decides the objective, audience, angle, messages, structure, hook, CTA, tone, visual
opportunities and risks. Scripts load inputs, check identities, freshness, evidence and claim
references, then write and report. No LLM API is called; only `collect` makes network requests.

Outputs go to runs/<run-id>/step-05/ (per post under posts/<post-id>/). Earlier steps are read only.
Exit codes: 0 prepared, collected, success, success_with_warnings, no_work or no_ready_strategy;
1 failed (including refused decisions); 2 blocked.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import logging
import shutil
import sys
from datetime import datetime
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from scripts.generation.strategy import claim_policy  # noqa: E402
from scripts.generation.strategy.decision_validator import DecisionError, check_decisions  # noqa: E402
from scripts.persistence import content_history  # noqa: E402
from scripts.persistence import identity  # noqa: E402
from scripts.research.config_loader import ConfigError, DEFAULT_CONFIG_DIR, build_selection_context  # noqa: E402
from scripts.research.date_normalizer import iso, parse_date, utcnow  # noqa: E402
from scripts.research.schema import validate_document  # noqa: E402
from scripts.selection.evaluation_validator import parse_instant  # noqa: E402
from scripts.utils.run_log import attach_log  # noqa: E402
from scripts.utils.run_paths import (DEFAULT_RUNS_DIR, RUN_ID_RE, read_json, resolve_run, step_data_dir,  # noqa: E402
                                     step_file_hashes, update_step_status, write_json)
from scripts.verification import freshness_checker  # noqa: E402

STEP = "05"
SCHEMA_VERSION = "1.0"
SCHEMA = "strategy.schema.json"
STEP04_OK = ("success", "success_with_warnings")
EXIT_CODES = {"prepared": 0, "collected": 0, "success": 0, "success_with_warnings": 0, "no_work": 0,
              "no_ready_strategy": 0, "failed": 1, "blocked": 2}
MAX_REQUESTS_PER_POST = 4          # Step 05 fills a narrow evidence gap; it does not repeat Step 03
PREPARE_FILES = ("strategy_context.json", "execution_state.json")
FINALIZE_FILES = ("strategy_decisions.json", "strategy_report.json", "validation_report.json")
POST_FILES = ("topic_analysis.json", "audience_analysis.json", "angle_evaluation.json", "claim_policy.json",
              "content_strategy.json", "validation_report.json")
log = logging.getLogger("strategy.step05")


class BlockedError(RuntimeError):
    pass


# --------------------------------------------------------------------------- files
def sha256_file(path: Path) -> str:
    return "sha256:" + hashlib.sha256(Path(path).read_bytes()).hexdigest()


def previous_step_hashes(run_dir: Path) -> dict[str, str]:
    return step_file_hashes(run_dir, ("02", "03", "04"))


def changed_files(run_dir: Path, hashes: dict[str, str]) -> list[str]:
    now = previous_step_hashes(run_dir)
    return ([f"{n} changed since prepare" for n, h in hashes.items() if now.get(n) != h]
            + [f"{n} was added since prepare" for n in sorted(set(now) - set(hashes))])


def archive(step_dir: Path, names: tuple[str, ...], phase: str) -> None:
    """Move earlier outputs (files and directories) to history/<phase>-<time>/; nothing is deleted."""
    present = [step_dir / n for n in names if (step_dir / n).exists()]
    if not present:
        return
    dest = step_dir / "history" / f"{phase}-{utcnow():%Y%m%d%H%M%S%f}"
    dest.mkdir(parents=True, exist_ok=True)
    for p in present:
        shutil.move(str(p), str(dest / p.name))


def step_log(step_dir: Path):
    return attach_log(step_dir / "execution.log", "strategy", "verification", "research")


# --------------------------------------------------------------------------- inputs
def load_step04(run_dir: Path) -> tuple[dict, dict, list[dict] | None]:
    step04 = step_data_dir(run_dir, "04")
    try:
        selected = read_json(step04 / "selected_topics.json")
        validation = read_json(step04 / "validation_report.json")
    except FileNotFoundError as e:
        raise BlockedError(f"Step 04 output missing: {e.filename}")
    if not validation.get("passed") or validation.get("outcome") not in STEP04_OK + ("no_suitable_topics",):
        raise BlockedError(f"Step 04 validation did not pass (outcome {validation.get('outcome')!r})")
    errors = validate_document(selected, None, "topic.schema.json")
    if errors:
        raise BlockedError(f"Step 04 selected_topics.json is invalid: {errors[0]}")
    if selected["run_id"] != run_dir.name:
        raise BlockedError("Step 04 selected_topics.json belongs to another run")
    if any(t["selection_status"] != "selected" for t in selected["topics"]):
        raise BlockedError("Step 04 selected_topics.json contains a topic that is not selected")
    post_ids = [t["post_id"] for t in selected["topics"]]
    if len(post_ids) != len(set(post_ids)) or len({t["event_id"] for t in selected["topics"]}) != len(post_ids):
        raise BlockedError("Step 04 selected_topics.json repeats a post_id or event_id")
    reservations = step04 / "topic_reservations.json"
    return selected, validation, read_json(reservations) if reservations.is_file() else None


def topic_identity(t: dict, step03: dict | None, ctx: dict, reservations: list[dict] | None) -> dict:
    """The stable topic_id: from the persistent backlog when Step 04 ran on it, else derived the
    same way the backlog derives a first-time topic (not confirmed against any backlog)."""
    if t.get("topic_id"):
        row = next((r for r in reservations or [] if r.get("topic_id") == t["topic_id"]), None)
        return {"topic_id": t["topic_id"], "topic_id_source": "persistent_backlog", "reservation": row and {
            k: row.get(k) for k in ("status", "reserved_by_run_id", "reservation_expires_at")}}
    if not step03:
        raise BlockedError(f"{t['event_id']}: the Step 03 record is missing, so no topic_id can be derived")
    item = identity.topic_item(step03)
    tid = identity.new_topic_id(ctx["persistence"]["creator_id"], item["fingerprint"],
                                (step03.get("primary_source") or {}).get("url"))
    return {"topic_id": tid, "topic_id_source": "derived_run_local", "reservation": None}


def freshness_now(t: dict, step03: dict | None, at: datetime, ctx: dict) -> dict:
    fc = t["freshness_constraints"]
    event_date = ((step03 or {}).get("original_event_date") or {}).get("value") or fc.get("original_event_date")
    assessed = freshness_checker.assess(event_date, fc["freshness_class"], at, ctx)
    use_by = parse_instant(fc.get("use_by"))
    reasons = []
    if assessed["status"] in ("stale", "unknown"):
        reasons.append(f"freshness is {assessed['status']} at {iso(at)}")
    if use_by and at > use_by:
        reasons.append(f"use_by {fc['use_by']} has passed")
    return {**assessed, "use_by": fc.get("use_by"), "evaluated_at": iso(at), "usable": not reasons,
            "reasons": reasons}


def local_strategy_history(runs_dir: Path, run_id: str) -> tuple[list[dict], dict]:
    """Earlier runs' Step 05 strategies: angle, structure and hook approach, for diversity."""
    records, errors = [], []
    runs = sorted(p for p in Path(runs_dir).iterdir() if p.is_dir() and RUN_ID_RE.match(p.name)
                  and p.name != run_id) if Path(runs_dir).is_dir() else []
    for run in runs:
        for path in sorted((step_data_dir(run, "05") / "posts").glob("*/content_strategy.json")):
            try:
                s = read_json(path)
            except (OSError, ValueError) as e:
                errors.append(f"{path.relative_to(runs_dir)}: unreadable ({type(e).__name__})")
                continue
            if s.get("strategy_status") != "ready":
                continue
            records.append({"run_id": run.name, "post_id": s.get("post_id"), "topic_id": s.get("topic_id"),
                            "title": s.get("normalized_topic_title"), "category": s.get("category"),
                            "angle": (s.get("selected_angle") or {}).get("name"),
                            "approach": (s.get("selected_angle") or {}).get("approach"),
                            "structure": (s.get("content_structure") or {}).get("structure"),
                            "hook_approach": (s.get("hook_strategy") or {}).get("approach"),
                            "primary_message": s.get("primary_message"), "created_at": s.get("created_at")})
    return records, {"source": "local_runs", "runs_inspected": len(runs), "strategies_found": len(records),
                     "errors": errors}


def history_block(runs_dir: Path, run_id: str, ctx: dict) -> dict:
    records, local = local_strategy_history(runs_dir, run_id)
    stored = content_history.history(ctx["persistence"])
    limitations = ["local strategies do not prove anything was published; exported_content and performance come "
                   "from the state store (Step 10 exports, n8n's Uploaded and any real metrics)"]
    if stored["source"]["status"] != "read":
        limitations.append("the state store could not be read: " + stored["source"].get("note", ""))
    return {"check_status": "complete" if stored["source"]["status"] == "read" else "partial",
            "sources": [local, stored["source"]], "recent_strategies": records[-20:],
            "exported_content": stored["exported"], "performance": stored["performance"], "limitations": limitations}


def creator_context(ctx: dict) -> dict:
    c, sel = ctx["creator"], ctx["selection"]["creator"]
    auth = sel["authenticity"]
    return {"professional_identity": sel["professional_identity"], "companies": sel["companies"],
            "experience_years": sel["experience_years"], "verified_expertise": c["verified_expertise"],
            "primary_niche": c["primary_niche"], "brand_positioning": c["brand_positioning"],
            "brand_objectives": sel["brand_objectives"],
            "voice": ctx["selection"]["content_preferences"]["voice"],
            "authenticity": {"never_fabricate": auth.get("never_fabricate") or [],
                             "present_interests_as_expertise": auth.get("present_interests_as_expertise", False),
                             "creator_supplied_experiences": len(auth.get("creator_supplied_experiences") or []),
                             "creator_supplied_opinions": len(auth.get("creator_supplied_opinions") or [])},
            "source": "config/creator-profile.yaml and config/content-preferences.yaml",
            "config_fingerprint": ctx["selection"]["config_fingerprint"]}


def post_inputs(run_dir: Path, post: dict, selected_by_post: dict) -> dict:
    """Everything finalize needs about one prepared post, rebuilt from the read-only inputs."""
    t = selected_by_post[post["post_id"]]
    step03 = claim_policy.step03_topic(run_dir, t["event_id"], post["source_run_id"])
    return {"event_id": t["event_id"], "selected": t, "step03": step03,
            "handoff_claims": claim_policy.handoff_claims(t), "excluded": claim_policy.base_exclusions(t, step03),
            "documents": claim_policy.evidence_documents(run_dir, step03, post["post_id"], post["source_run_id"]),
            "tiers": claim_policy.known_tiers(t, step03)}


def document_view(doc: dict, tiers: dict) -> dict:
    return {"evidence_id": doc["evidence_id"], "origin": doc["_origin"], "url": doc.get("final_url") or doc.get("url"),
            "source_key": doc.get("source_key"), "publisher": doc.get("publisher"), "title": doc.get("title"),
            "published_at": doc.get("published_at"), "fetch_status": doc.get("fetch_status"),
            "tier": tiers.get(doc["evidence_id"]), "text_chars": len(doc.get("text") or "")}


# --------------------------------------------------------------------------- prepare
def prepare(run_dir: Path, ctx: dict, *, runs_dir: Path = DEFAULT_RUNS_DIR, rerun: bool = False,
            now: datetime | None = None, as_of: datetime | None = None) -> dict:
    step_dir = step_data_dir(run_dir, "05")
    selected_doc, step04_validation, reservations = load_step04(run_dir)
    if (step_dir / "strategy_context.json").exists():
        if not rerun:
            raise FileExistsError("Step 05 was already prepared; pass --rerun to supersede it")
        archive(step_dir, PREPARE_FILES + FINALIZE_FILES + ("posts", "evidence"), "prepare")
    now = now or utcnow()
    at = as_of or now
    mode = "historical_replay" if as_of else "live"
    limit = int(ctx["selection"]["publishing"]["frequency"]["posts_per_run"])
    with step_log(step_dir):
        update_step_status(run_dir, STEP, "running", stage="prepare")
        posts, not_processed, views = [], [], []
        for t in sorted(selected_doc["topics"], key=lambda r: (r["selection_priority"], r["post_id"])):
            source_run = (t.get("step03_reference") or {}).get("run_id") or run_dir.name
            step03 = claim_policy.step03_topic(run_dir, t["event_id"], source_run)
            fresh = freshness_now(t, step03, at, ctx)
            live = fresh if not as_of else freshness_now(t, step03, now, ctx)
            ident = topic_identity(t, step03, ctx, reservations)
            base = {"post_id": t["post_id"], "event_id": t["event_id"], "topic_id": ident["topic_id"],
                    "normalized_title": t["normalized_title"], "selection_priority": t["selection_priority"]}
            res = ident["reservation"]
            if reservations is not None and (not res or res.get("status") != "selected"):
                not_processed.append({**base, "reason": "no active persistent reservation for this topic"})
                continue
            expires = parse_instant((res or {}).get("reservation_expires_at"))
            if expires and expires < at:
                not_processed.append({**base, "reason": "the persistent reservation expired; it is reconciled at "
                                                        "the next daily run"})
                continue
            if not fresh["usable"]:
                not_processed.append({**base, "reason": "expired: " + "; ".join(fresh["reasons"])})
                continue
            if len(posts) >= limit:
                not_processed.append({**base, "reason": f"deferred: this run prepares {limit} post(s) (posts_per_run); only the "
                                                        "highest-priority eligible topic(s) get a strategy"})
                continue
            post = {**base, "topic_id_source": ident["topic_id_source"], "source_run_id": source_run,
                    "reservation": res, "freshness": fresh, "live_freshness": live}
            posts.append(post)
            inputs = post_inputs(run_dir, post, {t["post_id"]: t})
            sel_keys = ("total_score", "priority_band", "selection_reason", "audience_value", "brand_relevance",
                        "originality_potential", "content_opportunity", "strengths", "weaknesses", "brand_risks",
                        "limitations", "category", "content_category", "content_mix", "verification_status",
                        "verification_confidence")
            handoff_keys = ("authoritative_title", "factual_basis", "supported_claims", "supporting_evidence",
                            "source_urls", "required_attributions", "factual_limitations", "context_qualifications",
                            "corrections", "excluded_claims", "freshness_constraints")
            views.append({
                **base, "topic_id_source": ident["topic_id_source"], "source_run_id": source_run,
                "reservation": res, "selection": {k: t.get(k) for k in sel_keys},
                "handoff": {k: t.get(k) for k in handoff_keys},
                "step03": {k: (step03 or {}).get(k) for k in ("event_summary", "original_event_date",
                                                              "verification_reason", "confidence_basis",
                                                              "limitations", "new_development")},
                "always_excluded": inputs["excluded"],
                "freshness": {"at_evaluation": fresh, "live": live},
                "evidence_file": f"{source_run}/step-03/{(step03 or {}).get('evidence_file')}",
                "evidence_documents": [document_view(d, inputs["tiers"]) for d in inputs["documents"].values()],
            })

        head = {"schema_version": SCHEMA_VERSION, "run_id": run_dir.name, "generated_at": iso(now)}
        history = history_block(runs_dir, run_dir.name, ctx)
        evaluation = {"mode": mode, "evaluated_at": iso(at), "executed_at": iso(now),
                      "note": ("freshness evaluated at the historical time given by --as-of; live eligibility is "
                               "reported separately" if as_of else "freshness evaluated at execution time")}
        context = {**head, "evaluation": evaluation, "creator": {
                       **creator_context(ctx), "target_audience": ctx["creator"]["target_audience"],
                       "research_interests_not_expertise": ctx["creator"]["research_interests"],
                       "content_categories": ctx["creator"]["content_categories"]},
                   "content_preferences": {**ctx["selection"]["content_preferences"],
                                           "content_mix": ctx["selection"]["content_mix"]},
                   "history": history, "posts": views, "not_processed": not_processed,
                   "limits": {"posts_per_run": limit, "max_evidence_requests_per_post": MAX_REQUESTS_PER_POST,
                              "selected_in_step04": len(selected_doc["topics"])}}
        errors = validate_document(context, "strategy_context", SCHEMA)
        if errors:
            raise RuntimeError(f"strategy_context.json does not match its schema: {errors[0]}")
        finished = utcnow()
        state = {**head, "step": STEP, "evaluation": evaluation, "previous_step_files": previous_step_hashes(run_dir),
                 "posts": posts, "not_processed": not_processed, "history_check_status": history["check_status"],
                 "phases": {"prepare": {"started_at": iso(now), "finished_at": iso(finished),
                                        "duration_seconds": round((finished - now).total_seconds(), 1)}}}
        write_json(step_dir / "strategy_context.json", context)
        write_json(step_dir / "execution_state.json", state)
        status = "prepared" if posts else "no_work"
        if not posts:
            write_report(run_dir, state, outcome="no_work", posts_out=[], warnings=[], checks=[], now=finished)
        update_step_status(run_dir, STEP, status, posts=len(posts), not_processed=len(not_processed))
        log.info("step 05 prepared", extra={"posts": [p["post_id"] for p in posts], "mode": mode})
        return {"run_id": run_dir.name, "status": status, "evaluation": evaluation,
                "posts": [{k: p[k] for k in ("post_id", "event_id", "topic_id", "topic_id_source", "normalized_title")}
                          | {"freshness": {k: p["freshness"][k] for k in ("status", "age_hours_min", "use_by")}}
                          for p in posts],
                "not_processed": not_processed, "history_check_status": history["check_status"],
                "step_dir": str(step_dir)}


# --------------------------------------------------------------------------- collect
async def _fetch(requests: list[dict], ctx: dict, transport=None, resolver=None) -> tuple[dict, dict]:
    from scripts.verification.evidence_collector import EvidenceCollector
    from scripts.verification.execute_step03 import make_client
    kw = {k: v for k, v in (("transport", transport), ("resolver", resolver)) if v is not None}
    async with make_client(ctx, **kw) as client:
        collector = EvidenceCollector(client, ctx)
        by_post: dict[str, list[dict]] = {}
        for r in requests:
            docs = await collector.fetch({"kind": "url", "url": r["url"]})
            by_post.setdefault(r["post_id"], []).extend({**d, "request_reason": r["reason"]} for d in docs)
        return by_post, {"http": client.stats(), "errors": collector.errors}


def collect(run_dir: Path, requests: dict, ctx: dict, *, rerun: bool = False, transport=None, resolver=None) -> dict:
    step_dir = step_data_dir(run_dir, "05")
    try:
        state = read_json(step_dir / "execution_state.json")
    except FileNotFoundError:
        raise BlockedError("run `prepare` first (execution_state.json missing)")
    if (step_dir / "strategy_report.json").exists():
        raise FileExistsError("Step 05 was already finalized; rerun prepare to collect new evidence")
    errors = validate_document(requests, "evidence_requests", SCHEMA)
    prepared = {p["post_id"] for p in state["posts"]}
    if not errors and requests["run_id"] != run_dir.name:
        errors.append("run_id does not match the prepared run")
    for r in requests.get("requests", []) if not errors else []:
        if r["post_id"] not in prepared:
            errors.append(f"{r['post_id']}: not a prepared post")
    counts = {}
    for r in requests.get("requests", []) if not errors else []:
        counts[r["post_id"]] = counts.get(r["post_id"], 0) + 1
    errors += [f"{pid}: {n} requests exceed the cap of {MAX_REQUESTS_PER_POST}" for pid, n in counts.items()
               if n > MAX_REQUESTS_PER_POST]
    if errors:
        raise ValueError("evidence requests refused: " + "; ".join(errors))
    if (step_dir / "evidence").exists():
        if not rerun:
            raise FileExistsError("Step 05 evidence was already collected; pass --rerun to supersede it")
        archive(step_dir, ("evidence",), "collect")
    started = utcnow()
    with step_log(step_dir):
        by_post, stats = asyncio.run(_fetch(requests["requests"], ctx, transport, resolver))
        for pid, docs in by_post.items():
            write_json(step_dir / "evidence" / f"{pid}.json",
                       {"schema_version": SCHEMA_VERSION, "run_id": run_dir.name, "post_id": pid,
                        "generated_at": iso(utcnow()), "documents": docs})
        finished = utcnow()
        state["phases"]["collect"] = {"started_at": iso(started), "finished_at": iso(finished),
                                      "duration_seconds": round((finished - started).total_seconds(), 1),
                                      "requests": len(requests["requests"]), **stats}
        write_json(step_dir / "execution_state.json", state)
        update_step_status(run_dir, STEP, "collected", requests=len(requests["requests"]))
        log.info("step 05 evidence collected", extra={"requests": len(requests["requests"])})
    return {"run_id": run_dir.name, "status": "collected", "http": stats["http"], "errors": stats["errors"],
            "documents": [{"post_id": pid, "evidence_id": d["evidence_id"], "url": d.get("final_url") or d.get("url"),
                           "fetch_status": d.get("fetch_status"), "title": d.get("title"),
                           "text_chars": len(d.get("text") or "")} for pid, docs in by_post.items() for d in docs]}


# --------------------------------------------------------------------------- finalize
def strategy_id(run_id: str, post_id: str, topic_id: str) -> str:
    return "st-" + hashlib.sha256(f"{run_id}|{post_id}|{topic_id}".encode()).hexdigest()[:12]


def evidence_for(claims: list[dict]) -> list[dict]:
    seen = {}
    for c in claims:
        for e in c["evidence"]:
            seen.setdefault(e["evidence_id"], {k: e[k] for k in ("evidence_id", "url", "source_key", "tier")}
                            | {"claim_ids": []})["claim_ids"].append(c["claim_id"])
    return list(seen.values())


def check(name: str, errors: list[str]) -> dict:
    return {"name": name, "passed": not errors, "errors": errors}


def post_documents(run_dir: Path, head: dict, post: dict, inputs: dict, result: dict, ctx: dict,
                   history_status: str, created_at: str) -> dict[str, dict]:
    d, t = result["decision"], inputs["selected"]
    ready = d["strategy_status"] == "ready"
    approved = result["approved"]
    used = [c for c in approved if c["claim_id"] in result["used_ids"]]
    gaps = (d.get("claim_usage") or {}).get("evidence_gaps") or []
    policy = claim_policy.build_policy(head=head, post_id=post["post_id"], event_id=post["event_id"], selected=t,
                                       approved=approved, excluded=result["excluded"], used_ids=result["used_ids"],
                                       evidence_gaps=gaps)
    ident = {"post_id": post["post_id"], "event_id": post["event_id"], "topic_id": post["topic_id"]}
    selected_angle = next((a for a in d.get("candidate_angles") or [] if a["angle_id"] == d.get("selected_angle_id")),
                          None)
    g = d.get
    strategy = {
        "schema_version": SCHEMA_VERSION, "strategy_id": strategy_id(head["run_id"], post["post_id"], post["topic_id"]),
        "run_id": head["run_id"], **ident, "normalized_topic_title": t["normalized_title"],
        "category": t["content_category"], "content_mix": t.get("content_mix"),
        "creator_context": creator_context(ctx),
        "topic_analysis": g("topic_analysis"), "information_selection": g("information_selection"),
        "primary_objective": g("primary_objective"), "secondary_objective": g("secondary_objective"),
        "primary_audience": g("primary_audience"), "secondary_audience": g("secondary_audience"),
        "audience_problem": (g("primary_audience") or {}).get("problem"),
        "audience_value": (g("primary_audience") or {}).get("useful_outcome"),
        "candidate_angles": [{k: a[k] for k in ("angle_id", "name", "approach")} for a in g("candidate_angles") or []],
        "selected_angle": selected_angle, "angle_selection_reason": g("angle_selection_reason"),
        "originality_strategy": g("originality_strategy"), "primary_message": g("primary_message"),
        "supporting_messages": g("supporting_messages") or [], "audience_takeaway": g("audience_takeaway"),
        "practical_implications": g("practical_implications") or [], "desired_response": g("desired_response"),
        "content_structure": g("content_structure"), "hook_strategy": g("hook_strategy"),
        "cta_strategy": g("cta_strategy"), "tone_direction": g("tone_direction"),
        "technical_complexity": g("technical_complexity"), "content_depth": g("content_depth"),
        "visual_opportunities": g("visual_opportunities") or [],
        "approved_claims": used if ready else [], "supporting_evidence": evidence_for(used) if ready else [],
        "required_attributions": [a for a in policy["required_attributions"] if a["claim_id"] in result["used_ids"]],
        "factual_limitations": policy["factual_limitations"], "excluded_claims": policy["excluded_claims"],
        "additional_evidence": [{"claim_id": c["claim_id"], "text": c["text"], "attribution": c["attribution"],
                                 "evidence": c["evidence"], "independence_note": c["independence_note"]}
                                for c in approved if c["origin"] == "step05_additional"],
        "brand_risks": g("brand_risks"), "history_check_status": history_status,
        "history_assessment": g("history_assessment"),
        "freshness_constraints": {**t["freshness_constraints"],
                                  "at_strategy": {k: post["freshness"][k] for k in ("status", "age_hours_min",
                                                                                    "evaluated_at", "use_by")}},
        "persistence": {"topic_id_source": post["topic_id_source"], "source_run_id": post["source_run_id"],
                        "reservation": post["reservation"],
                        "note": ("reservation carried from the persistent backlog; Step 05 writes nothing to it"
                                 if post["topic_id_source"] == "persistent_backlog" else
                                 "run-local Step 04 selection: no persistent reservation exists; topic_id is derived "
                                 "with the backlog's identity rule and is not confirmed against a backlog")},
        "strategy_status": d["strategy_status"], "blocked_reason": d.get("blocked_reason"),
        "files": {n: n for n in POST_FILES if n != "content_strategy.json"}, "created_at": created_at,
    }
    base = {**head, **ident}
    return {
        "topic_analysis.json": {**base, "normalized_title": t["normalized_title"],
                                "verification": {"status": t["verification_status"],
                                                 "confidence": t["verification_confidence"]},
                                "selection": {"total_score": t["total_score"], "priority_band": t["priority_band"],
                                              "content_opportunity": t["content_opportunity"]},
                                "analysis": g("topic_analysis"), "freshness": post["freshness"]},
        "audience_analysis.json": {**base, "primary_objective": g("primary_objective"),
                                   "secondary_objective": g("secondary_objective"),
                                   "primary_audience": g("primary_audience"),
                                   "secondary_audience": g("secondary_audience"),
                                   "audience_focus_note": g("audience_focus_note")},
        "angle_evaluation.json": {**base, "candidate_angles": g("candidate_angles") or [],
                                  "selected_angle_id": g("selected_angle_id"),
                                  "angle_selection_reason": g("angle_selection_reason")},
        "claim_policy.json": policy,
        "content_strategy.json": strategy,
    }


def write_report(run_dir: Path, state: dict, *, outcome: str, posts_out: list[dict], warnings: list[str],
                 checks: list[dict], now: datetime, collect_phase: dict | None = None) -> dict:
    step_dir = step_data_dir(run_dir, "05")
    started = state["phases"]["prepare"]["started_at"]
    ready = [p for p in posts_out if p["strategy_status"] == "ready"]
    collected = state["phases"].get("collect") or {}
    report = {"schema_version": SCHEMA_VERSION, "run_id": run_dir.name, "step": STEP, "outcome": outcome,
              "started_at": started, "finished_at": iso(now),
              "duration_seconds": round((now - parse_date(started, now=now)).total_seconds(), 1),
              "phases": state["phases"], "evaluation": state["evaluation"],
              "counts": {"prepared_posts": len(state["posts"]), "ready": len(ready),
                         "blocked": len(posts_out) - len(ready), "not_processed": len(state["not_processed"]),
                         "additional_evidence_requests": collected.get("requests", 0),
                         "http_requests": (collected.get("http") or {}).get("requests_total", 0)},
              "posts": posts_out, "not_processed": state["not_processed"],
              "history_check_status": state["history_check_status"],
              "external_api_charges": {"estimated_usd": 0.0, "paid_providers_used": [],
                                       "note": "Step 05 calls no paid API; optional evidence fetches use free pages. "
                                               "Claude execution costs are not included."},
              "warnings": warnings, "errors": []}
    report_errors = validate_document(report, "strategy_report", SCHEMA)
    checks = checks + [check("schema:strategy_report.json", report_errors)]
    if report_errors:
        report["outcome"] = outcome = "failed"
    validation = {"schema_version": SCHEMA_VERSION, "run_id": run_dir.name, "stage": "finalized" if posts_out
                  else "prepared", "validated_at": iso(utcnow()), "outcome": outcome,
                  "passed": all(c["passed"] for c in checks), "checks": checks,
                  "semantic_review": "required: Claude rereads each content_strategy.json as an editor; schema "
                                     "validity and claim traceability do not establish editorial quality"}
    write_json(step_dir / "strategy_report.json", report)
    write_json(step_dir / "validation_report.json", validation)
    return report


def finalize(run_dir: Path, decisions: dict, ctx: dict, *, rerun: bool = False, now: datetime | None = None) -> dict:
    step_dir = step_data_dir(run_dir, "05")
    try:
        state = read_json(step_dir / "execution_state.json")
    except FileNotFoundError:
        raise BlockedError("run `prepare` first (execution_state.json missing)")
    if not state["posts"]:
        raise BlockedError("prepare found no topic to plan (outcome no_work); there is nothing to finalize")
    changed = changed_files(run_dir, state["previous_step_files"])
    if changed:
        raise BlockedError(f"previous step outputs changed since prepare ({changed[0]}); rerun prepare")
    now = now or utcnow()
    selected_doc, _, _ = load_step04(run_dir)
    selected_by_post = {t["post_id"]: t for t in selected_doc["topics"]}
    posts = {p["post_id"]: p for p in state["posts"]}
    inputs = {pid: post_inputs(run_dir, p, selected_by_post) for pid, p in posts.items()}
    results, checks = check_decisions(decisions, run_id=run_dir.name, posts=inputs, ctx=ctx,
                                      history_status=state["history_check_status"])
    checks["freshness"] = []
    if state["evaluation"]["mode"] == "live":
        for pid, p in posts.items():
            r = results.get(pid)
            step03 = inputs[pid]["step03"]
            fresh = freshness_now(selected_by_post[pid], step03, now, ctx)
            if r and r["decision"]["strategy_status"] == "ready" and not fresh["usable"]:
                checks["freshness"].append(f"{pid}: the topic expired after prepare ({'; '.join(fresh['reasons'])})")
    if any(checks.values()):
        raise DecisionError(checks)
    if (step_dir / "strategy_report.json").exists() and (step_dir / "posts").exists():
        if not rerun:
            raise FileExistsError("Step 05 was already finalized; pass --rerun to supersede it")
        archive(step_dir, FINALIZE_FILES + ("posts",), "finalize")

    with step_log(step_dir):
        update_step_status(run_dir, STEP, "running", stage="finalize")
        created_at = iso(now)
        head = {"schema_version": SCHEMA_VERSION, "run_id": run_dir.name, "generated_at": created_at}
        write_json(step_dir / "strategy_decisions.json", decisions)
        posts_out, all_checks, warnings = [], [check(f"decisions:{k}", v) for k, v in checks.items()], []
        for pid, post in posts.items():
            docs = post_documents(run_dir, head, post, inputs[pid], results[pid], ctx,
                                  state["history_check_status"], created_at)
            post_checks = [check("schema:content_strategy.json", validate_document(docs["content_strategy.json"],
                                                                                   None, SCHEMA)),
                           check("schema:claim_policy.json", validate_document(docs["claim_policy.json"],
                                                                               "claim_policy", SCHEMA))]
            strategy = docs["content_strategy.json"]
            ids = (strategy["post_id"], strategy["event_id"], strategy["topic_id"])
            post_checks.append(check("identity_preserved", [] if ids == (pid, post["event_id"], post["topic_id"])
                                     else [f"identity changed: {ids}"]))
            kept = {a["claim_id"] for a in docs["claim_policy.json"]["required_attributions"]}
            lost = [a["claim_id"] for a in inputs[pid]["selected"].get("required_attributions") or []
                    if a["claim_id"] not in kept]
            post_checks.append(check("attributions_preserved", [f"lost attribution for {c}" for c in lost]))
            limits = inputs[pid]["selected"].get("factual_limitations") or []
            post_checks.append(check("limitations_preserved", [] if strategy["factual_limitations"] == limits
                                     else ["factual_limitations differ from the Step 04 handoff"]))
            post_ok = all(c["passed"] for c in post_checks)
            post_dir = step_dir / "posts" / pid
            for name, doc in docs.items():
                write_json(post_dir / name, doc)
            write_json(post_dir / "validation_report.json",
                       {**head, "post_id": pid, "passed": post_ok, "strategy_status": strategy["strategy_status"],
                        "checks": post_checks})
            all_checks += [{**c, "name": f"{pid}:{c['name']}"} for c in post_checks]
            if post["topic_id_source"] == "derived_run_local":
                warnings.append(f"{pid}: run-local selection; topic_id is derived and no persistent reservation "
                                "exists")
            if strategy["additional_evidence"]:
                warnings.append(f"{pid}: {len(strategy['additional_evidence'])} additional claims were not verified "
                                "in Step 03; they rest on quoted evidence and must keep their attributions")
            posts_out.append({"post_id": pid, "event_id": post["event_id"], "topic_id": post["topic_id"],
                              "strategy_id": strategy["strategy_id"], "title": strategy["normalized_topic_title"],
                              "strategy_status": strategy["strategy_status"],
                              "blocked_reason": strategy["blocked_reason"],
                              "selected_angle": (strategy["selected_angle"] or {}).get("name"),
                              "primary_message": strategy["primary_message"],
                              "approved_claims_used": len(strategy["approved_claims"]), "validation_passed": post_ok,
                              "dir": f"step-05/posts/{pid}"})
        if state["history_check_status"] != "complete":
            warnings.append("history check is partial: no publishing history exists yet; only local Step 05 "
                            "strategies were inspected")
        unchanged = changed_files(run_dir, state["previous_step_files"])
        all_checks.append(check("previous_steps_unchanged", unchanged))
        ready = [p for p in posts_out if p["strategy_status"] == "ready"]
        passed = all(c["passed"] for c in all_checks)
        outcome = ("failed" if not passed else "no_ready_strategy" if not ready
                   else "success_with_warnings" if warnings else "success")
        finished = utcnow()
        state["phases"]["finalize"] = {"started_at": created_at, "finished_at": iso(finished),
                                       "duration_seconds": round((finished - now).total_seconds(), 1)}
        write_json(step_dir / "execution_state.json", state)
        report = write_report(run_dir, state, outcome=outcome, posts_out=posts_out, warnings=warnings,
                              checks=all_checks, now=finished)
        update_step_status(run_dir, STEP, report["outcome"], stage="finalize", ready=len(ready),
                           blocked=len(posts_out) - len(ready))
        log.info("step 05 finished", extra={"outcome": report["outcome"], "ready": len(ready)})
        return report


# --------------------------------------------------------------------------- CLI
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["prepare", "collect", "finalize"])
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--decisions", type=Path, help="Claude's strategy decisions JSON (finalize)")
    ap.add_argument("--requests", type=Path, help="additional evidence requests JSON (collect)")
    ap.add_argument("--as-of", help="historical replay: evaluate freshness at this ISO time (prepare)")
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
            as_of = parse_instant(args.as_of) if args.as_of else None
            if args.as_of and not as_of:
                raise ValueError(f"--as-of is not a date: {args.as_of!r}")
            out = prepare(run_dir, ctx, runs_dir=args.runs_dir, rerun=args.rerun, as_of=as_of)
            return emit(out, EXIT_CODES[out["status"]])
        if args.command == "collect":
            if not args.requests:
                raise ValueError("collect needs --requests")
            out = collect(run_dir, json.loads(args.requests.read_text()), ctx, rerun=args.rerun)
            return emit(out, 0)
        if not args.decisions:
            raise ValueError("finalize needs --decisions")
        report = finalize(run_dir, json.loads(args.decisions.read_text()), ctx, rerun=args.rerun)
        return emit({k: report[k] for k in ("run_id", "outcome", "counts", "posts", "not_processed",
                                            "duration_seconds", "external_api_charges", "warnings")}
                    | {"step_dir": str(step_data_dir(run_dir, "05"))}, EXIT_CODES[report["outcome"]])
    except BlockedError as e:
        update_step_status(run_dir, STEP, "blocked", error=str(e))
        return emit({"run_id": args.run_id, "outcome": "blocked", "error": str(e)}, 2)
    except DecisionError as e:
        return emit({"run_id": args.run_id, "outcome": "failed", "decision_errors": e.checks}, 1)
    except (FileExistsError, ValueError, json.JSONDecodeError) as e:
        return emit({"run_id": args.run_id, "outcome": "failed", "error": str(e)}, 1)


if __name__ == "__main__":
    sys.exit(main())
