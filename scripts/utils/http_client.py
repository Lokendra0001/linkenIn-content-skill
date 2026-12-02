"""Async HTTP client shared by research providers.

Responsibilities: outbound URL safety (no private/local/reserved addresses, checked on
every redirect hop), bounded concurrency, request budgets, bounded retries with
exponential backoff, rate-limit handling, response size caps and an in-run cache.
Request headers (which may carry tokens) are never logged or stored.
"""

from __future__ import annotations

import asyncio
import ipaddress
import random
import socket
import time
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin, urlsplit

import httpx

USER_AGENT = "linkedin-content-automation-research/1.0"
REDIRECT_CODES = {301, 302, 303, 307, 308}
BLOCKED_HOST_SUFFIXES = (".local", ".localhost", ".internal", ".lan", ".home.arpa")


class FetchError(Exception):
    """kind: unsafe_url | budget_exhausted | timeout | network | http_error |
    rate_limited | too_large | too_many_redirects"""

    def __init__(self, kind: str, message: str, *, url: str | None = None, status: int | None = None):
        super().__init__(f"{kind}: {message}")
        self.kind, self.message, self.url, self.status = kind, message, url, status

    def to_dict(self) -> dict:
        return {"kind": self.kind, "message": self.message, "url": self.url, "status": self.status}


@dataclass
class Response:
    url: str
    status: int
    headers: dict
    content: bytes

    @property
    def text(self) -> str:
        ctype = self.headers.get("content-type", "")
        charset = "utf-8"
        if "charset=" in ctype:
            charset = ctype.split("charset=")[-1].split(";")[0].strip() or "utf-8"
        try:
            return self.content.decode(charset, errors="replace")
        except LookupError:
            return self.content.decode("utf-8", errors="replace")


async def system_resolver(host: str) -> list[str]:
    loop = asyncio.get_running_loop()
    infos = await loop.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    return sorted({info[4][0] for info in infos})


class HttpClient:
    def __init__(
        self,
        *,
        timeout: float = 15,
        max_retries: int = 2,
        max_concurrency: int = 5,
        max_requests: int = 250,
        provider_budgets: dict[str, int] | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        resolver=None,
        sleep=asyncio.sleep,
        max_bytes: int = 3_000_000,
        retry_after_cap: float = 20.0,
        backoff_base: float = 1.0,
    ):
        self._client = httpx.AsyncClient(
            timeout=timeout, transport=transport, follow_redirects=False,
            headers={"User-Agent": USER_AGENT},
        )
        self.max_retries = max_retries
        self.max_requests = max_requests
        self.provider_budgets = provider_budgets or {}
        self._sem = asyncio.Semaphore(max_concurrency)
        self._resolver = resolver or system_resolver
        self._sleep = sleep
        self.max_bytes = max_bytes
        self.retry_after_cap = retry_after_cap
        self.backoff_base = backoff_base
        self._cache: dict[str, Response] = {}
        self._dns: dict[str, list[str]] = {}
        self.requests_total = 0
        self.requests_by_provider: dict[str, int] = {}
        self.cache_hits = 0
        self.rate_limits: list[dict] = []
        self.request_log: list[dict] = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        await self._client.aclose()

    # ------------------------------------------------------------------ safety
    async def check_url(self, url: str) -> None:
        try:
            parts = urlsplit(url)
            port = parts.port
        except ValueError as e:
            raise FetchError("unsafe_url", f"unparseable URL ({e})", url=url)
        if parts.scheme not in ("http", "https"):
            raise FetchError("unsafe_url", "only http/https allowed", url=url)
        if parts.username or parts.password:
            raise FetchError("unsafe_url", "credentials in URL", url=url)
        host = (parts.hostname or "").lower().rstrip(".")
        if not host:
            raise FetchError("unsafe_url", "missing host", url=url)
        if port not in (None, 80, 443):
            raise FetchError("unsafe_url", f"non-standard port {port}", url=url)
        if host == "localhost" or host.endswith(BLOCKED_HOST_SUFFIXES):
            raise FetchError("unsafe_url", "local hostname", url=url)
        try:
            ips = [str(ipaddress.ip_address(host))]
        except ValueError:
            if host not in self._dns:
                try:
                    self._dns[host] = await self._resolver(host)
                except OSError as e:
                    raise FetchError("network", f"DNS resolution failed ({e})", url=url)
            ips = self._dns[host]
        if not ips:
            raise FetchError("network", "DNS returned no addresses", url=url)
        for ip in ips:
            if not ipaddress.ip_address(ip).is_global:
                raise FetchError("unsafe_url", "resolves to a non-public address", url=url)

    # ------------------------------------------------------------------ fetch
    async def get(self, url: str, *, provider: str, headers: dict | None = None,
                  use_cache: bool = True, timeout: float | None = None) -> Response:
        """GET with safety checks on every hop. Raises FetchError for any non-2xx/3xx result.
        `timeout` overrides the client timeout for slow APIs."""
        if use_cache and url in self._cache:
            self.cache_hits += 1
            return self._cache[url]
        current = url
        for _ in range(6):
            await self.check_url(current)
            resp = await self._request_with_retries(current, provider, headers, timeout)
            if resp.status in REDIRECT_CODES and resp.headers.get("location"):
                current = urljoin(current, resp.headers["location"])
                continue
            break
        else:
            raise FetchError("too_many_redirects", "more than 5 redirects", url=url)
        if resp.status >= 400:
            raise FetchError("http_error", f"HTTP {resp.status}", url=current, status=resp.status)
        if use_cache:
            self._cache[url] = resp
        return resp

    def _consume_budget(self, provider: str, url: str) -> None:
        used = self.requests_by_provider.get(provider, 0)
        limit = self.provider_budgets.get(provider)
        if self.requests_total >= self.max_requests:
            raise FetchError("budget_exhausted", "run request budget exhausted", url=url)
        if limit is not None and used >= limit:
            raise FetchError("budget_exhausted", f"{provider} request budget exhausted", url=url)
        self.requests_total += 1
        self.requests_by_provider[provider] = used + 1

    async def _request_with_retries(self, url: str, provider: str, headers: dict | None,
                                   timeout: float | None = None) -> Response:
        attempt = 0
        while True:
            self._consume_budget(provider, url)
            entry = {"provider": provider, "url": url, "attempt": attempt + 1, "status": None, "error": None}
            self.request_log.append(entry)
            wait: float | None = None
            try:
                async with self._sem:
                    resp = await self._send(url, headers, timeout)
            except httpx.TimeoutException:
                err = FetchError("timeout", "request timed out", url=url)
            except httpx.HTTPError as e:
                err = FetchError("network", type(e).__name__, url=url)
            except FetchError as e:
                entry["error"] = e.kind
                raise
            else:
                entry["status"] = resp.status
                if self._is_rate_limited(resp):
                    wait = self._retry_after(resp)
                    self.rate_limits.append({
                        "provider": provider, "url": url, "status": resp.status,
                        "retry_after_seconds": wait,
                        "remaining": resp.headers.get("x-ratelimit-remaining"),
                    })
                    if attempt < self.max_retries and (wait is None or wait <= self.retry_after_cap):
                        await self._sleep(wait if wait is not None else self._backoff(attempt))
                        attempt += 1
                        continue
                    entry["error"] = "rate_limited"
                    raise FetchError("rate_limited", f"HTTP {resp.status}", url=url, status=resp.status)
                if resp.status >= 500 and attempt < self.max_retries:
                    await self._sleep(self._backoff(attempt))
                    attempt += 1
                    continue
                return resp
            entry["error"] = err.kind
            if attempt >= self.max_retries:
                raise err
            await self._sleep(self._backoff(attempt))
            attempt += 1

    async def _send(self, url: str, headers: dict | None, timeout: float | None = None) -> Response:
        extra = {"timeout": timeout} if timeout else {}
        async with self._client.stream("GET", url, headers=headers, **extra) as r:
            size, chunks = 0, []
            async for chunk in r.aiter_bytes():
                size += len(chunk)
                if size > self.max_bytes:
                    raise FetchError("too_large", f"response exceeds {self.max_bytes} bytes", url=url)
                chunks.append(chunk)
            return Response(str(r.url), r.status_code, {k.lower(): v for k, v in r.headers.items()},
                            b"".join(chunks))

    def _backoff(self, attempt: int) -> float:
        return self.backoff_base * (2 ** attempt) + random.uniform(0, 0.25)

    @staticmethod
    def _is_rate_limited(resp: Response) -> bool:
        return resp.status == 429 or (resp.status == 403 and resp.headers.get("x-ratelimit-remaining") == "0")

    @staticmethod
    def _retry_after(resp: Response) -> float | None:
        value = resp.headers.get("retry-after")
        if value:
            if value.strip().isdigit():
                return float(value)
            try:
                return max(0.0, parsedate_to_datetime(value).timestamp() - time.time())
            except (TypeError, ValueError):
                return None
        reset = resp.headers.get("x-ratelimit-reset")
        if reset and reset.isdigit():
            return max(0.0, int(reset) - time.time())
        return None

    def stats(self) -> dict:
        return {
            "requests_total": self.requests_total,
            "requests_by_provider": dict(self.requests_by_provider),
            "cache_hits": self.cache_hits,
            "rate_limits": list(self.rate_limits),
        }
