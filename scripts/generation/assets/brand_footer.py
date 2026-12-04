"""The fixed creator footer added below every infographic (Step 08) and every corrected infographic (Step 09).

The footer is a prebuilt strip (`assets/branding/footer/footer-{light,dark}.png`, built from `footer.html`): a
full-width band with the creator's portrait and name on the left and the Tech Samrajya mark, wordmark and URL on the
right. It is never drawn by the image model, so its spelling and logos are always exact. The generated image is kept
untouched above it; the canvas grows by the footer's height, nothing is cropped or scaled.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image

from scripts.generation.assets.media_check import sha256
from scripts.utils.run_paths import SKILL_ROOT


def footer_tone(im: Image.Image, cfg: dict) -> str:
    """Light or dark band, matching the image's own bottom edge (mean luminance of its lowest rows)."""
    g = im.convert("L")
    band = g.crop((0, int(g.height * (1 - float(cfg["sample_fraction"]))), g.width, g.height))
    mean = sum(i * n for i, n in enumerate(band.histogram())) / max(1, band.width * band.height)
    return "dark" if mean < float(cfg["dark_below_luminance"]) else "light"


def edge_colour(im: Image.Image, rows: int = 6) -> tuple[int, int, int]:
    """The image's own colour along its bottom edge (mean of the lowest rows): the ground the footer sits on."""
    band = im.convert("RGB").crop((0, im.height - rows, im.width, im.height)).resize((1, 1), Image.BOX)
    return band.getpixel((0, 0))


def strip_path(cfg: dict, tone: str) -> Path:
    p = Path(cfg[tone])
    return p if p.is_absolute() else SKILL_ROOT / p


def add_footer(src: Path, out: Path, cfg: dict, fmt: str = "png") -> dict:
    """Write `src` with the footer appended below it to `out`; return what was applied, for the reports."""
    with Image.open(src) as im:
        body = im.convert("RGB")
    tone = footer_tone(body, cfg)
    strip_file = strip_path(cfg, tone)
    with Image.open(strip_file) as s:
        strip = s.convert("RGBA")
    h = round(strip.height * body.width / strip.width)
    strip = strip.resize((body.width, h), Image.LANCZOS)
    # the strip is transparent: it sits on the infographic's own bottom colour, so it never adds a white or black band;
    # the tone only picks dark or light text and logo for contrast
    canvas = Image.new("RGB", (body.width, body.height + h), edge_colour(body))
    canvas.paste(body, (0, 0))
    canvas.paste(strip, (0, body.height), strip)
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out, "PNG" if fmt == "png" else "JPEG", **({} if fmt == "png" else {"quality": 95}))
    return {"tone": tone, "strip": strip_file.relative_to(SKILL_ROOT).as_posix() if strip_file.is_relative_to(SKILL_ROOT)
            else str(strip_file), "strip_sha256": sha256(strip_file), "height": h,
            "body_size": [body.width, body.height]}
