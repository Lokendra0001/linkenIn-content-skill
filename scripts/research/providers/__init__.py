"""Research provider adapters.

Every adapter exposes `async def run(client, plan, ctx, *, now) -> ProviderResult`.
Adapters only fetch and normalize; they never decide relevance. Each request failure is
recorded on the result and never raised, so one failing source cannot stop the others.
"""

from __future__ import annotations

import logging

from scripts.research.date_normalizer import iso, utcnow
from scripts.research.result_normalizer import ProviderResult
from scripts.utils.http_client import FetchError, HttpClient, Response

log = logging.getLogger("research.providers")


async def fetch(client: HttpClient, result: ProviderResult, url: str, *, query_id: str | None = None,
                headers: dict | None = None, provider: str | None = None) -> Response | None:
    """GET a URL, recording failures on the result. Returns None on failure."""
    try:
        resp = await client.get(url, provider=provider or result.provider, headers=headers)
    except FetchError as e:
        result.errors.append({**e.to_dict(), "query_id": query_id})
        log.warning("fetch failed", extra={"provider": result.provider, "url": url, "kind": e.kind})
        return None
    return resp


def record_raw(result: ProviderResult, *, url: str, query_id: str | None, items: list,
               status: int | None = None, **extra) -> None:
    result.raw.append({"query_id": query_id, "url": url, "http_status": status,
                       "retrieved_at": iso(utcnow()), "items": items, **extra})


def parse_error(result: ProviderResult, url: str, query_id: str | None, message: str) -> None:
    result.errors.append({"kind": "parse_error", "message": message, "url": url, "status": None,
                          "query_id": query_id})


def entry_field(entry, key: str):
    """Read a feedparser entry field without feedparser's deprecated `published`→`updated`
    fallback, which would silently present an update time as a publication time."""
    return dict.get(entry, key)


def planned_queries(plan: dict, provider: str) -> list[dict]:
    """Queries assigned to a provider, with any provider-specific query text applied."""
    out = []
    for q in plan.get("queries", []):
        if provider in q.get("providers", []):
            text = (q.get("provider_text") or {}).get(provider) or q["text"]
            out.append({**q, "text": text})
    return out
