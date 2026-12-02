"""The fixed creator footer: tone follows the image, the image is kept pixel for pixel, nothing is cropped."""

from PIL import Image

from scripts.generation.assets.brand_footer import add_footer
from scripts.generation.assets.execute_step08 import load_asset_config


def test_footer_tone_follows_the_bottom_edge_and_keeps_the_image(tmp_path):
    cfg = load_asset_config()["footer"]
    for color, tone in (((250, 248, 244), "light"), ((14, 18, 30), "dark")):
        src = tmp_path / f"{tone}.png"
        Image.new("RGB", (1080, 1350), color).save(src)
        out = tmp_path / f"{tone}-final.png"
        info = add_footer(src, out, cfg)
        assert info["tone"] == tone and info["strip"].endswith(f"footer-{tone}.png")
        with Image.open(out) as im:
            assert im.size == (1080, 1350 + info["height"]) and 60 <= info["height"] <= 120
            assert im.crop((0, 0, 1080, 1350)).getcolors() == [(1080 * 1350, color)]


def test_footer_strips_exist_and_match_the_t01_proportions():
    cfg = load_asset_config()["footer"]
    for tone in ("light", "dark"):
        from scripts.generation.assets.brand_footer import strip_path
        with Image.open(strip_path(cfg, tone)) as s:
            assert abs(s.width / s.height - 1398 / 117) < 0.05
