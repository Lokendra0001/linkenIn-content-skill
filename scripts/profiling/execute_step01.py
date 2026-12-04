#!/usr/bin/env python3
"""Step 01 — Creator Profiling: load and check the creator configuration and write the run's creator context.

    .venv/bin/python scripts/profiling/execute_step01.py --new-run      # or --run-id <id>

Writes runs/<run-id>/step-01/data/creator_context.json (schema: schemas/creator-profile.schema.json) and
step-01/summary.md. Exit 0 = ready, 2 = blocked (a config file or field to fix; nothing is guessed).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.research.config_loader import ConfigError, DEFAULT_CONFIG_DIR, build_research_context, load_yaml  # noqa: E402
from scripts.research.date_normalizer import iso, local_now, utcnow  # noqa: E402
from scripts.utils.run_paths import (DEFAULT_RUNS_DIR, create_run, resolve_run, step_data_dir,  # noqa: E402
                                     update_step_status, write_json)

STEP = "01"
SCHEMA_VERSION = "1.0"


def profile_checks(creator: dict, prefs: dict, schedule: dict) -> list[dict]:
    """The Step 01 validation rules that config_loader does not already enforce."""
    auth = creator.get("authenticity") or {}
    tz = schedule.get("timezone")
    try:
        tz_ok = bool(tz) and ZoneInfo(tz) is not None
    except (ZoneInfoNotFoundError, ValueError):
        tz_ok = False
    rules = [
        ("verified_expertise", bool(creator.get("verified_expertise")),
         "creator-profile.yaml: verified_expertise lists at least one skill"),
        ("research_interests", bool(creator.get("research_interests")),
         "creator-profile.yaml: research_interests is not empty"),
        ("target_audience", bool(creator.get("target_audience")), "creator-profile.yaml: target_audience is not empty"),
        ("primary_niche", bool(creator.get("primary_niche")), "creator-profile.yaml: primary_niche is set"),
        ("interests_not_expertise", auth.get("present_interests_as_expertise") is False,
         "creator-profile.yaml: authenticity.present_interests_as_expertise is false"),
        ("never_fabricate", bool(auth.get("never_fabricate")), "creator-profile.yaml: authenticity.never_fabricate is set"),
        ("voice", bool(prefs.get("voice")), "content-preferences.yaml: voice is set"),
        ("timezone", tz_ok, f"publishing-capacity.yaml: timezone is a valid IANA name (got {tz!r})"),
    ]
    return [{"name": n, "passed": ok, "detail": d} for n, ok, d in rules]


def build_context(run_id: str, config_dir: Path) -> dict:
    started = utcnow()
    try:
        ctx = build_research_context(config_dir)              # weights, categories, providers
        creator = load_yaml(config_dir / "creator-profile.yaml")
        prefs = load_yaml(config_dir / "content-preferences.yaml")
        schedule = load_yaml(config_dir / "publishing-capacity.yaml")
    except ConfigError as e:
        return {"schema_version": SCHEMA_VERSION, "run_id": run_id, "outcome": "blocked", "started_at": iso(started),
                "finished_at": iso(utcnow()), "errors": [f"configuration: {e}"], "checks": []}
    checks = profile_checks(creator, prefs, schedule)
    failed = [c["detail"] for c in checks if not c["passed"]]
    auth = creator.get("authenticity") or {}
    who = creator.get("creator") or {}
    return {
        "schema_version": SCHEMA_VERSION, "run_id": run_id,
        "outcome": "blocked" if failed else "success",
        "started_at": iso(started), "finished_at": iso(utcnow()),
        "local_time": local_now(ctx["timezone"]).isoformat(timespec="seconds"),
        "config_fingerprint": ctx["config_fingerprint"], "timezone": ctx["timezone"],
        "identity": {"name": who.get("name"), "headline": who.get("headline"),
                     "companies": who.get("companies") or []},
        "creator": ctx["creator"],
        "content_mix": ctx["content_mix"], "language": ctx["language"],
        "voice": prefs.get("voice") or {}, "writing_restrictions": prefs.get("writing_restrictions") or [],
        "authenticity": {"never_fabricate": auth.get("never_fabricate") or [],
                         "present_interests_as_expertise": auth.get("present_interests_as_expertise"),
                         "creator_supplied_experiences": auth.get("creator_supplied_experiences") or [],
                         "creator_supplied_opinions": auth.get("creator_supplied_opinions") or []},
        "checks": checks, "errors": [f"fix {d}" for d in failed], "warnings": [],
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run-id")
    ap.add_argument("--new-run", action="store_true", help="create the run")
    ap.add_argument("--config-dir", type=Path, default=DEFAULT_CONFIG_DIR)
    ap.add_argument("--runs-dir", type=Path, default=DEFAULT_RUNS_DIR)
    args = ap.parse_args(argv)
    if bool(args.run_id) == bool(args.new_run):
        raise SystemExit("give exactly one of --run-id or --new-run")
    run_id, run_dir = (create_run(args.runs_dir, created_by="step01") if args.new_run
                       else (args.run_id, resolve_run(args.run_id, args.runs_dir)))
    out = build_context(run_id, args.config_dir)
    write_json(step_data_dir(run_dir, STEP) / "creator_context.json", out)
    update_step_status(run_dir, STEP, out["outcome"])
    print(json.dumps({"run_id": run_id, "run_dir": str(run_dir), "outcome": out["outcome"],
                      "config_fingerprint": out.get("config_fingerprint"), "errors": out["errors"]}, indent=2))
    return 0 if out["outcome"] == "success" else 2


if __name__ == "__main__":
    sys.exit(main())
