"""Read KEY=VALUE pairs from the skill's local .env without exporting or printing them.

Process environment variables take precedence over the file. Values are returned only to the code
that needs them (for example a provider client); callers must never log them.
"""

from __future__ import annotations

import os
from pathlib import Path

from scripts.utils.run_paths import SKILL_ROOT

DEFAULT_ENV_FILE = SKILL_ROOT / ".env"


def read_env_file(path: Path = DEFAULT_ENV_FILE) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip().removeprefix("export ").strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        if key:
            values[key] = value
    return values


def runtime_env(path: Path = DEFAULT_ENV_FILE) -> dict[str, str]:
    """The .env values overlaid by the real process environment."""
    return {**read_env_file(path), **os.environ}
