"""Motion-designed video: Claude writes a HyperFrames composition (HTML + GSAP, optionally three.js) for the post,
Step 08 stages its media (Codex-generated layers, approved authentic logos, a local music bed, bundled sound
effects) into the composition's assets/ folder, lints it and renders it to MP4 with the HyperFrames CLI.

The composition lives at posts/<post>/compositions/<asset_id>/ and follows the HyperFrames contract
(~/.claude/skills/hyperframes/SKILL.md): index.html is the root, its data-duration is the video length, and one
element per Step 07 scene carries id="scene-NN". It references media only as assets/images/<image_id>.png,
assets/logos/<brand_id>.png, assets/audio/music.wav and assets/sfx/<name>.mp3; Step 08 puts them there.

Every HyperFrames call runs with HYPERFRAMES_NO_TELEMETRY=1 and HYPERFRAMES_NO_UPDATE_CHECK=1: no usage telemetry,
no update pings. Nothing here is paid or account-bound.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from scripts.generation.assets.media_check import probe

QUIET_ENV = {"HYPERFRAMES_NO_TELEMETRY": "1", "HYPERFRAMES_NO_UPDATE_CHECK": "1", "HYPERFRAMES_SKIP_SKILLS": "1",
             "DO_NOT_TRACK": "1"}
ASSET_REF = re.compile(r"""assets/([A-Za-z0-9_./-]+\.[A-Za-z0-9]+)""")
SCENE_ID = re.compile(r"""id\s*=\s*["'](scene-[0-9]{2})["']""")


class VideoError(Exception):
    pass


# --------------------------------------------------------------------------- composition
KIT = Path(__file__).resolve().parent / "motion_kit"


def composition_files(comp: Path) -> list[Path]:
    return [comp / "index.html"] + sorted((comp / "compositions").glob("*.html"))


def composition_problems(comp: Path, scene_ids: list[str]) -> list[str]:
    """Structural checks Step 08 can make before rendering: the root exists and every Step 07 scene has its
    element (id="scene-NN"), and no scene element exists that Step 07 did not write."""
    if not (comp / "index.html").is_file():
        return [f"{comp.name}: the composition has no index.html"]
    found = set()
    for f in composition_files(comp):
        found |= set(SCENE_ID.findall(f.read_text(encoding="utf-8")))
    errs = [f"{comp.name}: no element with id=\"{s}\" for Step 07 scene {s}" for s in scene_ids if s not in found]
    errs += [f"{comp.name}: id=\"{s}\" is not a Step 07 scene" for s in sorted(found - set(scene_ids))]
    return errs


def referenced_assets(comp: Path) -> set[str]:
    refs = set()
    for f in composition_files(comp):
        refs |= set(ASSET_REF.findall(f.read_text(encoding="utf-8")))
    return refs


FONT_FAMILY = re.compile(r"font-family\s*:\s*([^;}\"]+)", re.I)
GENERIC = {"sans-serif", "serif", "monospace", "system-ui", "cursive", "inherit", "initial"}


def fonts_used(comp: Path) -> list[str]:
    """The font families the video's own composition names (generic families and the fixed end card left out)."""
    out = []
    for f in composition_files(comp):
        if f.name == "end-card.html":
            continue
        for decl in FONT_FAMILY.findall(f.read_text(encoding="utf-8")):
            for fam in decl.split(","):
                fam = fam.strip().strip("'\"")
                if fam and fam.lower() not in GENERIC and fam not in out:
                    out.append(fam)
    return out


def stage_media(comp: Path, *, images: dict[str, Path], logos: dict[str, Path], sfx_library: Path | None,
                music: Path | None) -> list[str]:
    """Copy the run's media into the composition's assets/ folder (replacing earlier copies) and return the
    referenced asset paths that still do not exist."""
    a = comp / "assets"
    for sub, files in (("images", images), ("logos", logos)):
        shutil.rmtree(a / sub, ignore_errors=True)
        (a / sub).mkdir(parents=True, exist_ok=True)
        for name, src in files.items():
            shutil.copyfile(src, a / sub / f"{name}{src.suffix}")
    refs = referenced_assets(comp)
    if any(r.startswith("kit/") for r in refs):      # the motion kit (steps/08 4a), always the current version
        shutil.rmtree(a / "kit", ignore_errors=True)
        shutil.copytree(KIT, a / "kit", ignore=shutil.ignore_patterns("reference", "README.md", "__pycache__"))
    sfx = sorted(r for r in refs if r.startswith("sfx/"))
    if sfx:
        (a / "sfx").mkdir(parents=True, exist_ok=True)
        for r in sfx:
            src = sfx_library / Path(r).name if sfx_library else None
            if src and src.is_file():
                shutil.copyfile(src, a / r)
    if music:
        (a / "audio").mkdir(parents=True, exist_ok=True)
        shutil.copyfile(music, a / "audio" / "music.wav")
    return sorted(r for r in refs if not (a / r).is_file())


# --------------------------------------------------------------------------- HyperFrames CLI
class HyperFrames:
    def __init__(self, cfg: dict):
        self.package = cfg["package"]
        self.quality = cfg.get("quality", "delivery")
        self.fps = int(cfg.get("fps", 30))
        self.timeout = int(cfg.get("timeout_seconds", 1800))

    def _run(self, args: list[str], cwd: Path, timeout: int) -> subprocess.CompletedProcess:
        npx = shutil.which("npx")
        if not npx:
            raise VideoError("npx (Node.js) is not installed; install Node.js 18+ to render video")
        try:
            return subprocess.run([npx, "-y", self.package, *args], cwd=cwd, capture_output=True, text=True,
                                  timeout=timeout, env={**os.environ, **QUIET_ENV})
        except subprocess.TimeoutExpired:
            raise VideoError(f"hyperframes {args[0]} gave no result after {timeout} s")

    def check(self, comp: Path) -> dict:
        """`hyperframes check --json`: {"errors": [...], "warnings": [...]} as readable lines."""
        p = self._run(["check", "--json", "."], comp, 600)
        try:
            doc = json.loads(p.stdout[p.stdout.index("{"):])
        except ValueError:
            if p.returncode:
                raise VideoError(f"hyperframes check failed: {(p.stderr or p.stdout).strip()[-600:]}")
            return {"errors": [], "warnings": []}

        def lines(items):
            out = []
            for i in items or []:
                if isinstance(i, str):
                    out.append(i)
                else:
                    where = i.get("file") or i.get("composition") or ""
                    out.append(" ".join(str(x) for x in (where, i.get("code") or i.get("rule") or "",
                                                         i.get("message") or "", i.get("fix") or "") if x).strip())
            return out
        errors = lines(doc.get("errors"))
        if not doc.get("ok", not errors) and not errors:
            errors = [json.dumps(doc)[:600]]
        return {"errors": errors, "warnings": lines(doc.get("warnings"))}

    def render(self, comp: Path, out: Path) -> None:
        out.parent.mkdir(parents=True, exist_ok=True)
        p = self._run(["render", ".", "--output", str(out), "--format", "mp4", "--fps", str(self.fps),
                       "--quality", self.quality, "--strict", "--no-best-effort", "--quiet"], comp, self.timeout)
        if p.returncode or not out.is_file():
            raise VideoError(f"hyperframes render failed: {(p.stderr or p.stdout).strip()[-800:]}")


# --------------------------------------------------------------------------- music bed (local, ffmpeg-synthesized)
MOODS = {  # chord roots in semitones from A3 (220 Hz) and the chord quality
    "bright": [(0, "maj"), (7, "maj"), (9, "min"), (5, "maj")],
    "confident": [(9, "min"), (5, "maj"), (0, "maj"), (7, "maj")],
    "calm": [(0, "maj7"), (5, "maj7"), (9, "min7"), (7, "sus")],
    "tense": [(9, "min"), (8, "maj"), (5, "maj"), (4, "maj")],
    "lofi": [(5, "min7"), (10, "dom7"), (3, "maj7"), (0, "min7")],  # ii-V-I-vi in C, warm keys
    "ambient": [(0, "maj7"), (9, "min7"), (5, "maj7"), (7, "sus")],  # editorial-chapters: slow warm pads
}
AMBIENT_CHORD_SECONDS = 8.0      # one pad chord every 8 s, whatever the bpm
AMBIENT_NOTE_SECONDS = 3.5       # one soft felt-piano note every 3.5 s
CHORDS = {"maj": (0, 4, 7), "min": (0, 3, 7), "maj7": (0, 4, 7, 11), "min7": (0, 3, 7, 10), "sus": (0, 5, 7), "dom7": (0, 4, 7, 10)}


def _hz(semi: int) -> float:
    return round(220.0 * 2 ** (semi / 12), 3)


def music_expressions(mood: str, bpm: int) -> tuple[str, str]:
    """aevalsrc expressions (left, right) for a four-chord bed: a warm additive pad pumped by a soft kick, and a
    plucked arpeggio alternating between the channels."""
    if mood not in MOODS:
        raise VideoError(f"unknown music mood {mood}; use one of {sorted(MOODS)}")
    beat, prog = 60.0 / bpm, MOODS[mood]
    bar, step = beat * 4, beat / 2
    chord = f"mod(floor(t/{bar:.5f}),{len(prog)})"
    pad = "+".join(
        f"eq({chord},{k})*(" + "+".join(
            f"sin(2*PI*{_hz(root + iv - 12)}*t)+0.35*sin(4*PI*{_hz(root + iv - 12)}*t)"
            f"+0.12*sin(6*PI*{_hz(root + iv - 12)}*t)" for iv in CHORDS[q]) + ")"
        for k, (root, q) in enumerate(prog))
    pb = f"mod(t,{beat:.5f})"
    pump = f"(1-0.6*exp(-{pb}/0.12))"
    kick = f"sin(2*PI*(48+95*exp(-{pb}/0.028))*{pb})*exp(-{pb}/0.10)"
    ps, idx = f"mod(t,{step:.5f})", f"floor(t/{step:.5f})"
    arp = "+".join(
        f"eq({chord},{k})*(" + "+".join(
            f"eq(mod({idx},{len(CHORDS[q])}),{j})*sin(2*PI*{_hz(root + iv + 12)}*{ps})"
            for j, iv in enumerate(CHORDS[q])) + ")"
        for k, (root, q) in enumerate(prog))
    pluck = f"exp(-{ps}/0.16)"
    base = f"0.045*({pad})*{pump}+0.42*{kick}"
    left = f"{base}+0.11*eq(mod({idx},2),0)*({arp})*{pluck}"
    right = f"{base}+0.11*eq(mod({idx},2),1)*({arp})*{pluck}"
    return left, right


def ambient_expressions() -> tuple[str, str]:
    """aevalsrc expressions (left, right) for the editorial-chapters score: slow pad chords with long attack and
    release, and a sparse soft piano note every few seconds, alternating channels. No drums."""
    prog, cs, ns = MOODS["ambient"], AMBIENT_CHORD_SECONDS, AMBIENT_NOTE_SECONDS
    chord = f"mod(floor(t/{cs}),{len(prog)})"
    pos = f"mod(t,{cs})"
    swell = f"(min(1,{pos}/2.5)*min(1,({cs}-{pos})/2.5))"           # long attack and release on every chord
    pad = "+".join(
        f"eq({chord},{k})*(" + "+".join(
            f"sin(2*PI*{_hz(root + iv - 12)}*t)+0.25*sin(4*PI*{_hz(root + iv - 12)}*t)" for iv in CHORDS[q]) + ")"
        for k, (root, q) in enumerate(prog))
    np_, idx = f"mod(t,{ns})", f"floor(t/{ns})"
    note = "+".join(
        f"eq({chord},{k})*(" + "+".join(
            f"eq(mod({idx},{len(CHORDS[q])}),{j})*(sin(2*PI*{_hz(root + iv + 12)}*{np_})"
            f"+0.3*sin(4*PI*{_hz(root + iv + 12)}*{np_}))" for j, iv in enumerate(CHORDS[q])) + ")"
        for k, (root, q) in enumerate(prog))
    felt = f"(1-exp(-{np_}/0.012))*exp(-{np_}/1.1)"                # soft hammer, slow decay
    base = f"0.05*({pad})*{swell}"
    left = f"{base}+0.09*eq(mod({idx},2),0)*({note})*{felt}"
    right = f"{base}+0.09*eq(mod({idx},2),1)*({note})*{felt}"
    return left, right


CRACKLE = "gt(random(1),0.9993)*(random(2)*2-1)*0.6"  # sparse vinyl ticks for the lofi bed


def music_bed(out: Path, duration: float, *, mood: str = "confident", bpm: int = 100, ffmpeg: str = "ffmpeg",
              sample_rate: int = 44100) -> Path:
    """A royalty-free instrumental bed synthesized locally by ffmpeg: pad, kick, off-beat hats and a plucked
    arpeggio over a four-chord loop, faded in and out and limited. Deterministic for the same arguments."""
    if not 60 <= int(bpm) <= 150:
        raise VideoError(f"music bpm {bpm} outside 60-150")
    left, right = ambient_expressions() if mood == "ambient" else music_expressions(mood, int(bpm))
    beat, d = 60.0 / int(bpm), round(float(duration), 3)
    if mood == "ambient":                 # pads + felt piano, reverb, faint air hiss; quiet (about -20 dB)
        graph = (f"aevalsrc='{left}|{right}':s={sample_rate}:d={d},lowpass=f=4200,"
                 f"aecho=0.8:0.7:120|260|430:0.35|0.25|0.15[m];"
                 f"anoisesrc=d={d}:c=pink:a=0.004:r={sample_rate},highpass=f=2500,lowpass=f=9000,"
                 f"aformat=channel_layouts=stereo[n];"
                 f"[m][n]amix=inputs=2:normalize=0,afade=t=in:d=2.5,afade=t=out:st={max(0.0, d - 2.5)}:d=2.5,"
                 f"volume=1.4,alimiter=limit=0.6,aformat=sample_fmts=s16:channel_layouts=stereo[out]")
        out.parent.mkdir(parents=True, exist_ok=True)
        _ff(ffmpeg, ["-filter_complex", graph, "-map", "[out]", str(out)], "synthesizing the ambient score")
        return out
    hats = f"(random(0)*2-1)*exp(-mod(t+{beat / 2:.5f},{beat:.5f})/0.022)"
    graph = (f"aevalsrc='{left}|{right}':s={sample_rate}:d={d}[m];"
             f"aevalsrc='{hats}|{hats}':s={sample_rate}:d={d},highpass=f=7000,volume=0.35[h];"
             + (f"aevalsrc='{CRACKLE}|{CRACKLE}':s={sample_rate}:d={d},highpass=f=1500,volume=0.5[c];"
                f"[m][h][c]amix=inputs=3:normalize=0,tremolo=f=5:d=0.12,lowpass=f=3500,"
                if mood == "lofi" else f"[m][h]amix=inputs=2:normalize=0,lowpass=f=9000,") +
             f"afade=t=in:d=1.5,afade=t=out:st={max(0.0, d - 2.0)}:d=2,alimiter=limit=0.7,"
             f"aformat=sample_fmts=s16:channel_layouts=stereo[out]")
    out.parent.mkdir(parents=True, exist_ok=True)
    _ff(ffmpeg, ["-filter_complex", graph, "-map", "[out]", str(out)], "synthesizing the music bed")
    return out


# --------------------------------------------------------------------------- previews
def _ff(ffmpeg: str, args: list[str], what: str) -> None:
    p = subprocess.run([ffmpeg, "-y", "-v", "error", *args], capture_output=True, text=True, timeout=300)
    if p.returncode:
        raise VideoError(f"ffmpeg failed {what}: {p.stderr.strip()[-400:]}")


def contact_sheet(video: Path, out: Path, every_seconds: float, columns: int = 4, *, ffmpeg: str = "ffmpeg",
                  ffprobe: str = "ffprobe") -> Path:
    info = probe(video, ffprobe)
    n = max(1, int(info["duration_seconds"] // every_seconds))
    rows = -(-n // columns)
    _ff(ffmpeg, ["-i", str(video), "-vf", f"fps=1/{every_seconds},scale=360:-2,tile={columns}x{rows}:padding=6:"
                 f"margin=6:color=white", "-frames:v", "1", "-update", "1", str(out)], "building a contact sheet")
    return out


def frame_at(video: Path, t: float, out: Path, *, ffmpeg: str = "ffmpeg") -> Path:
    _ff(ffmpeg, ["-ss", f"{t}", "-i", str(video), "-frames:v", "1", "-update", "1", str(out)], f"extracting {t}s")
    return out


def still_stretches(video: Path, until: float, *, ffmpeg: str = "ffmpeg", fps: int = 4, threshold: float = 0.35,
                    min_seconds: float = 2.5) -> tuple[list[tuple[float, float]], list[float]]:
    """Where the picture stands still: stretches of at least `min_seconds` before `until` in which consecutive
    frames (sampled at `fps`, small and grey) differ by less than `threshold` on average (0-255). The caption band
    (bottom 25%) and the progress bar (top 3%) are left out, so captions alone never count as motion.
    Returns the stretches and the per-step differences."""
    w, h = 108, 135
    cmd = [ffmpeg, "-loglevel", "error", "-t", f"{until:.2f}", "-i", str(video), "-vf",
           f"fps={fps},scale={w}:{h},format=gray", "-f", "rawvideo", "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True, timeout=300).stdout
    size, top, bottom = w * h, int(h * 0.03) * w, int(h * 0.75) * w
    frames = [raw[i:i + size][top:bottom] for i in range(0, len(raw) - size + 1, size)]
    diffs = [sum(abs(a - b) for a, b in zip(f1, f2)) / len(f1) for f1, f2 in zip(frames, frames[1:])]
    out, run = [], 0
    for i, d in enumerate(diffs + [threshold + 1]):
        if d < threshold:
            run += 1
            continue
        if run / fps >= min_seconds:
            out.append((round((i - run) / fps, 2), round(i / fps, 2)))
        run = 0
    return out, diffs


__all__ = ["HyperFrames", "still_stretches", "VideoError", "composition_problems", "stage_media", "music_bed", "contact_sheet",
           "frame_at", "MOODS"]
