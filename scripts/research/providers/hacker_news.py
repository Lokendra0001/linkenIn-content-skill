"""Hacker News: Algolia search for planned queries plus the official API front page.

HN timestamps are *submission* times, not the linked article's publication date, so they
are stored as `first_seen_at`. Only self posts (Ask/Show HN without a link) are published
on HN itself and get `published_at`. Points and comments are preliminary trend signals only.
"""

from __future__ import annotations

import asyncio
import json
from urllib.parse import urlencode

from scripts.research.date_normalizer import iso, to_iso, utcnow
from scripts.research.providers import fetch, parse_error, planned_queries, record_raw
from scripts.research.result_normalizer import ProviderResult, classify_source, domain_of, make_candidate

NAME = "hacker_news"
ALGOLIA_URL = "https://hn.algolia.com/api/v1/search"
API_URL = "https://hacker-news.firebaseio.com/v0"
ITEM_URL = "https://news.ycombinator.com/item?id={}"


def search_url(query: str, since_ts: int, limit: int) -> str:
    return ALGOLIA_URL + "?" + urlencode({
        "query": query, "tags": "story", "hitsPerPage": limit,
        "numericFilters": f"created_at_i>{since_ts}",
    })


def normalize_story(*, story_id, title, url, created, points, comments, author, ctx: dict,
                    retrieved_at: str, query: dict | None, text=None) -> dict | None:
    if not title or story_id is None:
        return None
    hn_url = ITEM_URL.format(story_id)
    submitted = to_iso(created)
    self_post = not url
    if self_post:
        source_type, source_name = "community", "Hacker News"
    else:
        source_type, org = classify_source(url, ctx)
        source_name = org or domain_of(url)
    c = make_candidate(
        provider=NAME, title=title, discovery_url=hn_url, original_url=url or hn_url,
        source_name=source_name, source_type=source_type, retrieved_at=retrieved_at,
        research_query=query["text"] if query else None, query_id=query["id"] if query else "hn:top",
        category=query.get("category") if query else None, description=text,
        author=author if self_post else None,
        published_at=submitted if self_post else None, first_seen_at=submitted,
        date_sources={"published_at": "hn_item_time", "first_seen_at": "hn_item_time"} if self_post
        else ({"first_seen_at": "hn_item_time"} if submitted else {}),
        date_confidence="high" if self_post and submitted else None,
        engagement_signals={"hn_points": points, "hn_comments": comments, "hn_discussion_url": hn_url,
                            "hn_submitted_at": submitted},
        freshness_class=query.get("freshness_class") if query else "recent_news",
        freshness_window_hours=query.get("window_hours") if query else None,
        freshness_reference="published_at" if self_post else "first_seen_at",
        extraction_status="not_attempted",
    )
    c["relevance_reason"] = (f"Returned by planned query {query['id']!r}: {query['text']}" if query
                             else "Hacker News front page story; relevance not yet reviewed")
    return c


async def run(client, plan: dict, ctx: dict, *, now) -> ProviderResult:
    result = ProviderResult(NAME)
    cfg = ctx["providers"][NAME]
    limit = int(cfg.get("max_items_per_query", 10))
    spec = plan.get("hacker_news") or {}
    cap = int(cfg.get("top_stories") or 0)
    top_n = min(int(spec["top_stories"]), cap) if spec.get("top_stories") is not None else cap

    async def search(q):
        since = int(now.timestamp() - q["window_hours"] * 3600)
        url = search_url(q["text"], since, limit)
        result.queries.append({"query_id": q["id"], "text": q["text"], "url": url})
        resp = await fetch(client, result, url, query_id=q["id"])
        if resp is None:
            return
        try:
            hits = json.loads(resp.content)["hits"]
        except (ValueError, KeyError, TypeError) as e:
            parse_error(result, url, q["id"], f"invalid Algolia response ({e})")
            return
        raw = [{k: h.get(k) for k in ("objectID", "title", "url", "created_at", "created_at_i", "points",
                                      "num_comments", "author")} | {"discussion_url": ITEM_URL.format(h.get("objectID"))}
               for h in hits]
        record_raw(result, url=url, query_id=q["id"], items=raw, status=resp.status)
        retrieved = iso(utcnow())
        for h in hits:
            c = normalize_story(story_id=h.get("objectID"), title=h.get("title"), url=h.get("url"),
                                created=h.get("created_at_i") or h.get("created_at"), points=h.get("points"),
                                comments=h.get("num_comments"), author=h.get("author"), ctx=ctx,
                                retrieved_at=retrieved, query=q, text=h.get("story_text"))
            if c:
                result.candidates.append(c)

    async def front_page():
        url = f"{API_URL}/topstories.json"
        result.queries.append({"query_id": "hn:top", "text": "Hacker News top stories", "url": url})
        resp = await fetch(client, result, url, query_id="hn:top")
        if resp is None:
            return
        try:
            ids = [int(i) for i in json.loads(resp.content)][:top_n]
        except (ValueError, TypeError) as e:
            parse_error(result, url, "hn:top", f"invalid topstories response ({e})")
            return

        async def item(story_id):
            item_url = f"{API_URL}/item/{story_id}.json"
            r = await fetch(client, result, item_url, query_id="hn:top")
            if r is None:
                return None
            try:
                data = json.loads(r.content)
            except ValueError:
                parse_error(result, item_url, "hn:top", "invalid item JSON")
                return None
            return data if isinstance(data, dict) else None

        items = [i for i in await asyncio.gather(*(item(i) for i in ids)) if i]
        raw = [{k: i.get(k) for k in ("id", "type", "title", "url", "time", "score", "descendants", "by")}
               | {"discussion_url": ITEM_URL.format(i.get("id"))} for i in items]
        record_raw(result, url=url, query_id="hn:top", items=raw, status=resp.status)
        retrieved = iso(utcnow())
        for i in items:
            if i.get("type") != "story" or i.get("dead") or i.get("deleted"):
                continue
            c = normalize_story(story_id=i.get("id"), title=i.get("title"), url=i.get("url"),
                                created=i.get("time"), points=i.get("score"), comments=i.get("descendants"),
                                author=i.get("by"), ctx=ctx, retrieved_at=retrieved, query=None,
                                text=i.get("text"))
            if c:
                result.candidates.append(c)

    tasks = [search(q) for q in planned_queries(plan, NAME)]
    if top_n > 0:
        tasks.append(front_page())
    await asyncio.gather(*tasks)
    return result.finish()
