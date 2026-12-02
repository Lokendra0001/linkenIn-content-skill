"""Step 03 output validation and the verification report.

Every number in the report is computed from the written outputs and the recorded HTTP
statistics; nothing is estimated. Schema validity is necessary, not sufficient: the semantic
review of the verdicts is Claude's responsibility (see steps/03-news-verification.md).
"""

from __future__ import annotations

from scripts.research.plan import provider_authorized
from scripts.research.schema import validate_document
from scripts.verification.claim_validator import DECISION_CHECKS, VERIFIED

SCHEMA = "verification.schema.json"
SCHEMA_VERSION = "1.0"
# Request accounting names -> the research provider whose authorization covers them.
PROVIDER_OF = {"url_resolution": None, "evidence_pages": None, "google_news": "google_news",
               "hacker_news": "hacker_news", "github": "github", "research_publications": "research_publications"}
EVENT_STATUSES = ("verified", "verified_with_corrections", "partially_verified", "unverified", "contradicted",
                  "outdated")


def check(name: str, errors: list[str], ok_detail: str = "ok") -> dict:
    return {"name": name, "passed": not errors, "detail": "; ".join(errors[:5]) if errors else ok_detail}


def paid_provider_errors(requests_by_provider: dict, ctx: dict) -> list[str]:
    errors = []
    for name, count in requests_by_provider.items():
        if name not in PROVIDER_OF:
            errors.append(f"requests made under unknown provider {name!r} ({count})")
            continue
        provider = PROVIDER_OF[name]
        if provider:
            ok, reason = provider_authorized(provider, ctx)
            if not ok:
                errors.append(f"{name}: {count} requests although the provider is {reason}")
    return errors


def validate_outputs(*, outputs: dict[str, tuple[dict, str | None]], records: list[dict], dispositions: list[dict],
                     candidates: dict, decision_checks: dict[str, list[str]], step02_unchanged: list[str],
                     requests_by_provider: dict, ctx: dict) -> list[dict]:
    checks = [check("step02_inputs_unchanged", step02_unchanged, "Step 02 files match their prepare-time hashes")]
    for name in DECISION_CHECKS:
        checks.append(check(name, decision_checks.get(name, [])))
    for fname, (doc, definition) in outputs.items():
        checks.append(check(f"schema:{fname}", validate_document(doc, definition, SCHEMA)))
    ids = [r["event_id"] for r in records]
    checks.append(check("unique_event_ids", [f"duplicate {i}" for i in set(ids) if ids.count(i) > 1]))
    seen = [d["candidate_id"] for d in dispositions]
    missing = sorted(set(candidates) - set(seen))
    dup = sorted({c for c in seen if seen.count(c) > 1})
    checks.append(check("all_candidates_dispositioned",
                        [f"no disposition: {missing[:5]}"] * bool(missing) + [f"several dispositions: {dup[:5]}"] * bool(dup),
                        f"{len(set(seen))} of {len(candidates)} candidates"))
    prov = []
    for r in records:
        lead = [d for d in dispositions if d["event_id"] == r["event_id"] and d["role"] == "lead"]
        if len(lead) != 1:
            prov.append(f"{r['event_id']} has {len(lead)} lead candidates")
        if {t["candidate_id"] for t in r["original_titles"]} != set(r["candidate_ids"]):
            prov.append(f"{r['event_id']} lost original titles")
    checks.append(check("cluster_provenance_preserved", prov))
    verified_topics = outputs["verified_topics.json"][0]["topics"]
    checks.append(check("verified_topics_eligible_only",
                        [f"{t['event_id']} is {t['verification_status']}" for t in verified_topics
                         if t["verification_status"] not in VERIFIED or not t["eligible_for_topic_selection"]]
                        + [f"{r['event_id']} is eligible but missing from verified_topics" for r in records
                           if r["eligible_for_topic_selection"] and r["event_id"] not in
                           {t["event_id"] for t in verified_topics}]))
    checks.append(check("no_unauthorized_paid_providers", paid_provider_errors(requests_by_provider, ctx),
                        "only free, enabled providers were used"))
    return checks


def decide_outcome(*, checks: list[dict], eligible: int, warnings: list[str], blocked: bool) -> str:
    if blocked:
        return "blocked"
    if not all(c["passed"] for c in checks):
        return "failed"
    if eligible == 0:
        return "no_verified_topics"
    return "success_with_warnings" if warnings else "success"


def build_report(*, run_id: str, outcome: str, state: dict, records: list[dict], dispositions: list[dict],
                 resolved: list[dict], documents: list[dict], assessments: dict, claims: list[dict],
                 finished_at: str, duration: float, warnings: list[str], errors: list[dict], fingerprints: dict,
                 ctx: dict) -> dict:
    by_status = {s: sum(r["verification_status"] == s for r in records) for s in EVENT_STATUSES}
    claim_counts = {k: sum(c["status"] == k for c in claims)
                    for k in ("supported", "partially_supported", "contradicted", "unverified")}
    claim_counts["total"] = len(claims)
    by_method = {}
    for r in resolved:
        if r["resolution_method"] and r["resolution_method"] != "provided_by_step02":
            by_method[r["resolution_method"]] = by_method.get(r["resolution_method"], 0) + 1
    ok_docs = [d for d in documents if d["fetch_status"] in ("success", "partial")]
    primary_keys = {d["source_key"] for d in ok_docs if (assessments.get(d["source_key"]) or {}).get("tier") == "primary"}
    phases = state["phases"]
    totals, by_provider, cache_hits, rate_limits, failures = 0, {}, 0, [], {}
    for p in phases.values():
        http = p.get("http") or {}
        totals += http.get("requests_total", 0)
        cache_hits += http.get("cache_hits", 0)
        for k, v in (http.get("requests_by_provider") or {}).items():
            by_provider[k] = by_provider.get(k, 0) + v
        rate_limits += http.get("rate_limits", [])
        for e in p.get("errors", []):
            key = (e.get("provider") or "unknown", e.get("kind") or "unknown")
            failures[key] = failures.get(key, 0) + 1
    return {
        "schema_version": SCHEMA_VERSION, "run_id": run_id, "step": "03", "outcome": outcome,
        "input_file": "step-02/research_results.json", "phases": phases,
        "started_at": phases["prepare"]["started_at"], "finished_at": finished_at, "duration_seconds": duration,
        "counts": {
            "input_candidates": len(dispositions),
            "original_urls_available_initially": sum(r["resolution_status"] == "original_available" for r in resolved),
            "additional_urls_resolved": sum(r["resolution_status"] == "resolved" for r in resolved),
            "resolved_unconfirmed_domain": sum(r["resolution_status"] == "resolved_unconfirmed_domain" for r in resolved),
            "unresolved_urls": sum(r["resolution_status"] == "unresolved" for r in resolved),
            "evidence_documents": len(documents),
            "sources_inspected": len(ok_docs),
            "evidence_documents_unavailable": len(documents) - len(ok_docs),
            "distinct_source_sites": len({d["source_key"] for d in ok_docs}),
            "primary_sources_discovered": len(primary_keys),
            "independent_supporting_sources": sum(r["independent_source_count"] for r in records),
            "independent_credible_supporting_sources": sum(r["independent_credible_source_count"] for r in records),
            "duplicate_candidates_grouped": sum(d["role"] == "duplicate" for d in dispositions),
            "unique_event_clusters": len(records),
            "eligible_topics": sum(r["eligible_for_topic_selection"] for r in records),
            "rejected_or_unresolved_topics": sum(not r["eligible_for_topic_selection"] for r in records),
        },
        "claims": claim_counts,
        "events_by_status": by_status,
        "url_resolution": {"by_method": by_method},
        "requests": {"total": totals, "by_provider": by_provider, "cache_hits": cache_hits},
        "provider_failures": [{"provider": p, "kind": k, "count": n} for (p, k), n in sorted(failures.items())],
        "rate_limits": rate_limits,
        "external_verification_api_charges": {
            "estimated_usd": 0.0,
            "paid_providers_used": sorted(k for k in by_provider if PROVIDER_OF.get(k)
                                          and ctx["providers"][PROVIDER_OF[k]].get("paid")),
            "note": "Only free providers and direct page fetches were used; Claude execution and infrastructure "
                    "costs are not included."},
        "config_fingerprint": fingerprints,
        "warnings": warnings, "errors": errors,
    }
