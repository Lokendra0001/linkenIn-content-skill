"""Step 07 end to end on runs built by the real Steps 04-06 code. No network, no LLM."""

from __future__ import annotations

import json
import shutil
from datetime import timedelta

import pytest
from writing_scenario import build_step06, draft, drafts, format_decision_of

from scripts.generation.format.execute_step06 import BlockedError
from scripts.generation.writing import execute_step07
from scripts.generation.writing.content_validator import DraftError
from scripts.generation.writing.execute_step07 import finalize, load_writing_policy, prepare
from scripts.research.config_loader import build_selection_context
from scripts.utils.run_paths import read_json, step_data_dir, step_root, write_json


@pytest.fixture
def sctx():
    return build_selection_context()


@pytest.fixture
def policy():
    return load_writing_policy()


def out(run_dir, *parts):
    return read_json(step_data_dir(run_dir, "07").joinpath(*parts))


def snapshot(run_dir):
    return {p: p.read_bytes() for d in ("step-02", "step-03", "step-04", "step-05", "step-06")
            for p in (run_dir / d / "data").rglob("*") if p.is_file()}


def ready(tmp_path, now, sctx, policy, fmt="document_carousel", **kw):
    runs, run_dir = build_step06(tmp_path, now, sctx, fmt, **kw)
    result = prepare(run_dir, sctx, policy, runs_dir=runs, now=now)
    return runs, run_dir, result


# --------------------------------------------------------------------------- happy path
def test_end_to_end_single_post(tmp_path, now, sctx, policy):
    runs, run_dir = build_step06(tmp_path, now, sctx, "document_carousel", n_selected=2)
    before = snapshot(run_dir)
    result = prepare(run_dir, sctx, policy, runs_dir=runs, now=now)
    assert result["status"] == "prepared"
    assert [p["post_id"] for p in result["posts"]] == ["post-001"]          # one post per day by default
    assert [n["post_id"] for n in result["not_processed"]] == ["post-002"]
    context = out(run_dir, "writing_context.json")
    view = context["posts"][0]
    fd = format_decision_of(run_dir)
    assert view["format"]["selected_publishing_format"] == "document"
    assert view["format_decision_id"] == fd["format_decision_id"]
    assert view["creator"]["verified_expertise"]                           # creator profile is loaded
    assert context["writing_policy"]["voice"]["tone"]
    assert context["writing_policy"]["caption"]["max_chars"] == 3000
    assert view["strategy"]["approved_claims"] and view["claim_policy_rules"]
    assert view["outstanding_validation_requirements"]

    report = finalize(run_dir, drafts(draft(fd)), sctx, policy, now=now)
    assert report["outcome"] == "success_with_warnings"                     # partial history, run-local topic
    assert report["counts"] == {"prepared_posts": 1, "written": 1, "blocked": 0, "not_processed": 1}
    post = step_data_dir(run_dir, "07") / "posts" / "post-001"
    for name in ("content.json", "caption.md", "claim_mapping.json", "visual_content.json", "creative_brief.json",
                 "required_assets.json", "content_review.json", "validation_report.json", "carousel_content.json"):
        assert (post / name).exists(), name
    for name in ("video_script.json", "storyboard.json", "voiceover_script.txt", "subtitle_content.json"):
        assert not (post / name).exists(), name
    content = out(run_dir, "posts", "post-001", "content.json")
    strategy = read_json(step_data_dir(run_dir, "05") / "posts" / "post-001" / "content_strategy.json")
    assert (content["topic_id"], content["strategy_id"], content["event_id"]) == (
        strategy["topic_id"], strategy["strategy_id"], strategy["event_id"])
    assert content["publishing_ready"] is False and content["generation_status"] == "content_written"
    assert content["required_attributions"] == strategy["required_attributions"]
    assert content["factual_limitations"] == strategy["factual_limitations"]
    assert content["excluded_claims"] == strategy["excluded_claims"]
    assert (post / "caption.md").read_text().strip() == content["caption"].strip()
    assert out(run_dir, "validation_report.json")["passed"]
    assert snapshot(run_dir) == before                                      # earlier steps untouched
    assert sorted(p.name for p in step_root(run_dir, "07").iterdir()) == ["data", "summary.md"]
    summary = (step_root(run_dir, "07") / "summary.md").read_text()
    assert "Acme launched an orbital database" in summary and "Could you leave?" in summary


FORMAT_FILES = {"text_post": set(), "article_link": set(),
                "infographic": {"visual_content.json", "creative_brief.json", "required_assets.json"},
                "document_carousel": {"visual_content.json", "creative_brief.json", "required_assets.json",
                                      "carousel_content.json"},
                "video": {"visual_content.json", "creative_brief.json", "required_assets.json", "video_script.json",
                          "storyboard.json", "voiceover_script.txt", "subtitle_content.json"}}
BASE_FILES = {"content.json", "caption.md", "claim_mapping.json", "content_review.json", "validation_report.json"}


@pytest.mark.parametrize("fmt", sorted(FORMAT_FILES))
def test_each_format_is_written_with_only_its_artifacts(tmp_path, now, sctx, policy, fmt):
    _, run_dir, _ = ready(tmp_path, now, sctx, policy, fmt)
    fd = format_decision_of(run_dir)
    report = finalize(run_dir, drafts(draft(fd)), sctx, policy, now=now)
    assert report["counts"]["written"] == 1, report
    post = step_data_dir(run_dir, "07") / "posts" / "post-001"
    assert {p.name for p in post.iterdir()} == BASE_FILES | FORMAT_FILES[fmt]
    content = out(run_dir, "posts", "post-001", "content.json")
    assert content["publishing_format"] == fd["selected_publishing_format"]
    assert content["creative_asset_subtype"] == fd["creative_asset_subtype"]


def test_cli_prepare_and_finalize(tmp_path, now, sctx, capsys):
    runs, run_dir = build_step06(tmp_path, now, sctx, "infographic")
    assert execute_step07.main(["prepare", "--run-id", run_dir.name, "--runs-dir", str(runs)]) == 0
    capsys.readouterr()
    path = tmp_path / "drafts.json"
    path.write_text(json.dumps(drafts(draft(format_decision_of(run_dir)))))
    assert execute_step07.main(["finalize", "--run-id", run_dir.name, "--runs-dir", str(runs),
                                "--drafts", str(path)]) == 0
    assert json.loads(capsys.readouterr().out)["counts"]["written"] == 1


# --------------------------------------------------------------------------- dependencies
def test_missing_step06_blocks(tmp_path, now, sctx, policy):
    runs, run_dir = build_step06(tmp_path, now, sctx)
    shutil.rmtree(step_data_dir(run_dir, "06"))
    with pytest.raises(BlockedError, match="Step 06 output missing"):
        prepare(run_dir, sctx, policy, runs_dir=runs, now=now)


def test_missing_step05_strategy_blocks(tmp_path, now, sctx, policy):
    runs, run_dir = build_step06(tmp_path, now, sctx)
    (step_data_dir(run_dir, "05") / "posts" / "post-001" / "content_strategy.json").unlink()
    with pytest.raises(BlockedError, match="content strategy missing"):
        prepare(run_dir, sctx, policy, runs_dir=runs, now=now)


def test_failed_step06_blocks(tmp_path, now, sctx, policy):
    runs, run_dir = build_step06(tmp_path, now, sctx)
    v = step_data_dir(run_dir, "06") / "validation_report.json"
    write_json(v, {**read_json(v), "passed": False})
    with pytest.raises(BlockedError, match="did not complete successfully"):
        prepare(run_dir, sctx, policy, runs_dir=runs, now=now)


def test_no_selected_topic_is_no_work(tmp_path, now, sctx, policy):
    runs, run_dir, result = ready(tmp_path, now, sctx, policy, selected=False)
    assert result["status"] == "no_work"
    assert out(run_dir, "writing_report.json")["outcome"] == "no_work"
    with pytest.raises(BlockedError, match="nothing to finalize"):
        finalize(run_dir, drafts(), sctx, policy, now=now)


def test_expired_topic_is_not_written(tmp_path, now, sctx, policy):
    runs, run_dir = build_step06(tmp_path, now, sctx)
    result = prepare(run_dir, sctx, policy, runs_dir=runs, now=now + timedelta(days=30))
    assert result["status"] == "no_work"
    assert "expired" in result["not_processed"][-1]["reason"]


# --------------------------------------------------------------------------- refusals and reruns
def test_refused_drafts_write_nothing(tmp_path, now, sctx, policy):
    _, run_dir, _ = ready(tmp_path, now, sctx, policy)
    fd = format_decision_of(run_dir)
    with pytest.raises(DraftError) as e:
        finalize(run_dir, drafts(draft(fd, caption="Acme plans an IPO next year. " + draft(fd)["caption"])), sctx,
                 policy, now=now)
    assert "excluded_content" in e.value.checks
    assert not (step_data_dir(run_dir, "07") / "posts").exists()
    assert not (step_data_dir(run_dir, "07") / "writing_report.json").exists()


def test_blocked_draft_is_recorded_without_content(tmp_path, now, sctx, policy):
    _, run_dir, _ = ready(tmp_path, now, sctx, policy)
    fd = format_decision_of(run_dir)
    blocked = {"post_id": "post-001", "format_decision_id": fd["format_decision_id"], "publishing_format": "document",
               "content_status": "blocked", "blocked_reason": "The approved claims cannot carry the angle",
               "history_assessment": "History is partial."}
    report = finalize(run_dir, drafts(blocked), sctx, policy, now=now)
    assert report["outcome"] == "no_content_written"
    content = out(run_dir, "posts", "post-001", "content.json")
    assert content["content_status"] == "blocked" and "caption" not in content


def test_safe_reruns(tmp_path, now, sctx, policy):
    runs, run_dir, _ = ready(tmp_path, now, sctx, policy)
    fd = format_decision_of(run_dir)
    finalize(run_dir, drafts(draft(fd)), sctx, policy, now=now)
    with pytest.raises(FileExistsError):
        finalize(run_dir, drafts(draft(fd)), sctx, policy, now=now)
    finalize(run_dir, drafts(draft(fd, content_title="A second version")), sctx, policy, rerun=True, now=now)
    history = sorted((step_data_dir(run_dir, "07") / "history").iterdir())
    assert len(history) == 1 and (history[0] / "posts" / "post-001" / "content.json").exists()
    assert out(run_dir, "posts", "post-001", "content.json")["content_title"] == "A second version"
    with pytest.raises(FileExistsError):
        prepare(run_dir, sctx, policy, runs_dir=runs, now=now)
    prepare(run_dir, sctx, policy, runs_dir=runs, now=now, rerun=True)
    assert not (step_data_dir(run_dir, "07") / "posts").exists()
    assert len(list((step_data_dir(run_dir, "07") / "history").iterdir())) == 2


def test_previous_step_change_blocks(tmp_path, now, sctx, policy):
    _, run_dir, _ = ready(tmp_path, now, sctx, policy)
    fd_path = step_data_dir(run_dir, "06") / "posts" / "post-001" / "format_decision.json"
    write_json(fd_path, {**read_json(fd_path), "selection_reason": "edited after prepare"})
    with pytest.raises(BlockedError, match="changed since prepare"):
        finalize(run_dir, drafts(draft(format_decision_of(run_dir))), sctx, policy, now=now)


def test_history_lists_earlier_content(tmp_path, now, sctx, policy):
    runs, run_dir, _ = ready(tmp_path, now, sctx, policy)
    finalize(run_dir, drafts(draft(format_decision_of(run_dir))), sctx, policy, now=now)
    later = runs / "2026-12-01-120000-def456"
    shutil.copytree(run_dir, later)
    shutil.rmtree(step_root(later, "07"))
    for p in later.rglob("*.json"):                  # the copy is its own run
        p.write_text(p.read_text().replace(run_dir.name, later.name))
    prepare(later, sctx, policy, runs_dir=runs, now=now)
    history = out(later, "writing_context.json")["history"]
    assert history["check_status"] == "partial"
    assert history["recent_content"][0]["hook"] == "Acme launched an orbital database this week."
