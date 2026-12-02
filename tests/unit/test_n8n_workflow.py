"""The n8n publisher copy in n8n/ must route every Type the skill exports for publishing."""
import json
from pathlib import Path

WF = json.loads((Path(__file__).resolve().parents[2] / "n8n" / "linkedin-publisher.workflow.json").read_text())
NODES = {n["name"]: n for n in WF["nodes"]}
OUT = {k: [[x["node"] for x in branch] for branch in v["main"]] for k, v in WF["connections"].items()}


def test_video_rows_take_the_video_upload_path():
    assert "t === 'video' && urls.length === 1) kind = 'video'" in NODES["Pick next post"]["parameters"]["jsCode"]
    keys = [r["outputKey"] for r in NODES["Route by post type"]["parameters"]["rules"]["values"]]
    assert keys == ["text", "image", "document", "video"]
    assert OUT["Route by post type"][3] == ["Download video"]
    assert OUT["Route by post type"][4] == ["Type not supported yet"]        # fallback stays last


def test_video_is_posted_only_after_linkedin_has_processed_it():
    chain = ["Download video", "Measure video", "Start video upload", "Video and upload URLs",
             "Split video into parts", "Upload video parts", "Finalize video upload", "Wait for LinkedIn",
             "Check video status", "Video ready?"]
    for a, b in zip(chain, chain[1:]):
        assert any(b in branch for branch in OUT[a]), f"{a} -> {b}"
    assert OUT["Video ready?"] == [["Post video"], ["Wait for LinkedIn"], ["Video not processed"]]
    assert OUT["Post video"] == [["Mark Uploaded = Yes"]]
    assert "$('Upload video parts').all()" in NODES["Finalize video upload"]["parameters"]["jsonBody"]
