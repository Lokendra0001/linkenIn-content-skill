"""Step 05 end to end over deterministic fixtures: Step 04 output -> prepare -> (collect) ->
Claude's strategy decisions -> finalize. No network: collect uses httpx.MockTransport."""

import json
from datetime import timedelta

import httpx
import pytest
from conftest import Router, fake_resolver
from strategy_scenario import additional_claim, build_step04, decisions, ready_decision, selected_topics

from scripts.generation.strategy.decision_validator import DecisionError
from scripts.generation.strategy.execute_step05 import (BlockedError, POST_FILES, collect, finalize, main, prepare,
                                                         previous_step_hashes)
from scripts.research.config_loader import build_selection_context
from scripts.research.schema import validate_document
from scripts.utils.run_paths import read_json, write_json


@pytest.fixture
def sctx():
    return build_selection_context()


def out(run_dir, *parts):
    return read_json(run_dir.joinpath("step-05", "data", *parts))


def snapshot(run_dir):
    return {p: p.read_bytes() for d in ("step-02", "step-03", "step-04") for p in (run_dir / d).rglob("*")
            if p.is_file()}


# --------------------------------------------------------------------------- happy path
def test_end_to_end_single_default_topic(tmp_path, now, sctx):
    runs, run_dir = build_step04(tmp_path, now, sctx, n_selected=2)
    before = snapshot(run_dir)
    prepared = prepare(run_dir, sctx, runs_dir=runs, now=now)
    assert prepared["status"] == "prepared"
    # default_posts_per_day is 1: only the highest-priority selected topic gets a strategy
    assert [p["post_id"] for p in prepared["posts"]] == ["post-001"]
    assert [n["post_id"] for n in prepared["not_processed"]] == ["post-002"]
    assert "posts_per_run" in prepared["not_processed"][0]["reason"]
    context = out(run_dir, "strategy_context.json")
    assert context["creator"]["target_audience"] and context["history"]["check_status"] == "partial"
    view = context["posts"][0]
    assert {c["claim_id"] for c in view["handoff"]["supported_claims"]} == {"event-001-c1", "event-001-c2"}
    assert any(e["claim_id"] == "event-001-c3" for e in view["always_excluded"])

    report = finalize(run_dir, decisions(ready_decision()), sctx, now=now)
    assert report["outcome"] == "success_with_warnings"          # run-local identity, partial history
    assert report["counts"]["ready"] == 1 and report["counts"]["not_processed"] == 1
    post = run_dir / "step-05" / "data" / "posts" / "post-001"
    assert sorted(p.name for p in post.iterdir()) == sorted(POST_FILES)
    strategy = out(run_dir, "posts", "post-001", "content_strategy.json")
    assert validate_document(strategy, None, "strategy.schema.json") == []
    assert (strategy["post_id"], strategy["event_id"]) == ("post-001", "event-001")
    assert strategy["topic_id"] == prepared["posts"][0]["topic_id"]
    assert strategy["persistence"]["topic_id_source"] == "derived_run_local"
    assert strategy["selected_angle"]["angle_id"] == "a2"
    assert {c["claim_id"] for c in strategy["approved_claims"]} == {"event-001-c1", "event-001-c2"}
    # attribution and limitations from the Step 04 handoff survive
    assert [a["claim_id"] for a in strategy["required_attributions"]] == ["event-001-c2"]
    assert strategy["factual_limitations"] == ["Pricing is not known."]
    excluded = {e["text"] for e in strategy["excluded_claims"]}
    assert {"Acme's founder is under investigation", "Acme plans an IPO next year"} <= excluded
    assert out(run_dir, "validation_report.json")["passed"]
    assert out(run_dir, "posts", "post-001", "validation_report.json")["passed"]
    assert read_json(run_dir / "run_status.json")["steps"]["05"]["status"] == "success_with_warnings"
    assert snapshot(run_dir) == before                              # earlier steps untouched


def test_cli_prepare_and_finalize(tmp_path, now, sctx, capsys):
    runs, run_dir = build_step04(tmp_path, now, sctx, n_selected=1)
    assert main(["prepare", "--run-id", run_dir.name, "--runs-dir", str(runs)]) == 0
    f = tmp_path / "decisions.json"
    f.write_text(json.dumps(decisions(ready_decision())))
    capsys.readouterr()
    assert main(["finalize", "--run-id", run_dir.name, "--runs-dir", str(runs), "--decisions", str(f)]) == 0
    assert json.loads(capsys.readouterr().out)["outcome"] == "success_with_warnings"
    f.write_text(json.dumps(decisions()))
    assert main(["finalize", "--run-id", run_dir.name, "--runs-dir", str(runs), "--decisions", str(f),
                 "--rerun"]) == 1
    assert out(run_dir, "strategy_report.json")["posts"][0]["strategy_status"] == "ready"


# --------------------------------------------------------------------------- inputs
def test_no_selected_topic_is_no_work(tmp_path, now, sctx):
    runs, run_dir = build_step04(tmp_path, now, sctx, selected=False)
    result = prepare(run_dir, sctx, runs_dir=runs, now=now)
    assert result["status"] == "no_work" and result["posts"] == []
    assert out(run_dir, "strategy_report.json")["outcome"] == "no_work"
    with pytest.raises(BlockedError):
        finalize(run_dir, decisions(), sctx, now=now)


def test_missing_step04_blocks(tmp_path, now, sctx):
    runs, run_dir = build_step04(tmp_path, now, sctx)
    (run_dir / "step-04" / "data" / "selected_topics.json").unlink()
    with pytest.raises(BlockedError, match="Step 04 output missing"):
        prepare(run_dir, sctx, runs_dir=runs, now=now)


def test_invalid_selection_status_blocks(tmp_path, now, sctx):
    runs, run_dir = build_step04(tmp_path, now, sctx)
    doc = selected_topics(run_dir)
    doc["topics"][0]["selection_status"] = "reserve"
    write_json(run_dir / "step-04" / "data" / "selected_topics.json", doc)
    with pytest.raises(BlockedError):
        prepare(run_dir, sctx, runs_dir=runs, now=now)


def test_failed_step04_validation_blocks(tmp_path, now, sctx):
    runs, run_dir = build_step04(tmp_path, now, sctx)
    v = read_json(run_dir / "step-04" / "data" / "validation_report.json")
    write_json(run_dir / "step-04" / "data" / "validation_report.json", {**v, "passed": False})
    with pytest.raises(BlockedError, match="validation did not pass"):
        prepare(run_dir, sctx, runs_dir=runs, now=now)


def test_expired_topic_is_skipped_and_next_one_used(tmp_path, now, sctx):
    runs, run_dir = build_step04(tmp_path, now, sctx, n_selected=2)
    doc = selected_topics(run_dir)
    doc["topics"][0]["freshness_constraints"]["use_by"] = (now - timedelta(hours=1)).isoformat()
    write_json(run_dir / "step-04" / "data" / "selected_topics.json", doc)
    result = prepare(run_dir, sctx, runs_dir=runs, now=now)
    assert [p["post_id"] for p in result["posts"]] == ["post-002"]
    assert result["not_processed"][0]["post_id"] == "post-001"
    assert result["not_processed"][0]["reason"].startswith("expired")


def test_historical_replay_is_labelled(tmp_path, now, sctx):
    runs, run_dir = build_step04(tmp_path, now, sctx, n_selected=1)
    result = prepare(run_dir, sctx, runs_dir=runs, now=now, as_of=now - timedelta(hours=2))
    assert result["evaluation"]["mode"] == "historical_replay"
    view = out(run_dir, "strategy_context.json")["posts"][0]["freshness"]
    assert view["at_evaluation"]["evaluated_at"] != view["live"]["evaluated_at"]


def test_persistent_identity_and_reservation_are_carried(tmp_path, now, sctx):
    runs, run_dir = build_step04(tmp_path, now, sctx, n_selected=1)
    doc = selected_topics(run_dir)
    doc["topics"][0]["topic_id"] = "tp-0123456789ab"
    write_json(run_dir / "step-04" / "data" / "selected_topics.json", doc)
    write_json(run_dir / "step-04" / "data" / "topic_reservations.json", [
        {"topic_id": "tp-0123456789ab", "status": "selected", "reserved_by_run_id": run_dir.name,
         "reservation_expires_at": (now + timedelta(hours=5)).isoformat()}])
    result = prepare(run_dir, sctx, runs_dir=runs, now=now)
    assert result["posts"][0]["topic_id"] == "tp-0123456789ab"
    assert result["posts"][0]["topic_id_source"] == "persistent_backlog"
    finalize(run_dir, decisions(ready_decision()), sctx, now=now)
    s = out(run_dir, "posts", "post-001", "content_strategy.json")
    assert s["topic_id"] == "tp-0123456789ab" and s["persistence"]["reservation"]["status"] == "selected"


def test_expired_reservation_is_not_processed(tmp_path, now, sctx):
    runs, run_dir = build_step04(tmp_path, now, sctx, n_selected=1)
    doc = selected_topics(run_dir)
    doc["topics"][0]["topic_id"] = "tp-0123456789ab"
    write_json(run_dir / "step-04" / "data" / "selected_topics.json", doc)
    write_json(run_dir / "step-04" / "data" / "topic_reservations.json", [
        {"topic_id": "tp-0123456789ab", "status": "selected", "reserved_by_run_id": run_dir.name,
         "reservation_expires_at": (now - timedelta(hours=1)).isoformat()}])
    assert prepare(run_dir, sctx, runs_dir=runs, now=now)["status"] == "no_work"


# --------------------------------------------------------------------------- decisions
def test_refused_decisions_write_nothing(tmp_path, now, sctx):
    runs, run_dir = build_step04(tmp_path, now, sctx, n_selected=1)
    prepare(run_dir, sctx, runs_dir=runs, now=now)
    bad = ready_decision()
    bad["hook_strategy"]["claim_ids"] = ["event-001-c3"]           # unverified in Step 03
    with pytest.raises(DecisionError) as e:
        finalize(run_dir, decisions(bad), sctx, now=now)
    assert "claim_references" in e.value.checks
    assert not (run_dir / "step-05" / "data" / "posts").exists()
    assert not (run_dir / "step-05" / "data" / "strategy_report.json").exists()


def test_every_prepared_post_needs_a_decision(tmp_path, now, sctx):
    runs, run_dir = build_step04(tmp_path, now, sctx, n_selected=2)
    prepare(run_dir, sctx, runs_dir=runs, now=now)
    with pytest.raises(DecisionError) as e:
        finalize(run_dir, decisions(ready_decision(), ready_decision("post-002", "event-002")), sctx, now=now)
    assert any("not a prepared post" in m for m in e.value.checks["posts_covered"])
    with pytest.raises(DecisionError) as e:
        finalize(run_dir, decisions(), sctx, now=now)
    assert "posts_covered" in e.value.checks


def test_blocked_strategy(tmp_path, now, sctx):
    runs, run_dir = build_step04(tmp_path, now, sctx, n_selected=1)
    prepare(run_dir, sctx, runs_dir=runs, now=now)
    blocked = {"post_id": "post-001", "event_id": "event-001", "strategy_status": "blocked",
               "blocked_reason": "No responsible angle without the excluded allegation."}
    report = finalize(run_dir, decisions(blocked), sctx, now=now)
    assert report["outcome"] == "no_ready_strategy"
    s = out(run_dir, "posts", "post-001", "content_strategy.json")
    assert s["strategy_status"] == "blocked" and s["approved_claims"] == []
    assert validate_document(s, None, "strategy.schema.json") == []


def test_additional_claim_from_existing_evidence(tmp_path, now, sctx):
    runs, run_dir = build_step04(tmp_path, now, sctx, n_selected=1)
    prepare(run_dir, sctx, runs_dir=runs, now=now)
    d = ready_decision()
    d["claim_usage"]["additional_claims"] = [additional_claim()]
    d["content_structure"]["sections"][0]["points"].append(
        {"text": "Give the export deadline", "type": "verified_fact", "claim_ids": ["event-001-x1"]})
    finalize(run_dir, decisions(d), sctx, now=now)
    s = out(run_dir, "posts", "post-001", "content_strategy.json")
    assert s["additional_evidence"][0]["claim_id"] == "event-001-x1"
    policy = out(run_dir, "posts", "post-001", "claim_policy.json")
    assert {"claim_id": "event-001-x1", "attribution": "As reported by Example 1",
            "origin": "step05_additional"} in policy["required_attributions"]


def test_topic_expiring_after_prepare_cannot_be_ready(tmp_path, now, sctx):
    runs, run_dir = build_step04(tmp_path, now, sctx, n_selected=1)
    prepare(run_dir, sctx, runs_dir=runs, now=now)
    with pytest.raises(DecisionError) as e:
        finalize(run_dir, decisions(ready_decision()), sctx, now=now + timedelta(days=30))
    assert "freshness" in e.value.checks


# --------------------------------------------------------------------------- reruns and preservation
def test_safe_reruns(tmp_path, now, sctx):
    runs, run_dir = build_step04(tmp_path, now, sctx, n_selected=1)
    prepare(run_dir, sctx, runs_dir=runs, now=now)
    finalize(run_dir, decisions(ready_decision()), sctx, now=now)
    first = out(run_dir, "posts", "post-001", "content_strategy.json")
    with pytest.raises(FileExistsError):
        finalize(run_dir, decisions(ready_decision()), sctx, now=now)
    finalize(run_dir, decisions(ready_decision()), sctx, now=now, rerun=True)
    second = out(run_dir, "posts", "post-001", "content_strategy.json")
    assert (first["strategy_id"], first["topic_id"]) == (second["strategy_id"], second["topic_id"])
    history = run_dir / "step-05" / "data" / "history"
    assert any((d / "posts" / "post-001" / "content_strategy.json").exists() for d in history.glob("finalize-*"))
    with pytest.raises(FileExistsError):
        prepare(run_dir, sctx, runs_dir=runs, now=now)
    prepare(run_dir, sctx, runs_dir=runs, now=now, rerun=True)
    assert any((d / "strategy_report.json").exists() for d in history.glob("prepare-*"))
    assert not (run_dir / "step-05" / "data" / "posts").exists()


def test_previous_step_change_after_prepare_blocks(tmp_path, now, sctx):
    runs, run_dir = build_step04(tmp_path, now, sctx, n_selected=1)
    prepare(run_dir, sctx, runs_dir=runs, now=now)
    hashes = previous_step_hashes(run_dir)
    assert any(k.startswith("step-04/") for k in hashes)
    doc = selected_topics(run_dir)
    doc["selection_reasoning"] = "edited"
    write_json(run_dir / "step-04" / "data" / "selected_topics.json", doc)
    with pytest.raises(BlockedError, match="changed since prepare"):
        finalize(run_dir, decisions(ready_decision()), sctx, now=now)


# --------------------------------------------------------------------------- collect
PAGE = ("<html><head><title>Acme export guide</title></head><body><article><p>"
        + "Acme export guide. Projects can be downloaded as a ZIP archive from the dashboard until the beta closes. "
        * 5 + "</p></article></body></html>")


def test_collect_adds_traceable_evidence(tmp_path, now, sctx):
    runs, run_dir = build_step04(tmp_path, now, sctx, n_selected=1)
    prepare(run_dir, sctx, runs_dir=runs, now=now)
    router = Router({"https://acme.example/robots.txt": (404, ""),
                     "https://acme.example/docs/export": (200, PAGE, {"content-type": "text/html"})})
    requests = {"schema_version": "1.0", "run_id": run_dir.name,
                "requests": [{"post_id": "post-001", "url": "https://acme.example/docs/export",
                              "reason": "export mechanics"}]}
    result = collect(run_dir, requests, sctx, transport=httpx.MockTransport(router), resolver=fake_resolver)
    assert result["documents"][0]["fetch_status"] in ("success", "partial")
    eid = result["documents"][0]["evidence_id"]
    d = ready_decision()
    d["claim_usage"]["additional_claims"] = [additional_claim(evidence=[
        {"evidence_id": eid, "excerpt": "Projects can be downloaded as a ZIP archive from the dashboard"}],
        text="Projects can be downloaded as a ZIP archive")]
    d["content_structure"]["sections"][1]["points"].append(
        {"text": "Mention the ZIP export", "type": "verified_fact", "claim_ids": ["event-001-x1"]})
    finalize(run_dir, decisions(d), sctx, now=now)
    assert out(run_dir, "posts", "post-001", "content_strategy.json")["additional_evidence"][0]["evidence"][0][
        "evidence_id"] == eid
    assert out(run_dir, "strategy_report.json")["counts"]["additional_evidence_requests"] >= 1


def test_collect_is_capped_and_scoped(tmp_path, now, sctx):
    runs, run_dir = build_step04(tmp_path, now, sctx, n_selected=1)
    prepare(run_dir, sctx, runs_dir=runs, now=now)
    many = {"schema_version": "1.0", "run_id": run_dir.name,
            "requests": [{"post_id": "post-001", "url": f"https://a.example/{i}", "reason": "x"} for i in range(5)]}
    with pytest.raises(ValueError, match="exceed the cap"):
        collect(run_dir, many, sctx)
    other = {"schema_version": "1.0", "run_id": run_dir.name,
             "requests": [{"post_id": "post-009", "url": "https://a.example/1", "reason": "x"}]}
    with pytest.raises(ValueError, match="not a prepared post"):
        collect(run_dir, other, sctx)
