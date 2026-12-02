"""Natural-sounding voiceover with Kokoro-82M (open source, runs on this machine; no account, no API key).

Why it sounds less synthetic than a plain `hyperframes tts` call:
1. the script is rewritten for the ear (`speech_text`): brand names, abbreviations, times, money and percentages are
   spelled the way a person says them, so the model never guesses ("n8n" -> "n-eight-n");
2. each paragraph is spoken with human pauses (longer after a sentence than after a comma) and a slightly slower,
   calmer pace on the last sentence of a paragraph, so the rhythm is not metronomic;
3. paragraphs are joined with a breath-length gap of quiet room tone, never digital silence;
4. a light broadcast chain (ffmpeg): rumble cut, less boxiness, a little presence, gentle compression, a very short
   room, and loudness normalised for LinkedIn (-16 LUFS).

Runs with the voice environment (`.venv-voice`, which has kokoro-onnx), not the project venv:
    .venv-voice/bin/python -m scripts.generation.assets.voice --text-file script.txt --out voice.wav
    .venv-voice/bin/python -m scripts.generation.assets.voice --scenes-json scenes.json --out voice.wav
The second form is what Step 08 uses for a video: each scene is spoken inside its own window and the result lists
caption chunks timed to the audio.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

MODEL_DIR = Path.home() / ".cache" / "hyperframes" / "tts"     # downloaded once by `hyperframes tts`
# The approved voice (chosen by the user on 2026-12-02 from a side-by-side test: "after-natural"). Change only
# with a new listening test.
DEFAULTS = {"voice": "am_michael", "lang": "en-us", "speed": 0.96, "sentence_pause": 0.34, "clause_pause": 0.14,
            "paragraph_pause": 0.55, "settle": 0.95, "sample_rate": 48000}

# Spoken forms. Longest keys first; matched as whole words, case-sensitive where case matters.
LEXICON = {
    "n8n": "n-eight-n", "GPT-5": "G P T five", "GPT": "G P T", "LLMs": "L L Ms", "LLM": "L L M",
    "APIs": "A P Is", "API": "A P I", "AI": "A I", "SaaS": "sass", "CI/CD": "C I C D", "CI": "C I",
    "AWS": "A W S", "GCP": "G C P", "SDK": "S D K", "CLI": "C L I", "UI": "U I", "UX": "U X", "PDF": "P D F",
    "GitHub": "git hub", "OpenAI": "open A I", "LinkedIn": "linked in", "macOS": "mac O S", "iOS": "i O S",
    "vs.": "versus", "e.g.": "for example", "i.e.": "that is", "etc.": "and so on",
}
UNITS = {"K": "thousand", "M": "million", "B": "billion", "T": "trillion"}


def speech_text(text: str, lexicon: dict | None = None) -> str:
    """The script as it should be spoken. Visual-only marks are removed; numbers keep digits (Kokoro reads digits
    well) but get their spoken units."""
    lex = {**LEXICON, **(lexicon or {})}
    t = re.sub(r"https?://\S+", "", text)
    t = re.sub(r"[*_#`>|]", "", t)
    t = re.sub(r"\b(\d{1,2})(?::(\d{2}))?\s*([ap])\.?m\.?(?=\W|$)",
               lambda m: f"{m[1]}{' ' + m[2] if m[2] and m[2] != '00' else ''} {m[3].upper()} M", t, flags=re.I)
    t = re.sub(r"\$(\d+(?:\.\d+)?)\s*([KMBT])\b", lambda m: f"{m[1]} {UNITS[m[2]]} dollars", t)
    t = re.sub(r"\$(\d+(?:\.\d+)?)", r"\1 dollars", t)
    t = re.sub(r"\b(\d+(?:\.\d+)?)\s*([KMBT])\b", lambda m: f"{m[1]} {UNITS[m[2]]}", t)
    t = re.sub(r"(\d)\s*%", r"\1 percent", t)
    t = re.sub(r"(\d)x\b", r"\1 times", t)
    for k in sorted(lex, key=len, reverse=True):
        t = re.sub(rf"(?<![\w-]){re.escape(k)}(?![\w-])", lex[k], t)
    t = t.replace("&", " and ").replace("→", ", then ").replace("->", ", then ")
    t = re.sub(r"\s*[—–]\s*", ", ", t)                       # a dash is a short pause when spoken
    t = re.sub(r"[ \t]+", " ", t)
    return "\n\n".join(p.strip() for p in re.split(r"\n\s*\n", t) if p.strip())


def _sentences(paragraph: str) -> list[str]:
    out = []
    for s in re.split(r"(?<=[.!?])\s+", paragraph.strip()):
        if out and s and s[0].islower():                     # "e.g. with", "vs. the": not a new sentence
            out[-1] += " " + s
        elif s:
            out.append(s)
    return out


CHAIN = ("highpass=f=75,equalizer=f=250:t=q:w=1.2:g=-2,equalizer=f=3200:t=q:w=1.4:g=2,"
         "equalizer=f=9000:t=h:w=0.7:g=1,"
         "acompressor=threshold=-20dB:ratio=2.5:attack=12:release=140:makeup=2,"
         "aecho=0.9:0.85:18|29:0.07|0.04,"
         "loudnorm=I=-16:TP=-1.5:LRA=9,aresample={sr}")
SCENE_LEAD, SCENE_TAIL = 0.25, 0.2      # seconds of quiet at the start and end of every scene's narration
CAPTION_WORDS = 4                       # at most this many words per caption chunk


class VoiceError(Exception):
    pass


def _engine(o: dict):
    from kokoro_onnx import Kokoro
    k = Kokoro(str(MODEL_DIR / "models" / "kokoro-v1.0.onnx"), str(MODEL_DIR / "voices" / "voices-v1.0.bin"))
    voice = o["voice"]
    if isinstance(voice, dict):                                # a blend, e.g. {"am_michael": 0.85, "am_adam": 0.15}
        voice = sum(k.get_voice_style(v) * w for v, w in voice.items())
    return k, voice


def _speak(k, voice, o: dict, sentence: str, last: bool):
    return k.create(sentence, voice=voice, speed=o["speed"] * (o["settle"] if last else 1), lang=o["lang"],
                    sentence_pause=o["sentence_pause"], clause_pause=o["clause_pause"])


def _master(audio, sr: int, out: Path, o: dict, ffmpeg: str) -> None:
    """Write the dry track and run the broadcast chain (it never moves audio in time)."""
    import soundfile as sf
    dry = out.with_suffix(".dry.wav")
    out.parent.mkdir(parents=True, exist_ok=True)
    sf.write(dry, audio, sr)
    p = subprocess.run([ffmpeg, "-y", "-v", "error", "-i", str(dry), "-af", CHAIN.format(sr=o["sample_rate"]),
                        str(out)], capture_output=True, text=True)
    dry.unlink()
    if p.returncode:
        raise VoiceError(f"ffmpeg voice processing failed: {p.stderr.strip()[-300:]}")


def synthesize(text: str, out: Path, *, opts: dict | None = None, ffmpeg: str = "ffmpeg", lexicon=None,
               raw: bool = False) -> dict:
    """Speak `text` to `out` (WAV) as one continuous read. Returns the duration and the spoken script."""
    import numpy as np
    import soundfile as sf

    o = {**DEFAULTS, **(opts or {})}
    k, voice = _engine(o)
    spoken = text if raw else speech_text(text, lexicon)
    rng = np.random.default_rng(7)                             # deterministic room tone
    sr, parts = None, []
    paras = spoken.split("\n\n")
    for pi, para in enumerate(paras):
        sents = _sentences(para)
        for si, s in enumerate(sents):
            last = si == len(sents) - 1
            audio, sr = _speak(k, voice, o, s, last and len(sents) > 1)
            parts.append(audio)
            gap = o["paragraph_pause"] if last else o["sentence_pause"]
            if not (last and pi == len(paras) - 1):
                parts.append((rng.standard_normal(int(sr * gap)) * 0.0006).astype(np.float32))
    _master(np.concatenate(parts), sr, out, o, ffmpeg)
    return {"out": str(out), "seconds": round(sf.info(str(out)).duration, 2), "spoken_text": spoken,
            "voice": o["voice"]}


def caption_chunks(sentence: str, start: float, end: float, lexicon=None) -> list[dict]:
    """Split a written sentence into short caption chunks (at most CAPTION_WORDS words, breaking after punctuation)
    and time them inside [start, end] by how long each chunk takes to say."""
    words, chunks, cur = sentence.split(), [], []
    for w in words:
        cur.append(w)
        if len(cur) >= CAPTION_WORDS or (len(cur) >= 2 and re.search(r"[,;:.!?]$", w)):
            chunks.append(" ".join(cur))
            cur = []
    if cur:
        chunks.append(" ".join(cur))
    weights = [max(1, len(speech_text(c, lexicon))) for c in chunks]
    total, t, out = sum(weights), start, []
    for c, w in zip(chunks, weights):
        d = (end - start) * w / total
        out.append({"start": round(t, 3), "end": round(t + d, 3), "text": c})
        t += d
    return out


def synthesize_scenes(scenes: list[dict], out: Path, *, opts: dict | None = None, ffmpeg: str = "ffmpeg",
                      lexicon=None) -> dict:
    """Speak each scene's narration inside its own time window and return word-group caption timings.

    `scenes` items: {scene_id, start, duration, text}. The voice track is as long as the last scene's end, each
    scene's narration starts SCENE_LEAD s into the scene, and a scene whose narration does not fit is an error
    (shorten the narration or lengthen the scene in Step 07). Captions keep the written words; their timing comes
    from the spoken audio."""
    import numpy as np

    o = {**DEFAULTS, **(opts or {})}
    k, voice = _engine(o)
    sr = 24000
    length = max(float(s["start"]) + float(s["duration"]) for s in scenes)
    track = (np.random.default_rng(7).standard_normal(int(length * sr) + sr) * 0.0006).astype(np.float32)
    segments, captions, overflow = [], [], []
    for sc in scenes:
        t, end = float(sc["start"]) + SCENE_LEAD, float(sc["start"]) + float(sc["duration"]) - SCENE_TAIL
        sents = _sentences(" ".join((sc.get("text") or "").split()))
        for si, s in enumerate(sents):
            last = si == len(sents) - 1
            audio, sr = _speak(k, voice, o, speech_text(s, lexicon), last and len(sents) > 1)
            a, b = t, t + len(audio) / sr
            i = int(a * sr)
            if i + len(audio) > len(track):
                track = np.concatenate([track, np.zeros(i + len(audio) - len(track), np.float32)])
            track[i:i + len(audio)] += audio
            segments.append({"scene_id": sc["scene_id"], "start": round(a, 3), "end": round(b, 3), "text": s})
            captions += [{**c, "scene_id": sc["scene_id"]} for c in caption_chunks(s, a, b, lexicon)]
            t = b + (0 if last else o["sentence_pause"])
        if sents and t > end:
            overflow.append(f"{sc['scene_id']} needs {round(t - float(sc['start']) + SCENE_TAIL, 1)} s for its "
                            f"narration but lasts {sc['duration']} s")
    if overflow:
        raise VoiceError("narration does not fit: " + "; ".join(overflow) + ". Shorten the narration or lengthen "
                         "the scene in Step 07")
    _master(track[:int(length * sr)], sr, out, o, ffmpeg)
    return {"out": str(out), "seconds": round(length, 3), "voice": o["voice"], "segments": segments,
            "captions": captions}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--text-file", help="one continuous read")
    src.add_argument("--scenes-json", help="scene-timed narration: [{scene_id, start, duration, text}]")
    ap.add_argument("--out", required=True)
    ap.add_argument("--opts", help="JSON overrides, e.g. '{\"speed\": 0.94}'")
    ap.add_argument("--raw", action="store_true", help="speak the text as written (no spoken-form rewriting)")
    a = ap.parse_args(argv)
    opts = json.loads(a.opts) if a.opts else None
    try:
        if a.scenes_json:
            r = synthesize_scenes(json.loads(Path(a.scenes_json).read_text(encoding="utf-8")), Path(a.out), opts=opts)
        else:
            r = synthesize(Path(a.text_file).read_text(encoding="utf-8"), Path(a.out), opts=opts, raw=a.raw)
    except VoiceError as e:
        print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False))
        return 1
    print(json.dumps({"ok": True, **r}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
