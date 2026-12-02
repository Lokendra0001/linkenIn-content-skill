"""Load and validate config/format-selection.yaml for Step 06.

Every format, subtype, criterion and capability comes from config; invalid or missing values raise
ConfigError instead of being replaced with defaults.
"""

from __future__ import annotations

from pathlib import Path

from scripts.research.config_loader import DEFAULT_CONFIG_DIR, ConfigError, load_yaml

CONFIG_FILE = "format-selection.yaml"
CAPABILITY_KINDS = ("local_tool", "local_service", "hosted_api")
COST_CLASSES = ("free_local", "free_tier", "paid", "unknown")
REQUIREMENT_KEYS = ("binary", "path", "glob", "python_module", "env")
SUBTYPE_FLAGS = ("synthetic", "requires_dated_claims", "requires_verified_data", "requires_authentic_source",
                 "requires_resource_url")


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _requirement_ok(r) -> bool:
    if not isinstance(r, dict):
        return False
    if "any_of" in r:
        return isinstance(r["any_of"], list) and bool(r["any_of"]) and all(_requirement_ok(x) for x in r["any_of"])
    return len(r) == 1 and next(iter(r)) in REQUIREMENT_KEYS and isinstance(next(iter(r.values())), str)


def load_format_config(config_dir: Path = DEFAULT_CONFIG_DIR) -> dict:
    try:
        cfg = load_yaml(Path(config_dir) / CONFIG_FILE)
    except FileNotFoundError as e:
        raise ConfigError(f"missing configuration file: {e.filename}")
    name, errors = CONFIG_FILE, []

    media = cfg.get("publishing_media_types")
    if not isinstance(media, dict) or not media:
        errors.append(f"{name}: publishing_media_types must map each publishing format to its settings")
        media = {}
    for mid, m in media.items():
        count = (m or {}).get("asset_count") or {}
        if not (m or {}).get("linkedin_content") or not (_is_int(count.get("min")) and _is_int(count.get("max"))
                                                          and 0 <= count["min"] <= count["max"]):
            errors.append(f"{name}: publishing_media_types.{mid} needs linkedin_content and asset_count min <= max")

    subtypes = cfg.get("asset_subtypes")
    if not isinstance(subtypes, dict) or not subtypes:
        errors.append(f"{name}: asset_subtypes are required")
        subtypes = {}

    caps = cfg.get("generation_capabilities") or []
    cap_ids = [c.get("id") for c in caps if isinstance(c, dict)]
    if not caps or len(cap_ids) != len(caps) or not all(cap_ids):
        errors.append(f"{name}: generation_capabilities need an id each")
    errors += [f"{name}: duplicate capability {i!r}" for i in sorted(set(cap_ids)) if cap_ids.count(i) > 1]
    for c in caps:
        cid = c.get("id")
        if c.get("kind") not in CAPABILITY_KINDS:
            errors.append(f"{name}: capability {cid}: kind must be one of {CAPABILITY_KINDS}")
        if c.get("cost_class") not in COST_CLASSES:
            errors.append(f"{name}: capability {cid}: cost_class must be one of {COST_CLASSES}")
        if not isinstance(c.get("enabled"), bool):
            errors.append(f"{name}: capability {cid}: enabled must be true or false")
        if not isinstance(c.get("requires"), list) or not all(_requirement_ok(r) for r in c["requires"]):
            errors.append(f"{name}: capability {cid}: requires must list binary, path, glob, python_module, env or any_of "
                          "entries")

    for sid, s in subtypes.items():
        routes = (s or {}).get("production_routes")
        if not isinstance(routes, list) or not routes or not all(isinstance(r, list) for r in routes):
            errors.append(f"{name}: asset_subtypes.{sid} needs production_routes (lists of capability ids)")
            continue
        for r in routes:
            for cid in r:
                if cid not in cap_ids:
                    errors.append(f"{name}: asset_subtypes.{sid} uses unknown capability {cid!r}")
        for flag in SUBTYPE_FLAGS:
            if flag in s and not isinstance(s[flag], bool):
                errors.append(f"{name}: asset_subtypes.{sid}.{flag} must be true or false")

    formats = cfg.get("formats") or []
    fids = [f.get("id") for f in formats if isinstance(f, dict)]
    if not formats or len(fids) != len(formats) or not all(fids):
        errors.append(f"{name}: formats need an id each")
    errors += [f"{name}: duplicate format {i!r}" for i in sorted(set(fids)) if fids.count(i) > 1]
    for f in formats:
        if not isinstance(f.get("enabled"), bool):
            errors.append(f"{name}: format {f.get('id')}: enabled must be true or false")
        for m in f.get("media_types") or [None]:
            if m not in media:
                errors.append(f"{name}: format {f.get('id')}: unknown publishing media type {m!r}")
        for s in f.get("asset_subtypes") or [None]:
            if s not in subtypes:
                errors.append(f"{name}: format {f.get('id')}: unknown asset subtype {s!r}")
    owners = [s for f in formats for s in f.get("asset_subtypes") or []]
    errors += [f"{name}: asset subtype {s!r} belongs to more than one format" for s in sorted(set(owners))
               if owners.count(s) > 1]
    errors += [f"{name}: asset subtype {s!r} belongs to no format" for s in subtypes if s not in owners]
    if not any(f.get("enabled") for f in formats):
        errors.append(f"{name}: at least one format must be enabled")

    scoring = cfg.get("scoring") or {}
    max_total, criteria = scoring.get("max_total_score"), scoring.get("criteria") or []
    if not _is_int(max_total) or max_total <= 0:
        errors.append(f"{name}: scoring.max_total_score must be a positive integer")
    if not criteria or not all(isinstance(c, dict) and c.get("id") and _is_int(c.get("max_score"))
                               and c["max_score"] > 0 for c in criteria):
        errors.append(f"{name}: scoring.criteria need an id and a positive integer max_score")
    else:
        ids = [c["id"] for c in criteria]
        errors += [f"{name}: duplicate criterion {i!r}" for i in sorted(set(ids)) if ids.count(i) > 1]
        if _is_int(max_total) and sum(c["max_score"] for c in criteria) != max_total:
            errors.append(f"{name}: scoring.criteria max_score values must total max_total_score")
    minimum = scoring.get("minimum_selection_score")
    if not _is_int(minimum) or not _is_int(max_total) or not 0 <= minimum <= max_total:
        errors.append(f"{name}: scoring.minimum_selection_score must be an integer within 0..max_total_score")

    policy = cfg.get("production_policy") or {}
    for key in ("allow_paid_providers", "unverified_primary_needs_available_fallback"):
        if not isinstance(policy.get(key), bool):
            errors.append(f"{name}: production_policy.{key} must be true or false")
    mix = cfg.get("format_mix") or {}
    known = {f.get("id") for f in formats if f.get("enabled")}
    for key in ("exactly", "at_most"):
        for fid, n in (mix.get(key) or {}).items():
            if fid not in known or not _is_int(n) or n < 0:
                errors.append(f"{name}: format_mix.{key}.{fid} must be an enabled format with a count >= 0")
    if mix and (not _is_int(mix.get("applies_from_posts")) or mix["applies_from_posts"] < 1):
        errors.append(f"{name}: format_mix.applies_from_posts must be a positive integer")
    if errors:
        raise ConfigError("; ".join(errors))

    return {
        "publishing_media_types": media,
        "formats": [{"id": f["id"], "enabled": f["enabled"], "media_types": list(f["media_types"]),
                     "asset_subtypes": list(f["asset_subtypes"]), "guidance": f.get("guidance")} for f in formats],
        "asset_subtypes": {sid: {"format": next(f["id"] for f in formats if sid in f["asset_subtypes"]),
                                 "production_routes": [list(r) for r in s["production_routes"]],
                                 "purpose": s.get("purpose"),
                                 **{flag: bool(s.get(flag, False)) for flag in SUBTYPE_FLAGS}}
                           for sid, s in subtypes.items()},
        "scoring": {"max_total_score": max_total, "minimum_selection_score": minimum,
                    "criteria": [{"id": c["id"], "max_score": c["max_score"], "note": c.get("note")}
                                 for c in criteria]},
        "generation_capabilities": caps,
        "production_policy": policy,
        "creative_freedom": cfg.get("creative_freedom") or {},
        "format_bias": cfg.get("format_bias") or {},
        "format_mix": mix,
        "selection_factors": cfg.get("selection_factors") or [],
        "fallback": cfg.get("fallback") or {},
    }
