import asyncio
import json
from urllib.parse import parse_qs, urlsplit

from conftest import Router, make_client, query, render

from scripts.research.providers import arxiv, github, google_news, hacker_news, official_feeds, web_search


def run(coro):
    return asyncio.run(coro)


async def with_client(router, fn):
    async with make_client(router) as client:
        return await fn(client)


# ------------------------------------------------------------------ Google News
def test_google_news_url_construction():
    edition = {"hl": "en-US", "gl": "US", "ceid": "US:en"}
    url = google_news.build_url("AI agents & MCP", 24, edition)
    parts = urlsplit(url)
    assert parts.netloc == "news.google.com" and parts.path == "/rss/search"
    qs = parse_qs(parts.query)
    assert qs["q"] == ["AI agents & MCP when:1d"]
    assert qs["hl"] == ["en-US"] and qs["gl"] == ["US"] and qs["ceid"] == ["US:en"]
    assert google_news.when_operator(72) == "when:3d"
    assert google_news.when_operator(12) == "when:12h"
    assert google_news.when_operator(30) == "when:30h"
    assert google_news.when_operator(0.2) == "when:1h"


def test_google_news_parsing(ctx, now):
    router = Router({"https://news.google.com/rss/search": (200, render("google_news.xml", now),
                                                            {"content-type": "application/rss+xml"})})
    plan = {"queries": [query()]}
    result = run(with_client(router, lambda c: google_news.run(c, plan, ctx, now=now)))
    assert result.status == "success"
    titles = [c["title"] for c in result.candidates]
    assert titles[0] == "OpenAI launches new agent SDK for developers"      # publisher suffix stripped
    assert len(result.candidates) == 4                                      # empty-title item skipped
    first = result.candidates[0]
    assert first["source_name"] == "TechCrunch" and first["source_type"] == "news_publisher"
    assert first["original_url"] is None and "original_url_unresolved" in first["date_flags"]
    assert first["discovery_url"].startswith("https://news.google.com/rss/articles/")
    assert first["published_at"] and first["date_sources"]["published_at"] == "google_news_rss_pubdate"
    assert first["category"] == "ai_automation" and first["verification_status"] == "pending"
    undated = next(c for c in result.candidates if c["title"].startswith("Undated"))
    assert undated["published_at"] is None and undated["date_confidence"] == "unknown"
    assert "missing_published_at" in undated["date_flags"]
    assert len(result.raw[0]["items"]) == 5


def test_google_news_unparseable_feed_is_recorded(ctx, now):
    router = Router({"https://news.google.com/": (200, "<html>consent page</html>")})
    result = run(with_client(router, lambda c: google_news.run(c, {"queries": [query()]}, ctx, now=now)))
    assert result.status == "failed" and result.errors[0]["kind"] == "parse_error"


# ------------------------------------------------------------------ Official feeds
def org_ctx(ctx, orgs):
    return {**ctx, "organizations": orgs}


def test_feed_discovery_from_link_tag_and_cache(ctx, now, tmp_path):
    router = Router({
        "https://example.com/blog/feed.xml": (200, render("official_rss.xml", now), {"content-type": "application/rss+xml"}),
        "https://example.com/blog": (200, render("blog_page.html", now), {"content-type": "text/html"}),
    })
    c = org_ctx(ctx, [{"name": "Example Co", "url": "https://example.com/blog"}])
    cache = tmp_path / "cache.json"
    result = run(with_client(router, lambda cl: official_feeds.run(cl, {}, c, now=now, cache_path=cache)))
    assert result.status == "success"
    assert json.loads(cache.read_text())["https://example.com/blog"]["feed_url"] == "https://example.com/blog/feed.xml"
    assert router.count("https://example.com/comments") == 0          # comment feeds ignored
    cands = {x["title"]: x for x in result.candidates}
    agents = cands["Introducing Example Agents 2.0"]
    assert agents["source_type"] == "official" and agents["source_name"] == "Example Co"
    assert agents["original_url"].startswith("https://example.com/blog/agents-2")
    assert agents["description"] == "Example Agents 2.0 adds tool calling and MCP support."
    assert cands["A post from the future"]["published_at"] is None    # implausible future date rejected

    # Second run uses the cache: no page fetch.
    router2 = Router({"https://example.com/blog/feed.xml": router.routes["https://example.com/blog/feed.xml"]})
    run(with_client(router2, lambda cl: official_feeds.run(cl, {}, c, now=now, cache_path=cache)))
    assert router2.count("https://example.com/blog/feed.xml") == 1 and len(router2.calls) == 1


def test_feed_probing_and_no_feed(ctx, now, tmp_path):
    router = Router({
        "https://example.org/news/rss.xml": (200, render("official_atom.xml", now), {"content-type": "application/atom+xml"}),
        "https://example.org/news": (200, "<html><head></head></html>", {"content-type": "text/html"}),
        "https://nofeed.example/": (200, "<html></html>", {"content-type": "text/html"}),
    })
    c = org_ctx(ctx, [{"name": "Example Org", "url": "https://example.org/news"},
                      {"name": "No Feed Inc", "url": "https://nofeed.example/"}])
    cache = tmp_path / "cache.json"
    result = run(with_client(router, lambda cl: official_feeds.run(cl, {}, c, now=now, cache_path=cache)))
    assert result.status == "success"
    assert any("No Feed Inc" in w for w in result.warnings)
    assert json.loads(cache.read_text())["https://nofeed.example/"]["feed_url"] is None
    sdk = next(x for x in result.candidates if x["title"].startswith("Release notes"))
    assert sdk["published_at"] is None and sdk["updated_at"]                # Atom with only <updated>
    assert sdk["freshness_reference"] == "updated_at" and sdk["date_confidence"] == "low"
    both = next(x for x in result.candidates if x["title"] == "Published and updated")
    assert both["published_at"] and both["updated_at"] and both["published_at"] < both["updated_at"]


def test_inconclusive_discovery_is_not_cached(ctx, now, tmp_path):
    import httpx
    router = Router({"https://flaky.example/blog": (200, "<html></html>", {"content-type": "text/html"})},
                    default=httpx.ConnectTimeout("timeout"))
    c = org_ctx(ctx, [{"name": "Flaky", "url": "https://flaky.example/blog"}])
    cache = tmp_path / "cache.json"
    result = run(with_client(router, lambda cl: official_feeds.run(cl, {}, c, now=now, cache_path=cache)))
    assert any("inconclusive" in w for w in result.warnings)
    assert not cache.exists() or "https://flaky.example/blog" not in json.loads(cache.read_text())


def test_configured_feed_skips_discovery(ctx, now, tmp_path):
    router = Router({"https://example.com/rss": (200, render("official_rss.xml", now))})
    c = org_ctx(ctx, [{"name": "Example Co", "url": "https://example.com/blog", "feed": "https://example.com/rss"}])
    run(with_client(router, lambda cl: official_feeds.run(cl, {}, c, now=now, cache_path=tmp_path / "c.json")))
    assert [str(r.url) for r in router.calls] == ["https://example.com/rss"]


# ------------------------------------------------------------------ Hacker News
def test_hacker_news_algolia_normalization(ctx, now):
    router = Router({"https://hn.algolia.com/api/v1/search": (200, render("hn_algolia.json", now))})
    plan = {"queries": [query(providers=["hacker_news"], provider_text={"hacker_news": "agents"})],
            "hacker_news": {"top_stories": 0}}
    result = run(with_client(router, lambda c: hacker_news.run(c, plan, ctx, now=now)))
    qs = parse_qs(urlsplit(str(router.calls[0].url)).query)
    assert qs["query"] == ["agents"] and qs["tags"] == ["story"]
    assert qs["numericFilters"][0].startswith("created_at_i>")
    assert len(result.candidates) == 2                                   # null-title hit dropped
    link, ask = result.candidates
    assert link["published_at"] is None and link["first_seen_at"]         # submission != publication
    assert link["freshness_reference"] == "first_seen_at"
    assert link["engagement_signals"]["hn_points"] == 312 and link["engagement_signals"]["hn_comments"] == 140
    assert link["engagement_signals"]["hn_discussion_url"] == "https://news.ycombinator.com/item?id=50001"
    assert link["source_name"] == "example.com" and link["source_type"] == "other"
    assert ask["original_url"] == "https://news.ycombinator.com/item?id=50002"
    assert ask["source_type"] == "community" and ask["published_at"] == ask["first_seen_at"]
    assert ask["date_confidence"] == "high"


def test_hacker_news_front_page(ctx, now):
    ts = int(now.timestamp()) - 3600
    router = Router({
        "https://hacker-news.firebaseio.com/v0/topstories.json": (200, [11, 12, 13]),
        "https://hacker-news.firebaseio.com/v0/item/11.json": (200, {"id": 11, "type": "story", "title": "Story one",
                                                                     "url": "https://openai.com/news/x", "time": ts,
                                                                     "score": 50, "descendants": 10}),
        "https://hacker-news.firebaseio.com/v0/item/12.json": (200, {"id": 12, "type": "job", "title": "Hiring"}),
        "https://hacker-news.firebaseio.com/v0/item/13.json": (500, "boom"),
    })
    result = run(with_client(router, lambda c: hacker_news.run(c, {"queries": [], "hacker_news": {"top_stories": 3}},
                                                               ctx, now=now)))
    assert [c["title"] for c in result.candidates] == ["Story one"]
    assert result.candidates[0]["source_type"] == "official"             # openai.com is a configured org
    assert result.status == "partial" and result.errors[0]["kind"] == "http_error"


# ------------------------------------------------------------------ GitHub
def test_github_normalization(ctx, now, monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    ctx["providers"]["github"]["release_repositories"] = ["vercel/next.js"]
    router = Router({
        "https://api.github.com/repos/vercel/next.js/releases": (200, render("github_releases.json", now),
                                                                 {"x-ratelimit-remaining": "57"}),
        "https://api.github.com/search/repositories": (200, render("github_search.json", now)),
    })
    plan = {"queries": [query(providers=["github"], text="mcp agents")]}
    result = run(with_client(router, lambda c: github.run(c, plan, ctx, now=now)))
    assert result.status == "success"
    assert all("authorization" not in r.headers for r in router.calls)
    rels = [c for c in result.candidates if c["research_query_id"] == "releases:vercel/next.js"]
    assert [c["title"] for c in rels] == ["vercel/next.js v15.2.0", "vercel/next.js v15.3.0-canary.1",
                                          "vercel/next.js v14.0.0"]       # draft skipped
    assert rels[0]["source_type"] == "official" and rels[0]["event_at"] == rels[0]["published_at"]
    assert rels[1]["supporting_information"]["prerelease"] is True
    assert result.raw[0]["rate_limit_remaining"] == "57"
    repo = next(c for c in result.candidates if c["title"] == "acme/agent-kit")
    assert repo["engagement_signals"]["github_stars"] == 850
    assert repo["source_type"] == "code_repository" and repo["date_confidence"] == "high"
    q = parse_qs(urlsplit(str(router.calls[-1].url)).query)["q"][0]
    assert q.startswith("mcp agents created:>=") and "stars:>=" in q
    bare = next(c for c in result.candidates if c["title"] == "acme/no-desc")
    assert bare["description"] is None and bare["updated_at"] is None


def test_github_token_and_rate_limit(ctx, now, monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "secret-token")
    ctx["providers"]["github"]["release_repositories"] = ["vercel/next.js"]
    router = Router({"https://api.github.com/": (403, {"message": "API rate limit exceeded"},
                                                 {"x-ratelimit-remaining": "0", "x-ratelimit-reset": "9999999999"})})
    result = run(with_client(router, lambda c: github.run(c, {"queries": []}, ctx, now=now)))
    assert router.calls[0].headers["authorization"] == "Bearer secret-token"
    assert result.status == "failed" and result.errors[0]["kind"] == "rate_limited"
    assert len(router.calls) == 1                                        # long reset: not waited on
    assert "secret-token" not in json.dumps(result.summary())


def test_github_search_capped_without_token(ctx, now, monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    ctx["providers"]["github"].update(release_repositories=[], max_search_requests_unauthenticated=2)
    router = Router({"https://api.github.com/search/repositories": (200, {"items": []})})
    plan = {"queries": [query(id=f"q{i}", text=f"topic {i}", providers=["github"]) for i in range(4)]}
    result = run(with_client(router, lambda c: github.run(c, plan, ctx, now=now)))
    assert len(router.calls) == 2 and any("limited repository searches" in w for w in result.warnings)


# ------------------------------------------------------------------ arXiv / web search
def test_arxiv_parsing_and_spacing(ctx, now):
    sleeps = []

    async def record_sleep(s):
        sleeps.append(s)

    router = Router({"https://export.arxiv.org/api/query": (200, render("arxiv.xml", now))})
    plan = {"queries": [query(id="q1", providers=["research_publications"]),
                        query(id="q2", providers=["research_publications"], text="LLM evaluation")]}
    result = run(with_client(router, lambda c: arxiv.run(c, plan, ctx, now=now, sleep=record_sleep)))
    assert sleeps == [3.0]
    assert "all%3AAI+AND+all%3Aagents" in str(router.calls[0].url)
    paper = next(c for c in result.candidates if c["title"] == "Tool-Using Agents at Scale")
    assert paper["source_type"] == "research" and paper["author"] == "A. Researcher, B. Scientist"
    old = next(c for c in result.candidates if c["title"] == "An Old Paper, Revised")
    assert old["published_at"] < old["updated_at"]                       # freshness uses first submission


def test_web_search_input(ctx, now, tmp_path):
    f = tmp_path / "ws.json"
    f.write_text(json.dumps({"searcher": "claude_web_search", "results": [
        {"query_id": "q01", "query": "AI agents", "title": "Agents news", "url": "https://techcrunch.com/a",
         "snippet": "x", "published_at": None},
        {"title": "bad", "url": "javascript:alert(1)"}]}))
    plan = {"queries": [query()]}
    result = run(web_search.run(None, plan, ctx, now=now, input_path=f))
    assert len(result.candidates) == 1 and result.candidates[0]["published_at"] is None
    assert result.candidates[0]["source_type"] == "news_publisher" and result.warnings
    skipped = run(web_search.run(None, plan, ctx, now=now, input_path=None))
    assert skipped.status == "skipped"
