"""Authentic brand logos for Step 08, from free keyless providers only (ported from transcript-to-visual Step 07).

Source ladder per brand, stopping at the first file that passes the checks:
  1. Hunter Logos   https://logos.hunter.io/{domain}             (PNG/WebP/AVIF by official domain)
  2. lndev Logos    https://logos.lndev.me/logos/{slug}.svg       (SVG by name or domain stem)
  3. theSVG         registry match by website domain, then exact name/slug/alias (SVG via jsDelivr)
No API key, no paid provider (Logo.dev is deliberately left out) and no generated stand-in: a brand with no
authentic logo is reported `not_found` and its logo is omitted (the brand name in plain type is fine).

A 200 response is not proof of a logo. Files are rejected and the ladder continues when they are invalid, unsafe
SVG, too small, a social-preview banner (>= 500 px wide with a 1.6-2.1 aspect), or byte-identical to the logo of
another brand (an acquired domain serving its parent's file). Claude must still look at the contact sheet and
approve each logo; a rejected provider is skipped on the next run.

Every logo is prepared as a trimmed PNG (`<brand_id>.png`), so it can be composited onto a generated image exactly
(`overlay_logos`) or passed to the image model as a reference. Pixels of the mark are never edited or recoloured.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import re
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

HUNTER = "https://logos.hunter.io/"
LNDEV = "https://logos.lndev.me/logos/"
THESVG_REGISTRY = "https://thesvg.org/api/registry.json"
THESVG_ICON = "https://cdn.jsdelivr.net/gh/glincker/thesvg@main/public/icons/{slug}/{variant}.svg"
PROVIDERS = ("hunter", "lndev", "thesvg")
USER_AGENT = "linkedin-content-automation-logo-retriever/1.0 (bounded logo downloads)"
DOMAIN = re.compile(r"^(?=.{4,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
BRAND_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,40}$")
POSITIONS = ("top_left", "top_right", "bottom_left", "bottom_right")
MIN_SIDE = 48                      # a smaller raster is a favicon, not a usable logo
RASTER_SIZE = 800                  # SVGs are rendered into this square before trimming
CHROME = ("google-chrome", "chromium", "chromium-browser", "microsoft-edge",
          "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
          "/Applications/Chromium.app/Contents/MacOS/Chromium",
          "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge")


# --------------------------------------------------------------------------- download
def safe_url(url: str) -> bool:
    p = urllib.parse.urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        return False
    try:
        ip = ipaddress.ip_address(p.hostname)
        return not (ip.is_private or ip.is_loopback or ip.is_link_local)
    except ValueError:
        return p.hostname.lower() != "localhost"


def fetch(url: str, *, timeout: int = 15, max_bytes: int = 5_000_000, transport=None) -> dict:
    """Bounded public download. Never raises; returns {ok, data} or {ok: False, outcome, ...}."""
    if not safe_url(url):
        return {"ok": False, "outcome": "unsafe_url"}
    try:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with (transport or urllib.request.urlopen)(req, timeout=timeout) as r:
            data = r.read(max_bytes + 1)
        if len(data) > max_bytes:
            return {"ok": False, "outcome": "too_large"}
        return {"ok": True, "data": data}
    except urllib.error.HTTPError as e:
        kind = {404: "http_404", 403: "http_403", 429: "rate_limited"}.get(e.code, "http_error")
        return {"ok": False, "outcome": kind, "http_status": e.code}
    except Exception as e:  # noqa: BLE001 - any network failure only moves the ladder on
        return {"ok": False, "outcome": "network_failure", "reason": e.__class__.__name__}


# --------------------------------------------------------------------------- providers
def clean_domain(value: str | None) -> str | None:
    if not value:
        return None
    text = str(value).strip().lower()
    host = urllib.parse.urlparse(text if "://" in text else "https://" + text).hostname or ""
    host = host[4:] if host.startswith("www.") else host
    return host if DOMAIN.match(host) else None


def _norm(value) -> str:
    return "".join(ch for ch in (value or "").lower() if ch.isalnum())


def slugs(name: str, domain: str | None) -> list[str]:
    words = re.findall(r"[a-z0-9]+", (name or "").lower())
    stem = domain.split(".")[0] if domain else None
    return list(dict.fromkeys(s for s in ("-".join(words), "".join(words), stem) if s))


class TheSvgRegistry:
    """theSVG publishes one JSON index of every icon; it is loaded once per run and cached in the run."""

    def __init__(self, cache: Path | None = None, transport=None):
        self.cache, self.transport, self.icons = cache, transport, None

    def load(self) -> list:
        if self.icons is None:
            try:
                if self.cache and self.cache.is_file():
                    data = json.loads(self.cache.read_text())
                else:
                    r = fetch(THESVG_REGISTRY, timeout=20, max_bytes=20_000_000, transport=self.transport)
                    if not r["ok"]:
                        raise ValueError(r["outcome"])
                    data = json.loads(r["data"])
                    if self.cache:
                        self.cache.parent.mkdir(parents=True, exist_ok=True)
                        self.cache.write_bytes(r["data"])
                self.icons = data.get("icons", []) if isinstance(data, dict) else data
            except Exception:  # noqa: BLE001 - a registry failure only skips this provider
                self.icons = []
        return self.icons

    def lookup(self, name: str, domain: str | None) -> dict | None:
        icons = self.load()
        if domain:
            hit = next((i for i in icons if clean_domain(i.get("url")) == domain), None)
            if hit:
                return hit
        key = _norm(name)
        return next((i for i in icons if key and any(_norm(v) == key for v in
                     (i.get("slug"), i.get("title"), *(i.get("aliases") or [])))), None)


def candidate_urls(provider: str, name: str, domain: str | None, registry: TheSvgRegistry) -> list[tuple[str, dict]]:
    if provider == "hunter":
        return [(HUNTER + domain, {})] if domain else []
    if provider == "lndev":
        return [(f"{LNDEV}{s}.svg", {}) for s in slugs(name, domain)]
    icon = registry.lookup(name, domain)
    if not icon or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", icon.get("slug") or ""):
        return []
    variants = icon.get("variants") or ["default"]
    variant = "default" if "default" in variants else variants[0]
    return [(THESVG_ICON.format(slug=icon["slug"], variant=variant), {"licence": icon.get("license")})]


# --------------------------------------------------------------------------- verify and prepare
def kind_of(data: bytes) -> str | None:
    probe = data.lstrip()[:512].lower()
    if probe.startswith(b"<svg") or (probe.startswith(b"<?xml") and b"<svg" in probe):
        return "svg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8"):
        return "jpg"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "webp"
    if data[4:8] == b"ftyp" and data[8:12] in (b"avif", b"avis"):
        return "avif"
    return None


def svg_problem(data: bytes) -> str | None:
    """Reject active or external SVG content; None when safe."""
    text = data.decode("utf-8", "ignore")
    if re.search(r"<!doctype|<!entity|<\?xml-stylesheet", text, re.I):
        return "unsafe SVG declaration"
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        return "invalid SVG XML"
    if not root.tag.lower().endswith("svg"):
        return "missing SVG root"
    for el in root.iter():
        tag = el.tag.lower()
        if tag.endswith("script") or tag.endswith("foreignobject"):
            return "unsafe SVG element"
        for k, v in el.attrib.items():
            low, name = str(v).strip().lower(), k.lower()
            if name.startswith("on") or low.startswith("javascript:"):
                return "unsafe SVG attribute"
            if name.endswith("href") and low and not low.startswith(("#", "data:image/")):
                return "external SVG reference"
    return None


def chrome_binary() -> str | None:
    for c in CHROME:
        found = shutil.which(c) or (c if Path(c).is_file() else None)
        if found:
            return found
    return None


def svg_to_png(svg: Path, out: Path) -> bool:
    """Render an SVG on a transparent background with the installed headless Chrome (no extra dependency)."""
    chrome = chrome_binary()
    if not chrome:
        return False
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "logo.html"
        shutil.copyfile(svg, Path(tmp) / "logo.svg")
        page.write_text(f'<html><body style="margin:0;background:transparent"><img src="logo.svg" '
                        f'style="width:{RASTER_SIZE}px;height:{RASTER_SIZE}px;object-fit:contain"></body></html>')
        shot = Path(tmp) / "shot.png"
        try:
            subprocess.run([chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
                            "--default-background-color=00000000", f"--window-size={RASTER_SIZE},{RASTER_SIZE}",
                            f"--screenshot={shot}", page.as_uri()], capture_output=True, timeout=60)
        except (OSError, subprocess.TimeoutExpired):
            return False
        if not shot.is_file():
            return False
        shutil.copyfile(shot, out)
    return True


def raster_to_png(src: Path, out: Path) -> bool:
    try:
        with Image.open(src) as im:
            im.convert("RGBA").save(out, "PNG")
        return True
    except Exception:  # noqa: BLE001 - e.g. AVIF without a Pillow plugin
        if shutil.which("sips"):
            subprocess.run(["sips", "-s", "format", "png", str(src), "--out", str(out)], capture_output=True)
            return out.is_file()
        return False


def trim(png: Path) -> tuple[int, int, bool]:
    """Crop fully transparent margins. Returns (width, height, transparent_background)."""
    with Image.open(png) as im:
        im = im.convert("RGBA")
        box = im.getchannel("A").getbbox()
        if box and box != (0, 0, *im.size):
            im = im.crop(box)
        corners = [im.getpixel(p)[3] for p in ((0, 0), (im.width - 1, 0), (0, im.height - 1),
                                               (im.width - 1, im.height - 1))]
        im.save(png, "PNG")
        return im.width, im.height, min(corners) < 250


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def try_file(data: bytes, brand_id: str, out_dir: Path, taken: dict[str, str]) -> dict:
    """Verify one downloaded file and prepare `<brand_id>.png`; {ok: False, outcome} when it is rejected."""
    kind = kind_of(data)
    if not kind:
        return {"ok": False, "outcome": "not_an_image"}
    if kind == "svg" and (p := svg_problem(data)):
        return {"ok": False, "outcome": "unsafe_svg", "reason": p}
    digest = hashlib.sha256(data).hexdigest()
    if digest in taken and taken[digest] != brand_id:
        return {"ok": False, "outcome": "duplicate_of_other_brand", "reason": taken[digest]}
    original = out_dir / "originals" / f"{brand_id}.{kind}"
    original.parent.mkdir(parents=True, exist_ok=True)
    original.write_bytes(data)
    png = out_dir / f"{brand_id}.png"
    if not (svg_to_png(original, png) if kind == "svg" else raster_to_png(original, png)):
        return {"ok": False, "outcome": "cannot_prepare",
                "reason": "no headless Chrome to render SVG" if kind == "svg" else f"cannot read {kind}"}
    w, h, transparent = trim(png)
    if kind != "svg":
        if min(w, h) < MIN_SIDE:
            return {"ok": False, "outcome": "too_small", "reason": f"{w}x{h}"}
        if w >= 500 and 1.6 <= w / h <= 2.1:
            return {"ok": False, "outcome": "banner", "reason": f"{w}x{h} social-preview banner"}
    return {"ok": True, "format": kind, "sha256_original": digest, "original": original.relative_to(out_dir).as_posix(),
            "file": png.name, "sha256": sha256(png), "width": w, "height": h, "transparent_background": transparent}


def retrieve_brand(brand: dict, out_dir: Path, registry: TheSvgRegistry, taken: dict[str, str],
                   transport=None) -> dict:
    """Walk the free ladder for one brand: {"brand_id", "name", "domain", "reject_providers"}."""
    bid, name = brand["brand_id"], brand["name"]
    domain = clean_domain(brand.get("domain"))
    rejected = set(brand.get("reject_providers") or [])
    rec = {"brand_id": bid, "name": name, "domain": domain, "status": "not_found", "attempts": [],
           "approved": False, "visually_inspected": False}
    for provider in PROVIDERS:
        if provider in rejected:
            rec["attempts"].append({"provider": provider, "outcome": "rejected_by_review"})
            continue
        for url, extra in candidate_urls(provider, name, domain, registry):
            got = fetch(url, transport=transport)
            if not got["ok"]:
                rec["attempts"].append({"provider": provider, "url": url, **got})
                continue
            res = try_file(got["data"], bid, out_dir, taken)
            rec["attempts"].append({"provider": provider, "url": url, "outcome": "selected" if res["ok"] else
                                    res["outcome"], **({"reason": res["reason"]} if res.get("reason") else {})})
            if res["ok"]:
                taken[res["sha256_original"]] = bid
                rec.update({k: v for k, v in res.items() if k != "ok"}, status="retrieved", provider=provider,
                           source_url=url, usage_licence=extra.get("licence"),
                           usage_note="Brand logos are trademarks: used only to identify the brand in news "
                                      "coverage, unaltered, never implying endorsement.")
                return rec
    return rec


def contact_sheet(records: list[dict], out_dir: Path, out: Path) -> Path | None:
    """Every retrieved logo on a checkerboard (shows transparency) and on white and black, labelled, for review."""
    found = [r for r in records if r["status"] == "retrieved"]
    if not found:
        return None
    cell, pad, label = 220, 16, 28
    sheet = Image.new("RGB", (pad + 3 * (cell + pad), pad + len(found) * (cell + label + pad)), (240, 240, 240))
    draw = ImageDraw.Draw(sheet)
    for row, r in enumerate(found):
        y = pad + row * (cell + label + pad)
        draw.text((pad, y), f"{r['brand_id']}  ({r['name']}, {r['provider']})", fill=(0, 0, 0))
        with Image.open(out_dir / r["file"]) as im:
            logo = im.convert("RGBA")
        logo.thumbnail((cell - 24, cell - 24))
        for col, bg in enumerate(("checker", (255, 255, 255), (0, 0, 0))):
            x = pad + col * (cell + pad)
            tile = Image.new("RGB", (cell, cell), (255, 255, 255) if bg == "checker" else bg)
            if bg == "checker":
                d = ImageDraw.Draw(tile)
                for i in range(0, cell, 16):
                    for j in range(0, cell, 16):
                        if (i + j) // 16 % 2:
                            d.rectangle([i, j, i + 15, j + 15], fill=(205, 205, 205))
            tile.paste(logo, ((cell - logo.width) // 2, (cell - logo.height) // 2), logo)
            sheet.paste(tile, (x, y + label))
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, "PNG")
    return out


# --------------------------------------------------------------------------- overlay
def overlay_logos(src: Path, out: Path, overlays: list[dict], logo_dir: Path, fmt: str = "png") -> dict:
    """Composite exact logos onto a generated image. Each overlay: {"brand_id", "position", "size", "chip"}.
    Overlays sharing a position sit in one row. `size` is the logo width as a fraction of the image width;
    `chip` puts the logo on a soft white rounded plate, which is forced when the logo has an opaque background."""
    with Image.open(src) as im:
        canvas = im.convert("RGBA")
    W, H = canvas.size
    margin = round(W * 0.04)
    applied = []
    for pos in POSITIONS:
        row = [o for o in overlays if o["position"] == pos]
        tiles = []
        for o in row:
            with Image.open(logo_dir / f"{o['brand_id']}.png") as lg:
                logo = lg.convert("RGBA")
            w = round(W * float(o.get("size") or 0.16))
            h = round(w * logo.height / logo.width)
            if h > H * 0.12:                       # tall marks are limited by height instead
                h = round(H * 0.12)
                w = round(h * logo.width / logo.height)
            logo = logo.resize((max(w, 1), max(h, 1)), Image.LANCZOS)
            transparent = min(logo.getpixel(p)[3] for p in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1))) < 250
            chip = bool(o.get("chip", True)) or not transparent
            if chip:
                p = round(max(w, h) * 0.14)
                plate = Image.new("RGBA", (w + 2 * p, h + 2 * p), (0, 0, 0, 0))
                ImageDraw.Draw(plate).rounded_rectangle([0, 0, plate.width - 1, plate.height - 1],
                                                        radius=round(min(plate.size) * 0.22),
                                                        fill=(255, 255, 255, 236))
                plate.paste(logo, (p, p), logo)
                logo = plate
            tiles.append((o, logo, chip))
        if not tiles:
            continue
        gap = round(W * 0.02)
        total = sum(t[1].width for t in tiles) + gap * (len(tiles) - 1)
        x = margin if pos.endswith("left") else W - margin - total
        for o, tile, chip in tiles:
            y = margin if pos.startswith("top") else H - margin - tile.height
            if chip:                               # a faint shadow so the plate sits on any background
                shadow = Image.new("RGBA", tile.size, (0, 0, 0, 0))
                ImageDraw.Draw(shadow).rounded_rectangle([0, 0, tile.width - 1, tile.height - 1],
                                                         radius=round(min(tile.size) * 0.22), fill=(0, 0, 0, 60))
                canvas.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(6)), (x, y + 3))
            canvas.alpha_composite(tile, (x, y))
            applied.append({"brand_id": o["brand_id"], "position": pos, "box": [x, y, tile.width, tile.height],
                            "chip": chip, "logo_sha256": sha256(logo_dir / f"{o['brand_id']}.png")})
            x += tile.width + gap
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(out, "PNG" if fmt == "png" else "JPEG", **({} if fmt == "png" else {"quality": 95}))
    return {"logos": applied, "image_size": [W, H]}
