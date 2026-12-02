"""The persistent-state interface and the local provider.

Every provider implements the same five operations on worksheets:

    check()                    -> connection details; raises StorageUnavailable
    ensure_worksheets()        -> creates missing worksheets and headers (idempotent)
    read(name)                 -> all rows of a worksheet as dicts (one batch read)
    read_many(names)           -> {name: rows} in one batch where the provider supports it
    upsert(name, rows)         -> insert or update by the worksheet key (one batch write)

`open_store` picks the provider explicitly (CLI flag > PERSISTENCE_PROVIDER > config). It never
falls back from Google Sheets to local files: an unavailable provider raises StorageUnavailable
and the caller stops before reserving topics.
"""

from __future__ import annotations

import os
from pathlib import Path

from scripts.persistence.rows import (RowError, Sheet, extended_header, from_cells, header_status,  # noqa: F401
                                     place_cells, sheets, to_cells)
from scripts.utils.run_paths import SKILL_ROOT, read_json, write_json

PROVIDERS = ("google_sheets", "local")


class StorageUnavailable(RuntimeError):
    """The provider could not be reached, authenticated or validated."""


class StorageConflict(RuntimeError):
    """Stored rows changed between read and write (another writer, or a partial write)."""


class Store:
    provider = "abstract"

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.sheets: dict[str, Sheet] = sheets(cfg["worksheets"])
        self.max_chars = cfg["google_sheets"]["max_cell_chars"]

    # -- provider primitives: header + raw rows per worksheet title
    def _read_raw(self, titles: list[str]) -> dict[str, list[list]]:
        raise NotImplementedError

    def _write_raw(self, title: str, header: list[str] | None, rows: dict[int, list]) -> None:
        """One batch write. header: row 1 (None = unchanged); rows: 0-based data row index ->
        cells (an index past the last row appends)."""
        raise NotImplementedError

    def _existing_titles(self) -> list[str]:
        raise NotImplementedError

    def _create_worksheets(self, titles: list[str]) -> None:
        raise NotImplementedError

    def check(self) -> dict:
        raise NotImplementedError

    # -- shared behaviour
    def ensure_worksheets(self, *, layout: bool = False) -> dict:
        """Create missing worksheets, write empty headers, extend older headers. A header that
        disagrees with the schema is an error: nothing is rewritten silently. New or extended tabs get
        the readable layout; `layout=True` (the `init` command) re-applies it to every tab."""
        existing = set(self._existing_titles())
        missing = [s.title for s in self.sheets.values() if s.title not in existing]
        if missing:
            self._create_worksheets(missing)
        raw = self._read_raw([s.title for s in self.sheets.values()])
        result = {"created": missing, "headers_written": [], "headers_extended": [], "ok": []}
        for s in self.sheets.values():
            values = raw.get(s.title) or []
            header = [str(h) for h in values[0]] if values else []
            status = header_status(s, header)
            if status == "mismatch":
                raise StorageUnavailable(f"worksheet {s.title!r} repeats a column name; fix the header manually "
                                         "(expected columns: schemas/persistence.schema.json)")
            if status == "empty":
                self._write_raw(s.title, list(s.columns), {})
                result["headers_written"].append(s.title)
            elif status == "extend":                  # append only the missing columns; keep every other column
                self._write_raw(s.title, extended_header(s, header), {})
                result["headers_extended"].append(s.title)
            else:
                result["ok"].append(s.title)
        todo = [s.title for s in self.sheets.values()] if layout else \
            result["created"] + result["headers_written"] + result["headers_extended"]
        if todo:
            result["layout_applied"] = self._apply_layout(sorted(set(todo)))
        return result

    def _apply_layout(self, titles: list[str]) -> list[str]:
        """Readable formatting for people looking at the workbook (only Google Sheets has any)."""
        return []

    def read_many(self, names: list[str]) -> dict[str, list[dict]]:
        titles = {n: self.sheets[n].title for n in names}
        raw = self._read_raw(list(titles.values()))
        out = {}
        for name, title in titles.items():
            s = self.sheets[name]
            values = raw.get(title)
            if values is None:
                raise StorageUnavailable(f"worksheet {title!r} does not exist; run `init` first")
            header = [str(h) for h in values[0]] if values else []
            if header_status(s, header) != "ok":
                raise StorageUnavailable(f"worksheet {title!r} is not initialized with the complete schema; run init")
            rows = [from_cells(s, header, r) for r in values[1:] if any(c not in ("", None) for c in r)]
            keys = [r[s.key] for r in rows]
            dupes = sorted({k for k in keys if keys.count(k) > 1})
            if dupes:
                raise StorageConflict(f"worksheet {title!r} repeats {s.key} {dupes[:3]}: resolve the duplicate rows")
            out[name] = rows
        return out

    def read(self, name: str) -> list[dict]:
        return self.read_many([name])[name]

    def upsert(self, name: str, rows: list[dict], *, expected: dict[str, str | None] | None = None) -> dict:
        """Insert or update rows by key in one write. `expected` maps key -> updated_at seen at
        read time; if a stored row changed since, nothing is written (StorageConflict)."""
        s = self.sheets[name]
        keys = [r[s.key] for r in rows]
        if len(keys) != len(set(keys)):
            raise RowError(f"{s.title}: the batch repeats a {s.key}")
        for r in rows:                                                       # validate before any write
            to_cells(s, r, self.max_chars)
        raw = self._read_raw([s.title])[s.title]
        header = [str(h) for h in raw[0]] if raw else []
        if header_status(s, header) not in ("ok",):
            raise StorageUnavailable(f"worksheet {s.title!r} is not initialised; run `init` first")
        index = {}
        for i, r in enumerate(raw[1:]):
            row = from_cells(s, header, r)
            if row[s.key] is not None:
                if row[s.key] in index:
                    raise StorageConflict(f"{s.title}: duplicate {s.key} {row[s.key]!r}; resolve before writing")
                index[row[s.key]] = (i, row)
        if expected:
            changed = [k for k, seen in expected.items()
                       if (index.get(k, (None, {}))[1].get("updated_at") if k in index else None) != seen]
            if changed:
                raise StorageConflict(f"{s.title}: {len(changed)} rows changed since they were read "
                                      f"(e.g. {changed[0]}); rerun prepare")
        updates = {index[k][0]: place_cells(s, header, r, self.max_chars, raw[index[k][0] + 1])
                   for r in rows if (k := r[s.key]) in index}
        appends = [place_cells(s, header, r, self.max_chars) for r in rows if r[s.key] not in index]
        start = len(raw) - 1 if raw else 0
        writes = {**updates, **{start + i: c for i, c in enumerate(appends)}}
        if writes:
            self._write_raw(s.title, None, writes)
        return {"worksheet": s.title, "updated": len(updates), "inserted": len(appends)}


class LocalStore(Store):
    """One JSON file per worksheet, holding the same header + cell rows a spreadsheet holds."""
    provider = "local"

    def __init__(self, cfg: dict, directory: Path):
        super().__init__(cfg)
        self.dir = Path(directory)

    def _path(self, title: str) -> Path:
        return self.dir / (title.lower().replace(" ", "_") + ".json")

    def check(self) -> dict:
        if self.dir.exists() and not self.dir.is_dir():
            raise StorageUnavailable(f"{self.dir} is not a directory")
        return {"provider": self.provider, "location": str(self.dir)}

    def _existing_titles(self) -> list[str]:
        return [s.title for s in self.sheets.values() if self._path(s.title).is_file()]

    def _create_worksheets(self, titles: list[str]) -> None:
        for t in titles:
            write_json(self._path(t), {"title": t, "values": []})

    def _read_raw(self, titles: list[str]) -> dict[str, list[list]]:
        out = {}
        for t in titles:
            p = self._path(t)
            try:
                out[t] = read_json(p)["values"] if p.is_file() else None
            except (OSError, ValueError, KeyError) as e:
                raise StorageUnavailable(f"{p} is unreadable: {e}")
        return out

    def _write_raw(self, title, header, rows) -> None:
        values = self._read_raw([title])[title] or [[]]
        if header is not None:
            values[0] = header
        for i, cells in sorted(rows.items()):
            while len(values) <= i + 1:
                values.append([])
            values[i + 1] = cells
        write_json(self._path(title), {"title": title, "values": values})


def resolve_provider(cfg: dict, override: str | None = None, env=os.environ) -> str:
    provider = override or env.get("PERSISTENCE_PROVIDER") or cfg["provider"]["default"]
    if provider not in PROVIDERS:
        raise StorageUnavailable(f"unknown persistence provider {provider!r} (use {' or '.join(PROVIDERS)})")
    return provider


def open_store(cfg: dict, override: str | None = None, *, env=None, local_dir: Path | None = None,
               **kw) -> Store:
    """The configured provider, checked. Raises StorageUnavailable; never falls back.
    Settings come from the skill's .env overlaid by the process environment unless `env` is given."""
    if env is None:
        from scripts.utils.env_file import runtime_env
        env = runtime_env()
    provider = resolve_provider(cfg, override, env)
    if provider == "local":
        d = Path(local_dir or cfg["provider"]["local_dir"])
        store = LocalStore(cfg, d if d.is_absolute() else SKILL_ROOT / d)
    else:
        from scripts.integrations.google_sheets import GoogleSheetsStore
        store = GoogleSheetsStore.from_env(cfg, env=env, **kw)
    store.check()
    return store


def describe(store: Store) -> dict:
    return {"provider": store.provider, "worksheets": {n: s.title for n, s in store.sheets.items()}}

