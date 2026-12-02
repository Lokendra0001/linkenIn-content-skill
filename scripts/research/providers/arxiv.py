"""arXiv API (research publications). Requests are sequential and spaced per arXiv etiquette.

`published` is the first version's submission date; `updated` is the latest revision. A
recent revision of an old paper is not new research, so freshness uses `published`.
"""

from __future__ import annotations

import asyncio
import re
from urllib.parse import urlencode

import feedparser

from scripts.research.date_normalizer import iso, to_iso, utcnow
from scripts.research.providers import entry_field, fetch, parse_error, planned_queries, record_raw
from scripts.research.result_normalizer import ProviderResult, make_candidate

NAME = "research_publications"
API = "https://export.arxiv.org/api/query"


def build_url(query: str, limit: int) -> str:
    terms = [t for t in re.findall(r"[A-Za-z0-9][A-Za-z0-9.+-]*", query)][:8]
    search = " AND ".join(f"all:{t}" for t in terms) or "all:*"
    return API + "?" + urlencode({"search_query": search, "sortBy": "submittedDate",
                                  "sortOrder": "descending", "max_results": limit})


def parse_feed(content: bytes, *, query: dict, retrieved_at: str, discovery_url: str):
    feed = feedparser.parse(content)
    if feed.bozo and not feed.entries:
        raise ValueError("unparseable arXiv response")
    raw, candidates = [], []
    for e in feed.entries:
        link = next((l.get("href") for l in e.get("links", []) if l.get("rel") == "alternate"), None) or e.get("id")
        raw.append({"id": e.get("id"), "link": link, "title": e.get("title"),
                    "published": entry_field(e, "published"), "updated": entry_field(e, "updated")})
        if not e.get("title") or not link:
            continue
        published = to_iso(entry_field(e, "published_parsed") or entry_field(e, "published"))
        updated = to_iso(entry_field(e, "updated_parsed") or entry_field(e, "updated"))
        authors = [a.get("name") for a in e.get("authors", []) if a.get("name")]
        c = make_candidate(
            provider=NAME, title=e["title"], discovery_url=discovery_url, original_url=link,
            source_name="arXiv", source_type="research", retrieved_at=retrieved_at,
            research_query=query["text"], query_id=query["id"], category=query.get("category"),
            description=e.get("summary"), author=", ".join(authors[:5]) + (" et al." if len(authors) > 5 else "")
            if authors else None,
            published_at=published, updated_at=updated if updated != published else None,
            date_sources={k: v for k, v in (("published_at", "arxiv_published" if published else None),
                                            ("updated_at", "arxiv_updated" if updated and updated != published
                                             else None)) if v},
            date_confidence="high" if published else None,
            supporting_information={"categories": [t.get("term") for t in e.get("tags", []) if t.get("term")]},
            freshness_class=query.get("freshness_class"), freshness_window_hours=query.get("window_hours"),
            extraction_status="not_needed_api_metadata",
        )
        c["relevance_reason"] = f"Paper returned by planned query {query['id']!r}: {query['text']}"
        candidates.append(c)
    return raw, candidates


async def run(client, plan: dict, ctx: dict, *, now, sleep=asyncio.sleep) -> ProviderResult:
    result = ProviderResult(NAME)
    cfg = ctx["providers"][NAME]
    gap = float(cfg.get("min_seconds_between_requests", 3))
    limit = int(cfg.get("max_items_per_query", 10))
    for i, q in enumerate(planned_queries(plan, NAME)):
        if i:
            await sleep(gap)
        url = build_url(q["text"], limit)
        result.queries.append({"query_id": q["id"], "text": q["text"], "url": url})
        resp = await fetch(client, result, url, query_id=q["id"])
        if resp is None:
            continue
        try:
            raw, cands = parse_feed(resp.content, query=q, retrieved_at=iso(utcnow()), discovery_url=url)
        except ValueError as e:
            parse_error(result, url, q["id"], str(e))
            continue
        record_raw(result, url=url, query_id=q["id"], items=raw, status=resp.status)
        result.candidates.extend(cands)
    return result.finish()
