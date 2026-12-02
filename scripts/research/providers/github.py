"""GitHub REST API: releases of watched repositories and newly created repositories.

Works unauthenticated (60 core requests/hour, 10 search requests/minute per IP). When the
configured token environment variable is set, it is sent as a bearer token; it is never
logged or written to outputs.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
from datetime import timedelta
from urllib.parse import quote, urlencode

from scripts.research.date_normalizer import iso, to_iso, utcnow
from scripts.research.providers import fetch, parse_error, planned_queries, record_raw
from scripts.research.result_normalizer import ProviderResult, make_candidate

NAME = "github"
API = "https://api.github.com"
REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


def headers(token: str | None) -> dict:
    h = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    if token:
        h["Authorization"] = f"Bearer {token}"
    return h


def releases_url(repo: str, per_page: int = 5) -> str:
    return f"{API}/repos/{quote(repo, safe='/')}/releases?per_page={per_page}"


def search_url(query: str, since_date: str, min_stars: int, per_page: int) -> str:
    q = f"{query} created:>={since_date} stars:>={min_stars}"
    return f"{API}/search/repositories?" + urlencode({"q": q, "sort": "stars", "order": "desc",
                                                      "per_page": per_page})


def normalize_release(rel: dict, *, repo: str, retrieved_at: str, window_hours, watched: bool,
                      freshness_class: str = "recent_news") -> dict | None:
    if rel.get("draft") or not rel.get("html_url"):
        return None
    published = to_iso(rel.get("published_at"))
    name = rel.get("name") or rel.get("tag_name")
    c = make_candidate(
        provider=NAME, title=f"{repo} {name}" if name and repo not in name else (name or repo),
        discovery_url=releases_url(repo), original_url=rel["html_url"], source_name=repo,
        source_type="official" if watched else "code_repository", retrieved_at=retrieved_at,
        query_id=f"releases:{repo}", description=rel.get("body"), author=None,
        published_at=published, event_at=published,
        date_sources={"published_at": "github_release_published_at",
                      "event_at": "github_release_published_at"} if published else {},
        date_confidence="high" if published else None,
        supporting_information={"tag_name": rel.get("tag_name"), "prerelease": bool(rel.get("prerelease"))},
        freshness_class=freshness_class, freshness_window_hours=window_hours,
        extraction_status="not_needed_api_metadata",
    )
    c["relevance_reason"] = f"Release of watched repository {repo}"
    return c


def normalize_repo(repo: dict, *, query: dict, retrieved_at: str, discovery_url: str) -> dict | None:
    if not repo.get("html_url") or not repo.get("full_name"):
        return None
    created = to_iso(repo.get("created_at"))
    c = make_candidate(
        provider=NAME, title=repo["full_name"], discovery_url=discovery_url, original_url=repo["html_url"],
        source_name="GitHub", source_type="code_repository", retrieved_at=retrieved_at,
        research_query=query["text"], query_id=query["id"], category=query.get("category"),
        description=repo.get("description"), published_at=created, event_at=created,
        updated_at=to_iso(repo.get("pushed_at")),
        date_sources={"published_at": "github_repo_created_at", "event_at": "github_repo_created_at",
                      "updated_at": "github_repo_pushed_at"} if created else {},
        date_confidence="high" if created else None,
        engagement_signals={"github_stars": repo.get("stargazers_count"), "github_forks": repo.get("forks_count")},
        supporting_information={"language": repo.get("language"), "topics": repo.get("topics") or [],
                                "license": (repo.get("license") or {}).get("spdx_id")},
        freshness_class=query.get("freshness_class"), freshness_window_hours=query.get("window_hours"),
        extraction_status="not_needed_api_metadata",
    )
    c["relevance_reason"] = f"New repository matching planned query {query['id']!r}: {query['text']}"
    return c


def _rate(resp) -> dict:
    return {"rate_limit_remaining": resp.headers.get("x-ratelimit-remaining"),
            "rate_limit_resource": resp.headers.get("x-ratelimit-resource")}


async def run(client, plan: dict, ctx: dict, *, now) -> ProviderResult:
    result = ProviderResult(NAME)
    cfg = ctx["providers"][NAME]
    token = os.environ.get(cfg.get("token_env") or "GITHUB_TOKEN") or None
    hdrs = headers(token)
    spec = plan.get("github") or {}
    per_page = int(cfg.get("max_items_per_query", 10))
    min_stars = int(spec.get("min_stars", cfg.get("min_stars_for_new_repositories", 20)))
    repos = list(dict.fromkeys((cfg.get("release_repositories") or []) + (spec.get("release_repositories") or [])))
    bad = [r for r in repos if not REPO_RE.match(r)]
    if bad:
        result.warnings.append(f"ignored invalid repository names: {bad}")
    repos = [r for r in repos if r not in bad]
    watched = set(repos)
    release_window = spec.get("release_window_hours")

    queries = planned_queries(plan, NAME)
    search_cap = None if token else int(cfg.get("max_search_requests_unauthenticated", 8))
    if search_cap is not None and len(queries) > search_cap:
        result.warnings.append(f"unauthenticated: limited repository searches to {search_cap} of {len(queries)}")
        queries = queries[:search_cap]

    async def releases(repo):
        url = releases_url(repo)
        result.queries.append({"query_id": f"releases:{repo}", "text": repo, "url": url})
        resp = await fetch(client, result, url, query_id=f"releases:{repo}", headers=hdrs)
        if resp is None:
            return
        try:
            data = json.loads(resp.content)
            assert isinstance(data, list)
        except (ValueError, AssertionError):
            parse_error(result, url, f"releases:{repo}", "invalid releases response")
            return
        raw = [{k: r.get(k) for k in ("id", "name", "tag_name", "html_url", "published_at", "draft", "prerelease")}
               for r in data]
        record_raw(result, url=url, query_id=f"releases:{repo}", items=raw, status=resp.status, **_rate(resp))
        retrieved = iso(utcnow())
        for rel in data:
            c = normalize_release(rel, repo=repo, retrieved_at=retrieved, window_hours=release_window,
                                  watched=repo in watched,
                                  freshness_class=spec.get("freshness_class", "recent_news"))
            if c:
                result.candidates.append(c)

    async def search(q):
        since = (now - timedelta(hours=q["window_hours"])).date().isoformat()
        url = search_url(q["text"], since, min_stars, per_page)
        result.queries.append({"query_id": q["id"], "text": q["text"], "url": url})
        resp = await fetch(client, result, url, query_id=q["id"], headers=hdrs)
        if resp is None:
            return
        try:
            items = json.loads(resp.content)["items"]
        except (ValueError, KeyError, TypeError):
            parse_error(result, url, q["id"], "invalid search response")
            return
        raw = [{k: r.get(k) for k in ("full_name", "html_url", "description", "created_at", "pushed_at",
                                      "stargazers_count")} for r in items]
        record_raw(result, url=url, query_id=q["id"], items=raw, status=resp.status, **_rate(resp))
        retrieved = iso(utcnow())
        for repo in items:
            c = normalize_repo(repo, query=q, retrieved_at=retrieved, discovery_url=url)
            if c:
                result.candidates.append(c)

    # Searches run sequentially: the search API's secondary limits penalise bursts.
    await asyncio.gather(*(releases(r) for r in repos))
    for q in queries:
        await search(q)
    return result.finish()

