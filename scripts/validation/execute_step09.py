"""Step 09 — Quality Assurance entry point. Claude opens and reviews the real Step 07 caption and the real Step 08
media; code does only the deterministic work: hashes, technical and LinkedIn checks, duplicate and freshness signals,
score arithmetic, critical overrides, status, and applying Claude's corrections (caption revisions, and image
corrections generated through the codex-imagegen plugin). Nothing is approved without a review whose inspections
match the current file hashes. Nothing is scheduled, exported or published here.

    prepare  --run-id ID [--rerun]                 check every input and final file, extract every PDF page and video
                                                   frame for inspection, run the duplicate and freshness checks, and
                                                   write posts/<post>/qa_context.json (round 1)
    review   --run-id ID --review FILE             record Claude's review of the current round. With corrections it
                                                   applies them (new revisions; earlier versions kept) and asks for
                                                   the next round; without, it decides the status and writes every
                                                   output, including approved_artifact_manifest.json

Statuses: approved, approved_with_warnings, revision_required, rejected, blocked, no_work.
Outputs go to runs/<run-id>/step-09/data/posts/<post-id>/. Earlier steps are read only.
Exit codes: 0 awaiting_review, revision_required, approved, approved_with_warnings, no_work; 1 rejected or failed;
2 blocked.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

from PIL import Image

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.generation.assets import brand_logos  # noqa: E402
from scripts.generation.assets.brand_footer import add_footer  # noqa: E402
from scripts.generation.assets.execute_step08 import (_save_as, generate_one, load_asset_config,  # noqa: E402
                                                      require_prerequisites)
from scripts.generation.assets.media_check import MediaError, inspect_file, sha256  # noqa: E402
from scripts.generation.format.execute_step06 import BlockedError  # noqa: E402
from scripts.generation.strategy.execute_step05 import archive  # noqa: E402
from scripts.validation import infographic_rubric  # noqa: E402
from scripts.research.config_loader import (ConfigError, DEFAULT_CONFIG_DIR, build_selection_context,  # noqa: E402
                                            load_yaml)
from scripts.research.date_normalizer import iso, utcnow  # noqa: E402
from scripts.research.duplicate_detector import normalize_url, title_similarity  # noqa: E402
from scripts.research.schema import validate_document  # noqa: E402
from scripts.selection.history_checker import collect_history, duplicate_signal, match_history  # noqa: E402
from scripts.utils.run_paths import (DEFAULT_RUNS_DIR, read_json, resolve_run, step_data_dir,  # noqa: E402
                                     step_file_hashes, update_step_status, write_json)

STEP = "09"
SCHEMA = "validation.schema.json"
SCHEMA_VERSION = "1.0"
STATUSES = ("approved", "approved_with_warnings", "revision_required", "rejected", "blocked", "no_work")
EXIT_CODES = {"awaiting_review": 0, "revision_required": 0, "approved": 0, "approved_with_warnings": 0,
              "no_work": 0, "success": 0, "success_with_warnings": 0, "rejected": 1, "failed": 1, "blocked": 2}
STEP08_OK = ("success", "success_with_warnings")
SIMILAR_TITLE = 0.6
POST_OUTPUTS = ("content_review.json", "visual_review.json", "factual_review.json", "information_coverage.json",
                "quality_scores.json", "correction_history.json", "validation_report.json", "final_qa_decision.json",
                "approved_artifact_manifest.json")
INACTIVE_QUEUE = ("cancelled", "failed")
FACT_BLOCKING = ("unsupported", "incorrect")


class ReviewError(Exception):
    def __init__(self, errors: list[str]):
        super().__init__(f"{len(errors)} review error(s): " + "; ".join(errors[:4]))
        self.errors = errors


# --------------------------------------------------------------------------- configuration
def load_qa_config(config_dir: Path = DEFAULT_CONFIG_DIR) -> dict:
    try:
        qa = load_yaml(config_dir / "quality-assurance.yaml")
    except FileNotFoundError:
        raise ConfigError("config/quality-assurance.yaml is missing")
    crit = (qa.get("scoring") or {}).get("criteria") or {}
    if sum(c.get("points", 0) for c in crit.values()) != 100:
        raise ConfigError("quality-assurance.yaml: scoring.criteria points must total 100")
    if not isinstance(qa.get("corrections", {}).get("max_rounds"), int) or qa["corrections"]["max_rounds"] < 1:
        raise ConfigError("quality-assurance.yaml: corrections.max_rounds must be a positive integer")
    try:
        qa["infographic_review"] = infographic_rubric.load(config_dir)
    except infographic_rubric.RubricError as e:
        raise ConfigError(str(e))
    return {"qa": qa, "assets": load_asset_config(config_dir), "selection": build_selection_context(config_dir)}


def rel(run_dir: Path, p: Path) -> str:
    return p.resolve().relative_to(run_dir.resolve()).as_posix()


def text_sha(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def check(name: str, errors: list[str], warnings: list[str] | None = None) -> dict:
    return {"name": name, "passed": not errors, "errors": errors, "warnings": warnings or []}


# --------------------------------------------------------------------------- inputs
def load_inputs(run_dir: Path) -> tuple[dict, list[dict]]:
    """Step 08 report plus, per post, its Step 07 content, Step 08 manifest and plan assets."""
    d8 = step_data_dir(run_dir, "08")
    try:
        report, validation = read_json(d8 / "generation_report.json"), read_json(d8 / "validation_report.json")
    except FileNotFoundError:
        raise BlockedError("Step 08 output missing (generation_report.json); run Step 08 first")
    if report.get("outcome") not in STEP08_OK + ("no_work", "no_media_required") or not validation.get("passed"):
        raise BlockedError(f"Step 08 did not complete successfully (outcome {report.get('outcome')})")
    plan = read_json(d8 / "generation_plan.json") if (d8 / "generation_plan.json").is_file() else {"posts": []}
    plan_assets = {p["post_id"]: {a["asset_id"]: a for a in p["assets"]} for p in plan.get("posts") or []}
    posts = []
    entries = [(p, False) for p in report.get("posts") or []] + [(p, True) for p in report.get("no_media_required") or []]
    for p, text_only in entries:
        pid = p["post_id"]
        d7 = step_data_dir(run_dir, "07") / "posts" / pid
        try:
            content = read_json(d7 / "content.json")
        except FileNotFoundError:
            raise BlockedError(f"{pid}: Step 07 content.json missing")
        manifest = None
        if not text_only:
            try:
                manifest = read_json(d8 / "posts" / pid / "asset_manifest.json")
            except FileNotFoundError:
                manifest = None
        posts.append({"post_id": pid, "text_only": text_only, "step08": p, "content": content,
                      "caption_file": d7 / "caption.md", "manifest": manifest,
                      "plan_assets": plan_assets.get(pid, {})})
    return report, posts


def verified_topic(run_dir: Path, event_id: str) -> dict:
    doc = read_json(step_data_dir(run_dir, "03") / "verified_topics.json")
    return next((t for t in doc["topics"] if t.get("event_id") == event_id), {})


def topic_score(run_dir: Path, topic_id: str | None, event_id: str) -> dict | None:
    try:
        doc = read_json(step_data_dir(run_dir, "04") / "selected_topics.json")
    except FileNotFoundError:
        return None
    t = next((x for x in doc.get("topics") or [] if x.get("event_id") == event_id or x.get("topic_id") == topic_id), None)
    return {k: t.get(k) for k in ("total_score", "score_band", "rank")} if t else None


# --------------------------------------------------------------------------- media
_IMG_OBJ = re.compile(rb"/Subtype\s*/Image(.*?)stream\r?\n", re.S)


def pdf_page_images(pdf: Path, out_dir: Path, stem: str) -> list[Path]:
    """The page images embedded in an image-only PDF (as Step 08 packs it), in page order. These are the exact
    pixels a reader sees. Returns [] when a page is not a single embedded JPEG (then open the PDF itself)."""
    data, out = pdf.read_bytes(), []
    for k, m in enumerate(_IMG_OBJ.finditer(data), start=1):
        if b"/DCTDecode" not in m.group(1):
            return []
        start = m.end()
        length = re.search(rb"/Length\s+(\d+)(?!\s+\d+\s+R)", m.group(1))
        end = start + int(length.group(1)) if length else data.index(b"endstream", start)
        f = out_dir / f"{stem}-page-{k}.jpg"
        f.write_bytes(data[start:end].rstrip(b"\r\n"))
        out.append(f)
    return out


def video_frames(mp4: Path, out_dir: Path, stem: str, times: list[float], ffmpeg: str) -> list[Path]:
    out = []
    for k, t in enumerate(times, start=1):
        f = out_dir / f"{stem}-frame-{k:02d}.png"
        subprocess.run([ffmpeg, "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", str(mp4), "-frames:v", "1", str(f)],
                       capture_output=True, timeout=120)
        if f.is_file():
            out.append(f)
    return out


def media_from_manifest(run_dir: Path, post: dict) -> dict:
    """Revision-0 media: every final publishing asset of the Step 08 manifest, grouped by asset_id."""
    d8 = step_data_dir(run_dir, "08") / "posts" / post["post_id"]
    prod = read_json(d8 / "production_state.json") if (d8 / "production_state.json").is_file() else {}
    pstate = {a["asset_id"]: a for a in prod.get("assets") or []}
    media = {}
    for e in (post["manifest"] or {}).get("assets") or []:
        if e["asset_role"] != "final_publishing_asset":
            continue
        a = media.setdefault(e["asset_id"], {"asset_id": e["asset_id"], "asset_type": e["asset_type"], "files": [],
                                             "revision": 0, "manifest_sha": {}})
        path = d8 / e["file_path"]
        a["files"].append(rel(run_dir, path))
        if e.get("footer") or e.get("logos"):  # the raw generated image, before the exact logos and footer
            fin = e.get("logos") or {}
            a.setdefault("footer_sources", []).append(rel(run_dir, d8 / (fin or e["footer"])["source"]))
            a.setdefault("finish", []).append({
                "footer": bool(e.get("footer")), "overlays": fin.get("overlays"),
                "logo_dir": rel(run_dir, d8 / fin["logo_dir"]) if fin else None})
        a["manifest_sha"][rel(run_dir, path)] = e["sha256"]
    for aid, a in media.items():
        plan = post["plan_assets"].get(aid) or {}
        a["variant_of"] = plan.get("variant_of")
        a["infographic"] = bool(plan.get("infographic"))
        a["kind"] = ("multi_image" if a["asset_type"] == "image" and len(a["files"]) > 1 else a["asset_type"])
        a["subtitles"] = [f for f in a["files"] if f.endswith(".srt")]
        a["files"] = [f for f in a["files"] if not f.endswith(".srt")]
        if a["kind"] == "document":           # page sources, for repacking a corrected page
            a["page_sources"] = [rel(run_dir, d8 / "generated_images" / f"{i['image_id']}.png")
                                 for i in plan.get("images") or []]
        if a["kind"] == "video":
            v = pstate.get(aid, {}).get("video") or {}
            a["scene_times"] = v.get("review_times") or [round(s + 1.0, 2) for s in v.get("scene_starts") or []]
            a["composition"] = v.get("composition")
            a["voiceover"], a["captions"] = v.get("voiceover"), v.get("captions") or []
            a["photos"], a["end_card"] = v.get("photos") or [], v.get("end_card")
            a["fonts"] = v.get("fonts") or []
    return media


def build_targets(run_dir: Path, post_dir: Path, media: dict, cfg: dict) -> list[dict]:
    """Every file Claude must open in this round, with its hash. A document gives its PDF plus each page image
    extracted from that PDF; a video gives frames from the MP4 plus its subtitles."""
    insp = post_dir / "inspection"
    insp.mkdir(parents=True, exist_ok=True)
    targets = []
    for aid, a in media.items():
        rev = a["revision"]
        for k, f in enumerate(a["files"], start=1):
            p = run_dir / f
            if a["kind"] in ("image", "multi_image"):
                tid = aid if a["kind"] == "image" else f"{aid}/image-{k}"
                targets.append({"target_id": tid, "asset_id": aid, "kind": "image", "file": f, "order": k,
                                "sha256": sha256(p), "correctable": True})
            elif a["kind"] == "document":
                targets.append({"target_id": aid, "asset_id": aid, "kind": "pdf", "file": f, "order": 0,
                                "sha256": sha256(p), "correctable": False,
                                "instruction": "open the PDF itself and check page order and that every page renders"})
                pages = pdf_page_images(p, insp, f"{aid}-r{rev}")
                for n, pg in enumerate(pages, start=1):
                    targets.append({"target_id": f"{aid}/page-{n}", "asset_id": aid, "kind": "page",
                                    "file": rel(run_dir, pg), "order": n, "sha256": sha256(pg),
                                    "correctable": bool(a.get("page_sources")),
                                    "extracted_from": f})
            elif a["kind"] == "video":
                targets.append({"target_id": aid, "asset_id": aid, "kind": "video", "file": f, "order": 0,
                                "sha256": sha256(p), "correctable": False})
                times = a.get("scene_times") or [1.0]
                frames = video_frames(p, insp, f"{aid}-r{rev}", times, cfg["assets"]["renderers"]["ffmpeg"]["binary"])
                for n, fr in enumerate(frames, start=1):
                    targets.append({"target_id": f"{aid}/frame-{n}", "asset_id": aid, "kind": "frame",
                                    "file": rel(run_dir, fr), "order": n, "sha256": sha256(fr),
                                    "correctable": False, "at_seconds": times[n - 1]})
        for s in a.get("subtitles") or []:
            targets.append({"target_id": f"{aid}/subtitles", "asset_id": aid, "kind": "subtitles", "file": s,
                            "order": 0, "sha256": sha256(run_dir / s), "correctable": False})
    return targets


# --------------------------------------------------------------------------- technical validation
def technical_checks(run_dir: Path, post: dict, state: dict, cfg: dict) -> list[dict]:
    lk, content = cfg["qa"]["linkedin"], post["content"]
    checks = []
    caption = (run_dir / state["caption"]["file"]).read_text(encoding="utf-8")
    errs = []
    if sha256(run_dir / state["caption"]["file"]) != state["caption"]["sha256"]:
        errs.append("caption file changed since it was recorded")
    if not caption.strip():
        errs.append("caption is empty")
    limit = min(lk["caption_max_chars"], (content.get("platform_constraints") or {}).get("caption_max_chars") or 10**6)
    if len(caption.strip()) > limit:
        errs.append(f"caption has {len(caption.strip())} characters; the limit is {limit}")
    tags = re.findall(r"(?<!\w)#\w+", caption)
    max_tags = min(lk["max_hashtags"], ((content.get("platform_constraints") or {}).get("hashtags") or {}).get("max", 99))
    if len(tags) > max_tags:
        errs.append(f"caption has {len(tags)} hashtags; at most {max_tags}")
    checks.append(check("caption", errs))

    m = post["manifest"]
    if not post["text_only"]:
        errs = []
        if not m:
            errs.append("Step 08 asset_manifest.json is missing")
        else:
            for k in ("run_id", "post_id", "topic_id", "content_id"):
                want = run_dir.name if k == "run_id" else content.get(k)
                if m.get(k) != want:
                    errs.append(f"manifest {k} {m.get(k)!r} does not match {want!r}")
            if m.get("production_status") != "produced":
                errs.append(f"Step 08 production_status is {m.get('production_status')}")
        checks.append(check("identity: run, post, topic, content", errs))

    primary = {aid: a for aid, a in state["media"].items() if not a.get("variant_of")}
    kinds = sorted({a["kind"] for a in primary.values()})
    errs = []
    fmt = content.get("publishing_format")
    if post["text_only"]:
        if state["media"]:
            errs.append("a text-only post has media")
    elif len(primary) != 1:
        errs.append(f"a LinkedIn post carries one media set; found {len(primary)} primary assets {sorted(primary)}")
    else:
        want = {"image": ("image", "multi_image"), "infographic": ("image",), "multi_image": ("multi_image",),
                "document": ("document",), "video": ("video",)}.get(fmt)
        if want and kinds[0] not in want:
            errs.append(f"publishing format {fmt} but the media is {kinds[0]}")
    checks.append(check("linkedin: media combination", errs))

    for aid, a in state["media"].items():
        errs, warns = [], []
        if a["kind"] == "document" and len(a["files"]) != 1:
            errs.append("a document asset must be exactly one PDF")
        if a["kind"] == "multi_image" and not lk["multi_image"]["min_images"] <= len(a["files"]) <= lk["multi_image"]["max_images"]:
            errs.append(f"{len(a['files'])} images; LinkedIn takes {lk['multi_image']['min_images']}-{lk['multi_image']['max_images']}")
        for f in a["files"]:
            p = run_dir / f
            try:
                info = inspect_file(p, cfg["assets"]["renderers"]["ffmpeg"]["ffprobe"])
            except MediaError as e:
                errs.append(f"corrupted_media: {e}")
                continue
            if a["revision"] == 0 and a["manifest_sha"].get(f) and a["manifest_sha"][f] != info["sha256"]:
                errs.append(f"{f}: hash differs from the Step 08 manifest")
            if a["kind"] in ("image", "multi_image"):
                if info["format"] not in lk["image"]["formats"]:
                    errs.append(f"{f}: format {info['format']} is not accepted for LinkedIn images")
                if info["width"] * info["height"] > lk["image"]["max_pixels"]:
                    errs.append(f"{f}: {info['width']}x{info['height']} exceeds LinkedIn's pixel limit")
                if min(info["width"], info["height"]) < lk["min_readable_side_pixels"]:
                    errs.append(f"{f}: {info['width']}x{info['height']} is too small to read on a phone")
            elif a["kind"] == "document":
                d = lk["document"]
                if info["format"] not in d["formats"]:
                    errs.append(f"{f}: not a PDF")
                if info["file_size_bytes"] > d["max_bytes"]:
                    errs.append(f"{f}: {info['file_size_bytes']} bytes exceeds {d['max_bytes']}")
                if not 1 <= info["pages"] <= d["max_pages"]:
                    errs.append(f"{f}: {info['pages']} pages (LinkedIn takes 1-{d['max_pages']})")
                pages = (post["content"].get("carousel") or {}).get("pages") or []
                if (post["content"].get("carousel") or {}).get("asset_id") == aid and len(pages) != info["pages"]:
                    errs.append(f"{f}: {info['pages']} pages; Step 07 wrote {len(pages)}")
                if len({tuple(s) for s in info.get("page_sizes_pt") or []}) > 1:
                    errs.append(f"{f}: pages differ in size")
                if min(min(s) for s in info.get("page_sizes_pt") or [[0, 0]]) < lk["min_readable_side_pixels"]:
                    warns.append(f"{f}: pages are under {lk['min_readable_side_pixels']} points on their shorter side")
            elif a["kind"] == "video":
                v = lk["video"]
                if not v["min_seconds"] <= info["duration_seconds"] <= v["max_seconds"]:
                    errs.append(f"{f}: {info['duration_seconds']} s is outside {v['min_seconds']}-{v['max_seconds']} s")
                if not v["min_bytes"] <= info["file_size_bytes"] <= v["max_bytes"]:
                    errs.append(f"{f}: {info['file_size_bytes']} bytes is outside LinkedIn's video size range")
                if info.get("video_codec") != "h264":
                    errs.append(f"{f}: video codec {info.get('video_codec')} (H.264 expected)")
                if not info.get("audio_streams"):
                    warns.append(f"{f}: no audio track")
        checks.append(check(f"media: {aid}" + (" (alternative)" if a.get("variant_of") else ""), errs, warns))
    return checks


# --------------------------------------------------------------------------- duplicate and freshness
def history_check(run_dir: Path, runs_dir: Path, post: dict, cfg: dict, store_opener) -> dict:
    content = post["content"]
    topic = {**verified_topic(run_dir, content["event_id"]), "source_urls": content.get("source_urls") or []}
    topic.setdefault("normalized_title", content.get("normalized_topic_title"))
    records, coverage = collect_history(runs_dir, run_dir.name)
    local = match_history(topic, records)
    urls = {u for u in (normalize_url(x) for x in topic.get("source_urls") or []) if u}
    title, own = topic.get("normalized_title"), f"{run_dir.name}/{post['post_id']}"
    sheets = {"status": "unavailable", "reason": None, "queue_matches": [], "published_matches": []}
    try:
        store = store_opener()
        rows = store.read_many(["publishing_queue", "published_history"])
        sheets["status"], sheets["provider"] = "available", store.provider
        for kind, name in (("queued", "publishing_queue"), ("published", "published_history")):
            for r in rows[name]:
                if r.get("post_id") == own or (kind == "queued" and r.get("publishing_status") in INACTIVE_QUEUE):
                    continue
                rurls = {u for u in (normalize_url(x) for x in (r.get("source_urls") or []) + [r.get("primary_source_url")]) if u}
                sim = round(title_similarity(title, r.get("post_title")), 2)
                same = bool(content.get("topic_id")) and r.get("topic_id") == content["topic_id"]
                if same or urls & rurls or sim >= SIMILAR_TITLE:
                    sheets[f"{'queue' if kind == 'queued' else 'published'}_matches"].append(
                        {"kind": kind, "post_id": r.get("post_id"), "topic_id": r.get("topic_id"),
                         "title": r.get("post_title"), "status": r.get("publishing_status"),
                         "shared_urls": sorted(urls & rurls), "title_similarity": sim,
                         "strength": "exact" if same or urls & rurls else "similar"})
    except Exception as e:  # noqa: BLE001  StorageUnavailable, StorageConflict, network: reported, never faked
        sheets["reason"] = f"{type(e).__name__}: {e}"
    exact = [m for m in sheets["queue_matches"] + sheets["published_matches"] if m["strength"] == "exact"]
    vt = verified_topic(run_dir, content["event_id"])
    fs = vt.get("freshness_status") or {}
    ev = (vt.get("original_event_date") or {}).get("value")
    age = None
    if ev:
        end = datetime.fromisoformat(ev[:10]) + timedelta(days=1)
        age = round((utcnow().replace(tzinfo=None) - end).total_seconds() / 3600, 1)
    stale = age is not None and fs.get("max_age_hours") is not None and age > fs["max_age_hours"]
    return {"local_runs": {"signal": duplicate_signal(local), "matches": local,
                           "coverage": [c for c in coverage if c["source"] == "local_runs"]},
            "publishing_store": sheets,
            "blocking_duplicates": exact,
            "needs_assessment": bool(sheets["queue_matches"] or sheets["published_matches"]
                                     or duplicate_signal(local) in ("covered_exact", "covered_similar")),
            "freshness": {"event_date": ev, "age_hours_now": age, "freshness_class": fs.get("freshness_class"),
                          "max_age_hours": fs.get("max_age_hours"), "stale": stale,
                          "fresh_check_required": bool(stale and cfg["qa"]["freshness"]["require_check_when_stale"])}}


def default_store_opener(cfg: dict, provider: str | None, local_dir: Path | None):
    def opener():
        from scripts.persistence.store import open_store
        from scripts.utils.env_file import read_env_file
        return open_store(cfg["selection"]["persistence"], provider, local_dir=local_dir,
                          env={**read_env_file(), **os.environ})
    return opener


# --------------------------------------------------------------------------- context
def brand_logo_context(run_dir: Path, post_id: str) -> list[dict]:
    f = step_data_dir(run_dir, "08") / "posts" / post_id / "brand_assets" / "brand_assets.json"
    if not f.is_file():
        return []
    return [{"brand_id": b["brand_id"], "name": b["name"], "status": b["status"], "approved": b.get("approved"),
             "file": rel(run_dir, f.parent / b["file"]) if b.get("file") else None, "provider": b.get("provider")}
            for b in read_json(f)["brands"]]


def post_context(run_dir: Path, post: dict, state: dict, hist: dict, tech: list[dict], cfg: dict) -> dict:
    c = post["content"]
    vt = verified_topic(run_dir, c["event_id"])
    try:
        strat = read_json(step_data_dir(run_dir, "05") / "posts" / post["post_id"] / "content_strategy.json")
    except FileNotFoundError:
        strat = {}
    sel = cfg["selection"]["selection"]
    caption = (run_dir / state["caption"]["file"]).read_text(encoding="utf-8")
    return {
        "post_id": post["post_id"], "round": state["round"], "max_rounds": cfg["qa"]["corrections"]["max_rounds"],
        "ids": {k: c.get(k) for k in ("topic_id", "content_id", "event_id", "strategy_id", "format_decision_id")}
               | {"run_id": run_dir.name},
        "publishing_format": c.get("publishing_format"), "selected_format": c.get("selected_format"),
        "text_only": post["text_only"],
        # the authentic logos Step 08 retrieved: any logo in the media must match one of these exactly
        "brand_logos": brand_logo_context(run_dir, post["post_id"]),
        # what each visual is meant to do: judge it by this purpose, not by an infographic's checklist
        "intended_visual": {"creative_asset_subtype": c.get("creative_asset_subtype"),
                            "assets": {b["asset_id"]: {k: b.get(k) for k in (
                                "purpose", "communication_objective", "visual_subject", "text_in_visual",
                                "reader_takeaway", "caption_only_information", "information_plan")}
                                for b in c.get("creative_briefs") or []}},
        "caption": {"file": state["caption"]["file"], "revision": state["caption"]["revision"],
                    "sha256": state["caption"]["sha256"], "text": caption},
        "step07": {k: c.get(k) for k in ("content_title", "hook", "cta", "hashtags", "source_urls", "source_attributions",
                                         "required_attributions", "claim_content_mapping", "excluded_claims",
                                         "factual_limitations", "required_assets", "carousel", "visual_assets", "video",
                                         "platform_constraints")},
        "verified_news": {k: vt.get(k) for k in ("normalized_title", "event_summary", "original_event_date",
                                                 "verified_claims", "partially_supported_claims", "corrections",
                                                 "contradicted_claims", "limitations", "freshness_status")},
        "strategy": {k: strat.get(k) for k in ("primary_message", "supporting_messages", "audience_takeaway",
                                               "primary_audience", "selected_angle", "tone_direction")},
        "creator": {"profile": sel.get("creator"), "voice": sel["content_preferences"].get("voice"),
                    "writing_restrictions": sel["content_preferences"].get("writing_restrictions")},
        "media": [{"asset_id": aid, "kind": a["kind"], "files": a["files"], "revision": a["revision"],
                   "variant_of": a.get("variant_of"), "role": "alternative" if a.get("variant_of") else "primary"}
                  for aid, a in state["media"].items()],
        "inspection_targets": state["targets"],
        "technical_checks": tech,
        "history": hist,
        "review_requirements": {
            "caption_checks": cfg["qa"]["caption_checks"], "visual_checks": cfg["qa"]["visual_checks"],
            "criteria": {k: v["points"] for k, v in cfg["qa"]["scoring"]["criteria"].items()
                         if not (post["text_only"] and v.get("visual"))},
            "scale": cfg["qa"]["scoring"]["scale"], "min_approval_score": cfg["qa"]["scoring"]["min_approval_score"],
            "issue_types": cfg["qa"]["issue_types"],
            # every infographic is also scored with the infographic rubric on its actual final image
            "infographic_review": {"assets": infographic_assets(state), **cfg["qa"]["infographic_review"]},
            "factual_segments": [m["segment_id"] for m in c.get("claim_content_mapping") or []
                                 if m["location"] == "caption" or m["location"].split("/")[0] in state["media"]],
            "duplicate_assessment_required": hist["needs_assessment"],
            "fresh_check_required": hist["freshness"]["fresh_check_required"]},
    }


def prepare(run_dir: Path, cfg: dict, *, runs_dir: Path = DEFAULT_RUNS_DIR, rerun: bool = False,
            store_opener=None) -> dict:
    sd = step_data_dir(run_dir, STEP)
    if (sd / "qa_report.json").exists() or (sd / "posts").exists():
        if not rerun:
            raise FileExistsError("Step 09 already ran for this run; use --rerun to archive it and start again")
        archive(sd, ("posts", "qa_report.json", "validation_report.json", "execution_state.json"), "prepare")
    sd.mkdir(parents=True, exist_ok=True)
    _, posts = load_inputs(run_dir)
    store_opener = store_opener or default_store_opener(cfg, None, None)
    out_posts = []
    for post in posts:
        pd = sd / "posts" / post["post_id"]
        pd.mkdir(parents=True, exist_ok=True)
        if not post["text_only"] and (not post["manifest"] or post["step08"].get("production_status") != "produced"):
            out_posts.append({"post_id": post["post_id"], "status": "blocked",
                              "reason": f"Step 08 status {post['step08'].get('production_status')}"})
            continue
        state = {"post_id": post["post_id"], "round": 1, "text_only": post["text_only"],
                 "caption": {"file": rel(run_dir, post["caption_file"]), "revision": 0,
                             "sha256": sha256(post["caption_file"])},
                 "media": media_from_manifest(run_dir, post) if not post["text_only"] else {},
                 "inspections": {}, "rounds": [], "status": "awaiting_review"}
        state["targets"] = build_targets(run_dir, pd, state["media"], cfg)
        tech = technical_checks(run_dir, post, state, cfg)
        hist = history_check(run_dir, runs_dir, post, cfg, store_opener)
        state["history"] = hist
        write_json(pd / "qa_state.json", state)
        write_json(pd / "qa_context.json", post_context(run_dir, post, state, hist, tech, cfg))
        out_posts.append({"post_id": post["post_id"], "status": "awaiting_review", "round": 1,
                          "targets": len(state["targets"]), "technical_failures": [c["name"] for c in tech if not c["passed"]],
                          "context": f"step-09/posts/{post['post_id']}/qa_context.json"})
    write_json(sd / "execution_state.json", {"run_id": run_dir.name, "prepared_at": iso(utcnow()),
                                             "input_hashes": step_file_hashes(run_dir, ("02", "03", "04", "05", "06", "07", "08")),
                                             "posts": out_posts})
    status = "awaiting_review" if any(p["status"] == "awaiting_review" for p in out_posts) else (
        "blocked" if out_posts else "no_work")
    if status == "no_work":
        write_step_report(run_dir, "no_work", [], [])
    update_step_status(run_dir, STEP, status)
    return {"run_id": run_dir.name, "status": status, "posts": out_posts}


# --------------------------------------------------------------------------- review validation
def infographic_assets(state: dict) -> list[str]:
    return sorted(aid for aid, a in state["media"].items() if a.get("infographic"))


def validate_review(review: dict, ctx: dict, state: dict, cfg: dict) -> list[str]:
    errs = [f"schema: {e}" for e in validate_document(review, "qa_review_post", SCHEMA)]
    if errs:
        return errs
    pid, req = ctx["post_id"], ctx["review_requirements"]
    if review["caption_sha256"] != state["caption"]["sha256"]:
        errs.append(f"{pid}: caption_sha256 is not the current caption revision {state['caption']['revision']}")
    insp = {i["target_id"]: i for i in review["inspections"]}
    for t in state["targets"]:
        i = insp.get(t["target_id"]) or state["inspections"].get(t["target_id"])
        if not i or i["sha256"] != t["sha256"] or not i.get("inspected"):
            errs.append(f"{pid}: {t['target_id']} ({t['file']}) was not inspected at its current hash {t['sha256'][:12]}")
        elif t["kind"] in ("image", "page", "frame") and not i.get("observed_text") and not i.get("no_text"):
            errs.append(f"{pid}: {t['target_id']}: record the text read in the image (observed_text) or no_text: true")
    unknown = set(insp) - {t["target_id"] for t in state["targets"]}
    errs += [f"{pid}: inspection of unknown target {u}" for u in sorted(unknown)]
    errs += [f"{pid}: caption check {c} missing" for c in req["caption_checks"] if c not in review["caption_checks"]]
    for aid in state["media"]:
        vc = review["visual_checks"].get(aid)
        if not vc:
            errs.append(f"{pid}: visual_checks for {aid} missing")
        else:
            errs += [f"{pid}: {aid}: visual check {c} missing" for c in req["visual_checks"] if c not in vc]
    given = review.get("infographic_reviews") or {}
    for aid in infographic_assets(state):
        if aid not in given:
            errs.append(f"{pid}: {aid} is an infographic; score it in infographic_reviews (the infographic rubric)")
        else:
            errs += [f"{pid}: infographic_reviews.{aid}: {m}"
                     for m in infographic_rubric.problems(given[aid], cfg["qa"]["infographic_review"])]
    errs += [f"{pid}: infographic_reviews.{aid}: not an infographic of this post"
             for aid in sorted(set(given) - set(infographic_assets(state)))]
    seen = {f["segment_id"] for f in review["factual_checks"] if f.get("segment_id")}
    errs += [f"{pid}: factual check for segment {s} missing" for s in req["factual_segments"] if s not in seen]
    want = set(req["criteria"])
    got = set(review["scores"])
    if want - got:
        errs.append(f"{pid}: scores missing for {sorted(want - got)}")
    if got - want:
        errs.append(f"{pid}: scores given for criteria that do not apply: {sorted(got - want)}")
    for k, v in review["scores"].items():
        if not 0 <= v["score"] <= req["scale"]:
            errs.append(f"{pid}: score {k} must be 0-{req['scale']}")
    types = set(cfg["qa"]["issue_types"]["critical"]) | set(cfg["qa"]["issue_types"]["other"])
    errs += [f"{pid}: issue {i['issue_id']}: unknown type {i['type']}" for i in review["issues"] if i["type"] not in types]
    if req["duplicate_assessment_required"] and not review.get("duplicate_assessment"):
        errs.append(f"{pid}: duplicate_assessment is required (history has matches)")
    fr = review["freshness"]
    if req["fresh_check_required"] and fr["still_relevant"] and fr.get("method") in (None, "", "none"):
        errs.append(f"{pid}: the topic is past its freshness window; record how relevance was re-checked")
    corr = review.get("corrections") or {}
    targets = {t["target_id"]: t for t in state["targets"]}
    for c in corr.get("images") or []:
        t = targets.get(c["target_id"])
        if not t or not t["correctable"]:
            errs.append(f"{pid}: {c['target_id']} cannot be corrected here"
                        + (" (a video is corrected by editing its HyperFrames composition and rerunning Step 08 generate, then Step 09 prepare --rerun)"
                           if t and t["kind"] in ("video", "frame") else ""))
        minimum = cfg["assets"]["generation"]["min_prompt_chars"] if c["mode"] == "regenerate" else 40
        if len(c["prompt"].strip()) < minimum:
            errs.append(f"{pid}: {c['target_id']}: a {c['mode']} prompt needs at least {minimum} characters")
    if corr.get("caption"):
        errs += [f"{pid}: caption revision: {e}" for e in caption_revision_errors(corr["caption"], ctx, cfg)]
    return errs


def caption_revision_errors(rev: dict, ctx: dict, cfg: dict) -> list[str]:
    text, errs = rev["text"].strip(), []
    lk, pc = cfg["qa"]["linkedin"], ctx["step07"].get("platform_constraints") or {}
    if text == ctx["caption"]["text"].strip():
        errs.append("identical to the current caption")
    limit = min(lk["caption_max_chars"], pc.get("caption_max_chars") or 10**6)
    if len(text) > limit:
        errs.append(f"{len(text)} characters; the limit is {limit}")
    if len(re.findall(r"(?<!\w)#\w+", text)) > min(lk["max_hashtags"], (pc.get("hashtags") or {}).get("max", 99)):
        errs.append("too many hashtags")
    removed = set(rev.get("removed_sources") or [])
    for s in {a["source_name"] for a in ctx["step07"].get("source_attributions") or []}:
        short = s.split(" documentation")[0]
        if short in ctx["caption"]["text"] and short not in text and s not in removed:
            errs.append(f"source {s!r} was dropped; keep it or list it in removed_sources with the reason")
    return errs


# --------------------------------------------------------------------------- corrections
def apply_caption(run_dir: Path, pd: Path, state: dict, rev: dict) -> dict:
    n = state["caption"]["revision"] + 1
    out = pd / "revisions" / f"caption-r{n}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(rev["text"].strip() + "\n", encoding="utf-8")
    before = dict(state["caption"])
    state["caption"] = {"file": rel(run_dir, out), "revision": n, "sha256": sha256(out)}
    return {"kind": "caption", "status": "applied", "from": before, "to": state["caption"],
            "reason": rev["reason"], "changes": rev.get("changes") or [], "resolves": rev.get("resolves") or [],
            "removed_sources": rev.get("removed_sources") or []}


def _aspect_ok(a: Path, b: Path, tol: float) -> tuple[bool, str]:
    with Image.open(a) as x, Image.open(b) as y:
        ra, rb = x.width / x.height, y.width / y.height
        return abs(ra - rb) / ra <= tol, f"{y.width}x{y.height} vs original {x.width}x{x.height}"


def apply_image(run_dir: Path, pd: Path, state: dict, c: dict, cfg: dict, generator) -> dict:
    t = next(x for x in state["targets"] if x["target_id"] == c["target_id"])
    a = state["media"][t["asset_id"]]
    n = state["round"]
    safe = c["target_id"].replace("/", "-")
    rd = pd / "revisions"
    rd.mkdir(parents=True, exist_ok=True)
    if t["kind"] == "page":
        current = run_dir / a["page_sources"][t["order"] - 1]
        style = (run_dir / a["page_sources"][0],) if t["order"] > 1 else ()
    elif a.get("footer_sources"):             # correct the raw image, then re-apply the exact logos and footer
        current, style = run_dir / a["footer_sources"][t["order"] - 1], ()
    else:
        current, style = run_dir / t["file"], ()
    prompt = rd / f"{safe}-r{n}.txt"
    prompt.write_text(c["prompt"].strip() + "\n", encoding="utf-8")
    out = rd / f"{safe}-r{n}.png"
    refs = (current,) if c["mode"] == "edit" else style
    r = generator(prompt, out, rd / "SOURCES.md", cfg["assets"], refs)
    rec = {"kind": "image", "target_id": c["target_id"], "mode": c["mode"], "reason": c["reason"],
           "resolves": c.get("resolves") or [], "prompt_file": rel(run_dir, prompt),
           "prompt_sha256": text_sha(c["prompt"].strip()), "from": {"file": rel(run_dir, current), "sha256": sha256(current)},
           "tool": cfg["assets"]["generation"]["tool"], "references": [rel(run_dir, x) for x in refs],
           **{k: r.get(k) for k in ("codex_version", "thread_id", "seconds", "attempts")}}
    if not r.get("ok"):
        return {**rec, "status": "failed", "error": r.get("error"), "code": r.get("code"), "hint": r.get("hint")}
    made = Path(r.get("out") or out)
    try:
        inspect_file(made)
    except MediaError as e:
        return {**rec, "status": "failed", "error": f"generated file is invalid: {e}"}
    ok, sizes = _aspect_ok(current, made, cfg["assets"]["generation"]["aspect_tolerance"])
    if not ok:
        return {**rec, "status": "failed", "error": f"aspect ratio changed: {sizes}", "to": {"file": rel(run_dir, made)}}
    if t["kind"] == "page":
        a["page_sources"][t["order"] - 1] = rel(run_dir, made)
        pages = [Image.open(run_dir / s).convert("RGB") for s in a["page_sources"]]
        size = pages[0].size
        pages = [p if p.size == size else p.resize(size, Image.LANCZOS) for p in pages]
        pdf = rd / f"{t['asset_id']}-r{n}.pdf"
        pages[0].save(pdf, "PDF", save_all=True, append_images=pages[1:], resolution=72.0)
        a["files"] = [rel(run_dir, pdf)]
    else:
        fmt = "jpeg" if Path(t["file"]).suffix.lower() in (".jpg", ".jpeg") else "png"
        if a.get("footer_sources"):
            fin = (a.get("finish") or [{"footer": True}] * len(a["footer_sources"]))[t["order"] - 1]
            final = rd / f"{safe}-r{n}-final.{'jpg' if fmt == 'jpeg' else 'png'}"
            body = made
            if fin.get("overlays"):
                body = rd / f"{safe}-r{n}-logos.png"
                rec["logos"] = brand_logos.overlay_logos(made, body, fin["overlays"], run_dir / fin["logo_dir"])
            if fin.get("footer"):
                rec["footer"] = add_footer(body, final, cfg["assets"]["footer"], fmt)
            else:
                final = _save_as(body, final, fmt)
            a["footer_sources"][t["order"] - 1] = rel(run_dir, made)
        else:
            final = made if fmt == "png" else _save_as(made, rd / f"{safe}-r{n}.jpg", "jpeg")
        a["files"][t["order"] - 1] = rel(run_dir, final)
    a["revision"] = n
    return {**rec, "status": "applied", "to": {"file": rel(run_dir, made), "sha256": sha256(made)},
            **({"final": {"file": a["files"][t["order"] - 1], "sha256": sha256(run_dir / a["files"][t["order"] - 1])}}
               if t["kind"] == "image" and (rec.get("footer") or rec.get("logos")) else {}),
            "asset_files": list(a["files"])}


# --------------------------------------------------------------------------- scoring and decision
def compute_score(scores: dict, text_only: bool, cfg: dict) -> dict:
    crit, scale = cfg["qa"]["scoring"]["criteria"], cfg["qa"]["scoring"]["scale"]
    rows, total_w, got = [], 0, 0.0
    for k, v in crit.items():
        applies = not (text_only and v.get("visual"))
        s = scores.get(k, {}).get("score") if applies else None
        pts = round(v["points"] * s / scale, 2) if applies else None
        if applies:
            total_w += v["points"]
            got += pts
        rows.append({"criterion": k, "weight": v["points"], "applies": applies, "score": s, "scale": scale,
                     "points": pts, "note": scores.get(k, {}).get("note")})
    total = round(got / total_w * 100, 1) if total_w else 0.0
    return {"criteria": rows, "raw_points": round(got, 2), "applicable_weight": total_w, "total": total,
            "normalized": total_w != 100, "min_approval_score": cfg["qa"]["scoring"]["min_approval_score"]}


def decide(review: dict, state: dict, tech: list[dict], hist: dict, score: dict, cfg: dict) -> dict:
    """Status from the evidence. Critical failures override the score; a failing alternative (variant) is dropped,
    not counted against the primary media."""
    critical_types = set(cfg["qa"]["issue_types"]["critical"])
    variants = {aid for aid, a in state["media"].items() if a.get("variant_of")}

    def on_variant(loc: str | None) -> str | None:
        head = (loc or "").split("/")[0]
        return head if head in variants else None

    blocking, critical, warnings, dropped = [], [], [], {}
    for c in tech:
        aid = next((v for v in variants if c["name"].startswith(f"media: {v}")), None)
        for e in c["errors"]:
            if aid:
                dropped.setdefault(aid, []).append(e)
            else:
                (critical if e.startswith("corrupted_media") else blocking).append(f"technical: {e}")
        warnings += c["warnings"]
    for i in review["issues"]:
        is_crit = i["severity"] == "critical" or i["type"] in critical_types
        label = f"{i['issue_id']} {i['type']} at {i.get('location')}: {i['description']}"
        if on_variant(i.get("location")) and i["severity"] != "minor":
            dropped.setdefault(on_variant(i.get("location")), []).append(label)
        elif is_crit:
            critical.append(label)
        elif i["severity"] == "major":
            blocking.append(label)
        else:
            warnings.append(label)
    for k, v in review["caption_checks"].items():
        if not v["passed"]:
            blocking.append(f"caption check {k} failed: {v.get('note')}")
    for aid, checks in review["visual_checks"].items():
        failed = [k for k, v in checks.items() if not v["passed"]]
        if failed:
            (dropped.setdefault(aid, []) if aid in variants else blocking).extend(
                f"{aid}: visual check {k} failed" for k in failed)
    for f in review["factual_checks"]:
        if f["status"] in FACT_BLOCKING:
            loc = f.get("location") or f.get("segment_id")
            if on_variant(loc):
                dropped.setdefault(on_variant(loc), []).append(f"fact {f['status']}: {f['statement']}")
            else:
                critical.append(f"fact {f['status']} ({loc}): {f['statement']}")
    for cv in review["coverage"]:
        if cv["status"] == "missing" and cv["essential"]:
            critical.append(f"missing essential information: {cv['item']}")
        elif cv["status"] != "covered":
            warnings.append(f"coverage {cv['status']}: {cv['item']}")
    final_reject = []
    if not review["freshness"]["still_relevant"]:
        critical.append(f"outdated_news: {review['freshness'].get('note')}")
        final_reject.append("outdated")
    for m in hist["blocking_duplicates"]:
        critical.append(f"duplicate: already {m['kind']} as {m['post_id']} ({m['title']})")
        final_reject.append("duplicate")
    if (review.get("duplicate_assessment") or {}).get("is_duplicate"):
        critical.append(f"duplicate: {review['duplicate_assessment'].get('note')}")
        final_reject.append("duplicate")
    if hist["publishing_store"]["status"] != "available":
        warnings.append("publishing queue and published history could not be read "
                        f"({hist['publishing_store']['reason']}); duplicates were checked against local runs only")
    if score["total"] < score["min_approval_score"]:
        blocking.append(f"score {score['total']} is below {score['min_approval_score']}")
    info = {}
    for aid in infographic_assets(state):
        ev = info[aid] = infographic_rubric.evaluate(review["infographic_reviews"][aid], cfg["qa"]["infographic_review"])
        if ev["passed"]:
            continue
        found = [f"{aid}: infographic {r}" for r in ev["reasons"]]
        if aid in variants:
            dropped.setdefault(aid, []).extend(found)
        elif ev["reject_flags"]:
            critical.extend(found)
        else:
            blocking.extend(found)
    for aid, why in dropped.items():
        warnings.append(f"alternative {aid} is not approved: {'; '.join(why[:3])}")
    return {"critical": critical, "blocking": blocking, "warnings": warnings, "dropped_alternatives": dropped,
            "final_reject": sorted(set(final_reject)), "infographic_reviews": info}


# --------------------------------------------------------------------------- review
def review(run_dir: Path, doc: dict, cfg: dict, *, runs_dir: Path = DEFAULT_RUNS_DIR, generator=None,
           now: datetime | None = None) -> dict:
    now = now or utcnow()
    generator = generator or generate_one
    sd = step_data_dir(run_dir, STEP)
    try:
        ex = read_json(sd / "execution_state.json")
    except FileNotFoundError:
        raise BlockedError("Step 09 prepare has not run")
    changed = [k for k, h in ex["input_hashes"].items()
               if step_file_hashes(run_dir, ("02", "03", "04", "05", "06", "07", "08")).get(k) != h]
    if changed:
        raise BlockedError(f"inputs changed since prepare ({changed[:3]}); run prepare --rerun")
    if doc.get("run_id") != run_dir.name:
        raise ReviewError([f"review run_id {doc.get('run_id')!r} is not {run_dir.name}"])
    _, posts = load_inputs(run_dir)
    posts = {p["post_id"]: p for p in posts}
    results, errors = [], []
    for pr in doc.get("posts") or []:
        pid = pr.get("post_id")
        pd = sd / "posts" / str(pid)
        if pid not in posts or not (pd / "qa_state.json").is_file():
            errors.append(f"{pid}: not prepared for review")
            continue
        state, ctx = read_json(pd / "qa_state.json"), read_json(pd / "qa_context.json")
        if state["status"] not in ("awaiting_review", "revision_required"):
            errors.append(f"{pid}: already decided ({state['status']}); prepare --rerun to review again")
            continue
        e = validate_review(pr, ctx, state, cfg)
        if e:
            errors += e
            continue
        results.append((pid, pd, state, ctx, pr))
    if errors:
        raise ReviewError(errors)

    out = []
    for pid, pd, state, ctx, pr in results:
        post = posts[pid]
        rdir = pd / "reviews"
        rdir.mkdir(exist_ok=True)
        write_json(rdir / f"round-{state['round']}.json", pr)
        for i in pr["inspections"]:
            state["inspections"][i["target_id"]] = i
        tech = technical_checks(run_dir, post, state, cfg)
        score = compute_score(pr["scores"], post["text_only"], cfg)
        verdict = decide(pr, state, tech, state["history"], score, cfg)
        reviewed = {"caption": dict(state["caption"]), "targets": list(state["targets"])}
        corr = pr.get("corrections") or {}
        wants = bool(corr.get("caption") or corr.get("images"))
        rnd = {"round": state["round"], "reviewed_at": iso(now), "score": score["total"],
               "critical": verdict["critical"], "blocking": verdict["blocking"],
               "caption_revision": state["caption"]["revision"],
               "media_revisions": {aid: a["revision"] for aid, a in state["media"].items()}, "corrections": []}
        failing = verdict["critical"] or verdict["blocking"]
        max_rounds = cfg["qa"]["corrections"]["max_rounds"]
        if verdict["final_reject"]:
            status = "rejected"
        elif wants and state["round"] <= max_rounds:
            if corr.get("images"):
                require_prerequisites(cfg["assets"])
            if corr.get("caption"):
                rnd["corrections"].append(apply_caption(run_dir, pd, state, corr["caption"]))
            for c in corr.get("images") or []:
                rnd["corrections"].append(apply_image(run_dir, pd, state, c, cfg, generator))
            status = "revision_required"
        elif wants:
            status = "rejected"
            verdict["blocking"].append(f"correction rounds exhausted ({max_rounds})")
        elif failing:
            status = "rejected" if state["round"] >= max_rounds or pr.get("give_up") else "revision_required"
        else:
            status = "approved_with_warnings" if verdict["warnings"] else "approved"
        state["rounds"].append(rnd)
        state["status"] = status
        if status == "revision_required":
            state["round"] += 1
            state["targets"] = build_targets(run_dir, pd, state["media"], cfg)
            write_json(pd / "qa_context.json", post_context(run_dir, post, state, state["history"],
                                                           technical_checks(run_dir, post, state, cfg), cfg))
        write_json(pd / "qa_state.json", state)
        write_post_outputs(run_dir, pd, post, state, reviewed, pr, tech, score, verdict, status, now, cfg)
        out.append({"post_id": pid, "status": status, "score": score["total"], "round": rnd["round"],
                    "critical": verdict["critical"], "blocking": verdict["blocking"],
                    "warnings": verdict["warnings"],
                    "corrections": [{k: c.get(k) for k in ("kind", "target_id", "status", "error")}
                                    for c in rnd["corrections"]],
                    "next": "review the new revisions (qa_context.json)" if status == "revision_required" else None})
    outcome = run_outcome(sd)
    write_step_report(run_dir, outcome, out, [])
    update_step_status(run_dir, STEP, outcome)
    return {"run_id": run_dir.name, "status": outcome, "posts": out}


def run_outcome(sd: Path) -> str:
    sts = [read_json(p)["status"] for p in sorted((sd / "posts").glob("*/qa_state.json"))]
    for s in ("blocked", "revision_required", "awaiting_review", "rejected"):
        if s in sts:
            return s
    if not sts:
        return "no_work"
    return "approved_with_warnings" if "approved_with_warnings" in sts else "approved"


# --------------------------------------------------------------------------- outputs
def write_post_outputs(run_dir, pd, post, state, reviewed, pr, tech, score, verdict, status, now, cfg) -> None:
    c, pid = post["content"], post["post_id"]
    ids = {"run_id": run_dir.name, "post_id": pid, "topic_id": c.get("topic_id"), "content_id": c.get("content_id")}
    head = {"schema_version": SCHEMA_VERSION, **ids, "round": state["rounds"][-1]["round"], "written_at": iso(now)}
    by_loc = lambda pref: [i for i in pr["issues"] if (i.get("location") or "").startswith(pref)]  # noqa: E731
    write_json(pd / "content_review.json", {**head, "reviewed_caption": reviewed["caption"],
                                            "current_caption": state["caption"], "checks": pr["caption_checks"],
                                            "issues": by_loc("caption")})
    write_json(pd / "visual_review.json", {**head, "inspected_by": pr.get("reviewed_by", "Claude"),
                                           "inspections": [{**state["inspections"][t["target_id"]], "file": t["file"],
                                                            "kind": t["kind"]} for t in reviewed["targets"]],
                                           "checks": pr["visual_checks"],
                                           "infographic_reviews": verdict.get("infographic_reviews") or {},
                                           "issues": [i for i in pr["issues"] if not (i.get("location") or "").startswith("caption")]})
    write_json(pd / "factual_review.json", {**head, "checks": pr["factual_checks"],
                                            "blocking": [f for f in pr["factual_checks"] if f["status"] in FACT_BLOCKING]})
    write_json(pd / "information_coverage.json", {**head, "items": pr["coverage"],
                                                  "missing_essential": [x["item"] for x in pr["coverage"]
                                                                        if x["essential"] and x["status"] == "missing"]})
    write_json(pd / "quality_scores.json", {**head, **score, "scored_by": pr.get("reviewed_by", "Claude"),
                                            "critical_override": bool(verdict["critical"])})
    write_json(pd / "correction_history.json", {**head, "max_rounds": cfg["qa"]["corrections"]["max_rounds"],
                                                "rounds": state["rounds"]})
    validation = {**head, "passed": all(x["passed"] for x in tech), "checks": tech,
                  "duplicate_and_freshness": {**state["history"], "claude_freshness": pr["freshness"],
                                              "claude_duplicate_assessment": pr.get("duplicate_assessment")}}
    write_json(pd / "validation_report.json", validation)
    approved = status in ("approved", "approved_with_warnings")
    decision = {**head, "status": status, "approved": approved, "score": score["total"],
                "min_approval_score": score["min_approval_score"], "critical_failures": verdict["critical"],
                "blocking_issues": verdict["blocking"], "warnings": verdict["warnings"],
                "rejection_reasons": verdict["final_reject"], "decision_note": pr.get("decision_note"),
                "eligible_for_final_export": approved, "published": False, "scheduled": False,
                "note": "approval is not publication or scheduling; n8n schedules and publishes from Google Sheets"}
    for e in validate_document(decision, "final_qa_decision", SCHEMA):
        raise ValueError(f"final_qa_decision.json: {e}")
    write_json(pd / "final_qa_decision.json", decision)
    manifest = {**head, "approved": approved, "status": status, "score": score["total"],
                "publishing_format": c.get("publishing_format"), "selected_format": c.get("selected_format"),
                "caption": {"file": state["caption"]["file"], "revision": state["caption"]["revision"],
                            "sha256": state["caption"]["sha256"]} if approved else None,
                "media": [], "alternatives": [], "source_urls": c.get("source_urls") or [],
                "issues": pr["issues"], "corrections": [x for r in state["rounds"] for x in r["corrections"]],
                "warnings": verdict["warnings"], "published": False, "scheduled": False}
    if approved:
        for aid, a in state["media"].items():
            if aid in verdict["dropped_alternatives"]:
                continue
            files = []
            for k, f in enumerate(a["files"], start=1):
                info = inspect_file(run_dir / f, cfg["assets"]["renderers"]["ffmpeg"]["ffprobe"])
                files.append({"order": k, "file": f, "sha256": info["sha256"], "mime_type": info["mime_type"],
                              "file_size_bytes": info["file_size_bytes"], "width": info.get("width"),
                              "height": info.get("height"), "pages": info.get("pages"),
                              "duration_seconds": info.get("duration_seconds")})
            files += [{"order": 0, "file": s, "sha256": sha256(run_dir / s), "mime_type": "application/x-subrip"}
                      for s in a.get("subtitles") or []]
            entry = {"asset_id": aid, "kind": a["kind"], "revision": a["revision"], "files": files,
                     "alt_text": alt_text(c, aid), "variant_of": a.get("variant_of")}
            (manifest["alternatives"] if a.get("variant_of") else manifest["media"]).append(entry)
    for e in validate_document(manifest, "approved_artifact_manifest", SCHEMA):
        raise ValueError(f"approved_artifact_manifest.json: {e}")
    write_json(pd / "approved_artifact_manifest.json", manifest)


def alt_text(content: dict, aid: str) -> str | None:
    for key in ("carousel", "video"):
        x = content.get(key) or {}
        if x.get("asset_id") == aid:
            return x.get("alt_text")
    v = next((v for v in content.get("visual_assets") or [] if v["asset_id"] == aid), None)
    return (v or {}).get("alt_text")


def write_step_report(run_dir: Path, outcome: str, posts: list[dict], warnings: list[str]) -> None:
    sd = step_data_dir(run_dir, STEP)
    states = {p.parent.name: read_json(p) for p in sorted((sd / "posts").glob("*/qa_state.json"))}
    summary = []
    for pid, s in states.items():
        d = read_json(sd / "posts" / pid / "final_qa_decision.json") if (sd / "posts" / pid / "final_qa_decision.json").is_file() else {}
        summary.append({"post_id": pid, "status": s["status"], "round": s["round"], "score": d.get("score"),
                        "approved": d.get("approved", False), "critical_failures": d.get("critical_failures", []),
                        "warnings": d.get("warnings", []),
                        "corrections": sum(len(r["corrections"]) for r in s["rounds"])})
    report = {"schema_version": SCHEMA_VERSION, "run_id": run_dir.name, "step": STEP, "outcome": outcome,
              "finished_at": iso(utcnow()), "posts": summary,
              "counts": {s: sum(p["status"] == s for p in summary) for s in STATUSES + ("awaiting_review",)},
              "external_api_charges": {"estimated_usd": 0.0, "paid_providers_used": [],
                                       "note": "image corrections use the codex-imagegen plugin with the user's ChatGPT plan"},
              "warnings": warnings}
    write_json(sd / "qa_report.json", report)
    write_json(sd / "validation_report.json", {"schema_version": SCHEMA_VERSION, "run_id": run_dir.name,
                                               "validated_at": iso(utcnow()), "outcome": outcome,
                                               "passed": outcome not in ("blocked",),
                                               "checks": [check(f"post {p['post_id']}: {p['status']}",
                                                                [] if p["status"] != "blocked" else ["blocked"])
                                                          for p in summary]})


# --------------------------------------------------------------------------- CLI
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["prepare", "review"])
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--review", type=Path, help="Claude's review JSON (review)")
    ap.add_argument("--rerun", action="store_true")
    ap.add_argument("--persistence", choices=["google_sheets", "local"])
    ap.add_argument("--local-dir", type=Path)
    ap.add_argument("--config-dir", type=Path, default=DEFAULT_CONFIG_DIR)
    ap.add_argument("--runs-dir", type=Path, default=DEFAULT_RUNS_DIR)
    args = ap.parse_args(argv)

    def emit(obj, code):
        print(json.dumps(obj, indent=2, ensure_ascii=False))
        return code

    try:
        cfg = load_qa_config(args.config_dir)
        run_dir = resolve_run(args.run_id, args.runs_dir)
    except (ConfigError, ValueError, FileNotFoundError) as e:
        return emit({"run_id": args.run_id, "status": "blocked", "error": str(e)}, 2)
    try:
        if args.command == "prepare":
            out = prepare(run_dir, cfg, runs_dir=args.runs_dir, rerun=args.rerun,
                          store_opener=default_store_opener(cfg, args.persistence, args.local_dir))
        else:
            if not args.review:
                raise ValueError("review needs --review")
            out = review(run_dir, json.loads(args.review.read_text()), cfg, runs_dir=args.runs_dir)
        return emit(out, EXIT_CODES.get(out["status"], 1))
    except BlockedError as e:
        update_step_status(run_dir, STEP, "blocked", error=str(e))
        return emit({"run_id": args.run_id, "status": "blocked", "error": str(e)}, 2)
    except ReviewError as e:
        return emit({"run_id": args.run_id, "status": "failed", "errors": e.errors}, 1)
    except (FileExistsError, ValueError, json.JSONDecodeError) as e:
        return emit({"run_id": args.run_id, "status": "failed", "error": str(e)}, 1)


if __name__ == "__main__":
    sys.exit(main())
