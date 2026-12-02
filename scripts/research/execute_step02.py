"""Step 02 — Market Research entry point.

    context  --run-id ID | --new-run          print the config-derived research context
    preferences                               show and validate the content preferences that decide what is researched
    collect  --run-id ID --plan FILE          run providers for a Claude-authored plan
    collect  (--run-id ID | --new-run) --auto-plan   unattended: config-derived fallback plan
    review   --run-id ID --relevance FILE     apply Claude's preliminary relevance review

Outputs go to runs/<run-id>/step-02/. Exit codes: 0 success / success_with_warnings /
no_relevant_results, 1 failed, 2 blocked.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import shutil
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.research import article_extractor  # noqa: E402
from scripts.research.config_loader import ConfigError, DEFAULT_CONFIG_DIR, build_research_context, preferences_summary  # noqa: E402
from scripts.research.date_normalizer import iso, local_now, utcnow  # noqa: E402
from scripts.research.duplicate_detector import assign_event_clusters, deduplicate  # noqa: E402
from scripts.research.filters import cap_round_robin, ensure_unique_ids, filter_outdated, remove_malformed  # noqa: E402
from scripts.research.plan import PlanError, build_fallback_plan, provider_authorized, validate_plan  # noqa: E402
from scripts.research.providers import arxiv, github, google_news, hacker_news, official_feeds, web_search  # noqa: E402
from scripts.research.report import (build_report, decide_outcome, raw_url_index,  # noqa: E402
                                     validate_outputs)
from scripts.research.result_normalizer import SCHEMA_VERSION, ProviderResult  # noqa: E402
from scripts.research.schema import validate_document  # noqa: E402
from scripts.utils.http_client import HttpClient  # noqa: E402
from scripts.utils.run_log import attach_log  # noqa: E402
from scripts.utils.run_paths import (DEFAULT_RUNS_DIR, create_run, read_json, resolve_run, step_data_dir,  # noqa: E402
                                     step_root, update_step_status, write_json)

STEP = "02"
RUNNERS = {
    "google_news": google_news.run,
    "official_feeds": official_feeds.run,
    "hacker_news": hacker_news.run,
    "github": github.run,
    "research_publications": arxiv.run,
    "web_search": web_search.run,
}
EXIT_CODES = {"success": 0, "success_with_warnings": 0, "no_relevant_results": 0, "failed": 1, "blocked": 2}
REVIEW_PENDING = "relevance review pending: run `review` with Claude's decisions before Step 03"
log = logging.getLogger("research.step02")


def run_log(run_dir: Path):
    return attach_log(run_dir / "logs" / "execution.log", "research")


def prepare_step_dir(run_dir: Path, rerun: bool) -> Path:
    step_dir = step_data_dir(run_dir, "02")
    if (step_dir / "research_results.json").exists():
        if not rerun:
            raise FileExistsError(f"{step_dir} already has results; pass --rerun to supersede them")
        backup = run_dir / f"step-02.superseded-{utcnow():%Y%m%d%H%M%S}"
        shutil.move(str(step_root(run_dir, "02")), str(backup))
        step_dir = step_data_dir(run_dir, "02")
    step_dir.mkdir(parents=True, exist_ok=True)
    (step_dir / "raw_results").mkdir(exist_ok=True)
    return step_dir


async def run_provider(name: str, client, plan: dict, ctx: dict, now, kwargs: dict) -> ProviderResult:
    ok, reason = provider_authorized(name, ctx)
    if not ok:
        r = ProviderResult(name)
        r.skip_reason = reason
        if name == "web_search" and kwargs.get("input_path") is not None:
            r.warnings.append("web search results were supplied but the provider is disabled in config; ignored")
        return r.finish()
    try:
        return await RUNNERS[name](client, plan, ctx, now=now, **kwargs)
    except Exception as e:  # provider-level isolation: a bug or hostile data in one source
        log.exception("provider crashed", extra={"provider": name})
        r = ProviderResult(name)
        r.errors.append({"kind": "internal_error", "message": f"{type(e).__name__}: {e}", "url": None,
                         "status": None, "query_id": None})
        return r.finish()


def provider_summary(r: ProviderResult, ctx: dict) -> dict:
    return {**r.summary(), "paid": bool(ctx["providers"][r.provider].get("paid"))}


def collect_warnings(plan: dict, summaries: list[dict], ctx: dict, http_stats: dict, extraction: dict) -> list[str]:
    w = [f"plan: {m}" for m in plan.get("validation_warnings", [])]
    if plan["planner"] == "config_fallback":
        w.append("plan: config-derived fallback planner used; no current-events reasoning was applied")
    for s in summaries:
        w += [f"{s['provider']}: {m}" for m in s["warnings"]]
        if s["status"] == "failed":
            w.append(f"{s['provider']}: provider failed ({len(s['errors'])} errors)")
        elif s["status"] == "partial":
            w.append(f"{s['provider']}: {len(s['errors'])} requests failed")
    families = sum(s["status"] in ("success", "partial") for s in summaries)
    minimum = int(plan["effective_limits"]["min_successful_source_families"])
    if families < minimum:
        w.append(f"only {families} source families succeeded; target is {minimum}")
    if http_stats["rate_limits"]:
        w.append(f"rate limited {len(http_stats['rate_limits'])} times; see rate_limits")
    if extraction.get("budget_exhausted"):
        w.append("request budget exhausted before all article extractions")
    return w


async def collect(run_dir: Path, plan: dict, ctx: dict, *, web_input: Path | None = None, rerun: bool = False,
                  transport=None, resolver=None, sleep=asyncio.sleep, feed_cache: Path | None = None) -> dict:
    run_id = run_dir.name
    step_dir = prepare_step_dir(run_dir, rerun)
    with run_log(run_dir):
        return await _collect(run_dir, step_dir, plan, ctx, web_input=web_input, transport=transport,
                              resolver=resolver, sleep=sleep, feed_cache=feed_cache)


async def _collect(run_dir, step_dir, plan, ctx, *, web_input, transport, resolver, sleep, feed_cache) -> dict:
    run_id = run_dir.name
    try:
        started, started_local = utcnow(), local_now(ctx["timezone"])
        update_step_status(run_dir, STEP, "running", stage="collect")
        plan, plan_warnings = validate_plan(plan, ctx)
        plan["validation_warnings"] = plan_warnings
        write_json(step_dir / "research_plan.json", plan)
        limits = plan["effective_limits"]
        log.info("collect started", extra={"run_id": run_id, "planner": plan["planner"],
                                           "queries": len(plan["queries"])})

        budgets = {p: int(cfg["max_requests"]) for p, cfg in ctx["providers"].items() if cfg.get("max_requests")}
        async with HttpClient(timeout=limits["request_timeout_seconds"], max_retries=int(limits["max_retries"]),
                              max_concurrency=int(limits["max_concurrent_requests"]),
                              max_requests=int(limits["max_requests_per_run"]), provider_budgets=budgets,
                              transport=transport, resolver=resolver, sleep=sleep) as client:
            kwargs_for = {"web_search": {"input_path": web_input},
                          "official_feeds": {"cache_path": feed_cache} if feed_cache else {},
                          "research_publications": {"sleep": sleep}}
            results = await asyncio.gather(*(run_provider(n, client, plan, ctx, started, kwargs_for.get(n, {}))
                                             for n in RUNNERS))

            raw_by_provider = {}
            for r in results:
                raw_by_provider[r.provider] = r.raw
                write_json(step_dir / "raw_results" / f"{r.provider}.json", {
                    "provider": r.provider, "status": r.status, "skip_reason": r.skip_reason,
                    "queries": r.queries, "responses": r.raw, "errors": r.errors, "warnings": r.warnings})
                log.info("provider finished", extra={"provider": r.provider, "status": r.status,
                                                     "candidates": len(r.candidates), "errors": len(r.errors)})

            candidates = [c for r in results for c in r.candidates]
            ensure_unique_ids(candidates)
            raw_discovered = len(candidates)
            removed = []
            candidates, rm = remove_malformed(candidates); removed += rm
            caps, hard_cap = ctx["freshness_caps"], limits["max_search_window_hours"]
            candidates, rm = filter_outdated(candidates, started, caps, hard_cap); removed += rm
            candidates, rm = deduplicate(candidates); removed += rm
            candidates, rm = cap_round_robin(candidates, int(limits["max_raw_candidates"])); removed += rm
            extraction = await article_extractor.extract_candidates(client, candidates,
                                                                    int(limits["max_article_extractions"]))
            extraction["budget_exhausted"] = any(c["extraction_notes"] == "request budget exhausted"
                                                 for c in candidates)
            # Newly extracted dates can prove an item old, or reveal URL duplicates.
            candidates, rm = filter_outdated(candidates, started, caps, hard_cap); removed += rm
            candidates, rm = deduplicate(candidates); removed += rm
            clusters = assign_event_clusters(candidates)
            http_stats = client.stats()

        token_env = ctx["providers"]["github"].get("token_env") or "GITHUB_TOKEN"
        http_stats["github_authenticated"] = bool(os.environ.get(token_env))
        summaries = [provider_summary(r, ctx) for r in results]
        doc = {
            "schema_version": SCHEMA_VERSION, "run_id": run_id, "step": STEP, "stage": "collected",
            "generated_at": iso(started), "timezone": ctx["timezone"], "config_fingerprint": ctx["config_fingerprint"],
            "plan_file": "research_plan.json",
            "relevance_review": {"status": "pending", "reviewer": None, "reviewed_at": None},
            "candidates": candidates, "removed": removed, "event_clusters": clusters,
        }
        warnings = collect_warnings(plan, summaries, ctx, http_stats, extraction) + [REVIEW_PENDING]
        errors = [{"provider": s["provider"], **e} for s in summaries for e in s["errors"]]
        queries = [{"provider": r.provider, **q} for r in results for q in r.queries]
        return finalize(step_dir, run_dir, doc, plan, ctx, summaries, queries, raw_by_provider, raw_discovered,
                        extraction, http_stats, warnings, errors, iso(started), started_local.isoformat(timespec="seconds"))
    except Exception as e:
        update_step_status(run_dir, STEP, "failed", error=f"{type(e).__name__}: {e}")
        log.exception("collect failed")
        raise


def finalize(step_dir, run_dir, doc, plan, ctx, summaries, queries, raw_by_provider, raw_discovered, extraction,
             http_stats, warnings, errors, started_at, started_local) -> dict:
    stage = doc["stage"]
    checks = validate_outputs(results=doc, plan=plan, summaries=summaries, ctx=ctx,
                              raw_index=raw_url_index(raw_by_provider), stage=stage)
    outcome = decide_outcome(checks=checks, summaries=summaries, final_count=len(doc["candidates"]),
                             warnings=warnings)
    report = build_report(run_id=doc["run_id"], stage=stage, outcome=outcome, started_at=started_at,
                          started_local=started_local, ctx=ctx, plan=plan, summaries=summaries, queries=queries,
                          results=doc, raw_discovered=raw_discovered, extraction=extraction,
                          http_stats=http_stats, warnings=warnings, errors=errors)
    report_errors = validate_document(report, "research_report")
    checks.append({"name": "research_report_schema", "passed": not report_errors,
                   "detail": "; ".join(report_errors[:5]) or "valid"})
    if report_errors:
        report["outcome"] = outcome = "failed"
    validation = {"schema_version": SCHEMA_VERSION, "run_id": doc["run_id"], "stage": stage,
                  "validated_at": iso(utcnow()), "outcome": outcome,
                  "passed": all(c["passed"] for c in checks), "checks": checks}
    write_json(step_dir / "research_results.json", doc)
    write_json(step_dir / "research_report.json", report)
    write_json(step_dir / "validation_report.json", validation)
    update_step_status(run_dir, STEP, outcome, stage=stage, candidates=len(doc["candidates"]))
    log.info("step 02 finished", extra={"stage": stage, "outcome": outcome, "candidates": len(doc["candidates"])})
    return report


# --------------------------------------------------------------------------- review
class ReviewError(ValueError):
    pass


def check_review(review: dict, doc: dict, ctx: dict, max_relevant: int) -> dict[str, dict]:
    if not isinstance(review, dict) or not isinstance(review.get("decisions"), list):
        raise ReviewError("review must be an object with a 'decisions' list")
    cats = {c["id"] for c in ctx["creator"]["content_categories"]}
    ids = {c["candidate_id"] for c in doc["candidates"]}
    decisions, errors = {}, []
    for d in review["decisions"]:
        cid = d.get("candidate_id")
        if cid not in ids:
            errors.append(f"unknown candidate {cid!r}")
        elif cid in decisions:
            errors.append(f"duplicate decision for {cid}")
        elif not isinstance(d.get("relevant"), bool) or not d.get("reason"):
            errors.append(f"{cid}: 'relevant' (bool) and 'reason' are required")
        elif d["relevant"] and d.get("category") not in cats:
            errors.append(f"{cid}: relevant candidates need a configured category id, got {d.get('category')!r}")
        else:
            decisions[cid] = d
    missing = ids - set(decisions)
    if missing:
        errors.append(f"{len(missing)} candidates have no decision, e.g. {sorted(missing)[:3]}")
    relevant = sum(d["relevant"] for d in decisions.values())
    if relevant > max_relevant:
        errors.append(f"{relevant} marked relevant; max_relevant_candidates is {max_relevant}")
    if errors:
        raise ReviewError("; ".join(errors[:10]))
    return decisions


def review(run_dir: Path, review_doc: dict, ctx: dict) -> dict:
    step_dir = step_data_dir(run_dir, "02")
    doc = read_json(step_dir / "research_results.json")
    if doc["stage"] != "collected":
        raise ReviewError("results are already reviewed; rerun `collect --rerun` to review again")
    plan = read_json(step_dir / "research_plan.json")
    prev = read_json(step_dir / "research_report.json")
    max_relevant = int(plan["effective_limits"]["max_relevant_candidates"])
    decisions = check_review(review_doc, doc, ctx, max_relevant)

    with run_log(run_dir):
        kept = []
        for c in doc["candidates"]:
            d = decisions[c["candidate_id"]]
            if not d["relevant"]:
                doc["removed"].append({"candidate_id": c["candidate_id"], "title": c["title"],
                                       "provider": c["discovery_provider"],
                                       "url": c["original_url"] or c["discovery_url"],
                                       "reason": "irrelevant", "detail": str(d["reason"])[:500]})
                continue
            c["preliminary_relevance"] = "relevant"
            c["category"] = d["category"]
            c["relevance_reason"] = str(d["reason"])[:500]
            if d.get("event_date_note"):
                c["event_date_note"] = str(d["event_date_note"])[:500]
            if d.get("possibly_old_event") and "possibly_old_event" not in c["date_flags"]:
                c["date_flags"].append("possibly_old_event")
            kept.append(c)
        doc["candidates"] = kept
        doc["event_clusters"] = assign_event_clusters(kept)
        doc["stage"] = "reviewed"
        doc["relevance_review"] = {"status": "completed", "reviewer": str(review_doc.get("reviewer") or "claude"),
                                   "reviewed_at": iso(utcnow())}
        raw_by_provider = {}
        for f in (step_dir / "raw_results").glob("*.json"):
            data = read_json(f)
            raw_by_provider[data["provider"]] = data["responses"]
        warnings = [w for w in prev["warnings"] if w != REVIEW_PENDING]
        return finalize(step_dir, run_dir, doc, plan, ctx, prev["providers"], prev["queries_executed"],
                        raw_by_provider, prev["counts"]["raw_candidates_discovered"], prev["extraction"],
                        {**prev["requests"], "rate_limits": prev["rate_limits"]}, warnings, prev["errors"],
                        prev["started_at"], prev.get("started_at_local", ""))


# --------------------------------------------------------------------------- CLI
def summary_line(report: dict, run_dir: Path) -> dict:
    return {"run_id": report["run_id"], "run_dir": str(run_dir), "stage": report["stage"],
            "outcome": report["outcome"], "counts": report["counts"],
            "providers": {p["provider"]: p["status"] for p in report["providers"]},
            "warnings": report["warnings"],
            "external_research_api_charges": report["external_research_api_charges"]}


def get_run(args) -> tuple[str, Path]:
    if args.run_id and args.new_run:
        raise SystemExit("use either --run-id or --new-run")
    if args.new_run:
        return create_run(args.runs_dir, created_by="step02-standalone")
    if not args.run_id:
        raise SystemExit("--run-id is required (or --new-run for a standalone research run)")
    return args.run_id, resolve_run(args.run_id, args.runs_dir)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["context", "preferences", "collect", "review"])
    ap.add_argument("--run-id")
    ap.add_argument("--new-run", action="store_true", help="create a new standalone research run")
    ap.add_argument("--plan", type=Path, help="Claude-authored research_plan JSON")
    ap.add_argument("--auto-plan", action="store_true", help="use the config-derived fallback plan")
    ap.add_argument("--web-search-results", type=Path)
    ap.add_argument("--relevance", type=Path, help="Claude's relevance review JSON")
    ap.add_argument("--rerun", action="store_true", help="supersede existing Step 02 results in this run")
    ap.add_argument("--config-dir", type=Path, default=DEFAULT_CONFIG_DIR)
    ap.add_argument("--runs-dir", type=Path, default=DEFAULT_RUNS_DIR)
    args = ap.parse_args(argv)

    try:
        ctx = build_research_context(args.config_dir)
    except ConfigError as e:
        print(json.dumps({"outcome": "blocked", "error": f"configuration: {e}"}))
        return 2

    if args.command == "preferences":              # read-only: no run is created
        print(preferences_summary(ctx) + "\n\nPreferences are valid. They apply from the next run.")
        return 0

    if args.command == "context":
        run_id, run_dir = get_run(args)
        now_local = local_now(ctx["timezone"])
        print(json.dumps({"run_id": run_id, "run_dir": str(run_dir), "now_utc": iso(utcnow()),
                          "now_local": now_local.isoformat(timespec="seconds"),
                          "research_context": ctx}, indent=2, ensure_ascii=False))
        return 0

    if args.command == "collect":
        if bool(args.plan) == bool(args.auto_plan):
            raise SystemExit("collect needs exactly one of --plan or --auto-plan")
        if args.new_run and not args.auto_plan:
            raise SystemExit("--new-run with collect requires --auto-plan; use `context --new-run` to plan first")
        run_id, run_dir = get_run(args)
        if args.auto_plan:
            plan = build_fallback_plan(ctx, run_id=run_id, now_local=local_now(ctx["timezone"]))
        else:
            plan = json.loads(args.plan.read_text())
            if plan.get("run_id") != run_id:
                raise SystemExit(f"plan run_id {plan.get('run_id')!r} does not match {run_id!r}")
        try:
            report = asyncio.run(collect(run_dir, plan, ctx, web_input=args.web_search_results, rerun=args.rerun))
        except PlanError as e:
            print(json.dumps({"run_id": run_id, "outcome": "failed", "plan_errors": e.errors}, indent=2))
            return 1
        except FileExistsError as e:
            print(json.dumps({"run_id": run_id, "outcome": "failed", "error": str(e)}))
            return 1
        print(json.dumps(summary_line(report, run_dir), indent=2, ensure_ascii=False))
        return EXIT_CODES[report["outcome"]]

    if not args.relevance or not args.run_id:
        raise SystemExit("review needs --run-id and --relevance")
    run_dir = resolve_run(args.run_id, args.runs_dir)
    try:
        report = review(run_dir, json.loads(args.relevance.read_text()), ctx)
    except ReviewError as e:
        print(json.dumps({"run_id": args.run_id, "outcome": "failed", "review_errors": str(e)}, indent=2))
        return 1
    print(json.dumps(summary_line(report, run_dir), indent=2, ensure_ascii=False))
    return EXIT_CODES[report["outcome"]]


if __name__ == "__main__":
    sys.exit(main())
