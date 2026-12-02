"""Common candidate record and provider result containers."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

SCHEMA_VERSION = "1.0"
SOURCE_TYPES = ("official", "research", "code_repository", "news_publisher", "aggregator",
                "web_search", "other", "community")
# Lower = preferred representative when duplicates are merged.
SOURCE_PRIORITY = {t: i for i, t in enumerate(SOURCE_TYPES)}


@dataclass
class ProviderResult:
    provider: str
    status: str = "skipped"          # success | partial | failed | skipped
    queries: list[dict] = field(default_factory=list)
    raw: list[dict] = field(default_factory=list)
    candidates: list[dict] = field(default_factory=list)
    errors: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    skip_reason: str | None = None

    def finish(self) -> "ProviderResult":
        """raw holds successful requests, errors holds failed ones."""
        if self.skip_reason:
            self.status = "skipped"
        elif not self.raw and not self.errors:
            self.status, self.skip_reason = "skipped", "no_requests_planned"
        elif not self.errors:
            self.status = "success"
        elif self.raw:
            self.status = "partial"
        else:
            self.status = "failed"
        return self

    def summary(self) -> dict:
        return {
            "provider": self.provider,
            "status": self.status,
            "skip_reason": self.skip_reason,
            "queries_executed": len(self.queries),
            "raw_items": sum(len(r.get("items", [])) for r in self.raw),
            "candidates": len(self.candidates),
            "errors": self.errors,
            "warnings": self.warnings,
        }


def clean_text(value, limit: int = 500) -> str | None:
    if not value:
        return None
    text = BeautifulSoup(str(value), "html.parser").get_text(" ") if "<" in str(value) else str(value)
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return None
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def candidate_id(provider: str, key: str) -> str:
    return "c-" + hashlib.sha1(f"{provider}|{key}".encode()).hexdigest()[:12]


def domain_of(url) -> str | None:
    try:
        host = (urlsplit(url).hostname or "").lower() if url else ""
    except ValueError:
        return None
    return (host[4:] if host.startswith("www.") else host) or None


def _host_matches(host: str, url: str) -> bool:
    d = domain_of(url)
    return bool(d) and (host == d or host.endswith("." + d))


def classify_source(url, ctx: dict, default: str = "other") -> tuple[str, str | None]:
    """(source_type, organization name) for a URL, using the configured source tiers."""
    host = domain_of(url)
    if not host:
        return default, None
    for org in ctx.get("organizations", []):
        if org.get("url") and _host_matches(host, org["url"]):
            return "official", org.get("name")
    if host == "arxiv.org" or host.endswith(".arxiv.org"):
        return "research", "arXiv"
    if host == "github.com":
        return "code_repository", None
    if host == "news.ycombinator.com":
        return "community", "Hacker News"
    for src in ctx.get("secondary_sources", []):
        if src.get("url") and _host_matches(host, src["url"]):
            role = src.get("role")
            if role == "community":
                return "community", src.get("name")
            if role == "reporting":
                return "news_publisher", src.get("name")
            return "aggregator", src.get("name")
    return default, None


def make_candidate(*, provider: str, title, discovery_url: str, source_name, source_type: str,
                   retrieved_at: str, research_query: str | None = None, query_id: str | None = None,
                   category: str | None = None, first_seen_at: str | None = None,
                   description=None, original_url: str | None = None, canonical_url: str | None = None,
                   published_at: str | None = None, updated_at: str | None = None,
                   event_at: str | None = None, date_sources: dict | None = None,
                   date_confidence: str | None = None, author=None,
                   engagement_signals: dict | None = None, supporting_information: dict | None = None,
                   extraction_status: str = "not_attempted", freshness_class: str | None = None,
                   freshness_window_hours: float | None = None,
                   freshness_reference: str = "published_at") -> dict:
    assert source_type in SOURCE_TYPES, source_type
    date_flags = []
    if published_at is None:
        date_flags.append("missing_published_at")
    if event_at is None:
        date_flags.append("event_date_unverified")
    if date_confidence is None:
        date_confidence = "unknown" if published_at is None else "medium"
    return {
        "candidate_id": candidate_id(provider, f"{query_id}|{original_url or discovery_url or title}"),
        "title": clean_text(title, 300),
        "description": clean_text(description),
        "author": clean_text(author, 200),
        "category": category,
        "source_name": clean_text(source_name, 200),
        "source_type": source_type,
        "discovery_url": discovery_url,
        "original_url": original_url,
        "canonical_url": canonical_url,
        "published_at": published_at,
        "event_at": event_at,
        "updated_at": updated_at,
        "first_seen_at": first_seen_at,
        "retrieved_at": retrieved_at,
        "date_sources": date_sources or {},
        "date_confidence": date_confidence,
        "date_flags": date_flags,
        "discovery_provider": provider,
        "research_query": research_query,
        "research_query_id": query_id,
        "also_discovered_via": [],
        "event_cluster_id": None,
        "engagement_signals": engagement_signals or {},
        "supporting_information": supporting_information or {},
        "freshness_class": freshness_class,
        "freshness_window_hours": freshness_window_hours,
        "freshness_reference": freshness_reference,
        "preliminary_relevance": None,
        "relevance_reason": None,
        "extraction_status": extraction_status,
        "extraction_notes": None,
        "verification_status": "pending",
    }
