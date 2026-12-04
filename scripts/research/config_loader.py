"""Load the skill configuration and normalize what Steps 02 and 03 need.

Standalone substitute for Step 01's creator context: nothing about the creator is
hardcoded here — every value comes from config/*.yaml.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import yaml

from scripts.utils.run_paths import SKILL_ROOT

DEFAULT_CONFIG_DIR = SKILL_ROOT / "config"
# Files whose content shapes research. Their fingerprint is pinned into the plan.
RESEARCH_CONFIG_FILES = (
    "creator-profile.yaml",
    "content-preferences.yaml",
    "research-sources.yaml",
    "publishing-capacity.yaml",
)
PROVIDERS = ("google_news", "official_feeds", "hacker_news", "github", "research_publications", "web_search")

DEFAULT_LIMITS = {
    "max_search_queries": 15,
    "max_raw_candidates": 150,
    "max_relevant_candidates": 40,
    "min_successful_source_families": 2,
    "request_timeout_seconds": 15,
    "max_retries": 2,
    "max_concurrent_requests": 5,
    "max_requests_per_run": 250,
    "max_article_extractions": 40,
    "max_search_window_hours": 720,
    "paid_research_budget_usd": 0,
}
DEFAULT_VERIFICATION = {
    "max_requests_per_run": 450,
    "max_evidence_requests_per_event": 6,
    "max_evidence_requests_total": 150,
    "max_url_hints": 40,
    "request_timeout_seconds": 15,
    "max_retries": 2,
    "max_concurrent_requests": 5,
    "max_response_bytes": 6_000_000,
    "evidence_text_chars": 12_000,
    "title_match_threshold": 0.85,
    "provider_budgets": {"url_resolution": 230, "evidence_pages": 160, "google_news": 15, "hacker_news": 40,
                         "github": 30, "research_publications": 5},
}
DEFAULT_FRESHNESS_HOURS = {"breaking_news": 24, "recent_news": 72, "trending_technology": 168}


class ConfigError(ValueError):
    pass


def load_yaml(path: Path) -> dict:
    data = yaml.safe_load(Path(path).read_text())
    if not isinstance(data, dict):
        raise ConfigError(f"{path} is not a YAML mapping")
    return data


def config_fingerprint(config_dir: Path = DEFAULT_CONFIG_DIR, files: tuple[str, ...] = RESEARCH_CONFIG_FILES) -> str:
    h = hashlib.sha256()
    for name in files:
        h.update(name.encode())
        h.update((Path(config_dir) / name).read_bytes())
    return "sha256:" + h.hexdigest()


def freshness_caps(freshness: dict, limits: dict) -> dict[str, float]:
    """Maximum search window (hours) allowed per freshness class."""
    caps = {}
    for cls, rule in freshness.items():
        rule = rule or {}
        caps[cls] = (rule.get("preferred_max_age_hours") or rule.get("discovery_window_hours")
                     or DEFAULT_FRESHNESS_HOURS.get(cls) or limits["max_search_window_hours"])
    for cls, hours in DEFAULT_FRESHNESS_HOURS.items():
        caps.setdefault(cls, hours)
    return caps


def _weights_error(items: list, label: str) -> list[str]:
    if not items or not all(isinstance(i, dict) and i.get("id") for i in items):
        return [f"{label}: a list of entries with ids is required"]
    ids = [i["id"] for i in items]
    errors = [f"{label}: duplicate id {i!r}" for i in sorted(set(ids)) if ids.count(i) > 1]
    weights = [i.get("weight") for i in items]
    if not all(isinstance(w, (int, float)) and not isinstance(w, bool) for w in weights) or sum(weights) != 100:
        errors.append(f"{label}: weights must be numbers totalling 100")
    return errors


def preference_errors(creator: dict, prefs: dict) -> list[str]:
    """What is wrong with the content preferences a user may edit (empty when they are usable).

    Checked before any research, so a bad edit stops the run at Step 01 with the file and key to fix."""
    errors = _weights_error(creator.get("content_categories") or [], "creator-profile.yaml: content_categories")
    errors += _weights_error(prefs.get("content_mix") or [], "content-preferences.yaml: content_mix")
    for key in ("primary_niche", "research_interests", "target_audience"):
        if not creator.get(key):
            errors.append(f"creator-profile.yaml: {key} is required")
    return errors


def preferences_summary(ctx: dict) -> str:
    """The content preferences that decide which news is fetched, as plain text for the user."""
    c, github = ctx["creator"], ctx["providers"]["github"]
    weighted = lambda items: [f"  {i['weight']:>3}%  {i.get('name') or i['id']}" for i in items]  # noqa: E731
    lines = [f"Niche: {c['primary_niche']}", "", "Content categories (creator-profile.yaml: content_categories)",
             *weighted(c["content_categories"]), "", "Content mix (content-preferences.yaml: content_mix)",
             *weighted(ctx["content_mix"]), "", "Topics researched (creator-profile.yaml: research_interests)",
             *(f"  - {t}" for t in c["research_interests"]), "", "Audience (creator-profile.yaml: target_audience)",
             *(f"  - {t}" for t in c["target_audience"]), "",
             "Official sources followed (research-sources.yaml: primary_sources.organizations)",
             "  " + ", ".join(o["name"] for o in ctx["organizations"]), "",
             "GitHub releases watched (research-sources.yaml: providers.github.release_repositories)",
             "  " + (", ".join(github.get("release_repositories") or []) or "none"), "",
             "Research providers on: " + ", ".join(n for n, p in ctx["providers"].items() if p["enabled"])]
    return "\n".join(lines)


def build_research_context(config_dir: Path = DEFAULT_CONFIG_DIR) -> dict:
    config_dir = Path(config_dir)
    try:
        creator = load_yaml(config_dir / "creator-profile.yaml")
        prefs = load_yaml(config_dir / "content-preferences.yaml")
        sources = load_yaml(config_dir / "research-sources.yaml")
        schedule = load_yaml(config_dir / "publishing-capacity.yaml")
        load_yaml(config_dir / "persistence-rules.yaml")   # must exist and parse; Step 04 reads it
    except FileNotFoundError as e:
        raise ConfigError(f"missing configuration file: {e.filename}")

    errors = preference_errors(creator, prefs)
    if errors:
        raise ConfigError("; ".join(errors))
    categories = creator["content_categories"]
    limits = {**DEFAULT_LIMITS, **(sources.get("limits") or {})}
    freshness = sources.get("freshness") or {}
    providers = sources.get("providers") or {}
    unknown = set(providers) - set(PROVIDERS)
    if unknown:
        raise ConfigError(f"research-sources.yaml: unknown providers {sorted(unknown)}")

    return {
        "config_fingerprint": config_fingerprint(config_dir),
        "timezone": schedule.get("timezone") or "UTC",
        "creator": {
            "primary_niche": creator.get("primary_niche"),
            "verified_expertise": creator.get("verified_expertise") or [],
            "research_interests": creator.get("research_interests") or [],
            "target_audience": creator.get("target_audience") or [],
            "brand_positioning": creator.get("brand_positioning"),
            "content_categories": [{"id": c["id"], "name": c.get("name"), "weight": c.get("weight")}
                                   for c in categories],
        },
        "content_mix": prefs.get("content_mix") or [],
        "language": prefs.get("language") or {},
        "research_rules": sources.get("research_rules") or {},
        "freshness": freshness,
        "freshness_caps": freshness_caps(freshness, limits),
        "organizations": (sources.get("primary_sources") or {}).get("organizations") or [],
        "secondary_sources": (sources.get("secondary_sources") or {}).get("sources") or [],
        "providers": {name: {"enabled": False, "paid": False, **(providers.get(name) or {})}
                      for name in PROVIDERS},
        "limits": limits,
        "verification": {**DEFAULT_VERIFICATION, **(sources.get("verification") or {}),
                         "provider_budgets": {**DEFAULT_VERIFICATION["provider_budgets"],
                                              **((sources.get("verification") or {}).get("provider_budgets") or {})}},
    }


# --------------------------------------------------------------------------- Step 04
SELECTION_CONFIG_FILES = RESEARCH_CONFIG_FILES + ("scoring-rules.yaml", "persistence-rules.yaml")


def build_selection_context(config_dir: Path = DEFAULT_CONFIG_DIR) -> dict:
    """The research context plus the validated Step 04 policy.

    Every scoring criterion, threshold and limit comes from config/; invalid or missing values
    raise ConfigError instead of being replaced with defaults.
    """
    config_dir = Path(config_dir)
    ctx = build_research_context(config_dir)
    try:
        scoring = load_yaml(config_dir / "scoring-rules.yaml")
        creator = load_yaml(config_dir / "creator-profile.yaml")
        prefs = load_yaml(config_dir / "content-preferences.yaml")
        schedule = load_yaml(config_dir / "publishing-capacity.yaml")
        persistence = load_yaml(config_dir / "persistence-rules.yaml")
    except FileNotFoundError as e:
        raise ConfigError(f"missing configuration file: {e.filename}")
    is_int = lambda v: isinstance(v, int) and not isinstance(v, bool)  # noqa: E731
    errors = []

    max_total = scoring.get("max_total_score")
    criteria = scoring.get("criteria") or []
    if not is_int(max_total) or max_total <= 0:
        errors.append("scoring-rules.yaml: max_total_score must be a positive integer")
    if not criteria or not all(isinstance(c, dict) and c.get("id") and is_int(c.get("max_score"))
                               and c["max_score"] > 0 for c in criteria):
        errors.append("scoring-rules.yaml: criteria need an id and a positive integer max_score")
    else:
        ids = [c["id"] for c in criteria]
        errors += [f"scoring-rules.yaml: duplicate criterion {i!r}" for i in sorted(set(ids)) if ids.count(i) > 1]
        if is_int(max_total) and sum(c["max_score"] for c in criteria) != max_total:
            errors.append("scoring-rules.yaml: criteria max_score values must total max_total_score")

    bands = scoring.get("thresholds") or []
    if not all(isinstance(b, dict) and b.get("band") and is_int(b.get("min")) and is_int(b.get("max"))
               and b["min"] <= b["max"] for b in bands) or not bands:
        errors.append("scoring-rules.yaml: thresholds need band, min and max (integers, min <= max)")
    else:
        ordered = sorted(bands, key=lambda b: b["min"])
        if ordered[0]["min"] != 0 or ordered[-1]["max"] != max_total or any(
                b["min"] != a["max"] + 1 for a, b in zip(ordered, ordered[1:])):
            errors.append("scoring-rules.yaml: thresholds must be contiguous bands covering 0..max_total_score")
        if "reject" not in {b["band"] for b in bands}:
            errors.append("scoring-rules.yaml: thresholds need a 'reject' band")
    min_score = scoring.get("minimum_selection_score")
    if not is_int(min_score) or not is_int(max_total) or not 0 <= min_score <= max_total:
        errors.append("scoring-rules.yaml: minimum_selection_score must be an integer within 0..max_total_score")

    generation = prefs.get("generation") or {}
    if not is_int(generation.get("max_posts_per_run")) or generation["max_posts_per_run"] < 1:
        errors.append("content-preferences.yaml: generation.max_posts_per_run must be a positive integer")
    for key in ("allow_fewer_posts", "allow_skip_run"):
        if not isinstance(generation.get(key), bool):
            errors.append(f"content-preferences.yaml: generation.{key} must be true or false")

    frequency = schedule.get("frequency") or {}
    for key in ("default_posts_per_day", "max_posts_per_day", "max_advance_days"):
        if not isinstance(frequency.get(key), (int, float)) or isinstance(frequency.get(key), bool):
            errors.append(f"publishing-capacity.yaml: frequency.{key} must be a number")
    days_per_run = frequency.get("days_per_run")
    if not isinstance(days_per_run, int) or isinstance(days_per_run, bool) or days_per_run < 1:
        errors.append("publishing-capacity.yaml: frequency.days_per_run must be a positive integer")
    elif isinstance(frequency.get("max_advance_days"), (int, float)) and days_per_run > frequency["max_advance_days"]:
        errors.append("publishing-capacity.yaml: frequency.days_per_run cannot exceed max_advance_days")
    windows = schedule.get("publishing_windows") or []
    if not windows or not all(isinstance(w, dict) and w.get("start") and w.get("end") for w in windows):
        errors.append("publishing-capacity.yaml: publishing_windows need start and end times")
    if not creator.get("brand_positioning"):
        errors.append("creator-profile.yaml: brand_positioning is required")
    errors += _persistence_errors(persistence, ctx["freshness"])
    if errors:
        raise ConfigError("; ".join(errors))

    identity = creator.get("creator") or {}
    ctx["selection"] = {
        "config_fingerprint": config_fingerprint(config_dir, SELECTION_CONFIG_FILES),
        "criteria": [{"id": c["id"], "name": c.get("name"), "max_score": c["max_score"], "note": c.get("note")}
                     for c in criteria],
        "max_total_score": max_total,
        "thresholds": sorted(({"band": b["band"], "min": b["min"], "max": b["max"]} for b in bands),
                             key=lambda b: -b["min"]),
        "minimum_selection_score": min_score,
        "scoring_rules": scoring.get("scoring_rules") or {},
        "hard_rejections": scoring.get("hard_rejections") or [],
        "generation": {k: generation[k] for k in ("max_posts_per_run", "allow_fewer_posts", "allow_skip_run")},
        "content_mix": [{"id": m["id"], "name": m.get("name"), "weight": m["weight"]} for m in prefs["content_mix"]],
        "creator": {
            "professional_identity": identity.get("professional_identity") or [],
            "companies": identity.get("companies") or [],
            "experience_years": identity.get("experience_years"),
            "brand_objectives": creator.get("brand_objectives") or [],
            "authenticity": creator.get("authenticity") or {},
        },
        "content_preferences": {
            "voice": prefs.get("voice") or {},
            "value_requirements": prefs.get("value_requirements") or [],
            "analysis_questions": prefs.get("analysis_questions") or [],
            "writing_restrictions": (prefs.get("writing_restrictions") or {}).get("avoid") or [],
            "quality_gates": prefs.get("quality_gates") or {},
        },
        "publishing": {
            "timezone": schedule.get("timezone") or "UTC",
            # posts_per_run: how many posts one run prepares (Steps 04-07 share this limit)
            "frequency": {**{k: frequency[k] for k in ("default_posts_per_day", "max_posts_per_day",
                                                       "max_advance_days", "days_per_run")},
                          "posts_per_run": int(frequency["default_posts_per_day"]) * frequency["days_per_run"]},
            "publishing_windows": [{"id": w.get("id"), "start": w["start"], "end": w["end"],
                                    "preferred_time": w.get("preferred_time")} for w in windows],
        },
    }
    ctx["persistence"] = persistence
    return ctx


PERSISTENCE_SECTIONS = ("creator_id", "provider", "google_sheets", "worksheets", "evidence_storage", "backlog",
                        "reverification_after_days", "reservations", "replacement_policy", "slots", "safety")
WORKSHEET_KEYS = ("topic_backlog", "publishing_queue", "published_history", "execution_logs", "archive")


def _persistence_errors(p: dict, freshness: dict) -> list[str]:
    """persistence-rules.yaml: every section present and typed; no defaults are invented."""
    name = "persistence-rules.yaml"
    missing = [k for k in PERSISTENCE_SECTIONS if p.get(k) in (None, "", {})]
    if missing:
        return [f"{name}: missing {', '.join(missing)}"]
    errors = []
    pos_int = lambda v: isinstance(v, int) and not isinstance(v, bool) and v > 0  # noqa: E731
    if p["provider"].get("default") not in ("google_sheets", "local"):
        errors.append(f"{name}: provider.default must be google_sheets or local")
    titles = [p["worksheets"].get(k) for k in WORKSHEET_KEYS]
    if not all(isinstance(t, str) and t.strip() for t in titles) or len(set(titles)) != len(titles):
        errors.append(f"{name}: worksheets needs five distinct titles ({', '.join(WORKSHEET_KEYS)})")
    gs = p["google_sheets"]
    for key in ("max_attempts", "default_timeout_seconds", "max_cell_chars"):
        if not pos_int(gs.get(key)):
            errors.append(f"{name}: google_sheets.{key} must be a positive integer")
    b = p["backlog"]
    for key in ("max_active_topics", "max_pool_backlog_topics", "significant_score_change"):
        if not pos_int(b.get(key)):
            errors.append(f"{name}: backlog.{key} must be a positive integer")
    unknown = sorted(set(p["reverification_after_days"]) - set(freshness))
    if unknown or not all(pos_int(v) for v in p["reverification_after_days"].values()):
        errors.append(f"{name}: reverification_after_days must map freshness classes to positive days"
                      + (f" (unknown: {unknown})" if unknown else ""))
    if not pos_int(p["reservations"].get("ttl_hours")):
        errors.append(f"{name}: reservations.ttl_hours must be a positive integer")
    for key in ("generated_not_approved",):
        if p["replacement_policy"].get(key) not in ("preserve", "reconsider"):
            errors.append(f"{name}: replacement_policy.{key} must be preserve or reconsider")
    if p["safety"].get("on_history_unavailable") != "block":
        errors.append(f"{name}: safety.on_history_unavailable supports only 'block'")
    return errors
