"""HTTP reliability (rate limits, retries, safety) and report / validation / outcome logic."""

import asyncio

import httpx
import pytest
from conftest import Router, make_client

from scripts.research.report import charges, decide_outcome
from scripts.research.schema import validate_document
from scripts.utils.http_client import FetchError, HttpClient


def get(router, url="https://api.example.com/x", **kw):
    async def go():
        async with make_client(router, **kw) as client:
            try:
                return await client.get(url, provider="p"), client
            except FetchError as e:
                return e, client
    return asyncio.run(go())


def test_rate_limit_retry_after_then_success():
    responses = iter([(429, "slow down", {"retry-after": "2"}), (200, "ok")])
    router = Router({"https://api.example.com/": lambda r: next(responses)})
    resp, client = get(router)
    assert resp.status == 200 and len(router.calls) == 2
    assert client.rate_limits[0]["retry_after_seconds"] == 2.0


def test_retries_are_bounded():
    router = Router({"https://api.example.com/": (503, "down")})
    err, client = get(router, max_retries=2)
    assert len(router.calls) == 3                       # 1 try + 2 retries
    assert isinstance(err, FetchError) and err.kind == "http_error" and err.status == 503


def test_timeout_is_retried_then_reported():
    router = Router({"https://api.example.com/": httpx.ReadTimeout("slow")})
    err, _ = get(router, max_retries=1)
    assert err.kind == "timeout" and len(router.calls) == 2


def test_long_retry_after_is_not_waited():
    router = Router({"https://api.example.com/": (429, "no", {"retry-after": "3600"})})
    err, client = get(router)
    assert err.kind == "rate_limited" and len(router.calls) == 1 and client.rate_limits


def test_unsafe_urls_rejected():
    for url in ("http://127.0.0.1/x", "file:///etc/passwd", "http://localhost/x", "https://u:p@example.com/",
                "https://example.com:8443/x", "http://10.0.0.1/"):
        err, _ = get(Router(), url=url)
        assert isinstance(err, FetchError) and err.kind == "unsafe_url", url


def test_private_dns_rejected():
    async def go():
        async def private(_host):
            return ["192.168.1.10"]
        async with HttpClient(transport=httpx.MockTransport(Router()), resolver=private) as c:
            with pytest.raises(FetchError, match="non-public"):
                await c.get("https://intranet.example.com/", provider="p")
    asyncio.run(go())


def test_request_budget_and_cache():
    router = Router({"https://api.example.com/": (200, "ok")})

    async def go():
        async with make_client(router, max_requests=10, provider_budgets={"p": 1}) as c:
            await c.get("https://api.example.com/a", provider="p")
            await c.get("https://api.example.com/a", provider="p")           # cache hit
            with pytest.raises(FetchError, match="budget"):
                await c.get("https://api.example.com/b", provider="p")
            return c
    c = asyncio.run(go())
    assert c.cache_hits == 1 and len(router.calls) == 1


# ------------------------------------------------------------------ outcomes
def summary(provider, status, errors=()):
    return {"provider": provider, "status": status, "skip_reason": None, "queries_executed": 1, "raw_items": 1,
            "candidates": 1, "errors": list(errors), "warnings": [], "paid": False}


PASS = [{"name": "x", "passed": True, "detail": ""}]


def test_outcomes():
    ok = [summary("google_news", "success"), summary("github", "success")]
    assert decide_outcome(checks=PASS, summaries=ok, final_count=5, warnings=[]) == "success"
    assert decide_outcome(checks=PASS, summaries=ok, final_count=5, warnings=["w"]) == "success_with_warnings"
    assert decide_outcome(checks=PASS, summaries=ok, final_count=0, warnings=[]) == "no_relevant_results"
    down = [summary("google_news", "failed", [{"kind": "network"}]), summary("github", "skipped")]
    assert decide_outcome(checks=PASS, summaries=down, final_count=0, warnings=[]) == "blocked"
    bad = [{"name": "x", "passed": False, "detail": ""}]
    assert decide_outcome(checks=bad, summaries=ok, final_count=5, warnings=[]) == "failed"


def test_charges_zero_only_without_paid_providers():
    assert charges([summary("google_news", "success")])["estimated_usd"] == 0.0
    paid = {**summary("serp", "success"), "paid": True}
    c = charges([paid])
    assert c["estimated_usd"] is None and c["paid_providers_used"] == ["serp"]


def test_results_schema_rejects_non_pending_and_bad_dates():
    doc = {"schema_version": "1.0", "run_id": "2026-11-30-050000-abcdef", "step": "02", "stage": "collected",
           "generated_at": "2026-11-30T05:00:00Z", "timezone": "UTC", "config_fingerprint": "sha256:" + "a" * 64,
           "plan_file": "research_plan.json",
           "relevance_review": {"status": "pending", "reviewer": None, "reviewed_at": None},
           "candidates": [], "removed": [], "event_clusters": 0}
    assert validate_document(doc) == []
    from scripts.research.result_normalizer import make_candidate
    c = make_candidate(provider="github", title="t", discovery_url="https://x.com", source_name="s",
                       source_type="official", retrieved_at="2026-11-30T05:00:00Z")
    assert validate_document({**doc, "candidates": [c]}) == []
    assert validate_document({**doc, "candidates": [{**c, "verification_status": "verified"}]})
    assert validate_document({**doc, "candidates": [{**c, "published_at": "yesterday"}]})
