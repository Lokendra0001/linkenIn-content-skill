"""Step 02 research report, quality validation and execution outcome."""

from __future__ import annotations

from collections import Counter

from scripts.research.date_normalizer import iso, parse_date, utcnow
from scripts.research.duplicate_detector import is_valid_url, url_keys
from scripts.research.filters import AGE_FIELDS
from scripts.research.result_normalizer import SCHEMA_VERSION, domain_of
from scripts.research.schema import validate_document

DATE_FIELDS = ("published_at", "event_at", "updated_at", "first_seen_at")
REMOVAL_REASONS = {"malformed": "malformed_removed", "invalid_url": "malformed_removed",
                   "duplicate": "duplicates_removed", "outdated": "outdated_removed",
                   "raw_cap": "raw_cap_removed", "irrelevant": "irrelevant_removed"}


def _strings(obj, out: set) -> set:
    if isinstance(obj, str):
        out.add(obj)
    elif isinstance(obj, dict):
        for v in obj.values():
            _strings(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _strings(v, out)
    return out


def raw_url_index(raw_by_provider: dict[str, list[dict]]) -> dict[str, set]:
    """Every string in each provider's raw responses — used to trace candidates to real data."""
    return {p: _strings(entries, set()) for p, entries in raw_by_provider.items()}


def counts_from(results: dict, raw_discovered: int) -> dict:
    counts = {v: 0 for v in REMOVAL_REASONS.values()}
    for r in results["removed"]:
        counts[REMOVAL_REASONS[r["reason"]]] += 1
    return {"raw_candidates_discovered": raw_discovered, **counts, "final_candidates": len(results["candidates"])}


def source_diversity(candidates: list[dict]) -> dict:
    domains = {domain_of(c.get("original_url") or c.get("supporting_information", {}).get("publisher_url"))
               for c in candidates} - {None}
    names = Counter(c["source_name"] for c in candidates if c.get("source_name"))
    return {
        "by_source_type": dict(Counter(c["source_type"] for c in candidates)),
        "by_provider": dict(Counter(c["discovery_provider"] for c in candidates)),
        "by_category": dict(Counter(c["category"] or "unassigned" for c in candidates)),
        "unique_sources": len(names),
        "unique_domains": len(domains),
        "top_sources": names.most_common(10),
        "event_clusters_with_multiple_sources": len({c["event_cluster_id"] for c in candidates
                                                     if c.get("event_cluster_id")}),
    }


def charges(summaries: list[dict]) -> dict:
    paid = [s["provider"] for s in summaries if s.get("paid") and s["status"] in ("success", "partial")]
    if paid:
        return {"estimated_usd": None, "paid_providers_used": paid,
                "note": "Paid research providers were used; see their billing for exact charges."}
    return {"estimated_usd": 0.0, "paid_providers_used": [],
            "note": "No paid research provider was used. Excludes Claude execution and hosting costs."}


def check(name: str, passed: bool, detail: str) -> dict:
    return {"name": name, "passed": bool(passed), "detail": detail}


def validate_outputs(*, results: dict, plan: dict, summaries: list[dict], ctx: dict, raw_index: dict,
                     stage: str) -> list[dict]:
    cands = results["candidates"]
    checks = []
    errs = validate_document(results)
    checks.append(check("research_results_schema", not errs, "; ".join(errs[:5]) or "valid"))
    errs = validate_document(plan, "research_plan")
    checks.append(check("research_plan_schema", not errs, "; ".join(errs[:5]) or "valid"))

    fp_ok = plan["config_fingerprint"] == ctx["config_fingerprint"] == results["config_fingerprint"]
    checks.append(check("based_on_current_configuration", fp_ok,
                        "plan, results and current config share one fingerprint" if fp_ok
                        else "configuration changed since the plan was made"))
    cat_ids = {c["id"] for c in ctx["creator"]["content_categories"]}
    bad_cat = [c["candidate_id"] for c in cands if c["category"] is not None and c["category"] not in cat_ids]
    checks.append(check("categories_from_configuration", not bad_cat, f"unknown categories on {bad_cat[:5]}" if bad_cat
                        else "all categories are configured category ids or unassigned"))

    ids = [c["candidate_id"] for c in cands]
    dup_ids = [i for i, n in Counter(ids).items() if n > 1]
    checks.append(check("candidate_ids_unique", not dup_ids, f"duplicated: {dup_ids[:5]}" if dup_ids else f"{len(ids)} unique"))

    bad_url = [c["candidate_id"] for c in cands if not is_valid_url(c["discovery_url"])
               or not (is_valid_url(c["original_url"]) or "original_url_unresolved" in c["date_flags"])]
    checks.append(check("source_urls_preserved", not bad_url, f"missing source URL on {bad_url[:5]}" if bad_url
                        else "every candidate keeps its discovery URL and original URL (or flags it unresolved)"))

    fabricated_dates = []
    for c in cands:
        retrieved = parse_date(c["retrieved_at"])
        for f in DATE_FIELDS:
            if c[f] is None:
                continue
            dt = parse_date(c[f], now=retrieved)
            if not c["date_sources"].get(f) or dt is None:
                fabricated_dates.append(f"{c['candidate_id']}.{f}")
        if (c["published_at"] is None) != ("missing_published_at" in c["date_flags"]):
            fabricated_dates.append(f"{c['candidate_id']}.missing_published_at flag")
    checks.append(check("dates_not_fabricated", not fabricated_dates,
                        f"dates without provenance: {fabricated_dates[:5]}" if fabricated_dates
                        else "every date has recorded provenance; unknown dates are null and flagged"))

    stale = []
    now = parse_date(results["generated_at"])
    for c in cands:
        ref = next((f for f in AGE_FIELDS if c[f]), None)
        if ref and c["freshness_window_hours"] is not None:
            age = (now - parse_date(c[ref], now=now)).total_seconds() / 3600
            if age > c["freshness_window_hours"] + 1:
                stale.append(c["candidate_id"])
    checks.append(check("freshness_windows_respected", not stale, f"outside window: {stale[:5]}" if stale
                        else "no kept candidate is provably older than its window"))

    seen, dup_urls = {}, []
    for c in cands:
        for k in url_keys(c):
            if k in seen and seen[k] != c["candidate_id"]:
                dup_urls.append(k)
            seen[k] = c["candidate_id"]
    checks.append(check("duplicate_urls_handled", not dup_urls, f"shared URLs: {dup_urls[:3]}" if dup_urls
                        else "no two candidates share a normalized URL"))

    inconsistent = [s["provider"] for s in summaries
                    if (s["errors"] and s["status"] not in ("partial", "failed"))
                    or (s["status"] == "failed" and not s["errors"])]
    checks.append(check("source_failures_recorded", not inconsistent,
                        f"status/errors mismatch for {inconsistent}" if inconsistent
                        else "provider statuses match their recorded errors"))

    not_pending = [c["candidate_id"] for c in cands if c["verification_status"] != "pending"]
    checks.append(check("verification_pending", not not_pending, f"not pending: {not_pending[:5]}" if not_pending
                        else "all candidates await Step 03 verification"))

    budget = float(ctx["limits"].get("paid_research_budget_usd") or 0)
    paid_used = [s["provider"] for s in summaries if s.get("paid") and s["status"] in ("success", "partial")]
    checks.append(check("no_unauthorized_paid_provider", not paid_used or budget > 0,
                        f"paid providers used without budget: {paid_used}" if paid_used and budget <= 0
                        else f"paid providers used: {paid_used or 'none'}; budget ${budget:g}"))

    untraceable = []
    for c in cands:
        paths = [(c["discovery_provider"], c["original_url"], c["discovery_url"])] + [
            (v["provider"], None, v["discovery_url"]) for v in c["also_discovered_via"]]
        for provider, orig, disc in paths:
            idx = raw_index.get(provider, set())
            if not ((orig and orig in idx) or (disc and disc in idx)):
                untraceable.append(c["candidate_id"])
                break
    checks.append(check("no_fabricated_results", not untraceable, f"not traceable to raw responses: {untraceable[:5]}"
                        if untraceable else "every candidate traces to a stored raw provider response"))

    if stage == "reviewed":
        max_rel = int(plan.get("effective_limits", ctx["limits"])["max_relevant_candidates"])
        unreviewed = [c["candidate_id"] for c in cands if c["preliminary_relevance"] != "relevant"]
        checks.append(check("relevance_review_applied", not unreviewed and len(cands) <= max_rel,
                            f"unreviewed {unreviewed[:5]}; {len(cands)} kept, max {max_rel}"
                            if unreviewed or len(cands) > max_rel else f"{len(cands)} relevant (max {max_rel})"))
    return checks


def decide_outcome(*, checks: list[dict], summaries: list[dict], final_count: int, warnings: list[str]) -> str:
    if not all(c["passed"] for c in checks):
        return "failed"
    attempted = [s for s in summaries if s["status"] != "skipped"]
    if not attempted or not any(s["status"] in ("success", "partial") for s in attempted):
        return "blocked"
    if final_count == 0:
        return "no_relevant_results"
    return "success_with_warnings" if warnings else "success"


def build_report(*, run_id: str, stage: str, outcome: str, started_at: str, started_local: str, ctx: dict,
                 plan: dict, summaries: list[dict], queries: list[dict], results: dict, raw_discovered: int,
                 extraction: dict, http_stats: dict, warnings: list[str], errors: list) -> dict:
    status = {s["provider"]: s["status"] for s in summaries}
    report = {
        "schema_version": SCHEMA_VERSION, "run_id": run_id, "stage": stage, "outcome": outcome,
        "started_at": started_at, "finished_at": iso(utcnow()), "started_at_local": started_local,
        "timezone": ctx["timezone"], "planner": plan["planner"],
        "providers_attempted": [p for p, s in status.items() if s != "skipped"],
        "providers_succeeded": [p for p, s in status.items() if s in ("success", "partial")],
        "providers_failed": [p for p, s in status.items() if s == "failed"],
        "providers_skipped": [p for p, s in status.items() if s == "skipped"],
        "providers": summaries,
        "queries_executed": queries,
        "counts": counts_from(results, raw_discovered),
        "source_diversity": source_diversity(results["candidates"]),
        "extraction": extraction,
        "rate_limits": http_stats.get("rate_limits", []),
        "requests": {k: v for k, v in http_stats.items() if k != "rate_limits"},
        "warnings": warnings,
        "errors": errors,
        "external_research_api_charges": charges(summaries),
    }
    return report
