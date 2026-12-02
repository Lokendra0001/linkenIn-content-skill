"""Read-only cross-run research and verification hints; never establishes claim truth."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.persistence import backlog, identity
from scripts.persistence.store import open_store, StorageUnavailable, StorageConflict
from scripts.research.config_loader import build_selection_context, ConfigError
from scripts.utils.run_paths import DEFAULT_RUNS_DIR, read_json, resolve_run, step_data_dir


def compare_research(candidates, snapshot):
    """Return signals for Claude; discovery date is never promoted to an event date."""
    result = []
    for candidate in candidates:
        title = candidate.get("title") or ""
        date = candidate.get("event_at")
        urls = [candidate.get("canonical_url"), candidate.get("original_url"), candidate.get("discovery_url")]
        item = {"title": title, "event_date": date, "category": candidate.get("category"),
                "urls": identity.canonical_urls(urls),
                "fingerprint": identity.event_fingerprint(title, date, candidate.get("category"))}
        matches = identity.match(item, snapshot["backlog"], "topic_id")
        if matches:
            by_id = {r["topic_id"]: r for r in snapshot["backlog"]}
            for match in matches:
                row = by_id[match["topic_id"]]
                match.update({"verification_status": row.get("verification_status"),
                              "last_verified_at": row.get("last_verified_at"),
                              "evidence_reference": row.get("evidence_reference")})
        result.append({"candidate_id": candidate["candidate_id"], "matches": matches})
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--runs-dir", type=Path, default=DEFAULT_RUNS_DIR)
    ap.add_argument("--persistence", choices=("local", "google_sheets"))
    ap.add_argument("--local-dir", type=Path)
    args = ap.parse_args()
    try:
        ctx = build_selection_context()
        store = open_store(ctx["persistence"], args.persistence, local_dir=args.local_dir)
        snapshot = backlog.load_snapshot(store, ctx["persistence"]["creator_id"])
        run = resolve_run(args.run_id, args.runs_dir)
        results = read_json(step_data_dir(run, "02") / "research_results.json")
        print(json.dumps({"run_id": args.run_id, "candidates": compare_research(results["candidates"], snapshot),
                          "warning": "Signals only: review original evidence, changed claims and verification age; "
                                     "do not treat discovery as publication or an automatic verification."}, indent=2))
        return 0
    except (StorageUnavailable, StorageConflict, ConfigError, FileNotFoundError, ValueError) as e:
        print(json.dumps({"status": "blocked", "error": str(e)}))
        return 2


if __name__ == "__main__":
    sys.exit(main())
