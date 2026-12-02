from datetime import datetime, timezone
import os
import time

import pytest

from scripts.persistence.backlog import RunLock, EvidenceStore, _expiry
from scripts.persistence.lifecycle import recover
from scripts.persistence.store import LocalStore, StorageConflict, StorageUnavailable
from scripts.research.config_loader import build_selection_context


def test_old_lock_requires_reconciliation(tmp_path):
    path = tmp_path / "creator.lock"
    path.write_text("unknown owner")
    os.utime(path, (time.time() - 7200, time.time() - 7200))
    with pytest.raises(StorageConflict), RunLock(path, stale_seconds=1):
        pass
    assert path.read_text() == "unknown owner"


@pytest.mark.parametrize("status", ["generating", "generated", "awaiting_approval", "scheduled", "failed"])
def test_missing_queue_does_not_release_inflight_content(status):
    row = {"topic_id": "tp-1", "status": status}
    assert recover(row, [], now=datetime.now(timezone.utc), run_id="run", policy={}) is None


def test_upsert_rejects_existing_duplicate_keys(tmp_path):
    cfg = build_selection_context()["persistence"]
    store = LocalStore(cfg, tmp_path)
    store.ensure_worksheets()
    sheet = store.sheets["topic_backlog"]
    values = [[*sheet.columns], ["tp-duplicate"], ["tp-duplicate"]]
    from scripts.utils.run_paths import write_json
    write_json(store._path(sheet.title), {"title": sheet.title, "values": values})
    # Empty batches still detect corruption before any write.
    with pytest.raises(StorageConflict, match="duplicate"):
        store.upsert("topic_backlog", [])


def test_blank_worksheet_is_not_treated_as_empty_history(tmp_path):
    cfg = build_selection_context()["persistence"]
    store = LocalStore(cfg, tmp_path)
    store._create_worksheets([store.sheets["published_history"].title])
    with pytest.raises(StorageUnavailable, match="not initialized"):
        store.read("published_history")


def test_stale_reservation_requires_owner_artifact_check(tmp_path):
    now = datetime.now(timezone.utc)
    row = {"topic_id": "tp-1", "status": "selected", "reserved_by_run_id": "run-1",
           "related_post_id": "run-1/post-001", "reservation_expires_at": "2020-01-01T00:00:00Z"}
    evidence = EvidenceStore(tmp_path)
    assert not evidence.generation_absent(row)  # missing owner run is uncertainty
    assert recover(row, [], now=now, run_id="run-2", policy={}) is None
    (tmp_path / "run-1").mkdir()
    assert recover(row, [], now=now, run_id="run-2", policy={},
                   generation_absent=evidence.generation_absent(row))[0]["status"] == "available"
    (tmp_path / "run-1" / "posts" / "post-001").mkdir(parents=True)
    assert not evidence.generation_absent(row)


def test_date_only_expiry_matches_freshness_policy():
    ctx = build_selection_context()
    now = datetime(2026, 11, 30, tzinfo=timezone.utc)
    assert _expiry("2026-11-29", "recent_news", None, now, ctx).startswith("2026-12-02T23:59:59")
