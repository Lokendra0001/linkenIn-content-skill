"""Optional web search provider (off by default).

The script performs no web search itself. Results come from an external searcher — Claude's
own web search tool during a manual run, or a future self-hosted SearXNG instance — saved as
JSON and passed with `--web-search-results`:

    {"searcher": "claude_web_search",
     "results": [{"query_id": "q03", "query": "...", "title": "...", "url": "https://...",
                  "snippet": "...", "published_at": "2026-11-29T10:00:00Z" | null,
                  "source_name": "..." | null}]}

Every result must carry the URL the searcher actually returned. Dates are kept only when
the searcher reported them and are marked low confidence.
"""

from __future__ import annotations

import json
from pathlib import Path

from scripts.research.date_normalizer import iso, to_iso, utcnow
from scripts.research.duplicate_detector import is_valid_url
from scripts.research.providers import record_raw
from scripts.research.result_normalizer import ProviderResult, classify_source, domain_of, make_candidate

NAME = "web_search"


def load_input(path: Path) -> dict:
    data = json.loads(Path(path).read_text())
    if not isinstance(data, dict) or not isinstance(data.get("results"), list):
        raise ValueError("web search input must be an object with a 'results' list")
    return data


async def run(client, plan: dict, ctx: dict, *, now, input_path: Path | None = None) -> ProviderResult:
    result = ProviderResult(NAME)
    if input_path is None:
        result.skip_reason = "no_input_supplied"
        return result.finish()
    try:
        data = load_input(input_path)
    except (OSError, ValueError) as e:
        result.errors.append({"kind": "parse_error", "message": str(e), "url": None, "status": None,
                              "query_id": None})
        return result.finish()
    queries = {q["id"]: q for q in plan.get("queries", [])}
    searcher = str(data.get("searcher") or "unspecified")
    retrieved = iso(utcnow())
    items = data["results"]
    record_raw(result, url=f"input:{Path(input_path).name}", query_id=None, items=items, searcher=searcher)
    seen_queries = set()
    for r in items:
        if not isinstance(r, dict) or not r.get("title") or not is_valid_url(r.get("url")):
            result.warnings.append(f"skipped malformed web search result: {str(r)[:120]}")
            continue
        q = queries.get(r.get("query_id")) or {}
        qid = r.get("query_id") or "web"
        if qid not in seen_queries:
            seen_queries.add(qid)
            result.queries.append({"query_id": qid, "text": r.get("query") or q.get("text"), "url": None})
        published = to_iso(r.get("published_at"))
        source_type, org = classify_source(r["url"], ctx, default="web_search")
        c = make_candidate(
            provider=NAME, title=r["title"], discovery_url=r["url"], original_url=r["url"],
            source_name=r.get("source_name") or org or domain_of(r["url"]), source_type=source_type,
            retrieved_at=retrieved, research_query=r.get("query") or q.get("text"), query_id=qid,
            category=q.get("category"), description=r.get("snippet"), published_at=published,
            date_sources={"published_at": f"web_search:{searcher}"} if published else {},
            date_confidence="low" if published else None,
            freshness_class=q.get("freshness_class"), freshness_window_hours=q.get("window_hours"),
        )
        c["relevance_reason"] = f"Web search result ({searcher}) for: {c['research_query']}"
        result.candidates.append(c)
    return result.finish()
