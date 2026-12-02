"""Deterministic source signals for Claude's source-credibility assessment.

Nothing here decides a source's tier. The config's organization and secondary-source lists
are recorded as *signals* alongside observable facts (attribution, dates, fetch outcome,
how the source was reached); Claude assigns the tier and states the rationale.
"""

from __future__ import annotations

from scripts.research.result_normalizer import domain_of

# Link shorteners and redirectors: a publisher URL on one of these identifies no publisher.
SHORTENER_DOMAINS = {"t.co", "bit.ly", "goo.gl", "ow.ly", "tinyurl.com", "buff.ly", "lnkd.in", "dlvr.it",
                     "news.google.com", "feedproxy.google.com"}
TIERS = ("primary", "credible_secondary", "community", "low_confidence")
# Strongest first; used to summarise a set of supporting sources.
TIER_RANK = {t: i for i, t in enumerate(TIERS)}


host = domain_of


def same_site(a: str | None, b: str | None) -> bool:
    """True when two hosts are equal or one is a subdomain of the other."""
    if not a or not b:
        return False
    return a == b or a.endswith("." + b) or b.endswith("." + a)


def is_shortener(url_or_host: str | None) -> bool:
    h = host(url_or_host) if url_or_host and "://" in url_or_host else url_or_host
    return bool(h) and h in SHORTENER_DOMAINS


def source_key_for(kind: str, url: str | None) -> str:
    """The key a source assessment is recorded under: the site that published the document."""
    if kind == "arxiv_paper":
        return "arxiv.org"
    if kind in ("github_release", "github_releases", "github_repository"):
        return "github.com"
    if kind == "hacker_news_search":
        return "news.ycombinator.com"
    if kind == "google_news_search":
        return "news.google.com"
    return domain_of(url) or host(url) or "unknown"


def config_signals(key: str, ctx: dict) -> dict:
    orgs = [o["name"] for o in ctx["organizations"] if same_site(host(o.get("url")), key)]
    roles = [s.get("role") for s in ctx["secondary_sources"] if same_site(host(s.get("url")), key)]
    return {"listed_official_organization": orgs[0] if orgs else None,
            "listed_secondary_role": roles[0] if roles else None}


def build_signals(documents: list[dict], candidates: list[dict], ctx: dict) -> dict[str, dict]:
    """Per-source observable facts, keyed by source_key."""
    out: dict[str, dict] = {}

    def entry(key):
        return out.setdefault(key, {"source_key": key, "names": [], "document_count": 0, "fetch_statuses": {},
                                    "documents_with_author": 0, "documents_with_published_date": 0,
                                    "documents_with_attribution": 0, "candidate_count": 0,
                                    "discovery_providers": [], "https": True, "shortener": key in SHORTENER_DOMAINS,
                                    **config_signals(key, ctx)})

    for d in documents:
        e = entry(d["source_key"])
        e["document_count"] += 1
        e["fetch_statuses"][d["fetch_status"]] = e["fetch_statuses"].get(d["fetch_status"], 0) + 1
        e["documents_with_author"] += bool(d.get("author"))
        e["documents_with_published_date"] += bool(d.get("published_at"))
        e["documents_with_attribution"] += bool(d.get("attribution_snippets"))
        if d.get("publisher") and d["publisher"] not in e["names"]:
            e["names"].append(d["publisher"])
        if (d.get("final_url") or d["url"]).startswith("http://"):
            e["https"] = False
    for c in candidates:
        url = c.get("resolved_url") or c.get("original_url")
        key = domain_of(url) if url else host((c.get("supporting_information") or {}).get("publisher_url"))
        if not key:
            continue
        e = entry(key)
        e["candidate_count"] += 1
        if c.get("source_name") and c["source_name"] not in e["names"]:
            e["names"].append(c["source_name"])
        if c["discovery_provider"] not in e["discovery_providers"]:
            e["discovery_providers"].append(c["discovery_provider"])
    return out
