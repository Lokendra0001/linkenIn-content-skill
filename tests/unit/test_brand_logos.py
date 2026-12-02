"""Brand logos: the free keyless ladder, its rejections, the exact overlay and the Step 08 plan rules. No network."""

import io
import urllib.error

from PIL import Image

from scripts.generation.assets import brand_logos as bl
from scripts.generation.assets.execute_step08 import load_asset_config, logo_errors


def png(w, h, color=(10, 20, 30, 255)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGBA", (w, h), color).save(buf, "PNG")
    return buf.getvalue()


class Resp:
    def __init__(self, data):
        self.data = data

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self, n):
        return self.data[:n]


def transport(files: dict):
    def open_(req, timeout=None):
        url = req.full_url
        if url not in files:
            raise urllib.error.HTTPError(url, 404, "nf", {}, None)
        return Resp(files[url])
    return open_


class NoRegistry(bl.TheSvgRegistry):
    def load(self):
        return []


def test_hunter_banner_and_duplicates_are_rejected_then_ladder_continues(tmp_path, monkeypatch):
    monkeypatch.setattr(bl, "svg_to_png", lambda svg, out: bool(Image.new("RGBA", (300, 300), (0, 0, 0, 255))
                                                                   .save(out, "PNG") or True))
    svg = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect width="10" height="10"/></svg>'
    t = transport({"https://logos.hunter.io/acme.com": png(1200, 630),           # social banner
                   "https://logos.lndev.me/logos/acme.svg": svg,
                   "https://logos.hunter.io/parent.com": png(200, 200)})
    taken = {}
    rec = bl.retrieve_brand({"brand_id": "acme", "name": "Acme", "domain": "https://www.acme.com/x"}, tmp_path,
                            NoRegistry(), taken, t)
    assert rec["status"] == "retrieved" and rec["provider"] == "lndev" and rec["domain"] == "acme.com"
    assert [a["outcome"] for a in rec["attempts"]][:1] == ["banner"]
    p = bl.retrieve_brand({"brand_id": "parent", "name": "Parent", "domain": "parent.com"}, tmp_path,
                          NoRegistry(), taken, t)
    assert p["status"] == "retrieved"
    # an acquired brand whose domain serves the parent's exact file is not given the parent's logo
    t2 = transport({"https://logos.hunter.io/child.com": png(200, 200)})
    c = bl.retrieve_brand({"brand_id": "child", "name": "Child", "domain": "child.com"}, tmp_path, NoRegistry(),
                          taken, t2)
    assert c["status"] == "not_found" and "duplicate_of_other_brand" in [a["outcome"] for a in c["attempts"]]


def test_unsafe_svg_and_rejected_providers(tmp_path):
    assert bl.svg_problem(b'<svg xmlns="http://www.w3.org/2000/svg"><script>x</script></svg>')
    assert bl.svg_problem(b'<svg xmlns="http://www.w3.org/2000/svg"><image href="https://x/y.png"/></svg>')
    t = transport({"https://logos.hunter.io/acme.com": png(200, 200)})
    rec = bl.retrieve_brand({"brand_id": "acme", "name": "Acme", "domain": "acme.com",
                             "reject_providers": ["hunter"]}, tmp_path, NoRegistry(), {}, t)
    assert rec["status"] == "not_found" and rec["attempts"][0]["outcome"] == "rejected_by_review"


def test_overlay_is_exact_and_placed(tmp_path):
    Image.new("RGB", (1000, 1250), (20, 20, 20)).save(tmp_path / "img.png")
    Image.new("RGBA", (200, 100), (255, 0, 0, 255)).save(tmp_path / "acme.png")
    out = bl.overlay_logos(tmp_path / "img.png", tmp_path / "out.png",
                           [{"brand_id": "acme", "position": "bottom_right", "size": 0.2, "chip": False}], tmp_path)
    x, y, w, h = out["logos"][0]["box"]
    assert out["logos"][0]["chip"] is True                   # opaque background: forced onto a plate
    assert x + w == 1000 - 40 and y + h == 1250 - 40         # 4 % margin in the chosen corner
    with Image.open(tmp_path / "out.png") as im:
        assert im.getpixel((x + w // 2, y + h // 2))[:3] == (255, 0, 0)


def test_plan_must_use_required_logos_and_only_approved_ones():
    cfg = load_asset_config()
    c = {"required_brand_assets": [{"brand": "GitHub", "asset_type": "logo"}]}
    brands = {"github": {"brand_id": "github", "name": "GitHub", "status": "retrieved", "approved": False}}
    pp = {"post_id": "post-001", "assets": [{"asset_id": "asset-01", "render": {"kind": "image"},
                                             "images": [{"image_id": "img", "logos": []}]}]}
    assert "no image uses it" in logo_errors(pp, c, brands, cfg)[0]
    pp["assets"][0]["images"][0]["logos"] = [{"brand_id": "github", "mode": "overlay", "position": "top_left"}]
    assert "not approved" in logo_errors(pp, c, brands, cfg)[0]
    brands["github"]["approved"] = True
    assert logo_errors(pp, c, brands, cfg) == []
    assert "run logos --brands" in logo_errors(pp, c, {}, cfg)[-1]
    brands["github"]["status"] = "not_found"                 # no authentic logo exists: omitted, not imitated
    pp["assets"][0]["images"][0]["logos"] = []
    assert logo_errors(pp, c, brands, cfg) == []
