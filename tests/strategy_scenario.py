"""Deterministic Step 05 fixtures: a Step 04 run produced by the real Step 04 code from
selection_scenario topics, evidence documents with text, and Claude-style strategy decisions.
Nothing here reads runs/ or the network."""

from __future__ import annotations

import copy

from selection_scenario import RUN_ID, build_run, claim, ev_id, evaluation, evaluations, handoff_for, topic

from scripts.selection.execute_step04 import finalize as finalize04, prepare as prepare04
from scripts.utils.run_paths import read_json, write_json

EVIDENCE_TEXT = ("Acme launched its orbital database for edge apps on Monday. excerpt 1-1. excerpt 1-2. "
                 "Customers can export their data until March 3, after which the beta closes. "
                 "Acme said pricing will be announced later.")


def build_step04(tmp_path, now, sctx, *, n_selected: int = 2, selected: bool = True):
    """A run with a finalized Step 04. Topic 1 has a reported statement (attribution) and an
    unverified claim; its handoff excludes one claim and carries a limitation."""
    runs = tmp_path / "runs"
    t1 = topic(1, now, claims=[claim(1, 1), claim(1, 2, assertion_type="reported_statement", claim_type="statement",
                                                  text="Acme says the database is ten times faster"),
                               claim(1, 3, status="unverified", central=False, text="Acme plans an IPO next year")])
    topics = [t1] + [topic(n, now) for n in range(2, 2 + max(n_selected, 1))]
    run_dir = build_run(runs, topics)
    write_json(run_dir / "step-03" / "data" / "evidence" / "event-001.json", {"event_id": "event-001", "documents": [
        {"evidence_id": ev_id(1, 1), "url": "https://example1.com/story-1", "source_key": "example1.com",
         "fetch_status": "success", "text": EVIDENCE_TEXT, "publisher": "Example 1"},
        {"evidence_id": ev_id(1, 2), "url": "https://example1.com/story-1b", "source_key": "example1.com",
         "fetch_status": "success", "text": EVIDENCE_TEXT},
        {"evidence_id": "ev-0000000000ff", "url": "https://blocked.example/x", "source_key": "blocked.example",
         "fetch_status": "access_restricted", "text": ""}]})
    prepare04(run_dir, sctx, runs_dir=runs, now=now)
    evals = []
    for i, t in enumerate(topics, start=1):
        status = "selected" if selected and i <= n_selected else "reserve"
        extra = {}
        if status == "selected" and i == 1:
            extra["handoff"] = handoff_for(t, excluded_claims=[
                {"claim_id": None, "text": "Acme's founder is under investigation", "reason": "unverified allegation"}],
                factual_limitations=["Pricing is not known."])
        evals.append(evaluation(sctx, t, total=95 - i if status == "selected" else 60, status=status, now=now,
                                **extra))
    finalize04(run_dir, evaluations(evals), sctx, now=now)
    return runs, run_dir


def ready_decision(post_id="post-001", event_id="event-001", **overrides) -> dict:
    c1, c2 = f"{event_id}-c1", f"{event_id}-c2"
    d = {
        "post_id": post_id, "event_id": event_id, "strategy_status": "ready", "blocked_reason": None,
        "topic_analysis": {"what_happened": "Acme launched a database.", "why_it_matters": "Edge apps need it.",
                           "underlying_significance": "Data locality moves to the edge.",
                           "value_for_audience": "Founders can judge fit.", "what_is_not_known": ["Pricing"],
                           "what_changed": "Edge apps no longer need a central database round trip.",
                           "who_is_affected": "Founders building latency-sensitive apps.",
                           "how_it_works": "Data is replicated to edge locations close to users.",
                           "benefits_and_limitations": "Lower latency; pricing and consistency trade-offs unknown.",
                           "why_read_this": "It changes how founders choose storage."},
        "information_selection": {"prioritized": ["The launch and what it changes"],
                                  "removed": [{"information": "Company history", "reason": "Does not help the reader"}],
                                  "qualifications_kept": ["Pricing is not public"]},
        "primary_objective": {"objective": "Explain business implications", "rationale": "Founders decide."},
        "secondary_objective": None,
        "primary_audience": {"segments": ["Startup founders"], "problem": "Choosing edge storage",
                             "knowledge_level": "intermediate", "why_it_matters": "Cost and latency",
                             "useful_outcome": "A checklist for evaluating it"},
        "secondary_audience": {"segments": ["Software developers"], "problem": "Integration effort",
                               "knowledge_level": "advanced", "why_it_matters": "They build it",
                               "useful_outcome": "Know the migration window"},
        "audience_focus_note": "Not aimed at consumers.",
        "candidate_angles": [
            {"angle_id": "a1", "name": "News", "approach": "news announcement", "description": "What launched.",
             "required_claim_ids": [c1], "evidence_gaps": [], "assessment": _assessment(), "risks": []},
            {"angle_id": "a2", "name": "Decision guide", "approach": "practical implementation",
             "description": "How to evaluate.", "required_claim_ids": [c1], "evidence_gaps": [],
             "assessment": _assessment(), "risks": []},
            {"angle_id": "a3", "name": "Trend", "approach": "industry trend interpretation",
             "description": "Edge data trend.", "required_claim_ids": [], "evidence_gaps": ["No market data"],
             "assessment": _assessment(), "risks": ["speculative"]}],
        "selected_angle_id": "a2", "angle_selection_reason": "Most useful and fully evidenced.",
        "originality_strategy": {"value_added": ["An evaluation checklist"], "beyond_the_source": "Adds criteria.",
                                 "authenticity_note": "No creator experience is claimed."},
        "primary_message": "Evaluate edge databases on exit paths, not launch hype.",
        "supporting_messages": ["The launch is real", "Pricing is unknown"],
        "audience_takeaway": "Check portability before adopting.",
        "practical_implications": ["Plan exports early"], "desired_response": "Readers review their own stack.",
        "content_structure": {"structure": "event -> implications -> checklist", "rationale": "Simple flow.",
                              "sections": [
                                  {"section_id": "event", "purpose": "Establish facts", "information": "The launch",
                                   "points": [{"text": "State the launch", "type": "verified_fact",
                                               "claim_ids": [c1]},
                                              {"text": "Attribute the speed claim to Acme", "type": "verified_fact",
                                               "claim_ids": [c2]}],
                                   "audience_value": "Context"},
                                  {"section_id": "checklist", "purpose": "Make it useful", "information": "Criteria",
                                   "points": [{"text": "Check exit paths", "type": "professional_recommendation",
                                               "claim_ids": []}],
                                   "audience_value": "A usable checklist"}]},
        "hook_strategy": {"approach": "practical problem", "direction": "Open with the evaluation question.",
                          "claim_ids": [c1], "avoid": ["fake urgency", "in my experience"]},
        "cta_strategy": {"use_cta": True, "objective": "Encourage technical discussion",
                         "direction": "Ask which criterion readers weigh most.", "rationale": "Invites practice."},
        "tone_direction": {"tones": ["practical"], "rationale": "Founder audience.", "avoid": ["hype"]},
        "technical_complexity": {"level": "moderate", "rationale": "Some database concepts."},
        "content_depth": {"key_concepts": 2, "logical_stages": 3, "explanation_depth": "moderate",
                          "examples_helpful": True, "can_be_concise": True, "visual_explanation_helpful": True,
                          "notes_for_format_selection": "A checklist could be visual."},
        "visual_opportunities": [{"kind": "decision framework", "information": "Evaluation criteria",
                                  "why_visual": "Scannable", "claim_ids": []}],
        "claim_usage": {"additional_claims": [], "additional_exclusions": [], "evidence_gaps": []},
        "brand_risks": {"level": "low", "factors": [], "mitigations": []},
        "history_assessment": "History is partial: no earlier strategies or published posts were available.",
    }
    for k, v in overrides.items():
        d[k] = v
    return d


def _assessment() -> dict:
    keys = ("creator_relevance", "audience_value", "originality", "evidence_availability", "practical_usefulness",
            "professional_suitability", "timeliness", "engagement_potential")
    return {k: {"rating": 4, "note": "test"} for k in keys}


def decisions(*strategies, run_id: str = RUN_ID) -> dict:
    return {"schema_version": "1.0", "run_id": run_id, "decided_by": "test",
            "strategies": [copy.deepcopy(s) for s in strategies]}


def additional_claim(**kw) -> dict:
    c = {"claim_id": "event-001-x1", "text": "Customers can export their data until March 3",
         "assertion_type": "reported_statement",
         "evidence": [{"evidence_id": ev_id(1, 1), "excerpt": "Customers can export their data until March 3"}],
         "attribution": "As reported by Example 1", "independence_note": "single source",
         "needed_for": "the export deadline"}
    c.update(kw)
    return c


def selected_topics(run_dir):
    return read_json(run_dir / "step-04" / "data" / "selected_topics.json")
