"""Step 05 claim policy: which factual claims Steps 06-07 may state, and which they must not.

Sources, in order of authority:

| Source | Role |
|---|---|
| Step 04 handoff (`supported_claims`) | approved claims, attributions, limitations, exclusions |
| Step 03 topic record | claims that were unverified, contradicted or not handed off: always excluded |
| Claude's `additional_claims` | approved only when every cited excerpt occurs verbatim in a fetched evidence document |

The script never decides that a claim is true. It checks traceability: identities, evidence IDs,
excerpts against stored document text, attributions, and overlap with excluded claims.
"""

from __future__ import annotations

from pathlib import Path

from scripts.research.duplicate_detector import title_similarity
from scripts.utils.run_paths import read_json, step_data_dir
from scripts.verification.claim_validator import USABLE_FETCH
from scripts.verification.evidence_collector import excerpt_found

EXCLUDED_OVERLAP = 0.5          # an additional claim this similar to an excluded claim is refused
RULES = [
    "State only approved_claims as facts; keep each claim's qualification and attribution.",
    "Attribute every claim listed in required_attributions to its source in the post.",
    "Never state, imply or hint at excluded_claims, even as rumour or question.",
    "Respect factual_limitations: say what is not known instead of filling the gap.",
    "Interpretation, recommendations and predictions must read as the creator's view, not as facts.",
    "Never invent creator experiences, clients, results or opinions; use only creator-supplied ones.",
]


def step03_topic(run_dir: Path, event_id: str, source_run_id: str | None = None) -> dict | None:
    """The Step 03 record behind a selected topic (a backlog topic may come from an earlier run)."""
    base = run_dir.parent / source_run_id if source_run_id and source_run_id != run_dir.name else run_dir
    path = step_data_dir(base, "03") / "verified_topics.json"
    if not path.is_file():
        return None
    return next((t for t in read_json(path)["topics"] if t["event_id"] == event_id), None)


def evidence_documents(run_dir: Path, topic: dict | None, post_id: str, source_run_id: str | None = None) -> dict:
    """evidence_id -> document, from the Step 03 evidence file and Step 05 collected evidence."""
    docs = {}
    base = run_dir.parent / source_run_id if source_run_id and source_run_id != run_dir.name else run_dir
    if topic and topic.get("evidence_file"):
        path = step_data_dir(base, "03") / topic["evidence_file"]
        if path.is_file():
            docs.update({d["evidence_id"]: {**d, "_origin": "step03"} for d in read_json(path).get("documents", [])})
    extra = step_data_dir(run_dir, "05") / "evidence" / f"{post_id}.json"
    if extra.is_file():
        docs.update({d["evidence_id"]: {**d, "_origin": "step05"} for d in read_json(extra).get("documents", [])})
    return docs


def known_tiers(selected: dict, topic: dict | None) -> dict[str, str | None]:
    tiers = {e["evidence_id"]: e.get("tier") for e in selected.get("supporting_evidence") or []}
    for s in [(topic or {}).get("primary_source")] + list((topic or {}).get("supporting_sources") or []):
        if s and s.get("evidence_id"):
            tiers.setdefault(s["evidence_id"], s.get("tier"))
    return tiers


def handoff_claims(selected: dict) -> list[dict]:
    attributions = {a["claim_id"]: a["attribution"] for a in selected.get("required_attributions") or []}
    return [{"claim_id": c["claim_id"], "text": c["text"], "assertion_type": c["assertion_type"],
             "origin": "step04_handoff", "status": c["status"], "qualification": c.get("qualification"),
             "attribution": attributions.get(c["claim_id"]),
             "evidence": [{"evidence_id": e["evidence_id"], "url": e.get("url"), "source_key": e.get("source_key"),
                           "tier": e.get("tier"), "excerpt": e.get("excerpt")} for e in c["evidence"]],
             "independence_note": None}
            for c in selected["supported_claims"]]


def base_exclusions(selected: dict, topic: dict | None) -> list[dict]:
    """Step 04 exclusions plus every Step 03 claim that is not in the handoff."""
    out = [{"claim_id": e.get("claim_id"), "text": e["text"], "reason": e["reason"],
            "source": "step03" if e.get("source") == "step03" else "step04"}
           for e in selected.get("excluded_claims") or []]
    handed = {c["claim_id"] for c in selected["supported_claims"]} | {e["claim_id"] for e in out if e["claim_id"]}
    reasons = {"unverified_claims": "unverified in Step 03", "contradicted_claims": "contradicted in Step 03",
               "partially_supported_claims": "partially supported in Step 03 and not approved in the handoff",
               "verified_claims": "supported in Step 03 but not approved in the Step 04 handoff"}
    for key, reason in reasons.items():
        for c in (topic or {}).get(key) or []:
            if c["claim_id"] not in handed:
                out.append({"claim_id": c["claim_id"], "text": c["text"], "reason": reason, "source": "step03"})
                handed.add(c["claim_id"])
    return out


def check_additional_claims(claims: list[dict], *, event_id: str, existing_ids: set[str], excluded: list[dict],
                            docs: dict, tiers: dict) -> tuple[list[dict], list[str]]:
    """Validate Claude's additional claims; returns (policy claims, errors)."""
    out, errors, seen = [], [], set()
    for c in claims:
        cid = c["claim_id"]
        where = f"additional claim {cid}"
        if not cid.startswith(event_id + "-x"):
            errors.append(f"{where}: id must start with {event_id}-x")
        if cid in existing_ids or cid in seen:
            errors.append(f"{where}: id repeats an existing claim")
        seen.add(cid)
        for e in excluded:
            if title_similarity(c["text"], e["text"]) >= EXCLUDED_OVERLAP:
                errors.append(f"{where}: overlaps excluded claim {e['claim_id'] or e['text'][:40]!r}")
        evidence = []
        for ref in c["evidence"]:
            doc = docs.get(ref["evidence_id"])
            if not doc:
                errors.append(f"{where}: evidence {ref['evidence_id']} is not in the fetched evidence")
                continue
            if doc.get("fetch_status") not in USABLE_FETCH or not doc.get("text"):
                errors.append(f"{where}: evidence {ref['evidence_id']} has no usable text "
                              f"(fetch_status {doc.get('fetch_status')!r})")
                continue
            if not excerpt_found(ref["excerpt"], doc["text"]):
                errors.append(f"{where}: excerpt not found in {ref['evidence_id']}: {ref['excerpt'][:60]!r}")
                continue
            evidence.append({"evidence_id": ref["evidence_id"], "url": doc.get("final_url") or doc.get("url"),
                             "source_key": doc.get("source_key"), "tier": tiers.get(ref["evidence_id"]),
                             "excerpt": ref["excerpt"]})
        out.append({"claim_id": cid, "text": c["text"], "assertion_type": c["assertion_type"],
                    "origin": "step05_additional", "status": "supported_by_quoted_evidence", "qualification": None,
                    "attribution": c["attribution"], "evidence": evidence or [{"evidence_id": "missing", "url": None,
                                                                              "source_key": None, "tier": None,
                                                                              "excerpt": None}],
                    "independence_note": c["independence_note"]})
    return out, errors


def build_policy(*, head: dict, post_id: str, event_id: str, selected: dict, approved: list[dict],
                 excluded: list[dict], used_ids: set[str], evidence_gaps: list[dict]) -> dict:
    attributions = [{"claim_id": c["claim_id"], "attribution": c["attribution"], "origin": c["origin"]}
                    for c in approved if c["attribution"]]
    return {**head, "post_id": post_id, "event_id": event_id, "rules": RULES, "approved_claims": approved,
            "used_claim_ids": sorted(used_ids), "required_attributions": attributions,
            "factual_limitations": list(selected.get("factual_limitations") or []),
            "context_qualifications": list(selected.get("context_qualifications") or []),
            "excluded_claims": excluded, "evidence_gaps": evidence_gaps}
