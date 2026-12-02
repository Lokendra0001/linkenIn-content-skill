"""Step 05 deterministic rules: claim policy and decision validation (no run directory needed
except where a prepared Step 04 fixture is the simplest valid input)."""

import copy

import pytest
from selection_scenario import ev_id
from strategy_scenario import EVIDENCE_TEXT, additional_claim, build_step04, decisions, ready_decision

from scripts.generation.strategy import claim_policy
from scripts.generation.strategy.decision_validator import check_decisions
from scripts.generation.strategy.execute_step05 import POST_FILES, creator_context, post_inputs, prepare
from scripts.research.config_loader import build_selection_context
from scripts.utils.run_paths import read_json


@pytest.fixture
def sctx():
    return build_selection_context()


@pytest.fixture
def prepared(tmp_path, now, sctx):
    runs, run_dir = build_step04(tmp_path, now, sctx, n_selected=1)
    prepare(run_dir, sctx, runs_dir=runs, now=now)
    state = read_json(run_dir / "step-05" / "data" / "execution_state.json")
    selected = {t["post_id"]: t for t in read_json(run_dir / "step-04" / "data" / "selected_topics.json")["topics"]}
    posts = {p["post_id"]: post_inputs(run_dir, p, selected) for p in state["posts"]}
    return run_dir, posts


def run_checks(prepared, sctx, *strategies, history="partial"):
    run_dir, posts = prepared
    return check_decisions(decisions(*strategies), run_id=run_dir.name, posts=posts, ctx=sctx,
                           history_status=history)


def errors_for(prepared, sctx, strategy, check):
    _, checks = run_checks(prepared, sctx, strategy)
    assert checks[check], {k: v for k, v in checks.items() if v}
    return checks[check]


# --------------------------------------------------------------------------- creator configuration
def test_creator_context_comes_from_config(sctx):
    c = creator_context(sctx)
    assert c["verified_expertise"] == sctx["creator"]["verified_expertise"]
    assert c["brand_positioning"] == sctx["creator"]["brand_positioning"]
    assert c["authenticity"]["creator_supplied_experiences"] == len(
        sctx["selection"]["creator"]["authenticity"].get("creator_supplied_experiences") or [])
    assert "research_interests" not in c          # interests are never presented as expertise


# --------------------------------------------------------------------------- claim policy
def test_handoff_claims_and_exclusions(prepared):
    _, posts = prepared
    p = posts["post-001"]
    assert [c["claim_id"] for c in p["handoff_claims"]] == ["event-001-c1", "event-001-c2"]
    assert next(c for c in p["handoff_claims"] if c["claim_id"] == "event-001-c2")["attribution"]
    reasons = {e["text"]: e["source"] for e in p["excluded"]}
    assert reasons["Acme plans an IPO next year"] == "step03"
    assert reasons["Acme's founder is under investigation"] == "step04"


def test_additional_claim_needs_verbatim_excerpt(prepared):
    _, posts = prepared
    p = posts["post-001"]
    kw = dict(event_id="event-001", existing_ids={"event-001-c1"}, excluded=p["excluded"], docs=p["documents"],
              tiers=p["tiers"])
    ok, errors = claim_policy.check_additional_claims([additional_claim()], **kw)
    assert errors == [] and ok[0]["evidence"][0]["url"] == "https://example1.com/story-1"
    _, errors = claim_policy.check_additional_claims(
        [additional_claim(evidence=[{"evidence_id": ev_id(1, 1), "excerpt": "Customers can export forever and free"}])],
        **kw)
    assert any("excerpt not found" in e for e in errors)
    _, errors = claim_policy.check_additional_claims(
        [additional_claim(evidence=[{"evidence_id": "ev-0000000000ff", "excerpt": "anything at all here ok"}])], **kw)
    assert any("no usable text" in e for e in errors)
    _, errors = claim_policy.check_additional_claims(
        [additional_claim(evidence=[{"evidence_id": "ev-123456789abc", "excerpt": "Customers can export data"}])],
        **kw)
    assert any("not in the fetched evidence" in e for e in errors)
    _, errors = claim_policy.check_additional_claims([additional_claim(claim_id="event-002-x1")], **kw)
    assert any("must start with event-001-x" in e for e in errors)
    _, errors = claim_policy.check_additional_claims(
        [additional_claim(text="Acme's founder is under investigation by regulators",
                          evidence=[{"evidence_id": ev_id(1, 1), "excerpt": EVIDENCE_TEXT[:40]}])], **kw)
    assert any("overlaps excluded claim" in e for e in errors)


# --------------------------------------------------------------------------- decisions
def test_valid_decision_passes(prepared, sctx):
    results, checks = run_checks(prepared, sctx, ready_decision())
    assert not any(checks.values()), {k: v for k, v in checks.items() if v}
    assert results["post-001"]["used_ids"] == {"event-001-c1", "event-001-c2"}


def test_unsupported_and_excluded_claims_refused(prepared, sctx):
    d = ready_decision()
    d["content_structure"]["sections"][0]["points"][0]["claim_ids"] = ["event-001-c3"]
    assert any("excluded claim event-001-c3" in e for e in errors_for(prepared, sctx, d, "claim_references"))
    d = ready_decision()
    d["visual_opportunities"][0]["claim_ids"] = ["event-001-c9"]
    assert any("unknown or unapproved" in e for e in errors_for(prepared, sctx, d, "claim_references"))
    d = ready_decision()
    d["content_structure"]["sections"][0]["points"][0]["claim_ids"] = []
    assert any("without an approved claim" in e for e in errors_for(prepared, sctx, d, "claim_references"))


def test_missing_key_message_or_audience(prepared, sctx):
    d = ready_decision()
    del d["primary_message"]
    assert errors_for(prepared, sctx, d, "ready_fields")
    d = ready_decision()
    del d["primary_audience"]
    assert errors_for(prepared, sctx, d, "ready_fields")
    d = ready_decision(primary_message="")
    assert errors_for(prepared, sctx, d, "decisions_schema")


def test_invalid_field_values(prepared, sctx):
    d = ready_decision()
    d["technical_complexity"]["level"] = "extreme"
    assert errors_for(prepared, sctx, d, "decisions_schema")
    d = ready_decision(supporting_messages=["a", "b", "c", "d", "e"])
    assert errors_for(prepared, sctx, d, "decisions_schema")


def test_audience_must_be_configured(prepared, sctx):
    d = ready_decision()
    d["primary_audience"]["segments"] = ["Crypto traders"]
    assert errors_for(prepared, sctx, d, "audience_configured")


def test_angle_rules(prepared, sctx):
    d = ready_decision(selected_angle_id="zz")
    assert errors_for(prepared, sctx, d, "angles")
    d = ready_decision()
    d["candidate_angles"][1]["approach"] = d["candidate_angles"][0]["approach"]
    assert errors_for(prepared, sctx, d, "angles")
    d = ready_decision(candidate_angles=ready_decision()["candidate_angles"][:2])
    assert errors_for(prepared, sctx, d, "decisions_schema")


def test_evidence_gap_of_selected_angle_must_be_resolved(prepared, sctx):
    d = ready_decision(selected_angle_id="a3")
    assert errors_for(prepared, sctx, d, "evidence_gaps")
    d["claim_usage"]["evidence_gaps"] = [{"gap": "No market data", "resolution": "angle_narrowed",
                                          "note": "Trend stated as interpretation only."}]
    _, checks = run_checks(prepared, sctx, d)
    assert not checks["evidence_gaps"]


def test_unused_additional_claim_refused(prepared, sctx):
    d = ready_decision()
    d["claim_usage"]["additional_claims"] = [additional_claim()]
    assert any("not used" in e for e in errors_for(prepared, sctx, d, "additional_claims"))


def test_brand_safety(prepared, sctx):
    d = ready_decision(brand_risks={"level": "high", "factors": ["allegation"], "mitigations": ["omit"]})
    assert errors_for(prepared, sctx, d, "brand_safety")
    d = ready_decision(brand_risks={"level": "medium", "factors": ["named company"], "mitigations": []})
    assert errors_for(prepared, sctx, d, "brand_safety")


def test_fabricated_experience_and_promotion_refused(prepared, sctx):
    d = ready_decision(primary_message="In my experience our clients always regret builders.")
    assert errors_for(prepared, sctx, d, "authenticity")
    d = ready_decision()
    d["cta_strategy"]["direction"] = "DM me to book a call about migrations."
    assert errors_for(prepared, sctx, d, "promotion")
    d = ready_decision()
    d["hook_strategy"]["avoid"] = ["in my experience", "DM me"]         # quoting what to avoid is fine
    _, checks = run_checks(prepared, sctx, d)
    assert not checks["authenticity"] and not checks["promotion"]


def test_cta_is_optional_but_complete(prepared, sctx):
    d = ready_decision(cta_strategy={"use_cta": False, "objective": None, "direction": None,
                                     "rationale": "The post ends on the takeaway."})
    _, checks = run_checks(prepared, sctx, d)
    assert not checks["promotion"]
    d = ready_decision(cta_strategy={"use_cta": True, "objective": None, "direction": None, "rationale": "x"})
    assert errors_for(prepared, sctx, d, "promotion")


def test_history_limitation_must_be_recorded(prepared, sctx):
    d = ready_decision(history_assessment="No overlap with earlier posts.")
    assert errors_for(prepared, sctx, d, "history")


def test_blocked_strategy_needs_reason(prepared, sctx):
    d = {"post_id": "post-001", "event_id": "event-001", "strategy_status": "blocked", "blocked_reason": None}
    assert errors_for(prepared, sctx, d, "ready_fields")


def test_post_files_constant():
    assert "content_strategy.json" in POST_FILES and len(POST_FILES) == len(set(POST_FILES))


def test_decisions_are_not_mutated(prepared, sctx):
    d = ready_decision()
    snapshot = copy.deepcopy(d)
    run_checks(prepared, sctx, d)
    assert d == snapshot
