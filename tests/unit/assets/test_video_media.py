import json

import pytest

from scripts.generation.assets import end_card, video_media
from scripts.generation.assets.execute_step08 import (load_asset_config, render_video, video_media_errors,
                                                      video_plan_errors)
from scripts.generation.assets.voice import caption_chunks
from scripts.utils.run_paths import SKILL_ROOT

CFG = load_asset_config()


def content(narration="OpenAI shipped a new model today."):
    return {"publishing_format": "video", "video": {"asset_id": "asset-01", "scenes": [
        {"scene_id": "scene-01", "duration_seconds": 5, "narration": narration},
        {"scene_id": "scene-02", "duration_seconds": 6, "narration": ""}]}}


def test_captions_keep_written_words_and_fill_the_spoken_window():
    caps = caption_chunks("Teams on n8n can switch in minutes, with one node.", 1.0, 4.0)
    assert " ".join(c["text"] for c in caps) == "Teams on n8n can switch in minutes, with one node."
    assert caps[0]["start"] == 1.0 and abs(caps[-1]["end"] - 4.0) < 0.01
    assert all(len(c["text"].split()) <= 4 for c in caps)
    assert all(a["end"] == b["start"] for a, b in zip(caps, caps[1:]))


def test_end_card_shows_real_profile_data_and_mounts(tmp_path):
    b = SKILL_ROOT / "assets/branding/footer"
    end_card.write(tmp_path, width=1080, height=1350, name="A <B>", headline="Builder", brand_name="Co",
                   url="https://www.linkedin.com/in/someone/", portrait=b / "parth-patil-portrait.png", mark=None)
    html = (tmp_path / end_card.FILE).read_text()
    assert "A &lt;B&gt;" in html and "linkedin.com/in/someone" in html and "Following" in html
    assert "follower" not in html.lower().replace("following", "")
    assert (tmp_path / "assets/end-card/portrait.png").is_file()
    host = end_card.host_html(11, 4, 1080, 1350)
    assert 'data-start="11"' in host and 'data-start="13.05"' in host and "click.mp3" in host
    assert not end_card.mounted(tmp_path)
    (tmp_path / "index.html").write_text(f"<div>{host}</div>")
    assert end_card.mounted(tmp_path)


def test_video_media_spec_rules():
    contents = {"post-001": content()}
    good = {"videos": [{"post_id": "post-001", "asset_id": "asset-01", "size": "1080x1350",
                        "voiceover": {"use": True, "reason": "a launch walkthrough is clearer when spoken"},
                        "photos": [{"photo_id": "hq", "url": "https://example.com/a.jpg", "scene_id": "scene-01",
                                    "purpose": "the company's headquarters"}]}]}
    assert video_media_errors(good, contents, CFG) == []
    bad = json.loads(json.dumps(good))
    bad["videos"][0]["voiceover"] = {"use": "yes", "reason": "x"}
    bad["videos"][0]["photos"][0] |= {"scene_id": "scene-09", "url": "http://x"}
    errs = video_media_errors(bad, contents, CFG)
    assert any("voiceover" in e for e in errs) and any("scene-09" in e for e in errs)
    assert any("https" in e for e in errs)
    silent = {"post-001": content(narration="")}
    assert any("narration" in e for e in video_media_errors(good, silent, CFG))
    assert any("no entry" in e for e in video_media_errors({"videos": [{"post_id": "x"}]}, contents, CFG))


def test_photo_fetch_refuses_plain_http_and_private_hosts(tmp_path):
    with pytest.raises(video_media.MediaError, match="https"):
        video_media.fetch_photo("http://example.com/a.jpg", tmp_path / "a.jpg", CFG)
    with pytest.raises(video_media.MediaError, match="non-public"):
        video_media.fetch_photo("https://127.0.0.1/a.jpg", tmp_path / "a.jpg", CFG)


def test_render_needs_video_media_first_and_the_right_folder(tmp_path):
    a = {"asset_id": "asset-01", "render": {"kind": "video", "composition": "compositions/asset-01",
                                            "size": "1080x1350", "engine": "hyperframes"}}
    comp = tmp_path / "compositions/asset-01"
    comp.mkdir(parents=True)
    (comp / "index.html").write_text('<div id="scene-01"></div><div id="scene-02"></div>')
    res = {"errors": [], "warnings": [], "outputs": [], "previews": []}
    render_video(a, content(), {}, {}, tmp_path, CFG, res)
    assert any("video-media" in e for e in res["errors"])
    (comp / "media.json").write_text(json.dumps({"content_seconds": 11, "size": "1080x1350", "photos": [],
                                                 "voiceover": {"use": True, "reason": "r" * 20},
                                                 "end_card": {"seconds": 4, "host_html": "<div/>"}}))
    res = {"errors": [], "warnings": [], "outputs": [], "previews": []}
    render_video(a, content(), {}, {}, tmp_path, CFG, res)
    assert any("mount the end card" in e for e in res["errors"]) and any("voice.wav" in e for e in res["errors"])
    a["render"]["composition"] = "compositions/other"
    assert any("compositions/asset-01" in e for e in video_plan_errors(a, content(), None, CFG))


def test_fonts_used_ignores_generic_families_and_the_end_card(tmp_path):
    from scripts.generation.assets import video
    (tmp_path / "compositions").mkdir()
    (tmp_path / "index.html").write_text("<style>h1{font-family:'League Gothic', sans-serif} p{font-family: Inter}</style>")
    (tmp_path / "compositions/end-card.html").write_text("<style>#root{font-family: Poppins, sans-serif}</style>")
    assert video.fonts_used(tmp_path) == ["League Gothic", "Inter"]
