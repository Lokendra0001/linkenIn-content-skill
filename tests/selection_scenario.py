"""Deterministic Step 04 fixtures: schema-valid Step 03 topics, a run directory and Claude-style
evaluations. Nothing here reads runs/ or the network; criteria come from the real config."""

from __future__ import annotations

import copy
from datetime import timedelta
from pathlib import Path

from scripts.research.date_normalizer import iso
from scripts.utils.run_paths import write_json

RUN_ID = "2026-11-30-120000-abc123"
# Titles share no vocabulary, so default topics are never similar to each other.
TITLES = {1: "Acme launches orbital database for edge apps", 2: "Bramble open-sources Rust compiler plugin",
          3: "Cobalt raises seed round for payroll automation", 4: "Delta ships Flutter state library",
          5: "Ember measures quantum sensor drift", 6: "Fjord adds passkeys to mobile wallet SDK",
          7: "Garnet hires chief scientist from Kepler", 8: "Harbor publishes Kubernetes cost guide"}


def ev_id(n: int, k: int) -> str:
    return f"ev-{n:06d}{k:06d}"


def claim(n: int, k: int, *, text=None, status="supported", central=True, assertion_type="fact",
          claim_type="product_launch", url=None) -> dict:
    eid = f"event-{n:03d}"
    evidence = [] if status in ("unverified",) else [{
        "evidence_id": ev_id(n, k), "stance": "supports", "excerpt": f"excerpt {n}-{k}",
        "url": url or f"https://example{n}.com/story-{n}", "source_key": f"example{n}.com", "tier": "primary"}]
    return {"claim_id": f"{eid}-c{k}", "event_id": eid, "text": text or f"Topic {n} fact number {k}",
            "claim_type": claim_type, "assertion_type": assertion_type, "central": central,
            "from_candidate_id": f"c-{n:012d}", "status": status, "explanation": "test", "contradiction_note": None,
            "evidence": evidence}


def topic(n: int, now, *, title=None, status="verified", confidence="high", eligible=True,
          freshness_class="recent_news", age_hours=10, claims=None, headline_accuracy="accurate",
          original_title=None, corrections=None, limitations=None, category="ai_automation", url=None) -> dict:
    eid = f"event-{n:03d}"
    url = url or f"https://example{n}.com/story-{n}"
    claims = claims if claims is not None else [claim(n, 1, url=url)]
    by_status = {s: [c for c in claims if c["status"] == s]
                 for s in ("supported", "partially_supported", "unverified", "contradicted")}
    evergreen = freshness_class in ("evergreen", "educational")
    event_date = iso(now - timedelta(hours=age_hours))
    source = {"evidence_id": ev_id(n, 1), "url": url, "source_key": f"example{n}.com", "source_name": f"Example {n}",
              "tier": "primary", "origin_id": "o1", "kind": "article"}
    return {
        "event_id": eid, "candidate_ids": [f"c-{n:012d}"], "lead_candidate_id": f"c-{n:012d}",
        "original_titles": [{"candidate_id": f"c-{n:012d}", "title": original_title or f"Original headline {n}",
                             "source_name": f"Example {n}"}],
        "normalized_title": title or TITLES.get(n, f"Isolated fixture topic {n}"),
        "headline_accuracy": headline_accuracy, "category": category,
        "event_summary": f"Summary of topic {n}.",
        "original_event_date": {"value": event_date, "date_type": "announcement", "evidence_id": ev_id(n, 1),
                                "basis": "metadata", "excerpt": None, "note": None},
        "publication_dates": [], "date_notes": [],
        "freshness_status": {"status": "evergreen" if evergreen else "current", "freshness_class": freshness_class,
                             "age_hours_min": float(age_hours), "max_age_hours": None if evergreen else 72.0,
                             "reference": "original_event_date"},
        "primary_source": source, "supporting_sources": [source],
        "independent_source_count": 1, "independent_credible_source_count": 1,
        "evidence_origins": [{"origin_id": "o1", "description": "test", "evidence_ids": [ev_id(n, 1)]}],
        "source_credibility": {"best_supporting_tier": "primary", "supporting_by_tier": {"primary": 1}},
        "verified_claims": by_status["supported"], "partially_supported_claims": by_status["partially_supported"],
        "unverified_claims": by_status["unverified"], "contradicted_claims": by_status["contradicted"],
        "corrections": corrections or [], "new_development": None,
        "verification_status": status, "verification_confidence": confidence,
        "confidence_basis": "test", "verification_reason": "test", "limitations": limitations or [],
        "verified_at": iso(now), "eligible_for_topic_selection": eligible, "evidence_file": f"evidence/{eid}.json",
    }


def build_run(runs_dir: Path, topics: list[dict], *, run_id: str = RUN_ID, evidence: bool = True,
              step03_outcome: str = "success_with_warnings") -> Path:
    run_dir = runs_dir / run_id
    write_json(run_dir / "run_manifest.json", {"run_id": run_id, "created_at": "2026-11-30T12:00:00Z",
                                               "created_by": "test"})
    write_json(run_dir / "run_status.json", {"run_id": run_id, "steps": {}})
    write_json(run_dir / "step-02" / "data" / "research_results.json", {"stage": "reviewed", "candidates": []})
    head = {"schema_version": "1.0", "run_id": run_id, "generated_at": "2026-11-30T12:00:00Z"}
    write_json(run_dir / "step-03" / "data" / "verified_topics.json", {**head, "topics": topics})
    write_json(run_dir / "step-03" / "data" / "rejected_topics.json", {**head, "topics": []})
    write_json(run_dir / "step-03" / "data" / "validation_report.json", {"passed": True, "outcome": step03_outcome})
    if evidence:
        for t in topics:
            ids = sorted({e["evidence_id"] for key in ("verified_claims", "partially_supported_claims")
                          for c in t[key] for e in c["evidence"]} | {ev_id(int(t["event_id"][-3:]), 1)})
            write_json(run_dir / "step-03" / "data" / t["evidence_file"],
                       {"event_id": t["event_id"], "documents": [{"evidence_id": i} for i in ids]})
    return run_dir


def scores_for(ctx: dict, total: int, overrides: dict | None = None) -> dict:
    """Scores for every configured criterion that add up to `total` (deficit taken in config order)."""
    criteria = ctx["selection"]["criteria"]
    values = {c["id"]: c["max_score"] for c in criteria}
    values.update(overrides or {})
    deficit = sum(values.values()) - total
    for c in criteria:
        if deficit <= 0 or (overrides and c["id"] in overrides):
            continue
        cut = min(deficit, values[c["id"]])
        values[c["id"]] -= cut
        deficit -= cut
    assert sum(values.values()) == total, "cannot reach the requested total"
    return {cid: {"score": v, "justification": f"Test justification for {cid} scoring."} for cid, v in values.items()}


def handoff_for(t: dict, **extra) -> dict:
    h = {"approved_claims": [{"claim_id": c["claim_id"], "qualification": None} for c in t["verified_claims"]],
         "excluded_claims": [], "required_attributions": [
             {"claim_id": c["claim_id"], "attribution": "Attributed to the named source."}
             for c in t["verified_claims"] if c["assertion_type"] not in ("fact", "research_finding")],
         "factual_limitations": [], "context_qualifications": []}
    h.update(extra)
    return h


def evaluation(ctx: dict, t: dict, *, total: int, status: str, now, scores: dict | None = None, **extra) -> dict:
    ev = {
        "event_id": t["event_id"], "content_category": ctx["creator"]["content_categories"][0]["id"],
        "content_mix": ctx["selection"]["content_mix"][0]["id"],
        "scores": scores or scores_for(ctx, total),
        "audience_value": "Founders learn what changed.", "brand_relevance": "Fits the configured niche.",
        "freshness_assessment": {"relevant_at_publish": True, "time_sensitivity": "time_sensitive",
                                 "use_by": iso(now + timedelta(days=2)), "note": "Relevant for two days."},
        "originality_potential": "Room for practical interpretation.",
        "content_opportunity": "Explain the business implications.",
        "brand_risks": {"level": "low", "factors": [], "notes": "Factual product news."},
        "duplicate_assessment": {"status": "not_duplicate", "duplicate_of": None, "reason": "No earlier coverage."},
        "strengths": ["clear"], "weaknesses": [], "limitations": [],
        "selection_status": status, "selection_reason": f"Test reason for {status}.", "override_reason": None,
        "handoff": handoff_for(t) if status == "selected" else None,
    }
    for k, v in extra.items():
        if isinstance(v, dict) and isinstance(ev.get(k), dict):
            ev[k] = {**ev[k], **v}
        else:
            ev[k] = v
    return ev


def evaluations(evals: list[dict], run_id: str = RUN_ID) -> dict:
    return {"schema_version": "1.0", "run_id": run_id, "evaluated_by": "test",
            "selection_reasoning": "Test selection reasoning.", "evaluations": copy.deepcopy(evals)}
