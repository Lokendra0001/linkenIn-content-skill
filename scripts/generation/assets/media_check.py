"""Deterministic inspection of media files: type, dimensions, integrity, PDF pages, video streams.

Standard library only, plus ffprobe for video and audio. Nothing here judges how an asset looks;
that is Claude's visual review of the rendered previews.
"""

from __future__ import annotations

import hashlib
import json
import re
import struct
import subprocess
from pathlib import Path

MIME = {"png": "image/png", "jpeg": "image/jpeg", "webp": "image/webp", "svg": "image/svg+xml",
        "pdf": "application/pdf", "mp4": "video/mp4", "html": "text/html", "aiff": "audio/aiff", "wav": "audio/wav"}


class MediaError(Exception):
    pass


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sniff(data: bytes) -> str | None:
    """File kind from magic bytes."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data.startswith(b"%PDF-"):
        return "pdf"
    if data[4:8] == b"ftyp":
        return "mp4"
    head = data[:512].lstrip().lower()
    if head.startswith(b"<svg") or (head.startswith(b"<?xml") and b"<svg" in data[:4096].lower()):
        return "svg"
    return None


def image_info(data: bytes) -> dict:
    """{'format', 'width', 'height'} for a complete PNG, JPEG or WebP image; MediaError otherwise."""
    kind = sniff(data)
    if kind == "png":
        if len(data) < 33 or data[12:16] != b"IHDR":
            raise MediaError("PNG without IHDR header")
        if b"IEND" not in data[-16:]:
            raise MediaError("PNG is truncated (no IEND chunk)")
        w, h = struct.unpack(">II", data[16:24])
        return {"format": "png", "width": w, "height": h}
    if kind == "jpeg":
        if not data.rstrip(b"\x00").endswith(b"\xff\xd9"):
            raise MediaError("JPEG is truncated (no end-of-image marker)")
        i = 2
        while i + 9 < len(data):
            if data[i] != 0xFF:
                i += 1
                continue
            marker = data[i + 1]
            if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                i += 2
                continue
            length = struct.unpack(">H", data[i + 2:i + 4])[0]
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                h, w = struct.unpack(">HH", data[i + 5:i + 9])
                return {"format": "jpeg", "width": w, "height": h}
            i += 2 + length
        raise MediaError("JPEG without a frame header")
    if kind == "webp":
        chunk = data[12:16]
        if chunk == b"VP8X":
            w = int.from_bytes(data[24:27], "little") + 1
            h = int.from_bytes(data[27:30], "little") + 1
        elif chunk == b"VP8 ":
            w, h = (struct.unpack("<HH", data[26:30])[0] & 0x3FFF), (struct.unpack("<HH", data[26:30])[1] & 0x3FFF)
        elif chunk == b"VP8L":
            b = data[21:25]
            w = 1 + (((b[1] & 0x3F) << 8) | b[0])
            h = 1 + (((b[3] & 0xF) << 10) | (b[2] << 2) | ((b[1] & 0xC0) >> 6))
        else:
            raise MediaError("unknown WebP chunk")
        return {"format": "webp", "width": w, "height": h}
    raise MediaError("not a PNG, JPEG or WebP image")


def svg_info(data: bytes) -> dict:
    text = data.decode("utf-8", errors="replace")
    if "<svg" not in text.lower() or "</svg>" not in text.lower():
        raise MediaError("SVG is incomplete")
    if re.search(r"<script|on\w+\s*=|javascript:", text, re.I):
        raise MediaError("SVG contains scripts or event handlers")
    return {"format": "svg", "width": None, "height": None}


_PAGE = re.compile(rb"/Type\s*/Page(?![a-zA-Z])")
_MEDIABOX = re.compile(rb"/MediaBox\s*\[\s*([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s*\]")


def pdf_info(data: bytes) -> dict:
    """Page count and page sizes (points) of a PDF whose page objects are not compressed (Chrome's)."""
    if sniff(data) != "pdf":
        raise MediaError("not a PDF")
    if b"%%EOF" not in data[-1024:]:
        raise MediaError("PDF is truncated (no %%EOF)")
    if b"/ObjStm" in data and not _PAGE.search(data):
        raise MediaError("PDF page objects are compressed; page count cannot be read without a PDF library")
    pages = len(_PAGE.findall(data))
    boxes = [tuple(round(float(x), 2) for x in m.groups()) for m in _MEDIABOX.finditer(data)]
    sizes = sorted({(round(b[2] - b[0], 1), round(b[3] - b[1], 1)) for b in boxes})
    if not pages:
        raise MediaError("PDF has no pages")
    return {"format": "pdf", "pages": pages, "page_sizes_pt": [list(s) for s in sizes]}


def probe(path: Path, ffprobe: str = "ffprobe") -> dict:
    """ffprobe summary of a video or audio file."""
    try:
        out = subprocess.run([ffprobe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams",
                              str(path)], capture_output=True, text=True, timeout=60, check=True).stdout
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, FileNotFoundError) as e:
        raise MediaError(f"ffprobe could not read {path.name}: {e}")
    doc = json.loads(out)
    video = [s for s in doc.get("streams", []) if s.get("codec_type") == "video"]
    audio = [s for s in doc.get("streams", []) if s.get("codec_type") == "audio"]
    v = video[0] if video else {}
    rate = v.get("avg_frame_rate") or v.get("r_frame_rate") or "0/1"
    num, _, den = rate.partition("/")
    fps = round(float(num) / float(den or 1), 3) if float(den or 1) else 0.0
    return {"format": "mp4" if "mp4" in doc.get("format", {}).get("format_name", "") else
            doc.get("format", {}).get("format_name"),
            "duration_seconds": round(float(doc.get("format", {}).get("duration", 0) or 0), 3),
            "width": v.get("width"), "height": v.get("height"), "fps": fps, "video_codec": v.get("codec_name"),
            "pixel_format": v.get("pix_fmt"), "frames": int(v["nb_frames"]) if v.get("nb_frames") else None,
            "audio_streams": [{"codec": a.get("codec_name"), "sample_rate": a.get("sample_rate"),
                               "channels": a.get("channels")} for a in audio]}


def inspect_file(path: Path, ffprobe: str = "ffprobe") -> dict:
    """Integrity, type and size of one file; raises MediaError when it is invalid."""
    if not path.is_file():
        raise MediaError(f"missing file: {path}")
    data = path.read_bytes()
    if not data:
        raise MediaError(f"empty file: {path.name}")
    kind = sniff(data)
    if kind in ("png", "jpeg", "webp"):
        info = image_info(data)
    elif kind == "svg":
        info = svg_info(data)
    elif kind == "pdf":
        info = pdf_info(data)
    elif kind == "mp4":
        info = probe(path, ffprobe)
        if not info["width"] or not info["duration_seconds"]:
            raise MediaError(f"{path.name} has no decodable video stream")
    else:
        raise MediaError(f"{path.name}: unrecognised file type")
    return {**info, "mime_type": MIME[info["format"]], "file_size_bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest()}
