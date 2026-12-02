"""Worksheet definitions and cell <-> row conversion, driven by schemas/persistence.schema.json.

Property order in the schema is the worksheet column order, `x-key` is the upsert key and
`x-worksheet` the default title. Lists and objects are stored as compact JSON text; empty
cells read back as None. Nothing here talks to a provider.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache

from scripts.research.schema import SCHEMAS_DIR, validate_document

SCHEMA = "persistence.schema.json"
# config key (persistence-rules.yaml worksheets:) -> schema definition
SHEETS = {"topic_backlog": "topic_backlog_row", "publishing_queue": "publishing_queue_row",
          "published_history": "published_history_row", "execution_logs": "execution_log_row",
          "archive": "archive_row"}


class RowError(ValueError):
    pass


@dataclass(frozen=True)
class Sheet:
    name: str          # config key, e.g. topic_backlog
    title: str         # worksheet title, from config
    definition: str
    columns: tuple[str, ...]
    key: str
    types: dict


@lru_cache(maxsize=None)
def _defs() -> dict:
    return json.loads((SCHEMAS_DIR / SCHEMA).read_text())["$defs"]


def _types(prop: dict) -> set[str]:
    if "$ref" in prop:
        return {"string"}
    t = prop.get("type", "string")
    return set(t if isinstance(t, list) else [t])


def sheets(worksheet_titles: dict[str, str]) -> dict[str, Sheet]:
    out = {}
    for name, definition in SHEETS.items():
        d = _defs()[definition]
        out[name] = Sheet(name=name, title=worksheet_titles[name], definition=definition,
                          columns=tuple(d["properties"]), key=d["x-key"],
                          types={c: _types(p) for c, p in d["properties"].items()})
    return out


def to_cells(sheet: Sheet, row: dict, max_chars: int) -> list:
    errors = validate_document(row, sheet.definition, SCHEMA)
    if errors:
        raise RowError(f"{sheet.title} row {row.get(sheet.key)!r}: {errors[0]}")
    cells = []
    for col in sheet.columns:
        v = row.get(col)
        if v is None:
            cell = ""
        elif isinstance(v, (list, dict)):
            cell = json.dumps(v, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
        else:
            cell = v
        if isinstance(cell, str) and len(cell) > max_chars:
            raise RowError(f"{sheet.title} row {row.get(sheet.key)!r}: column {col} has {len(cell)} characters "
                           f"(limit {max_chars}); store large content in run files and reference it")
        cells.append(cell)
    return cells


def from_cells(sheet: Sheet, header: list[str], cells: list) -> dict:
    row = {}
    for i, col in enumerate(header):
        if col not in sheet.types:
            continue                       # columns added by people are preserved but ignored
        v = cells[i] if i < len(cells) else ""
        types = sheet.types[col]
        if v in ("", None):
            row[col] = None
        elif types & {"array", "object"}:
            row[col] = json.loads(v) if isinstance(v, str) else v
        elif "integer" in types:
            row[col] = int(float(v))
        elif "number" in types:
            row[col] = float(v)
        elif "boolean" in types:
            row[col] = v if isinstance(v, bool) else str(v).strip().upper() == "TRUE"
        else:
            row[col] = str(v)
    for col in sheet.columns:
        row.setdefault(col, None)
    return row


def header_status(sheet: Sheet, header: list[str]) -> str:
    """empty | ok (every schema column is present) | extend (some schema columns are missing and
    will be appended) | mismatch (a schema column appears twice).

    Columns are matched by name, so columns added by people or by n8n, in any position, are kept."""
    named = [h for h in header if h != ""]
    if not named:
        return "empty"
    if any(named.count(c) > 1 for c in sheet.columns):
        return "mismatch"
    return "ok" if all(c in named for c in sheet.columns) else "extend"


def extended_header(sheet: Sheet, header: list[str]) -> list[str]:
    """The existing header (trailing blanks trimmed) with the missing schema columns appended."""
    header = list(header)
    while header and header[-1] == "":
        header.pop()
    return header + [c for c in sheet.columns if c not in header]


def place_cells(sheet: Sheet, header: list[str], row: dict, max_chars: int, existing: list | None = None) -> list:
    """Row cells laid out by the worksheet header. Cells of columns outside the schema keep their
    existing values (n8n or people may own them)."""
    values = dict(zip(sheet.columns, to_cells(sheet, row, max_chars)))
    out = list(existing or [])
    out += [""] * (len(header) - len(out))
    for i, col in enumerate(header):
        if col in values:
            out[i] = values[col]
    return out[:max(len(header), len(existing or []))]
