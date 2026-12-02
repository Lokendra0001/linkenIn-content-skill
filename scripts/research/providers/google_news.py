"""Google News RSS search — best-effort discovery, not an official API.

Item links are Google redirect URLs; the publisher's article URL is not exposed in the feed
and is left null (flagged `original_url_unresolved`) for Step 03 to trace.
"""

from __future__ import annotations

import asyncio
from urllib.parse import urlencode

import feedparser

from scripts.research.date_normalizer import iso, to_iso, utcnow
from scripts.research.providers import entry_field, fetch, parse_error, planned_queries, record_raw
from scripts.research.result_normalizer import ProviderResult, classify_source, make_candidate

NAME = "google_news"
BASE_URL = "https://news.google.com/rss/search"


def when_operator(window_hours: float) -> str:
    hours = max(1, int(window_hours))
    return f"when:{hours // 24}d" if hours >= 24 and hours % 24 == 0 else f"when:{hours}h"


def build_url(query: str, window_hours: float, edition: dict) -> str:
    params = {"q": f"{query} {when_operator(window_hours)}"}
    for key in ("hl", "gl", "ceid"):
        if edition.get(key):
            params[key] = edition[key]
    return f"{BASE_URL}?{urlencode(params)}"


def split_title(title: str, publisher: str | None) -> str:
    suffix = f" - {publisher}" if publisher else None
    if suffix and title.endswith(suffix):
        return title[: -len(suffix)].strip()
    return title


def parse_feed(content: bytes, *, query: dict, ctx: dict, retrieved_at: str, limit: int):
    feed = feedparser.parse(content)
    if not feed.entries and (feed.bozo or not feed.version):
        raise ValueError("response is not an RSS feed")
    raw, candidates = [], []
    for e in feed.entries[:limit]:
        src = e.get("source") or {}
        publisher, publisher_url = src.get("title"), src.get("href")
        raw.append({"title": e.get("title"), "link": e.get("link"), "published": entry_field(e, "published"),
                    "source": publisher, "source_url": publisher_url})
        if not e.get("title") or not e.get("link"):
            continue
        published = to_iso(entry_field(e, "published_parsed") or entry_field(e, "published"))
        source_type, _ = classify_source(publisher_url, ctx, default="news_publisher")
        title = split_title(e["title"], publisher)
        c = make_candidate(
            provider=NAME, title=title, discovery_url=e["link"], source_name=publisher,
            source_type=source_type, retrieved_at=retrieved_at, research_query=query["text"],
            query_id=query["id"], category=query.get("category"), published_at=published,
            date_sources={"published_at": "google_news_rss_pubdate"} if published else {},
            supporting_information={"publisher_url": publisher_url},
            freshness_class=query.get("freshness_class"), freshness_window_hours=query.get("window_hours"),
            extraction_status="skipped_redirect_url",
        )
        c["date_flags"].append("original_url_unresolved")
        c["relevance_reason"] = f"Returned by planned query {query['id']!r}: {query['text']}"
        candidates.append(c)
    return raw, candidates


async def run(client, plan: dict, ctx: dict, *, now) -> ProviderResult:
    result = ProviderResult(NAME)
    cfg = ctx["providers"][NAME]
    edition = cfg.get("edition") or {}
    limit = int(cfg.get("max_items_per_query", 10))

    async def one(q):
        url = build_url(q["text"], q["window_hours"], edition)
        result.queries.append({"query_id": q["id"], "text": q["text"], "url": url})
        resp = await fetch(client, result, url, query_id=q["id"])
        if resp is None:
            return
        try:
            raw, cands = parse_feed(resp.content, query=q, ctx=ctx, retrieved_at=iso(utcnow()), limit=limit)
        except ValueError as e:
            parse_error(result, url, q["id"], str(e))
            return
        record_raw(result, url=url, query_id=q["id"], items=raw, status=resp.status)
        result.candidates.extend(cands)

    await asyncio.gather(*(one(q) for q in planned_queries(plan, NAME)))
    return result.finish()
