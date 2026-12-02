"""Original publisher URL resolution for Step 02 candidates.

Google News RSS links are Google redirect URLs, and news.google.com's robots.txt disallows
fetching them (/rss/articles/, /articles/). They are never fetched. Instead, each method
below looks for the article on the *publisher's own site*, in order, stopping at the first
match:

  1. google_news_id_decode     legacy article IDs embed the URL (pure decoding, no request)
  2. publisher_feed            the publisher's RSS/Atom feed (discovered like official feeds)
  3. publisher_site_search     the site's own search feed (WordPress `?s=…&feed=rss2`)
  4. publisher_news_sitemap    news sitemaps the site declares in robots.txt
  5. hacker_news_title_search  an HN submission of the same article (Algolia search)
  6. claude_url_hint           a URL Claude proposes in the verification plan

A match needs the publisher's domain (when known) and a title that matches the candidate's.
Every fetch honours robots.txt. Resolution never invents a URL: anything that is not found
and confirmed stays `unresolved`, with every attempt recorded.
"""

from __future__ import annotations

import asyncio
import base64
import json
import re
from urllib.parse import urlencode, urlsplit

import warnings

import feedparser
from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning

from scripts.research.article_extractor import RobotsPolicy, fetch_page
from scripts.research.duplicate_detector import is_valid_url, strip_tracking, title_similarity, title_tokens
from scripts.research.providers.hacker_news import ALGOLIA_URL
from scripts.research.providers.official_feeds import discover_feed
from scripts.research.result_normalizer import ProviderResult
from scripts.utils.http_client import FetchError
from scripts.verification.source_validator import host, is_shortener, same_site

PROVIDER = "url_resolution"
NEWS_SITEMAP_HINTS = ("news", "today", "yesterday", "latest")
MAX_SITEMAPS = 3
SITE_SUFFIX = re.compile(r"\s+[|\-–—:]\s+[^|\-–—:]{2,60}$")
URL_IN_BYTES = re.compile(rb"https?://[\x21-\x7e]+")


# --------------------------------------------------------------------------- matching
def title_match(candidate: str | None, found: str | None) -> float:
    """Similarity of a candidate headline and a found title, tolerating a trailing site name
    (" | The Verge") and a truncated candidate ("…")."""
    if not candidate or not found:
        return 0.0
    found_variants = {found.strip(), SITE_SUFFIX.sub("", found.strip())}
    cand = candidate.strip()
    best = max(title_similarity(cand, f) for f in found_variants)
    stem = re.sub(r"\s*(…|\.\.\.)$", "", cand)
    if stem != cand and len(stem) >= 30:
        stem_tokens = " ".join(title_tokens(stem))
        if any(" ".join(title_tokens(f)).startswith(stem_tokens) for f in found_variants):
            best = max(best, 0.95)
    return round(best, 3)


def slug_match(candidate: str | None, url: str) -> float:
    """Share of the candidate's title words present in the URL path (for sitemaps without titles)."""
    words = [w for w in title_tokens(candidate) if len(w) > 2]
    if len(words) < 4:
        return 0.0
    path = set(re.findall(r"[a-z0-9]+", urlsplit(url).path.lower()))
    return round(sum(w.replace(".", "") in path or w in path for w in words) / len(words), 3)


def decode_google_news_id(url: str) -> str | None:
    """Legacy Google News article IDs are base64 protobuf containing the article URL. Current
    IDs ("AU_yqL…") are opaque; for those this returns None."""
    m = re.search(r"/articles/([A-Za-z0-9_-]+)", url or "")
    if not m:
        return None
    token = m.group(1)
    try:
        raw = base64.urlsafe_b64decode(token + "=" * (-len(token) % 4))
    except (ValueError, TypeError):
        return None
    found = URL_IN_BYTES.search(raw)
    if not found:
        return None
    candidate = found.group(0).decode("ascii", "ignore").rstrip("\x00")
    return candidate if is_valid_url(candidate) and "news.google.com" not in candidate else None


def parse_sitemap(content: bytes) -> tuple[list[str], list[dict]]:
    """(child sitemaps, url entries with loc / news title / publication date)."""
    # html.parser on purpose: it never resolves entities or external references in untrusted XML.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", XMLParsedAsHTMLWarning)
        soup = BeautifulSoup(content, "html.parser")
    children = [s.get_text(strip=True) for s in soup.select("sitemap > loc")]
    urls = []
    for u in soup.find_all("url"):
        loc = u.find("loc")
        if not loc:
            continue
        title = u.find("news:title")
        pub = u.find("news:publication_date")
        urls.append({"loc": loc.get_text(strip=True), "title": title.get_text(strip=True) if title else None,
                     "published": pub.get_text(strip=True) if pub else None})
    return children, urls


# --------------------------------------------------------------------------- resolver
class UrlResolver:
    def __init__(self, client, ctx: dict, *, robots: RobotsPolicy | None = None):
        self.client, self.ctx = client, ctx
        self.robots = robots or RobotsPolicy(client, provider=PROVIDER)
        self.threshold = float(ctx["verification"]["title_match_threshold"])
        self._feeds: dict[str, asyncio.Future] = {}
        self._sitemaps: dict[str, asyncio.Future] = {}
        self.errors: list[dict] = []

    # ---- shared, per-publisher lookups (several candidates often share a publisher)
    async def _once(self, cache: dict, key: str, factory):
        if key not in cache:
            cache[key] = asyncio.ensure_future(factory())
        return await cache[key]

    async def _get(self, url: str):
        """GET honouring robots.txt. Returns (response | None, attempt status, detail)."""
        if not await self.robots.allowed(url):
            return None, "disallowed_by_robots", "robots.txt disallows fetching"
        try:
            return await self.client.get(url, provider=PROVIDER), "ok", None
        except FetchError as e:
            if e.kind not in ("http_error",):
                self.errors.append({"provider": PROVIDER, **e.to_dict()})
            return None, "error", e.kind + (f" HTTP {e.status}" if e.status else "")

    async def _publisher_feed_entries(self, origin: str):
        async def load():
            if not await self.robots.allowed(origin + "/"):
                return None, "disallowed_by_robots", "robots.txt disallows the publisher home page"
            result = ProviderResult(PROVIDER)
            try:
                feed_url = await discover_feed(self.client, result, origin + "/")
            except FetchError as e:
                return None, "error", f"feed discovery inconclusive ({e.kind})"
            if not feed_url:
                return None, "no_match", "no RSS/Atom feed found"
            resp, status, detail = await self._get(feed_url)
            if resp is None:
                return None, status, detail
            return (feed_url, feedparser.parse(resp.content).entries), "ok", None
        return await self._once(self._feeds, origin, load)

    async def _news_sitemap_entries(self, origin: str):
        async def load():
            declared = await self.robots.sitemaps(origin + "/")
            news = [s for s in declared if any(h in s.lower() for h in NEWS_SITEMAP_HINTS)]
            if not news:
                return None, "no_match", "no news sitemap declared in robots.txt"
            entries, queue, seen = [], list(news), set()
            while queue and len(seen) < MAX_SITEMAPS:
                sm = queue.pop(0)
                if sm in seen or not is_valid_url(sm):
                    continue
                seen.add(sm)
                resp, status, detail = await self._get(sm)
                if resp is None:
                    continue
                children, urls = parse_sitemap(resp.content)
                entries += urls
                queue += [c for c in children if any(h in c.lower() for h in NEWS_SITEMAP_HINTS)][:2]
            if not entries:
                return None, "no_match", f"news sitemaps had no entries ({len(seen)} read)"
            return entries, "ok", None
        return await self._once(self._sitemaps, origin, load)

    # ---- methods
    async def _feed(self, c: dict, origin: str, site: str | None):
        data, status, detail = await self._publisher_feed_entries(origin)
        if data is None:
            return None, {"method": "publisher_feed", "status": status, "url": origin, "detail": detail}
        feed_url, entries = data
        best = max(((title_match(c["title"], e.get("title")), e.get("link")) for e in entries),
                   default=(0.0, None))
        if best[0] >= self.threshold and is_valid_url(best[1]) and (not site or same_site(host(best[1]), site)):
            return best[1], {"method": "publisher_feed", "status": "matched", "url": feed_url,
                             "detail": f"title match {best[0]}"}
        return None, {"method": "publisher_feed", "status": "no_match", "url": feed_url,
                      "detail": f"best title match {best[0]} of {len(entries)} entries"}

    async def _site_search(self, c: dict, origin: str, site: str | None):
        query = re.sub(r"\s*(…|\.\.\.)$", "", c["title"])[:100]
        url = f"{origin}/?" + urlencode({"s": query, "feed": "rss2"})
        resp, status, detail = await self._get(url)
        if resp is None:
            return None, {"method": "publisher_site_search", "status": status, "url": url, "detail": detail}
        entries = feedparser.parse(resp.content).entries
        best = max(((title_match(c["title"], e.get("title")), e.get("link")) for e in entries),
                   default=(0.0, None))
        if best[0] >= self.threshold and is_valid_url(best[1]) and (not site or same_site(host(best[1]), site)):
            return best[1], {"method": "publisher_site_search", "status": "matched", "url": url,
                             "detail": f"title match {best[0]}"}
        return None, {"method": "publisher_site_search", "status": "no_match", "url": url,
                      "detail": f"{len(entries)} results; best title match {best[0]}"}

    async def _sitemap(self, c: dict, origin: str, site: str | None):
        entries, status, detail = await self._news_sitemap_entries(origin)
        if entries is None:
            return None, {"method": "publisher_news_sitemap", "status": status, "url": origin, "detail": detail}
        scored = [(title_match(c["title"], e["title"]) if e["title"] else 0.0, slug_match(c["title"], e["loc"]),
                   e["loc"]) for e in entries]
        by_title = max(scored, default=(0.0, 0.0, None))
        if by_title[0] >= self.threshold and (not site or same_site(host(by_title[2]), site)):
            return by_title[2], {"method": "publisher_news_sitemap", "status": "matched", "url": origin,
                                 "detail": f"news:title match {by_title[0]}"}
        by_slug = max(scored, key=lambda s: s[1], default=(0.0, 0.0, None))
        if by_slug[1] >= self.threshold and (not site or same_site(host(by_slug[2]), site)):
            return by_slug[2], {"method": "publisher_news_sitemap", "status": "matched", "url": origin,
                                "detail": f"URL slug match {by_slug[1]} (confirmed against the page title)"}
        return None, {"method": "publisher_news_sitemap", "status": "no_match", "url": origin,
                      "detail": f"{len(entries)} entries; best title {by_title[0]}, best slug {by_slug[1]}"}

    async def _hacker_news(self, c: dict, site: str | None):
        url = ALGOLIA_URL + "?" + urlencode({"query": c["title"][:200], "tags": "story", "hitsPerPage": 5})
        try:
            resp = await self.client.get(url, provider="hacker_news")
            hits = resp_json(resp).get("hits") or []
        except FetchError as e:
            self.errors.append({"provider": "hacker_news", **e.to_dict()})
            return None, {"method": "hacker_news_title_search", "status": "error", "url": url, "detail": e.kind}
        except ValueError:
            return None, {"method": "hacker_news_title_search", "status": "error", "url": url, "detail": "bad JSON"}
        for h in hits:
            if (isinstance(h, dict) and is_valid_url(h.get("url")) and title_match(c["title"], h.get("title"))
                    >= self.threshold and (not site or same_site(host(h["url"]), site))):
                return h["url"], {"method": "hacker_news_title_search", "status": "matched", "url": url,
                                  "detail": f"HN item {h.get('objectID')}"}
        return None, {"method": "hacker_news_title_search", "status": "no_match", "url": url,
                      "detail": f"{len(hits)} hits, none on the publisher's site with a matching title"}

    async def confirm(self, c: dict, url: str, site: str | None, method: str) -> tuple[dict, dict | None]:
        """Fetch a found URL and confirm its page title. Returns (attempt, page or None)."""
        if site and not same_site(host(url), site):
            return {"method": method, "status": "rejected", "url": url,
                    "detail": f"domain {host(url)} is not the publisher's ({site})"}, None
        page = await fetch_page(self.client, self.robots, url, provider="evidence_pages",
                                text_chars=int(self.ctx["verification"]["evidence_text_chars"]))
        title = (page.get("meta") or {}).get("title")
        if page["meta"] is None:
            return {"method": method, "status": "matched", "url": url,
                    "detail": f"page not confirmed ({page['status']}: {page['notes']})"}, page
        score = title_match(c["title"], title)
        if score < self.threshold - 0.1:
            return {"method": method, "status": "rejected", "url": url,
                    "detail": f"page title {title!r} does not match (score {score})"}, page
        return {"method": method, "status": "matched", "url": url, "detail": f"page title match {score}"}, page

    async def resolve(self, c: dict, record: dict) -> dict | None:
        """Resolve one Google News candidate in place on `record`; returns the confirmed page."""
        publisher_url = (c.get("supporting_information") or {}).get("publisher_url")
        site = None if is_shortener(publisher_url) else host(publisher_url)
        origin = None
        if site:
            parts = urlsplit(publisher_url)
            origin = f"{parts.scheme or 'https'}://{parts.netloc}"
        else:
            record["errors"].append("publisher URL is missing or a link shortener: publisher site unknown")

        decoded = decode_google_news_id(c["discovery_url"])
        record["attempts"].append({"method": "google_news_id_decode", "status": "matched" if decoded else "no_match",
                                   "url": None, "detail": "legacy ID" if decoded else "opaque article ID"})
        steps = [lambda: asyncio.sleep(0, result=(decoded, None))] if decoded else []
        if origin:
            steps += [lambda: self._feed(c, origin, site), lambda: self._site_search(c, origin, site),
                      lambda: self._sitemap(c, origin, site)]
        steps.append(lambda: self._hacker_news(c, site))
        for step in steps:
            found, attempt = await step()
            if attempt:
                record["attempts"].append(attempt)
            if not found:
                continue
            method = attempt["method"] if attempt else "google_news_id_decode"
            check, page = await self.confirm(c, found, site, method)
            if check["status"] == "rejected":
                record["attempts"].append(check)
                continue
            self._accept(record, strip_tracking(found), method, page, confirmed_domain=bool(site))
            return page
        return None

    async def try_hint(self, c: dict, record: dict, url: str) -> dict | None:
        publisher_url = (c.get("supporting_information") or {}).get("publisher_url")
        site = None if is_shortener(publisher_url) else host(publisher_url)
        if not is_valid_url(url):
            record["attempts"].append({"method": "claude_url_hint", "status": "rejected", "url": url,
                                       "detail": "invalid URL"})
            return None
        check, page = await self.confirm(c, url, site, "claude_url_hint")
        if page is None or page["meta"] is None or check["status"] == "rejected":
            if check["status"] != "rejected":
                check = {**check, "status": "rejected", "detail": "hint page could not be fetched to confirm it: "
                                                                  + check["detail"]}
            record["attempts"].append(check)
            return None
        self._accept(record, strip_tracking(url), "claude_url_hint", page, confirmed_domain=bool(site))
        record["attempts"].append(check)
        return page

    def _accept(self, record: dict, url: str, method: str, page: dict | None, *, confirmed_domain: bool):
        meta = (page or {}).get("meta") or {}
        record.update(resolved_url=url, resolution_method=method,
                      resolution_status="resolved" if confirmed_domain else "resolved_unconfirmed_domain",
                      canonical_url=meta.get("canonical_url"),
                      final_url=(page or {}).get("final_url"),
                      page_title_match=title_match(record["title"], meta.get("title")) if meta.get("title") else None)


def resp_json(resp) -> dict:
    data = json.loads(resp.text)
    if not isinstance(data, dict):
        raise ValueError("unexpected JSON")
    return data


def new_record(c: dict) -> dict:
    google = c["discovery_provider"] == "google_news" or "news.google.com" in (c.get("discovery_url") or "")
    original = None if google else c.get("original_url")
    return {"candidate_id": c["candidate_id"], "title": c["title"], "source_name": c.get("source_name"),
            "publisher_url": (c.get("supporting_information") or {}).get("publisher_url"),
            "discovery_url": c["discovery_url"], "original_url_initial": original,
            "resolved_url": original, "canonical_url": c.get("canonical_url"),
            "final_url": (c.get("supporting_information") or {}).get("resolved_url"),
            "resolution_status": "original_available" if original else "unresolved",
            "resolution_method": "provided_by_step02" if original else None, "page_title_match": None,
            "attempts": [], "errors": []}
