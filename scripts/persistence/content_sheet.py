"""The one Google Sheets tab people and n8n use: "Content".

The skill's full operational state (backlog, queue, published history, logs, archive) lives in the local
store (`.persistence/`). The Content tab is a readable projection of it, with only these columns:

    Topic | News Date | Found On | Post Created On | Updated On | Update Reason | Score | Uploaded | Source | Type |
    Post Title | Post URL | Post Description | Published Date

plus a hidden `ID` column (the topic_id) so rows can be matched. Ownership:

- The skill writes every column except Uploaded and Published Date. News Date is when the news happened, Found On
  when the skill first found it, Post Created On when its post was researched and made, Updated On / Update Reason
  the latest change (a score going up or down, a status change such as reserve, selected, exported, published).
  Times are local (publishing-capacity.yaml timezone).
- n8n sets **Uploaded** (Yes/No) and **Published Date** when LinkedIn accepts the post. The skill writes
  Uploaded = "No" once when it adds a row and never writes either column again. There is no approval column:
  n8n publishes every row that has an exported post.
- Post Description holds the full post text for every post: the whole post of a text post, the caption of a post
  with media. (A tab with the old Post Caption column is migrated: its captions move into Post Description and
  the column is deleted.)

`sync` runs in two directions:
1. pull: Uploaded=Yes records the post as published (queue row + Published History, dated by Published Date
   when it can be read), so it is never selected or exported again.
2. push: one row per topic whose verification_status is verified (or verified_with_corrections) and that is active, in flight or published.
   Rows of topics that closed without a post (expired, archived, rejected, superseded) are removed unless
   n8n has already set Uploaded to Yes.
3. order: rows with Uploaded = Yes stay on top in their existing order; every row not yet uploaded follows,
   highest Score first (ties keep their order). A new topic that outscores waiting rows lands above them, and
   n8n, which publishes the first waiting row with a post, always takes the best-scored one. Rows are moved
   server-side (never rewritten), so the Uploaded and Published Date cells n8n owns move with their row.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.persistence import lifecycle  # noqa: E402
from scripts.persistence.store import StorageConflict, StorageUnavailable  # noqa: E402
from scripts.research.date_normalizer import iso  # noqa: E402

COLUMNS = ("Topic", "News Date", "Found On", "Post Created On", "Updated On", "Update Reason", "Score", "Uploaded",
           "Source", "Type", "Post Title", "Post URL", "Post Description", "Published Date", "ID")
OWNED = tuple(c for c in COLUMNS if c not in ("Uploaded", "Published Date", "ID"))
# Earlier layouts, migrated in place by ensure_tab (oldest first).
V2_COLUMNS = ("Topic", "Date", "Score", "Uploaded", "Source", "Type", "Post Title", "Post URL", "Post Description",
              "Published Date", "ID")
LEGACY_COLUMNS = V2_COLUMNS[:9] + ("Post Caption",) + V2_COLUMNS[9:]      # before 2026-12-02: a caption column
ADDED_IN_V3 = ("Found On", "Post Created On", "Updated On", "Update Reason")   # inserted after News Date
STATUS_LABELS = {"discovered": "Found", "available": "Waiting (75+)", "reserve": "Reserve (below 75)",
                 "selected": "Selected for a post", "generating": "Making the post", "generated": "Post created",
                 "awaiting_approval": "Post exported", "ready_to_publish": "Post exported", "queued": "Post exported",
                 "published": "Published", "failed": "Post failed", "expired": "Expired", "archived": "Archived"}
YES_NO = ("Uploaded",)
OWNED_BLOCKS = []                                    # OWNED split into runs of adjacent columns
for _c in COLUMNS:
    if _c in OWNED and OWNED_BLOCKS and COLUMNS.index(OWNED_BLOCKS[-1][-1]) == COLUMNS.index(_c) - 1:
        OWNED_BLOCKS[-1].append(_c)
    elif _c in OWNED:
        OWNED_BLOCKS.append([_c])
HIDDEN = ("ID",)
WIDTHS = {"Topic": 340, "News Date": 100, "Found On": 140, "Post Created On": 140, "Updated On": 140,
          "Update Reason": 300, "Score": 70, "Uploaded": 95, "Source": 260, "Type": 130, "Post Title": 320,
          "Post URL": 300, "Post Description": 360, "Published Date": 190, "ID": 120}
SHOWN = lifecycle.ACTIVE + lifecycle.IN_FLIGHT + ("failed", "published")
VERIFIED = ("verified", "verified_with_corrections")      # only verified news is ever shown


def shown(row: dict) -> bool:
    return row.get("status") in SHOWN and row.get("verification_status") in VERIFIED
TYPES = {"text_post": "Text", "single_image": "Image", "infographic": "Infographic", "multi_image": "Multi-image",
         "document_carousel": "PDF carousel", "video": "Video", "article_link": "Article link"}


def col(name: str) -> str:
    return chr(ord("A") + COLUMNS.index(name))


def is_yes(v) -> bool:
    return str(v or "").strip().lower() in ("yes", "y", "true", "1", "done", "uploaded", "approved")


def published_at(v) -> str | None:
    """The Published Date cell as an ISO timestamp; None when it is empty or unreadable. A value without a
    time zone is read as UTC."""
    try:
        dt = datetime.fromisoformat(str(v or "").strip())
    except ValueError:
        return None
    return iso(dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc))


def _text(v) -> str:
    return "" if v is None else str(v)


def local_timezone() -> str:
    """The creator's timezone (publishing-capacity.yaml), used for the date columns."""
    from scripts.research.config_loader import DEFAULT_CONFIG_DIR, load_yaml
    return (load_yaml(DEFAULT_CONFIG_DIR / "publishing-capacity.yaml") or {}).get("timezone") or "UTC"


def _local(ts, tz: str) -> str:
    """An ISO timestamp as local 'YYYY-MM-DD HH:MM', or '' when empty or unreadable."""
    if not ts:
        return ""
    try:
        dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except ValueError:
        return ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(ZoneInfo(tz)).strftime("%Y-%m-%d %H:%M")


def _history(row: dict) -> list[dict]:
    h = row.get("status_history") or []
    if isinstance(h, str):
        try:
            h = json.loads(h)
        except ValueError:
            h = []
    return [e for e in h if isinstance(e, dict)]


def post_created_at(row: dict) -> str | None:
    """When the post was researched and made: the move to 'generated', else the export time."""
    made = [e.get("at") for e in _history(row) if e.get("to") == "generated" and e.get("at")]
    return made[-1] if made else row.get("exported_at")


def update_reason(row: dict) -> str:
    """The latest change in plain words: a score change first, else the latest status change."""
    prev, score = row.get("previous_score"), row.get("latest_score")
    if prev not in (None, "") and score not in (None, "") and float(prev) != float(score):
        arrow = "up" if float(score) > float(prev) else "down"
        why = _text(row.get("score_change_reason")).strip()
        return f"Score {arrow} {_num(prev)} → {_num(score)}" + (f": {why}" if why else "")
    h = _history(row)
    status = (h[-1].get("to") if h else None) or row.get("status") or ""
    why = _text((h[-1].get("reason") if h else None) or row.get("status_reason")).strip()
    label = STATUS_LABELS.get(status, status.replace("_", " ").capitalize())
    return (f"{label}: {why}" if why else label)[:300]


def _num(v):
    return int(float(v)) if float(v).is_integer() else round(float(v), 1)


def content_cells(row: dict, exported: bool = True, tz: str = "UTC") -> dict:
    """The skill-owned cells of one backlog row. Post cells stay empty unless the post is fully exported."""
    media = [u for u in row.get("media_urls") or [] if u] if exported else []
    body = (row.get("post_content") or "") if exported else ""
    has_post = exported and bool(row.get("post_format") or body)
    score = row.get("latest_score")
    return {"Topic": _text(row.get("normalized_title")), "News Date": _text(row.get("event_date"))[:10],
            "Found On": _local(row.get("first_discovered_at") or row.get("created_at"), tz),
            "Post Created On": _local(post_created_at(row), tz) if has_post else "",
            "Updated On": _local(row.get("updated_at"), tz), "Update Reason": update_reason(row),
            "Score": "" if score is None else _num(score),
            "Source": _text(row.get("primary_source_url") or next(iter(row.get("supporting_source_urls") or []), None)),
            "Type": TYPES.get(row.get("post_format"), _text(row.get("post_format"))) if has_post else "",
            "Post Title": _text(row.get("post_title")) if exported else "", "Post URL": "\n".join(media),
            "Post Description": body if has_post else ""}


# --------------------------------------------------------------------------- pull (sheet -> local state)
def _metric(v):
    try:
        return None if v in ("", None) else max(0, int(float(str(v).replace(",", ""))))
    except ValueError:
        return None


def pull(rows: list[dict], store, creator_id: str, now: datetime) -> dict:
    """Mirror Uploaded / Published Date into the local queue and Published History, and copy actual LinkedIn metrics
    (optional columns filled by n8n, already mapped to field names in r["_metrics"]) into Published History."""
    data = store.read_many(["topic_backlog", "publishing_queue", "published_history"])
    backlog = {r["topic_id"]: r for r in data["topic_backlog"]}
    published = {p["post_id"] for p in data["published_history"]}
    queue_updates, history = [], []
    for r in rows:
        tid = r["ID"]
        live = [q for q in data["publishing_queue"] if q.get("topic_id") == tid
                and q.get("publishing_status") not in ("cancelled",) and q.get("approval_status") != "rejected"]
        for q in live:
            new = dict(q)
            if is_yes(r.get("Uploaded")):
                if q.get("publishing_status") != "published":
                    new.update(publishing_status="published", approval_status="approved",
                               published_at=q.get("published_at") or published_at(r.get("Published Date"))
                               or iso(now))
                if q["post_id"] not in published:
                    b = backlog.get(tid) or {}
                    history.append({"post_id": q["post_id"], "topic_id": tid, "creator_id": creator_id,
                                    "event_fingerprint": b.get("event_fingerprint"), "post_title": q.get("post_title"),
                                    "category": b.get("category"), "post_format": q.get("post_format"),
                                    "primary_source_url": b.get("primary_source_url"),
                                    "published_at": new.get("published_at") or iso(now),
                                    "linkedin_post_url": q.get("linkedin_post_url"), "run_id": q.get("run_id")})
                    published.add(q["post_id"])
            if new != q:
                new["updated_at"] = iso(now)
                queue_updates.append((new, q.get("updated_at")))
    metrics = {r["ID"]: {k: _metric(v) for k, v in (r.get("_metrics") or {}).items()} for r in rows}
    metrics = {t: m for t, m in metrics.items() if any(v is not None for v in m.values())}
    measured = 0
    if metrics:
        by_post = {h["post_id"]: h for h in data["published_history"]}
        by_post.update({h["post_id"]: h for h in history})
        for pid, h in by_post.items():
            m = metrics.get(h.get("topic_id"))
            if m and any(h.get(k) != v for k, v in m.items()):
                h.update(m, metrics_updated_at=iso(now))
                if h not in history:
                    history.append(h)
                measured += 1
    if queue_updates:
        store.upsert("publishing_queue", [n for n, _ in queue_updates],
                     expected={n["post_id"]: seen for n, seen in queue_updates})
    if history:
        store.upsert("published_history", history)
    return {"queue_rows_updated": len(queue_updates),
            "published_recorded": len([h for h in history if h["post_id"] not in
                                       {p["post_id"] for p in data["published_history"]}]),
            "metrics_updated": measured}


# --------------------------------------------------------------------------- push (local state -> sheet)
EXPORTED = ("awaiting_approval", "ready_to_publish", "queued", "scheduled", "publishing", "published", "uncertain")


def plan_push(values: list[list], backlog: list[dict], exported: set | None = None, tz: str = "UTC") -> dict:
    """Which cells to write and which sheet rows to remove; no I/O. Post cells (Type, Post Title, Post URL,
    Post Description) are shown only for topics in `exported`: a topic whose export is partial
    (queue row still draft) shows no post, so nothing incomplete can be published."""
    exported = set(exported or ())
    header = list(COLUMNS)
    existing = {}                                    # ID -> (sheet row number, cells by column)
    for i, cells in enumerate(values[1:], start=2):
        r = {c: (cells[j] if j < len(cells) else "") for j, c in enumerate(header)}
        if r["ID"]:
            existing.setdefault(str(r["ID"]), (i, r))
    by_id = {r["topic_id"]: r for r in backlog}
    ranges, inserts, deletes = [], [], []
    for tid, (n, cur) in existing.items():
        b = by_id.get(tid)
        if not b or not shown(b):
            if not is_yes(cur.get("Uploaded")):
                deletes.append((n, tid))
            continue
        want = content_cells(b, b["topic_id"] in exported, tz)
        if any(_text(cur[c]) != _text(want[c]) for c in OWNED):
            for block in OWNED_BLOCKS:                   # contiguous runs of skill-owned columns
                ranges.append((f"{col(block[0])}{n}:{col(block[-1])}{n}", [[want[c] for c in block]]))
    new = sorted((b for b in backlog if shown(b) and b["topic_id"] not in existing),
                 key=lambda b: (-(b.get("latest_score") or 0), b.get("normalized_title") or ""))
    last = max([n for n, _ in existing.values()], default=1)
    last = max(last, len(values))
    for k, b in enumerate(new):
        cells = {**content_cells(b, b["topic_id"] in exported, tz), "Uploaded": "No", "Published Date": "", "ID": b["topic_id"]}
        inserts.append(b["topic_id"])
        ranges.append((f"A{last + 1 + k}", [[cells[c] for c in COLUMNS]]))
    return {"ranges": ranges, "inserted": inserts, "deletes": deletes,
            "updated": len([r for r in ranges if ":" in r[0]]) // len(OWNED_BLOCKS)}


def _score(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def plan_order(values: list[list]) -> list[tuple[int, int]]:
    """Row moves (from sheet row, to sheet row), applied one after another, that put Uploaded = Yes rows first
    (existing order), then the waiting rows by Score descending (ties keep their order), then empty rows."""
    up, sc = COLUMNS.index("Uploaded"), COLUMNS.index("Score")
    cell = lambda r, j: r[j] if j < len(r) else ""

    def key(item):
        i, r = item
        if is_yes(cell(r, up)):
            return (0, 0.0, i)
        if not any(_text(c) for c in r):
            return (2, 0.0, i)
        return (1, -_score(cell(r, sc)), i)
    current = list(range(len(values) - 1))                     # data rows by their index under the header
    want = [i for i, _ in sorted(enumerate(values[1:]), key=key)]
    moves = []
    for pos, i in enumerate(want):
        at = current.index(i)
        if at != pos:
            moves.append((at + 2, pos + 2))
            current.insert(pos, current.pop(at))
    return moves


def _add_v3_columns(table, title: str) -> list[list]:
    """Migrate the v2 layout: insert the four new columns after the date column (existing cells shift right with
    their values, nothing is rewritten) and write the new header. The next push fills the new cells."""
    at = V2_COLUMNS.index("Date") + 1
    table.insert_columns(title, at + 1, len(ADDED_IN_V3))
    table.write(title, [("A1", [list(COLUMNS)])])
    return table.read(title) or [list(COLUMNS)]


def _merge_caption_column(table, title: str, values: list[list]) -> list[list]:
    """Migrate a tab with the old Post Caption column: copy each caption into an empty Post Description, then
    delete the column server-side (the cells to its right, Published Date and ID, shift left with their values).
    Safe to repeat: if the delete fails, the next run copies nothing new and deletes again."""
    d, c = LEGACY_COLUMNS.index("Post Description"), LEGACY_COLUMNS.index("Post Caption")
    vcol = lambda name: chr(ord("A") + V2_COLUMNS.index(name))
    cell = lambda r, j: _text(r[j]) if j < len(r) else ""
    ranges = [(f"{vcol('Post Description')}{n}", [[cell(r, c)]]) for n, r in enumerate(values[1:], start=2)
              if cell(r, c).strip() and not cell(r, d).strip()]
    if ranges:
        table.write(title, ranges)
    table.delete_columns(title, [c + 1])
    return table.read(title) or [list(COLUMNS)]


LIGHT_GREEN = {"red": 0.851, "green": 0.918, "blue": 0.827}     # published (n8n set Uploaded = Yes)
LIGHT_YELLOW = {"red": 1.0, "green": 0.949, "blue": 0.8}        # post created by Step 10, not published yet


def row_color_rules() -> list[tuple[str, dict]]:
    """Whole-row backgrounds as Sheets formulas, so they follow the cells: green as soon as n8n writes
    Uploaded = Yes, yellow while a row has a post (the same test n8n uses to pick one) and is not uploaded."""
    up, url, desc = col("Uploaded"), col("Post URL"), col("Post Description")
    return [(f'=${up}2="Yes"', LIGHT_GREEN),
            (f'=AND(${up}2<>"Yes",OR(${url}2<>"",${desc}2<>""))', LIGHT_YELLOW)]


def ensure_tab(table, title: str) -> list[list]:
    values = table.read(title)
    if values is None:
        table.create(title, list(COLUMNS))
        table.layout(title, COLUMNS, WIDTHS, HIDDEN, YES_NO)
        return [list(COLUMNS)]
    header = [str(h) for h in (values[0] if values else [])]
    if not header:
        table.write(title, [("A1", [list(COLUMNS)])])
        table.layout(title, COLUMNS, WIDTHS, HIDDEN, YES_NO)
        return [list(COLUMNS)]
    if header[:len(LEGACY_COLUMNS)] == list(LEGACY_COLUMNS):
        values = _merge_caption_column(table, title, values)
        header = [str(h) for h in values[0]]
    if header[:len(V2_COLUMNS)] == list(V2_COLUMNS):
        values = _add_v3_columns(table, title)
        header = [str(h) for h in values[0]]
    if header[:len(COLUMNS)] != list(COLUMNS):
        raise StorageUnavailable(f"worksheet {title!r} does not have the Content columns in order "
                                 f"({', '.join(COLUMNS)}); fix row 1 or rename the tab")
    return values


def sync(table, title: str, store, creator_id: str, *, now: datetime, metrics_columns: dict | None = None,
         tz: str | None = None) -> dict:
    """Pull Uploaded / Published Date (and any metrics) into the local store, then push the local backlog to the tab."""
    store.ensure_worksheets()                  # adds columns from newer schemas; never rewrites existing data
    values = ensure_tab(table, title)
    header = [str(h) for h in values[0]]
    extra = {header.index(c): f for c, f in (metrics_columns or {}).items() if c in header}
    rows = [{**{c: (cells[j] if j < len(cells) else "") for j, c in enumerate(COLUMNS)},
             "_metrics": {f: (cells[j] if j < len(cells) else "") for j, f in extra.items()}} for cells in values[1:]]
    pulled = pull([r for r in rows if r.get("ID")], store, creator_id, now)
    data = store.read_many(["topic_backlog", "publishing_queue"])
    backlog = [r for r in data["topic_backlog"] if r.get("creator_id") in (None, creator_id)]
    exported = {q.get("topic_id") for q in data["publishing_queue"] if q.get("publishing_status") in EXPORTED}
    plan = plan_push(values, backlog, exported, tz or local_timezone())
    if plan["ranges"]:
        table.write(title, plan["ranges"])
    if plan["deletes"]:
        check = table.read(title) or []          # rows must still hold the IDs we read, or nothing is deleted
        ids = {n: (check[n - 1][COLUMNS.index("ID")] if n - 1 < len(check) and len(check[n - 1]) > COLUMNS.index("ID")
                   else None) for n, _ in plan["deletes"]}
        moved = [tid for n, tid in plan["deletes"] if str(ids.get(n)) != tid]
        if moved:
            raise StorageConflict(f"Content rows moved while syncing (e.g. {moved[0]}); run sync again")
        table.delete_rows(title, [n for n, _ in plan["deletes"]])
    moves = plan_order(table.read(title) or []) if (plan["ranges"] or plan["deletes"]) else plan_order(values)
    if moves:
        table.move_rows(title, moves)
    colors_set = bool(table.row_colors(title, row_color_rules(), len(COLUMNS)))
    return {"worksheet": title, **pulled, "rows_updated": plan["updated"], "rows_added": len(plan["inserted"]),
            "rows_removed": len(plan["deletes"]), "rows_moved": len(moves), "row_colors_set": colors_set}


# --------------------------------------------------------------------------- opening
def open_content_table(cfg: dict, *, env=None):
    """(table, title) for the configured Content tab, or (None, None) when it is disabled."""
    sheet = cfg.get("content_sheet") or {}
    if not sheet.get("enabled"):
        return None, None
    if env is None:
        from scripts.utils.env_file import runtime_env
        env = runtime_env()
    from scripts.integrations.google_sheets import GoogleSheetsStore, GoogleTable
    gs = GoogleSheetsStore.from_env(cfg, env=env)
    gs.check()
    return GoogleTable(gs), sheet["worksheet"]


def sync_configured(cfg: dict, store, *, now: datetime, env=None, table=None, title=None) -> dict | None:
    """Sync the configured Content tab with `store`; None when the tab is disabled."""
    if table is None:
        table, title = open_content_table(cfg, env=env)
    if table is None:
        return None
    return sync(table, title, store, cfg["creator_id"], now=now,
                metrics_columns=(cfg.get("content_sheet") or {}).get("metrics_columns"))


def main(argv=None) -> int:
    from scripts.persistence.store import open_store
    from scripts.research.config_loader import DEFAULT_CONFIG_DIR, load_yaml
    from scripts.research.date_normalizer import utcnow
    ap = argparse.ArgumentParser(description="Sync the Google Sheets Content tab with the local store.")
    ap.add_argument("command", choices=["sync"])
    ap.add_argument("--local-dir", type=Path)
    args = ap.parse_args(argv)
    try:
        cfg = load_yaml(DEFAULT_CONFIG_DIR / "persistence-rules.yaml")
        store = open_store(cfg, local_dir=args.local_dir)
        out = sync_configured(cfg, store, now=utcnow())
        print(json.dumps(out or {"status": "disabled"}, indent=2))
        return 0
    except (StorageUnavailable, StorageConflict) as e:
        print(json.dumps({"status": "failed", "error": str(e)}, indent=2))
        return 1


if __name__ == "__main__":
    sys.exit(main())
