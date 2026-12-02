from datetime import datetime, timezone

import pytest

from scripts.persistence import content_sheet as cs
from scripts.persistence.store import LocalStore, StorageUnavailable
from scripts.research.config_loader import DEFAULT_CONFIG_DIR, load_yaml

NOW = datetime(2026, 12, 1, 6, 0, tzinfo=timezone.utc)
TITLE = "Content"


class MemoryTable:
    """A tab held in memory, written only through the ranges given (like the Google adapter)."""

    def __init__(self):
        self.tabs, self.writes, self.moves = {}, [], []

    def read(self, title):
        return None if title not in self.tabs else [list(r) for r in self.tabs[title]]

    def create(self, title, header):
        self.tabs[title] = [list(header)]

    def layout(self, *a):
        pass

    def row_colors(self, title, rules, columns):
        changed = getattr(self, "color_rules", None) != rules
        self.color_rules = rules
        return changed

    def write(self, title, ranges):
        self.writes.append(ranges)
        rows = self.tabs[title]
        for a1, values in ranges:
            start = a1.split(":")[0]
            c, n = ord(start[0]) - ord("A"), int(start[1:])
            while len(rows) < n:
                rows.append([])
            row = rows[n - 1]
            row += [""] * (c + len(values[0]) - len(row))
            row[c:c + len(values[0])] = values[0]

    def delete_rows(self, title, numbers):
        for n in sorted(numbers, reverse=True):
            del self.tabs[title][n - 1]

    def insert_columns(self, title, before, count):
        for r in self.tabs[title]:
            if len(r) >= before - 1:
                r[before - 1:before - 1] = [""] * count

    def delete_columns(self, title, numbers):
        for r in self.tabs[title]:
            for n in sorted(numbers, reverse=True):
                if n - 1 < len(r):
                    del r[n - 1]

    def move_rows(self, title, moves):
        self.moves.append(list(moves))
        rows = self.tabs[title]
        for a, b in moves:
            rows.insert(b - 1, rows.pop(a - 1))

    def rows(self):
        return [dict(zip(cs.COLUMNS, r + [""] * (len(cs.COLUMNS) - len(r)))) for r in self.tabs[TITLE][1:]]

    def set(self, tid, column, value):
        for r in self.tabs[TITLE][1:]:
            if r[cs.COLUMNS.index("ID")] == tid:
                r[cs.COLUMNS.index(column)] = value


def topic(tid, title, status, score, **post):
    return {"topic_id": tid, "creator_id": "parth-patil", "event_fingerprint": f"fp-{tid}", "normalized_title": title,
            "status": status, "latest_score": score, "event_date": "2026-11-30",
            "primary_source_url": f"https://example.com/{tid}", "verification_status": "verified", "updated_at": "2026-12-01T00:00:00Z", **post}


@pytest.fixture
def store(tmp_path):
    cfg = load_yaml(DEFAULT_CONFIG_DIR / "persistence-rules.yaml")
    s = LocalStore(cfg, tmp_path)
    s.ensure_worksheets()
    s.upsert("topic_backlog", [
        topic("tp-00000000000a", "Copilot app", "awaiting_approval", 84, post_title="Copilot desktop", post_format="infographic",
              post_content="Caption with media", media_urls=["https://res.cloudinary.com/x/image-v2.png"]),
        topic("tp-00000000000b", "Text story", "awaiting_approval", 70, post_title="Plain post", post_format="text_post",
              post_content="The whole text post", media_urls=[]),
        topic("tp-00000000000c", "Reserve story", "reserve", 90),
        topic("tp-00000000000d", "Old story", "expired", 95),
        topic("tp-00000000000e", "Unconfirmed story", "reserve", 99, verification_status="partially_verified")])
    s.upsert("publishing_queue", [{"post_id": "run/post-001", "topic_id": "tp-00000000000a", "creator_id": "parth-patil",
                                   "run_id": "run", "post_title": "Copilot desktop", "post_format": "infographic",
                                   "approval_status": "pending", "publishing_status": "awaiting_approval",
                                   "updated_at": "2026-12-01T00:00:00Z"},
                                  {"post_id": "run/post-002", "topic_id": "tp-00000000000b", "creator_id": "parth-patil",
                                   "run_id": "run", "post_title": "Plain post", "post_format": "text_post",
                                   "approval_status": "pending", "publishing_status": "awaiting_approval",
                                   "updated_at": "2026-12-01T00:00:00Z"}])
    return s


def test_rows_have_only_the_content_columns_and_text_or_caption(store):
    t = MemoryTable()
    out = cs.sync(t, TITLE, store, "parth-patil", now=NOW)
    assert t.tabs[TITLE][0] == list(cs.COLUMNS)
    rows = {r["ID"]: r for r in t.rows()}
    assert list(rows) == ["tp-00000000000c", "tp-00000000000a", "tp-00000000000b"]           # score order; expired topic left out
    assert out["rows_added"] == 3
    m, x = rows["tp-00000000000a"], rows["tp-00000000000b"]
    assert "Post Caption" not in t.tabs[TITLE][0]
    assert (m["Type"], m["Post URL"], m["Post Description"]) == \
        ("Infographic", "https://res.cloudinary.com/x/image-v2.png", "Caption with media")
    assert (x["Type"], x["Post Description"], x["Post URL"]) == ("Text", "The whole text post", "")
    assert rows["tp-00000000000c"]["Type"] == "" and all(r["Uploaded"] == "No" and r["Published Date"] == "" for r in rows.values())


def test_uploaded_and_published_date_are_never_overwritten_and_flow_back(store):
    t = MemoryTable()
    cs.sync(t, TITLE, store, "parth-patil", now=NOW)
    assert "Approved" not in t.tabs[TITLE][0]
    t.set("tp-00000000000a", "Uploaded", "Yes")
    t.set("tp-00000000000a", "Published Date", "2026-12-02T10:00:03+05:30")
    b = {r["topic_id"]: r for r in store.read("topic_backlog")}["tp-00000000000a"]
    store.upsert("topic_backlog", [{**b, "post_title": "Copilot desktop, edited", "updated_at": "2026-12-01T01:00:00Z"}])
    t.writes.clear()
    out = cs.sync(t, TITLE, store, "parth-patil", now=NOW)
    row = {r["ID"]: r for r in t.rows()}["tp-00000000000a"]
    assert (row["Published Date"], row["Uploaded"], row["Post Title"]) == \
        ("2026-12-02T10:00:03+05:30", "Yes", "Copilot desktop, edited")
    written = [a1 for ranges in t.writes for a1, _ in ranges]
    assert written and not any(a1.startswith((cs.col("Uploaded"), cs.col("Published Date"))) for a1 in written)   # Uploaded / Published Date untouched
    assert out["published_recorded"] == 1
    assert store.read("published_history")[0]["published_at"] == "2026-12-02T04:30:03Z"
    assert {r["post_id"]: r for r in store.read("publishing_queue")}["run/post-001"]["publishing_status"] == "published"
    assert [p["post_id"] for p in store.read("published_history")] == ["run/post-001"]
    assert cs.sync(t, TITLE, store, "parth-patil", now=NOW)["published_recorded"] == 0   # once only


def test_closed_topics_leave_the_tab_unless_someone_acted_on_them(store):
    t = MemoryTable()
    cs.sync(t, TITLE, store, "parth-patil", now=NOW)
    t.set("tp-00000000000b", "Uploaded", "Yes")
    rows = {r["topic_id"]: r for r in store.read("topic_backlog")}
    store.upsert("topic_backlog", [{**rows["tp-00000000000c"], "status": "expired"}, {**rows["tp-00000000000b"], "status": "archived"}])
    out = cs.sync(t, TITLE, store, "parth-patil", now=NOW)
    assert out["rows_removed"] == 1
    assert [r["ID"] for r in t.rows()] == ["tp-00000000000b", "tp-00000000000a"]    # the uploaded row moves on top


def test_a_tab_with_other_columns_is_not_written(store):
    t = MemoryTable()
    t.tabs[TITLE] = [["Something", "Else"]]
    with pytest.raises(StorageUnavailable):
        cs.sync(t, TITLE, store, "parth-patil", now=NOW)
    assert t.tabs[TITLE] == [["Something", "Else"]]


def test_a_partial_export_shows_no_post(store):
    q = {r["post_id"]: r for r in store.read("publishing_queue")}["run/post-002"]
    store.upsert("publishing_queue", [{**q, "publishing_status": "draft", "updated_at": "2026-12-01T02:00:00Z"}])
    t = MemoryTable()
    cs.sync(t, TITLE, store, "parth-patil", now=NOW)
    row = {r["ID"]: r for r in t.rows()}["tp-00000000000b"]
    assert (row["Type"], row["Post Title"], row["Post Description"], row["Post URL"]) == ("", "", "", "")


def test_real_metrics_from_optional_columns_reach_published_history(store):
    t = MemoryTable()
    cs.sync(t, TITLE, store, "parth-patil", now=NOW)
    t.tabs[TITLE][0] += ["Impressions", "Reactions"]
    t.set("tp-00000000000a", "Uploaded", "Yes")
    for r in t.tabs[TITLE][1:]:
        if r[cs.COLUMNS.index("ID")] == "tp-00000000000a":
            r += ["1,200", "36"]
    out = cs.sync(t, TITLE, store, "parth-patil", now=NOW,
                  metrics_columns={"Impressions": "impressions", "Reactions": "reactions"})
    h = store.read("published_history")[0]
    assert (h["impressions"], h["reactions"], h["comments"]) == (1200, 36, None)
    assert out["metrics_updated"] == 1 and out["published_recorded"] == 1


def test_uploaded_rows_stay_on_top_and_waiting_rows_follow_by_score(store):
    t = MemoryTable()
    cs.sync(t, TITLE, store, "parth-patil", now=NOW)                        # c 90, a 84, b 70
    t.set("tp-00000000000b", "Uploaded", "Yes")
    t.set("tp-00000000000b", "Published Date", "2026-12-02T10:00:03+05:30")
    t.writes.clear()
    out = cs.sync(t, TITLE, store, "parth-patil", now=NOW)
    assert [r["ID"] for r in t.rows()] == ["tp-00000000000b", "tp-00000000000c", "tp-00000000000a"]
    assert out["rows_moved"] == 1
    assert not any(a1.startswith((cs.col("Uploaded"), cs.col("Published Date"))) for ranges in t.writes for a1, _ in ranges)   # moved, never rewritten
    # a new topic scoring above the waiting rows is placed among them by score, under the uploaded row
    store.upsert("topic_backlog", [topic("tp-00000000000f", "Hot story", "reserve", 93),
                                   topic("tp-000000000010", "Small story", "reserve", 50)])
    cs.sync(t, TITLE, store, "parth-patil", now=NOW)
    rows = t.rows()
    assert [r["ID"] for r in rows] == ["tp-00000000000b", "tp-00000000000f", "tp-00000000000c", "tp-00000000000a",
                                       "tp-000000000010"]
    assert (rows[0]["Uploaded"], rows[0]["Published Date"]) == ("Yes", "2026-12-02T10:00:03+05:30")
    t.moves.clear()
    assert cs.sync(t, TITLE, store, "parth-patil", now=NOW)["rows_moved"] == 0 and not t.moves   # already in order


def test_plan_order_keeps_uploaded_order_and_breaks_score_ties_by_position():
    head = list(cs.COLUMNS)
    def row(tid, score, up):
        r = [""] * len(cs.COLUMNS)
        r[0], r[cs.COLUMNS.index("Score")], r[cs.COLUMNS.index("Uploaded")], r[-1] = tid, score, up, tid
        return r
    values = [head, row("w1", 70, "No"), row("u1", 95, "Yes"), row("w2", 80, "No"), row("u2", 40, "Yes"),
              row("w3", 80, "No"), [], row("w4", "", "No")]
    rows = [list(r) for r in values]
    for a, b in cs.plan_order(values):
        rows.insert(b - 1, rows.pop(a - 1))
    assert [r[0] if r else "" for r in rows[1:]] == ["u1", "u2", "w2", "w3", "w1", "w4", ""]


def test_a_tab_with_the_old_caption_column_is_migrated(store):
    t = MemoryTable()
    old = list(cs.LEGACY_COLUMNS)
    row = lambda tid, desc, cap, up, pub: ["T", "2026-11-30", 80, up, "", "Infographic", "Title", "u", desc, cap, pub, tid]
    t.tabs[TITLE] = [old, row("tp-00000000000a", "", "Caption with media", "Yes", "2026-12-02T10:00:03+05:30"),
                     row("tp-00000000000b", "The whole text post", "", "No", "")]
    cs.sync(t, TITLE, store, "parth-patil", now=NOW)
    assert t.tabs[TITLE][0] == list(cs.COLUMNS)
    rows = {r["ID"]: r for r in t.rows()}
    a = rows["tp-00000000000a"]
    assert (a["Post Description"], a["Uploaded"], a["Published Date"]) == \
        ("Caption with media", "Yes", "2026-12-02T10:00:03+05:30")          # n8n's cells kept, shifted left
    assert rows["tp-00000000000b"]["Post Description"] == "The whole text post"


def test_dates_and_update_reason_columns(store):
    rows = {r["topic_id"]: r for r in store.read("topic_backlog")}
    a = {**rows["tp-00000000000a"], "first_discovered_at": "2026-12-01T03:30:00Z", "updated_at": "2026-12-01T07:00:00Z",
         "status_history": [{"at": "2026-12-01T03:30:00Z", "from": "discovered", "to": "selected", "reason": "Top pick"},
                            {"at": "2026-12-01T05:00:00Z", "from": "selected", "to": "generated", "reason": "made"},
                            {"at": "2026-12-01T07:00:00Z", "from": "generated", "to": "awaiting_approval",
                             "reason": "exported to the Publishing Queue by Step 10"}]}
    c = {**rows["tp-00000000000c"], "previous_score": 72, "latest_score": 90,
         "score_change_reason": "AWS confirmed general availability"}
    store.upsert("topic_backlog", [a, c])
    t = MemoryTable()
    cs.sync(t, TITLE, store, "parth-patil", now=NOW, tz="Asia/Kolkata")
    got = {r["ID"]: r for r in t.rows()}
    ra, rc = got["tp-00000000000a"], got["tp-00000000000c"]
    assert (ra["Found On"], ra["Post Created On"], ra["Updated On"]) == \
        ("2026-12-01 09:00", "2026-12-01 10:30", "2026-12-01 12:30")                   # local time
    assert ra["Update Reason"] == "Post exported: exported to the Publishing Queue by Step 10"
    assert rc["Update Reason"] == "Score up 72 → 90: AWS confirmed general availability"
    assert rc["Post Created On"] == ""                                                # no post yet
    assert ra["News Date"] == "2026-11-30"


def test_a_v2_tab_gets_the_new_columns_inserted_without_rewriting_n8n_cells(store):
    t = MemoryTable()
    v2 = list(cs.V2_COLUMNS)
    t.tabs[TITLE] = [v2, ["T", "2026-11-30", 84, "Yes", "", "Infographic", "Title", "u", "Caption",
                          "2026-12-02T10:00:03+05:30", "tp-00000000000a"]]
    cs.sync(t, TITLE, store, "parth-patil", now=NOW)
    assert t.tabs[TITLE][0] == list(cs.COLUMNS)
    r = {x["ID"]: x for x in t.rows()}["tp-00000000000a"]
    assert (r["Uploaded"], r["Published Date"], r["News Date"]) == ("Yes", "2026-12-02T10:00:03+05:30", "2026-11-30")
    assert r["Update Reason"] and r["Updated On"]
    written = [a1 for ranges in t.writes for a1, _ in ranges]
    assert not any(a1.startswith((cs.col("Uploaded"), cs.col("Published Date"))) for a1 in written)


def test_rows_are_coloured_green_when_published_and_yellow_while_waiting():
    rules = cs.row_color_rules()
    up, url, desc = cs.col("Uploaded"), cs.col("Post URL"), cs.col("Post Description")
    assert (up, url, desc) == ("H", "L", "M")
    assert rules[0] == (f'=${up}2="Yes"', cs.LIGHT_GREEN)
    assert rules[1] == (f'=AND(${up}2<>"Yes",OR(${url}2<>"",${desc}2<>""))', cs.LIGHT_YELLOW)
