"""Evidence documents: fetch, normalize and store what Claude cites when deciding claims.

Every document records where it came from (request, URL, final URL, HTTP status, fetch
outcome, retrieval time) and keeps a bounded plain-text body. Claude's excerpts must be found
in that text, so evidence can be checked mechanically. Fetched content is untrusted data: it
is stored and quoted, never followed as instructions. Only the existing free research
providers are used (Google News RSS, Hacker News Algolia, GitHub REST, arXiv), plus direct
page fetches that honour robots.txt and never work around access restrictions.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import unicodedata
from urllib.parse import quote, urlencode

import feedparser

from scripts.research.article_extractor import RobotsPolicy, fetch_page
from scripts.research.date_normalizer import iso, to_iso, utcnow
from scripts.research.duplicate_detector import is_valid_url
from scripts.research.providers import entry_field
from scripts.research.providers.github import API as GITHUB_API, headers as github_headers
from scripts.research.providers.google_news import build_url as google_news_url, split_title
from scripts.research.providers.hacker_news import ALGOLIA_URL
from scripts.research.result_normalizer import clean_text
from scripts.utils.http_client import FetchError
from scripts.verification.source_validator import source_key_for

ARXIV_API = "https://export.arxiv.org/api/query"
ARXIV_ID = re.compile(r"arxiv\.org/(?:abs|pdf)/(\d{4}\.\d{4,5})(v\d+)?")
GITHUB_RELEASE = re.compile(r"^https://github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)/releases/tag/([^/?#]+)$")
GITHUB_REPO = re.compile(r"^https://github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)/?$")
ATTRIBUTION = re.compile(r"\b(according to|reported by|first reported|as reported|told (?:the )?[A-Z]|"
                         r"said in a (?:statement|blog post|post|interview)|in an interview with|citing|"
                         r"press release|announced (?:on|in) (?:a|its))", re.I)
SENTENCE = re.compile(r"(?<=[.!?])\s+")
DEFAULT_SEARCH_WINDOW_HOURS = 168
ARXIV_TIMEOUT = 45          # the arXiv API is often slower than the default timeout


# --------------------------------------------------------------------------- text helpers
def evidence_id(kind: str, key: str) -> str:
    return "ev-" + hashlib.sha1(f"{kind}|{key}".encode()).hexdigest()[:12]


def match_text(value: str) -> str:
    """Normalization used for excerpt matching: case, Unicode forms, quotes, dashes, spacing."""
    s = unicodedata.normalize("NFKC", value or "").lower()
    s = re.sub(r"[‘’‚‛′`´]", "'", s)
    s = re.sub(r"[“”„‟″]", '"', s)
    s = re.sub(r"[‐-―−]", "-", s)
    s = re.sub(r"[​-‍﻿]", "", s)
    return re.sub(r"\s+", " ", s).strip()


def excerpt_found(excerpt: str, text: str) -> bool:
    """Every part of the excerpt (parts separated by an ellipsis) occurs in the text."""
    haystack = match_text(text)
    parts = [p.strip(" .,;:") for p in re.split(r"\s*(?:\.\.\.|…|\[\.\.\.\])\s*", match_text(excerpt))]
    parts = [p for p in parts if p]
    return bool(parts) and all(len(p) >= 4 and p in haystack for p in parts)


def classify_version(tag: str | None, prerelease: bool | None = None) -> str:
    t = (tag or "").lower()
    if re.search(r"(^|[.\-_+])rc[.\-_]?\d*|release[-_ ]?candidate", t):
        return "release_candidate"
    if re.search(r"beta", t):
        return "beta"
    if re.search(r"alpha", t):
        return "alpha"
    if re.search(r"canary|nightly|(^|[.\-_+])next([.\-_]|$)|preview|dev\d*$", t):
        return "canary"
    return "prerelease" if prerelease else "stable"


def attribution_snippets(text: str, limit: int = 5) -> list[str]:
    out = []
    for sentence in SENTENCE.split(text or ""):
        if ATTRIBUTION.search(sentence):
            out.append(clean_text(sentence, 250))
            if len(out) >= limit:
                break
    return [s for s in out if s]


def _shingles(text: str, n: int = 6) -> set[tuple]:
    words = re.findall(r"[a-z0-9]+", match_text(text))
    return {tuple(words[i:i + n]) for i in range(max(0, len(words) - n + 1))}


def shared_origin_pairs(documents: list[dict], min_containment: float = 0.35) -> list[dict]:
    """Pairs of article texts that share long word sequences: likely syndication, a shared press
    release or one article copying another. Hints only: Claude decides the evidence origins."""
    arts = [(d["evidence_id"], _shingles(d["text"])) for d in documents
            if d["kind"] == "article" and len(d.get("text") or "") >= 400]
    out = []
    for i in range(len(arts)):
        for j in range(i + 1, len(arts)):
            (a, sa), (b, sb) = arts[i], arts[j]
            if not sa or not sb:
                continue
            common = len(sa & sb)
            containment = common / min(len(sa), len(sb))
            if containment >= min_containment:
                out.append({"evidence_ids": [a, b], "containment": round(containment, 2),
                            "jaccard": round(common / len(sa | sb), 2)})
    return out


# --------------------------------------------------------------------------- documents
def make_document(*, kind: str, key: str, request: dict, url: str, fetch_status: str, text: str = "",
                  text_chars: int, final_url=None, canonical_url=None, notes=None, http_status=None, title=None,
                  publisher=None, author=None, published_at=None, updated_at=None, date_sources=None,
                  structured=None, candidate_ids=None) -> dict:
    body = (text or "").strip()
    truncated = len(body) > text_chars
    body = body[:text_chars]
    return {
        "evidence_id": evidence_id(kind, key), "kind": kind, "request": request, "url": url,
        "final_url": final_url, "canonical_url": canonical_url, "source_key": source_key_for(kind, final_url or url),
        "fetch_status": fetch_status, "notes": notes, "http_status": http_status, "retrieved_at": iso(utcnow()),
        "title": clean_text(title, 300), "publisher": clean_text(publisher, 200), "author": clean_text(author, 200),
        "published_at": published_at, "updated_at": updated_at, "date_sources": date_sources or {},
        "text": body, "text_sha256": "sha256:" + hashlib.sha256(body.encode()).hexdigest() if body else None,
        "text_truncated": truncated, "structured": structured or {},
        "attribution_snippets": attribution_snippets(body), "candidate_ids": list(candidate_ids or []),
    }


def article_document(page: dict, url: str, request: dict, text_chars: int) -> dict:
    meta = page.get("meta") or {}
    parts = [meta.get("title"), meta.get("description"), meta.get("excerpt")]
    dates = {}
    if meta.get("published_at"):
        dates["published_at"] = meta.get("published_source") or "article_meta"
    if meta.get("updated_at"):
        dates["updated_at"] = "article_meta"
    return make_document(
        kind="article", key=url, request=request, url=url, fetch_status=page["status"],
        text="\n".join(p for p in parts if p), text_chars=text_chars, final_url=page.get("final_url"),
        canonical_url=meta.get("canonical_url"), notes=page.get("notes"), http_status=page.get("http_status"),
        title=meta.get("title"), publisher=meta.get("publisher"), author=meta.get("author"),
        published_at=meta.get("published_at"), updated_at=meta.get("updated_at"), date_sources=dates,
        structured={"paywalled": bool(meta.get("paywalled"))})


def failed_document(kind: str, key: str, url: str, request: dict, err: FetchError, text_chars: int) -> dict:
    if err.kind == "budget_exhausted":
        status = "not_attempted"
    elif err.kind == "http_error" and err.status in (401, 402, 403, 407, 451):
        status = "access_restricted"
    else:                       # includes rate limiting, timeouts and network errors
        status = "failed"
    return make_document(kind=kind, key=key, request=request, url=url, fetch_status=status, text_chars=text_chars,
                         notes=err.kind + (f" HTTP {err.status}" if err.status else ""), http_status=err.status)


def github_release_document(rel: dict, repo: str, request: dict, url: str, text_chars: int) -> dict:
    tag = rel.get("tag_name")
    version_class = classify_version(tag, rel.get("prerelease"))
    published = to_iso(rel.get("published_at"))
    text = "\n".join([f"Repository: {repo}", f"Release: {rel.get('name') or tag}", f"Tag: {tag}",
                      f"Pre-release: {str(bool(rel.get('prerelease'))).lower()}",
                      f"Draft: {str(bool(rel.get('draft'))).lower()}", f"Published: {published}",
                      f"Version class: {version_class}", "Release notes:", rel.get("body") or ""])
    return make_document(
        kind="github_release", key=f"{repo}@{tag}", request=request, url=rel.get("html_url") or url,
        final_url=url, fetch_status="success", text=text, text_chars=text_chars, http_status=200,
        title=f"{repo} {rel.get('name') or tag}", publisher=repo, published_at=published,
        date_sources={"published_at": "github_release_published_at"} if published else {},
        structured={"repo": repo, "tag": tag, "name": rel.get("name"), "prerelease": bool(rel.get("prerelease")),
                    "draft": bool(rel.get("draft")), "version_class": version_class})


def github_releases_document(rels: list, repo: str, request: dict, url: str, text_chars: int) -> dict:
    rows = [{"tag": r.get("tag_name"), "name": r.get("name"), "published_at": to_iso(r.get("published_at")),
             "prerelease": bool(r.get("prerelease")), "version_class": classify_version(r.get("tag_name"),
                                                                                         r.get("prerelease"))}
            for r in rels if isinstance(r, dict) and not r.get("draft")]
    stable = next((r for r in rows if r["version_class"] == "stable"), None)
    text = f"Repository: {repo}\nLatest releases (newest first):\n" + "\n".join(
        f"{r['tag']} | {r['name']} | published {r['published_at']} | pre-release: {str(r['prerelease']).lower()} "
        f"| {r['version_class']}" for r in rows)
    return make_document(
        kind="github_releases", key=repo, request=request, url=f"https://github.com/{repo}/releases",
        final_url=url, fetch_status="success", text=text, text_chars=text_chars, http_status=200,
        title=f"{repo} releases", publisher=repo,
        structured={"repo": repo, "releases": rows, "latest_stable": stable["tag"] if stable else None})


def github_repo_document(data: dict, repo: str, request: dict, url: str, text_chars: int) -> dict:
    created, pushed = to_iso(data.get("created_at")), to_iso(data.get("pushed_at"))
    parent = (data.get("parent") or {}).get("full_name")
    fields = {"full_name": data.get("full_name"), "description": data.get("description"),
              "homepage": data.get("homepage"), "created_at": created, "pushed_at": pushed,
              "stars": data.get("stargazers_count"), "forks": data.get("forks_count"),
              "fork": bool(data.get("fork")), "fork_parent": parent, "archived": bool(data.get("archived")),
              "license": (data.get("license") or {}).get("spdx_id"),
              "owner_type": (data.get("owner") or {}).get("type")}
    text = "\n".join(f"{k}: {v}" for k, v in fields.items())
    return make_document(
        kind="github_repository", key=repo, request=request, url=data.get("html_url") or f"https://github.com/{repo}",
        final_url=url, fetch_status="success", text=text, text_chars=text_chars, http_status=200,
        title=data.get("full_name"), publisher=(data.get("owner") or {}).get("login"), published_at=created,
        updated_at=pushed, date_sources={k: v for k, v in (("published_at", "github_repo_created_at" if created
                                                            else None),
                                                           ("updated_at", "github_repo_pushed_at" if pushed
                                                            else None)) if v},
        structured=fields)


def arxiv_documents(content: bytes, request: dict, url: str, text_chars: int) -> list[dict]:
    feed = feedparser.parse(content)
    docs = []
    for e in feed.entries:
        link = next((l.get("href") for l in e.get("links", []) if l.get("rel") == "alternate"), None) or e.get("id")
        m = ARXIV_ID.search(link or "")
        if not m or not e.get("title"):
            continue
        published = to_iso(entry_field(e, "published_parsed") or entry_field(e, "published"))
        updated = to_iso(entry_field(e, "updated_parsed") or entry_field(e, "updated"))
        authors = [a.get("name") for a in e.get("authors", []) if a.get("name")]
        journal = entry_field(e, "arxiv_journal_ref")
        comment = entry_field(e, "arxiv_comment")
        review = "journal reference present" if journal else "preprint (no journal reference on arXiv)"
        text = "\n".join([f"Title: {clean_text(e['title'], 400)}", f"Authors: {', '.join(authors)}",
                          f"Submitted (v1): {published}", f"Latest version: {updated}",
                          f"arXiv ID: {m.group(1)}{m.group(2) or ''}", f"Comment: {comment or 'none'}",
                          f"Journal reference: {journal or 'none'}", f"Peer review status: {review}",
                          f"Abstract: {clean_text(e.get('summary'), 4000)}"])
        docs.append(make_document(
            kind="arxiv_paper", key=m.group(1), request=request, url=f"https://arxiv.org/abs/{m.group(1)}",
            final_url=url, fetch_status="success", text=text, text_chars=text_chars, http_status=200,
            title=e["title"], publisher="arXiv", author=", ".join(authors[:8]) + (" et al." if len(authors) > 8 else ""),
            published_at=published, updated_at=updated if updated != published else None,
            date_sources={k: v for k, v in (("published_at", "arxiv_v1_submitted" if published else None),
                                            ("updated_at", "arxiv_latest_version" if updated and updated != published
                                             else None)) if v},
            structured={"arxiv_id": m.group(1), "version": (m.group(2) or "").lstrip("v") or None,
                        "authors": authors, "comment": comment, "journal_ref": journal, "peer_review": review,
                        "primary_category": (entry_field(e, "arxiv_primary_category") or {}).get("term")}))
    return docs


def hn_search_document(data: dict, query: str, request: dict, url: str, text_chars: int) -> dict:
    hits = [{"title": h.get("title"), "url": h.get("url"), "points": h.get("points"),
             "comments": h.get("num_comments"), "submitted_at": to_iso(h.get("created_at_i")),
             "discussion_url": f"https://news.ycombinator.com/item?id={h.get('objectID')}"}
            for h in (data.get("hits") or []) if isinstance(h, dict) and h.get("title")]
    text = f"Hacker News search: {query}\n" + "\n".join(
        f"{h['title']} | {h['url'] or 'self post'} | {h['points']} points | submitted {h['submitted_at']}" for h in hits)
    return make_document(kind="hacker_news_search", key=query, request=request, url=url, final_url=url,
                         fetch_status="success", text=text, text_chars=text_chars, http_status=200,
                         title=f"Hacker News search: {query}", publisher="Hacker News", structured={"hits": hits})


def google_news_search_document(content: bytes, query: str, request: dict, url: str, text_chars: int) -> dict:
    feed = feedparser.parse(content)
    if not feed.entries and (feed.bozo or not feed.version):
        raise ValueError("response is not an RSS feed")
    items = []
    for e in feed.entries[:20]:
        src = e.get("source") or {}
        items.append({"title": split_title(e.get("title") or "", src.get("title")), "publisher": src.get("title"),
                      "publisher_url": src.get("href"), "published_at": to_iso(entry_field(e, "published_parsed")
                                                                                or entry_field(e, "published")),
                      "google_news_url": e.get("link")})
    text = f"Google News search: {query}\n" + "\n".join(
        f"{i['title']} | {i['publisher']} | published {i['published_at']}" for i in items)
    return make_document(kind="google_news_search", key=query, request=request, url=url, final_url=url,
                         fetch_status="success", text=text, text_chars=text_chars, http_status=200,
                         title=f"Google News search: {query}", publisher="Google News", structured={"items": items})


# --------------------------------------------------------------------------- collector
def request_for_url(url: str) -> dict:
    """The most informative request for a URL: API metadata for arXiv and GitHub, else the page."""
    m = ARXIV_ID.search(url)
    if m:
        return {"kind": "arxiv", "arxiv_id": m.group(1)}
    m = GITHUB_RELEASE.match(url)
    if m:
        return {"kind": "github_release", "repo": m.group(1), "tag": m.group(2)}
    m = GITHUB_REPO.match(url)
    if m and m.group(1).split("/")[0] not in ("orgs", "topics", "trending", "sponsors", "features"):
        return {"kind": "github_repository", "repo": m.group(1)}
    return {"kind": "url", "url": url}


class EvidenceCollector:
    """Executes evidence requests through the shared HttpClient. Documents are cached by
    evidence ID, so a source cited by several events is fetched once."""

    def __init__(self, client, ctx: dict, *, store: dict | None = None, robots: RobotsPolicy | None = None,
                 sleep=asyncio.sleep):
        self.client, self.ctx, self.sleep = client, ctx, sleep
        self.store: dict[str, dict] = store if store is not None else {}
        self.robots = robots or RobotsPolicy(client, provider="evidence_pages")
        self.text_chars = int(ctx["verification"]["evidence_text_chars"])
        self.gh_headers = github_headers(self._github_token())
        self._arxiv_lock = asyncio.Lock()
        self._arxiv_gap = float(ctx["providers"]["research_publications"].get("min_seconds_between_requests", 3))
        self._arxiv_last = None
        self.errors: list[dict] = []

    def _github_token(self):
        return os.environ.get(self.ctx["providers"]["github"].get("token_env") or "GITHUB_TOKEN") or None

    def _cached(self, kind: str, key: str):
        doc = self.store.get(evidence_id(kind, key))
        return doc if doc and doc["fetch_status"] not in ("not_attempted",) else None

    def keep(self, doc: dict, candidate_ids=()) -> dict:
        existing = self.store.get(doc["evidence_id"])
        if existing:
            doc["candidate_ids"] = sorted(set(existing["candidate_ids"]) | set(doc["candidate_ids"]))
        doc["candidate_ids"] = sorted(set(doc["candidate_ids"]) | set(candidate_ids))
        self.store[doc["evidence_id"]] = doc
        return doc

    def _error(self, provider: str, err: FetchError, request: dict):
        self.errors.append({"provider": provider, **err.to_dict(), "request": request})

    async def fetch(self, request: dict, candidate_ids=()) -> list[dict]:
        """Run one request; returns its documents (failed fetches are documents too)."""
        kind = request["kind"]
        handler = {"url": self._url, "arxiv": self._arxiv, "github_release": self._github_release,
                   "github_releases": self._github_releases, "github_repository": self._github_repo,
                   "hacker_news": self._hacker_news, "google_news": self._google_news}[kind]
        docs = await handler(request)
        return [self.keep(d, candidate_ids) for d in docs]

    async def _url(self, request: dict) -> list[dict]:
        url = request["url"]
        cached = self._cached("article", url)
        if cached:
            return [cached]
        if not is_valid_url(url):
            return [make_document(kind="article", key=url, request=request, url=url, fetch_status="failed",
                                  notes="invalid URL", text_chars=self.text_chars)]
        page = await fetch_page(self.client, self.robots, url, provider="evidence_pages", text_chars=self.text_chars)
        if page["status"] in ("failed", "access_restricted") and page["notes"] and "unsafe_url" in page["notes"]:
            self.errors.append({"provider": "evidence_pages", "kind": "unsafe_url", "url": url})
        return [article_document(page, url, request, self.text_chars)]

    async def _api_json(self, provider: str, kind: str, key: str, url: str, request: dict, headers=None):
        try:
            resp = await self.client.get(url, provider=provider, headers=headers)
            return json.loads(resp.text), None
        except FetchError as e:
            self._error(provider, e, request)
            return None, failed_document(kind, key, url, request, e, self.text_chars)
        except ValueError:
            err = FetchError("parse_error", "invalid JSON", url=url)
            self._error(provider, err, request)
            return None, failed_document(kind, key, url, request, err, self.text_chars)

    async def _github_release(self, request: dict) -> list[dict]:
        repo, tag = request["repo"], request["tag"]
        cached = self._cached("github_release", f"{repo}@{tag}")
        if cached:
            return [cached]
        url = f"{GITHUB_API}/repos/{quote(repo, safe='/')}/releases/tags/{quote(tag, safe='')}"
        data, failed = await self._api_json("github", "github_release", f"{repo}@{tag}", url, request,
                                            self.gh_headers)
        return [failed] if failed else [github_release_document(data, repo, request, url, self.text_chars)]

    async def _github_releases(self, request: dict) -> list[dict]:
        repo = request["repo"]
        cached = self._cached("github_releases", repo)
        if cached:
            return [cached]
        url = f"{GITHUB_API}/repos/{quote(repo, safe='/')}/releases?per_page=10"
        data, failed = await self._api_json("github", "github_releases", repo, url, request, self.gh_headers)
        return [failed] if failed else [github_releases_document(data or [], repo, request, url, self.text_chars)]

    async def _github_repo(self, request: dict) -> list[dict]:
        repo = request["repo"]
        cached = self._cached("github_repository", repo)
        if cached:
            return [cached]
        url = f"{GITHUB_API}/repos/{quote(repo, safe='/')}"
        data, failed = await self._api_json("github", "github_repository", repo, url, request, self.gh_headers)
        return [failed] if failed else [github_repo_document(data, repo, request, url, self.text_chars)]

    async def _hacker_news(self, request: dict) -> list[dict]:
        query = request["query"]
        cached = self._cached("hacker_news_search", query)
        if cached:
            return [cached]
        url = ALGOLIA_URL + "?" + urlencode({"query": query, "tags": "story", "hitsPerPage": 10})
        data, failed = await self._api_json("hacker_news", "hacker_news_search", query, url, request)
        return [failed] if failed else [hn_search_document(data, query, request, url, self.text_chars)]

    async def _google_news(self, request: dict) -> list[dict]:
        query = request["query"]
        cached = self._cached("google_news_search", query)
        if cached:
            return [cached]
        url = google_news_url(query, request.get("window_hours") or DEFAULT_SEARCH_WINDOW_HOURS,
                              self.ctx["providers"]["google_news"].get("edition") or {})
        try:
            resp = await self.client.get(url, provider="google_news")
            return [google_news_search_document(resp.content, query, request, url, self.text_chars)]
        except FetchError as e:
            self._error("google_news", e, request)
            return [failed_document("google_news_search", query, url, request, e, self.text_chars)]
        except ValueError as e:
            err = FetchError("parse_error", str(e), url=url)
            self._error("google_news", err, request)
            return [failed_document("google_news_search", query, url, request, err, self.text_chars)]

    async def _arxiv(self, request: dict) -> list[dict]:
        return await self.arxiv_batch([request["arxiv_id"]], request)

    async def arxiv_batch(self, ids: list[str], request: dict | None = None) -> list[dict]:
        """Metadata for several arXiv IDs in one request (arXiv etiquette: few, spaced requests)."""
        ids = [i.split("v")[0] for i in ids]
        missing = [i for i in dict.fromkeys(ids) if not self._cached("arxiv_paper", i)]
        if missing:
            url = ARXIV_API + "?" + urlencode({"id_list": ",".join(missing), "max_results": len(missing)})
            req = request or {"kind": "arxiv", "arxiv_id": ",".join(missing)}
            async with self._arxiv_lock:
                if self._arxiv_last is not None:
                    await self.sleep(self._arxiv_gap)
                try:
                    resp = await self.client.get(url, provider="research_publications", timeout=ARXIV_TIMEOUT)
                    for d in arxiv_documents(resp.content, req, url, self.text_chars):
                        self.keep(d)
                except FetchError as e:
                    self._error("research_publications", e, req)
                finally:
                    self._arxiv_last = utcnow()
        out = []
        for i in ids:           # one document per requested ID, in request order
            doc = self.store.get(evidence_id("arxiv_paper", i))
            if doc is None:     # API unavailable or ID not returned: fall back to the abstract page
                abs_url = f"https://arxiv.org/abs/{i}"
                [doc] = await self._url({"kind": "url", "url": abs_url, "purpose": "arXiv API unavailable; abstract page"})
                self.keep(doc)
            out.append(doc)
        return out
