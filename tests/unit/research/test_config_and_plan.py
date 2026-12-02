import shutil
from datetime import date, datetime, timezone

import pytest
import yaml
from conftest import SKILL_ROOT, query

from scripts.research.config_loader import ConfigError, build_research_context, preferences_summary
from scripts.research.plan import PlanError, build_fallback_plan, validate_plan

RUN_ID = "2026-11-30-050000-abcdef"


def plan_for(ctx, **kw):
    p = {"schema_version": "1.0", "run_id": RUN_ID, "planner": "claude", "created_at": "2026-11-30T10:30:00+05:30",
         "local_date": "2026-11-30", "timezone": ctx["timezone"], "config_fingerprint": ctx["config_fingerprint"],
         "rationale": "test plan", "queries": [query()]}
    p.update(kw)
    return p


@pytest.fixture
def config_copy(tmp_path):
    dst = tmp_path / "config"
    shutil.copytree(SKILL_ROOT / "config", dst)
    return dst


def test_context_comes_from_yaml(ctx):
    creator = yaml.safe_load((SKILL_ROOT / "config" / "creator-profile.yaml").read_text())
    assert ctx["creator"]["primary_niche"] == creator["primary_niche"]
    assert ctx["creator"]["research_interests"] == creator["research_interests"]
    assert [c["id"] for c in ctx["creator"]["content_categories"]] == [c["id"] for c in creator["content_categories"]]
    assert ctx["timezone"] == "Asia/Kolkata"
    assert ctx["limits"]["paid_research_budget_usd"] == 0
    assert ctx["freshness_caps"]["breaking_news"] == 24 and ctx["freshness_caps"]["recent_news"] == 72


def test_context_follows_a_different_creator(config_copy):
    path = config_copy / "creator-profile.yaml"
    data = yaml.safe_load(path.read_text())
    data["primary_niche"] = "Climate tech"
    data["research_interests"] = ["Battery storage"]
    path.write_text(yaml.safe_dump(data))
    ctx = build_research_context(config_copy)
    assert ctx["creator"]["primary_niche"] == "Climate tech"
    assert ctx["config_fingerprint"] != build_research_context()["config_fingerprint"]


@pytest.mark.parametrize("file, edit, message", [
    ("creator-profile.yaml", lambda d: d["content_categories"][0].__setitem__("weight", 60), "content_categories: weights"),
    ("content-preferences.yaml", lambda d: d["content_mix"].pop(), "content_mix: weights"),
    ("creator-profile.yaml", lambda d: d.__setitem__("research_interests", []), "research_interests is required"),
])
def test_a_bad_preference_edit_blocks_before_research(config_copy, file, edit, message):
    path = config_copy / file
    data = yaml.safe_load(path.read_text())
    edit(data)
    path.write_text(yaml.safe_dump(data))
    with pytest.raises(ConfigError, match=message):
        build_research_context(config_copy)


def test_preferences_summary_shows_what_the_user_set(config_copy):
    path = config_copy / "creator-profile.yaml"
    data = yaml.safe_load(path.read_text())
    data["primary_niche"] = "Climate tech"
    data["research_interests"] = ["Battery storage"]
    data["content_categories"] = [{"id": "storage", "name": "Energy storage", "weight": 100}]
    path.write_text(yaml.safe_dump(data))
    text = preferences_summary(build_research_context(config_copy))
    assert "Niche: Climate tech" in text and "100%  Energy storage" in text and "- Battery storage" in text


def test_missing_config_file(config_copy):
    (config_copy / "research-sources.yaml").unlink()
    with pytest.raises(ConfigError, match="missing configuration file"):
        build_research_context(config_copy)


def test_unknown_provider_rejected(config_copy):
    path = config_copy / "research-sources.yaml"
    data = yaml.safe_load(path.read_text())
    data["providers"]["serpapi"] = {"enabled": True, "paid": True}
    path.write_text(yaml.safe_dump(data))
    with pytest.raises(ConfigError, match="unknown providers"):
        build_research_context(config_copy)


def test_valid_plan_and_window_clamp(ctx):
    plan, warnings = validate_plan(plan_for(ctx, queries=[query(freshness_class="breaking_news", window_hours=100)]), ctx)
    assert plan["queries"][0]["window_hours"] == 24
    assert any("clamped" in w for w in warnings)
    assert plan["effective_limits"]["max_search_queries"] == 15


def test_plan_cannot_raise_limits_or_exceed_query_budget(ctx):
    with pytest.raises(PlanError, match="raises the configured limit"):
        validate_plan(plan_for(ctx, limits={"max_raw_candidates": 1000}), ctx)
    with pytest.raises(PlanError, match="exceed max_search_queries"):
        validate_plan(plan_for(ctx, queries=[query(id=f"q{i}") for i in range(16)]), ctx)


def test_plan_lowering_limits_is_allowed(ctx):
    plan, _ = validate_plan(plan_for(ctx, limits={"max_raw_candidates": 50}), ctx)
    assert plan["effective_limits"]["max_raw_candidates"] == 50


def test_plan_rejects_stale_fingerprint_and_unknown_category(ctx):
    with pytest.raises(PlanError, match="config_fingerprint"):
        validate_plan(plan_for(ctx, config_fingerprint="sha256:" + "0" * 64), ctx)
    with pytest.raises(PlanError, match="unknown category"):
        validate_plan(plan_for(ctx, queries=[query(category="crypto")]), ctx)


def test_plan_schema_errors(ctx):
    bad = plan_for(ctx)
    del bad["queries"][0]["rationale"]
    with pytest.raises(PlanError, match="schema"):
        validate_plan(bad, ctx)


def test_disabled_and_paid_providers_are_dropped(ctx):
    ctx["providers"]["web_search"].update(enabled=True, paid=True)
    plan, warnings = validate_plan(plan_for(ctx, queries=[query(providers=["google_news", "web_search"])]), ctx)
    assert plan["queries"][0]["providers"] == ["google_news"]
    assert any("paid_provider_not_authorized" in w for w in warnings)


def test_fallback_plan_rotates_by_date(ctx):
    a = build_fallback_plan(ctx, run_id=RUN_ID, now_local=datetime(2026, 11, 30, tzinfo=timezone.utc))
    b = build_fallback_plan(ctx, run_id=RUN_ID, now_local=datetime(2026, 12, 1, tzinfo=timezone.utc))
    assert [q["text"] for q in a["queries"]] != [q["text"] for q in b["queries"]]
    assert set(q["text"] for q in a["queries"]) <= set(ctx["creator"]["research_interests"])
    validate_plan(a, ctx)
    assert a["local_date"] == date(2026, 11, 30).isoformat()
