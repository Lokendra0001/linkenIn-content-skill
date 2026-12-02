"""Freshness policy and decision rules (pure functions, no network)."""

from datetime import timedelta

from scripts.research.date_normalizer import iso
from scripts.verification.claim_validator import check_decisions, dispositions
from scripts.verification.freshness_checker import assess, date_notes, evergreen_classes


def test_freshness_classes(ctx, now):
    recent = assess(iso(now - timedelta(hours=10)), "recent_news", now, ctx)
    assert recent["status"] == "current" and recent["max_age_hours"] == 72.0
    assert assess(iso(now - timedelta(hours=100)), "recent_news", now, ctx)["status"] == "stale"
    assert assess(iso(now - timedelta(hours=100)), "trending_technology", now, ctx)["status"] == "current"
    assert assess(iso(now - timedelta(days=60)), "evergreen", now, ctx)["status"] == "evergreen"
    assert assess(None, "recent_news", now, ctx)["status"] == "unknown"
    assert evergreen_classes(ctx["freshness"]) == {"educational", "evergreen"}


def test_date_only_values_count_from_end_of_day(ctx, now):
    day = (now - timedelta(hours=80)).date().isoformat()
    a = assess(day, "recent_news", now, ctx)
    assert a["age_hours_min"] < 80 and "date only" in a["reference"]


def test_future_or_invalid_event_dates_are_unknown(ctx, now):
    assert assess(iso(now + timedelta(days=5)), "recent_news", now, ctx)["status"] == "unknown"
    assert assess("not a date", "recent_news", now, ctx)["status"] == "unknown"


def test_publication_vs_event_date_notes(now):
    notes = date_notes(iso(now - timedelta(days=14)), [iso(now - timedelta(days=1))], now)
    assert notes and "predates its earliest coverage by about 13 days" in notes[0]
    assert date_notes(iso(now - timedelta(days=1)), [iso(now - timedelta(hours=20))], now) == []
    assert date_notes(None, [iso(now)], now) == []


# ------------------------------------------------------------------ decision rules on a minimal event
def setup(now):
    docs = [
        {"evidence_id": "ev-000000000001", "kind": "article", "source_key": "a.com", "fetch_status": "success",
         "text": "Acme announced Widget today. Widget costs $10.", "published_at": iso(now - timedelta(hours=5)),
         "updated_at": None, "structured": {}, "url": "https://a.com/x", "final_url": None, "canonical_url": None,
         "date_sources": {}, "publisher": "A"},
        {"evidence_id": "ev-000000000002", "kind": "article", "source_key": "b.com", "fetch_status": "success",
         "text": "Acme has launched Widget, the company confirmed to B News.", "published_at": iso(now - timedelta(hours=4)),
         "updated_at": None, "structured": {}, "url": "https://b.com/y", "final_url": None, "canonical_url": None,
         "date_sources": {}, "publisher": "B"},
    ]
    plan = {"run_id": "2026-11-30-000000-aaaaaa", "events": [{
        "event_id": "event-001", "candidate_ids": ["c-000000000001", "c-000000000002"],
        "lead_candidate_id": "c-000000000001", "freshness_class": "recent_news",
        "claims": [{"claim_id": "event-001-c1", "text": "Acme launched Widget", "claim_type": "product_launch",
                    "assertion_type": "fact", "central": True}]}]}
    cands = {cid: {"candidate_id": cid, "title": f"Acme Widget {cid}", "source_name": "S", "discovery_url": "https://x",
                   "published_at": iso(now - timedelta(hours=5)), "date_sources": {"published_at": "t"},
                   "discovery_provider": "google_news"} for cid in plan["events"][0]["candidate_ids"]}
    decisions = {"schema_version": "1.0", "run_id": plan["run_id"], "reviewer": "claude", "source_assessments": [
        {"source_key": "a.com", "tier": "credible_secondary", "rationale": "established outlet"},
        {"source_key": "b.com", "tier": "credible_secondary", "rationale": "established outlet"}],
        "events": [{
            "event_id": "event-001", "normalized_title": "Acme launches Widget", "headline_accuracy": "accurate",
            "event_summary": "Acme launched a product named Widget.", "category": "ai_automation",
            "original_event_date": {"value": docs[0]["published_at"], "date_type": "announcement",
                                    "evidence_id": "ev-000000000001", "basis": "metadata", "excerpt": None, "note": None},
            "primary_source_evidence_id": None,
            "evidence_origins": [{"origin_id": "o1", "description": "A's reporting", "evidence_ids": ["ev-000000000001"]},
                                 {"origin_id": "o2", "description": "B's own confirmation", "evidence_ids": ["ev-000000000002"]}],
            "claims": [{"claim_id": "event-001-c1", "status": "supported", "explanation": "Two independent outlets.",
                        "evidence": [{"evidence_id": "ev-000000000001", "stance": "supports", "excerpt": "Acme announced Widget today"},
                                     {"evidence_id": "ev-000000000002", "stance": "supports", "excerpt": "the company confirmed to B News"}]}],
            "corrections": [], "new_development": None, "verification_status": "verified",
            "verification_reason": "Independently confirmed by two outlets.", "limitations": []}]}
    return plan, {"event-001": {"documents": docs}}, cands, decisions


def run(decisions, plan, ev, cands, ctx, now):
    return check_decisions(decisions, plan=plan, evidence_files=ev, candidates=cands, ctx=ctx, now=now,
                           verified_at=iso(now))


def test_independent_credible_sources_give_high_confidence(ctx, now):
    plan, ev, cands, d = setup(now)
    records, _, checks = run(d, plan, ev, cands, ctx, now)
    assert not any(checks.values()), checks
    r = records[0]
    assert r["independent_source_count"] == 2 and r["independent_credible_source_count"] == 2
    assert r["verification_confidence"] == "high" and r["eligible_for_topic_selection"]
    disp = dispositions(records, cands)
    assert [x["role"] for x in disp] == ["lead", "duplicate"] and disp[1]["disposition"] == "duplicate"


def test_shared_origin_counts_once(ctx, now):
    plan, ev, cands, d = setup(now)
    d["events"][0]["evidence_origins"] = [{"origin_id": "o1", "description": "Same wire story",
                                           "evidence_ids": ["ev-000000000001", "ev-000000000002"]}]
    records, _, checks = run(d, plan, ev, cands, ctx, now)
    assert not any(checks.values())
    assert records[0]["independent_source_count"] == 1 and records[0]["verification_confidence"] == "medium"


def test_supporting_evidence_must_have_an_origin(ctx, now):
    plan, ev, cands, d = setup(now)
    d["events"][0]["evidence_origins"].pop()
    _, _, checks = run(d, plan, ev, cands, ctx, now)
    assert checks["independence_recorded"]


def test_missing_evidence_and_unassessed_sources(ctx, now):
    plan, ev, cands, d = setup(now)
    d["events"][0]["claims"][0]["evidence"] = []
    _, _, checks = run(d, plan, ev, cands, ctx, now)
    assert checks["status_consistent_with_evidence"]
    plan, ev, cands, d = setup(now)
    d["source_assessments"].pop()
    _, _, checks = run(d, plan, ev, cands, ctx, now)
    assert checks["sources_assessed"]
    plan, ev, cands, d = setup(now)
    ev["event-001"]["documents"][1]["fetch_status"] = "access_restricted"
    _, _, checks = run(d, plan, ev, cands, ctx, now)
    assert checks["evidence_traceable"]


def test_contradicted_central_claim(ctx, now):
    plan, ev, cands, d = setup(now)
    e = d["events"][0]
    e["claims"][0].update(status="contradicted", evidence=[{"evidence_id": "ev-000000000002", "stance": "contradicts",
                                                            "excerpt": "Acme has launched Widget"}])
    e["verification_status"] = "contradicted"
    _, _, checks = run(d, plan, ev, cands, ctx, now)
    assert checks["status_consistent_with_evidence"]                    # rejection without limitations
    e["limitations"] = ["B News reports the launch has not happened."]
    records, _, checks = run(d, plan, ev, cands, ctx, now)
    assert not any(checks.values()), checks
    assert records[0]["contradicted_claims"] and not records[0]["eligible_for_topic_selection"]
    e["verification_status"] = "unverified"
    _, _, checks = run(d, plan, ev, cands, ctx, now)
    assert checks["status_consistent_with_evidence"]


def test_partially_verified_and_unknown_dates(ctx, now):
    plan, ev, cands, d = setup(now)
    plan["events"][0]["claims"].append({"claim_id": "event-001-c2", "text": "Widget costs $10 everywhere",
                                        "claim_type": "pricing_change", "assertion_type": "fact", "central": True})
    d["events"][0]["claims"].append({"claim_id": "event-001-c2", "status": "unverified",
                                     "explanation": "Regional pricing not confirmed.", "evidence": []})
    _, _, checks = run(d, plan, ev, cands, ctx, now)
    assert checks["status_consistent_with_evidence"]                    # cannot be verified
    d["events"][0]["verification_status"] = "partially_verified"
    d["events"][0]["limitations"] = ["Regional pricing has no evidence."]
    records, _, checks = run(d, plan, ev, cands, ctx, now)
    assert not any(checks.values()), checks
    assert not records[0]["eligible_for_topic_selection"]

    plan, ev, cands, d = setup(now)
    d["events"][0]["original_event_date"] = {"value": None, "date_type": "unknown", "evidence_id": None,
                                             "basis": "none", "excerpt": None, "note": None}
    _, _, checks = run(d, plan, ev, cands, ctx, now)
    assert checks["status_consistent_with_evidence"]                    # unknown date cannot be current news


def test_new_development_allows_a_stale_event(ctx, now):
    plan, ev, cands, d = setup(now)
    ev["event-001"]["documents"][0]["text"] += " Acme first announced Widget on 2 November 2026."
    d["events"][0]["original_event_date"] = {"value": iso(now - timedelta(days=20)), "date_type": "announcement",
                                             "evidence_id": "ev-000000000001", "basis": "excerpt",
                                             "excerpt": "Acme first announced Widget on 2 November 2026", "note": None}
    _, _, checks = run(d, plan, ev, cands, ctx, now)
    assert checks["status_consistent_with_evidence"]                    # stale, no new development
    d["events"][0]["new_development"] = {"claim_id": "event-001-c1", "note": "general availability today"}
    _, _, checks = run(d, plan, ev, cands, ctx, now)
    assert not any(checks.values()), checks


def test_corrections_require_verified_with_corrections(ctx, now):
    plan, ev, cands, d = setup(now)
    d["events"][0]["corrections"] = [{"field": "date", "original": "today", "corrected": "yesterday",
                                      "reason": "metadata shows an earlier date", "evidence_id": "ev-000000000001"}]
    _, _, checks = run(d, plan, ev, cands, ctx, now)
    assert checks["status_consistent_with_evidence"]
    d["events"][0]["verification_status"] = "verified_with_corrections"
    _, _, checks = run(d, plan, ev, cands, ctx, now)
    assert not any(checks.values()), checks
    d["events"][0]["corrections"][0]["evidence_id"] = "ev-0000000000ff"
    _, _, checks = run(d, plan, ev, cands, ctx, now)
    assert checks["corrections_documented"]
