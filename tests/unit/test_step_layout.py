"""The step-folder rule: step-NN/ holds only summary.md and data/; logical paths and hashes do not
depend on the layout; runs written before the rule are still read."""

from __future__ import annotations

import pytest
from strategy_scenario import build_step04, decisions, ready_decision

from scripts.generation.strategy.execute_step05 import finalize as finalize05, prepare as prepare05
from scripts.utils.run_paths import (resolve_step_path, step_data_dir, step_file_hashes, step_root,
                                     update_step_status, write_json)
from scripts.utils.step_summary import write_summary
from scripts.research.config_loader import build_selection_context


@pytest.fixture
def sctx():
    return build_selection_context()


def test_new_step_uses_data_folder(tmp_path):
    assert step_data_dir(tmp_path, "04") == tmp_path / "step-04" / "data"
    assert resolve_step_path(tmp_path, "step-04/posts/p.json") == tmp_path / "step-04" / "data" / "posts" / "p.json"


def test_legacy_layout_is_still_read_and_hashes_match(tmp_path):
    legacy, new = tmp_path / "legacy", tmp_path / "new"
    write_json(legacy / "step-03" / "verified_topics.json", {"topics": []})
    write_json(new / "step-03" / "data" / "verified_topics.json", {"topics": []})
    (new / "step-03" / "summary.md").write_text("# s\n")
    assert step_data_dir(legacy, "03") == legacy / "step-03"
    assert resolve_step_path(legacy, "step-03/verified_topics.json").exists()
    # summary.md is not a data file: the same data gives the same logical hashes in either layout
    assert step_file_hashes(legacy, ("03",)) == step_file_hashes(new, ("03",))
    assert list(step_file_hashes(new, ("03",))) == ["step-03/verified_topics.json"]


def test_status_update_writes_summary_at_root(tmp_path):
    run = tmp_path / "2026-11-30-120000-abc123"
    write_json(step_data_dir(run, "06") / "format_selection_report.json",
               {"outcome": "success", "posts": [], "warnings": ["w1"], "errors": []})
    update_step_status(run, "06", "success", stage="finalize")
    text = (step_root(run, "06") / "summary.md").read_text()
    assert "# Step 06" in text and "success" in text and "warning: w1" in text
    assert "`data/format_selection_report.json`" in text
    assert write_summary(run, "07") is None            # no folder, nothing written


def test_real_steps_leave_only_summary_and_data_at_root(tmp_path, now, sctx):
    runs, run_dir = build_step04(tmp_path, now, sctx, n_selected=2)
    assert prepare05(run_dir, sctx, runs_dir=runs, now=now)["status"] == "prepared"
    finalize05(run_dir, decisions(ready_decision()), sctx, now=now)
    for step in ("04", "05"):
        root = step_root(run_dir, step)
        assert sorted(p.name for p in root.iterdir()) == ["data", "summary.md"], step
    assert "**ready**" in (step_root(run_dir, "05") / "summary.md").read_text()
