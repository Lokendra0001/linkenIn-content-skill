"""Step 04 input eligibility: which Step 03 topics may be evaluated for automatic selection.

These are mandatory, deterministic gates on the verification result. They never judge a
topic's value; that is Claude's evaluation. A topic that fails any gate is `ineligible`.
"""

from __future__ import annotations

from datetime import datetime

from scripts.verification.claim_validator import VERIFIED
from scripts.verification.freshness_checker import assess

# partially_verified topics need an explicit review policy; none is configured, so only the
# verified statuses are eligible.
ELIGIBLE_STATUSES = VERIFIED
USABLE_FRESHNESS = ("current", "evergreen")
CLAIM_LISTS = ("verified_claims", "partially_supported_claims", "unverified_claims", "contradicted_claims")
# Deterministic hints that a topic needs explicit brand-safety review. They flag, never decide.
SENSITIVE_ASSERTIONS = {"allegation": "contains an allegation", "prediction": "contains a prediction",
                        "opinion": "contains an opinion"}
SENSITIVE_CLAIM_TYPES = {"legal_investigation": "legal or investigative matter",
                         "policy_regulation": "policy, regulation or political matter",
                         "financial_market": "financial-market claim", "valuation": "valuation claim"}


def all_claims(topic: dict) -> list[dict]:
    return [c for key in CLAIM_LISTS for c in topic.get(key) or []]


def review_flags(topic: dict) -> list[str]:
    flags = set()
    for c in all_claims(topic):
        if c["assertion_type"] in SENSITIVE_ASSERTIONS:
            flags.add(SENSITIVE_ASSERTIONS[c["assertion_type"]])
        if c["claim_type"] in SENSITIVE_CLAIM_TYPES:
            flags.add(SENSITIVE_CLAIM_TYPES[c["claim_type"]])
    if topic.get("corrections"):
        flags.add("Step 03 corrected the original reporting")
    return sorted(flags)


def check_topic(topic: dict, evidence_ids: set[str] | None, now: datetime, ctx: dict) -> dict:
    """{event_id, eligibility_status, reasons, freshness_now}. `evidence_ids` is None when the
    topic's evidence file is missing."""
    reasons = []
    status = topic.get("verification_status")
    if status not in ELIGIBLE_STATUSES:
        reasons.append(f"verification_status is {status!r}; only {', '.join(ELIGIBLE_STATUSES)} are eligible")
    if topic.get("eligible_for_topic_selection") is not True:
        reasons.append("Step 03 did not mark the topic eligible for topic selection")
    if not (topic.get("normalized_title") or "").strip() or not (topic.get("event_summary") or "").strip():
        reasons.append("insufficient information: missing title or event summary")

    claims = all_claims(topic)
    if not any(c["central"] and c["status"] == "supported" for c in topic.get("verified_claims") or []):
        reasons.append("no supported central claim")
    for c in claims:
        if c["central"] and c["status"] in ("unverified", "contradicted", "pending"):
            reasons.append(f"central claim {c['claim_id']} is {c['status']}")

    if evidence_ids is None:
        reasons.append(f"evidence file {topic.get('evidence_file')!r} is missing")
    else:
        for c in (topic.get("verified_claims") or []) + (topic.get("partially_supported_claims") or []):
            if not c.get("evidence"):
                reasons.append(f"{c['claim_id']} has no supporting evidence")
                continue
            untraced = [e["evidence_id"] for e in c["evidence"] if e["evidence_id"] not in evidence_ids
                        or not e.get("url")]
            if untraced:
                reasons.append(f"{c['claim_id']} cites evidence not in the evidence file: {untraced}")

    fs = topic.get("freshness_status") or {}
    fresh = assess((topic.get("original_event_date") or {}).get("value"), fs.get("freshness_class", ""), now, ctx)
    if fresh["status"] not in USABLE_FRESHNESS:
        reasons.append(f"freshness is {fresh['status']!r} now (class {fresh['freshness_class']!r}, "
                       f"age {fresh['age_hours_min']}h, limit {fresh['max_age_hours']}h)")
    return {"event_id": topic["event_id"], "eligibility_status": "ineligible" if reasons else "eligible",
            "reasons": reasons, "freshness_now": fresh}
