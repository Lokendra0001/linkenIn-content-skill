"""Step 02 end to end: collect -> review, over mocked providers.

The live test (real network, free providers only) runs only with STEP02_LIVE=1.
"""

import asyncio
import json
import os
import shutil

import httpx
import pytest
import yaml
from conftest import SKILL_ROOT, Router, fake_resolver, no_sleep, query, render

from scripts.research.config_loader import build_research_context
from scripts.research.execute_step02 import ReviewError, collect, review
from scripts.research.date_normalizer import local_now
from scripts.research.plan import build_fallback_plan
from scripts.research.schema import validate_document
from scripts.utils.run_paths import create_run, read_json


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    cfg = tmp_path / "config"
    shutil.copytree(SKILL_ROOT / "config", cfg)
    path = cfg / "research-sources.yaml"
    data = yaml.safe_load(path.read_text())
    data["primary_sources"]["organizations"] = [{"name": "Example Co", "url": "https://example.com/blog"}]
    data["providers"]["github"]["release_repositories"] = ["vercel/next.js"]
    data["providers"]["hacker_news"]["top_stories"] = 0
    path.write_text(yaml.safe_dump(data))
    ctx = build_research_context(cfg)
    run_id, run_dir = create_run(tmp_path / "runs", created_by="test")
    return ctx, run_id, run_dir, tmp_path


def make_plan(ctx, run_id):
    return {"schema_version": "1.0", "run_id": run_id, "planner": "claude", "created_at": "2026-11-30T10:30:00+05:30",
            "local_date": "2026-11-30", "timezone": ctx["timezone"], "config_fingerprint": ctx["config_fingerprint"],
            "rationale": "integration test",
            "queries": [query(id="q01", providers=["google_news", "hacker_news", "github"]),
                        query(id="q02", text="LLM tool use", category="ai_automation",
                              providers=["research_publications"], freshness_class="trending_technology",
                              window_hours=168)],
            "hacker_news": {"top_stories": 0}}


def routes(now):
    return {
        "https://news.google.com/rss/search": (200, render("google_news.xml", now)),
        "https://example.com/blog/feed.xml": (200, render("official_rss.xml", now)),
        "https://example.com/blog": (200, render("blog_page.html", now), {"content-type": "text/html"}),
        "https://example.com/robots.txt": (404, ""),
        "https://example.com/blog/agents-2": (200, render("article.html", now), {"content-type": "text/html"}),
        "https://hn.algolia.com/api/v1/search": (200, render("hn_algolia.json", now)),
        "https://news.ycombinator.com/robots.txt": (404, ""),
        "https://news.ycombinator.com/item": (200, "<html><body><p>Curious what stacks people use.</p></body></html>",
                                              {"content-type": "text/html"}),
        "https://api.github.com/repos/vercel/next.js/releases": (200, render("github_releases.json", now)),
        "https://api.github.com/search/repositories": (200, render("github_search.json", now)),
        "https://export.arxiv.org/api/query": (200, render("arxiv.xml", now)),
    }


def do_collect(ctx, run_dir, plan, router, tmp_path, **kw):
    return asyncio.run(collect(run_dir, plan, ctx, transport=httpx.MockTransport(router), resolver=fake_resolver,
                               sleep=no_sleep, feed_cache=tmp_path / "feed-cache.json", **kw))


def test_collect_and_review(env, now):
    ctx, run_id, run_dir, tmp = env
    router = Router(routes(now))
    report = do_collect(ctx, run_dir, make_plan(ctx, run_id), router, tmp)
    step = run_dir / "step-02" / "data"
    for name in ("research_plan.json", "research_results.json", "research_report.json", "validation_report.json"):
        assert (step / name).is_file(), name
    assert sorted(p.name for p in (step / "raw_results").iterdir()) == sorted(
        f"{p}.json" for p in ("google_news", "official_feeds", "hacker_news", "github", "research_publications",
                              "web_search"))

    results = read_json(step / "research_results.json")
    validation = read_json(step / "validation_report.json")
    assert validate_document(results) == []
    assert validation["passed"], [c for c in validation["checks"] if not c["passed"]]
    assert report["outcome"] == "success_with_warnings"                   # review still pending
    assert set(report["providers_succeeded"]) == {"google_news", "official_feeds", "hacker_news", "github",
                                                   "research_publications"}
    assert report["providers_skipped"] == ["web_search"]
    assert report["external_research_api_charges"]["estimated_usd"] == 0.0
    counts = report["counts"]
    assert counts["raw_candidates_discovered"] == counts["final_candidates"] + len(results["removed"])
    assert counts["duplicates_removed"] >= 1 and counts["outdated_removed"] >= 4

    by_title = {c["title"]: c for c in results["candidates"]}
    agents = by_title["Introducing Example Agents 2.0"]                  # official feed + HN merged
    assert agents["discovery_provider"] == "official_feeds"
    assert [v["provider"] for v in agents["also_discovered_via"]] == ["hacker_news"]
    assert agents["engagement_signals"]["hn_points"] == 312
    assert agents["extraction_status"] == "success" and agents["author"] == "Example Team"
    assert "Our 2024 year in review" not in by_title and "vercel/next.js v14.0.0" not in by_title
    assert all(c["verification_status"] == "pending" for c in results["candidates"])
    sdk = [c for c in results["candidates"] if "agent SDK" in c["title"]]
    assert len(sdk) == 2 and sdk[0]["event_cluster_id"] and sdk[0]["event_cluster_id"] == sdk[1]["event_cluster_id"]
    assert read_json(run_dir / "run_status.json")["steps"]["02"]["status"] == "success_with_warnings"

    decisions = [{"candidate_id": c["candidate_id"], "relevant": "agent" in c["title"].lower(),
                  "category": "ai_automation", "reason": "test decision"} for c in results["candidates"]]
    with pytest.raises(ReviewError, match="no decision"):
        review(run_dir, {"decisions": decisions[:-1]}, ctx)
    with pytest.raises(ReviewError, match="configured category"):
        review(run_dir, {"decisions": [{**decisions[0], "relevant": True, "category": "crypto"}] + decisions[1:]}, ctx)

    reviewed = review(run_dir, {"reviewer": "claude", "decisions": decisions}, ctx)
    final = read_json(step / "research_results.json")
    assert final["stage"] == "reviewed" and read_json(step / "validation_report.json")["passed"]
    assert all(c["preliminary_relevance"] == "relevant" for c in final["candidates"])
    kept = sum(d["relevant"] for d in decisions)
    assert reviewed["counts"]["final_candidates"] == kept
    assert reviewed["counts"]["irrelevant_removed"] == len(decisions) - kept
    assert reviewed["outcome"] in ("success", "success_with_warnings")
    assert not any("relevance review pending" in w for w in reviewed["warnings"])
    with pytest.raises(ReviewError, match="already reviewed"):
        review(run_dir, {"decisions": decisions}, ctx)


def test_provider_failure_is_isolated(env, now):
    ctx, run_id, run_dir, tmp = env
    r = routes(now)
    r["https://news.google.com/rss/search"] = httpx.ConnectError("unreachable")
    del r["https://api.github.com/repos/vercel/next.js/releases"], r["https://api.github.com/search/repositories"]
    r["https://api.github.com/"] = (403, {"message": "rate limited"}, {"x-ratelimit-remaining": "0",
                                                                       "x-ratelimit-reset": "9999999999"})
    report = do_collect(ctx, run_dir, make_plan(ctx, run_id), Router(r), tmp)
    status = {p["provider"]: p["status"] for p in report["providers"]}
    assert status["google_news"] == "failed" and status["github"] == "failed"
    assert status["official_feeds"] == "success" and status["hacker_news"] == "success"
    assert report["rate_limits"] and report["outcome"] == "success_with_warnings"
    assert any(e["provider"] == "google_news" and e["kind"] == "network" for e in report["errors"])
    assert read_json(run_dir / "step-02" / "data" / "validation_report.json")["passed"]


def test_all_providers_down_is_blocked(env, now):
    ctx, run_id, run_dir, tmp = env
    report = do_collect(ctx, run_dir, make_plan(ctx, run_id), Router(default=httpx.ConnectError("offline")), tmp)
    assert report["outcome"] == "blocked" and report["counts"]["final_candidates"] == 0


def test_empty_results_are_not_success(env, now):
    ctx, run_id, run_dir, tmp = env
    empty_rss = '<?xml version="1.0"?><rss version="2.0"><channel><title>x</title></channel></rss>'
    router = Router({"https://news.google.com/rss/search": (200, empty_rss),
                     "https://hn.algolia.com/api/v1/search": (200, {"hits": []}),
                     "https://api.github.com/": (200, []),
                     "https://api.github.com/search/repositories": (200, {"items": []}),
                     "https://export.arxiv.org/api/query": (200, render("arxiv.xml", now).replace("<entry>", "<!--")
                                                            .replace("</entry>", "-->"))},
                    default=(404, "none"))
    report = do_collect(ctx, run_dir, make_plan(ctx, run_id), router, tmp)
    assert report["counts"]["final_candidates"] == 0
    assert report["outcome"] == "no_relevant_results"


def test_rerun_requires_flag_and_keeps_previous(env, now):
    ctx, run_id, run_dir, tmp = env
    do_collect(ctx, run_dir, make_plan(ctx, run_id), Router(routes(now)), tmp)
    with pytest.raises(FileExistsError):
        do_collect(ctx, run_dir, make_plan(ctx, run_id), Router(routes(now)), tmp)
    do_collect(ctx, run_dir, make_plan(ctx, run_id), Router(routes(now)), tmp, rerun=True)
    assert list(run_dir.glob("step-02.superseded-*"))


@pytest.mark.skipif(os.environ.get("STEP02_LIVE") != "1", reason="live network test; set STEP02_LIVE=1")
def test_live_fallback_collect(tmp_path):
    ctx = build_research_context()
    run_id, run_dir = create_run(tmp_path / "runs", created_by="live-test")
    plan = build_fallback_plan(ctx, run_id=run_id, now_local=local_now(ctx["timezone"]))
    report = asyncio.run(collect(run_dir, plan, ctx, feed_cache=tmp_path / "feed-cache.json"))
    print(json.dumps({k: report[k] for k in ("outcome", "counts", "providers_succeeded", "providers_failed")}))
    assert report["outcome"] in ("success", "success_with_warnings", "no_relevant_results", "blocked")
    assert read_json(run_dir / "step-02" / "data" / "validation_report.json")["passed"] or report["outcome"] == "blocked"
