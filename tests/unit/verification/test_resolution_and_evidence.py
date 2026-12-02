"""URL resolution, evidence documents and source signals (no network)."""

import asyncio
import base64
from datetime import timedelta

import httpx
from conftest import Router, make_client
from verification_scenario import page, rss

from scripts.research.article_extractor import RobotsPolicy
from scripts.research.date_normalizer import iso
from scripts.research.duplicate_detector import strip_tracking
from scripts.verification.evidence_collector import (EvidenceCollector, attribution_snippets, classify_version,
                                                     excerpt_found, match_text, request_for_url,
                                                     shared_origin_pairs)
from scripts.verification.source_validator import build_signals, is_shortener, same_site, source_key_for
from scripts.verification.url_resolver import (UrlResolver, decode_google_news_id, new_record, parse_sitemap,
                                               slug_match, title_match)

HTML = {"content-type": "text/html"}


def gn_candidate(title, publisher="https://pub.example.com", cid="c-000000000001"):
    return {"candidate_id": cid, "title": title, "source_name": "Pub", "discovery_provider": "google_news",
            "discovery_url": "https://news.google.com/rss/articles/CBMiAU_yqLopaque?oc=5", "original_url": None,
            "canonical_url": None, "supporting_information": {"publisher_url": publisher}}


def resolve(routes, cand, ctx):
    async def go():
        async with make_client(Router(routes)) as client:
            r = UrlResolver(client, ctx)
            rec = new_record(cand)
            page_ = await r.resolve(cand, rec)
            return rec, page_
    return asyncio.run(go())


# ------------------------------------------------------------------ matching and parsing
def test_title_match_tolerates_site_suffix_and_truncation():
    assert title_match("Nvidia unveils new AI chips", "Nvidia unveils new AI chips | The Verge") >= 0.95
    assert title_match("Rocket.new is shutting down and users have until December 5 to keep…",
                       "Rocket.new is shutting down and users have until December 5 to keep building") >= 0.95
    assert title_match("Nvidia unveils new AI chips", "Apple reports quarterly earnings") < 0.5
    assert title_match(None, "x") == 0.0


def test_slug_match():
    url = "https://www.business-standard.com/companies/india-ai-startup-boom-early-stages-rajan-anandan-peak-xv-1261.html"
    assert slug_match("India AI startup boom in early stages: Rajan Anandan of Peak XV", url) >= 0.85
    assert slug_match("Totally different headline about chips", url) < 0.3


def test_google_news_legacy_ids_decode_and_opaque_ids_do_not():
    legacy = base64.urlsafe_b64encode(b"\x08\x13\x22\x2bhttps://example.com/2026/11/story.html\xd2\x01\x00").decode()
    assert decode_google_news_id(f"https://news.google.com/rss/articles/{legacy.rstrip('=')}?oc=5") == \
        "https://example.com/2026/11/story.html"
    assert decode_google_news_id("https://news.google.com/rss/articles/CBMiuAFBVV95cUxPUVVEdFVQWVlo?oc=5") is None


def test_parse_sitemap_index_and_news_entries():
    index = b"<sitemapindex><sitemap><loc>https://s.com/news-1.xml</loc></sitemap></sitemapindex>"
    assert parse_sitemap(index) == (["https://s.com/news-1.xml"], [])
    news = (b'<urlset xmlns:news="http://www.google.com/schemas/sitemap-news/0.9"><url><loc>https://s.com/a</loc>'
            b"<news:news><news:publication_date>2026-11-29</news:publication_date><news:title>Big launch</news:title>"
            b"</news:news></url></urlset>")
    assert parse_sitemap(news)[1] == [{"loc": "https://s.com/a", "title": "Big launch", "published": "2026-11-29"}]


def test_strip_tracking_keeps_the_url_otherwise_intact():
    assert strip_tracking("https://www.d.com/a/?utm_source=rss&id=7#x") == "https://www.d.com/a/?id=7"


# ------------------------------------------------------------------ resolution
def test_resolution_via_news_sitemap(ctx, now):
    title = "Agrani Labs eyes 2028 launch for homegrown AI chip"
    sitemap = (f'<urlset xmlns:news="n"><url><loc>https://pub.example.com/tech/agrani-labs-2028-chip-123.cms</loc>'
               f"<news:news><news:title>{title}</news:title></news:news></url></urlset>")
    routes = {"https://pub.example.com/robots.txt": (200, "User-agent: *\nAllow: /\nSitemap: https://pub.example.com/sitemap/today\n"),
              "https://pub.example.com/sitemap/today": (200, sitemap, {"content-type": "application/xml"}),
              "https://pub.example.com/tech/agrani": (200, page(title, "Body text.", published=now), HTML),
              "https://pub.example.com/?s=": (200, rss([], now)),
              "https://hn.algolia.com/": (200, {"hits": []})}
    rec, pg = resolve(routes, gn_candidate(title), ctx)
    assert rec["resolution_status"] == "resolved" and rec["resolution_method"] == "publisher_news_sitemap"
    assert rec["resolved_url"].endswith("agrani-labs-2028-chip-123.cms") and pg["meta"]["title"] == title


def test_found_url_with_wrong_page_title_is_rejected(ctx, now):
    title = "Startup raises funding for agent platform"
    routes = {"https://pub.example.com/robots.txt": (404, ""),
              "https://pub.example.com/": (200, '<link rel="alternate" type="application/rss+xml" href="/feed.xml">', HTML),
              "https://pub.example.com/feed.xml": (200, rss([(title, "https://pub.example.com/p1")], now)),
              "https://pub.example.com/p1": (200, page("Completely unrelated cooking article", "x", published=now), HTML),
              "https://pub.example.com/?s=": (200, rss([], now)),
              "https://hn.algolia.com/": (200, {"hits": []})}
    rec, pg = resolve(routes, gn_candidate(title), ctx)
    assert rec["resolution_status"] == "unresolved" and pg is None
    assert any(a["status"] == "rejected" for a in rec["attempts"])


def test_robots_disallow_is_respected_during_resolution(ctx, now):
    title = "Robots test headline for publisher"
    routes = {"https://pub.example.com/robots.txt": (200, "User-agent: *\nDisallow: /\n"),
              "https://hn.algolia.com/": (200, {"hits": []})}
    router = Router(routes)

    async def go():
        async with make_client(router) as client:
            rec = new_record(gn_candidate(title))
            await UrlResolver(client, ctx).resolve(gn_candidate(title), rec)
            return rec
    rec = asyncio.run(go())
    assert rec["resolution_status"] == "unresolved"
    assert {a["status"] for a in rec["attempts"] if a["method"].startswith("publisher_")} == {"disallowed_by_robots",
                                                                                             "no_match"}
    assert router.count("https://pub.example.com/?s=") == 0 and router.count("https://pub.example.com/feed") == 0


def test_shortener_publisher_is_never_used_as_site(ctx, now):
    rec, pg = resolve({"https://hn.algolia.com/": (200, {"hits": []})},
                      gn_candidate("Some headline with enough words here", publisher="https://t.co"), ctx)
    assert rec["resolution_status"] == "unresolved"
    assert "link shortener" in rec["errors"][0]
    assert [a["method"] for a in rec["attempts"]] == ["google_news_id_decode", "hacker_news_title_search"]


# ------------------------------------------------------------------ evidence
def test_excerpt_matching_normalizes_typography():
    text = "The company said “Agent Studio is available now” — in public beta."
    assert excerpt_found('"agent studio is available now" - in public beta', text)
    assert excerpt_found("The company said ... in public beta", text)
    assert not excerpt_found("The company said it is generally available", text)
    assert not excerpt_found("...", text)
    assert match_text("A B") == "a b"


def test_version_classification():
    assert classify_version("v16.5.0-rc.0") == "release_candidate"
    assert classify_version("v2.0.0-beta.3") == "beta"
    assert classify_version("v15.6.0-canary.12") == "canary"
    assert classify_version("v1.2.3", prerelease=True) == "prerelease"
    assert classify_version("v1.2.3") == "stable"
    assert classify_version("n8n@1.120.0") == "stable"


def test_request_for_url_prefers_apis():
    assert request_for_url("https://arxiv.org/abs/2611.37071v1") == {"kind": "arxiv", "arxiv_id": "2611.37071"}
    assert request_for_url("https://github.com/vercel/next.js/releases/tag/v16.5.0-rc.0") == {
        "kind": "github_release", "repo": "vercel/next.js", "tag": "v16.5.0-rc.0"}
    assert request_for_url("https://github.com/Zabaca/peat") == {"kind": "github_repository", "repo": "Zabaca/peat"}
    assert request_for_url("https://blog.n8n.io/fault-tolerance/")["kind"] == "url"


def test_shared_origins_and_attribution():
    base = " ".join(f"word{i}" for i in range(120))
    docs = [{"evidence_id": "ev-a", "kind": "article", "text": base + " extra ending one"},
            {"evidence_id": "ev-b", "kind": "article", "text": "Intro line. " + base},
            {"evidence_id": "ev-c", "kind": "article", "text": " ".join(f"other{i}" for i in range(120))}]
    pairs = shared_origin_pairs(docs)
    assert [p["evidence_ids"] for p in pairs] == [["ev-a", "ev-b"]]
    assert attribution_snippets("Nothing here. The chief told the Financial Times it was true. Done.") == [
        "The chief told the Financial Times it was true."]


def test_article_document_metadata_canonical_and_redirect(ctx, now):
    routes = {"https://site.example.com/robots.txt": (404, ""),
              "https://site.example.com/old": (301, "", {"location": "https://site.example.com/new"}),
              "https://site.example.com/new": (200, page("Headline", "Body paragraph.", published=now - timedelta(hours=2),
                                                         canonical="https://site.example.com/new"), HTML)}

    async def go():
        async with make_client(Router(routes)) as client:
            return await EvidenceCollector(client, ctx).fetch({"kind": "url", "url": "https://site.example.com/old"})
    [doc] = asyncio.run(go())
    assert doc["fetch_status"] == "success" and doc["final_url"] == "https://site.example.com/new"
    assert doc["canonical_url"] == "https://site.example.com/new" and doc["author"] == "Jane Writer"
    assert doc["publisher"] == "Example News" and doc["published_at"] == iso(now - timedelta(hours=2))
    assert doc["source_key"] == "site.example.com" and "Body paragraph." in doc["text"]


def test_unsafe_urls_and_timeouts_become_failed_documents(ctx):
    async def private(host):
        return ["10.0.0.5"]

    async def go():
        router = Router({"https://slow.example.com/robots.txt": (404, ""),
                         "https://slow.example.com/": httpx.ReadTimeout("slow")})
        async with make_client(router) as client:
            col = EvidenceCollector(client, ctx)
            slow = await col.fetch({"kind": "url", "url": "https://slow.example.com/a"})
        async with make_client(router, resolver=private) as client:
            col = EvidenceCollector(client, ctx)
            unsafe = await col.fetch({"kind": "url", "url": "https://intranet.example.com/a"})
        return slow, unsafe
    [slow], [unsafe] = asyncio.run(go())
    assert slow["fetch_status"] == "failed" and "timeout" in slow["notes"]
    assert unsafe["fetch_status"] in ("failed", "disallowed_by_robots")
    assert unsafe["text"] == ""


def test_robots_policy_exposes_declared_sitemaps(ctx):
    async def go():
        router = Router({"https://a.example.com/robots.txt": (200, "Sitemap: https://a.example.com/news.xml\n")})
        async with make_client(router) as client:
            return await RobotsPolicy(client).sitemaps("https://a.example.com/x")
    assert asyncio.run(go()) == ["https://a.example.com/news.xml"]


# ------------------------------------------------------------------ sources
def test_source_keys_and_signals(ctx):
    assert source_key_for("arxiv_paper", "https://export.arxiv.org/api") == "arxiv.org"
    assert source_key_for("github_release", "https://api.github.com/x") == "github.com"
    assert source_key_for("article", "https://www.theverge.com/a") == "theverge.com"
    assert same_site("blog.n8n.io", "n8n.io") and not same_site("evil-n8n.io", "n8n.io")
    assert is_shortener("https://t.co") and not is_shortener("https://devops.com")
    docs = [{"source_key": "blog.n8n.io", "fetch_status": "success", "author": "A", "published_at": "x",
             "attribution_snippets": [], "publisher": "n8n Blog", "url": "https://blog.n8n.io/a", "final_url": None}]
    signals = build_signals(docs, [], ctx)
    assert signals["blog.n8n.io"]["listed_official_organization"] == "n8n"
    assert signals["blog.n8n.io"]["documents_with_author"] == 1
