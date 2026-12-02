"""Validate Claude's Step 04 evaluations and build the scored records and the claims handoff.

Claude decides every criterion score, the brand-safety and duplicate judgements, the
dispositions and the claims approved for later steps. This module enforces the deterministic
rules around those decisions:

- scores fall within the configured ranges and come with justifications;
- dispositions respect the configured thresholds and limits;
- no unsupported claim is approved;
- overrides of the ranking are explained.

It also copies claim text, evidence and URLs from Step 03 so nothing is retyped. Any failed
check refuses the whole set of evaluations, and nothing is written.
"""

from __future__ import annotations

import re
from datetime import datetime

from scripts.research.schema import validate_document
from scripts.selection import topic_ranker, topic_scorer
from scripts.selection.eligibility_validator import all_claims
from scripts.verification.claim_validator import PRERELEASE_WORDS

SCHEMA = "topic.schema.json"
EVALUATION_CHECKS = (
    "evaluations_schema", "topics_evaluated", "only_eligible_evaluated", "categories_configured", "score_ranges",
    "justifications_present", "thresholds_respected", "selection_limit", "duplicates_handled", "brand_suitability",
    "stale_handled", "overrides_documented", "claims_handoff_supported", "evidence_traceable",
    "attributions_recorded", "freshness_constraints",
)
SELECTABLE = ("selected", "reserve")
BRAND_REJECT_LEVELS = ("medium", "high", "unacceptable")
NOT_SELECTABLE_LEVELS = ("high", "unacceptable")
# Claims whose speaker must stay attached to them in every later step.
ATTRIBUTED = ("reported_statement", "company_claim", "prediction", "opinion", "allegation")
PUBLICATION_STATUS = re.compile(r"\bpreprint\b|\bpeer[- ]?review", re.I)
CORRECTION_FLAG = "Step 03 corrected the original reporting"
FACTUAL_BASIS = ("Use only supported_claims, with their attributions, qualifications and factual_limitations. "
                 "The original headlines and excluded_claims are not authoritative sources.")


class EvaluationError(ValueError):
    def __init__(self, checks: dict[str, list[str]]):
        failed = {k: v for k, v in checks.items() if v}
        super().__init__("; ".join(f"{k}: {v[0]}" for k, v in failed.items()))
        self.checks = failed


def parse_instant(value: str | None) -> datetime | None:
    """An ISO 8601 instant with an offset, or None. Future values are allowed (unlike parse_date)."""
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else None


def _source_names(topic: dict) -> dict[str, str | None]:
    sources = [topic.get("primary_source")] + list(topic.get("supporting_sources") or [])
    return {s["evidence_id"]: s.get("source_name") for s in sources if s}


def build_handoff(topic: dict, handoff: dict, err) -> dict:
    """The factual handoff for a selected topic. `err(check, message)` records violations."""
    claims = {c["claim_id"]: c for c in all_claims(topic)}
    approved, seen = [], set()
    for a in handoff["approved_claims"]:
        c = claims.get(a["claim_id"])
        if c is None:
            err("claims_handoff_supported", f"{a['claim_id']} is not a claim of this topic")
            continue
        if a["claim_id"] in seen:
            err("claims_handoff_supported", f"{a['claim_id']} is approved twice")
            continue
        seen.add(a["claim_id"])
        qualification = (a.get("qualification") or "").strip() or None
        if c["status"] == "supported" or (c["status"] == "partially_supported" and qualification):
            approved.append((c, qualification))
        elif c["status"] == "partially_supported":
            err("claims_handoff_supported", f"{c['claim_id']} is only partially supported and needs a qualification")
        else:
            err("claims_handoff_supported", f"{c['claim_id']} is {c['status']} and cannot be approved")
    if not any(c["central"] and c["status"] == "supported" for c, _ in approved):
        err("claims_handoff_supported", "approve at least one supported central claim")

    for c, _ in approved:
        if not c["evidence"] or any(not e.get("url") for e in c["evidence"]):
            err("evidence_traceable", f"{c['claim_id']} has no traceable evidence")

    attributed = {a["claim_id"] for a in handoff["required_attributions"]}
    approved_ids = {c["claim_id"] for c, _ in approved}
    for cid in attributed - approved_ids:
        err("attributions_recorded", f"attribution given for {cid}, which is not an approved claim")
    for c, _ in approved:
        if c["assertion_type"] in ATTRIBUTED and c["claim_id"] not in attributed:
            err("attributions_recorded", f"{c['claim_id']} is a {c['assertion_type']} and needs a required attribution")

    limitations = list(dict.fromkeys(list(topic.get("limitations") or []) + handoff["factual_limitations"]))
    stated = " ".join(limitations + handoff["context_qualifications"] + [q for _, q in approved if q])
    if any(c["assertion_type"] == "research_finding" for c, _ in approved) and not PUBLICATION_STATUS.search(stated):
        err("claims_handoff_supported", "research findings are approved: a limitation or qualification must state "
                                        "the publication status (preprint / peer review)")
    if (PRERELEASE_WORDS.search(topic["normalized_title"]) or any(PRERELEASE_WORDS.search(c["text"])
                                                                  for c, _ in approved)) \
            and not PRERELEASE_WORDS.search(stated):
        err("claims_handoff_supported", "pre-release software: a limitation or qualification must preserve the "
                                        "release classification")

    excluded = [{"claim_id": c["claim_id"], "text": c["text"], "reason": f"Step 03 status: {c['status']}",
                 "source": "step03"}
                for c in claims.values() if c["status"] in ("unverified", "contradicted", "pending")]
    excluded += [{"claim_id": c["claim_id"], "text": c["text"],
                  "reason": "partially supported and not approved with a qualification", "source": "step03"}
                 for c in claims.values() if c["status"] == "partially_supported" and c["claim_id"] not in approved_ids]
    if topic.get("headline_accuracy") != "accurate":
        excluded += [{"claim_id": None, "text": t["title"], "source": "step03",
                      "reason": "original headline was corrected in Step 03; use authoritative_title and corrections"}
                     for t in topic.get("original_titles") or []]
    for x in handoff["excluded_claims"]:
        if x.get("claim_id") and x["claim_id"] not in claims:
            err("claims_handoff_supported", f"excluded claim {x['claim_id']} is not a claim of this topic")
        if x.get("claim_id") in approved_ids:
            err("claims_handoff_supported", f"{x['claim_id']} is both approved and excluded")
        excluded.append({"claim_id": x.get("claim_id"), "text": x["text"], "reason": x["reason"], "source": "claude"})

    names = _source_names(topic)
    evidence = {}
    for c, _ in approved:
        for e in c["evidence"]:
            evidence.setdefault(e["evidence_id"], {"evidence_id": e["evidence_id"], "url": e["url"],
                                                   "source_key": e["source_key"],
                                                   "source_name": names.get(e["evidence_id"]), "tier": e["tier"]})
    primary = (topic.get("primary_source") or {}).get("evidence_id")
    ordered = sorted(evidence.values(), key=lambda e: (e["evidence_id"] != primary, e["tier"] != "primary"))
    return {
        "authoritative_title": topic["normalized_title"],
        "factual_basis": FACTUAL_BASIS,
        "supported_claims": [{"claim_id": c["claim_id"], "text": c["text"], "claim_type": c["claim_type"],
                              "assertion_type": c["assertion_type"], "central": c["central"], "status": c["status"],
                              "qualification": q,
                              "evidence": [{k: e[k] for k in ("evidence_id", "url", "source_key", "tier", "excerpt")}
                                           for e in c["evidence"]]} for c, q in approved],
        "supporting_evidence": ordered,
        "source_urls": list(dict.fromkeys(e["url"] for e in ordered)),
        "required_attributions": [{"claim_id": a["claim_id"], "attribution": a["attribution"].strip()}
                                  for a in handoff["required_attributions"]],
        "factual_limitations": limitations,
        "context_qualifications": handoff["context_qualifications"],
        "corrections": topic.get("corrections") or [],
        "excluded_claims": excluded,
    }


def check_evaluations(evaluations: dict, *, prepared: dict, ctx: dict, now: datetime,
                      selected_at: str) -> tuple[list[dict], dict[str, list[str]]]:
    """Returns (ranked scored records, check name -> errors).

    `prepared` holds `eligible` (event_id -> Step 03 topic), `eligibility` (event_id -> check
    result), `history` (event_id -> {matches, signal}), `ineligible_ids` and `history_check_status`.
    """
    sel = ctx["selection"]
    checks = {name: [] for name in EVALUATION_CHECKS}
    checks["evaluations_schema"] = validate_document(evaluations, "selection_evaluations", SCHEMA)
    if checks["evaluations_schema"]:
        return [], checks
    if evaluations["run_id"] != prepared["run_id"]:
        checks["evaluations_schema"].append("run_id does not match the prepared run")

    eligible = prepared["eligible"]
    by_id = {}
    for ev in evaluations["evaluations"]:
        if ev["event_id"] in by_id:
            checks["topics_evaluated"].append(f"{ev['event_id']} is evaluated twice")
        by_id[ev["event_id"]] = ev
    for eid in eligible:
        if eid not in by_id:
            checks["topics_evaluated"].append(f"{eid} has no evaluation")
    for eid in by_id:
        if eid in prepared["ineligible_ids"]:
            checks["only_eligible_evaluated"].append(f"{eid} is ineligible and cannot be evaluated for selection")
        elif eid not in eligible:
            checks["topics_evaluated"].append(f"{eid} is not a Step 03 topic of this run")

    categories = {c["id"] for c in ctx["creator"]["content_categories"]}
    mix = {m["id"] for m in sel["content_mix"]}
    ceiling = topic_scorer.reject_ceiling(sel["thresholds"])
    minimum = sel["minimum_selection_score"]
    records = []
    for eid, topic in eligible.items():
        ev = by_id.get(eid)
        if ev is None:
            continue
        err = lambda name, msg, eid=eid: checks[name].append(f"{eid}: {msg}")  # noqa: E731
        if ev["content_category"] not in categories:
            err("categories_configured", f"content_category {ev['content_category']!r} is not configured")
        if ev["content_mix"] not in mix:
            err("categories_configured", f"content_mix {ev['content_mix']!r} is not configured")
        ranges, reasons = topic_scorer.score_errors(ev["scores"], sel["criteria"])
        for m in ranges:
            err("score_ranges", m)
        for m in reasons:
            err("justifications_present", m)
        if ranges:
            continue
        total = topic_scorer.total_score(ev["scores"], sel["criteria"])
        band = topic_scorer.score_band(total, sel["thresholds"])
        status = ev["selection_status"]
        risk, dup, fresh = ev["brand_risks"], ev["duplicate_assessment"], ev["freshness_assessment"]
        flags = prepared["eligibility"][eid].get("review_flags", [])
        signal = prepared["history"][eid]["signal"]

        if status == "selected" and total < minimum:
            err("thresholds_respected", f"selected with {total}, below minimum_selection_score {minimum}")
        if status == "reserve" and total <= ceiling:
            err("thresholds_respected", f"reserve with {total}, which is in the reject band (<= {ceiling})")
        if status == "rejected_low_score" and total >= minimum:
            err("thresholds_respected", f"rejected_low_score with {total}, which meets the minimum {minimum}")

        if status == "selected" and risk["level"] in NOT_SELECTABLE_LEVELS:
            err("brand_suitability", f"brand risk {risk['level']} cannot be selected")
        if risk["level"] == "unacceptable" and status != "rejected_brand_risk":
            err("brand_suitability", "unacceptable brand risk must be rejected_brand_risk")
        if status == "rejected_brand_risk" and (risk["level"] not in BRAND_REJECT_LEVELS or not risk["factors"]):
            err("brand_suitability", "rejected_brand_risk needs a medium, high or unacceptable level with factors")
        if risk["level"] == "none" and [f for f in flags if f != CORRECTION_FLAG]:
            err("brand_suitability", f"flagged for brand review ({', '.join(flags)}) but assessed as no risk")

        if signal == "covered_exact" and dup["status"] == "not_duplicate":
            err("duplicates_handled", "shares a source with previously selected or published content: mark it "
                                      "duplicate or permitted_reuse with the new development")
        if dup["status"] == "permitted_reuse" and signal not in ("covered_exact", "covered_similar"):
            err("duplicates_handled", "permitted_reuse needs earlier coverage in the history")
        if dup["status"] == "duplicate":
            if status in SELECTABLE:
                err("duplicates_handled", f"a duplicate cannot be {status}")
            if signal not in ("covered_exact", "covered_similar") and (dup.get("duplicate_of") not in eligible
                                                                       or dup.get("duplicate_of") == eid):
                err("duplicates_handled", "duplicate needs a history match or duplicate_of another topic of this run")
        if status == "rejected_duplicate" and dup["status"] != "duplicate":
            err("duplicates_handled", "rejected_duplicate needs duplicate_assessment.status duplicate")

        use_by = parse_instant(fresh.get("use_by"))
        if fresh.get("use_by") and use_by is None:
            err("freshness_constraints", f"use_by {fresh['use_by']!r} is not an ISO 8601 time with an offset")
        if not fresh["relevant_at_publish"] and status in SELECTABLE:
            err("stale_handled", f"not relevant at the publishing opportunity but marked {status}")
        if status == "rejected_stale" and fresh["relevant_at_publish"]:
            err("stale_handled", "rejected_stale but assessed as relevant at publishing time")
        if status == "selected":
            if fresh["time_sensitivity"] == "time_sensitive" and use_by is None:
                err("freshness_constraints", "a time-sensitive selected topic needs use_by")
            if use_by is not None and use_by <= now:
                err("freshness_constraints", f"use_by {fresh['use_by']} has already passed")

        handoff = None
        if status == "selected":
            if ev.get("handoff") is None:
                err("claims_handoff_supported", "a selected topic needs a handoff")
            else:
                handoff = build_handoff(topic, ev["handoff"], err)
        elif ev.get("handoff") is not None:
            err("claims_handoff_supported", f"only selected topics carry a handoff (status {status})")

        breakdown, justifications = topic_scorer.breakdown(ev["scores"], sel["criteria"])
        freshness_now = prepared["eligibility"][eid]["freshness_now"]
        record = {
            "event_id": eid, "normalized_title": topic["normalized_title"], "category": topic["category"],
            "content_category": ev["content_category"], "content_mix": ev["content_mix"],
            "verification_status": topic["verification_status"],
            "verification_confidence": topic["verification_confidence"], "eligibility_status": "eligible",
            "scoring_breakdown": breakdown, "score_justifications": justifications, "total_score": total,
            "max_total_score": sel["max_total_score"], "score_band": band,
            "audience_value": ev["audience_value"], "brand_relevance": ev["brand_relevance"],
            "freshness_assessment": {**fresh, "freshness_at_selection": freshness_now},
            "originality_potential": ev["originality_potential"], "content_opportunity": ev["content_opportunity"],
            "brand_risks": {**risk, "review_flags": flags},
            "duplicate_status": {"history_signal": signal, "assessment": dup["status"],
                                 "duplicate_of": dup.get("duplicate_of"), "reason": dup["reason"],
                                 "history_matches": prepared["history"][eid]["matches"]},
            "history_check_status": prepared["history_check_status"],
            "strengths": ev["strengths"], "weaknesses": ev["weaknesses"], "limitations": ev["limitations"],
            "rank": None, "selection_status": status, "selection_reason": ev["selection_reason"].strip(),
            "override_reason": (ev.get("override_reason") or "").strip() or None, "passed_over": [],
            "step03_reference": {"file": "step-03/verified_topics.json",
                                 "evidence_file": f"step-03/{topic['evidence_file']}"},
        }
        if handoff is not None:
            record["_handoff"] = handoff
            record["_freshness_constraints"] = {
                "time_sensitivity": fresh["time_sensitivity"], "use_by": fresh.get("use_by"),
                "freshness_class": freshness_now["freshness_class"],
                "original_event_date": (topic.get("original_event_date") or {}).get("value"),
                "freshness_status_at_selection": freshness_now["status"], "note": fresh["note"]}
        records.append(record)

    ranked = topic_ranker.rank(records, sel["criteria"])
    selected = [r for r in ranked if r["selection_status"] == "selected"]
    gen = sel["generation"]
    if len(selected) > gen["max_posts_per_run"]:
        checks["selection_limit"].append(f"{len(selected)} topics selected; max_posts_per_run is "
                                         f"{gen['max_posts_per_run']}")
    qualifying_reserve = [r for r in ranked if r["selection_status"] == "reserve" and r["total_score"] >= minimum]
    if not gen["allow_skip_run"] and not selected and qualifying_reserve:
        checks["selection_limit"].append("allow_skip_run is false and qualifying topics exist, but none is selected")
    if not gen["allow_fewer_posts"] and 0 < len(selected) < gen["max_posts_per_run"] and qualifying_reserve:
        checks["selection_limit"].append("allow_fewer_posts is false and qualifying reserve topics remain")
    for eid, over in topic_ranker.passed_over(ranked, minimum).items():
        record = next(r for r in ranked if r["event_id"] == eid)
        record["passed_over"] = over
        if over and not record["override_reason"]:
            checks["overrides_documented"].append(f"{eid}: selected over higher-ranked {over} without override_reason")

    for priority, r in enumerate(selected, 1):
        if "_handoff" not in r:      # already recorded as a claims_handoff_supported error
            continue
        handoff = r.pop("_handoff")
        r.update({"post_id": f"post-{priority:03d}", "selection_priority": priority, "priority_band": r["score_band"],
                  **handoff, "freshness_constraints": r.pop("_freshness_constraints"), "selected_at": selected_at})
    for r in ranked:
        r.pop("_handoff", None)
        r.pop("_freshness_constraints", None)
    return ranked, checks


def ineligible_record(topic: dict, eligibility: dict) -> dict:
    return {"event_id": topic["event_id"], "normalized_title": topic.get("normalized_title"),
            "category": topic.get("category"), "verification_status": topic.get("verification_status"),
            "verification_confidence": topic.get("verification_confidence"), "eligibility_status": "ineligible",
            "eligibility_reasons": eligibility["reasons"], "rank": None, "selection_status": "ineligible",
            "selection_reason": "; ".join(eligibility["reasons"]),
            "step03_reference": {"file": "step-03/verified_topics.json",
                                 "evidence_file": f"step-03/{topic.get('evidence_file')}"}}
