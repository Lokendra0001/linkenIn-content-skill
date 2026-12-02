"""Run directory creation, lookup and status tracking (shared by all steps)."""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import sys
from datetime import datetime, timezone
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_RUNS_DIR = SKILL_ROOT / "runs"
RUN_ID_RE = re.compile(r"^\d{4}-\d{2}-\d{2}-\d{6}-[0-9a-f]{6}$")


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    tmp.replace(path)


def read_json(path: Path):
    return json.loads(Path(path).read_text())


def create_run(runs_dir: Path = DEFAULT_RUNS_DIR, *, created_by: str) -> tuple[str, Path]:
    """Create a brand-new run directory. Never reuses an existing one."""
    now = datetime.now(timezone.utc)
    runs_dir.mkdir(parents=True, exist_ok=True)
    for _ in range(5):
        run_id = f"{now:%Y-%m-%d-%H%M%S}-{secrets.token_hex(3)}"
        run_dir = runs_dir / run_id
        try:
            run_dir.mkdir()
        except FileExistsError:
            continue
        write_json(run_dir / "run_manifest.json", {
            "run_id": run_id,
            "created_at": now.isoformat().replace("+00:00", "Z"),
            "created_by": created_by,
        })
        write_json(run_dir / "run_status.json", {"run_id": run_id, "steps": {}})
        return run_id, run_dir
    raise RuntimeError("could not allocate a unique run id")


def resolve_run(run_id: str, runs_dir: Path = DEFAULT_RUNS_DIR) -> Path:
    if not RUN_ID_RE.match(run_id or ""):
        raise ValueError(f"invalid run id: {run_id!r}")
    run_dir = runs_dir / run_id
    if not (run_dir / "run_manifest.json").is_file():
        raise FileNotFoundError(f"run not found: {run_dir}")
    return run_dir


def update_step_status(run_dir: Path, step: str, status: str, **details) -> None:
    path = run_dir / "run_status.json"
    data = read_json(path) if path.exists() else {"run_id": run_dir.name, "steps": {}}
    data.setdefault("steps", {})[step] = {
        "status": status,
        "updated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        **details,
    }
    write_json(path, data)
    try:                                  # refresh step-NN/summary.md; a summary never fails a step
        from scripts.utils.step_summary import write_summary
        write_summary(run_dir, step)
    except Exception as e:  # noqa: BLE001
        print(f"warning: step-{step}/summary.md not written: {type(e).__name__}: {e}", file=sys.stderr)


# --------------------------------------------------------------------------- step folder layout
# Rule: runs/<run-id>/step-NN/ holds exactly one file at its root, summary.md (what the step
# produced, for people), and one folder, data/, with every other output, log and history.
# References stored inside JSON keep the logical form "step-NN/<path inside data/>"; resolve them
# with resolve_step_path. Runs written before this rule keep files directly in step-NN/ and are
# still read there.
STEP_DATA_DIR = "data"
SUMMARY_FILE = "summary.md"
STEP_PATH_RE = re.compile(r"^step-(\d{2})/(.+)$")


def step_root(run_dir: Path, step: str) -> Path:
    return Path(run_dir) / f"step-{step}"


def step_data_dir(run_dir: Path, step: str) -> Path:
    """Where a step's outputs live: step-NN/data/ (or step-NN/ for a run written before the rule)."""
    root = step_root(run_dir, step)
    data = root / STEP_DATA_DIR
    if not data.exists() and root.is_dir() and any(p.name != SUMMARY_FILE for p in root.iterdir()):
        return root
    return data


def resolve_step_path(run_dir: Path, rel: str) -> Path:
    """'step-03/verified_topics.json' -> the actual file, in either layout."""
    m = STEP_PATH_RE.match(rel)
    return step_data_dir(run_dir, m.group(1)) / m.group(2) if m else Path(run_dir) / rel


def step_file_hashes(run_dir: Path, steps: tuple[str, ...]) -> dict[str, str]:
    """sha256 of every data file of the given steps, keyed by logical path (layout-independent)."""
    out = {}
    for step in steps:
        base = step_data_dir(run_dir, step)
        for p in sorted(base.rglob("*")) if base.is_dir() else []:
            if p.is_file() and p != base / SUMMARY_FILE:
                out[f"step-{step}/{p.relative_to(base).as_posix()}"] = \
                    "sha256:" + hashlib.sha256(p.read_bytes()).hexdigest()
    return out
