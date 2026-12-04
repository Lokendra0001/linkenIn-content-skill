import pytest

from scripts.generation.assets import video
from scripts.generation.assets.execute_step08 import load_asset_config, video_plan_errors


def test_composition_must_have_every_scene_and_no_extra(tmp_path):
    comp = tmp_path / "asset-01"
    assert "no index.html" in video.composition_problems(comp, ["scene-01"])[0]
    comp.mkdir()
    (comp / "index.html").write_text('<div id="scene-01"></div><div id="scene-03"></div>')
    errs = video.composition_problems(comp, ["scene-01", "scene-02"])
    assert any("scene-02" in e for e in errs) and any("scene-03" in e and "not a Step 07" in e for e in errs)


def test_stage_media_reports_missing_references(tmp_path):
    comp = tmp_path / "c"
    comp.mkdir()
    (comp / "index.html").write_text('<img src="assets/logos/aws.png"><audio id="a" src="assets/sfx/pop.mp3">')
    logo = tmp_path / "aws.png"
    logo.write_bytes(b"png")
    missing = video.stage_media(comp, images={}, logos={"aws": logo}, sfx_library=None, music=None)
    assert missing == ["sfx/pop.mp3"]


def test_music_moods_and_video_plan_rules():
    with pytest.raises(video.VideoError):
        video.music_expressions("sleepy", 100)
    cfg = load_asset_config()
    a = {"asset_id": "asset-01", "images": [],
         "render": {"kind": "video", "file_format": "mp4", "engine": "hyperframes",
                    "composition": "compositions/asset-01", "size": "1000x1000", "music": {"mood": "x", "bpm": 90}}}
    errs = video_plan_errors(a, {"video": {"scenes": []}}, None, cfg)
    assert any("size" in e for e in errs) and any("mood" in e for e in errs)


def test_ambient_score_for_editorial_chapters(tmp_path):
    import shutil
    assert "ambient" in load_asset_config()["video"]["music_moods"]
    left, right = video.ambient_expressions()
    assert left != right and "random" not in left               # no drums, no noise in the tonal part
    if shutil.which("ffmpeg"):
        out = video.music_bed(tmp_path / "a.wav", 12, mood="ambient", bpm=70)
        assert out.stat().st_size > 12 * 44100 * 4 * 0.9
