import shutil

import yaml

from scripts.profiling.execute_step01 import main
from scripts.utils.run_paths import read_json
from tests.conftest import SKILL_ROOT


def _run(tmp_path, cfg):
    runs = tmp_path / "runs"
    code = main(["--new-run", "--config-dir", str(cfg), "--runs-dir", str(runs)])
    run_dir = next(runs.iterdir())
    return code, read_json(run_dir / "step-01" / "data" / "creator_context.json"), run_dir


def test_step01_writes_the_checked_creator_context(tmp_path):
    cfg = tmp_path / "config"
    shutil.copytree(SKILL_ROOT / "config", cfg)
    code, out, run_dir = _run(tmp_path, cfg)
    assert code == 0 and out["outcome"] == "success" and all(c["passed"] for c in out["checks"])
    assert out["creator"]["verified_expertise"] and out["config_fingerprint"].startswith("sha256:")
    assert out["authenticity"]["present_interests_as_expertise"] is False
    assert "Verified expertise" in (run_dir / "step-01" / "summary.md").read_text()


def test_step01_blocks_with_the_field_to_fix(tmp_path):
    cfg = tmp_path / "config"
    shutil.copytree(SKILL_ROOT / "config", cfg)
    prof = yaml.safe_load((cfg / "creator-profile.yaml").read_text())
    prof["verified_expertise"] = []
    prof["authenticity"]["present_interests_as_expertise"] = True
    (cfg / "creator-profile.yaml").write_text(yaml.safe_dump(prof))
    code, out, _ = _run(tmp_path, cfg)
    assert code == 2 and out["outcome"] == "blocked"
    assert any("verified_expertise" in e for e in out["errors"])
    assert any("present_interests_as_expertise" in e for e in out["errors"])
