"""Step 03 end to end over mocked publishers and APIs: prepare -> collect -> finalize.

The live test (real network, existing run) runs only with STEP03_LIVE_RUN=<run-id>; it only
executes `prepare` into a temporary copy of that run.
"""

import asyncio
import copy
import os
import shutil

import httpx
import pytest
from conftest import SKILL_ROOT, fake_resolver, no_sleep
from verification_scenario import build_run, decisions_for, plan_for, router

from scripts.utils.run_paths import read_json
from scripts.verification.claim_validator import DecisionError, PlanError
from scripts.verification.execute_step03 import BlockedError, collect, finalize, prepare
from scripts.verification.evidence_collector import make_document


def run_prepare(run_dir, ctx, rt, **kw):
    return asyncio.run(prepare(run_dir, ctx, transport=httpx.MockTransport(rt), resolver=fake_resolver,
                               sleep=no_sleep, **kw))


def run_collect(run_dir, plan, ctx, rt, **kw):
    return asyncio.run(collect(run_dir, plan, ctx, transport=httpx.MockTransport(rt), resolver=fake_resolver,
                               sleep=no_sleep, **kw))


@pytest.fixture
def scenario(tmp_path, now, ctx, monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    run_id, run_dir, cands = build_run(tmp_path, now, ctx)
    return run_id, run_dir, cands


def evidence_files(run_dir):
    return {p.stem: read_json(p) for p in sorted((run_dir / "step-03" / "data" / "evidence").glob("event-*.json"))}


def full_run(run_dir, run_id, cands, ctx, now):
    rt = router(now)
    run_prepare(run_dir, ctx, rt)
    state = read_json(run_dir / "step-03" / "data" / "execution_state.json")
    run_collect(run_dir, plan_for(run_id, state["step02_results_sha256"], cands), ctx, rt)
    return rt


def test_reviewed_cached_article_is_reused_in_prepare(scenario, ctx, now):
    _, run_dir, cands = scenario
    candidate = cands["official"]
    url = candidate["original_url"]
    document = make_document(kind="article", key=url, request={"kind": "url", "url": url}, url=url,
                             fetch_status="success", text="A simulated cached source.", text_chars=1000,
                             candidate_ids=[candidate["candidate_id"]], notes="Reviewed fixture from previous run")
    rt = router(now)
    result = run_prepare(run_dir, ctx, rt, reused_documents={candidate["candidate_id"]: [document]})
    assert result["status"] == "prepared"
    assert rt.count(url) == 0
    stored = read_json(run_dir / "step-03" / "data" / "evidence_store.json")["documents"]
    assert stored[document["evidence_id"]]["text"] == "A simulated cached source."


def test_end_to_end(scenario, ctx, now):
    run_id, run_dir, cands = scenario
    before = {p: p.read_bytes() for p in (run_dir / "step-02" / "data").rglob("*") if p.is_file()}
    rt = router(now)
    summary = run_prepare(run_dir, ctx, rt)
    step = run_dir / "step-03" / "data"
    assert summary["status"] == "prepared"
    assert summary["url_resolution"] == {"original_available": 4, "resolved": 2, "resolved_unconfirmed_domain": 0,
                                         "unresolved": 1}
    resolved = {r["candidate_id"]: r for r in read_json(step / "resolved_urls.json")["candidates"]}
    feed = resolved[cands["gn_feed"]["candidate_id"]]
    assert feed["resolution_method"] == "publisher_feed"
    assert feed["resolved_url"] == "https://news.example.com/2026/agent-studio"
    assert feed["canonical_url"] == "https://news.example.com/2026/agent-studio"
    assert feed["discovery_url"].startswith("https://news.google.com/")          # discovery URL preserved
    assert resolved[cands["gn_search"]["candidate_id"]]["resolution_method"] == "publisher_site_search"
    unresolved = resolved[cands["unresolved"]["candidate_id"]]
    assert unresolved["resolution_status"] == "unresolved" and unresolved["attempts"]
    assert rt.count("https://news.google.com/rss/articles") == 0                   # robots-disallowed: never fetched
    context = read_json(step / "verification_context.json")
    assert len(context["candidates"]) == 7

    state = read_json(step / "execution_state.json")
    plan = plan_for(run_id, state["step02_results_sha256"], cands)
    out = run_collect(run_dir, plan, ctx, rt)
    assert out["status"] == "collected" and out["url_resolution"]["resolved_unconfirmed_domain"] == 1
    ev = evidence_files(run_dir)
    assert set(ev) == {f"event-00{i}" for i in range(1, 6)}
    pricing = next(d for d in ev["event-001"]["documents"] if "pricing" in d["url"])
    assert pricing["final_url"] == "https://example.com/pricing/agent-studio"      # redirect followed
    rel = next(d for d in ev["event-002"]["documents"] if d["kind"] == "github_release")
    assert rel["structured"]["version_class"] == "release_candidate"
    internal = next(d for d in ev["event-004"]["documents"] if "internal" in d["url"])
    assert internal["fetch_status"] == "failed" and "unsafe_url" in internal["notes"]  # private redirect refused
    paper = next(d for d in ev["event-003"]["documents"] if d["kind"] == "arxiv_paper")
    assert "preprint" in paper["structured"]["peer_review"]

    report = finalize(run_dir, decisions_for(run_id, ev, now), ctx)
    validation = read_json(step / "validation_report.json")
    assert validation["passed"], [c for c in validation["checks"] if not c["passed"]]
    assert report["outcome"] in ("success", "success_with_warnings")
    assert report["events_by_status"] == {"verified": 2, "verified_with_corrections": 1, "partially_verified": 0,
                                          "unverified": 1, "contradicted": 0, "outdated": 1}
    assert report["counts"]["duplicate_candidates_grouped"] == 2
    assert report["counts"]["eligible_topics"] == 3
    assert report["external_verification_api_charges"]["estimated_usd"] == 0.0
    topics = read_json(step / "verified_topics.json")["topics"]
    assert {t["event_id"] for t in topics} == {"event-001", "event-002", "event-003"}
    e1 = next(t for t in topics if t["event_id"] == "event-001")
    assert e1["verification_confidence"] == "high" and e1["independent_source_count"] == 1
    assert e1["primary_source"]["source_key"] == "example.com"
    rejected = read_json(step / "rejected_topics.json")["topics"]
    old = next(t for t in rejected if t["event_id"] == "event-005")
    assert old["freshness_status"]["status"] == "stale"
    assert any("predates its earliest coverage" in n for n in old["date_notes"])
    results = read_json(step / "verification_results.json")
    disp = {d["candidate_id"]: d for d in results["candidates"]}
    assert len(disp) == 7 and disp[cands["gn_feed"]["candidate_id"]]["disposition"] == "duplicate"
    for name in ("verification_plan.json", "resolved_urls.json", "extracted_claims.json", "source_assessments.json",
                 "event_clusters.json", "verification_results.json", "verified_topics.json", "rejected_topics.json",
                 "verification_report.json", "validation_report.json", "execution.log"):
        assert (step / name).is_file(), name
    assert {p: p.read_bytes() for p in (run_dir / "step-02" / "data").rglob("*") if p.is_file()} == before
    assert read_json(run_dir / "run_status.json")["steps"]["03"]["status"] == report["outcome"]


def test_invalid_decisions_are_rejected_without_writing(scenario, ctx, now):
    run_id, run_dir, cands = scenario
    full_run(run_dir, run_id, cands, ctx, now)
    good = decisions_for(run_id, evidence_files(run_dir), now)

    bad = copy.deepcopy(good)                                    # fabricated quote
    bad["events"][1]["claims"][0]["evidence"][0]["excerpt"] = "Tag: v2.0.0 stable release"
    with pytest.raises(DecisionError) as e:
        finalize(run_dir, bad, ctx)
    assert "excerpts_match_evidence" in e.value.checks
    assert not (run_dir / "step-03" / "data" / "verification_results.json").exists()

    bad = copy.deepcopy(good)                                    # RC presented as a stable release
    bad["events"][1]["normalized_title"] = "acme/tool 2.0 is out"
    bad["events"][1]["event_summary"] = "acme/tool shipped version 2.0 for production use."
    with pytest.raises(DecisionError) as e:
        finalize(run_dir, bad, ctx)
    assert "release_status_accurate" in e.value.checks

    bad = copy.deepcopy(good)                                    # old news passed off as current
    bad["events"][4]["verification_status"] = "verified"
    with pytest.raises(DecisionError) as e:
        finalize(run_dir, bad, ctx)
    assert "status_consistent_with_evidence" in e.value.checks

    bad = copy.deepcopy(good)                                    # low-confidence source cannot verify
    bad["events"][3]["claims"][0]["status"] = "supported"
    bad["events"][3]["claims"][0]["evidence"][0]["stance"] = "supports"
    bad["events"][3]["verification_status"] = "verified"
    with pytest.raises(DecisionError) as e:
        finalize(run_dir, bad, ctx)
    assert "status_consistent_with_evidence" in e.value.checks

    bad = copy.deepcopy(good)                                    # event date without a basis
    bad["events"][0]["original_event_date"]["value"] = "2026-10-01T00:00:00Z"
    with pytest.raises(DecisionError) as e:
        finalize(run_dir, bad, ctx)
    assert "dates_not_fabricated" in e.value.checks

    bad = copy.deepcopy(good)                                    # contradiction silently ignored
    bad["events"][0]["claims"][0]["evidence"].append({**bad["events"][0]["claims"][0]["evidence"][1],
                                                       "stance": "contradicts"})
    with pytest.raises(DecisionError) as e:
        finalize(run_dir, bad, ctx)
    assert "contradictions_recorded" in e.value.checks

    bad = copy.deepcopy(good)                                    # preprint finding stated as fact
    bad["events"][2]["claims"][0]["assertion_type"] = "fact"
    bad["events"][2]["claims"][0].update(text="Grounding reduces tool-call errors by 31%", claim_type="research_finding",
                                         central=True)
    with pytest.raises(DecisionError) as e:
        finalize(run_dir, bad, ctx)
    assert "research_findings_not_presented_as_fact" in e.value.checks

    bad = copy.deepcopy(good)                                    # a candidate's event left undecided
    bad["events"].pop()
    with pytest.raises(DecisionError) as e:
        finalize(run_dir, bad, ctx)
    assert "events_decided" in e.value.checks


def test_plan_validation(scenario, ctx, now):
    run_id, run_dir, cands = scenario
    rt = router(now)
    run_prepare(run_dir, ctx, rt)
    sha = read_json(run_dir / "step-03" / "data" / "execution_state.json")["step02_results_sha256"]
    plan = plan_for(run_id, sha, cands)
    missing = copy.deepcopy(plan)
    missing["events"][0]["candidate_ids"].pop()
    with pytest.raises(PlanError, match="not assigned"):
        run_collect(run_dir, missing, ctx, rt)
    raised = copy.deepcopy(plan)
    raised["limits"] = {"max_evidence_requests_total": 10_000}
    with pytest.raises(PlanError, match="may only lower"):
        run_collect(run_dir, raised, ctx, rt)
    stale = copy.deepcopy(plan)
    stale["step02_results_sha256"] = "sha256:" + "0" * 64
    with pytest.raises(PlanError, match="does not match"):
        run_collect(run_dir, stale, ctx, rt)
    paid = copy.deepcopy(ctx)
    paid["providers"]["google_news"]["enabled"] = False
    with pytest.raises(PlanError, match="google_news"):
        run_collect(run_dir, plan, paid, rt)


def test_provider_failures_are_isolated(scenario, ctx, now):
    run_id, run_dir, cands = scenario
    rt = router(now, **{
        "https://api.github.com/": (403, {"message": "rate limit"}, {"x-ratelimit-remaining": "0",
                                                                    "x-ratelimit-reset": "9999999999"}),
        "https://export.arxiv.org/api/query": httpx.ReadTimeout("slow"),
        "https://arxiv.org/robots.txt": (404, ""),
        "https://arxiv.org/abs/2611.00001": (200, "<html><head><title>Grounded Agents</title></head><body><p>Abstract: "
                                                  "grounding reduces errors.</p></body></html>", {"content-type": "text/html"}),
    })
    del rt.routes["https://api.github.com/repos/acme/tool/releases/tags/v2.0.0-rc.1"]
    del rt.routes["https://api.github.com/repos/acme/tool/releases?"]
    summary = run_prepare(run_dir, ctx, rt)
    assert summary["status"] == "prepared" and summary["errors"] >= 2
    state = read_json(run_dir / "step-03" / "data" / "execution_state.json")
    kinds = {(e["provider"], e["kind"]) for e in state["phases"]["prepare"]["errors"]}
    assert ("github", "rate_limited") in kinds and ("research_publications", "timeout") in kinds
    assert state["phases"]["prepare"]["http"]["rate_limits"]
    docs = read_json(run_dir / "step-03" / "data" / "evidence_store.json")["documents"].values()
    release = next(d for d in docs if d["kind"] == "github_release")
    assert release["fetch_status"] == "failed"
    assert any(d["url"] == "https://arxiv.org/abs/2611.00001" and d["fetch_status"] in ("success", "partial")
               for d in docs)                                                       # abstract-page fallback
    assert sum(r["resolution_status"] == "resolved" for r in
               read_json(run_dir / "step-03" / "data" / "resolved_urls.json")["candidates"]) == 2


def test_network_unavailable_is_blocked(scenario, ctx, now):
    run_id, run_dir, cands = scenario
    from conftest import Router
    summary = run_prepare(run_dir, ctx, Router(default=httpx.ConnectError("offline")))
    assert summary["status"] == "blocked"
    with pytest.raises(BlockedError):
        run_collect(run_dir, plan_for(run_id, "sha256:" + "0" * 64, cands), ctx, router(now))


def test_step02_must_be_reviewed(scenario, ctx, now):
    run_id, run_dir, cands = scenario
    path = run_dir / "step-02" / "data" / "research_results.json"
    data = read_json(path)
    data["stage"] = "collected"
    path.write_text(__import__("json").dumps(data))
    with pytest.raises(BlockedError, match="review"):
        run_prepare(run_dir, ctx, router(now))


def test_reruns_preserve_previous_output(scenario, ctx, now):
    run_id, run_dir, cands = scenario
    full_run(run_dir, run_id, cands, ctx, now)
    decisions = decisions_for(run_id, evidence_files(run_dir), now)
    finalize(run_dir, decisions, ctx)
    with pytest.raises(FileExistsError):
        finalize(run_dir, decisions, ctx)
    finalize(run_dir, decisions, ctx, rerun=True)
    assert list((run_dir / "step-03" / "data" / "history").glob("finalize-*/verification_results.json"))
    with pytest.raises(FileExistsError):
        run_prepare(run_dir, ctx, router(now))
    run_prepare(run_dir, ctx, router(now), rerun=True)
    assert list(run_dir.glob("step-03.superseded-*/data/verification_results.json"))


def test_no_eligible_topics(scenario, ctx, now):
    run_id, run_dir, cands = scenario
    full_run(run_dir, run_id, cands, ctx, now)
    ev = evidence_files(run_dir)
    d = decisions_for(run_id, ev, now)
    for e in d["events"][:3]:
        for c in e["claims"]:
            c["status"], c["evidence"] = "unverified", [{**x, "stance": "context"} for x in c["evidence"]]
        e.update(verification_status="unverified", corrections=[], headline_accuracy="accurate",
                 limitations=["test: treated as unverified"])
    report = finalize(run_dir, d, ctx)
    assert report["outcome"] == "no_verified_topics"
    assert read_json(run_dir / "step-03" / "data" / "verified_topics.json")["topics"] == []


@pytest.mark.skipif(not os.environ.get("STEP03_LIVE_RUN"), reason="live network test; set STEP03_LIVE_RUN=<run-id>")
def test_live_prepare(tmp_path, ctx):
    src = SKILL_ROOT / "runs" / os.environ["STEP03_LIVE_RUN"]
    dst = tmp_path / "runs" / src.name
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns("step-03*"))
    summary = asyncio.run(prepare(dst, ctx))
    assert summary["status"] in ("prepared", "blocked")
    assert summary["candidates"] == sum(summary["url_resolution"].values())
