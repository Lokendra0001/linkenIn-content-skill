"""Step 08 — Asset Generation entry point. Claude writes one prompt per image from the approved Step 07 content and
generates the images itself through the installed codex-imagegen plugin (the user's ChatGPT account via the Codex
CLI). Images are saved in the run, checked, packed and handed to Step 09. No browser, no manual download, no
paid API, and no code draws visuals.

    check                                            verify Node, the Codex CLI, its ChatGPT sign-in and the
                                                     codex-imagegen plugin; print the fix for anything missing
    prepare   --run-id ID [--rerun]                  load the approved Step 07 content and write the planning context
    produce   --run-id ID --plan FILE [--rerun]      validate Claude's plan and write one prompt per image to
                                                     posts/<post>/prompts/<image_id>.txt
    video-media --run-id ID --media FILE             for each video: the voiceover (when Claude decides the story
                                                     needs a voice), free web pictures, and the end card, written
                                                     into its composition folder with media.json (run it before
                                                     writing the composition)
    generate  --run-id ID                            generate every image into posts/<post>/generated_images/ (an
                                                     image whose prompt is unchanged is reused), pack each asset:
                                                     image as PNG/JPEG, document as a PDF of page images, video as an
                                                     MP4 of scene images; then write final/, the manifest and reports
    logos     --run-id ID --brands FILE [--rerun]    retrieve each brand's authentic logo from free keyless providers
                                                     (Hunter, lndev, theSVG) into posts/<post>/brand_assets/ and
                                                     write a contact sheet to inspect
    logos     --run-id ID --approve POST:ID[,ID...]  record that Claude inspected and approved those logos
    select    --run-id ID --scores FILE              record Claude's scores for every infographic candidate; the
                                                     highest eligible one becomes the asset, the rest go to drafts/
    finalize  --run-id ID [--rerun]                  rewrite final/, the manifest and reports (generate runs it)

Outputs go to runs/<run-id>/step-08/data/ (per post under posts/<post-id>/). Earlier steps are read
only. Nothing is exported, scheduled or published; assets are never marked publishing-ready here.
Exit codes: 0 prepared, prompts_ready, success, success_with_warnings, no_work or no_media_required;
1 failed (including refused plans and failed generations); 2 blocked.
"""

from __future__ import annotations

import argparse
import glob
import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from PIL import Image

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from scripts.generation.assets import brand_logos  # noqa: E402
from scripts.generation.assets.brand_footer import add_footer  # noqa: E402
from scripts.generation.assets.media_check import MediaError, inspect_file, sha256  # noqa: E402
from scripts.generation.assets.media_check import probe as media_probe  # noqa: E402
from scripts.generation.assets import end_card, video, video_media  # noqa: E402
from scripts.generation.assets.video import VideoError  # noqa: E402
from scripts.generation.format.execute_step06 import BlockedError  # noqa: E402
from scripts.generation.strategy.execute_step05 import archive  # noqa: E402
from scripts.research.config_loader import ConfigError, DEFAULT_CONFIG_DIR, load_yaml  # noqa: E402
from scripts.research.date_normalizer import iso, utcnow  # noqa: E402
from scripts.validation import infographic_rubric  # noqa: E402
from scripts.research.schema import validate_document  # noqa: E402
from scripts.utils.run_log import attach_log  # noqa: E402
from scripts.utils.run_paths import (DEFAULT_RUNS_DIR, read_json, resolve_run, step_data_dir,  # noqa: E402
                                     step_file_hashes, update_step_status, write_json)

STEP = "08"
SCHEMA_VERSION = "1.0"
SCHEMA = "assets.schema.json"
STEP07_OK = ("success", "success_with_warnings")
EXIT_CODES = {"prepared": 0, "prompts_ready": 0, "awaiting_selection": 0, "produced": 0, "success": 0, "success_with_warnings": 0, "no_work": 0,
              "no_media_required": 0, "produced_with_errors": 1, "failed": 1, "blocked": 2}
NO_MEDIA_FORMATS = ("text", "article")
RENDER_KIND = {"image": ("image", ("png", "jpeg")), "multi_image": ("image", ("png", "jpeg")),
               "document": ("document", ("pdf",)), "video": ("video", ("mp4",))}
PREPARE_FILES = ("asset_generation_context.json", "execution_state.json")
PRODUCE_FILES = ("generation_plan.json",)
PRODUCE_POST_DIRS = ("generated_images", "rendered_assets", "previews", "prompts", "production_state.json")
FINALIZE_FILES = ("generation_report.json", "validation_report.json")
FINALIZE_POST_FILES = ("final", "drafts", "asset_manifest.json", "generation_report.json", "validation_report.json")
log = logging.getLogger("assets.step08")


class PlanError(Exception):
    def __init__(self, errors: list[str]):
        super().__init__(f"{len(errors)} plan error(s): " + "; ".join(errors[:3]))
        self.errors = errors


def check(name: str, errors: list[str]) -> dict:
    return {"name": name, "passed": not errors, "errors": errors}


def previous_step_hashes(run_dir: Path) -> dict[str, str]:
    return step_file_hashes(run_dir, ("02", "03", "04", "05", "06", "07"))


def changed_files(run_dir: Path, hashes: dict[str, str]) -> list[str]:
    now = previous_step_hashes(run_dir)
    return ([f"{n} changed since prepare" for n, h in hashes.items() if now.get(n) != h]
            + [f"{n} was added since prepare" for n in sorted(set(now) - set(hashes))])


def file_digest(data: dict) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


# --------------------------------------------------------------------------- configuration
def load_asset_config(config_dir: Path = DEFAULT_CONFIG_DIR) -> dict:
    try:
        cfg = load_yaml(config_dir / "asset-generation.yaml")
    except FileNotFoundError:
        raise ConfigError("config/asset-generation.yaml is missing")
    for key in ("policy", "limits", "generation", "candidates", "renderers", "video", "footer", "brand_logos"):
        if key not in cfg:
            raise ConfigError(f"asset-generation.yaml: missing section {key}")
    if cfg["policy"].get("allow_paid_providers"):
        raise ConfigError("asset-generation.yaml: paid providers are not allowed in this project")
    try:
        cfg["infographic_review"] = infographic_rubric.load(config_dir)
    except infographic_rubric.RubricError as e:
        raise ConfigError(str(e))
    return cfg


def sfx_library(cfg: dict) -> Path | None:
    p = Path(os.path.expanduser(cfg["video"].get("sfx_library") or ""))
    return p if cfg["video"].get("sfx_library") and p.is_dir() else None


def capabilities(cfg: dict) -> dict:
    return {"ffmpeg": {"available": bool(shutil.which(cfg["renderers"]["ffmpeg"]["binary"]))},
            "ffprobe": {"available": bool(shutil.which(cfg["renderers"]["ffmpeg"]["ffprobe"]))},
            "motion_video": {"engine": cfg["video"]["engine"], "package": cfg["video"]["package"],
                             "available": bool(shutil.which("npx")), "sizes": cfg["video"]["sizes"],
                             "music_moods": cfg["video"]["music_moods"],
                             "sound_effects": sorted(p.name for p in sfx_library(cfg).glob("*.mp3"))
                             if sfx_library(cfg) else []},
            "image_generation": {"method": "codex_imagegen", "tool": cfg["generation"]["tool"],
                                 "note": "Claude generates each image through the user's ChatGPT account (Codex CLI)"}}


# --------------------------------------------------------------------------- inputs
def load_step07(run_dir: Path) -> tuple[dict, dict[str, dict], dict[str, dict]]:
    d7, d6 = step_data_dir(run_dir, "07"), step_data_dir(run_dir, "06")
    try:
        report = read_json(d7 / "writing_report.json")
        validation = read_json(d7 / "validation_report.json")
    except FileNotFoundError:
        raise BlockedError("Step 07 output missing (writing_report.json / validation_report.json); run Step 07 first")
    if report.get("outcome") not in STEP07_OK + ("no_work", "no_content_written") or not validation.get("passed"):
        raise BlockedError(f"Step 07 did not complete successfully (outcome {report.get('outcome')})")
    contents, decisions = {}, {}
    for p in report.get("posts") or []:
        pid = p["post_id"]
        try:
            content = read_json(d7 / "posts" / pid / "content.json")
        except FileNotFoundError:
            raise BlockedError(f"{pid}: Step 07 content.json missing")
        if content["content_status"] != "ready":
            continue
        try:
            fd = read_json(d6 / "posts" / pid / "format_decision.json")
        except FileNotFoundError:
            raise BlockedError(f"{pid}: Step 06 format_decision.json missing")
        if fd["format_decision_id"] != content["format_decision_id"]:
            raise BlockedError(f"{pid}: Step 07 content was written for another format decision")
        if content["publishing_format"] not in NO_MEDIA_FORMATS and not content.get("creative_briefs"):
            raise BlockedError(f"{pid}: Step 07 has no creative brief for a {content['publishing_format']} post")
        contents[pid], decisions[pid] = content, fd
    return report, contents, decisions


def text_targets(content: dict, asset_id: str) -> list[dict]:
    """Exact text Step 07 wrote for an asset, with the page / scene it must appear on."""
    out = []
    car = content.get("carousel")
    if car and car["asset_id"] == asset_id:
        for p in car["pages"]:
            items = [p["heading"], p["supporting_text"], *p.get("required_data", [])]
            out += [{"unit": str(p["page_number"]), "location": f"{asset_id}/page-{p['page_number']}", "text": t}
                    for t in items if t]
    for v in content.get("visual_assets") or []:
        if v["asset_id"] == asset_id:
            out += [{"unit": "1", "location": f"{asset_id}/{e['element_id']}", "text": e["text"]}
                    for e in v["text_elements"]]
    vid = content.get("video")
    if vid and vid["asset_id"] == asset_id:
        out += [{"unit": s["scene_id"], "location": f"{asset_id}/{s['scene_id']}", "text": s["on_screen_text"]}
                for s in vid["scenes"] if s.get("on_screen_text")]
    return out


def asset_view(content: dict, fd: dict, asset: dict) -> dict:
    aid = asset["asset_id"]
    brief = next((b for b in content["creative_briefs"] if b["asset_id"] == aid), None)
    vis = next((v for v in content.get("visual_assets") or [] if v["asset_id"] == aid), None)
    return {"asset_id": aid, "asset_type": asset["asset_type"], "purpose": asset["purpose"], "brief": brief,
            "visual": vis, "text_targets": text_targets(content, aid),
            "carousel": content["carousel"] if (content.get("carousel") or {}).get("asset_id") == aid else None,
            "video": content["video"] if (content.get("video") or {}).get("asset_id") == aid else None}


# --------------------------------------------------------------------------- prepare
def prepare(run_dir: Path, cfg: dict, *, runs_dir: Path = DEFAULT_RUNS_DIR, rerun: bool = False, now: datetime | None = None) -> dict:
    step_dir = step_data_dir(run_dir, STEP)
    report07, contents, decisions = load_step07(run_dir)
    if (step_dir / "asset_generation_context.json").exists():
        if not rerun:
            raise FileExistsError("Step 08 was already prepared; pass --rerun to supersede it")
        archive(step_dir, PREPARE_FILES + PRODUCE_FILES + FINALIZE_FILES + ("posts",), "prepare")
    now = now or utcnow()
    with attach_log(step_dir / "execution.log", "assets"):
        update_step_status(run_dir, STEP, "running", stage="prepare")
        caps = capabilities(cfg)
        posts, views, no_media = [], [], []
        not_processed = [{"post_id": p["post_id"], "reason": f"Step 07 did not write it: {p.get('blocked_reason')}"}
                         for p in report07.get("posts") or [] if p["post_id"] not in contents]
        not_processed += [{"post_id": n["post_id"], "reason": "Step 07 did not process it: " + n.get("reason", "")}
                          for n in report07.get("not_processed") or []]
        for pid in sorted(contents):
            c, fd = contents[pid], decisions[pid]
            base = {"post_id": pid, "event_id": c["event_id"], "topic_id": c["topic_id"],
                    "strategy_id": c["strategy_id"], "format_decision_id": c["format_decision_id"],
                    "content_id": c["content_id"], "publishing_format": c["publishing_format"],
                    "persistence": c["persistence"]}
            if c["publishing_format"] in NO_MEDIA_FORMATS:
                no_media.append({**base, "reason": f"{c['publishing_format']} posts need no custom media"})
                continue
            posts.append(base)
            views.append({**base, "selected_format": c["selected_format"],
                          "creative_asset_subtype": c["creative_asset_subtype"],
                          "content_title": c.get("content_title"),
                          "assets": [asset_view(c, fd, a) for a in c["required_assets"]],
                          "required_brand_assets": c.get("required_brand_assets") or [],
                          "required_source_assets": fd.get("required_source_assets") or [],
                          "synthetic_imagery": fd["synthetic_imagery"],
                          "generation_route": fd["generation_approach"],
                          "suggested_duration_range": fd.get("suggested_duration_range"),
                          "suggested_document_page_count": fd.get("suggested_document_page_count"),
                          "factual_constraints": fd.get("factual_constraints") or [],
                          "accessibility_requirements": fd.get("accessibility_requirements") or [],
                          "excluded_claims": c.get("excluded_claims") or [],
                          "required_attributions": c.get("required_attributions") or [],
                          "fallback_format": fd.get("fallback_format"),
                          "fallback_requirements": c.get("fallback_requirements"),
                          "outstanding_validation_requirements": c.get("outstanding_validation_requirements") or [],
                          "ai_image_limit": cfg["limits"]["max_images_per_post"].get(c["publishing_format"], 0)})
        head = {"schema_version": SCHEMA_VERSION, "run_id": run_dir.name, "generated_at": iso(now)}
        context = {**head, "capabilities": caps, "limits": cfg["limits"],
                   "approaches": cfg["policy"]["approaches"],
                   "conventions": {
                       "generation": "Claude writes one prompt per image (per image asset or document page) and "
                                     "generates it through codex-imagegen (the user's ChatGPT account)",
                       "video": "motion design: Claude writes a HyperFrames composition per video "
                                "(posts/<post>/compositions/<asset_id>/, one id=\"scene-NN\" element per Step 07 "
                                "scene) animating kinetic type, shapes, charts, approved logos and optional "
                                "pictures (free web photos or Codex-generated layers), a local music bed and sound effects, "
                                "a voiceover when the story needs one, and the creator end card (video-media)",
                       "design": "the prompt carries the topic, facts and exact wording; the image model decides "
                                 "the palette, typography, composition and illustration style",
                       "quality_assurance": "Step 09 checks the generated media"},
                   "posts": views, "no_media_required": no_media, "not_processed": not_processed}
        errors = validate_document(context, "asset_generation_context", SCHEMA)
        if errors:
            raise RuntimeError(f"asset_generation_context.json does not match its schema: {errors[0]}")
        finished = utcnow()
        state = {**head, "step": STEP, "previous_step_files": previous_step_hashes(run_dir), "posts": posts,
                 "no_media_required": no_media, "not_processed": not_processed,
                 "phases": {"prepare": {"started_at": iso(now), "finished_at": iso(finished),
                                        "duration_seconds": round((finished - now).total_seconds(), 1)}}}
        write_json(step_dir / "asset_generation_context.json", context)
        write_json(step_dir / "execution_state.json", state)
        status = "prepared" if posts else ("no_media_required" if no_media else "no_work")
        if not posts:
            write_step_report(run_dir, state, outcome=status, posts_out=[], warnings=[], checks=[], now=finished)
        update_step_status(run_dir, STEP, status, posts=len(posts), no_media=len(no_media))
        return {"run_id": run_dir.name, "status": status,
                "posts": [{k: p[k] for k in ("post_id", "topic_id", "content_id", "publishing_format")} for p in posts],
                "no_media_required": no_media, "not_processed": not_processed,
                "capabilities": {"ffmpeg": caps["ffmpeg"]["available"],
                                 "image_generation": caps["image_generation"]["method"]},
                "step_dir": str(step_dir)}


# --------------------------------------------------------------------------- plan validation


def load_brand_assets(post_dir: Path) -> dict:
    """posts/<post>/brand_assets/brand_assets.json: {brand_id: record}; empty before `logos` runs."""
    f = post_dir / "brand_assets" / "brand_assets.json"
    return {r["brand_id"]: r for r in read_json(f)["brands"]} if f.is_file() else {}


def logo_errors(pp: dict, c: dict, brands: dict, cfg: dict) -> list[str]:
    """Every brand logo the Step 07 content requires is used, and only approved authentic logos are used."""
    errs, pid = [], pp["post_id"]
    size = cfg["brand_logos"]["overlay_size"]
    used = set()
    for a in pp["assets"]:
        for bid in a["render"].get("logos") or []:
            used.add(bid)
            b = brands.get(bid)
            if not b or b["status"] != "retrieved":
                errs.append(f"{a['asset_id']}: logo {bid} was not retrieved; run logos --brands first")
            elif not b.get("approved"):
                errs.append(f"{a['asset_id']}: logo {bid} is not approved; open contact_sheet.png, then "
                            f"run logos --approve {pid}:{bid}")
        for img in a["images"]:
            for lg in img.get("logos") or []:
                b, where = brands.get(lg["brand_id"]), f"{a['asset_id']}/{img['image_id']}"
                used.add(lg["brand_id"])
                if not b or b["status"] != "retrieved":
                    errs.append(f"{where}: logo {lg['brand_id']} was not retrieved; run logos --brands first")
                elif not b.get("approved"):
                    errs.append(f"{where}: logo {lg['brand_id']} is not approved; open contact_sheet.png, then "
                                f"run logos --approve {pid}:{lg['brand_id']}")
                if lg["mode"] == "overlay":
                    if a["render"]["kind"] != "image":
                        errs.append(f"{where}: an overlay logo goes on an image; use mode reference for pages/scenes")
                    if not lg.get("position"):
                        errs.append(f"{where}: an overlay logo needs a position")
                    if not size["min"] <= float(lg.get("size") or size["default"]) <= size["max"]:
                        errs.append(f"{where}: logo size must be {size['min']}-{size['max']} of the image width")
    names = {brand_logos._norm(b["name"]): bid for bid, b in brands.items()}
    for req in c.get("required_brand_assets") or []:
        if "logo" not in req["asset_type"].lower():
            continue
        bid = names.get(brand_logos._norm(req["brand"]))
        if bid is None:
            errs.append(f"{pid}: Step 07 requires the {req['brand']} logo; run logos --brands with it first")
        elif brands[bid]["status"] == "retrieved" and bid not in used:
            errs.append(f"{pid}: the {req['brand']} logo was retrieved but no image uses it (images[].logos)")
    return errs


def video_plan_errors(a: dict, c: dict, post_dir: Path | None, cfg: dict) -> list[str]:
    """A video names its HyperFrames composition, a LinkedIn size and its music; the composition has one
    id="scene-NN" element per Step 07 scene (checked once the post folder is known)."""
    aid, r, v = a["asset_id"], a["render"], cfg["video"]
    errs = [f"{aid}: video render needs {k}" for k in ("engine", "composition", "size") if not r.get(k)]
    if r.get("size") and r["size"] not in v["sizes"]:
        errs.append(f"{aid}: size {r['size']} is not one of {v['sizes']}")
    if r.get("composition") and r["composition"] != f"compositions/{aid}":
        errs.append(f"{aid}: the composition folder is compositions/{aid} (video-media writes its media there)")
    if (r.get("music") or {}).get("mood") not in [None, *v["music_moods"]]:
        errs.append(f"{aid}: music mood must be one of {v['music_moods']}")
    if r.get("composition") and post_dir is not None:
        scenes = [s["scene_id"] for s in (c.get("video") or {}).get("scenes") or []]
        errs += [f"{aid}: {e}" for e in video.composition_problems(post_dir / r["composition"], scenes)]
    return errs


def design_shape(spec: dict) -> tuple[str, ...]:
    """The design of a code-drawn infographic: its look, then its section layouts in reading order."""
    return (str(spec.get("look") or "plain"),) + tuple(str(sec.get("layout", "")) for sec in spec.get("sections") or [])


def recent_design_shapes(step_dir: Path | None, runs: int = 2) -> dict[tuple[str, ...], str]:
    """Designs of the code-drawn infographics in the last `runs` earlier runs (steps/08 section 4b: the
    design changes with every story). Maps each shape to the run that used it."""
    if step_dir is None:
        return {}
    run_dir = step_dir.parent.parent
    found: dict[str, list[tuple[float, tuple[str, ...]]]] = {}
    for f in run_dir.parent.glob("*/step-08/data/posts/*/prompts/*.spec.json"):
        run = f.parts[-7]
        if run == run_dir.name:
            continue
        try:
            spec = json.loads(f.read_text())
        except (OSError, ValueError):
            continue
        found.setdefault(run, []).append((f.stat().st_mtime, design_shape(spec)))
    latest = sorted(found, key=lambda r: max(t for t, _ in found[r]), reverse=True)[:runs]
    return {shape: r for r in latest for _, shape in found[r]}


def plan_errors(plan: dict, state: dict, contents: dict, decisions: dict, cfg: dict,
                brand_assets: dict | None = None, step_dir: Path | None = None) -> list[str]:
    errs = [f"schema: {e}" for e in validate_document(plan, "generation_plan", SCHEMA)]
    if errs:
        return errs
    if plan["run_id"] != state["run_id"]:
        errs.append(f"plan is for run {plan['run_id']}, not {state['run_id']}")
    expected = {p["post_id"] for p in state["posts"]}
    got = [p["post_id"] for p in plan["posts"]]
    if sorted(got) != sorted(expected):
        errs.append(f"plan covers {sorted(got)}; prepared posts are {sorted(expected)}")
    min_chars = int(cfg["generation"]["min_prompt_chars"])
    recent = recent_design_shapes(step_dir)
    canvases: dict[str, str] = {}                 # background canvas -> the image that used it in this run
    for pp in plan["posts"]:
        pid = pp["post_id"]
        if pid not in contents:
            continue
        c, fd = contents[pid], decisions[pid]
        pub = c["publishing_format"]
        post_dir = step_dir / "posts" / pid if step_dir else None
        errs += logo_errors(pp, c, (brand_assets or {}).get(pid) or {}, cfg)
        if pp["content_id"] != c["content_id"]:
            errs.append(f"{pid}: content_id {pp['content_id']} is not the Step 07 content {c['content_id']}")
        required = [a["asset_id"] for a in c["required_assets"]]
        planned = [a["asset_id"] for a in pp["assets"] if not a.get("variant_of")]
        if planned != required:
            errs.append(f"{pid}: assets {planned} must be the Step 07 required assets {required}, in order")
        for a in pp["assets"]:
            if a.get("variant_of"):
                if a["variant_of"] not in required or a["asset_id"] in required:
                    errs.append(f"{a['asset_id']}: variant_of must name a Step 07 required asset, under a new asset_id")
                if len(a.get("variant_reason") or "") < 20:
                    errs.append(f"{a['asset_id']}: a variant records why the user asked for it (variant_reason)")
                if (a["render"]["kind"], a["render"]["file_format"]) not in (("image", "png"), ("image", "jpeg")):
                    errs.append(f"{a['asset_id']}: a variant is a single image (png or jpeg)")
        synthetic_ok = bool(fd["synthetic_imagery"]["used"])
        if c["selected_format"] == "infographic":
            errs += [f"{a['asset_id']}: an infographic post's image assets are marked \"infographic\": true"
                     for a in pp["assets"] if a["render"]["kind"] == "image" and not a.get("infographic")]
        n_img = sum(len(a["images"]) for a in pp["assets"])
        limit = cfg["limits"]["max_images_per_post"].get(pub, 0) \
            + sum(1 for a in pp["assets"] if a.get("variant_of"))   # a user-requested variant adds one more (config)
        if n_img > limit:
            errs.append(f"{pid}: {n_img} images planned; the limit for {pub} posts is {limit}")
        ids = [i["image_id"] for a in pp["assets"] for i in a["images"]]
        if len(ids) != len(set(ids)):
            errs.append(f"{pid}: image_id values must be unique")
        for a in pp["assets"]:
            aid, r = a["asset_id"], a["render"]
            kind, formats = RENDER_KIND[pub]
            if not a.get("variant_of") and (r["kind"], r["file_format"] in formats) != (kind, True):
                errs.append(f"{aid}: a {pub} post needs a {kind} render as {'/'.join(formats)}")
            if (a["approach"] == "motion_graphics") != (kind == "video"):
                errs.append(f"{aid}: a video is motion_graphics (a HyperFrames composition); images and pages are "
                            "ai_generated")
            # generated imagery must be approved by Step 06 or by the user
            if a["images"] and not (synthetic_ok or a.get("user_allows_synthetic_imagery")):
                errs.append(f"{aid}: Step 06 did not approve synthetic imagery; every Step 08 visual is "
                            "generated, so record the user's approval (user_allows_synthetic_imagery) or rerun Step 06")
            n, kind = len(a["images"]), r["kind"]
            if a.get("infographic"):
                lo = int(cfg["candidates"]["min_per_infographic"])
                dirs = [(i.get("direction") or "").strip().lower() for i in a["images"]]
                if kind != "image" or n < lo:
                    errs.append(f"{aid}: an infographic is an image with at least {lo} candidate designs "
                                f"({n} planned) that are compared before one is selected")
                if not all(dirs) or len(set(dirs)) != len(dirs):
                    errs.append(f"{aid}: every infographic candidate needs its own, different visual direction")
            elif kind == "image" and pub != "multi_image" and n != 1:
                errs.append(f"{aid}: an image asset is exactly one generated image ({n} planned)")
            if kind == "image" and r["file_format"] not in ("png", "jpeg"):
                errs.append(f"{aid}: an image is png or jpeg")
            if kind == "document":
                pages = len((c.get("carousel") or {}).get("pages") or []) if not a.get("variant_of") else r.get("pages")
                if r.get("pages") != pages or n != pages:
                    errs.append(f"{aid}: a document is one generated image per page: Step 07 wrote {pages} pages; "
                                f"render.pages is {r.get('pages')} and {n} images are planned")
            if kind == "video":
                errs += video_plan_errors(a, c, post_dir, cfg)
            shapes = [design_shape(i["code_spec"]) for i in a["images"] if i.get("code_spec")]
            if len(set(shapes)) != len(shapes):
                errs.append(f"{aid}: two code-drawn candidates use the same look and structure; give each its own template "
                            "(steps/08 section 4b, Structure)")
            for shape in dict.fromkeys(shapes):
                if shape in recent:
                    errs.append(f"{aid}: the design {shape[0]}: {' → '.join(shape[1:])} repeats run {recent[shape]}; "
                                "pick another look or format for this story (steps/08 section 4b, Structure)")
            for img in a["images"]:
                cv = (img.get("code_spec") or {}).get("canvas")
                if cv and cv != "plain" and not a.get("variant_of"):
                    if cv in canvases and canvases[cv].split("/")[0] != aid:
                        errs.append(f"{aid}/{img['image_id']}: canvas {cv} is already the background of {canvases[cv]}; "
                                    "give each infographic in a run its own canvas (steps/08 section 4b, Canvas)")
                    canvases.setdefault(cv, f"{aid}/{img['image_id']}")
                if img.get("code_spec") and (kind != "image" or img["aspect_ratio"] != "4:5"):
                    errs.append(f"{aid}/{img['image_id']}: the code renderer (code_spec) draws 4:5 image posts only")
                if img.get("code_spec") and not (img["code_spec"].get("headline") and img["code_spec"].get("sections")):
                    errs.append(f"{aid}/{img['image_id']}: a code_spec needs a headline and sections")
                if len(img["prompt"].strip()) < min_chars:
                    errs.append(f"{aid}/{img['image_id']}: write the complete prompt (format, topic, every fact with its "
                                f"exact wording, sources), at least {min_chars} characters")
                if pub == "video" and img.get("scene_id") not in {s["scene_id"] for s in c["video"]["scenes"]} | {None}:
                    errs.append(f"{aid}/{img['image_id']}: scene_id {img.get('scene_id')} is not a Step 07 scene")
    return errs


# --------------------------------------------------------------------------- produce
def _save_as(src: Path, out: Path, fmt: str) -> Path:
    """Put a generated image in the requested container (PNG or JPEG). No pixel is drawn."""
    if fmt == "jpeg" and src.suffix.lower() in (".jpg", ".jpeg"):
        shutil.copyfile(src, out)
    else:
        with Image.open(src) as im:
            im.convert("RGB").save(out, "PNG" if fmt == "png" else "JPEG", quality=95)
    return out


def scene_timing(c: dict) -> tuple[list[float], float]:
    """Step 07 scene start times and the total length the composition must have."""
    starts, t = [], 0.0
    for sc in c["video"]["scenes"]:
        starts.append(round(t, 3))
        t += float(sc["duration_seconds"])
    return starts, round(t, 3)


def render_video(a: dict, c: dict, fd: dict, files: dict[str, Path], post_dir: Path, cfg: dict, res: dict) -> None:
    """Stage the media into the composition, lint it and render it with HyperFrames, then check the MP4 against
    Step 07's timing, the voiceover and end card from video-media, and Step 06's duration range, and extract the
    review frames."""
    aid, r, v = a["asset_id"], a["render"], cfg["video"]
    ff = cfg["renderers"]["ffmpeg"]
    rd, pv = post_dir / "rendered_assets", post_dir / "previews"
    comp = post_dir / r["composition"]
    scenes = [sc["scene_id"] for sc in c["video"]["scenes"]]
    problems = video.composition_problems(comp, scenes)
    if problems:
        res["errors"] += problems
        return
    starts, content_total = scene_timing(c)
    try:
        media = read_json(comp / video_media.MEDIA_FILE)
    except FileNotFoundError:
        res["errors"].append(f"{aid}: run video-media for this video first (voiceover decision, pictures, end card)")
        return
    if abs(media["content_seconds"] - content_total) > 0.01 or media.get("size") != r["size"]:
        res["errors"].append(f"{aid}: media.json was made for {media['content_seconds']} s at {media.get('size')}; "
                             f"Step 07 now adds up to {content_total} s at {r['size']}: rerun video-media")
        return
    ec = media["end_card"]
    total = round(content_total + ec["seconds"], 3)
    if not end_card.mounted(comp):
        res["errors"].append(f"{aid}: index.html must mount the end card as its last clip: {ec['host_html']}")
    refs = video.referenced_assets(comp)
    vo = media["voiceover"]
    if vo["use"] and "audio/voice.wav" not in refs:
        res["errors"].append(f"{aid}: video-media made a voiceover; add <audio id=\"voice\" "
                             "src=\"assets/audio/voice.wav\" data-start=\"0\"> to index.html")
    unused = [ph["photo_id"] for ph in media["photos"] if ph["file"].removeprefix("assets/") not in refs]
    if unused:
        res["errors"].append(f"{aid}: every downloaded photo must appear in its scene (.k-backdrop or .k-photo); "
                             f"not used: {', '.join(unused)}")
    if res["errors"]:
        return
    music = None
    if r.get("music"):
        music = video.music_bed(rd / f"{aid}-music.wav", total, mood=r["music"]["mood"], bpm=r["music"]["bpm"],
                                ffmpeg=ff["binary"])
    logos = {b: post_dir / "brand_assets" / f"{b}.png" for b in r.get("logos") or []}
    missing = video.stage_media(comp, images=files, logos=logos, sfx_library=sfx_library(cfg), music=music)
    if music:
        music.unlink()
    if missing:
        res["errors"].append("the composition references media that does not exist: " + ", ".join(
            f"assets/{m}" for m in missing))
        return
    hf = video.HyperFrames(v)
    lint = hf.check(comp)
    res["warnings"] += [f"hyperframes check: {w}" for w in lint["warnings"]]
    if lint["errors"]:
        res["errors"] += [f"hyperframes check: {e}" for e in lint["errors"]]
        return
    mp4 = rd / f"{aid}.mp4"
    hf.render(comp, mp4)
    res["outputs"].append(mp4.relative_to(post_dir).as_posix())
    p = media_probe(mp4, ff["ffprobe"])
    review = [round(st + float(sc["duration_seconds"]) * 0.6, 2) for st, sc in zip(starts, c["video"]["scenes"])]
    end_frame = round(content_total + end_card.CLICK_AT + 0.7, 2)
    res["video"] = {"engine": v["engine"], "package": v["package"], "composition": r["composition"], "probe": p,
                    "expected_duration_seconds": total, "content_seconds": content_total,
                    "scene_starts": starts, "review_times": review + [end_frame], "music": r.get("music"),
                    "logos": sorted(logos), "voiceover": {k: vo[k] for k in ("use", "reason")},
                    "captions": vo.get("captions") or [], "photos": media["photos"],
                    "end_card": {"start": content_total, "seconds": ec["seconds"]},
                    "fonts": video.fonts_used(comp)}
    if abs(p["duration_seconds"] - total) > float(v["duration_tolerance_seconds"]):
        res["errors"].append(f"video lasts {p['duration_seconds']} s; Step 07's scenes ({content_total} s) plus the "
                             f"end card ({ec['seconds']} s) make {total} s (set the root data-duration to match)")
    if f"{p['width']}x{p['height']}" != r["size"]:
        res["errors"].append(f"video is {p['width']}x{p['height']}; the plan asks for {r['size']}")
    if (r.get("music") or vo["use"]) and not p["audio_streams"]:
        res["errors"].append("the video should have sound (music or voiceover) but the MP4 has no audio track")
    still, _ = video.still_stretches(mp4, content_total, ffmpeg=ff["binary"])
    res["video"]["still_stretches"] = still
    for a, b in still:                       # steps/08 4a: nothing stands still for more than about 2 s
        res["errors"].append(f"the picture stands still from {a} s to {b} s: give that stretch motion (the next "
                             "element building, a camera push, a counter, a diagram drawing; motion kit, steps/08 4a)")
    rng = fd.get("suggested_duration_range") or {}
    lo, hi = rng.get("min_seconds"), rng.get("max_seconds")
    if lo is not None and hi is not None and not lo <= content_total <= hi:
        res["errors"].append(f"content lasts {content_total} s (without the end card), outside Step 06's {lo}-{hi} s")
    sheet = video.contact_sheet(mp4, pv / f"{aid}-contact-sheet.png", 1.0, int(v["contact_sheet_columns"]),
                                ffmpeg=ff["binary"], ffprobe=ff["ffprobe"])
    res["previews"].append(sheet.relative_to(post_dir).as_posix())
    for sid, t in zip(scenes + ["end-card"], review + [end_frame]):
        f = video.frame_at(mp4, t, pv / f"{aid}-{sid}.png", ffmpeg=ff["binary"])
        res["previews"].append(f.relative_to(post_dir).as_posix())


def recent_video_styles(run_dir: Path | None, count: int = 2) -> list[str]:
    """Styles of the last `count` videos made in earlier runs, newest first (steps/08 4a: never the same style
    three videos in a row)."""
    if run_dir is None:
        return []
    found = []
    for f in run_dir.parent.glob(f"*/step-08/data/posts/*/compositions/*/{video_media.MEDIA_FILE}"):
        if f.parts[-8] == run_dir.name:
            continue
        try:
            m = json.loads(f.read_text())
        except (OSError, ValueError):
            continue
        if m.get("style"):
            found.append((m.get("made_at") or "", m["style"]))
    return [s for _, s in sorted(found, reverse=True)[:count]]


def video_media_errors(spec: dict, contents: dict, cfg: dict, recent: list[str] | None = None) -> list[str]:
    errs, seen = [], set()
    if not isinstance(spec.get("videos"), list) or not spec["videos"]:
        return ["the media file needs a non-empty \"videos\" list"]
    for vd in spec["videos"]:
        pid, aid = vd.get("post_id"), vd.get("asset_id")
        c = contents.get(pid)
        if not c or c["publishing_format"] != "video" or (c.get("video") or {}).get("asset_id") != aid:
            errs.append(f"{pid}/{aid}: not a Step 07 video asset")
            continue
        seen.add(pid)
        if vd.get("size") not in cfg["video"]["sizes"]:
            errs.append(f"{aid}: size must be one of {cfg['video']['sizes']}")
        vo = vd.get("voiceover") or {}
        if not isinstance(vo.get("use"), bool) or len((vo.get("reason") or "").strip()) < 20:
            errs.append(f"{aid}: voiceover needs use (true/false) and the reason for this story (20+ characters)")
        if vo.get("use") and not any((s.get("narration") or "").strip() for s in c["video"]["scenes"]):
            errs.append(f"{aid}: a voiceover needs Step 07 narration in the scenes")
        photos = vd.get("photos") or []
        pc = cfg["video"]["photos"]
        if vd.get("style") not in cfg["video"]["styles"]:
            errs.append(f"{aid}: style must be one of {cfg['video']['styles']} (Step 08 4a)")
        if len((vd.get("style_reason") or "").strip()) < 20:
            errs.append(f"{aid}: style_reason must say why this style fits this story best (20+ characters, Step 08 4a)")
        if recent and len(recent) >= 2 and all(s == vd.get("style") for s in recent[:2]):
            errs.append(f"{aid}: the last two videos were already {vd.get('style')}; pick the next best-fitting style "
                        "(never the same style three videos in a row)")
        if len(photos) > int(pc["max_per_video"]):
            errs.append(f"{aid}: at most {pc['max_per_video']} pictures per video")
        scene_ids = {s["scene_id"] for s in c["video"]["scenes"]}
        # real photos are what keep a video from looking machine-made (the creator, 2026-12-04): every video shows
        # several, spread over at least half of its scenes
        need = min(int(pc["min_per_video"]), len(scene_ids))
        covered = {ph.get("scene_id") for ph in photos} & scene_ids
        if vd.get("style") == "photo" and (len(photos) < need or len(covered) * 2 < len(scene_ids)):
            errs.append(f"{aid}: plan at least {need} real photos (free-to-use web or press photos), in at least half "
                        f"of the {len(scene_ids)} scenes; this plan has {len(photos)} in {len(covered)} scene(s)")
        ids = [ph.get("photo_id") for ph in photos]
        if len(ids) != len(set(ids)) or not all(re.fullmatch(r"[a-z0-9][a-z0-9-]{0,40}", i or "") for i in ids):
            errs.append(f"{aid}: photo_id values are unique, lowercase letters, digits and dashes")
        for ph in photos:
            if ph.get("scene_id") not in scene_ids:
                errs.append(f"{aid}/{ph.get('photo_id')}: scene_id {ph.get('scene_id')} is not a Step 07 scene")
            if not (ph.get("url") or "").startswith("https://") or len((ph.get("purpose") or "").strip()) < 10:
                errs.append(f"{aid}/{ph.get('photo_id')}: needs an https url and its purpose in the scene")
    missing = [pid for pid, c in contents.items() if c["publishing_format"] == "video" and pid not in seen]
    errs += [f"{pid}: the video has no entry in the media file" for pid in missing]
    return errs


def make_video_media(run_dir: Path, spec: dict, cfg: dict, creator: dict) -> dict:
    """Voiceover, pictures and end card for every video, written into its composition folder with media.json."""
    step_dir, _ = _load_produce_state(run_dir)
    _, contents, _ = load_step07(run_dir)
    errs = video_media_errors(spec, contents, cfg, recent_video_styles(run_dir))
    if errs:
        raise PlanError(errs)
    out = []
    with attach_log(step_dir / "execution.log", "assets"):
        for vd in spec["videos"]:
            c, aid = contents[vd["post_id"]], vd["asset_id"]
            comp = step_dir / "posts" / vd["post_id"] / "compositions" / aid
            starts, total = scene_timing(c)
            vo = {"use": vd["voiceover"]["use"], "reason": vd["voiceover"]["reason"].strip()}
            voice_file = comp / "assets" / "audio" / "voice.wav"
            voice_file.unlink(missing_ok=True)
            try:
                if vo["use"]:
                    scenes = [{"scene_id": sc["scene_id"], "start": st, "duration": float(sc["duration_seconds"]),
                               "text": sc.get("narration") or ""} for st, sc in zip(starts, c["video"]["scenes"])]
                    r = video_media.speak(scenes, voice_file, cfg)
                    vo |= {"file": "assets/audio/voice.wav", "voice": r["voice"], "segments": r["segments"],
                           "captions": r["captions"]}
                    log.info("%s: voiceover %.1f s, %d caption chunks", aid, r["seconds"], len(r["captions"]))
                photos = []
                shutil.rmtree(comp / "assets" / "photos", ignore_errors=True)
                for ph in vd.get("photos") or []:
                    rel = f"assets/photos/{ph['photo_id']}.jpg"
                    dims = video_media.fetch_photo(ph["url"], comp / rel, cfg)
                    photos.append({**{k: ph[k] for k in ("photo_id", "url", "scene_id", "purpose")}, "file": rel,
                                   **dims})
                ec = video_media.stage_end_card(comp, vd["size"], cfg, creator)
            except video_media.MediaError as e:
                raise PlanError([f"{aid}: {e}"])
            w, h = (int(x) for x in vd["size"].split("x"))
            ec["host_html"] = end_card.host_html(total, ec["seconds"], w, h)
            media = {"asset_id": aid, "size": vd["size"], "content_seconds": total,
                     "total_seconds": round(total + ec["seconds"], 3), "scene_starts": starts, "style": vd["style"],
                     "style_reason": vd["style_reason"].strip(), "voiceover": vo,
                     "photos": photos, "end_card": ec, "made_at": iso(utcnow())}
            write_json(comp / video_media.MEDIA_FILE, media)
            out.append({"post_id": vd["post_id"], "asset_id": aid,
                        "media": (comp / video_media.MEDIA_FILE).relative_to(run_dir).as_posix(),
                        "voiceover": vo["use"], "captions": len(vo.get("captions") or []),
                        "photos": [p["file"] for p in photos], "root_data_duration": media["total_seconds"],
                        "end_card_host": ec["host_html"]})
    return {"run_id": run_dir.name, "status": "prepared", "videos": out}


def assemble_asset(a: dict, c: dict, fd: dict, ai: dict, post_dir: Path, cfg: dict) -> dict:
    """Turn an asset into its publishing file: the generated image itself, a PDF of the generated page images, or
    the MP4 rendered from Claude's HyperFrames composition. For images and pages code only packs; every pixel comes
    from the model, except approved logos and the fixed creator footer below infographics (brand_footer.py)."""
    aid, r = a["asset_id"], a["render"]
    rd, pv = post_dir / "rendered_assets", post_dir / "previews"
    files = {i["image_id"]: post_dir / "generated_images" / ai[i["image_id"]]["file"] for i in a["images"]}
    srcs = list(files.values())
    res = {"outputs": [], "previews": [], "errors": [],
           "warnings": ["text inside the images is drawn by the image model and is not machine-checked; "
                        "Step 09 must read it"]}
    if r["kind"] == "image":
        ext = "jpg" if r["file_format"] == "jpeg" else "png"
        footer = a.get("infographic") and cfg["footer"].get("apply_to_infographics")
        size = cfg["brand_logos"]["overlay_size"]["default"]
        for k, img in enumerate(a["images"], start=1):
            src = files[img["image_id"]]
            raw = src.relative_to(post_dir).as_posix()
            dest = rd / f"{aid if len(srcs) == 1 else f'{aid}-{k:02d}'}.{ext}"
            overlays = [{**lg, "size": lg.get("size") or size, "chip": lg.get("chip", True)}
                        for lg in img.get("logos") or [] if lg["mode"] == "overlay"]
            body = src
            if overlays:    # exact authentic logos composited by code; the model never redraws them
                body = rd / f"{dest.stem}-logos.png"
                done = brand_logos.overlay_logos(src, body, overlays, post_dir / "brand_assets")
                res.setdefault("logos", []).append({"source": raw, "logo_dir": "brand_assets",
                                                    "overlays": overlays, **done})
            else:
                res.setdefault("logos", []).append(None)
            if footer:      # the fixed creator footer below the generated image; the model never draws it
                res.setdefault("footer", []).append({**add_footer(body, dest, cfg["footer"], r["file_format"]),
                                                     "source": raw})
                out = dest
            else:
                out = _save_as(body, dest, r["file_format"])
            shutil.copyfile(out, pv / out.name)
            res["outputs"].append(out.relative_to(post_dir).as_posix())
            res["previews"].append(f"previews/{out.name}")
    elif r["kind"] == "document":
        pages = [Image.open(s).convert("RGB") for s in srcs]
        if len({p.size for p in pages}) > 1:
            res["errors"].append("page images differ in size: " + ", ".join(f"{p.width}x{p.height}" for p in pages))
        pdf = rd / f"{aid}.pdf"
        pages[0].save(pdf, "PDF", save_all=True, append_images=pages[1:], resolution=72.0)
        for k, src in enumerate(srcs, start=1):
            shutil.copyfile(src, pv / f"{aid}-page-{k}{src.suffix}")
            res["previews"].append(f"previews/{aid}-page-{k}{src.suffix}")
        res["outputs"].append(pdf.relative_to(post_dir).as_posix())
        res["pdf"] = {"pages": len(pages)}
    else:
        res["warnings"] = ["on-screen text is typeset by the composition; Step 09 reads the review frames"]
        render_video(a, c, fd, files, post_dir, cfg, res)
    for o in res["outputs"]:
        if not o.endswith(".srt"):
            try:
                res.setdefault("files", {})[o] = inspect_file(post_dir / o, cfg["renderers"]["ffmpeg"]["ffprobe"])
            except MediaError as e:
                res["errors"].append(str(e))
    return res


def write_prompts(pp: dict, post_dir: Path, cfg: dict) -> list[dict]:
    """One text file per image holding the prompt that is sent to the image generator."""
    (post_dir / "prompts").mkdir(parents=True, exist_ok=True)
    out = []
    for a in pp["assets"]:
        for img in a["images"]:
            rec = {"image_id": img["image_id"], "asset_id": a["asset_id"], "scene_id": img.get("scene_id"),
                   "purpose": img["purpose"], "tool": cfg["generation"]["tool"],
                   "aspect_ratio": img["aspect_ratio"], "prompt": img["prompt"]}
            write_json(post_dir / "prompts" / f"{img['image_id']}.json", rec)
            (post_dir / "prompts" / f"{img['image_id']}.txt").write_text(img["prompt"].strip() + "\n", encoding="utf-8")
            out.append(rec)
    return out


def _check_image(path: Path, img: dict, cfg: dict) -> list[str]:
    errs = []
    try:
        with Image.open(path) as im:
            im.verify()
        with Image.open(path) as im:
            w, h = im.size
    except Exception as e:  # noqa: BLE001 - any decoder failure means the file is unusable
        return [f"{path.name} is not a readable image ({e.__class__.__name__})"]
    g = cfg["generation"]
    if min(w, h) < int(g["min_side_pixels"]):
        errs.append(f"{path.name} is {w}x{h}; the shorter side must be at least {g['min_side_pixels']} px")
    aw, ah = (int(x) for x in img["aspect_ratio"].split(":"))
    if abs(w / h - aw / ah) > float(g["aspect_tolerance"]) * (aw / ah):
        errs.append(f"{path.name} is {w}x{h}, not the planned {img['aspect_ratio']} aspect ratio")
    return errs


def imagegen_script(cfg: dict) -> Path:
    """The installed codex-imagegen plugin script (newest version), or the path in the configured env variable."""
    g = cfg["generation"]
    override = os.environ.get(g["script_env"])
    found = [Path(override)] if override else [Path(x) for x in sorted(glob.glob(os.path.expanduser(g["script_glob"])))]
    if not found or not found[-1].is_file():
        raise BlockedError("codex-imagegen is not installed: install the plugin or set "
                           f"{g['script_env']} to its scripts/imagegen.mjs")
    return found[-1]


def _json_file(p: Path) -> dict:
    try:
        return json.loads(p.read_text())
    except (OSError, json.JSONDecodeError):
        return {}


def prerequisites(cfg: dict) -> dict:
    """Verify, without changing anything, that Claude can generate images: Node, the Codex CLI, its ChatGPT sign-in,
    and the codex-imagegen plugin installed and enabled in Claude Code. Each failed check carries its fix."""
    g = cfg["generation"]
    plugin, claude = g["plugin_id"], Path(os.path.expanduser("~/.claude"))
    checks = []

    def add(name, ok, detail, fix=None):
        checks.append({"name": name, "ok": bool(ok), "detail": detail, "fix": None if ok else fix})

    add("node", shutil.which("node"), shutil.which("node") or "node not found",
        "install Node.js 18 or newer (https://nodejs.org), then rerun")
    installed = plugin in (_json_file(claude / "plugins" / "installed_plugins.json").get("plugins") or {})
    enabled = (_json_file(claude / "settings.json").get("enabledPlugins") or {}).get(plugin) is True
    add("plugin_installed", installed, plugin if installed else f"{plugin} is not installed",
        f"in Claude Code run: /plugin marketplace add {g['marketplace_url']}  then  /plugin install {plugin}  "
        "and restart Claude Code (or run /reload-plugins)")
    add("plugin_enabled", enabled, "enabled" if enabled else "not enabled in ~/.claude/settings.json",
        f"in Claude Code run: /plugin enable {plugin}  (or /plugin and enable it), then /reload-plugins")
    try:
        script = imagegen_script(cfg)
    except BlockedError as e:
        add("plugin_script", False, str(e), "reinstall the plugin: /plugin install " + plugin)
        return {"ready": False, "checks": checks}
    add("plugin_script", True, str(script))
    if not shutil.which("node"):
        return {"ready": False, "checks": checks}
    try:
        p = subprocess.run(["node", str(script), "--doctor"], capture_output=True, text=True, timeout=60)
        report = p.stdout
    except subprocess.TimeoutExpired:
        report = ""
    fields = dict(line.split(":", 1) for line in report.splitlines() if ":" in line)
    fields = {k.strip().lower(): v.strip() for k, v in fields.items()}
    codex = fields.get("codex", "")
    has_codex = bool(codex) and "not found" not in codex.lower()
    add("codex_cli", has_codex, f"{codex} {fields.get('version', '')}".strip() or "Codex CLI not found",
        "install it: npm install -g @openai/codex   (or set CODEX_BIN to the Codex binary)")
    login = fields.get("login", "")
    signed_in = "logged in" in login.lower() and "not" not in login.lower()
    add("codex_chatgpt_login", has_codex and signed_in and "chatgpt" in login.lower(),
        login or "sign-in status unknown",
        "run: codex login   and sign in with your ChatGPT account in the browser window it opens, then rerun")
    usable = fields.get("usable", "").lower().startswith("yes")
    add("image_generation_available", usable, fields.get("usable") or report.strip()[-200:] or "doctor gave no result",
        "run node <plugin>/scripts/imagegen.mjs --doctor and follow its hint")
    return {"ready": all(c["ok"] for c in checks), "checks": checks}


def video_prerequisites(cfg: dict) -> dict:
    """Video toolchain (no account, no API key): Node's npx runs the pinned HyperFrames CLI, ffmpeg/ffprobe
    synthesize music, probe and extract review frames, and the bundled sound-effect library is present."""
    v, ff = cfg["video"], cfg["renderers"]["ffmpeg"]
    checks = []

    def add(name, ok, detail, fix):
        checks.append({"name": name, "ok": bool(ok), "detail": detail, "fix": None if ok else fix})

    add("npx", shutil.which("npx"), shutil.which("npx") or "npx not found",
        "install Node.js 18 or newer (https://nodejs.org); HyperFrames runs through npx")
    add("ffmpeg", shutil.which(ff["binary"]) and shutil.which(ff["ffprobe"]),
        shutil.which(ff["binary"]) or "ffmpeg/ffprobe not found", "install ffmpeg (macOS: brew install ffmpeg)")
    add("hyperframes_package", bool(v.get("package")), v.get("package") or "video.package not set",
        "set video.package in config/asset-generation.yaml (pinned, e.g. hyperframes@0.10.4)")
    lib = sfx_library(cfg)
    add("sound_effects", lib and any(lib.glob("*.mp3")), str(lib) if lib else f"{v.get('sfx_library')} not found",
        "install the HyperFrames skills (media-use) so its bundled sound effects exist, or set video.sfx_library")
    ok, detail = video_media.voice_ready(cfg)
    voice = {"name": "voiceover", "ok": ok, "detail": detail,
             "fix": None if ok else "python3 scripts/setup.py install (needed only for videos with a voiceover)"}
    return {"ready": all(c["ok"] for c in checks), "checks": checks, "optional": [voice]}


def require_prerequisites(cfg: dict) -> dict:
    pre = prerequisites(cfg)
    if not pre["ready"]:
        bad = [c for c in pre["checks"] if not c["ok"]]
        raise BlockedError("image generation is not available: " + "; ".join(
            f"{c['name']}: {c['detail']} -> {c['fix']}" for c in bad))
    return pre


def run_codex(prompt_file: Path, out: Path, log_file: Path, cfg: dict, refs: tuple[Path, ...] = ()) -> dict:
    """Generate one image with the user's ChatGPT account through the codex-imagegen plugin (Codex CLI).
    Returns the script's JSON result: {"ok": true, "out", "width", "height", ...} or {"ok": false, "error"}."""
    t = int(cfg["generation"]["timeout_seconds"])
    cmd = ["node", str(imagegen_script(cfg)), "--prompt-file", str(prompt_file), "--out", str(out),
           "--log", str(log_file), "--timeout-sec", str(t)] + [x for r in refs for x in ("--image", str(r))]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=t + 60)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"no result after {t + 60} s"}
    lines = [x for x in p.stdout.strip().splitlines() if x.startswith("{")]
    try:
        return json.loads(lines[-1])
    except (IndexError, json.JSONDecodeError):
        return {"ok": False, "error": (p.stderr.strip().splitlines() or ["imagegen gave no result"])[-1]}


TEMPORARY_EXIT_CODES = {5}                               # imagegen.mjs: 5 = timed out


def generate_one(prompt_file: Path, out: Path, log_file: Path, cfg: dict, refs: tuple[Path, ...] = ()) -> dict:
    """run_codex with bounded retries for temporary failures only (timeouts). A refusal (4), sign-in or usage
    limit (3) or missing Codex (2) is not retried: it is recorded with Codex's own message."""
    tries = int(cfg["generation"]["max_retries"]) + 1
    for n in range(1, tries + 1):
        r = run_codex(prompt_file, out, log_file, cfg, refs)
        r["attempts"] = n
        if r.get("ok") or (r.get("code") not in TEMPORARY_EXIT_CODES and "no result after" not in str(r.get("error"))):
            return r
        log.warning("%s: temporary failure (%s), attempt %d of %d", prompt_file.stem, r.get("error"), n, tries)
    return r


CODE_RENDERER = "code_renderer"                         # code-drawn infographics (references/infographic-templates)
TOGGLE = "USE_CODEX_FOR_VISUALS"                         # .env switch: true = Codex ImageGen, false = drawn in code


def use_codex(env: dict | None = None) -> bool:
    """The creator's switch in .env (USE_CODEX_FOR_VISUALS, default true). Off: every image is drawn in code."""
    if env is None:
        from scripts.utils.env_file import runtime_env
        env = runtime_env()
    v = str(env.get(TOGGLE, "true")).strip().lower()
    if v not in ("true", "false", "1", "0", "yes", "no", "on", "off"):
        raise BlockedError(f"{TOGGLE} in .env must be true or false (got {v!r})")
    return v in ("true", "1", "yes", "on")


def run_code_renderer(spec: dict, out: Path, spec_file: Path) -> dict:
    """Backup image producer: draw an infographic from Claude's layout spec in code (HTML rendered by headless
    Chrome, free icons and illustrations), with no image model. Same result shape as run_codex."""
    from scripts.generation.infographic import render_code_infographic as code   # only needed for the backup
    spec_file.write_text(json.dumps(spec, indent=2, ensure_ascii=False) + "\n")
    try:
        r = code.render(spec_file, out, footer=False)   # the creator footer is added when the asset is packed
    except (code.SpecError, OSError, subprocess.SubprocessError) as e:
        return {"ok": False, "error": f"code renderer: {e}"}
    if r.get("overflows"):
        return {"ok": False, "error": "code renderer: the content does not fit the page; shorten the spec"}
    return {"ok": True, "out": str(out), "width": r["size"][0], "height": r["size"][1], "attempts": 1,
            "code_assets": r["assets"], "fit_scale": r.get("fit_scale")}


def _prompt_sha(img: dict) -> str:
    key = img["prompt"].strip() + (json.dumps(img["logos"], sort_keys=True) if img.get("logos") else "") \
        + (json.dumps(img["code_spec"], sort_keys=True) if img.get("code_spec") else "")
    return hashlib.sha256(key.encode()).hexdigest()


def _logo_refs(img: dict, post_dir: Path) -> tuple[Path, ...]:
    """Approved logo files passed to the image model as references (mode "reference")."""
    return tuple(post_dir / "brand_assets" / f"{lg['brand_id']}.png" for lg in img.get("logos") or []
                 if lg["mode"] == "reference")


def generate_images(pp: dict, post_dir: Path, prev: dict, cfg: dict, stamp: str, codex_on: bool = True) -> dict[str, dict]:
    """Generate every planned image into generated_images/<image_id>.png. An image whose prompt is unchanged and
    whose file is still valid is reused; a replaced file is moved to history/ first, never overwritten."""
    gen_dir = post_dir / "generated_images"
    gen_dir.mkdir(parents=True, exist_ok=True)
    found = {}
    for a in pp["assets"]:
        series_ref: tuple[Path, ...] = ()            # pages / scenes after the first match its style
        for img in a["images"]:
            iid, sha = img["image_id"], _prompt_sha(img)
            old = prev.get(iid) or {}
            dst = gen_dir / f"{iid}.png"
            if old.get("prompt_sha256") == sha and old.get("status") in ("generated", "reused") and dst.is_file() \
                    and not _check_image(dst, img, cfg):
                found[iid] = {**old, "status": "reused"}
                if a["render"]["kind"] in ("document", "video") and not series_ref:
                    series_ref = (dst,)
                continue
            if dst.exists():
                keep = post_dir / "history" / f"generate-{stamp}" / "generated_images"
                keep.mkdir(parents=True, exist_ok=True)
                shutil.move(str(dst), keep / dst.name)
            log.info("generating %s", iid)
            # an image with a code_spec is always drawn in code; with the switch off, every image must be
            coded = bool(img.get("code_spec")) or not codex_on
            if coded and not img.get("code_spec"):
                found[iid] = {"prompt_file": f"prompts/{iid}.txt", "prompt_sha256": sha, "tool": CODE_RENDERER,
                              "status": "failed", "file": None,
                              "errors": [f"{TOGGLE}=false: this image needs a code_spec (steps/08 section 4b); "
                                         "carousel pages and video layers cannot be drawn in code"]}
                continue
            if coded:
                r = run_code_renderer(img["code_spec"], dst, post_dir / "prompts" / f"{iid}.spec.json")
            else:
                r = generate_one(post_dir / "prompts" / f"{iid}.txt", dst, post_dir / "prompts" / "SOURCES.md", cfg,
                                 series_ref + _logo_refs(img, post_dir))
            rec = {"prompt_file": f"prompts/{iid}.txt", "prompt_sha256": sha,
                   "tool": CODE_RENDERER if coded else cfg["generation"]["tool"], "code_assets": r.get("code_assets"),
                   "codex_version": r.get("codex_version"), "thread_id": r.get("thread_id"),
                   "seconds": r.get("seconds"), "attempts": r.get("attempts"), "generated_at": iso(utcnow()),
                   "style_reference": series_ref[0].name if series_ref else None}
            if not r.get("ok"):
                found[iid] = {**rec, "status": "failed", "file": None, "exit_code": r.get("code"),
                              "errors": [f"generation failed (exit {r.get('code')}): {r.get('error')}"
                                         + (f" ({r['hint']})" if r.get("hint") else "")]}
                continue
            made = Path(r["out"])
            if made != dst:                      # the script never overwrites: it may have used <id>-2.png
                shutil.move(str(made), dst)
            errs = _check_image(dst, img, cfg)
            if not errs and a["render"]["kind"] in ("document", "video") and not series_ref:
                series_ref = (dst,)
            found[iid] = {**rec, "status": "generated" if not errs else "invalid", "file": dst.name, "errors": errs,
                          "width": r.get("width"), "height": r.get("height"), "sha256": sha256(dst)}
    return found


def current_selection(post_dir: Path, a: dict, found: dict) -> dict | None:
    """The recorded candidate choice for an infographic, if it still matches the generated files."""
    try:
        sel = read_json(post_dir / "candidate_selection.json")["assets"].get(a["asset_id"])
    except (FileNotFoundError, KeyError):
        return None
    if not sel or {c["image_id"]: c["sha256"] for c in sel["candidates"]} != \
            {i["image_id"]: found[i["image_id"]].get("sha256") for i in a["images"]}:
        return None                                  # a candidate was regenerated since it was scored
    return sel


def pack_post(pp: dict, c: dict, fd: dict, post_dir: Path, found: dict, cfg: dict) -> dict:
    """Pack every asset whose images were all generated: image as PNG/JPEG, document as PDF, video as MP4.
    An infographic packs only its selected candidate; until Claude has scored the candidates it waits."""
    for d in ("previews", "rendered_assets"):
        (post_dir / d).mkdir(parents=True, exist_ok=True)
    results = []
    for a in pp["assets"]:
        res = {"asset_id": a["asset_id"], "approach": a["approach"]}
        ids = [i["image_id"] for i in a["images"]]
        bad = [e for i in ids for e in found[i].get("errors") or []]
        if bad:
            results.append({**res, "status": "generation_failed", "outputs": [], "previews": [], "errors": bad})
            continue
        if a.get("infographic"):
            sel = current_selection(post_dir, a, found)
            if not sel:
                results.append({**res, "status": "awaiting_selection", "outputs": [], "previews": [],
                                "candidates": [f"generated_images/{found[i]['file']}" for i in ids],
                                "errors": ["open every candidate, score it and run select"]})
                continue
            a = {**a, "images": [i for i in a["images"] if i["image_id"] == sel["selected"]]}
            ids = [sel["selected"]]
            res |= {"selected": sel["selected"], "drafts": [x["image_id"] for x in sel["candidates"]
                                                            if x["image_id"] != sel["selected"]]}
        try:
            res.update(assemble_asset(a, c, fd, {i: found[i] for i in ids}, post_dir, cfg))
        except (VideoError, MediaError, OSError) as e:
            res.update({"outputs": [], "previews": [], "errors": [f"packing failed: {e}"]})
        res["status"] = "rendered" if not res["errors"] else "rendered_with_errors"
        results.append(res)
    return {"post_id": pp["post_id"], "content_id": pp["content_id"], "assets": results, "images": found}


def _load_produce_state(run_dir: Path) -> tuple[Path, dict]:
    step_dir = step_data_dir(run_dir, STEP)
    try:
        state = read_json(step_dir / "execution_state.json")
    except FileNotFoundError:
        raise BlockedError("run `prepare` first (execution_state.json missing)")
    if not state["posts"]:
        raise BlockedError("prepare found no post that needs media; there is nothing to produce")
    changed = changed_files(run_dir, state["previous_step_files"])
    if changed:
        raise BlockedError(f"previous step outputs changed since prepare ({changed[0]}); rerun prepare")
    return step_dir, state


def produce(run_dir: Path, plan: dict, cfg: dict, *, rerun: bool = False, now: datetime | None = None) -> dict:
    """Validate the plan and write the prompts; `generate` then makes the images."""
    step_dir, state = _load_produce_state(run_dir)
    _, contents, decisions = load_step07(run_dir)
    brands = {p["post_id"]: load_brand_assets(step_dir / "posts" / p["post_id"]) for p in state["posts"]}
    errs = plan_errors(plan, state, contents, decisions, cfg, brands, step_dir)
    if errs:
        raise PlanError(errs)
    if (step_dir / "generation_plan.json").exists():
        if not rerun:
            raise FileExistsError("Step 08 prompts were already written; pass --rerun to supersede them")
        archive(step_dir, PRODUCE_FILES, "produce")
        for pp in plan["posts"]:
            if (step_dir / "posts" / pp["post_id"] / "prompts").exists():
                archive(step_dir / "posts" / pp["post_id"], ("prompts",), "produce")
    with attach_log(step_dir / "execution.log", "assets"):
        write_json(step_dir / "generation_plan.json", plan)
        posts = []
        for pp in plan["posts"]:
            recs = write_prompts(pp, step_dir / "posts" / pp["post_id"], cfg)
            posts.append({"post_id": pp["post_id"], "images": [{k: r[k] for k in ("image_id", "asset_id",
                                                                                   "aspect_ratio")} for r in recs]})
        state["plan_sha256"] = file_digest(plan)
        state["phases"].setdefault("produce", []).append({"finished_at": iso(utcnow())})
        write_json(step_dir / "execution_state.json", state)
        update_step_status(run_dir, STEP, "prompts_ready", stage="produce")
    return {"run_id": run_dir.name, "status": "prompts_ready", "posts": posts,
            "next": f"run generate --run-id {run_dir.name}"}


def retrieve_logos(run_dir: Path, brands_doc: dict, cfg: dict, *, rerun: bool = False, transport=None) -> dict:
    """Retrieve the authentic logo of every brand Claude listed, per post, from the free keyless providers.
    brands_doc: {"posts": [{"post_id", "brands": [{"brand_id", "name", "domain", "reject_providers"}]}]}."""
    step_dir, state = _load_produce_state(run_dir)
    prepared = {p["post_id"] for p in state["posts"]}
    errs = []
    for p in brands_doc.get("posts") or []:
        if p.get("post_id") not in prepared:
            errs.append(f"{p.get('post_id')}: not a prepared post")
        for b in p.get("brands") or []:
            if not brand_logos.BRAND_ID.match(str(b.get("brand_id") or "")) or not b.get("name"):
                errs.append(f"{p.get('post_id')}: every brand needs a brand_id (a-z, 0-9, -) and a name")
            elif not brand_logos.clean_domain(b.get("domain")):
                errs.append(f"{p.get('post_id')}/{b['brand_id']}: give the brand's official domain")
            bad = set(b.get("reject_providers") or []) - set(cfg["brand_logos"]["providers"])
            if bad:
                errs.append(f"{p.get('post_id')}/{b.get('brand_id')}: unknown providers {sorted(bad)}")
    if errs:
        raise PlanError(errs)
    registry = brand_logos.TheSvgRegistry(step_dir / "thesvg-registry.json", transport)
    out = []
    with attach_log(step_dir / "execution.log", "assets"):
        for p in brands_doc["posts"]:
            post_dir = step_dir / "posts" / p["post_id"]
            bdir = post_dir / "brand_assets"
            if bdir.exists():
                if not rerun:
                    raise FileExistsError(f"{p['post_id']}: logos were already retrieved; pass --rerun to supersede")
                archive(post_dir, ("brand_assets",), "logos")
            bdir.mkdir(parents=True)
            taken: dict[str, str] = {}
            recs = [brand_logos.retrieve_brand(b, bdir, registry, taken, transport) for b in p["brands"]]
            sheet = brand_logos.contact_sheet(recs, bdir, bdir / "contact_sheet.png")
            write_json(bdir / "brand_assets.json", {
                "post_id": p["post_id"], "retrieved_at": iso(utcnow()), "providers": cfg["brand_logos"]["providers"],
                "note": "free keyless providers only; a brand without an authentic logo is omitted, never imitated",
                "contact_sheet": sheet.name if sheet else None, "brands": recs})
            out.append({"post_id": p["post_id"], "contact_sheet": str(sheet) if sheet else None,
                        "brands": [{k: r.get(k) for k in ("brand_id", "status", "provider", "transparent_background")}
                                   for r in recs]})
    return {"run_id": run_dir.name, "status": "logos_retrieved", "posts": out,
            "next": "open every contact sheet; approve correct logos with logos --approve POST:ID,ID, or rerun "
                    "with reject_providers for a wrong one"}


def approve_logos(run_dir: Path, spec: str) -> dict:
    """Record Claude's visual approval of retrieved logos: spec is POST:ID[,ID...]."""
    step_dir, _ = _load_produce_state(run_dir)
    pid, _, ids = spec.partition(":")
    f = step_dir / "posts" / pid / "brand_assets" / "brand_assets.json"
    if not f.is_file():
        raise BlockedError(f"{pid}: no logos retrieved yet; run logos --brands first")
    doc = read_json(f)
    by_id = {r["brand_id"]: r for r in doc["brands"]}
    wanted = [i.strip() for i in ids.split(",") if i.strip()]
    bad = [i for i in wanted if by_id.get(i, {}).get("status") != "retrieved"]
    if not wanted or bad:
        raise ValueError(f"cannot approve {bad or 'nothing'}: only retrieved logos can be approved")
    for i in wanted:
        by_id[i].update(approved=True, visually_inspected=True, approved_at=iso(utcnow()))
    write_json(f, doc)
    return {"run_id": run_dir.name, "status": "logos_approved", "post_id": pid, "approved": wanted}


def generate(run_dir: Path, cfg: dict, *, now: datetime | None = None) -> dict:
    """Generate the images through codex-imagegen, save them in the run, pack the assets, and when every asset is
    rendered write the manifest and reports that hand the media to Step 09."""
    step_dir, state = _load_produce_state(run_dir)
    try:
        plan = read_json(step_dir / "generation_plan.json")
    except FileNotFoundError:
        raise BlockedError("run `produce` first: there are no prompts yet")
    if file_digest(plan) != state.get("plan_sha256"):
        raise BlockedError("generation_plan.json changed after produce; run produce --rerun")
    codex_on = use_codex()
    needs_codex = codex_on and any(not i.get("code_spec")
                                   for pp in plan["posts"] for a in pp["assets"] for i in a["images"])
    if any(a["render"]["kind"] == "video" for pp in plan["posts"] for a in pp["assets"]):
        vp = video_prerequisites(cfg)
        if not vp["ready"]:
            raise BlockedError("video rendering is not available: " + "; ".join(
                f"{c['name']}: {c['detail']} -> {c['fix']}" for c in vp["checks"] if not c["ok"]))
    pre = require_prerequisites(cfg) if needs_codex else {"ready": True, "checks": [],   # Codex verified first
                                                          "note": "no generated images planned"}
    _, contents, decisions = load_step07(run_dir)
    now = now or utcnow()
    stamp = now.strftime("%Y%m%d%H%M%S%f")
    limit = int(cfg["limits"]["max_render_iterations_per_asset"])
    with attach_log(step_dir / "execution.log", "assets"):
        update_step_status(run_dir, STEP, "running", stage="generate")
        out = []
        for pp in plan["posts"]:
            pid = pp["post_id"]
            post_dir = step_dir / "posts" / pid
            prev = {}
            if (post_dir / "production_state.json").exists():
                prev = read_json(post_dir / "production_state.json").get("images") or {}
                archive(post_dir, ("rendered_assets", "previews", "production_state.json") + FINALIZE_POST_FILES,
                        "generate")
            iteration = state.setdefault("iterations", {}).get(pid, 0) + 1
            if iteration > limit:
                raise BlockedError(f"{pid}: {iteration - 1} generation runs used; the limit is {limit}")
            state["iterations"][pid] = iteration
            t0 = time.monotonic()
            found = generate_images(pp, post_dir, prev, cfg, stamp, codex_on)
            result = pack_post(pp, contents[pid], decisions[pid], post_dir, found, cfg)
            result |= {"iteration": iteration, "produced_at": iso(utcnow()),
                       "duration_seconds": round(time.monotonic() - t0, 1), "plan_sha256": file_digest(plan)}
            write_json(post_dir / "production_state.json", result)
            out.append(result)
        state["prerequisites"] = {"checked_at": iso(now), **pre}
        state["phases"].setdefault("generate", []).append(
            {"started_at": iso(now), "finished_at": iso(utcnow()),
             "duration_seconds": round(sum(r["duration_seconds"] for r in out), 1)})
        write_json(step_dir / "execution_state.json", state)
        ok = all(a["status"] == "rendered" for r in out for a in r["assets"])
        update_step_status(run_dir, STEP, "produced" if ok else "produced_with_errors", stage="generate")
    summary = [{"post_id": r["post_id"], "iteration": r["iteration"],
                "images": {i: {k: v.get(k) for k in ("status", "file", "width", "height", "seconds")}
                           for i, v in r["images"].items()},
                "assets": [{k: a.get(k) for k in ("asset_id", "status", "outputs", "previews", "errors")}
                           for a in r["assets"]]} for r in out]
    if not ok:
        waiting = all(a["status"] in ("rendered", "awaiting_selection") for r in out for a in r["assets"])
        return {"run_id": run_dir.name, "status": "awaiting_selection" if waiting else "produced_with_errors",
                "posts": summary,
                "next": "open every infographic candidate, score it and run select --scores FILE" if waiting else
                        "fix the failing prompts (produce --rerun) or retry generate; generated images are reused"}
    report = finalize(run_dir, cfg, rerun=True)
    return {"run_id": run_dir.name, "status": report["outcome"], "posts": summary,
            "step_dir": str(step_dir), "next": "Step 09 reviews the final media (asset_manifest.json per post)"}


def select(run_dir: Path, scores: dict, cfg: dict, *, now: datetime | None = None) -> dict:
    """Record Claude's scores for every infographic candidate, select the highest-scoring eligible one as the
    asset (the others become drafts), pack it, and finalize when every asset is rendered."""
    step_dir, state = _load_produce_state(run_dir)
    plan = read_json(step_dir / "generation_plan.json")
    rubric = cfg["infographic_review"]
    _, contents, decisions = load_step07(run_dir)
    now = now or utcnow()
    by_post = {p["post_id"]: p for p in scores.get("posts") or []}
    errs, out = [], []
    for pp in plan["posts"]:
        pid, post_dir = pp["post_id"], step_dir / "posts" / pp["post_id"]
        info = [a for a in pp["assets"] if a.get("infographic")]
        if not info:
            continue
        try:
            prod = read_json(post_dir / "production_state.json")
        except FileNotFoundError:
            raise BlockedError("run `generate` first")
        given = {a["asset_id"]: a for a in (by_post.get(pid) or {}).get("assets") or []}
        record = {"schema_version": SCHEMA_VERSION, "run_id": run_dir.name, "post_id": pid,
                  "scored_by": scores.get("scored_by"), "scored_at": iso(now), "rubric": rubric, "assets": {}}
        for a in info:
            aid, ids = a["asset_id"], [i["image_id"] for i in a["images"]]
            got = {x.get("image_id"): x for x in (given.get(aid) or {}).get("candidates") or []}
            if sorted(got) != sorted(ids):
                errs.append(f"{pid}/{aid}: score every candidate {ids} (got {sorted(got)})")
                continue
            rows = []
            for img in a["images"]:
                g, iid = got[img["image_id"]], img["image_id"]
                im = prod["images"].get(iid) or {}
                if im.get("status") not in ("generated", "reused"):
                    errs.append(f"{pid}/{iid}: not generated, cannot be scored")
                    continue
                if g.get("inspected") is not True:
                    errs.append(f"{pid}/{iid}: open the image and look at it before scoring (inspected: true)")
                missing = infographic_rubric.problems(g, rubric)
                if missing:
                    errs += [f"{pid}/{iid}: {m}" for m in missing]
                    continue
                ev = infographic_rubric.evaluate(g, rubric)
                rows.append({"image_id": iid, "direction": img.get("direction"), "file": f"generated_images/{im['file']}",
                             "sha256": im["sha256"], "scores": {k: g["scores"][k] for k in rubric["criteria"]},
                             "reject_flags": ev["reject_flags"], "total": ev["total"], "max_total": 100,
                             "eligible": ev["passed"], "problems": ev["reasons"], "notes": g["notes"]})
            if len(rows) != len(ids):
                continue
            ranked = sorted(rows, key=lambda r: (-r["eligible"], -r["total"], ids.index(r["image_id"])))
            if not ranked[0]["eligible"]:
                why = "; ".join(f"{r['image_id']}: {', '.join(r['problems'])}" for r in ranked)
                errs.append(f"{pid}/{aid}: no candidate passes the infographic review ({why}). Fix the named "
                            "problems in the Step 07 information plan or the prompts (produce --rerun) and generate "
                            "again")
                continue
            for k, r in enumerate(ranked, start=1):
                r["rank"] = k
            record["assets"][aid] = {"selected": ranked[0]["image_id"],
                                     "reason": f"highest infographic review score among candidates that pass "
                                               f"({ranked[0]['total']}/100, minimum {rubric['min_score']}, no reject flag)",
                                     "drafts": [r["image_id"] for r in ranked[1:]], "candidates": ranked}
        if errs:
            continue
        if (post_dir / "candidate_selection.json").exists():
            archive(post_dir, ("candidate_selection.json",), "select")
        write_json(post_dir / "candidate_selection.json", record)
        archive(post_dir, ("rendered_assets", "previews") + FINALIZE_POST_FILES, "select")
        result = pack_post(pp, contents[pid], decisions[pid], post_dir, prod["images"], cfg)
        prod.update({"assets": result["assets"], "selected_at": iso(now)})
        write_json(post_dir / "production_state.json", prod)
        out.append({"post_id": pid, "selection": {aid: {k: v for k, v in s.items() if k != "candidates"}
                                                  | {"scores": {r["image_id"]: r["total"] for r in s["candidates"]}}
                                                  for aid, s in record["assets"].items()},
                    "assets": [{k: x.get(k) for k in ("asset_id", "status", "outputs", "errors")}
                               for x in prod["assets"]]})
    if errs:
        raise PlanError(errs)
    if not out:
        raise ValueError("the plan has no infographic with candidates to select from")
    ok = all(x["status"] == "rendered" for p in out for x in p["assets"])
    if not ok:
        return {"run_id": run_dir.name, "status": "produced_with_errors", "posts": out}
    report = finalize(run_dir, cfg, rerun=True)
    return {"run_id": run_dir.name, "status": report["outcome"], "posts": out,
            "next": "Step 09 reviews the final media; drafts are in posts/<post>/drafts/"}


# --------------------------------------------------------------------------- finalize
def production_errors(productions: dict[str, dict]) -> list[str]:
    """Finalize needs every planned image generated and every asset packed without errors."""
    return [f"{pid}/{a['asset_id']}: {a['status']}: " + "; ".join((a.get("errors") or ["failed"])[:3])
            for pid, prod in productions.items() for a in prod["assets"] if a["status"] != "rendered"]


def _record(post: dict, path: Path, post_dir: Path, *, asset_id: str, asset_type: str, role: str, approach: str,
            created_at: str, cfg: dict, **extra) -> dict:
    info = inspect_file(path, cfg["renderers"]["ffmpeg"]["ffprobe"]) if path.suffix != ".srt" else {
        "mime_type": "application/x-subrip", "file_size_bytes": path.stat().st_size, "sha256": sha256(path)}
    rec = {"asset_id": asset_id, "post_id": post["post_id"], "topic_id": post["topic_id"],
           "content_id": post["content_id"], "asset_type": asset_type, "asset_role": role,
           "generation_approach": approach, "provider": None, "model": None, "prompt_reference": None,
           "source_url": None, "file_path": str(path.relative_to(post_dir)), "mime_type": info["mime_type"],
           "width": info.get("width"), "height": info.get("height"), "page_count": info.get("pages"),
           "duration_seconds": info.get("duration_seconds"), "file_size_bytes": info["file_size_bytes"],
           "sha256": info["sha256"], "generation_attempts": None, "generation_status": "generated",
           "validation_status": "validated", "usage_information": None, "license_information": None,
           "created_at": created_at}
    return rec | extra


def finalize(run_dir: Path, cfg: dict, *, rerun: bool = False, now: datetime | None = None) -> dict:
    step_dir = step_data_dir(run_dir, STEP)
    try:
        state = read_json(step_dir / "execution_state.json")
        plan = read_json(step_dir / "generation_plan.json")
    except FileNotFoundError:
        raise BlockedError("run `prepare`, `produce` and `generate` first")
    changed = changed_files(run_dir, state["previous_step_files"])
    if changed:
        raise BlockedError(f"previous step outputs changed since prepare ({changed[0]}); rerun prepare")
    if file_digest(plan) != state.get("plan_sha256"):
        raise BlockedError("generation_plan.json changed after produce; run produce --rerun")
    try:
        productions = {p["post_id"]: read_json(step_dir / "posts" / p["post_id"] / "production_state.json")
                       for p in state["posts"]}
    except FileNotFoundError:
        raise BlockedError("run `generate` first: no images were generated")
    errs = production_errors(productions)
    if errs:
        raise BlockedError("not every image is generated and packed: " + "; ".join(errs[:3]))
    if (step_dir / "generation_report.json").exists():
        if not rerun:
            raise FileExistsError("Step 08 was already finalized; pass --rerun to supersede it")
        for p in state["posts"]:
            archive(step_dir / "posts" / p["post_id"], FINALIZE_POST_FILES, "finalize")
        archive(step_dir, FINALIZE_FILES, "finalize")
    now = now or utcnow()
    created = iso(now)
    _, contents, decisions = load_step07(run_dir)
    with attach_log(step_dir / "execution.log", "assets"):
        update_step_status(run_dir, STEP, "running", stage="finalize")
        head = {"schema_version": SCHEMA_VERSION, "run_id": run_dir.name, "generated_at": created}
        posts_out, all_checks, warnings = [], [], []
        plan_posts = {p["post_id"]: p for p in plan["posts"]}
        for post in state["posts"]:
            pid = post["post_id"]
            post_dir, prod, pp = step_dir / "posts" / pid, productions[pid], plan_posts[pid]
            c = contents[pid]
            ident = {k: post[k] for k in ("post_id", "event_id", "topic_id", "strategy_id", "format_decision_id",
                                          "content_id")}
            checks, records = [], []
            blocked = None
            final_dir = post_dir / "final"
            if not blocked:
                final_dir.mkdir(parents=True, exist_ok=True)
            plan_assets = {a["asset_id"]: a for a in pp["assets"]}
            for res in prod["assets"] if not blocked else []:
                aid, pa = res["asset_id"], plan_assets[res["asset_id"]]
                approach = pa["approach"]
                atype = pa["render"]["kind"]  # the media kind (image/document/video) Step 09 checks against
                footers, logos = res.get("footer") or [], res.get("logos") or []
                for k, o in enumerate(res["outputs"]):
                    src = post_dir / o
                    extra = ({"footer": footers[k]} if k < len(footers) else {}) | \
                            ({"logos": logos[k]} if k < len(logos) and logos[k] else {})
                    dst = final_dir / src.name
                    shutil.copyfile(src, dst)
                    records.append(_record(post, src, post_dir, asset_id=aid, asset_type=atype,
                                           role="rendered_asset", approach=approach, created_at=created, cfg=cfg,
                                           generation_attempts=prod["iteration"]))
                    records.append(_record(post, dst, post_dir, asset_id=aid, asset_type=atype,
                                           role="final_publishing_asset", approach=approach, created_at=created,
                                           cfg=cfg, generation_attempts=prod["iteration"],
                                           license_information="original work produced for this post", **extra))
                drafts_dir = post_dir / "drafts"
                for iid in res.get("drafts") or []:
                    drafts_dir.mkdir(parents=True, exist_ok=True)
                    src = post_dir / "generated_images" / prod["images"][iid]["file"]
                    dst = drafts_dir / f"{aid}-{src.name}"
                    shutil.copyfile(src, dst)
                    records.append(_record(post, dst, post_dir, asset_id=aid, asset_type=atype,
                                           role="draft_candidate", approach=approach, created_at=created,
                                           cfg=cfg, image_id=iid, prompt_reference=f"prompts/{iid}.txt"))
                for pv in res.get("previews") or []:
                    records.append(_record(post, post_dir / pv, post_dir, asset_id=aid, asset_type="preview",
                                           role="preview", approach=approach, created_at=created, cfg=cfg))
                checks.append(check(f"{aid}:production", res.get("errors") or []))
            for iid, r in prod["images"].items():
                if r.get("file"):
                    f = post_dir / "generated_images" / r["file"]
                    aid = next(a["asset_id"] for a in pp["assets"] for i in a["images"] if i["image_id"] == iid)
                    records.append(_record(post, f, post_dir, asset_id=aid, asset_type="generated_image",
                                           role="intermediate_ai_asset", approach="ai_generated",
                                           created_at=created, cfg=cfg,
                                           provider=CODE_RENDERER if r["tool"] == CODE_RENDERER else "codex_imagegen_chatgpt",
                                           model=r["tool"],
                                           prompt_reference=r["prompt_file"], generation_attempts=None,
                                           generation_status="generated",
                                           usage_information={"method": "drawn in code from Claude's layout spec (backup: Codex was not available)"
                                                              if r["tool"] == CODE_RENDERER else
                                                              "generated by Claude through the user's ChatGPT account (Codex)",
                                                              "tool": r["tool"], "codex_version": r.get("codex_version"),
                                                              "thread_id": r.get("thread_id"),
                                                              "seconds": r.get("seconds"),
                                                              "generated_at": r.get("generated_at")},
                                           license_information="synthetic image generated for this post; not a "
                                                               "photograph of real people, products or events",
                                           image_id=iid))
            counts = {"final_assets": sum(r["asset_role"] == "final_publishing_asset" for r in records),
                      "ai_generated": sum(r["asset_role"] == "intermediate_ai_asset" for r in records),
                      "previews": sum(r["asset_role"] == "preview" for r in records),
                      "drafts": sum(r["asset_role"] == "draft_candidate" for r in records)}
            manifest = {**head, **ident, "publishing_format": post["publishing_format"],
                        "production_status": "blocked" if blocked else "produced", "blocked_reason": blocked,
                        "publishing_ready": False, "counts": counts, "assets": records,
                        "final_files": sorted(str(p.relative_to(post_dir)) for p in final_dir.glob("*"))
                        if final_dir.exists() else []}
            checks.insert(0, check("schema:asset_manifest.json", validate_document(manifest, None, SCHEMA)))
            checks.append(check("final_files_present", [] if blocked or manifest["final_files"]
                                else ["final/ is empty"]))
            if post["persistence"].get("topic_id_source") == "derived_run_local":
                warnings.append(f"{pid}: run-local selection; topic_id is derived and no persistent reservation exists")
            if c.get("outstanding_validation_requirements"):
                warnings.append(f"{pid}: platform media limits are still outstanding for Step 10 (see content.json)")
            if blocked:
                warnings.append(f"{pid}: production blocked: {blocked}")
            imgs = prod["images"].values()
            ai_usage = {"images_generated": sum(r["status"] == "generated" for r in imgs),
                        "images_reused": sum(r["status"] == "reused" for r in imgs),
                        "images_failed": sum(r["status"] in ("failed", "invalid") for r in imgs),
                        "tools": sorted({r["tool"] for r in imgs if r.get("tool")})}
            gen = {**head, **ident, "publishing_format": post["publishing_format"],
                   "production_status": manifest["production_status"], "blocked_reason": blocked,
                   "iterations": prod["iteration"], "production_duration_seconds": prod["duration_seconds"],
                   "assets": [{"asset_id": a["asset_id"], "approach": plan_assets[a["asset_id"]]["approach"],
                               "approach_reason": plan_assets[a["asset_id"]]["approach_reason"],
                               "status": a["status"],
                               "outputs": a.get("outputs") or [], "previews": a.get("previews") or [],
                               "selected_candidate": a.get("selected"), "draft_candidates": a.get("drafts") or []}
                              for a in prod["assets"]],
                   "counts": counts, "ai_usage": ai_usage}
            post_ok = all(x["passed"] for x in checks)
            write_json(post_dir / "asset_manifest.json", manifest)
            write_json(post_dir / "generation_report.json", gen)
            write_json(post_dir / "validation_report.json", {**head, "post_id": pid, "passed": post_ok,
                                                             "checks": checks})
            all_checks += [{**x, "name": f"{pid}:{x['name']}"} for x in checks]
            posts_out.append({**ident, "publishing_format": post["publishing_format"],
                              "production_status": manifest["production_status"], "blocked_reason": blocked,
                              "approaches": sorted({a["approach"] for a in pp["assets"]}),
                              "final_files": [f"step-08/posts/{pid}/{f}" for f in manifest["final_files"]],
                              "counts": counts, "ai_usage": ai_usage, "iterations": prod["iteration"],
                              "validation_passed": post_ok})
        all_checks.append(check("previous_steps_unchanged", changed_files(run_dir, state["previous_step_files"])))
        produced = [p for p in posts_out if p["production_status"] == "produced"]
        passed = all(x["passed"] for x in all_checks)
        outcome = ("failed" if not passed else "no_media_produced" if not produced
                   else "success_with_warnings" if warnings else "success")
        finished = utcnow()
        state["phases"]["finalize"] = {"started_at": created, "finished_at": iso(finished),
                                       "duration_seconds": round((finished - now).total_seconds(), 1)}
        write_json(step_dir / "execution_state.json", state)
        report = write_step_report(run_dir, state, outcome=outcome, posts_out=posts_out, warnings=warnings,
                                   checks=all_checks, now=finished)
        update_step_status(run_dir, STEP, report["outcome"], stage="finalize", produced=len(produced))
        return report


def write_step_report(run_dir: Path, state: dict, *, outcome: str, posts_out: list[dict], warnings: list[str],
                      checks: list[dict], now: datetime) -> dict:
    step_dir = step_data_dir(run_dir, STEP)
    phases = state["phases"]
    seconds = phases["prepare"]["duration_seconds"] + sum(p.get("duration_seconds", 0) for p in phases.get("generate", [])) \
        + (phases.get("finalize") or {}).get("duration_seconds", 0)
    report = {"schema_version": SCHEMA_VERSION, "run_id": run_dir.name, "step": STEP, "outcome": outcome,
              "started_at": phases["prepare"]["started_at"], "finished_at": iso(now),
              "duration_seconds": round(seconds, 1),
              "duration_note": "script time of prepare, every generate run and finalize; Claude's planning, coding "
                               "and review time between them is not included",
              "phases": phases,
              "counts": {"prepared_posts": len(state["posts"]), "produced": sum(
                  p["production_status"] == "produced" for p in posts_out),
                  "no_media_required": len(state["no_media_required"]), "not_processed": len(state["not_processed"])},
              "posts": posts_out, "no_media_required": state["no_media_required"],
              "not_processed": state["not_processed"],
              "external_api_charges": {"estimated_usd": 0.0, "paid_providers_used": [],
                                       "note": "images are generated through the codex-imagegen plugin with the "
                                               "user's own ChatGPT account (no paid API); usage counts against that "
                                               "plan. Claude execution costs are not included."},
              "warnings": warnings, "errors": []}
    report_errors = validate_document(report, "generation_report", SCHEMA)
    checks = checks + [check("schema:generation_report.json", report_errors)]
    if report_errors:
        report["outcome"] = outcome = "failed"
    validation = {"schema_version": SCHEMA_VERSION, "run_id": run_dir.name, "validated_at": iso(utcnow()),
                  "outcome": outcome, "passed": all(c["passed"] for c in checks), "checks": checks,
                  "quality_assurance": "pending: Step 09 reviews the final media listed in each asset_manifest.json; Step 08 "
                                   "only checks file type, size, page count and duration"}
    write_json(step_dir / "generation_report.json", report)
    write_json(step_dir / "validation_report.json", validation)
    return report


# --------------------------------------------------------------------------- CLI
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["check", "prepare", "logos", "produce", "video-media", "generate", "select",
                                             "finalize"])
    ap.add_argument("--brands", type=Path, help="brands per post JSON (logos)")
    ap.add_argument("--approve", help="POST:ID[,ID...] logos Claude inspected and approved (logos)")
    ap.add_argument("--run-id", help="required for every command except check")
    ap.add_argument("--plan", type=Path, help="Claude's generation plan JSON (produce)")
    ap.add_argument("--scores", type=Path, help="Claude's candidate scores JSON (select)")
    ap.add_argument("--media", type=Path, help="voiceover decisions and pictures per video JSON (video-media)")
    ap.add_argument("--rerun", action="store_true", help="supersede earlier output of this command")
    ap.add_argument("--config-dir", type=Path, default=DEFAULT_CONFIG_DIR)
    ap.add_argument("--runs-dir", type=Path, default=DEFAULT_RUNS_DIR)
    args = ap.parse_args(argv)

    def emit(obj, code):
        print(json.dumps(obj, indent=2, ensure_ascii=False))
        return code

    if args.command == "check":
        cfg = load_asset_config(args.config_dir)
        pre = prerequisites(cfg)
        pre["video"] = video_prerequisites(cfg)
        return emit(pre, 0 if pre["ready"] else 2)
    if not args.run_id:
        return emit({"outcome": "failed", "error": f"{args.command} needs --run-id"}, 1)
    try:
        cfg = load_asset_config(args.config_dir)
        run_dir = resolve_run(args.run_id, args.runs_dir)
    except (ConfigError, ValueError, FileNotFoundError) as e:
        return emit({"run_id": args.run_id, "outcome": "blocked", "error": str(e)}, 2)
    try:
        if args.command == "prepare":
            out = prepare(run_dir, cfg, runs_dir=args.runs_dir, rerun=args.rerun)
            return emit(out, EXIT_CODES[out["status"]])
        if args.command == "produce":
            if not args.plan:
                raise ValueError("produce needs --plan")
            out = produce(run_dir, json.loads(args.plan.read_text()), cfg, rerun=args.rerun)
            return emit(out, EXIT_CODES[out["status"]])
        if args.command == "logos":
            if args.approve:
                out = approve_logos(run_dir, args.approve)
            elif args.brands:
                out = retrieve_logos(run_dir, json.loads(args.brands.read_text()), cfg, rerun=args.rerun)
            else:
                raise ValueError("logos needs --brands FILE or --approve POST:ID,ID")
            return emit(out, 0)
        if args.command == "video-media":
            if not args.media:
                raise ValueError("video-media needs --media")
            creator = (load_yaml(args.config_dir / "creator-profile.yaml") or {}).get("creator") or {}
            out = make_video_media(run_dir, json.loads(args.media.read_text()), cfg, creator)
            return emit(out, 0)
        if args.command == "select":
            if not args.scores:
                raise ValueError("select needs --scores")
            out = select(run_dir, json.loads(args.scores.read_text()), cfg)
            return emit(out, EXIT_CODES.get(out["status"], 1))
        if args.command == "generate":
            out = generate(run_dir, cfg)
            return emit(out, EXIT_CODES.get(out["status"], 1))
        report = finalize(run_dir, cfg, rerun=args.rerun)
        return emit({k: report[k] for k in ("run_id", "outcome", "counts", "posts", "duration_seconds",
                                            "external_api_charges", "warnings")}
                    | {"step_dir": str(step_data_dir(run_dir, STEP))}, EXIT_CODES.get(report["outcome"], 1))
    except BlockedError as e:
        update_step_status(run_dir, STEP, "blocked", error=str(e))
        return emit({"run_id": args.run_id, "outcome": "blocked", "error": str(e)}, 2)
    except PlanError as e:
        return emit({"run_id": args.run_id, "outcome": "failed", "errors": e.errors}, 1)
    except (FileExistsError, ValueError, json.JSONDecodeError) as e:
        return emit({"run_id": args.run_id, "outcome": "failed", "error": str(e)}, 1)


if __name__ == "__main__":
    sys.exit(main())
