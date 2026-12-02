import copy
from zoneinfo import ZoneInfo
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from scripts.persistence.store import LocalStore, StorageConflict
from scripts.research.config_loader import build_selection_context
from scripts.selection.execute_daily import prepare, finalize, sync
from scripts.utils.run_paths import read_json, write_json

ROOT = Path(__file__).resolve().parents[2]
RUN = "2026-11-30-052216-169763"
NOW = datetime(2026, 11, 30, 6, 46, tzinfo=timezone.utc)


@pytest.fixture
def scenario(tmp_path):
    runs = tmp_path / "runs"
    run = runs / RUN
    run.mkdir(parents=True)
    shutil.copytree(ROOT / "tests" / "fixtures" / "real-run" / RUN / "step-03" / "data", run / "step-03" / "data")
    ctx = build_selection_context()
    store = LocalStore(ctx["persistence"], tmp_path / "store")
    store.ensure_worksheets()
    return run, ctx, store


def evaluations():
    doc = read_json(ROOT / "tests" / "fixtures" / "real-run" / RUN / "step-04" / "data" / "topic_evaluations.json")
    doc = {k: doc[k] for k in ("schema_version", "run_id", "evaluated_by", "selection_reasoning", "evaluations")}
    for e in doc["evaluations"]:
        if e["selection_status"] == "selected" and e["event_id"] != "event-012":
            e["selection_status"] = "reserve"
            e["handoff"] = None
            e["selection_reason"] = "Retained for a later opportunity in this simulated daily run."
    return doc


def test_real_inputs_are_persisted_with_one_slot(scenario):
    run, ctx, store = scenario
    result = prepare(run, ctx, store, runs_dir=run.parent, now=NOW)
    assert result["pool_size"] == 23
    assert result["selection_limit"] == 1
    report = finalize(run, ctx, store, evaluations(), now=NOW)
    assert report["counts"]["selected_topics"] == 1
    rows = store.read("topic_backlog")
    assert len(rows) == 23
    assert sum(r["status"] == "selected" for r in rows) == 1
    assert all(r["last_verified_at"] == "2026-11-30T06:15:24Z" for r in rows)
    assert len(read_json(run / "step-04" / "data" / "selected_topics.json")["topics"]) == 1


def test_changed_persistent_state_blocks_finalize(scenario):
    run, ctx, store = scenario
    prepare(run, ctx, store, runs_dir=run.parent, now=NOW)
    # A second writer changed the visible history between editorial review and commit.
    store._write_raw(store.sheets["execution_logs"].title, None, {0: ["other-run", ctx["persistence"]["creator_id"]]})
    with pytest.raises(StorageConflict):
        finalize(run, ctx, store, evaluations(), now=NOW)
    assert not (run / "step-04" / "data" / "selected_topics.json").exists()


def test_local_selection_alone_is_not_treated_as_publication(scenario):
    run, ctx, store = scenario
    prior = run.parent / "2026-11-29-070000-111111" / "step-04" / "data"
    prior.mkdir(parents=True)
    shutil.copy(ROOT / "tests" / "fixtures" / "real-run" / RUN / "step-04" / "data" / "selected_topics.json", prior / "selected_topics.json")
    prepare(run, ctx, store, runs_dir=run.parent, now=NOW)
    context = read_json(run / "step-04" / "data" / "eligible_topics.json")
    topic = next(t for t in context["topics"] if t["event_id"] == "event-012")
    assert topic["history"]["signal"] == "discovered_before"
    assert any(m["kind"] == "selected" for m in topic["history"]["matches"])


def test_local_history_change_blocks_finalize(scenario):
    run, ctx, store = scenario
    prepare(run, ctx, store, runs_dir=run.parent, now=NOW)
    prior = run.parent / "2026-11-29-070000-111111" / "step-04" / "data"
    prior.mkdir(parents=True)
    shutil.copy(ROOT / "tests" / "fixtures" / "real-run" / RUN / "step-04" / "data" / "selected_topics.json", prior / "selected_topics.json")
    with pytest.raises(StorageConflict, match="local history changed"):
        finalize(run, ctx, store, evaluations(), now=NOW)


def test_queue_topic_is_excluded_even_when_backlog_status_is_available(scenario):
    run, ctx, store = scenario
    prepare(run, ctx, store, runs_dir=run.parent, now=NOW)
    finalize(run, ctx, store, evaluations(), now=NOW)
    row = next(r for r in store.read("topic_backlog") if r["status"] == "available")
    store.upsert("publishing_queue", [{"post_id": "fixture-queued", "topic_id": row["topic_id"],
                                       "creator_id": ctx["persistence"]["creator_id"],
                                       "publishing_status": "scheduled"}])
    next_run = run.parent / "2026-12-01-070000-bbbbbb"
    next_run.mkdir()
    shutil.copytree(run / "step-03" / "data", next_run / "step-03" / "data")
    doc = read_json(next_run / "step-03" / "data" / "verified_topics.json")
    doc["topics"] = []
    doc["run_id"] = next_run.name
    write_json(next_run / "step-03" / "data" / "verified_topics.json", doc)
    prepare(next_run, ctx, store, runs_dir=run.parent, now=NOW + timedelta(days=1))
    state = read_json(next_run / "step-04" / "data" / "execution_state.json")
    assert all(e["topic_id"] != row["topic_id"] for e in state["pool"]["entries"])


def test_interrupted_write_can_be_recovered(scenario, monkeypatch):
    run, ctx, store = scenario
    prepare(run, ctx, store, runs_dir=run.parent, now=NOW)
    original = store.upsert
    def fail_archive(name, rows, **kwargs):
        if name == "archive":
            raise RuntimeError("simulated interruption")
        return original(name, rows, **kwargs)
    monkeypatch.setattr(store, "upsert", fail_archive)
    with pytest.raises(RuntimeError, match="simulated"):
        finalize(run, ctx, store, evaluations(), now=NOW)
    assert not (run / "step-04" / "data" / "selected_topics.json").exists()
    monkeypatch.setattr(store, "upsert", original)
    assert sync(run, ctx, store)["status"] == "recovered"
    assert len(read_json(run / "step-04" / "data" / "selected_topics.json")["topics"]) == 1
    assert len(store.read("topic_backlog")) == 23


def test_recovery_refuses_a_partially_written_row_changed_by_another_actor(scenario, monkeypatch):
    run, ctx, store = scenario
    prepare(run, ctx, store, runs_dir=run.parent, now=NOW)
    original = store.upsert
    def fail_archive(name, rows, **kwargs):
        if name == "archive":
            raise RuntimeError("simulated interruption")
        return original(name, rows, **kwargs)
    monkeypatch.setattr(store, "upsert", fail_archive)
    with pytest.raises(RuntimeError):
        finalize(run, ctx, store, evaluations(), now=NOW)
    monkeypatch.setattr(store, "upsert", original)
    row = store.read("topic_backlog")[0]
    row["status_reason"] = "Changed by an external operator"
    store.upsert("topic_backlog", [row])
    with pytest.raises(StorageConflict, match="changed after"):
        sync(run, ctx, store)


def test_sequential_backlog_and_occupied_slot(scenario):
    """Synthetic publishing outcomes; source topics and prior editorial assessments are real."""
    run, ctx, store = scenario
    prepare(run, ctx, store, runs_dir=run.parent, now=NOW)
    finalize(run, ctx, store, evaluations(), now=NOW)
    first = store.read("topic_backlog")
    rocket = next(r for r in first if r["status"] == "selected")
    store.upsert("published_history", [{"post_id": "fixture-published-1", "topic_id": rocket["topic_id"],
                                       "creator_id": ctx["persistence"]["creator_id"],
                                       "published_at": NOW.isoformat()}])
    original_eval = {e["event_id"]: e for e in evaluations()["evaluations"]}
    # Keep the original handoffs for the two real selected topics used in this simulation.
    original_full = read_json(ROOT / "tests" / "fixtures" / "real-run" / RUN / "step-04" / "data" / "topic_evaluations.json")
    original_eval.update({e["event_id"]: e for e in original_full["evaluations"] if e.get("handoff")})
    for day, chosen in ((1, "SIMULATED"), (2, "event-019"), (3, None)):
        next_id = f"2026-12-0{day}-070000-00000{day}"
        next_run = run.parent / next_id
        next_run.mkdir()
        shutil.copytree(run / "step-03" / "data", next_run / "step-03" / "data")
        doc = read_json(next_run / "step-03" / "data" / "verified_topics.json")
        if day == 1:
            synthetic = copy.deepcopy(next(t for t in doc["topics"] if t["event_id"] == "event-035"))
            synthetic["normalized_title"] = "SIMULATED major new AI development"
            synthetic["original_event_date"]["value"] = (NOW + timedelta(days=1, minutes=-30)).isoformat()
            synthetic["primary_source"] = copy.deepcopy(next(t for t in doc["topics"]
                                                             if t["event_id"] == "event-019")["primary_source"])
            synthetic["primary_source"]["url"] = "https://example.test/day-two-major-development"
            synthetic["supporting_sources"] = []
            for claim in synthetic["verified_claims"] + synthetic["partially_supported_claims"]:
                for evidence in claim["evidence"]:
                    evidence["url"] = "https://example.test/day-two-major-development"
            doc["topics"] = [synthetic]
        else:
            doc["topics"] = []  # no new research on these explicitly simulated days
        doc["run_id"] = next_id
        write_json(next_run / "step-03" / "data" / "verified_topics.json", doc)
        now = NOW + timedelta(days=day)
        if day == 3:
            store.upsert("publishing_queue", [{"post_id": "fixture-occupied", "creator_id": ctx["persistence"]["creator_id"],
                                               "scheduled_at": now.isoformat(), "publishing_status": "scheduled"}])
        prepared = prepare(next_run, ctx, store, runs_dir=run.parent, now=now)
        state = read_json(next_run / "step-04" / "data" / "execution_state.json")
        choices = []
        for entry in state["pool"]["entries"]:
            source_id = entry["evidence_reference"]["event_id"]
            ev = copy.deepcopy(original_eval[source_id])
            ev["event_id"] = entry["pool_id"]
            if chosen == "SIMULATED" and entry["origin"] == "current_run":
                for criterion in ctx["selection"]["criteria"]:
                    ev["scores"][criterion["id"]]["score"] = criterion["max_score"]
                    ev["scores"][criterion["id"]]["justification"] = "Synthetic ranking fixture."
                ev["selection_status"] = "selected"
            elif source_id == chosen:
                ev["selection_status"] = "selected"
                ev["override_reason"] = "Fixture selects a distinct research opportunity after the earlier publication."
            elif ev["selection_status"] == "selected":
                ev["selection_status"] = "reserve"
                ev["handoff"] = None
            choices.append(ev)
        doc = {"schema_version": "1.0", "run_id": next_id, "evaluated_by": "simulation fixture",
               "selection_reasoning": "Simulated daily comparison using prior editorial assessments.", "evaluations": choices}
        result = finalize(next_run, ctx, store, doc, now=now)
        assert result["counts"]["selected_topics"] == (1 if chosen else 0)
        assert not any(e["topic_id"] == rocket["topic_id"] for e in state["pool"]["entries"])
        if chosen:
            row = next(r for r in store.read("topic_backlog") if r["status"] == "selected"
                       and r["topic_id"] != rocket["topic_id"])
            store.upsert("published_history", [{"post_id": f"fixture-published-{day+1}", "topic_id": row["topic_id"],
                                               "creator_id": ctx["persistence"]["creator_id"],
                                               "published_at": now.isoformat()}])
        else:
            # a waiting post no longer shrinks the run: the full batch is made, expected after the waiting post
            assert prepared["selection_limit"] == 1
            slots = state["slots"]["publish_slots"]
            assert len(slots) == 1 and slots[0][:10] > now.astimezone(ZoneInfo("Asia/Kolkata")).date().isoformat()


def test_simulated_new_high_score_competes_with_backlog(scenario):
    """All changed titles, dates and scores below are test fixtures, not market claims."""
    run, ctx, store = scenario
    prepare(run, ctx, store, runs_dir=run.parent, now=NOW)
    finalize(run, ctx, store, evaluations(), now=NOW)
    winner = next(r for r in store.read("topic_backlog") if r["status"] == "selected")
    store.upsert("published_history", [{"post_id": "fixture-1", "topic_id": winner["topic_id"],
                                       "creator_id": ctx["persistence"]["creator_id"], "published_at": NOW.isoformat()}])
    rows = store.read("topic_backlog")
    expires = next(r for r in rows if r["status"] == "reserve" and r["freshness_class"] == "recent_news")
    expires["expires_at"] = (NOW + timedelta(hours=1)).isoformat()
    store.upsert("topic_backlog", [expires])
    new_run = run.parent / "2026-12-01-070000-aaaaaa"
    new_run.mkdir()
    shutil.copytree(run / "step-03" / "data", new_run / "step-03" / "data")
    verified = read_json(new_run / "step-03" / "data" / "verified_topics.json")
    fake = copy.deepcopy(next(t for t in verified["topics"] if t["event_id"] == "event-019"))
    fake["normalized_title"] = "SIMULATED breakthrough in synthetic test technology"
    fake["original_event_date"]["value"] = (NOW + timedelta(days=1, minutes=-30)).isoformat()
    fake["primary_source"]["url"] = "https://example.test/synthetic-announcement"
    fake["supporting_sources"] = []
    weak = copy.deepcopy(next(t for t in verified["topics"] if t["event_id"] == "event-001"))
    weak["normalized_title"] = "SIMULATED minor test announcement"
    weak["original_event_date"]["value"] = (NOW + timedelta(days=1, minutes=-30)).isoformat()
    weak["primary_source"] = copy.deepcopy(fake["primary_source"])
    weak["primary_source"]["url"] = "https://example.test/synthetic-minor"
    weak["supporting_sources"] = []
    rediscovered = copy.deepcopy(next(t for t in verified["topics"] if t["event_id"] == "event-020"))
    extra = copy.deepcopy(rediscovered["primary_source"])
    extra["url"] = "https://example.test/additional-coverage"
    rediscovered["supporting_sources"].append(extra)
    verified["topics"] = [fake, weak, rediscovered]
    verified["run_id"] = new_run.name
    write_json(new_run / "step-03" / "data" / "verified_topics.json", verified)
    now = NOW + timedelta(days=1)
    prepare(new_run, ctx, store, runs_dir=run.parent, now=now)
    state = read_json(new_run / "step-04" / "data" / "execution_state.json")
    original = {e["event_id"]: e for e in read_json(ROOT / "tests" / "fixtures" / "real-run" / RUN / "step-04" / "data" / "topic_evaluations.json")["evaluations"]}
    decisions = []
    for entry in state["pool"]["entries"]:
        ev = copy.deepcopy(original[entry["evidence_reference"]["event_id"]])
        ev["event_id"] = entry["pool_id"]
        if entry["topic"]["normalized_title"].startswith("SIMULATED breakthrough"):
            for criterion in ctx["selection"]["criteria"]:
                ev["scores"][criterion["id"]]["score"] = criterion["max_score"]
                ev["scores"][criterion["id"]]["justification"] = "Synthetic high-score fixture for ranking behavior."
            ev["selection_status"] = "selected"
        elif entry["topic"]["normalized_title"].startswith("SIMULATED minor"):
            for criterion in ctx["selection"]["criteria"]:
                ev["scores"][criterion["id"]]["score"] = 1
                ev["scores"][criterion["id"]]["justification"] = "Synthetic weak-score fixture."
            ev["selection_status"] = "rejected_low_score"
            ev["handoff"] = None
        elif ev["selection_status"] == "selected":
            ev["selection_status"] = "reserve"
            ev["handoff"] = None
        decisions.append(ev)
    results = {"schema_version": "1.0", "run_id": new_run.name, "evaluated_by": "synthetic fixture",
               "selection_reasoning": "Test that the highest scoring synthetic candidate competes with backlog.",
               "evaluations": decisions}
    report = finalize(new_run, ctx, store, results, now=now)
    selected = read_json(new_run / "step-04" / "data" / "selected_topics.json")["topics"]
    assert report["counts"]["selected_topics"] == 1
    assert selected[0]["normalized_title"].startswith("SIMULATED")
    assert selected[0]["total_score"] == 100
    assert any(e["origin"] == "backlog" for e in state["pool"]["entries"])
    assert any(e["origin"] == "rediscovered" for e in state["pool"]["entries"])
    assert state["pool"]["expired"]
    assert any("https://example.test/additional-coverage" in (r.get("supporting_source_urls") or [])
               for r in store.read("topic_backlog"))


def test_adopt_stores_a_run_local_step04_in_the_workbook_once(scenario):
    from scripts.selection.execute_daily import adopt
    run, ctx, store = scenario
    shutil.copytree(ROOT / "tests" / "fixtures" / "real-run" / RUN / "step-04" / "data", run / "step-04" / "data",
                    ignore=shutil.ignore_patterns("sheets_adoption.json", "backlog_updates.json"))
    for p in (ROOT / "tests" / "fixtures" / "real-run" / RUN / "step-07" / "data" / "posts").glob("*/content.json"):
        dst = run / "step-07" / "data" / "posts" / p.parent.name / "content.json"
        dst.parent.mkdir(parents=True)
        shutil.copyfile(p, dst)
    # Step 10 already exported the posted topic and opened the run's log row
    exported = {"topic_id": "tp-ea4bee78252a", "creator_id": "parth-patil", "event_fingerprint": "ef-x",
                "normalized_title": "Rocket.new shutting down", "status": "awaiting_approval",
                "updated_at": "2026-12-01T06:45:42Z", "export_status": "queued"}
    store.upsert("topic_backlog", [exported])
    store.upsert("execution_logs", [{"run_id": RUN, "creator_id": "parth-patil", "execution_date": "2026-12-01",
                                     "export_status": "success", "exported_posts": 1}])
    out = adopt(run, ctx, store, now=NOW)
    assert out["status"] == "adopted" and out["topics_written"] == 22
    assert out["left_unchanged"] == [{"event_id": "event-012", "topic_id": "tp-ea4bee78252a",
                                      "status": "awaiting_approval"}]
    rows = {r["topic_id"]: r for r in store.read("topic_backlog")}
    assert len(rows) == 23 and rows["tp-ea4bee78252a"]["status"] == "awaiting_approval"   # untouched
    assert not any(r["status"] == "selected" for r in rows.values())      # unused picks went back to the backlog
    assert sum(r["status"] in ("available", "reserve") for r in rows.values()) == 16
    assert len(store.read("archive")) == 6
    log = next(r for r in store.read("execution_logs") if r["run_id"] == RUN)
    assert log["export_status"] == "success" and log["selected_topics"] == 3 and log["generated_posts"] == 1
    assert adopt(run, ctx, store, now=NOW)["status"] == "already_adopted"
