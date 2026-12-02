"""Article metadata extraction (Trafilatura + BeautifulSoup) for research candidates.

Only content the site serves to an anonymous client is used: robots.txt is honoured, and
access-restricted, paywalled or challenge pages are recorded, never worked around. Fetched
HTML is untrusted data — only metadata fields and a short plain-text excerpt are kept.
Missing fields stay null; trafilatura's `filedate` (the fetch date) is never used.
"""

from __future__ import annotations

import asyncio
import json
import logging
import warnings
from datetime import timedelta
from urllib import robotparser
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from scripts.research.date_normalizer import parse_date, iso
from scripts.research.duplicate_detector import is_valid_url
from scripts.research.result_normalizer import clean_text
from scripts.utils.http_client import USER_AGENT, FetchError

warnings.filterwarnings("ignore", message="SOCKS support")
warnings.filterwarnings("ignore", module="trafilatura")
import trafilatura  # noqa: E402

PROVIDER = "article_extraction"
log = logging.getLogger("research.extraction")
PUBLISHED_META = ("article:published_time", "og:published_time", "datepublished", "pubdate", "publish-date",
                  "parsely-pub-date", "sailthru.date", "dc.date.issued", "dcterms.created", "date")
MODIFIED_META = ("article:modified_time", "og:updated_time", "datemodified", "last-modified", "dcterms.modified")
CHALLENGE_MARKERS = ("captcha", "cf-challenge", "just a moment...", "verify you are human", "access denied")
RESTRICTED_STATUSES = {401, 402, 403, 407, 451}
DATE_CONFLICT = timedelta(hours=48)
EXCERPT_CHARS = 600


def _meta_map(soup: BeautifulSoup) -> dict[str, str]:
    out = {}
    for m in soup.find_all("meta"):
        key = (m.get("property") or m.get("name") or m.get("itemprop") or "").strip().lower()
        if key and m.get("content") and key not in out:
            out[key] = m["content"].strip()
    for t in soup.find_all("time", attrs={"itemprop": True, "datetime": True}):
        out.setdefault(t["itemprop"].lower(), t["datetime"])
    return out


def _json_ld(soup: BeautifulSoup) -> dict:
    """First Article-like JSON-LD object, if any."""
    for s in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(s.string or "")
        except (ValueError, TypeError):
            continue
        stack = data if isinstance(data, list) else [data]
        while stack:
            obj = stack.pop(0)
            if isinstance(obj, dict):
                if "@graph" in obj and isinstance(obj["@graph"], list):
                    stack.extend(obj["@graph"])
                kind = obj.get("@type")
                kinds = kind if isinstance(kind, list) else [kind]
                if any(isinstance(k, str) and ("Article" in k or k in ("BlogPosting", "Report")) for k in kinds):
                    return obj
    return {}


def _name(value) -> str | None:
    if isinstance(value, list):
        names = [_name(v) for v in value]
        return ", ".join(n for n in names if n) or None
    if isinstance(value, dict):
        return value.get("name")
    return value if isinstance(value, str) else None


def extract_metadata(html: str, url: str, *, text_chars: int = EXCERPT_CHARS) -> dict:
    """Pure function: HTML -> metadata dict. Unavailable fields are None. `excerpt` is the
    main text, truncated to `text_chars`."""
    soup = BeautifulSoup(html, "html.parser")
    meta, ld = _meta_map(soup), _json_ld(soup)
    out = {k: None for k in ("title", "publisher", "author", "published_at", "published_source",
                             "updated_at", "canonical_url", "description", "excerpt", "paywalled")}

    for key in PUBLISHED_META:
        if meta.get(key) and parse_date(meta[key]):
            out["published_at"], out["published_source"] = iso(parse_date(meta[key])), f"article_meta:{key}"
            break
    if not out["published_at"] and parse_date(ld.get("datePublished")):
        out["published_at"], out["published_source"] = iso(parse_date(ld["datePublished"])), "article_json_ld"
    for key in MODIFIED_META:
        if meta.get(key) and parse_date(meta[key]):
            out["updated_at"] = iso(parse_date(meta[key]))
            break
    if not out["updated_at"] and parse_date(ld.get("dateModified")):
        out["updated_at"] = iso(parse_date(ld["dateModified"]))

    link = soup.find("link", rel="canonical", href=True)
    canonical = (link["href"] if link else None) or meta.get("og:url")
    out["canonical_url"] = canonical if is_valid_url(canonical) else None
    out["author"] = clean_text(_name(ld.get("author")) or meta.get("author") or meta.get("article:author"), 200)
    out["publisher"] = clean_text(_name(ld.get("publisher")) or meta.get("og:site_name"), 200)
    out["title"] = clean_text(ld.get("headline") or meta.get("og:title")
                              or (soup.title.string if soup.title else None), 300)
    out["description"] = clean_text(meta.get("description") or meta.get("og:description"))
    if ld.get("isAccessibleForFree") in (False, "False", "false"):
        out["paywalled"] = True

    try:
        doc = trafilatura.bare_extraction(html, url=url, with_metadata=True, include_comments=False)
    except Exception as e:  # trafilatura raises varied parser errors on hostile HTML
        log.info("trafilatura failed", extra={"url": url, "error": type(e).__name__})
        doc = None
    if doc is not None:
        d = doc.as_dict() if hasattr(doc, "as_dict") else doc
        out["title"] = out["title"] or clean_text(d.get("title"), 300)
        out["author"] = out["author"] or clean_text(d.get("author"), 200)
        # trafilatura's sitename falls back to the hostname, which is not a publisher name.
        out["description"] = out["description"] or clean_text(d.get("description"))
        if not out["published_at"] and parse_date(d.get("date")):
            out["published_at"], out["published_source"] = iso(parse_date(d["date"])), "trafilatura_heuristic"
        out["excerpt"] = clean_text(d.get("text"), text_chars)
    return out


class RobotsPolicy:
    """Per-host robots.txt cache. 4xx = no rules; unreachable/5xx = disallow (RFC 9309)."""

    def __init__(self, client, provider: str = PROVIDER):
        self.client, self.provider, self._cache, self._locks = client, provider, {}, {}

    async def _parser(self, url: str):
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        lock = self._locks.setdefault(origin, asyncio.Lock())
        async with lock:
            if origin not in self._cache:
                self._cache[origin] = await self._load(origin)
        return self._cache[origin]

    async def allowed(self, url: str) -> bool:
        parser = await self._parser(url)
        return True if parser is True else (False if parser is False
                                            else parser.can_fetch(USER_AGENT.split("/")[0], url))

    async def sitemaps(self, url: str) -> list[str]:
        """Sitemap URLs the site declares in robots.txt (empty when none or unreadable)."""
        parser = await self._parser(url)
        return list(parser.site_maps() or []) if not isinstance(parser, bool) else []

    async def _load(self, origin: str):
        try:
            resp = await self.client.get(f"{origin}/robots.txt", provider=self.provider)
        except FetchError as e:
            if e.kind == "http_error" and e.status and 400 <= e.status < 500:
                return True
            return False
        parser = robotparser.RobotFileParser()
        parser.parse(resp.text.splitlines())
        return parser


def apply_extraction(c: dict, meta: dict) -> None:
    """Merge extracted metadata into a candidate without overwriting provider data."""
    info = c["supporting_information"]
    if meta.get("excerpt"):
        info["excerpt"] = meta["excerpt"]
    if meta.get("paywalled"):
        info["paywalled"] = True
    for field in ("publisher", "title"):
        if meta.get(field):
            info[f"page_{field}"] = meta[field]
    if not c.get("canonical_url") and meta.get("canonical_url"):
        c["canonical_url"] = meta["canonical_url"]
    if not c.get("author") and meta.get("author"):
        c["author"] = meta["author"]
    if not c.get("description") and meta.get("description"):
        c["description"] = meta["description"]
    if not c.get("updated_at") and meta.get("updated_at"):
        c["updated_at"] = meta["updated_at"]
        c["date_sources"]["updated_at"] = "article_meta"

    extracted = meta.get("published_at")
    if not extracted:
        return
    if c.get("published_at") is None:
        c["published_at"] = extracted
        c["date_sources"]["published_at"] = meta["published_source"]
        c["date_confidence"] = "low" if meta["published_source"] == "trafilatura_heuristic" else "medium"
        c["date_flags"] = [f for f in c["date_flags"] if f != "missing_published_at"]
        c["freshness_reference"] = "published_at"
    else:
        a, b = parse_date(c["published_at"]), parse_date(extracted)
        if a and b and abs(a - b) > DATE_CONFLICT:
            info["extracted_published_at"] = extracted
            c["date_confidence"] = "low"
            if "date_conflict" not in c["date_flags"]:
                c["date_flags"].append("date_conflict")


def select_for_extraction(candidates: list[dict], limit: int) -> list[dict]:
    eligible = [c for c in candidates if c["extraction_status"] == "not_attempted"
                and is_valid_url(c.get("original_url"))]
    eligible.sort(key=lambda c: (c["published_at"] is not None, c["source_type"] != "official"))
    return eligible[:limit]


async def fetch_page(client, robots: RobotsPolicy, url: str, *, provider: str = PROVIDER,
                     text_chars: int = EXCERPT_CHARS) -> dict:
    """Fetch one page as an anonymous client and extract its metadata.

    Returns {"status", "notes", "meta", "final_url", "http_status"}. status is one of success,
    partial, failed, access_restricted, disallowed_by_robots, blocked_challenge,
    unsupported_content, or not_attempted (request budget exhausted). Restrictions are
    recorded, never worked around.
    """
    out = {"status": None, "notes": None, "meta": None, "final_url": None, "http_status": None}
    try:
        if not await robots.allowed(url):
            return {**out, "status": "disallowed_by_robots", "notes": "robots.txt disallows fetching"}
        resp = await client.get(url, provider=provider)
    except FetchError as e:
        if e.kind == "http_error" and e.status in RESTRICTED_STATUSES:
            return {**out, "status": "access_restricted", "notes": f"HTTP {e.status}; not bypassed",
                    "http_status": e.status}
        if e.kind == "budget_exhausted":
            return {**out, "status": "not_attempted", "notes": "request budget exhausted"}
        return {**out, "status": "failed", "notes": e.kind + (f" HTTP {e.status}" if e.status else ""),
                "http_status": e.status}
    out.update(final_url=resp.url if is_valid_url(resp.url) else url, http_status=resp.status)
    ctype = resp.headers.get("content-type", "")
    if "html" not in ctype and "xml" not in ctype:
        return {**out, "status": "unsupported_content", "notes": ctype.split(";")[0] or "unknown"}
    html = resp.text
    head = html[:5000].lower()
    if any(m in head for m in CHALLENGE_MARKERS) and len(html) < 50_000:
        return {**out, "status": "blocked_challenge", "notes": "challenge or CAPTCHA page; not bypassed"}
    meta = extract_metadata(html, resp.url, text_chars=text_chars)
    found = [k for k in ("published_at", "author", "canonical_url", "excerpt") if meta.get(k)]
    out.update(meta=meta, status="success" if meta.get("excerpt") and meta.get("published_at") else "partial",
               notes="found: " + (", ".join(found) or "nothing") + ("; paywalled" if meta.get("paywalled") else ""))
    return out


async def extract_one(client, robots: RobotsPolicy, c: dict) -> None:
    page = await fetch_page(client, robots, c["original_url"])
    c["extraction_status"], c["extraction_notes"] = page["status"], page["notes"]
    if page["meta"] is None:
        return
    if page["final_url"] != c["original_url"]:
        c["supporting_information"]["resolved_url"] = page["final_url"]
    apply_extraction(c, page["meta"])


async def extract_candidates(client, candidates: list[dict], limit: int) -> dict:
    chosen = select_for_extraction(candidates, limit)
    robots = RobotsPolicy(client)
    await asyncio.gather(*(extract_one(client, robots, c) for c in chosen))
    counts: dict[str, int] = {}
    for c in chosen:
        counts[c["extraction_status"]] = counts.get(c["extraction_status"], 0) + 1
    return {"attempted": len(chosen), "by_status": counts}
