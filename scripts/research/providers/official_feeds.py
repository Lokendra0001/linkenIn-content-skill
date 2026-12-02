"""Official RSS / Atom feeds of the configured primary-source organizations.

Feed URLs come from the organization's `feed` setting when configured, otherwise they are
discovered from the page's <link rel="alternate"> tags or a few conventional feed paths.
Discovery results (including "no feed") are cached for `feed_discovery_cache_days`.
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import timedelta
from pathlib import Path
from urllib.parse import urljoin

import feedparser
from bs4 import BeautifulSoup

from scripts.research.date_normalizer import iso, parse_date, to_iso, utcnow
from scripts.research.providers import entry_field, fetch, parse_error, record_raw
from scripts.research.result_normalizer import ProviderResult, make_candidate
from scripts.utils.http_client import FetchError
from scripts.utils.run_paths import SKILL_ROOT, write_json

NAME = "official_feeds"
DEFAULT_CACHE_PATH = SKILL_ROOT / ".cache" / "feed-discovery.json"
FEED_TYPES = ("application/rss+xml", "application/atom+xml", "application/feed+xml")
PROBE_PATHS = ("rss.xml", "feed.xml", "feed/", "rss/")        # relative to the organization page
ORIGIN_PROBE_PATHS = ("/feed.xml", "/rss.xml")
log = logging.getLogger("research.official_feeds")


def feed_links(html: str, base_url: str) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for link in soup.find_all("link", href=True):
        rel = [r.lower() for r in (link.get("rel") or [])]
        if "alternate" in rel and (link.get("type") or "").lower() in FEED_TYPES:
            out.append(urljoin(base_url, link["href"]))
    # Comment feeds are not announcements.
    return [u for u in dict.fromkeys(out) if "comments" not in u.lower()]


def looks_like_feed(content: bytes) -> bool:
    parsed = feedparser.parse(content)
    return bool(parsed.entries) and parsed.version != ""


class DiscoveryCache:
    def __init__(self, path: Path, max_age_days: float):
        self.path, self.max_age = Path(path), timedelta(days=max_age_days)
        try:
            self.data = json.loads(self.path.read_text())
        except (OSError, ValueError):
            self.data = {}
        self.dirty = False

    def get(self, page_url: str, now):
        entry = self.data.get(page_url)
        checked = parse_date(entry.get("checked_at")) if entry else None
        if not entry or checked is None or now - checked > self.max_age:
            return None
        return entry

    def put(self, page_url: str, feed_url: str | None, now) -> None:
        self.data[page_url] = {"feed_url": feed_url, "checked_at": iso(now)}
        self.dirty = True

    def save(self) -> None:
        if self.dirty:
            write_json(self.path, self.data)


async def discover_feed(client, result: ProviderResult, page_url: str) -> str | None:
    """Return a validated feed URL for an organization page, or None when every candidate
    gave a definitive answer (HTTP error or non-feed content). Raises FetchError when the
    outcome is inconclusive (budget, timeout, network), so the caller does not cache it."""
    resp = await fetch(client, result, page_url, query_id="feed_discovery")
    if resp is None:
        raise FetchError("network", "organization page unavailable", url=page_url)
    if looks_like_feed(resp.content):
        return page_url
    candidates = feed_links(resp.text, resp.url)
    if not candidates:
        base = page_url if page_url.endswith("/") else page_url + "/"
        candidates = list(dict.fromkeys([urljoin(base, p) for p in PROBE_PATHS]
                                        + [urljoin(page_url, p) for p in ORIGIN_PROBE_PATHS]))
    inconclusive = None
    for url in candidates:
        try:
            r = await client.get(url, provider=result.provider)
        except FetchError as e:
            if e.kind != "http_error":
                inconclusive = e
            continue
        if looks_like_feed(r.content):
            return url
    if inconclusive is not None:
        raise FetchError(inconclusive.kind, "feed discovery inconclusive", url=page_url)
    return None


def parse_entries(content: bytes, *, org: dict, retrieved_at: str, limit: int, window_hours, feed_url: str,
                  freshness_class: str = "recent_news"):
    feed = feedparser.parse(content)
    if not feed.entries:
        raise ValueError("feed has no entries")

    def sort_key(e):
        dt = parse_date(entry_field(e, "published_parsed") or entry_field(e, "updated_parsed"))
        return dt.timestamp() if dt else float("-inf")

    entries = sorted(feed.entries, key=sort_key, reverse=True)[:limit]
    raw, candidates = [], []
    for e in entries:
        author = (entry_field(e, "author_detail") or {}).get("name") or entry_field(e, "author")
        if author and "@" in author:
            author = None                       # never store bare e-mail addresses
        raw.append({"title": e.get("title"), "link": e.get("link"), "published": entry_field(e, "published"),
                    "updated": entry_field(e, "updated"), "author": author})
        if not e.get("title") or not e.get("link"):
            continue
        published = to_iso(entry_field(e, "published_parsed") or entry_field(e, "published"))
        updated = to_iso(entry_field(e, "updated_parsed") or entry_field(e, "updated"))
        if updated == published:
            updated = None
        date_sources = {}
        if published:
            date_sources["published_at"] = "feed_published"
        if updated:
            date_sources["updated_at"] = "feed_updated"
        c = make_candidate(
            provider=NAME, title=e["title"], discovery_url=feed_url, original_url=e["link"],
            source_name=org["name"], source_type="official", retrieved_at=retrieved_at,
            query_id=f"feed:{org['name']}", description=e.get("summary"), author=author,
            published_at=published, updated_at=updated, date_sources=date_sources,
            date_confidence=None if published else ("low" if updated else None),
            freshness_class=freshness_class, freshness_window_hours=window_hours,
            freshness_reference="published_at" if published else ("updated_at" if updated else "published_at"),
        )
        c["relevance_reason"] = f"Official {org['name']} feed entry; relevance not yet reviewed"
        candidates.append(c)
    return raw, candidates


async def run(client, plan: dict, ctx: dict, *, now, cache_path: Path = DEFAULT_CACHE_PATH) -> ProviderResult:
    result = ProviderResult(NAME)
    cfg = ctx["providers"][NAME]
    spec = plan.get("official_feeds") or {}
    if spec.get("enabled") is False:
        result.skip_reason = "disabled_in_plan"
        return result.finish()
    wanted = spec.get("organizations")
    orgs = [o for o in ctx["organizations"] if not wanted or o["name"] in wanted]
    limit = int(cfg.get("max_entries_per_feed", 10))
    window = spec.get("window_hours")
    cache = DiscoveryCache(cache_path, float(cfg.get("feed_discovery_cache_days", 7)))
    no_feed = []

    async def one(org):
        page = org.get("url")
        feed_url = org.get("feed")
        if not feed_url and page:
            cached = cache.get(page, now)
            if cached is not None:
                feed_url = cached["feed_url"]
                if feed_url is None:
                    no_feed.append(org["name"])
                    return
            else:
                try:
                    feed_url = await discover_feed(client, result, page)
                except FetchError as e:     # transient: not cached, retried next run
                    if e.message == "feed discovery inconclusive":
                        result.warnings.append(f"feed discovery for {org['name']} inconclusive ({e.kind})")
                    return
                cache.put(page, feed_url, now)
                if feed_url is None:
                    no_feed.append(org["name"])
                    return
        if not feed_url:
            no_feed.append(org["name"])
            return
        result.queries.append({"query_id": f"feed:{org['name']}", "text": org["name"], "url": feed_url})
        resp = await fetch(client, result, feed_url, query_id=f"feed:{org['name']}")
        if resp is None:
            return
        try:
            raw, cands = parse_entries(resp.content, org=org, retrieved_at=iso(utcnow()), limit=limit,
                                       window_hours=window, feed_url=feed_url,
                                       freshness_class=spec.get("freshness_class", "recent_news"))
        except ValueError as e:
            parse_error(result, feed_url, f"feed:{org['name']}", str(e))
            return
        record_raw(result, url=feed_url, query_id=f"feed:{org['name']}", items=raw, status=resp.status,
                   organization=org["name"])
        result.candidates.extend(cands)

    await asyncio.gather(*(one(o) for o in orgs))
    cache.save()
    if no_feed:
        result.warnings.append("no RSS/Atom feed found for: " + ", ".join(sorted(no_feed)))
    return result.finish()
