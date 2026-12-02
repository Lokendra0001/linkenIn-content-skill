"""A self-contained Step 03 scenario: a reviewed Step 02 run plus mocked publisher sites and
APIs. Shared by the verification unit and integration tests. No network access."""

from __future__ import annotations

from datetime import timedelta
from email.utils import format_datetime

from conftest import Router

from scripts.research.date_normalizer import iso
from scripts.research.result_normalizer import make_candidate
from scripts.utils.run_paths import create_run, write_json

TITLE_GN1 = "Example Corp launches Agent Studio for enterprise developers"
TITLE_GN2 = "Example Corp unveils Agent Studio, a new tool for building AI agents"
TITLE_OFFICIAL = "Introducing Agent Studio"
TITLE_UNRESOLVED = "Startup Zeta reportedly raising at a $2 billion valuation"
TITLE_OLD = "A look back at Example Corp's November 1 model launch"


def candidate(provider, title, *, cid_key, published, source_name, source_type="news_publisher", original=None,
              publisher_url=None, discovery=None, category="ai_automation"):
    c = make_candidate(provider=provider, title=title, discovery_url=discovery or original or f"https://news.google.com/rss/articles/CBMiAU_yqL{cid_key}?oc=5",
                       original_url=original, source_name=source_name, source_type=source_type,
                       retrieved_at=iso(published), query_id=cid_key, category=category,
                       published_at=iso(published), date_sources={"published_at": "test"},
                       supporting_information={"publisher_url": publisher_url} if publisher_url else {},
                       freshness_class="recent_news", freshness_window_hours=72)
    c["preliminary_relevance"] = "relevant"
    return c


def build_run(tmp_path, now, ctx) -> tuple[str, object, dict]:
    """A run whose Step 02 output has been reviewed. Returns (run_id, run_dir, candidates by name)."""
    run_id, run_dir = create_run(tmp_path / "runs", created_by="test")
    h = lambda n: now - timedelta(hours=n)  # noqa: E731
    cands = {
        "gn_feed": candidate("google_news", TITLE_GN1, cid_key="a1", published=h(5), source_name="Example News",
                             publisher_url="https://news.example.com"),
        "gn_search": candidate("google_news", TITLE_GN2, cid_key="a2", published=h(6), source_name="WP Tech Blog",
                               publisher_url="https://blog.wp-site.com"),
        "official": candidate("official_feeds", TITLE_OFFICIAL, cid_key="a3", published=h(8), source_name="Example Corp",
                              source_type="official", original="https://example.com/blog/agent-studio"),
        "release": candidate("github", "acme/tool v2.0.0-rc.1", cid_key="a4", published=h(10), source_name="acme/tool",
                             source_type="code_repository", original="https://github.com/acme/tool/releases/tag/v2.0.0-rc.1",
                             category="web_mobile_development"),
        "paper": candidate("research_publications", "Grounded Agents: A Study of Tool Use", cid_key="a5",
                           published=h(30), source_name="arXiv", source_type="research",
                           original="https://arxiv.org/abs/2611.00001v1"),
        "unresolved": candidate("google_news", TITLE_UNRESOLVED, cid_key="a6", published=h(4), source_name="Some Site",
                                publisher_url="https://t.co", category="entrepreneurship_business"),
        "old": candidate("hacker_news", TITLE_OLD, cid_key="a7", published=h(3), source_name="oldnews.example.org",
                         source_type="other", original="https://oldnews.example.org/post",
                         discovery="https://news.ycombinator.com/item?id=1"),
    }
    step = run_dir / "step-02" / "data"
    write_json(step / "research_results.json", {
        "schema_version": "1.0", "run_id": run_id, "step": "02", "stage": "reviewed", "generated_at": iso(now),
        "timezone": ctx["timezone"], "config_fingerprint": ctx["config_fingerprint"],
        "candidates": list(cands.values()), "removed": [], "event_clusters": 0})
    write_json(step / "validation_report.json", {"passed": True, "outcome": "success", "checks": []})
    write_json(step / "raw_results" / "google_news.json", {"provider": "google_news", "responses": []})
    return run_id, run_dir, cands


def rss(items: list[tuple[str, str]], now) -> str:
    body = "".join(f"<item><title>{t}</title><link>{link}</link><pubDate>{format_datetime(now - timedelta(hours=5))}"
                   f"</pubDate></item>" for t, link in items)
    return f'<?xml version="1.0"?><rss version="2.0"><channel><title>x</title>{body}</channel></rss>'


def page(title: str, body: str, *, published, canonical=None, author="Jane Writer", site="Example News") -> str:
    canon = f'<link rel="canonical" href="{canonical}">' if canonical else ""
    return (f'<html><head><title>{title} | {site}</title><meta property="og:title" content="{title}">'
            f'<meta property="article:published_time" content="{iso(published)}"><meta name="author" content="{author}">'
            f'<meta property="og:site_name" content="{site}">{canon}</head><body><article><h1>{title}</h1>'
            + "".join(f"<p>{p}</p>" for p in body.split("\n")) + "</article></body></html>")


OFFICIAL_BODY = ("Today we are launching Agent Studio, available now in public beta for all Example Cloud customers.\n"
                 "Agent Studio lets developers build, test and deploy AI agents from one workspace.\n"
                 "Pricing starts at $20 per user per month after the beta period ends.")
NEWS_BODY = ("Example Corp on Tuesday launched Agent Studio, according to a company blog post.\n"
             "The company said the product is available in public beta for Example Cloud customers.\n"
             "Example Corp claims Agent Studio makes agent development ten times faster, a figure it did not "
             "substantiate.")


def routes(now) -> dict:
    html = {"content-type": "text/html"}
    h = lambda n: now - timedelta(hours=n)  # noqa: E731
    arxiv = f"""<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">
      <entry><id>http://arxiv.org/abs/2611.00001v1</id><title>Grounded Agents: A Study of Tool Use</title>
      <published>{iso(h(30))}</published><updated>{iso(h(30))}</updated>
      <summary>We find that grounding reduces tool-call errors by 31% on our benchmark.</summary>
      <author><name>A. Researcher</name></author><arxiv:comment>Preprint, under review</arxiv:comment>
      <link rel="alternate" href="https://arxiv.org/abs/2611.00001v1"/></entry></feed>"""
    return {
        "https://news.example.com/robots.txt": (404, ""),
        "https://news.example.com/feed.xml": (200, rss([(TITLE_GN1, "https://news.example.com/2026/agent-studio")], now)),
        "https://news.example.com/2026/agent-studio": (200, page(TITLE_GN1, NEWS_BODY, published=h(5),
                                                                canonical="https://news.example.com/2026/agent-studio"), html),
        "https://news.example.com/": (200, '<html><head><link rel="alternate" type="application/rss+xml" '
                                           'href="/feed.xml"></head></html>', html),
        "https://blog.wp-site.com/robots.txt": (404, ""),
        "https://blog.wp-site.com/": (200, "<html><head></head><body>blog</body></html>", html),
        "https://blog.wp-site.com/?s=": (200, rss([(TITLE_GN2, "https://blog.wp-site.com/agent-studio")], now)),
        "https://blog.wp-site.com/agent-studio": (200, page(TITLE_GN2, NEWS_BODY, published=h(6), site="WP Tech Blog"), html),
        "https://example.com/robots.txt": (404, ""),
        "https://example.com/blog/agent-studio": (200, page(TITLE_OFFICIAL, OFFICIAL_BODY, published=h(8),
                                                            site="Example Corp", author="Example Team"), html),
        "https://example.com/pricing": (301, "", {"location": "https://example.com/pricing/agent-studio"}),
        "https://example.com/pricing/agent-studio": (200, page("Agent Studio pricing", OFFICIAL_BODY, published=h(8),
                                                               site="Example Corp"), html),
        "https://example.com/internal": (302, "", {"location": "http://127.0.0.1/admin"}),
        "https://api.github.com/repos/acme/tool/releases/tags/v2.0.0-rc.1": (200, {
            "tag_name": "v2.0.0-rc.1", "name": "v2.0.0-rc.1", "prerelease": True, "draft": False,
            "published_at": iso(h(10)), "html_url": "https://github.com/acme/tool/releases/tag/v2.0.0-rc.1",
            "body": "First release candidate for 2.0. Adds streaming tool calls."}),
        "https://api.github.com/repos/acme/tool/releases?": (200, [
            {"tag_name": "v2.0.0-rc.1", "name": "v2.0.0-rc.1", "prerelease": True, "published_at": iso(h(10))},
            {"tag_name": "v1.9.3", "name": "v1.9.3", "prerelease": False, "published_at": iso(h(400))}]),
        "https://export.arxiv.org/api/query": (200, arxiv),
        "https://hn.algolia.com/api/v1/search": (200, {"hits": []}),
        "https://news.google.com/rss/search": (200, rss([(f"{TITLE_GN1} - Example News", "https://news.google.com/rss/articles/x")], now)),
        "https://oldnews.example.org/robots.txt": (404, ""),
        "https://oldnews.example.org/post": (200, page(TITLE_OLD, "On November 1, 2026, Example Corp launched its Model One.\n"
                                                       "Nothing new has been announced since.", published=h(3),
                                                       site="Old News"), html),
        "https://someblog.example.net/robots.txt": (404, ""),
        "https://someblog.example.net/zeta": (200, page(TITLE_UNRESOLVED, "Startup Zeta is reportedly in talks to raise "
                                                        "money at a $2 billion valuation, people familiar said.",
                                                        published=h(4), site="Some Blog"), html),
    }


def router(now, **overrides) -> Router:
    r = routes(now)
    r.update(overrides)
    return Router(r)


def plan_for(run_id: str, sha: str, cands: dict) -> dict:
    ids = {k: c["candidate_id"] for k, c in cands.items()}
    return {
        "schema_version": "1.0", "run_id": run_id, "planner": "claude", "created_at": "2026-11-30T10:00:00Z",
        "step02_results_sha256": sha, "rationale": "test plan covering each verification path",
        "url_hints": [{"candidate_id": ids["unresolved"], "url": "https://someblog.example.net/zeta"}],
        "events": [
            {"event_id": "event-001", "working_title": "Example Corp launches Agent Studio",
             "candidate_ids": [ids["official"], ids["gn_feed"], ids["gn_search"]], "lead_candidate_id": ids["official"],
             "category": "ai_automation", "freshness_class": "recent_news", "clustering_reason": "same launch",
             "claims": [
                 {"claim_id": "event-001-c1", "text": "Example Corp launched Agent Studio in public beta",
                  "claim_type": "product_launch", "assertion_type": "fact", "central": True},
                 {"claim_id": "event-001-c2", "text": "Agent Studio makes agent development ten times faster",
                  "claim_type": "other", "assertion_type": "company_claim", "central": False}],
             "evidence_requests": [{"kind": "url", "url": "https://example.com/pricing"},
                                   {"kind": "google_news", "query": "Agent Studio Example Corp", "window_hours": 72}]},
            {"event_id": "event-002", "working_title": "acme/tool 2.0.0 release candidate",
             "candidate_ids": [ids["release"]], "lead_candidate_id": ids["release"], "category": "web_mobile_development",
             "freshness_class": "recent_news",
             "claims": [{"claim_id": "event-002-c1", "text": "acme/tool published version 2.0.0-rc.1",
                         "claim_type": "software_release", "assertion_type": "fact", "central": True}],
             "evidence_requests": [{"kind": "github_releases", "repo": "acme/tool"}]},
            {"event_id": "event-003", "working_title": "Grounded Agents paper", "candidate_ids": [ids["paper"]],
             "lead_candidate_id": ids["paper"], "category": "ai_automation", "freshness_class": "trending_technology",
             "claims": [{"claim_id": "event-003-c1", "text": "Grounding reduces tool-call errors by 31% on the benchmark",
                         "claim_type": "research_finding", "assertion_type": "research_finding", "central": True}],
             "evidence_requests": []},
            {"event_id": "event-004", "working_title": "Startup Zeta funding report", "candidate_ids": [ids["unresolved"]],
             "lead_candidate_id": ids["unresolved"], "category": "entrepreneurship_business",
             "freshness_class": "recent_news",
             "claims": [{"claim_id": "event-004-c1", "text": "Startup Zeta is raising at a $2 billion valuation",
                         "claim_type": "valuation", "assertion_type": "reported_statement", "central": True}],
             "evidence_requests": [{"kind": "hacker_news", "query": "Startup Zeta valuation"},
                                   {"kind": "url", "url": "https://example.com/internal"}]},
            {"event_id": "event-005", "working_title": "Example Corp Model One retrospective", "candidate_ids": [ids["old"]],
             "lead_candidate_id": ids["old"], "category": "ai_automation", "freshness_class": "recent_news",
             "claims": [{"claim_id": "event-005-c1", "text": "Example Corp launched Model One on November 1",
                         "claim_type": "model_release", "assertion_type": "fact", "central": True}],
             "evidence_requests": []},
        ],
    }


def doc_by(evidence: dict, *, kind=None, url_part=None) -> dict:
    for d in evidence["documents"]:
        if (kind is None or d["kind"] == kind) and (url_part is None or url_part in (d["final_url"] or d["url"])):
            return d
    raise KeyError((kind, url_part))


def decisions_for(run_id: str, evidence: dict[str, dict], now) -> dict:
    """Grounded decisions for the scenario, citing the actual collected evidence."""
    e1, e2, e3, e4, e5 = (evidence[f"event-00{i}"] for i in range(1, 6))
    official = doc_by(e1, url_part="example.com/blog/agent-studio")
    news = doc_by(e1, url_part="news.example.com")
    wp = doc_by(e1, url_part="wp-site.com")
    rel = doc_by(e2, kind="github_release")
    paper = doc_by(e3, kind="arxiv_paper")
    zeta = doc_by(e4, url_part="someblog.example.net")
    old = doc_by(e5, url_part="oldnews")
    cite = lambda d, text, stance="supports": {"evidence_id": d["evidence_id"], "stance": stance, "excerpt": text}  # noqa: E731
    sources = [
        {"source_key": "example.com", "source_name": "Example Corp", "tier": "primary", "rationale": "The company's own blog"},
        {"source_key": "news.example.com", "source_name": "Example News", "tier": "credible_secondary",
         "rationale": "Bylined reporting with attribution"},
        {"source_key": "blog.wp-site.com", "source_name": "WP Tech Blog", "tier": "community",
         "rationale": "Personal blog; repeats the same report"},
        {"source_key": "github.com", "source_name": "GitHub", "tier": "primary", "rationale": "Official repository releases"},
        {"source_key": "arxiv.org", "source_name": "arXiv", "tier": "primary", "rationale": "The paper itself (preprint)"},
        {"source_key": "someblog.example.net", "source_name": "Some Blog", "tier": "low_confidence",
         "rationale": "Unattributed; relies on unnamed people"},
        {"source_key": "oldnews.example.org", "source_name": "Old News", "tier": "credible_secondary",
         "rationale": "Retrospective article with a dated account"},
    ]
    date = lambda d, basis="metadata": {"value": d["published_at"], "date_type": "announcement", "evidence_id": d["evidence_id"],  # noqa: E731
                                        "basis": basis, "excerpt": None, "note": None}
    return {"schema_version": "1.0", "run_id": run_id, "reviewer": "claude", "created_at": iso(now),
            "source_assessments": sources, "events": [
        {"event_id": "event-001", "normalized_title": "Example Corp launches Agent Studio in public beta",
         "headline_accuracy": "corrected", "category": "ai_automation",
         "event_summary": "Example Corp launched Agent Studio, a workspace for building AI agents, in public beta.",
         "original_event_date": {**date(official), "date_type": "announcement"},
         "primary_source_evidence_id": official["evidence_id"],
         "evidence_origins": [{"origin_id": "o1", "description": "Example Corp announcement",
                               "evidence_ids": [official["evidence_id"], news["evidence_id"], wp["evidence_id"]]}],
         "claims": [
             {"claim_id": "event-001-c1", "status": "supported", "explanation": "The official post confirms the beta launch.",
              "evidence": [cite(official, "Today we are launching Agent Studio, available now in public beta"),
                           cite(news, "Example Corp on Tuesday launched Agent Studio")]},
             {"claim_id": "event-001-c2", "status": "unverified",
              "explanation": "Only the company's own unsubstantiated claim; no benchmark.",
              "evidence": [cite(news, "a figure it did not substantiate", "context")]}],
         "corrections": [{"field": "headline", "original": "Example Corp launches Agent Studio for enterprise developers",
                          "corrected": "Example Corp launches Agent Studio in public beta",
                          "reason": "It is a public beta, not general availability", "evidence_id": official["evidence_id"]}],
         "new_development": None, "verification_status": "verified_with_corrections",
         "verification_reason": "Primary source confirms the launch; headline omitted the beta status.",
         "limitations": ["Performance claim is the company's own"]},
        {"event_id": "event-002", "normalized_title": "acme/tool 2.0.0 release candidate (v2.0.0-rc.1)",
         "headline_accuracy": "accurate", "category": "web_mobile_development",
         "event_summary": "acme/tool published v2.0.0-rc.1, a pre-release; the latest stable is v1.9.3.",
         "original_event_date": {**date(rel), "date_type": "release"}, "primary_source_evidence_id": rel["evidence_id"],
         "evidence_origins": [{"origin_id": "o1", "description": "GitHub release", "evidence_ids": [rel["evidence_id"]]}],
         "claims": [{"claim_id": "event-002-c1", "status": "supported", "explanation": "Release API confirms tag and status.",
                     "evidence": [cite(rel, "Tag: v2.0.0-rc.1"), cite(rel, "Pre-release: true")]}],
         "corrections": [], "new_development": None, "verification_status": "verified",
         "verification_reason": "Official release record.", "limitations": []},
        {"event_id": "event-003", "normalized_title": "Preprint: grounding reduces agent tool-call errors",
         "headline_accuracy": "accurate", "category": "ai_automation",
         "event_summary": "An arXiv preprint reports a 31% reduction in tool-call errors on its own benchmark.",
         "original_event_date": {**date(paper), "date_type": "submission"},
         "primary_source_evidence_id": paper["evidence_id"],
         "evidence_origins": [{"origin_id": "o1", "description": "The paper", "evidence_ids": [paper["evidence_id"]]}],
         "claims": [{"claim_id": "event-003-c1", "status": "supported", "explanation": "Stated in the abstract.",
                     "evidence": [cite(paper, "grounding reduces tool-call errors by 31% on our benchmark")]}],
         "corrections": [], "new_development": None, "verification_status": "verified",
         "verification_reason": "The paper states the finding; it is a preprint.", "limitations": ["Not peer reviewed"]},
        {"event_id": "event-004", "normalized_title": "Report: Startup Zeta in talks at $2B valuation",
         "headline_accuracy": "unsupported", "category": "entrepreneurship_business",
         "event_summary": "A single unattributed blog reports Startup Zeta is raising at a $2 billion valuation.",
         "original_event_date": {"value": None, "date_type": "unknown", "evidence_id": None, "basis": "none",
                                 "excerpt": None, "note": "no dated primary account"},
         "primary_source_evidence_id": None,
         "evidence_origins": [{"origin_id": "o1", "description": "Unnamed sources", "evidence_ids": [zeta["evidence_id"]]}],
         "claims": [{"claim_id": "event-004-c1", "status": "unverified",
                     "explanation": "Only an unattributed low-confidence report; no company statement.",
                     "evidence": [cite(zeta, "reportedly in talks to raise money at a $2 billion valuation", "context")]}],
         "corrections": [], "new_development": None, "verification_status": "unverified",
         "verification_reason": "No credible source.", "limitations": ["Only low-confidence coverage found"]},
        {"event_id": "event-005", "normalized_title": "Example Corp launched Model One on November 1",
         "headline_accuracy": "accurate", "category": "ai_automation",
         "event_summary": "A retrospective article about Example Corp's Model One launch on November 1, 2026.",
         "original_event_date": {"value": "2026-11-01", "date_type": "announcement", "evidence_id": old["evidence_id"],
                                 "basis": "excerpt", "excerpt": "On November 1, 2026, Example Corp launched its Model One",
                                 "note": None},
         "primary_source_evidence_id": None,
         "evidence_origins": [{"origin_id": "o1", "description": "Retrospective", "evidence_ids": [old["evidence_id"]]}],
         "claims": [{"claim_id": "event-005-c1", "status": "supported", "explanation": "Stated in the article.",
                     "evidence": [cite(old, "On November 1, 2026, Example Corp launched its Model One")]}],
         "corrections": [], "new_development": None, "verification_status": "outdated",
         "verification_reason": "The launch is weeks old with no new development.", "limitations": ["Old event"]},
    ]}
