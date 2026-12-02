"""Step 04 output validation and the selection report.

Every number in the report is computed from the written records; nothing is estimated.
Schema validity and correct arithmetic are necessary, not sufficient: Claude reviews the
editorial quality of the final selection (see steps/04-topic-selection.md).
"""

from __future__ import annotations

from statistics import mean, median

from scripts.research.schema import validate_document
from scripts.selection.evaluation_validator import EVALUATION_CHECKS

SCHEMA = "topic.schema.json"
SCHEMA_VERSION = "1.0"
REJECTED = ("rejected_low_score", "rejected_duplicate", "rejected_brand_risk", "rejected_insufficient_value",
            "rejected_stale")
DISPOSITIONS = ("selected", "reserve") + REJECTED + ("ineligible",)


def check(name: str, errors: list[str], ok_detail: str = "ok") -> dict:
    return {"name": name, "passed": not errors, "detail": "; ".join(errors[:5]) if errors else ok_detail}


def validate_outputs(*, outputs: dict[str, tuple[dict, str | None]], input_ids: list[str], ranked: list[dict],
                     ineligible: list[dict], evaluation_checks: dict[str, list[str]], unchanged: list[str],
                     coverage: list[dict], ctx: dict) -> list[dict]:
    checks = [check("previous_step_outputs_unchanged", unchanged, "Step 02 and Step 03 files match their "
                                                                  "prepare-time hashes")]
    for name in EVALUATION_CHECKS:
        checks.append(check(name, evaluation_checks.get(name, [])))
    for fname, (doc, definition) in outputs.items():
        checks.append(check(f"schema:{fname}", validate_document(doc, definition, SCHEMA)))

    seen = [r["event_id"] for r in ranked + ineligible]
    missing = sorted(set(input_ids) - set(seen))
    twice = sorted({e for e in seen if seen.count(e) > 1})
    checks.append(check("every_topic_dispositioned",
                        [f"no disposition: {missing[:5]}"] * bool(missing) + [f"several dispositions: {twice[:5]}"]
                        * bool(twice), f"{len(set(seen))} of {len(input_ids)} input topics"))

    selected = outputs["selected_topics.json"][0]["topics"]
    errors = [f"{t['event_id']} is {t['selection_status']}" for t in selected if t["selection_status"] != "selected"]
    errors += [f"{r['event_id']} is selected but missing from selected_topics" for r in ranked
               if r["selection_status"] == "selected" and r["event_id"] not in {t["event_id"] for t in selected}]
    limit = ctx["selection"]["generation"]["max_posts_per_run"]
    if len(selected) > limit:
        errors.append(f"{len(selected)} selected exceeds max_posts_per_run {limit}")
    checks.append(check("selected_topics_final_only", errors))

    unsupported = [f"{t['event_id']}: {c['claim_id']} is {c['status']}" for t in selected for c in t["supported_claims"]
                   if not (c["status"] == "supported" or (c["status"] == "partially_supported" and c["qualification"]))]
    untraced = [f"{t['event_id']}: {c['claim_id']}" for t in selected for c in t["supported_claims"]
                if not c["evidence"] or not all(e["url"] for e in c["evidence"])]
    checks.append(check("no_unsupported_claims_handed_off", unsupported))
    checks.append(check("selected_evidence_traceable", untraced))

    recorded = [c for c in coverage if c["status"] != "available" or c["errors"]]
    limits = [c for c in recorded if not c["limitations"] and not c["errors"]]
    checks.append(check("history_limitations_recorded", [f"{c['source']} is {c['status']} without a recorded "
                                                         "limitation" for c in limits]))
    return checks


def decide_outcome(*, checks: list[dict], selected: int, warnings: list[str], blocked: bool) -> str:
    if blocked:
        return "blocked"
    if not all(c["passed"] for c in checks):
        return "failed"
    if selected == 0:
        return "no_suitable_topics"
    return "success_with_warnings" if warnings else "success"


def score_distribution(ranked: list[dict], thresholds: list[dict]) -> dict:
    totals = [r["total_score"] for r in ranked]
    return {"by_band": {b["band"]: sum(r["score_band"] == b["band"] for r in ranked) for b in thresholds},
            "scores": sorted(totals, reverse=True),
            "highest": max(totals) if totals else None, "lowest": min(totals) if totals else None,
            "average": round(mean(totals), 1) if totals else None,
            "median": median(totals) if totals else None}


def build_report(*, run_id: str, outcome: str, started_at: str, finished_at: str, duration: float, phases: dict,
                 input_ids: list[str], ranked: list[dict], ineligible: list[dict], coverage: list[dict],
                 history_status: str, reasoning: str, warnings: list[str], errors: list[str], ctx: dict,
                 step03_rejected: int, fingerprint: dict) -> dict:
    sel = ctx["selection"]
    by_status = {s: sum(r["selection_status"] == s for r in ranked + ineligible) for s in DISPOSITIONS}
    selected = [r for r in ranked if r["selection_status"] == "selected"]
    return {
        "schema_version": SCHEMA_VERSION, "run_id": run_id, "step": "04", "outcome": outcome,
        "input_file": "step-03/verified_topics.json", "started_at": started_at, "finished_at": finished_at,
        "duration_seconds": duration, "phases": phases,
        "counts": {
            "input_topics": len(input_ids),
            "eligible_topics": len(input_ids) - len(ineligible),
            "evaluated_topics": len(ranked),
            "ineligible_topics": len(ineligible),
            "topics_meeting_minimum_score": sum(r["total_score"] >= sel["minimum_selection_score"] for r in ranked),
            "selected_topics": by_status["selected"],
            "reserve_topics": by_status["reserve"],
            "rejected_topics": sum(by_status[s] for s in REJECTED),
            "duplicates_detected": sum(r["duplicate_status"]["assessment"] == "duplicate" for r in ranked),
            "history_matches": sum(bool(r["duplicate_status"]["history_matches"]) for r in ranked),
            "brand_risk_exclusions": by_status["rejected_brand_risk"],
            "step03_rejected_events_not_input": step03_rejected,
        },
        "dispositions": by_status,
        "score_distribution": score_distribution(ranked, sel["thresholds"]),
        "minimum_selection_score": sel["minimum_selection_score"],
        "max_posts_per_run": sel["generation"]["max_posts_per_run"],
        "selected_category_distribution": {
            "content_category": {c: sum(r["content_category"] == c for r in selected)
                                 for c in sorted({r["content_category"] for r in selected})},
            "content_mix": {m: sum(r["content_mix"] == m for r in selected)
                            for m in sorted({r["content_mix"] for r in selected})}},
        "selected": [{"post_id": r["post_id"], "event_id": r["event_id"], "title": r["normalized_title"],
                      "total_score": r["total_score"], "rank": r["rank"], "priority_band": r["priority_band"]}
                     for r in selected],
        "history": {"check_status": history_status, "sources": coverage,
                    "limitations": [m for c in coverage for m in c["limitations"]] + [e for c in coverage
                                                                                       for e in c["errors"]]},
        "selection_reasoning": reasoning,
        "external_api_charges": {"estimated_usd": 0.0, "paid_providers_used": [],
                                 "note": "Step 04 makes no network requests; Claude execution costs are not included."},
        "config_fingerprint": fingerprint,
        "warnings": warnings, "errors": errors,
    }
