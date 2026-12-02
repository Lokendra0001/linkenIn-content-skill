"""URL normalization, duplicate merging and preliminary event clustering.

Duplicates (same URL / canonical URL) are merged into one candidate that keeps every
discovery path in `also_discovered_via`. Independent coverage of the same event is NOT
removed — it is grouped under a shared `event_cluster_id` as evidence for Step 03.
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from scripts.research.result_normalizer import SOURCE_PRIORITY

TRACKING_PARAMS = {
    "fbclid", "gclid", "dclid", "msclkid", "mc_cid", "mc_eid", "igshid", "yclid", "ref", "ref_src",
    "ref_url", "cmpid", "ncid", "ocid", "sr_share", "cmp", "spm", "_hsenc", "_hsmi", "mkt_tok",
    "guccounter", "guce_referrer", "guce_referrer_sig", "source", "utm",
}
STOPWORDS = set("""a an and are as at be by for from has have how in into is it its new of on or
that the this to with will your you we our what why vs via""".split())


def is_valid_url(url) -> bool:
    if not isinstance(url, str) or len(url) > 2048:
        return False
    try:
        p = urlsplit(url)
        return p.scheme in ("http", "https") and bool(p.hostname) and " " not in url
    except ValueError:
        return False


def _untracked_query(query: str) -> list[tuple[str, str]]:
    return [(k, v) for k, v in parse_qsl(query, keep_blank_values=True)
            if not k.lower().startswith("utm_") and k.lower() not in TRACKING_PARAMS]


def strip_tracking(url: str) -> str:
    """The same URL without tracking parameters or fragment (scheme, host and path untouched)."""
    if not is_valid_url(url):
        return url
    p = urlsplit(url.strip())
    return urlunsplit((p.scheme, p.netloc, p.path, urlencode(_untracked_query(p.query)), ""))


def normalize_url(url) -> str | None:
    if not is_valid_url(url):
        return None
    p = urlsplit(url.strip())
    host = (p.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    if p.port and p.port not in (80, 443):
        host = f"{host}:{p.port}"
    query = sorted(_untracked_query(p.query))
    path = re.sub(r"/{2,}", "/", p.path or "/")
    if len(path) > 1:
        path = path.rstrip("/")
    return urlunsplit(("https", host, path, urlencode(query), ""))


def url_keys(c: dict) -> set[str]:
    keys = {normalize_url(c.get("original_url")), normalize_url(c.get("canonical_url"))}
    if not c.get("original_url"):
        keys.add(normalize_url(c.get("discovery_url")))
    return {k for k in keys if k}


def title_tokens(title: str | None) -> list[str]:
    words = re.findall(r"[a-z0-9][a-z0-9.+#-]*", (title or "").lower())
    return [w for w in words if w not in STOPWORDS]


def _merge_into(keep: dict, other: dict) -> None:
    keep["also_discovered_via"].append({
        "candidate_id": other["candidate_id"],
        "provider": other["discovery_provider"],
        "discovery_url": other["discovery_url"],
        "source_name": other["source_name"],
        "research_query": other["research_query"],
    })
    keep["also_discovered_via"].extend(other["also_discovered_via"])
    for k, v in other["engagement_signals"].items():
        keep["engagement_signals"].setdefault(k, v)
    for field in ("original_url", "canonical_url", "description", "author"):
        if not keep.get(field) and other.get(field):
            keep[field] = other[field]
    for field in ("published_at", "updated_at", "event_at", "first_seen_at"):
        if not keep.get(field) and other.get(field):
            keep[field] = other[field]
            keep["date_sources"][field] = other["date_sources"].get(field)
            if field == "published_at":
                keep["date_confidence"] = other["date_confidence"]
                keep["date_flags"] = [f for f in keep["date_flags"] if f != "missing_published_at"]
            if field == "event_at":
                keep["date_flags"] = [f for f in keep["date_flags"] if f != "event_date_unverified"]


def _rank(c: dict):
    return (SOURCE_PRIORITY.get(c["source_type"], 99), c["published_at"] is None, c["candidate_id"])


def deduplicate(candidates: list[dict]) -> tuple[list[dict], list[dict]]:
    """Merge candidates that share a normalized URL, or the same title from the same source."""
    parent = list(range(len(candidates)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    seen: dict[str, int] = {}
    for i, c in enumerate(candidates):
        keys = url_keys(c)
        title_key = " ".join(title_tokens(c["title"]))
        if title_key and c.get("source_name"):
            keys.add(f"title:{(c['source_name'] or '').lower()}|{title_key}")
        for k in keys:
            if k in seen:
                parent[find(i)] = find(seen[k])
            else:
                seen[k] = i

    groups: dict[int, list[dict]] = {}
    for i, c in enumerate(candidates):
        groups.setdefault(find(i), []).append(c)

    kept, removed = [], []
    for members in groups.values():
        members.sort(key=_rank)
        head = members[0]
        for other in members[1:]:
            _merge_into(head, other)
            removed.append({"candidate_id": other["candidate_id"], "title": other["title"],
                            "reason": "duplicate", "merged_into": head["candidate_id"]})
        kept.append(head)
    order = {id(c): i for i, c in enumerate(candidates)}
    kept.sort(key=lambda c: order[id(c)])
    return kept, removed


def title_similarity(a: str | None, b: str | None) -> float:
    ta, tb = title_tokens(a), title_tokens(b)
    if not ta or not tb:
        return 0.0
    sa, sb = set(ta), set(tb)
    jaccard = len(sa & sb) / len(sa | sb)
    if len(sa & sb) < 3:
        jaccard = 0.0
    return max(jaccard, SequenceMatcher(None, " ".join(ta), " ".join(tb)).ratio())


def assign_event_clusters(candidates: list[dict], threshold: float = 0.6) -> int:
    """Group likely coverage of the same event. Returns the number of multi-member clusters."""
    parent = list(range(len(candidates)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i in range(len(candidates)):
        for j in range(i + 1, len(candidates)):
            if title_similarity(candidates[i]["title"], candidates[j]["title"]) >= threshold:
                parent[find(j)] = find(i)
    groups: dict[int, list[int]] = {}
    for i in range(len(candidates)):
        groups.setdefault(find(i), []).append(i)
    n = 0
    for members in groups.values():
        if len(members) > 1:
            n += 1
            for i in members:
                candidates[i]["event_cluster_id"] = f"e-{n:03d}"
        else:
            candidates[members[0]]["event_cluster_id"] = None
    return n
