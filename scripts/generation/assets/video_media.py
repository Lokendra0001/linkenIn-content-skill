"""Media a video needs before Claude writes its composition: the voiceover (when the story is better told with a
voice), free web pictures for the story, and the closing end card. `execute_step08.py video-media` runs these and
writes compositions/<asset_id>/media.json, which records every decision and timing; Claude reads it to place the
captions on the spoken words and the pictures in their scenes, and `generate` checks the render against it.
"""

from __future__ import annotations

import io
import ipaddress
import json
import os
import socket
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import urlparse

import httpx
from PIL import Image

from scripts.generation.assets import end_card
from scripts.utils.run_paths import SKILL_ROOT

MEDIA_FILE = "media.json"


class MediaError(Exception):
    pass


# --------------------------------------------------------------------------- voice
def voice_python(cfg: dict) -> Path:
    return SKILL_ROOT / cfg["video"]["voice"]["python"]


def voice_ready(cfg: dict) -> tuple[bool, str]:
    py, model = voice_python(cfg), Path(os.path.expanduser(cfg["video"]["voice"]["models"]))
    if not py.exists():
        return False, f"{py.relative_to(SKILL_ROOT)} not found"
    if not model.is_file():
        return False, f"{model} not found"
    return True, "Kokoro (am_michael, after-natural)"


def speak(scenes: list[dict], out: Path, cfg: dict) -> dict:
    """Scene-timed voiceover through scripts/generation/assets/voice.py in the voice environment."""
    ok, why = voice_ready(cfg)
    if not ok:
        raise MediaError(f"voiceover is not available ({why}); run python3 scripts/setup.py install")
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump(scenes, f)
    try:
        p = subprocess.run([str(voice_python(cfg)), "-m", "scripts.generation.assets.voice", "--scenes-json", f.name,
                            "--out", str(out)], cwd=SKILL_ROOT, capture_output=True, text=True, timeout=900)
    finally:
        os.unlink(f.name)
    try:
        r = json.loads(p.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        raise MediaError(f"voiceover failed: {(p.stderr or p.stdout).strip()[-400:]}")
    if not r.get("ok"):
        raise MediaError(r.get("error") or "voiceover failed")
    return r


# --------------------------------------------------------------------------- photos
def _public_host(url: str) -> None:
    u = urlparse(url)
    if u.scheme != "https" or not u.hostname:
        raise MediaError(f"{url}: only https picture URLs are fetched")
    for info in socket.getaddrinfo(u.hostname, 443):
        ip = ipaddress.ip_address(info[4][0])
        if not ip.is_global:
            raise MediaError(f"{url}: resolves to a non-public address")


def fetch_photo(url: str, out: Path, cfg: dict) -> dict:
    """Download one picture, check that it really is an image and save it as JPEG (longer side at most
    photos.max_side). Returns its size."""
    pc = cfg["video"]["photos"]
    _public_host(url)
    data = bytearray()
    try:
        with httpx.stream("GET", url, follow_redirects=True, timeout=float(pc["timeout_seconds"]),
                          headers={"User-Agent": "Mozilla/5.0 (linkedin-content-automation)"}) as r:
            r.raise_for_status()
            if not r.headers.get("content-type", "").startswith("image/"):
                raise MediaError(f"{url}: not an image ({r.headers.get('content-type')})")
            for chunk in r.iter_bytes():
                data += chunk
                if len(data) > int(pc["max_bytes"]):
                    raise MediaError(f"{url}: larger than {pc['max_bytes']} bytes")
    except httpx.HTTPError as e:
        raise MediaError(f"{url}: download failed ({e.__class__.__name__})")
    try:
        with Image.open(io.BytesIO(bytes(data))) as im:
            im = im.convert("RGB")
            im.thumbnail((int(pc["max_side"]),) * 2)
            out.parent.mkdir(parents=True, exist_ok=True)
            im.save(out, "JPEG", quality=92)
            return {"width": im.width, "height": im.height}
    except OSError:
        raise MediaError(f"{url}: the file is not a readable image")


# --------------------------------------------------------------------------- end card
def stage_end_card(comp: Path, size: str, cfg: dict, creator: dict) -> dict:
    ec = cfg["video"]["end_card"]
    w, h = (int(x) for x in size.split("x"))
    missing = [k for k in ("name", "headline", "linkedin_url") if not creator.get(k)]
    if missing:
        raise MediaError(f"config/creator-profile.yaml creator needs {', '.join(missing)} for the video end card")
    mark = SKILL_ROOT / ec["brand_mark"] if ec.get("brand_mark") else None
    end_card.write(comp, width=w, height=h, name=creator["name"], headline=creator["headline"],
                   brand_name=ec.get("brand_name") or "", url=creator["linkedin_url"],
                   portrait=SKILL_ROOT / ec["portrait"], mark=mark if mark and mark.is_file() else None)
    return {"seconds": float(ec["seconds"]), "file": end_card.FILE}
