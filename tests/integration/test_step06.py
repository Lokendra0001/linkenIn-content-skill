"""Step 06 end to end over deterministic fixtures: finalized Step 05 -> prepare -> Claude's format
decisions -> finalize. Capabilities are detected from a fake environment; no network."""

import copy
import json
from datetime import timedelta

import pytest
from format_scenario import LOCAL, build_step05, decision, decisions, env_with, fcfg_for_tests
from strategy_scenario import ready_decision

from scripts.generation.format.execute_step06 import (BlockedError, POST_FILES, finalize, main, prepare,
                                                       previous_step_hashes)
from scripts.generation.format.result_validator import DecisionError
from scripts.research.config_loader import build_selection_context
from scripts.research.schema import validate_document
from scripts.utils.run_paths import read_json, write_json


@pytest.fixture
def sctx():
    return build_selection_context()


@pytest.fixture
def fcfg():
    return fcfg_for_tests()


def out(run_dir, *parts):
    return read_json(run_dir.joinpath("step-06", "data", *parts))


def snapshot(run_dir):
    return {p: p.read_bytes() for d in ("step-02", "step-03", "step-04", "step-05") for p in (run_dir / d).rglob("*")
            if p.is_file()}


def strategy_id(run_dir, post="post-001"):
    return read_json(run_dir / "step-05" / "data" / "posts" / post / "content_strategy.json")["strategy_id"]


def prepared(tmp_path, now, sctx, fcfg, *caps, **kw):
    runs, run_dir = build_step05(tmp_path, now, sctx, **kw)
    result = prepare(run_dir, sctx, fcfg, runs_dir=runs, now=now, env=env_with(*(caps or LOCAL)), root=tmp_path)
    return runs, run_dir, result


# --------------------------------------------------------------------------- happy path
def test_end_to_end_single_post(tmp_path, now, sctx, fcfg):
    runs, run_dir = build_step05(tmp_path, now, sctx, n_selected=2)
    before = snapshot(run_dir)
    result = prepare(run_dir, sctx, fcfg, runs_dir=runs, now=now, env=env_with(*LOCAL), root=tmp_path)
    assert result["status"] == "prepared"
    # Step 05 planned one post (default_posts_per_day 1); the second selected topic was deferred there
    assert [p["post_id"] for p in result["posts"]] == ["post-001"]
    assert [n["post_id"] for n in result["not_processed"]] == ["post-002"]
    assert result["capabilities"]["hf_inference_image"] == "not_configured"
    assert result["capabilities"]["hosted_video_generation"] == "blocked_by_policy"
    context = out(run_dir, "format_context.json")
    view = context["posts"][0]
    assert view["strategy"]["primary_message"] and view["density_facts"]["approved_claims"] == 2
    assert context["history"]["check_status"] == "partial"

    sid = strategy_id(run_dir)
    report = finalize(run_dir, decisions(decision(fcfg, "infographic", strategy_id=sid)), sctx, fcfg, now=now)
    assert report["outcome"] == "success_with_warnings"          # run-local identity, partial history
    assert report["counts"] == {"prepared_posts": 1, "selected": 1, "blocked": 0, "not_processed": 1}
    assert report["external_api_charges"]["estimated_usd"] == 0.0
    post_dir = run_dir / "step-06" / "data" / "posts" / "post-001"
    assert sorted(p.name for p in post_dir.iterdir()) == sorted(POST_FILES)
    rec = out(run_dir, "posts", "post-001", "format_decision.json")
    assert validate_document(rec, None, "format.schema.json") == []
    strategy = read_json(run_dir / "step-05" / "data" / "posts" / "post-001" / "content_strategy.json")
    assert (rec["post_id"], rec["event_id"], rec["topic_id"], rec["strategy_id"]) == (
        "post-001", strategy["event_id"], strategy["topic_id"], sid)
    assert (rec["selected_format"], rec["selected_publishing_format"], rec["creative_asset_subtype"]) == (
        "infographic", "image", "decision_framework")
    assert rec["linkedin_content_type"] == "media"
    # totals are computed by the script, ranked, and every alternative has a reason
    assert rec["evaluated_formats"][0] == {**rec["evaluated_formats"][0], "format_id": "infographic", "total": 85,
                                           "rank": 1, "selected": True}
    assert {r["format_id"] for r in rec["rejected_alternatives"]} == {
        "text_post", "document_carousel", "video", "article_link"}
    assert rec["suggested_duration_range"] is None and rec["suggested_document_page_count"] is None
    assert rec["required_attributions"] == strategy["required_attributions"]
    assert rec["factual_limitations"] == strategy["factual_limitations"] == ["Pricing is not known."]
    assert rec["provider_availability_status"]["headless_browser_render"] == "available"
    assert rec["fallback_format"]["format_id"] == "text_post"
    assert rec["persistence"]["topic_id_source"] == "derived_run_local"
    assert out(run_dir, "posts", "post-001", "asset_requirements.json")["suggested_asset_count"] == 1
    assert out(run_dir, "validation_report.json")["passed"]
    assert read_json(run_dir / "run_status.json")["steps"]["06"]["status"] == "success_with_warnings"
    assert snapshot(run_dir) == before                                # Steps 02-05 untouched


@pytest.mark.parametrize("fmt", ["text_post", "infographic", "document_carousel",
                                 "video", "article_link"])
def test_each_format_can_win(tmp_path, now, sctx, fcfg, fmt):
    """No format is preferred by the scripts: whichever the strategy makes strongest is accepted."""
    _, run_dir, _ = prepared(tmp_path, now, sctx, fcfg)
    report = finalize(run_dir, decisions(decision(fcfg, fmt, strategy_id=strategy_id(run_dir))), sctx, fcfg, now=now)
    assert report["outcome"] == "success_with_warnings"
    rec = out(run_dir, "posts", "post-001", "format_decision.json")
    assert rec["selected_format"] == fmt
    assert (rec["suggested_duration_range"] is not None) == (fmt == "video")
    assert (rec["suggested_document_page_count"] is not None) == (fmt == "document_carousel")
    assert rec["suggested_asset_count"] == {"text_post": 0, "article_link": 0}.get(fmt, 1)


def test_cli_prepare_and_finalize(tmp_path, now, sctx, fcfg, capsys, monkeypatch):
    runs, run_dir = build_step05(tmp_path, now, sctx, n_selected=1)
    assert main(["prepare", "--run-id", run_dir.name, "--runs-dir", str(runs)]) == 0
    f = tmp_path / "decisions.json"
    f.write_text(json.dumps(decisions(decision(fcfg, "text_post", strategy_id=strategy_id(run_dir)))))
    capsys.readouterr()
    assert main(["finalize", "--run-id", run_dir.name, "--runs-dir", str(runs), "--decisions", str(f)]) == 0
    assert json.loads(capsys.readouterr().out)["outcome"] == "success_with_warnings"


# --------------------------------------------------------------------------- dependencies
def test_missing_step05_blocks(tmp_path, now, sctx, fcfg):
    from strategy_scenario import build_step04
    runs, run_dir = build_step04(tmp_path, now, sctx)
    with pytest.raises(BlockedError, match="Step 05 output missing"):
        prepare(run_dir, sctx, fcfg, runs_dir=runs, now=now, env={})
    assert main(["prepare", "--run-id", run_dir.name, "--runs-dir", str(runs)]) == 2


def test_failed_or_invalid_step05_blocks(tmp_path, now, sctx, fcfg):
    runs, run_dir = build_step05(tmp_path, now, sctx)
    v = run_dir / "step-05" / "data" / "validation_report.json"
    good = read_json(v)
    write_json(v, {**good, "passed": False})
    with pytest.raises(BlockedError, match="did not complete successfully"):
        prepare(run_dir, sctx, fcfg, runs_dir=runs, now=now, env={})
    write_json(v, good)
    s = run_dir / "step-05" / "data" / "posts" / "post-001" / "content_strategy.json"
    write_json(s, {**read_json(s), "strategy_id": "not-an-id"})
    with pytest.raises(BlockedError, match="invalid"):
        prepare(run_dir, sctx, fcfg, runs_dir=runs, now=now, env={})


def test_no_selected_topic_is_no_work(tmp_path, now, sctx, fcfg):
    runs, run_dir, result = prepared(tmp_path, now, sctx, fcfg, selected=False)
    assert read_json(run_dir / "step-05" / "data" / "strategy_report.json")["outcome"] == "no_work"
    assert result["status"] == "no_work" and result["posts"] == []
    assert out(run_dir, "format_selection_report.json")["outcome"] == "no_work"
    with pytest.raises(BlockedError, match="nothing to finalize"):
        finalize(run_dir, decisions(decision(fcfg)), sctx, fcfg, now=now)


def test_blocked_strategy_is_not_formatted(tmp_path, now, sctx, fcfg):
    blocked = {"post_id": "post-001", "event_id": "event-001", "strategy_status": "blocked",
               "blocked_reason": "no responsible angle"}
    _, _, result = prepared(tmp_path, now, sctx, fcfg, strategy=blocked)
    assert result["status"] == "no_work"
    assert "strategy blocked in Step 05" in result["not_processed"][-1]["reason"]


def test_expired_topic_is_not_formatted(tmp_path, now, sctx, fcfg):
    runs, run_dir = build_step05(tmp_path, now, sctx)
    use_by = read_json(run_dir / "step-05" / "data" / "posts" / "post-001" / "content_strategy.json")[
        "freshness_constraints"]["use_by"]
    from scripts.selection.evaluation_validator import parse_instant
    later = parse_instant(use_by) + timedelta(hours=1)
    result = prepare(run_dir, sctx, fcfg, runs_dir=runs, now=later, env=env_with(*LOCAL))
    assert result["status"] == "no_work" and "expired" in result["not_processed"][-1]["reason"]


# --------------------------------------------------------------------------- refusals, capabilities
def test_refused_decisions_write_nothing(tmp_path, now, sctx, fcfg):
    _, run_dir, _ = prepared(tmp_path, now, sctx, fcfg)
    bad = decision(fcfg, "infographic", strategy_id=strategy_id(run_dir), approved_claim_references=["event-001-c9"])
    with pytest.raises(DecisionError) as e:
        finalize(run_dir, decisions(bad), sctx, fcfg, now=now)
    assert "claim_references" in e.value.checks
    assert not (run_dir / "step-06" / "data" / "posts").exists()
    assert not (run_dir / "step-06" / "data" / "format_selection_report.json").exists()


def test_unavailable_capability_rejects_visual_format(tmp_path, now, sctx, fcfg):
    """Without a renderer, code-generated formats cannot be selected; text still can."""
    _, run_dir, result = prepared(tmp_path, now, sctx, fcfg, "authentic_asset_retrieval")
    assert result["format_feasibility"]["infographic"] == "unavailable"
    sid = strategy_id(run_dir)
    with pytest.raises(DecisionError) as e:
        finalize(run_dir, decisions(decision(fcfg, "infographic", strategy_id=sid)), sctx, fcfg, now=now)
    assert "feasibility" in e.value.checks
    report = finalize(run_dir, decisions(decision(fcfg, "text_post", strategy_id=sid)), sctx, fcfg, now=now)
    assert report["posts"][0]["selected_format"] == "text_post"


def test_unverified_provider_needs_available_fallback(tmp_path, now, sctx, fcfg):
    # no enabled format routes through a hosted image provider today; give the infographic one to exercise the rule
    fcfg = copy.deepcopy(fcfg)
    fcfg["asset_subtypes"]["decision_framework"]["production_routes"].append(["hf_inference_image"])
    _, run_dir, result = prepared(tmp_path, now, sctx, fcfg, *LOCAL, "hf_inference_image")
    assert result["capabilities"]["hf_inference_image"] == "configured_unverified"
    sid = strategy_id(run_dir)
    d = decision(fcfg, "infographic", strategy_id=sid,
                 synthetic_imagery={"used": True, "disclosure_required": True, "note": "Label as illustration"},
                 fallback={"format_id": "infographic", "publishing_format": "image",
                           "asset_subtype": "checklist", "route": ["headless_browser_render"],
                           "conditions": ["the image provider fails or its quota is exhausted"],
                           "preserves_objective": "Same visual message, drawn in code"})
    d["generation_approach"]["route"] = ["hf_inference_image"]
    d["required_assets"][0]["generation"] = "ai_generated"
    report = finalize(run_dir, decisions(d), sctx, fcfg, now=now)
    rec = out(run_dir, "posts", "post-001", "format_decision.json")
    assert rec["production_feasibility"]["status"] == "unverified"
    assert [c["capability_id"] for c in rec["outstanding_capability_requirements"]] == ["hf_inference_image"]
    assert any("not confirmed available" in w for w in report["warnings"])
    assert any("AI-generated imagery" in w for w in report["warnings"])


def test_blocked_format_decision(tmp_path, now, sctx, fcfg):
    _, run_dir, _ = prepared(tmp_path, now, sctx, fcfg)
    d = {"post_id": "post-001", "strategy_id": strategy_id(run_dir), "format_selection_status": "blocked",
         "blocked_reason": "no feasible format can carry the strategy responsibly"}
    report = finalize(run_dir, decisions(d), sctx, fcfg, now=now)
    assert report["outcome"] == "no_format_selected"
    assert out(run_dir, "posts", "post-001", "format_decision.json")["format_selection_status"] == "blocked"


# --------------------------------------------------------------------------- reruns and preservation
def test_safe_reruns(tmp_path, now, sctx, fcfg):
    runs, run_dir, _ = prepared(tmp_path, now, sctx, fcfg)
    d = decisions(decision(fcfg, "infographic", strategy_id=strategy_id(run_dir)))
    first = finalize(run_dir, d, sctx, fcfg, now=now)
    rec1 = out(run_dir, "posts", "post-001", "format_decision.json")
    with pytest.raises(FileExistsError):
        finalize(run_dir, d, sctx, fcfg, now=now)
    with pytest.raises(FileExistsError):
        prepare(run_dir, sctx, fcfg, runs_dir=runs, now=now, env=env_with(*LOCAL))
    finalize(run_dir, d, sctx, fcfg, now=now, rerun=True)
    history = sorted((run_dir / "step-06" / "data" / "history").iterdir())
    assert [h.name.split("-")[0] for h in history] == ["finalize"]
    assert (history[0] / "posts" / "post-001" / "format_decision.json").exists()
    rec2 = out(run_dir, "posts", "post-001", "format_decision.json")
    assert rec2["format_decision_id"] == rec1["format_decision_id"]          # stable across reruns
    prepare(run_dir, sctx, fcfg, runs_dir=runs, now=now, env=env_with(*LOCAL), rerun=True)
    assert not (run_dir / "step-06" / "data" / "posts").exists()
    assert len(list((run_dir / "step-06" / "data" / "history").iterdir())) == 2
    assert first["outcome"] == "success_with_warnings"


def test_previous_step_change_blocks(tmp_path, now, sctx, fcfg):
    _, run_dir, _ = prepared(tmp_path, now, sctx, fcfg)
    assert any(k.startswith("step-05/") for k in previous_step_hashes(run_dir))
    s = run_dir / "step-05" / "data" / "posts" / "post-001" / "content_strategy.json"
    write_json(s, {**read_json(s), "primary_message": "edited"})
    with pytest.raises(BlockedError, match="changed since prepare"):
        finalize(run_dir, decisions(decision(fcfg, strategy_id=strategy_id(run_dir))), sctx, fcfg, now=now)


def test_strategy_rewrite_is_respected(tmp_path, now, sctx, fcfg):
    """A different Step 05 strategy with no claims for a timeline cannot get a timeline infographic."""
    _, run_dir, _ = prepared(tmp_path, now, sctx, fcfg, strategy=ready_decision())
    d = decision(fcfg, "infographic", strategy_id=strategy_id(run_dir),
                 proposals={"infographic": ("image", "timeline")})
    d["generation_approach"]["route"] = ["headless_browser_render"]
    d["format_requirements"]["timeline_events"] = [{"date_label": "Monday", "event": "Launch", "claim_ids": []}]
    with pytest.raises(DecisionError) as e:
        finalize(run_dir, decisions(d), sctx, fcfg, now=now)
    assert "timeline" in e.value.checks
