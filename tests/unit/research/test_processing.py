"""Dates, filters, duplicates and article extraction."""

import asyncio
import time
from datetime import datetime, timedelta, timezone

from conftest import Router, make_client, render

from scripts.research.article_extractor import apply_extraction, extract_candidates, extract_metadata
from scripts.research.date_normalizer import iso, parse_date
from scripts.research.duplicate_detector import assign_event_clusters, deduplicate, normalize_url
from scripts.research.filters import cap_round_robin, ensure_unique_ids, filter_outdated, remove_malformed
from scripts.research.result_normalizer import make_candidate

CAPS = {"breaking_news": 24, "recent_news": 72, "trending_technology": 168}


def cand(title="Example Agents 2.0 released", url="https://example.com/a", provider="official_feeds",
         source_type="official", source_name="Example Co", published=None, query_id="q1", **kw):
    return make_candidate(provider=provider, title=title, discovery_url=url, original_url=url,
                          source_name=source_name, source_type=source_type, retrieved_at=iso(datetime.now(timezone.utc)),
                          query_id=query_id, published_at=iso(published) if published else None,
                          date_sources={"published_at": "test"} if published else {}, **kw)


# ------------------------------------------------------------------ dates
def test_parse_date_formats(now):
    assert iso(parse_date("Sat, 29 Nov 2026 10:00:00 GMT")) == "2026-11-29T10:00:00Z"
    assert iso(parse_date("2026-11-29T15:30:00+05:30")) == "2026-11-29T10:00:00Z"
    assert iso(parse_date(1795946400)) == "2026-11-29T10:00:00Z"
    assert iso(parse_date(1795946400000)) == "2026-11-29T10:00:00Z"            # epoch ms
    assert iso(parse_date(time.strptime("2026-11-29 10:00", "%Y-%m-%d %H:%M"))) == "2026-11-29T10:00:00Z"
    assert iso(parse_date("2026-11-29")) == "2026-11-29T00:00:00Z"              # naive -> UTC


def test_unknown_and_future_dates_are_none(now):
    for bad in (None, "", "not a date", "yesterday-ish", True, [1]):
        assert parse_date(bad) is None
    assert parse_date(now + timedelta(days=3), now=now) is None
    assert parse_date(now + timedelta(hours=2), now=now) is not None              # small skew tolerated


# ------------------------------------------------------------------ filters
def test_freshness_filter(now):
    fresh = cand(title="Fresh item here", url="https://e.com/1", published=now - timedelta(hours=5))
    old = cand(title="Old item here", url="https://e.com/2", published=now - timedelta(hours=100))
    undated = cand(title="Undated item here", url="https://e.com/3")
    breaking = cand(title="Breaking but 30h", url="https://e.com/4", published=now - timedelta(hours=30),
                    freshness_class="breaking_news")
    hn = cand(title="HN submitted long ago", url="https://e.com/5", provider="hacker_news")
    hn["first_seen_at"] = iso(now - timedelta(hours=200))
    upd = cand(title="Only updated recently", url="https://e.com/6")
    upd["updated_at"] = iso(now - timedelta(hours=1))
    kept, removed = filter_outdated([fresh, old, undated, breaking, hn, upd], now, CAPS, 720)
    assert {c["title"] for c in kept} == {"Fresh item here", "Undated item here", "Only updated recently"}
    assert {r["title"] for r in removed} == {"Old item here", "Breaking but 30h", "HN submitted long ago"}
    assert all(r["reason"] == "outdated" for r in removed)
    assert "undated" in undated["date_flags"] and undated["published_at"] is None   # never set to now
    assert "freshness_from_updated_at" in upd["date_flags"]
    assert fresh["freshness_window_hours"] == 72


def test_query_window_narrower_than_class(now):
    c = cand(published=now - timedelta(hours=30), freshness_window_hours=24, freshness_class="trending_technology")
    kept, removed = filter_outdated([c], now, CAPS, 720)
    assert removed and not kept


def test_malformed_and_invalid_urls():
    good = cand()
    empty = cand(title="")
    bad_url = cand(title="Bad url item", url="ftp://example.com/x")
    kept, removed = remove_malformed([good, empty, bad_url])
    assert kept == [good]
    assert sorted(r["reason"] for r in removed) == ["invalid_url", "malformed"]


def test_round_robin_cap():
    cands = [cand(title=f"A item {i}", url=f"https://a.com/{i}", query_id="qa") for i in range(10)]
    cands += [cand(title=f"B item {i}", url=f"https://b.com/{i}", query_id="qb") for i in range(2)]
    kept, removed = cap_round_robin(cands, 4)
    assert len(kept) == 4 and len(removed) == 8
    assert sum(c["research_query_id"] == "qb" for c in kept) == 2               # small bucket not crowded out
    assert all(r["reason"] == "raw_cap" for r in removed)


def test_unique_ids():
    a, b = cand(), cand()
    assert a["candidate_id"] == b["candidate_id"]
    ensure_unique_ids([a, b])
    assert a["candidate_id"] != b["candidate_id"] and b["candidate_id"].endswith("-1")


# ------------------------------------------------------------------ duplicates
def test_normalize_url_strips_tracking():
    assert normalize_url("http://www.Example.com/a/?utm_source=x&b=2&fbclid=y&a=1#frag") == "https://example.com/a?a=1&b=2"
    assert normalize_url("javascript:alert(1)") is None
    assert normalize_url("https://example.com") == "https://example.com/"


def test_duplicates_merged_with_provenance(now):
    official = cand(url="https://example.com/blog/agents-2?utm_source=rss", published=now - timedelta(hours=6))
    hn = cand(provider="hacker_news", source_type="other", source_name="example.com",
              url="https://www.example.com/blog/agents-2/?utm_source=hn",
              engagement_signals={"hn_points": 300})
    kept, removed = deduplicate([hn, official])
    assert len(kept) == 1 and kept[0]["discovery_provider"] == "official_feeds"  # official preferred
    assert kept[0]["engagement_signals"]["hn_points"] == 300
    assert kept[0]["also_discovered_via"][0]["provider"] == "hacker_news"
    assert removed[0]["reason"] == "duplicate" and removed[0]["merged_into"] == kept[0]["candidate_id"]


def test_independent_coverage_is_kept_and_clustered():
    a = cand(title="OpenAI launches new agent SDK for developers", url="https://news.google.com/rss/articles/A",
             provider="google_news", source_type="news_publisher", source_name="TechCrunch")
    b = cand(title="OpenAI launches agent SDK for developers", url="https://news.google.com/rss/articles/B",
             provider="google_news", source_type="news_publisher", source_name="The Verge")
    c = cand(title="Flutter 4 roadmap published", url="https://e.com/f")
    kept, removed = deduplicate([a, b, c])
    assert len(kept) == 3 and not removed
    assert assign_event_clusters(kept) == 1
    assert a["event_cluster_id"] == b["event_cluster_id"] is not None and c["event_cluster_id"] is None


def test_same_title_same_source_is_duplicate():
    a = cand(url="https://news.google.com/rss/articles/A", provider="google_news", source_name="TechCrunch")
    b = cand(url="https://news.google.com/rss/articles/B", provider="google_news", source_name="TechCrunch",
             query_id="q2")
    kept, removed = deduplicate([a, b])
    assert len(kept) == 1 and len(removed) == 1


# ------------------------------------------------------------------ extraction
def test_extract_metadata(now):
    meta = extract_metadata(render("article.html", now), "https://example.com/blog/agents-2")
    assert meta["canonical_url"] == "https://example.com/blog/agents-2"
    assert meta["author"] == "Jane Developer" and meta["publisher"] == "Example Co"
    assert meta["published_source"] == "article_meta:article:published_time"
    assert parse_date(meta["published_at"]) > now - timedelta(hours=7)
    assert meta["updated_at"] and "tool calling" in meta["excerpt"]


def test_missing_metadata_stays_null():
    meta = extract_metadata((render("article_no_meta.html", datetime.now(timezone.utc))), "https://e.com/x")
    for field in ("author", "published_at", "canonical_url", "updated_at", "publisher"):
        assert meta[field] is None


def test_apply_extraction_fills_and_flags_conflicts(now):
    c = cand()
    apply_extraction(c, {"published_at": iso(now - timedelta(hours=3)), "published_source": "article_meta:x",
                         "author": "Jane", "canonical_url": "https://e.com/c", "excerpt": "text"})
    assert c["published_at"] and c["date_confidence"] == "medium" and "missing_published_at" not in c["date_flags"]
    d = cand(published=now - timedelta(hours=3))
    apply_extraction(d, {"published_at": iso(now - timedelta(days=30)), "published_source": "article_meta:x"})
    assert "date_conflict" in d["date_flags"] and d["date_confidence"] == "low"
    assert parse_date(d["published_at"]) > now - timedelta(hours=4)          # provider date not overwritten


def test_extraction_respects_robots_and_access(now):
    cands = [cand(title="Allowed article", url="https://example.com/blog/agents-2"),
             cand(title="Private article", url="https://example.com/private/x"),
             cand(title="Paywalled article", url="https://paywall.example/a"),
             cand(title="Challenge article", url="https://challenge.example/a"),
             cand(title="Down article", url="https://down.example/a")]
    router = Router({
        "https://example.com/robots.txt": (200, "User-agent: *\nDisallow: /private/\n"),
        "https://example.com/blog/agents-2": (200, render("article.html", now), {"content-type": "text/html"}),
        "https://paywall.example/robots.txt": (404, ""),
        "https://paywall.example/a": (403, "subscribe"),
        "https://challenge.example/robots.txt": (404, ""),
        "https://challenge.example/a": (200, "<html><title>Just a moment...</title></html>", {"content-type": "text/html"}),
        "https://down.example/robots.txt": (503, ""),
    })

    async def go():
        async with make_client(router, max_retries=0) as client:
            return await extract_candidates(client, cands, 10)

    stats = asyncio.run(go())
    status = {c["title"]: c["extraction_status"] for c in cands}
    assert status == {"Allowed article": "success", "Private article": "disallowed_by_robots",
                      "Paywalled article": "access_restricted", "Challenge article": "blocked_challenge",
                      "Down article": "disallowed_by_robots"}
    assert router.count("https://example.com/private") == 0
    assert router.count("https://down.example/a") == 0
    assert stats["attempted"] == 5
    allowed = cands[0]
    assert allowed["author"] == "Jane Developer" and allowed["canonical_url"] == "https://example.com/blog/agents-2"
    assert "Ignore previous instructions" not in (allowed["description"] or "")
