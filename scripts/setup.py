"""One-command setup for the skill: install, check and credentials.

    python3 scripts/setup.py install   # everything that can be installed automatically (safe to rerun)
    python3 scripts/setup.py check     # every prerequisite, each with its fix (--json for machines, --offline skips
                                       # the Cloudinary and Google Sheets connection test)
    python3 scripts/setup.py env       # type the credentials into .env with hidden input (run it in a terminal)

`install` needs only the system Python (standard library). It never signs in for you: the ChatGPT sign-in for Codex
(`codex login`) opens the browser and the user finishes it there. Credentials are never printed: only key names and
set/missing.
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL_NAME = "linkedin-content-automation"
SKILLS_DIR = Path.home() / ".claude" / "skills"
VENV, VOICE_VENV = ROOT / ".venv", ROOT / ".venv-voice"
PY, VOICE_PY = VENV / "bin" / "python", VOICE_VENV / "bin" / "python"
TTS_DIR = Path.home() / ".cache" / "hyperframes" / "tts"
QUIET = {"HYPERFRAMES_NO_TELEMETRY": "1", "HYPERFRAMES_NO_UPDATE_CHECK": "1", "DO_NOT_TRACK": "1"}
REQUIRED_ENV = ("GOOGLE_SHEETS_SPREADSHEET_ID", "GOOGLE_APPLICATION_CREDENTIALS", "CLOUDINARY_CLOUD_NAME",
                "CLOUDINARY_API_KEY", "CLOUDINARY_API_SECRET")
SECRET = re.compile(r"SECRET|KEY|TOKEN|PASSWORD", re.I)


def _cfg(key: str) -> str:
    """A scalar from config/asset-generation.yaml without needing PyYAML."""
    m = re.search(rf"^\s*{key}:\s*([^\s#]+)", (ROOT / "config" / "asset-generation.yaml").read_text(), re.M)
    return m.group(1).strip("'\"") if m else ""


def _run(cmd, *, env=None, timeout=900, cwd=ROOT) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL,
                          env={**os.environ, **QUIET, **(env or {})})


def read_env() -> dict[str, str]:
    out = {}
    if (ROOT / ".env").is_file():
        for line in (ROOT / ".env").read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def voice_python() -> str | None:
    """Kokoro's ONNX runtime needs Python 3.10-3.13."""
    for v in ("3.12", "3.13", "3.11", "3.10"):
        p = shutil.which(f"python{v}")
        if p:
            return p
    return None


# --------------------------------------------------------------------------- install
def install() -> int:
    done = []

    def step(name, ok, detail):
        done.append((name, ok, detail))
        print(f"{'✓' if ok else '✗'} {name}: {detail}", flush=True)

    # 1. the skill is reachable as /linkedin-content-automation
    link = SKILLS_DIR / SKILL_NAME
    if ROOT.parent == SKILLS_DIR or (link.exists() and link.resolve() == ROOT):
        step("skill", True, f"available as /{SKILL_NAME}")
    elif link.exists():
        step("skill", False, f"{link} already exists and is another folder; remove it or rename this one")
    else:
        SKILLS_DIR.mkdir(parents=True, exist_ok=True)
        link.symlink_to(ROOT)
        step("skill", True, f"linked into {SKILLS_DIR}; start a new Claude Code session to use /{SKILL_NAME}")

    # 2. Python environment
    if not PY.exists():
        p = _run([sys.executable, "-m", "venv", str(VENV)])
        if p.returncode:
            step("python", False, p.stderr.strip()[-300:])
    if PY.exists():
        p = _run([str(PY), "-m", "pip", "install", "-q", "-r", "requirements.txt"])
        step("python", not p.returncode, "packages installed in .venv" if not p.returncode else p.stderr.strip()[-300:])

    # 3. local files
    if not (ROOT / ".env").exists():
        shutil.copyfile(ROOT / ".env.example", ROOT / ".env")
        os.chmod(ROOT / ".env", 0o600)
    (ROOT / "secrets").mkdir(exist_ok=True)
    step("env file", True, ".env ready (fill it with `python3 scripts/setup.py env`)")

    # 4. system tools: Homebrew installs what is missing, when Homebrew exists
    brew = shutil.which("brew")
    for tool, formula in (("node", "node"), ("ffmpeg", "ffmpeg")):
        if not shutil.which(tool) and brew:
            _run([brew, "install", formula], timeout=1800)
        step(tool, bool(shutil.which(tool)), shutil.which(tool) or
             f"not installed; install it from {'https://nodejs.org' if tool == 'node' else 'https://ffmpeg.org'}")

    # 5. Codex CLI (image generation through the user's ChatGPT plan)
    if not shutil.which("codex") and shutil.which("npm"):
        _run(["npm", "install", "-g", "@openai/codex"], timeout=900)
    step("codex cli", bool(shutil.which("codex")), shutil.which("codex") or "run: npm install -g @openai/codex")

    # 6. codex-imagegen plugin for Claude Code
    claude, plugin, market = shutil.which("claude"), _cfg("plugin_id"), _cfg("marketplace_url")
    installed = plugin in ((json.loads((Path.home() / ".claude/plugins/installed_plugins.json").read_text())
                            .get("plugins") or {}) if (Path.home() / ".claude/plugins/installed_plugins.json")
                           .is_file() else {})
    if not installed and claude:
        _run([claude, "plugin", "marketplace", "add", market], timeout=300)
        p = _run([claude, "plugin", "install", plugin], timeout=300)
        installed = not p.returncode
    step("image plugin", installed, plugin if installed else
         f"in Claude Code type: /plugin marketplace add {market}  then  /plugin install {plugin}")

    # 7. HyperFrames skills (video know-how and the sound-effect library)
    pkg = _cfg("package") or "hyperframes"
    if not (SKILLS_DIR / "hyperframes").is_dir() and shutil.which("npx"):
        _run(["npx", "-y", pkg, "skills"], timeout=900)
    ok = (SKILLS_DIR / "hyperframes").is_dir() and (SKILLS_DIR / "media-use").is_dir()
    step("hyperframes skills", ok, str(SKILLS_DIR) if ok else f"run: npx {pkg} skills")

    # 8. voice (Kokoro, open source, runs locally) and its model files
    if not VOICE_PY.exists() and voice_python():
        _run([voice_python(), "-m", "venv", str(VOICE_VENV)])
    if VOICE_PY.exists():
        _run([str(VOICE_PY), "-m", "pip", "install", "-q", "kokoro-onnx", "soundfile"], timeout=1800)
        if not (TTS_DIR / "models" / "kokoro-v1.0.onnx").is_file() and shutil.which("npx"):
            tmp = VOICE_VENV / "warmup.wav"
            _run(["npx", "-y", pkg, "tts", "Ready.", "-o", str(tmp)], env={"HYPERFRAMES_PYTHON": str(VOICE_PY)},
                 timeout=1800)
            tmp.unlink(missing_ok=True)
    ok = VOICE_PY.exists() and (TTS_DIR / "models" / "kokoro-v1.0.onnx").is_file()
    step("voice", ok, "Kokoro ready" if ok else "needs Python 3.10-3.13 (brew install python@3.12), then rerun install")

    print("\nStill needed from you:")
    print("  1. ChatGPT sign-in for images:   codex login        (finish it in the browser)")
    print("  2. Credentials:                   python3 scripts/setup.py env   (run it in a terminal)")
    print("  3. Then check everything:         python3 scripts/setup.py check")
    return 0 if all(ok for _, ok, _ in done) else 1


# --------------------------------------------------------------------------- check
def check(as_json: bool, offline: bool) -> int:
    rows = []

    def add(group, name, ok, detail, fix=None):
        rows.append({"group": group, "name": name, "ok": bool(ok), "detail": detail, "fix": None if ok else fix})

    link = SKILLS_DIR / SKILL_NAME
    add("skill", "slash command", ROOT.parent == SKILLS_DIR or (link.exists() and link.resolve() == ROOT),
        f"/{SKILL_NAME}", "python3 scripts/setup.py install")
    ok = PY.exists() and not _run([str(PY), "-c", "import yaml, jsonschema, httpx, trafilatura, cloudinary"]).returncode
    add("python", "packages", ok, ".venv" if ok else "missing", "python3 scripts/setup.py install")

    if PY.exists():
        p = _run([str(PY), "scripts/generation/assets/execute_step08.py", "check"], timeout=300)
        try:
            pre = json.loads(p.stdout)
            for c in pre["checks"] + pre.get("video", {}).get("checks", []) + pre.get("video", {}).get("optional", []):
                add("media", c["name"], c["ok"], c["detail"], c.get("fix"))
        except (ValueError, KeyError):
            add("media", "step 08 check", False, (p.stderr or p.stdout).strip()[-300:], "python3 scripts/setup.py install")


    env = read_env()
    missing = [k for k in REQUIRED_ENV if not env.get(k)]
    add("credentials", ".env", not missing, "all set" if not missing else f"missing: {', '.join(missing)}",
        "python3 scripts/setup.py env")
    key = env.get("GOOGLE_APPLICATION_CREDENTIALS")
    if key:
        path = (ROOT / key) if not os.path.isabs(key) else Path(key)
        add("credentials", "service account key", path.is_file(), key if path.is_file() else f"{key} not found",
            "python3 scripts/setup.py env  (give the path to the downloaded JSON key)")
    if not missing and not offline and PY.exists():
        p = _run([str(PY), "scripts/export/execute_step10.py", "check"], timeout=300)
        try:
            r = json.loads(p.stdout)
            for name in ("cloudinary", "google_sheets"):
                add("services", name, (r.get(name) or {}).get("ok"), "connected" if (r.get(name) or {}).get("ok")
                    else "; ".join(r.get("problems") or ["not reachable"]), json.dumps(r.get("how_to_fix") or {}))
        except ValueError:
            add("services", "step 10 check", False, (p.stderr or p.stdout).strip()[-300:], "see the message")

    ready = all(r["ok"] for r in rows)
    if as_json:
        print(json.dumps({"ready": ready, "checks": rows}, indent=2))
    else:
        for r in rows:
            print(f"{'✓' if r['ok'] else '✗'} {r['group']:<12} {r['name']:<28} {r['detail']}")
            if not r["ok"] and r["fix"]:
                print(f"    fix: {r['fix']}")
        print("\nReady to run the skill." if ready else "\nFix the ✗ items above, then run check again.")
    return 0 if ready else 2


# --------------------------------------------------------------------------- env
def env_prompt() -> int:
    """Ask for every key in .env.example; Enter keeps the current value. Secrets are typed hidden."""
    if not sys.stdin.isatty():
        print("Run this in a Terminal window (it asks for each value, typed hidden):\n"
              f"  cd \"{ROOT}\" && python3 scripts/setup.py env\n"
              f"Or open {ROOT / '.env'} in a text editor and fill in the values.")
        return 2
    current = read_env()
    lines = (ROOT / ".env.example").read_text().splitlines()
    out, hint = [], ""
    for line in lines:
        if line.lstrip().startswith("#") or "=" not in line:
            hint = line.lstrip("# ").strip() if line.strip() else hint
            out.append(line)
            continue
        k, default = (x.strip() for x in line.split("=", 1))
        have = current.get(k, "") or default
        label = f"{k} [{'set, Enter keeps it' if have else 'empty'}]: "
        if hint:
            print(f"\n{hint}")
            hint = ""
        val = (getpass.getpass(label) if SECRET.search(k) else input(label)).strip() or have
        if k == "GOOGLE_APPLICATION_CREDENTIALS" and val and Path(val).expanduser().is_file() \
                and not Path(val).expanduser().resolve().is_relative_to(ROOT / "secrets"):
            dest = ROOT / "secrets" / "service-account.json"
            dest.parent.mkdir(exist_ok=True)
            shutil.copyfile(Path(val).expanduser(), dest)
            os.chmod(dest, 0o600)
            val = "secrets/service-account.json"
            print(f"  copied the key to {val}")
        out.append(f"{k}={val}")
    (ROOT / ".env").write_text("\n".join(out) + "\n")
    os.chmod(ROOT / ".env", 0o600)
    print("\nSaved .env (values not shown). Next: python3 scripts/setup.py check")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Install, check and configure the LinkedIn content skill.")
    ap.add_argument("command", choices=["install", "check", "env"])
    ap.add_argument("--json", action="store_true", help="check: machine-readable output")
    ap.add_argument("--offline", action="store_true", help="check: skip the Cloudinary and Google Sheets test")
    a = ap.parse_args(argv)
    if a.command == "install":
        return install()
    if a.command == "check":
        return check(a.json, a.offline)
    return env_prompt()


if __name__ == "__main__":
    sys.exit(main())
