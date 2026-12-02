"""Research plan validation and the unattended fallback planner.

Claude writes the research plan (see steps/02-market-research.md). This module only checks
it against the configuration: query budget, freshness caps, known categories, enabled and
authorized providers, and limits that may be lowered but never raised.
"""

from __future__ import annotations

import copy

from scripts.research.schema import validate_document

QUERY_PROVIDERS = ("google_news", "hacker_news", "github", "research_publications", "web_search")


class PlanError(ValueError):
    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = errors


def provider_authorized(name: str, ctx: dict) -> tuple[bool, str | None]:
    cfg = ctx["providers"].get(name) or {}
    if not cfg.get("enabled"):
        return False, "disabled_in_config"
    if cfg.get("paid") and float(ctx["limits"].get("paid_research_budget_usd") or 0) <= 0:
        return False, "paid_provider_not_authorized"
    return True, None


def validate_plan(plan: dict, ctx: dict) -> tuple[dict, list[str]]:
    """Return (normalized plan, warnings). Raises PlanError on violations."""
    errors = [f"schema: {e}" for e in validate_document(plan, "research_plan")]
    if errors:
        raise PlanError(errors)
    plan, warnings = copy.deepcopy(plan), []
    if plan["config_fingerprint"] != ctx["config_fingerprint"]:
        errors.append("config_fingerprint does not match the current configuration; rebuild the plan")

    limits = dict(ctx["limits"])
    for key, value in (plan.get("limits") or {}).items():
        if key not in limits:
            errors.append(f"limits.{key} is not a known limit")
        elif value > limits[key]:
            errors.append(f"limits.{key}={value} raises the configured limit {limits[key]}")
        else:
            limits[key] = value
    plan["effective_limits"] = limits

    queries = plan["queries"]
    if len(queries) > limits["max_search_queries"]:
        errors.append(f"{len(queries)} queries exceed max_search_queries={limits['max_search_queries']}")
    ids = [q["id"] for q in queries]
    if len(ids) != len(set(ids)):
        errors.append("query ids must be unique")
    categories = {c["id"] for c in ctx["creator"]["content_categories"]}
    caps = ctx["freshness_caps"]
    for q in queries:
        if q.get("category") is not None and q["category"] not in categories:
            errors.append(f"{q['id']}: unknown category {q['category']!r}")
        if q["freshness_class"] not in caps:
            errors.append(f"{q['id']}: unknown freshness_class {q['freshness_class']!r}")
            continue
        cap = min(caps[q["freshness_class"]], limits["max_search_window_hours"])
        if q["window_hours"] > cap:
            warnings.append(f"{q['id']}: window {q['window_hours']}h clamped to {cap}h ({q['freshness_class']})")
            q["window_hours"] = cap
        usable = []
        for p in q["providers"]:
            ok, reason = provider_authorized(p, ctx)
            if ok:
                usable.append(p)
            else:
                warnings.append(f"{q['id']}: provider {p} skipped ({reason})")
        q["providers"] = usable
    for key, window_key in (("official_feeds", "window_hours"), ("github", "release_window_hours")):
        spec = plan.get(key) or {}
        cls = spec.get("freshness_class", "recent_news")
        if cls not in caps:
            errors.append(f"{key}: unknown freshness_class {cls!r}")
            continue
        cap = min(caps[cls], limits["max_search_window_hours"])
        if spec.get(window_key) and spec[window_key] > cap:
            warnings.append(f"{key}: window {spec[window_key]}h clamped to {cap}h ({cls})")
            spec[window_key] = cap
    if errors:
        raise PlanError(errors)
    return plan, warnings


def build_fallback_plan(ctx: dict, *, run_id: str, now_local) -> dict:
    """Config-derived plan for unattended runs without Claude planning.

    Rotates through the configured research interests by date so consecutive runs do not
    repeat the same query set. It cannot judge current events — that is Claude's job — so
    the report carries a warning whenever this planner is used.
    """
    interests = list(ctx["creator"]["research_interests"])
    limits = ctx["limits"]
    n = min(len(interests), limits["max_search_queries"], 12)
    if not interests:
        raise PlanError(["creator-profile.yaml has no research_interests to plan from"])
    start = (now_local.toordinal() * n) % len(interests)
    picked = [interests[(start + i) % len(interests)] for i in range(n)]
    window = min(ctx["freshness_caps"]["recent_news"], limits["max_search_window_hours"])
    queries = []
    for i, text in enumerate(picked, 1):
        providers = ["google_news", "hacker_news"] + (["github"] if i <= 4 else [])
        queries.append({"id": f"q{i:02d}", "text": text, "category": None, "freshness_class": "recent_news",
                        "window_hours": window, "providers": providers,
                        "rationale": "configured research interest (date-rotated fallback)"})
    return {
        "schema_version": "1.0", "run_id": run_id, "planner": "config_fallback",
        "created_at": now_local.isoformat(timespec="seconds"), "local_date": now_local.date().isoformat(),
        "timezone": ctx["timezone"], "config_fingerprint": ctx["config_fingerprint"],
        "rationale": "No Claude-authored plan supplied; rotated configured research interests.",
        "queries": queries,
        "official_feeds": {"enabled": True, "organizations": [], "window_hours": window},
        "hacker_news": {"top_stories": ctx["providers"]["hacker_news"].get("top_stories", 0)},
        "github": {"release_repositories": [], "release_window_hours": window},
    }
