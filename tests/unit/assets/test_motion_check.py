import shutil
import subprocess

import pytest

from scripts.generation.assets.video import KIT, still_stretches

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")


def _make(tmp_path, name, src):
    out = tmp_path / name
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", src, "-t", "6", "-pix_fmt", "yuv420p",
                    str(out)], check=True)
    return out


def test_a_still_picture_is_caught_and_a_moving_one_passes(tmp_path):
    still = _make(tmp_path, "still.mp4", "color=c=0x223344:s=1080x1350:r=30")
    moving = _make(tmp_path, "moving.mp4", "testsrc2=s=1080x1350:r=30")
    found, _ = still_stretches(still, 6)
    assert found and found[0][1] - found[0][0] >= 2.5
    assert still_stretches(moving, 6)[0] == []


def test_the_motion_kit_ships_with_the_skill():
    assert (KIT / "kit.js").is_file() and (KIT / "kit.css").is_file()
    js = (KIT / "kit.js").read_text()
    for helper in ("background", "enter", "exit", "camera", "title", "picture", "count", "draw", "captions"):
        assert f"{helper}(" in js
    assert "Math.random" not in js and "Date.now" not in js and "setTimeout" not in js   # deterministic
