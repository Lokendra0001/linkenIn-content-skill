"""Shared test helpers. No test here touches the network: HTTP goes through
httpx.MockTransport and DNS through a fake resolver."""

from __future__ import annotations

import re
import sys
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path

import httpx
import pytest

SKILL_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL_ROOT))

from scripts.research.config_loader import build_research_context  # noqa: E402
from scripts.utils.http_client import HttpClient  # noqa: E402

FIXTURES = SKILL_ROOT / "tests" / "fixtures" / "research"
PUBLIC_IP = "93.184.216.34"
PLACEHOLDER = re.compile(r"\{\{(rfc|iso|epoch):([+-]?\d+)\}\}")


def render(name: str, now: datetime) -> str:
    """Load a fixture, replacing {{rfc|iso|epoch:±hours}} with times relative to `now`."""
    def sub(m):
        dt = now + timedelta(hours=int(m.group(2)))
        kind = m.group(1)
        if kind == "rfc":
            return format_datetime(dt)
        if kind == "iso":
            return dt.isoformat().replace("+00:00", "Z")
        return str(int(dt.timestamp()))
    return PLACEHOLDER.sub(sub, (FIXTURES / name).read_text())


async def fake_resolver(host: str) -> list[str]:
    return [PUBLIC_IP]


async def no_sleep(_seconds):
    return None


class Router:
    """Maps URL prefixes to responses: (status, body[, headers]) tuples or callables."""

    def __init__(self, routes: dict | None = None, default=(404, "not found")):
        self.routes, self.default, self.calls = dict(routes or {}), default, []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.calls.append(request)
        match = max((p for p in self.routes if url.startswith(p)), key=len, default=None)
        spec = self.routes[match] if match else self.default
        if callable(spec):
            spec = spec(request)
        if isinstance(spec, Exception):
            raise spec
        status, body, *rest = spec
        headers = rest[0] if rest else {}
        if isinstance(body, (dict, list)):
            return httpx.Response(status, json=body, headers=headers)
        return httpx.Response(status, content=body.encode() if isinstance(body, str) else body, headers=headers)

    def count(self, prefix: str) -> int:
        return sum(str(r.url).startswith(prefix) for r in self.calls)


def make_client(router: Router, **kw) -> HttpClient:
    kw.setdefault("sleep", no_sleep)
    kw.setdefault("resolver", fake_resolver)
    return HttpClient(transport=httpx.MockTransport(router), **kw)


# The real-run fixtures (tests/fixtures/real-run) carry absolute use_by dates from 30 Nov - 3 Dec 2026; the test
# clock is pinned inside that window so the suite does not start failing as the calendar moves on.
FIXED_NOW = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def now():
    return FIXED_NOW


class _PinnedMeta(type(datetime)):
    def __instancecheck__(cls, obj):          # real datetimes still pass isinstance checks in the step code
        return isinstance(obj, datetime)


class _PinnedDatetime(datetime, metaclass=_PinnedMeta):
    """datetime whose now() is the test clock, so the step code (which reads the real clock) agrees with the
    fixtures' fixed dates instead of drifting as the calendar moves on."""

    @classmethod
    def now(cls, tz=None):
        return FIXED_NOW.astimezone(tz) if tz else FIXED_NOW.replace(tzinfo=None)


@pytest.fixture(autouse=True)
def _pin_clock(monkeypatch):
    for name, mod in list(sys.modules.items()):
        if name.startswith("scripts.") and getattr(mod, "datetime", None) is datetime:
            monkeypatch.setattr(mod, "datetime", _PinnedDatetime)


@pytest.fixture
def ctx():
    return build_research_context()


def query(id="q01", text="AI agents", category="ai_automation", freshness_class="recent_news",
          window_hours=72, providers=("google_news",), **extra):
    return {"id": id, "text": text, "category": category, "freshness_class": freshness_class,
            "window_hours": window_hours, "providers": list(providers), "rationale": "test", **extra}


@pytest.fixture(autouse=True)
def _isolated_content_history(tmp_path, monkeypatch):
    """Steps 05-07 read exported history from the state store; tests never read the real `.persistence/`."""
    from scripts.persistence import content_history
    from scripts.persistence.store import LocalStore
    monkeypatch.setattr(content_history, "open_store",
                        lambda cfg, *a, **k: LocalStore(cfg, tmp_path / "history-store"))


@pytest.fixture(autouse=True)
def one_day_batches(monkeypatch):
    """The scenarios are written for one post per run; the real config prepares several days per run
    (publishing-capacity.yaml frequency.days_per_run). Tests of the batch size set it themselves."""
    from scripts.research import config_loader
    real = config_loader.load_yaml

    def load(path, *a, **kw):
        data = real(path, *a, **kw)
        if Path(path).name == "publishing-capacity.yaml":
            data["frequency"]["days_per_run"] = 1
        return data
    monkeypatch.setattr(config_loader, "load_yaml", load)
