"""Content history and duplicate signals for Step 04.

History comes from *sources*. Each source is a function `(runs_dir, run_id) -> (records,
coverage)`:

- `records` use one shape: source, kind, run_id, event_id, title, urls, recorded_at, file.
- `coverage` says what the source could and could not check.

Record kinds distinguish discovery from coverage:

| Kind | Meaning |
|---|---|
| `discovered` | Verified in an earlier run (Step 03). Not proof it was ever published. |
| `selected` | Selected for content in an earlier run (Step 04). |
| `scheduled` | Placed in the publishing queue. |
| `published` | Published. |

Only `local_runs` is implemented. Scheduled and published history will come from the Google Sheets
queue (Step 10 Final Export). Until that exists, the `google_sheets` source reports itself unavailable and never
connects anywhere.

Event IDs are run-scoped (`event-001` in two runs are unrelated events), so cross-run matching
uses normalized source URLs and title similarity. Matches are signals; Claude decides whether a
topic is a semantic duplicate and whether a new development justifies covering it again.
"""

from __future__ import annotations

import json
from pathlib import Path

from scripts.research.duplicate_detector import normalize_url, title_similarity
from scripts.utils.run_paths import RUN_ID_RE, read_json, resolve_step_path

SIMILAR_TITLE = 0.6       # same threshold Step 02 uses to cluster coverage of one event
RELATED_TITLE = 0.5       # looser, for diversity hints between topics of the same run
COVERING_KINDS = ("selected", "scheduled", "published")


def topic_urls(topic: dict) -> list[str]:
    """Normalized source URLs of a Step 03 topic or a Step 04 selected record."""
    urls = [(topic.get("primary_source") or {}).get("url")]
    urls += [s.get("url") for s in topic.get("supporting_sources") or []]
    urls += topic.get("source_urls") or []
    return sorted({u for u in (normalize_url(x) for x in urls) if u})


def _record(source: str, kind: str, run_id: str, topic: dict, recorded_at, file: str) -> dict:
    return {"source": source, "kind": kind, "run_id": run_id, "event_id": topic.get("event_id"),
            "title": topic.get("normalized_title"), "content_category": topic.get("content_category"),
            "urls": topic_urls(topic), "recorded_at": recorded_at, "file": file}


def local_run_history(runs_dir: Path, run_id: str) -> tuple[list[dict], dict]:
    """Earlier runs' Step 04 selections and Step 03 verified topics. The current run is skipped:
    its own earlier Step 04 versions are archived reruns, not history."""
    records, files, errors = [], [], []
    runs = sorted(p for p in Path(runs_dir).iterdir() if p.is_dir() and RUN_ID_RE.match(p.name)
                  and p.name != run_id) if Path(runs_dir).is_dir() else []
    for run_dir in runs:
        for rel, kind in (("step-04/selected_topics.json", "selected"), ("step-03/verified_topics.json", "discovered")):
            path = resolve_step_path(run_dir, rel)
            if not path.is_file():
                continue
            try:
                doc = read_json(path)
                topics = doc["topics"]
            except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as e:
                errors.append(f"{run_dir.name}/{rel}: unreadable ({type(e).__name__})")
                continue
            files.append(f"{run_dir.name}/{rel}")
            records += [_record("local_runs", kind, run_dir.name, t, t.get("selected_at") or doc.get("generated_at"),
                                f"{run_dir.name}/{rel}") for t in topics]
    coverage = {"source": "local_runs", "status": "available", "kinds": ["discovered", "selected"],
                "runs_inspected": len(runs), "files_inspected": files, "records": len(records), "errors": errors,
                "limitations": ["post-level content records (Steps 05-09) do not exist yet",
                                "a local selection does not prove the post was published"]}
    return records, coverage


def google_sheets_history(runs_dir: Path, run_id: str) -> tuple[list[dict], dict]:
    """Run-local Step 04 never reads Google Sheets; the persistent Step 04 (execute_daily.py) does."""
    return [], {"source": "google_sheets", "status": "unavailable", "kinds": ["scheduled", "published"],
                "runs_inspected": 0, "files_inspected": [], "records": 0, "errors": [],
                "limitations": ["run-local Step 04 does not read Google Sheets: the Publishing Queue and Published History "
                                "were not checked. Use scripts/selection/execute_daily.py for a real run"]}


HISTORY_SOURCES = (local_run_history, google_sheets_history)


def collect_history(runs_dir: Path, run_id: str, sources=HISTORY_SOURCES) -> tuple[list[dict], list[dict]]:
    records, coverage = [], []
    for source in sources:
        r, c = source(runs_dir, run_id)
        records += r
        coverage.append(c)
    return records, coverage


def history_check_status(coverage: list[dict]) -> str:
    """complete | partial | unavailable — never 'complete' while any source is unavailable."""
    available = [c for c in coverage if c["status"] == "available" and not c["errors"]]
    if available and len(available) == len(coverage):
        return "complete"
    return "partial" if any(c["status"] == "available" for c in coverage) else "unavailable"


def match_history(topic: dict, records: list[dict]) -> list[dict]:
    urls = set(topic_urls(topic))
    matches = []
    for r in records:
        shared = sorted(urls & set(r["urls"]))
        sim = round(title_similarity(topic.get("normalized_title"), r["title"]), 2)
        if not shared and sim < SIMILAR_TITLE:
            continue
        matches.append({"source": r["source"], "kind": r["kind"], "run_id": r["run_id"], "event_id": r["event_id"],
                        "title": r["title"], "file": r["file"], "recorded_at": r["recorded_at"],
                        "shared_urls": shared, "title_similarity": sim,
                        "strength": "exact" if shared else "similar"})
    return sorted(matches, key=lambda m: (m["strength"] != "exact", -m["title_similarity"]))


def duplicate_signal(matches: list[dict]) -> str:
    """covered_exact | covered_similar | discovered_before | none."""
    covering = [m for m in matches if m["kind"] in COVERING_KINDS]
    if any(m["strength"] == "exact" for m in covering):
        return "covered_exact"
    if covering:
        return "covered_similar"
    return "discovered_before" if matches else "none"


def category_history(records: list[dict]) -> dict[str, int]:
    """Earlier selections per content_category (discoveries are not content)."""
    out = {}
    for r in records:
        if r["kind"] in COVERING_KINDS and r.get("content_category"):
            out[r["content_category"]] = out.get(r["content_category"], 0) + 1
    return dict(sorted(out.items()))


def related_topics(topics: list[dict]) -> dict[str, list[dict]]:
    """Pairs of same-run topics that share a source URL or have similar titles (diversity hints)."""
    related = {t["event_id"]: [] for t in topics}
    for i, a in enumerate(topics):
        for b in topics[i + 1:]:
            shared = sorted(set(topic_urls(a)) & set(topic_urls(b)))
            sim = round(title_similarity(a.get("normalized_title"), b.get("normalized_title")), 2)
            if shared or sim >= RELATED_TITLE:
                related[a["event_id"]].append({"event_id": b["event_id"], "shared_urls": shared, "title_similarity": sim})
                related[b["event_id"]].append({"event_id": a["event_id"], "shared_urls": shared, "title_similarity": sim})
    return related
