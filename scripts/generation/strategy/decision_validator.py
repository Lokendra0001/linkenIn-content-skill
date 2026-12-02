"""Validate Claude's Step 05 strategy decisions before anything is written.

Claude decides the objective, audience, angle, message, structure, hook, CTA, tone and risks. This
module only checks what a script can check deterministically: identities, completeness, references
to configured audiences, claim traceability, exclusions, and a small set of authenticity and
promotion patterns. Every failed check refuses the whole set of decisions.
"""

from __future__ import annotations

import re

from scripts.generation.strategy import claim_policy
from scripts.research.schema import validate_document

SCHEMA = "strategy.schema.json"
CHECKS = ("decisions_schema", "posts_covered", "ready_fields", "audience_configured", "angles", "claim_references",
          "additional_claims", "evidence_gaps", "authenticity", "promotion", "brand_safety", "history")
READY_FIELDS = ("topic_analysis", "information_selection", "primary_objective", "primary_audience", "audience_focus_note", "candidate_angles",
                "selected_angle_id", "angle_selection_reason", "originality_strategy", "primary_message",
                "supporting_messages", "audience_takeaway", "practical_implications", "desired_response",
                "content_structure", "hook_strategy", "cta_strategy", "tone_direction", "technical_complexity",
                "content_depth", "visual_opportunities", "claim_usage", "brand_risks", "history_assessment")
# First-person claims of experience. Allowed only when the creator supplied experiences.
FIRST_PERSON = re.compile(r"\b(i|we) (built|shipped|launched|migrated|helped|worked with|have seen|saw|learned)\b|"
                          r"\b(my|our) (clients?|customers?|team|startup|company|projects?|experience)\b|"
                          r"\bin my experience\b", re.I)
PROMOTION = re.compile(r"\b(dm me|message me|contact (me|us)|book a (call|demo)|hire (me|us)|our services|"
                       r"link in (bio|comments)|follow (me )?for more|like and share|comment ['\"]?yes)\b", re.I)


class DecisionError(ValueError):
    def __init__(self, checks: dict[str, list[str]]):
        self.checks = {k: v for k, v in checks.items() if v}
        super().__init__("; ".join(f"{k}: {v[0]}" for k, v in self.checks.items()))


def _texts(obj, skip=("avoid",)):
    """Every string in a decision, except lists of things to avoid (they quote what not to do)."""
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, list):
        for v in obj:
            yield from _texts(v, skip)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if k not in skip:
                yield from _texts(v, skip)


def referenced_claim_ids(d: dict) -> dict[str, set[str]]:
    """Where each claim ID is used in a ready strategy."""
    refs: dict[str, set[str]] = {}

    def add(ids, where):
        for i in ids or []:
            refs.setdefault(i, set()).add(where)

    for s in d["content_structure"]["sections"]:
        for p in s["points"]:
            add(p["claim_ids"], f"section {s['section_id']}")
    add(d["hook_strategy"]["claim_ids"], "hook_strategy")
    for v in d["visual_opportunities"]:
        add(v["claim_ids"], f"visual {v['kind']}")
    selected = next((a for a in d["candidate_angles"] if a["angle_id"] == d["selected_angle_id"]), None)
    if selected:
        add(selected["required_claim_ids"], "selected angle")
    return refs


def check_decisions(decisions: dict, *, run_id: str, posts: dict[str, dict], ctx: dict,
                    history_status: str) -> tuple[dict[str, dict], dict[str, list[str]]]:
    """Returns ({post_id: {"decision", "approved", "excluded", "used_ids"}}, checks)."""
    checks = {k: [] for k in CHECKS}
    checks["decisions_schema"] = validate_document(decisions, "strategy_decisions", SCHEMA)
    if checks["decisions_schema"]:
        return {}, checks
    if decisions["run_id"] != run_id:
        checks["decisions_schema"].append("run_id does not match the prepared run")
    by_post = {}
    for d in decisions["strategies"]:
        if d["post_id"] in by_post:
            checks["posts_covered"].append(f"{d['post_id']}: more than one strategy")
        by_post[d["post_id"]] = d
    for pid, post in posts.items():
        d = by_post.get(pid)
        if not d:
            checks["posts_covered"].append(f"{pid}: no strategy (every prepared post needs one, ready or blocked)")
        elif d["event_id"] != post["event_id"]:
            checks["posts_covered"].append(f"{pid}: event_id {d['event_id']} does not match {post['event_id']}")
    for pid in sorted(set(by_post) - set(posts)):
        checks["posts_covered"].append(f"{pid}: not a prepared post (only reserved topics get a strategy)")

    audiences = {a.lower() for a in ctx["creator"]["target_audience"]}
    supplied = ctx["selection"]["creator"]["authenticity"].get("creator_supplied_experiences") or []
    results = {}
    for pid, post in posts.items():
        d = by_post.get(pid)
        if not d or d["event_id"] != post["event_id"]:
            continue
        if d["strategy_status"] == "blocked":
            if not d.get("blocked_reason"):
                checks["ready_fields"].append(f"{pid}: a blocked strategy needs blocked_reason")
            results[pid] = {"decision": d, "approved": post["handoff_claims"], "excluded": post["excluded"],
                            "used_ids": set()}
            continue
        missing = [f for f in READY_FIELDS if f not in d]
        if missing:
            checks["ready_fields"].append(f"{pid}: a ready strategy needs {', '.join(missing)}")
            continue
        if d.get("blocked_reason"):
            checks["ready_fields"].append(f"{pid}: a ready strategy must not have blocked_reason")

        for key in ("primary_audience", "secondary_audience"):
            for seg in (d.get(key) or {}).get("segments", []):
                if seg.lower() not in audiences:
                    checks["audience_configured"].append(f"{pid}: {key} segment {seg!r} is not a configured "
                                                         "target_audience")
        if d.get("secondary_audience") and set(map(str.lower, d["secondary_audience"]["segments"])) == set(
                map(str.lower, d["primary_audience"]["segments"])):
            checks["audience_configured"].append(f"{pid}: secondary audience repeats the primary audience")

        ids = [a["angle_id"] for a in d["candidate_angles"]]
        if len(ids) != len(set(ids)):
            checks["angles"].append(f"{pid}: candidate angle ids repeat")
        approaches = [a["approach"].strip().lower() for a in d["candidate_angles"]]
        if len(approaches) != len(set(approaches)):
            checks["angles"].append(f"{pid}: candidate angles must take genuinely different approaches")
        selected = next((a for a in d["candidate_angles"] if a["angle_id"] == d["selected_angle_id"]), None)
        if not selected:
            checks["angles"].append(f"{pid}: selected_angle_id {d['selected_angle_id']!r} is not a candidate")

        usage = d["claim_usage"]
        extra, extra_errors = claim_policy.check_additional_claims(
            usage["additional_claims"], event_id=post["event_id"],
            existing_ids={c["claim_id"] for c in post["handoff_claims"]} | {e["claim_id"] for e in post["excluded"]
                                                                            if e["claim_id"]},
            excluded=post["excluded"] + [{"claim_id": None, **x} for x in usage["additional_exclusions"]],
            docs=post["documents"], tiers=post["tiers"])
        checks["additional_claims"] += [f"{pid}: {e}" for e in extra_errors]
        approved = post["handoff_claims"] + extra
        approved_ids = {c["claim_id"] for c in approved}
        excluded_ids = {e["claim_id"] for e in post["excluded"] if e["claim_id"]}
        refs = referenced_claim_ids(d)
        for cid, where in sorted(refs.items()):
            if cid in excluded_ids:
                checks["claim_references"].append(f"{pid}: excluded claim {cid} used in {', '.join(sorted(where))}")
            elif cid not in approved_ids:
                checks["claim_references"].append(f"{pid}: unknown or unapproved claim {cid} used in "
                                                  f"{', '.join(sorted(where))}")
        for s in d["content_structure"]["sections"]:
            for p in s["points"]:
                if p["type"] == "verified_fact" and not p["claim_ids"]:
                    checks["claim_references"].append(f"{pid}: section {s['section_id']} states a verified_fact "
                                                      "without an approved claim")
        if not any(p["type"] == "verified_fact" for s in d["content_structure"]["sections"] for p in s["points"]):
            checks["claim_references"].append(f"{pid}: the structure states no verified fact")
        unused = {c["claim_id"] for c in extra} - set(refs)
        if unused:
            checks["additional_claims"].append(f"{pid}: additional claims not used anywhere: {sorted(unused)}")

        if selected and selected["evidence_gaps"] and not usage["evidence_gaps"]:
            checks["evidence_gaps"].append(f"{pid}: the selected angle lists evidence gaps; record how each is "
                                           "resolved in claim_usage.evidence_gaps")
        for g in usage["evidence_gaps"]:
            if g["resolution"] == "resolved_with_additional_claim" and not extra:
                checks["evidence_gaps"].append(f"{pid}: gap {g['gap'][:40]!r} says resolved, but there are no "
                                               "additional claims")

        if not supplied:
            for t in _texts(d):
                m = FIRST_PERSON.search(t)
                if m:
                    checks["authenticity"].append(f"{pid}: first-person experience {m.group(0)!r} but the creator "
                                                  "supplied none")
                    break
        cta = d["cta_strategy"]
        if cta["use_cta"] and not (cta["objective"] and cta["direction"]):
            checks["promotion"].append(f"{pid}: a CTA needs an objective and a direction")
        for t in _texts({k: d[k] for k in ("hook_strategy", "cta_strategy", "primary_message", "supporting_messages",
                                          "content_structure")}):
            m = PROMOTION.search(t)
            if m:
                checks["promotion"].append(f"{pid}: promotional or engagement-bait direction {m.group(0)!r}")
                break
        if d["brand_risks"]["level"] == "high":
            checks["brand_safety"].append(f"{pid}: brand risk is high; choose a safer angle or block the strategy")
        if d["brand_risks"]["factors"] and not d["brand_risks"]["mitigations"]:
            checks["brand_safety"].append(f"{pid}: brand risk factors need mitigations")
        if history_status != "complete" and "partial" not in d["history_assessment"].lower() \
                and "unavailable" not in d["history_assessment"].lower():
            checks["history"].append(f"{pid}: history is {history_status}; history_assessment must say so")
        results[pid] = {"decision": d, "approved": approved, "excluded": post["excluded"] + [
            {"claim_id": None, "text": x["text"], "reason": x["reason"], "source": "step05"}
            for x in usage["additional_exclusions"]], "used_ids": set(refs)}
    return results, checks
