"""Step 07 — Content Writing entry point.

    prepare   --run-id ID [--rerun]                  load the Step 06 format decision and its Step 05 strategy,
                                                     write the context Claude writes from
    finalize  --run-id ID --drafts FILE [--rerun]    validate Claude's content drafts and write the per-post
                                                     content, claim mapping, creative briefs and report

Claude writes the hook, caption, CTA, hashtags, format-specific content (image text, carousel pages,
video script and storyboard, or resource commentary), the creative briefs for Step 08, the claim
mapping and its own quality review. Scripts load inputs, check identities, the Step 06 format,
claim references and their evidence, attributions, exclusions, limits and brief completeness, then
write and report. No LLM, generation API or network request is used.

Outputs go to runs/<run-id>/step-07/data/ (per post under posts/<post-id>/). Earlier steps are read
only. Nothing is written to Google Sheets or the publishing queue; content is never marked ready to
publish here. Exit codes: 0 prepared, success, success_with_warnings, no_work or no_content_written;
1 failed (including refused drafts); 2 blocked.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import sys
from datetime import datetime
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from scripts.persistence import content_history  # noqa: E402
from scripts.generation.format.execute_step06 import (STRATEGY_KEYS, BlockedError, freshness,  # noqa: E402
                                                      load_step05)
from scripts.generation.strategy.execute_step05 import archive  # noqa: E402
from scripts.generation.writing.content_validator import (DraftError, check_drafts, locations,  # noqa: E402
                                                          norm)
from scripts.research.config_loader import (ConfigError, DEFAULT_CONFIG_DIR, build_selection_context,  # noqa: E402
                                            load_yaml)
from scripts.research.date_normalizer import iso, utcnow  # noqa: E402
from scripts.research.schema import validate_document  # noqa: E402
from scripts.utils.run_log import attach_log  # noqa: E402
from scripts.utils.run_paths import (DEFAULT_RUNS_DIR, RUN_ID_RE, read_json, resolve_run, step_data_dir,  # noqa: E402
                                     step_file_hashes, update_step_status, write_json)

STEP = "07"
SCHEMA_VERSION = "1.0"
SCHEMA = "content.schema.json"
STEP06_OK = ("success", "success_with_warnings")
STEP06_EMPTY = ("no_work", "no_format_selected")
EXIT_CODES = {"prepared": 0, "success": 0, "success_with_warnings": 0, "no_work": 0, "no_content_written": 0,
              "failed": 1, "blocked": 2}
PREPARE_FILES = ("writing_context.json", "execution_state.json")
FINALIZE_FILES = ("content_drafts.json", "writing_report.json", "validation_report.json")
FORMAT_KEYS = ("format_decision_id", "selected_format", "selected_publishing_format", "linkedin_content_type",
               "creative_asset_subtype", "selection_reason", "content_structure_requirements", "required_assets",
               "required_source_assets", "suggested_asset_count", "suggested_duration_range",
               "suggested_document_page_count", "approved_claim_references", "factual_constraints",
               "accessibility_requirements", "synthetic_imagery", "generation_approach", "fallback_format",
               "fallback_conditions")
# What Claude writes for each publishing format (the schema enforces these; listed here for the context).
FORMAT_CONTENT = {
    "text": "caption only: no visual_assets, no creative_briefs, carousel/video/resource null",
    "image": "visual_assets: exactly one image with its text_elements and alt_text; one creative brief",
    "multi_image": "visual_assets: one entry per image, each with independent_value and alt_text; one brief each",
    "document": "carousel: asset_id, document_title, alt_text and every page (number, role, objective, heading, "
                "supporting text, data, visual concept, claims, authentic assets); one brief",
    "video": "video: title, objective, full script, scenes (id, objective, duration, narration, on-screen text, "
             "visuals, motion type and description, assets, claims), voiceover, subtitles, closing; one brief",
    "article": "resource: the approved evidence URL, title, why it matters, insights, takeaway; no briefs",
}
LOCATION_RULES = {
    "caption": "the LinkedIn caption (hook and CTA are inside it)",
    "<asset_id>/<element_id>": "a text element of an image (visual_assets)",
    "<asset_id>/page-<n>": "a carousel page: heading, supporting text and required data",
    "<asset_id>/scene-<NN>": "a video scene: narration and on-screen text",
    "resource": "the article-link commentary: title, why it matters, insights, takeaway",
}
log = logging.getLogger("writing.step07")


def check(name: str, errors: list[str]) -> dict:
    return {"name": name, "passed": not errors, "errors": errors}


def previous_step_hashes(run_dir: Path) -> dict[str, str]:
    return step_file_hashes(run_dir, ("02", "03", "04", "05", "06"))


def changed_files(run_dir: Path, hashes: dict[str, str]) -> list[str]:
    now = previous_step_hashes(run_dir)
    return ([f"{n} changed since prepare" for n, h in hashes.items() if now.get(n) != h]
            + [f"{n} was added since prepare" for n in sorted(set(now) - set(hashes))])


def step_log(step_dir: Path):
    return attach_log(step_dir / "execution.log", "writing")


# --------------------------------------------------------------------------- configuration
def load_writing_policy(config_dir: Path = DEFAULT_CONFIG_DIR) -> dict:
    """content-preferences.yaml: voice, value standards, restrictions and the Step 07 writing policy."""
    try:
        prefs = load_yaml(Path(config_dir) / "content-preferences.yaml")
    except FileNotFoundError as e:
        raise ConfigError(f"missing configuration file: {e.filename}")
    w, errors = prefs.get("writing") or {}, []
    cap, tags = w.get("caption") or {}, w.get("hashtags") or {}
    if not (isinstance(cap.get("max_chars"), int) and cap["max_chars"] > 0):
        errors.append("writing.caption.max_chars must be a positive integer")
    if not (isinstance(tags.get("min"), int) and isinstance(tags.get("max"), int) and 0 <= tags["min"] <= tags["max"]):
        errors.append("writing.hashtags.min/max must be integers with 0 <= min <= max")
    for key in ("generic_phrases", "engagement_bait"):
        if not isinstance(w.get(key), list):
            errors.append(f"writing.{key} must be a list")
    sw = w.get("style_warnings") or {}
    if not all(isinstance(sw.get(k), int) for k in ("max_em_dashes", "max_question_marks", "max_emojis")):
        errors.append("writing.style_warnings needs integer max_em_dashes, max_question_marks, max_emojis")
    if not isinstance((w.get("video") or {}).get("max_words_per_second"), (int, float)):
        errors.append("writing.video.max_words_per_second must be a number")
    if errors:
        raise ConfigError("content-preferences.yaml: " + "; ".join(errors))
    return {**w, "voice": prefs.get("voice"), "language": prefs.get("language"),
            "value_requirements": prefs.get("value_requirements"), "analysis_questions": prefs.get("analysis_questions"),
            "writing_restrictions": prefs.get("writing_restrictions"), "decided_per_post": prefs.get("decided_per_post")}


def platform_constraints(policy: dict, pub: str) -> tuple[dict, list[str]]:
    cap = policy["caption"]
    constraints = {"caption_max_chars": cap["max_chars"], "caption_max_chars_source": cap["max_chars_source"],
                   "caption_max_chars_status": cap["max_chars_status"], "hashtags": policy["hashtags"],
                   "publishing_format": pub}
    if pub == "text" and policy.get("text_post"):
        constraints["text_post"] = policy["text_post"]
    outstanding = []
    if cap["max_chars_status"] != "confirmed":
        outstanding.append(f"Caption limit {cap['max_chars']} comes from LinkedIn's legacy UGC Post API "
                           "documentation; Step 10 confirms the current Posts API commentary limit before export")
    outstanding.append("The text shown before LinkedIn's 'see more' fold is not documented; the hook is written to "
                       "work early in the caption, no fold length is enforced")
    if pub == "document":
        outstanding.append("Document title and file limits (size, page count) for document posts are confirmed in "
                           "Steps 08 and 11, not here")
    if pub in ("image", "multi_image", "document", "video"):
        outstanding.append("Alt text is written here; whether the publishing integration can attach it is confirmed "
                           "in Step 10")
    if pub == "video":
        outstanding.append("Video length, size and caption-file requirements are confirmed in Steps 08 and 11")
    if pub == "article":
        outstanding.append("The link preview is generated by LinkedIn from the page; no preview metadata is written "
                           "here")
    return constraints, outstanding


# --------------------------------------------------------------------------- inputs
def load_step06(run_dir: Path) -> tuple[dict, dict[str, dict]]:
    """The Step 06 report and every format decision it lists, validated. Blocks on anything missing."""
    step06 = step_data_dir(run_dir, "06")
    try:
        report = read_json(step06 / "format_selection_report.json")
        validation = read_json(step06 / "validation_report.json")
    except FileNotFoundError as e:
        raise BlockedError(f"Step 06 output missing: {e.filename}; run Step 06 first")
    if not validation.get("passed") or report.get("outcome") not in STEP06_OK + STEP06_EMPTY:
        raise BlockedError(f"Step 06 did not complete successfully (outcome {report.get('outcome')!r}, "
                           f"validation passed {validation.get('passed')!r})")
    if report.get("run_id") != run_dir.name:
        raise BlockedError("Step 06 format_selection_report.json belongs to another run")
    decisions = {}
    for p in report.get("posts") or []:
        path = step06 / "posts" / p["post_id"] / "format_decision.json"
        try:
            fd = read_json(path)
        except FileNotFoundError:
            raise BlockedError(f"Step 06 format decision missing: step-06/posts/{p['post_id']}/format_decision.json")
        errors = validate_document(fd, None, "format.schema.json")
        if errors:
            raise BlockedError(f"step-06/posts/{p['post_id']}/format_decision.json is invalid: {errors[0]}")
        if (fd["run_id"], fd["post_id"]) != (run_dir.name, p["post_id"]):
            raise BlockedError(f"step-06/posts/{p['post_id']}: run_id or post_id does not match the report")
        decisions[p["post_id"]] = fd
    return report, decisions


def load_inputs(run_dir: Path) -> tuple[dict, dict[str, dict], dict[str, dict]]:
    report06, decisions = load_step06(run_dir)
    _, strategies = load_step05(run_dir)
    by_post = {s["post_id"]: s for s in strategies}
    for pid, fd in decisions.items():
        s = by_post.get(pid)
        if not s:
            raise BlockedError(f"{pid}: Step 06 decided a format but Step 05 has no strategy for it")
        if (fd["strategy_id"], fd["topic_id"], fd["event_id"]) != (s["strategy_id"], s["topic_id"], s["event_id"]):
            raise BlockedError(f"{pid}: the Step 06 decision does not belong to the current Step 05 strategy")
    return report06, decisions, by_post


def claim_policy_rules(run_dir: Path, pid: str) -> list[str]:
    path = step_data_dir(run_dir, "05") / "posts" / pid / "claim_policy.json"
    return read_json(path)["rules"] if path.exists() else []


def local_content_history(runs_dir: Path, run_id: str) -> tuple[list[dict], dict]:
    """Hooks, CTAs and titles written in earlier runs' Step 07, for variety. Not a publication record."""
    records, errors = [], []
    runs = sorted(p for p in Path(runs_dir).iterdir() if p.is_dir() and RUN_ID_RE.match(p.name)
                  and p.name != run_id) if Path(runs_dir).is_dir() else []
    for run in runs:
        for path in sorted((step_data_dir(run, "07") / "posts").glob("*/content.json")):
            try:
                c = read_json(path)
            except (OSError, ValueError) as e:
                errors.append(f"{path.relative_to(runs_dir)}: unreadable ({type(e).__name__})")
                continue
            if c.get("content_status") == "ready":
                records.append({"run_id": c.get("run_id"), "post_id": c.get("post_id"),
                                "publishing_format": c.get("publishing_format"), "content_title": c.get("content_title"),
                                "hook": (c.get("hook") or {}).get("text"),
                                "hook_approach": (c.get("hook") or {}).get("approach"),
                                "cta": (c.get("cta") or {}).get("text"), "hashtags": c.get("hashtags"),
                                "created_at": c.get("created_at")})
    return records, {"source": "local_runs", "runs_inspected": len(runs), "contents_found": len(records),
                     "errors": errors}


def history_block(runs_dir: Path, run_id: str, ctx: dict) -> dict:
    records, local = local_content_history(runs_dir, run_id)
    stored = content_history.history(ctx["persistence"])
    limitations = ["local history lists content written in earlier runs (hooks, CTAs, titles); exported_content "
                   "shows the opening lines and formats actually exported or published"]
    if stored["source"]["status"] != "read":
        limitations.append("the state store could not be read: " + stored["source"].get("note", ""))
    return {"check_status": "complete" if stored["source"]["status"] == "read" else "partial",
            "sources": [local, stored["source"]], "recent_content": records[-20:],
            "exported_content": stored["exported"], "performance": stored["performance"], "limitations": limitations}


def post_view(run_dir: Path, s: dict, fd: dict, policy: dict, fresh: dict) -> dict:
    pub = fd["selected_publishing_format"]
    constraints, outstanding = platform_constraints(policy, pub)
    return {"post_id": s["post_id"], "event_id": s["event_id"], "topic_id": s["topic_id"],
            "strategy_id": s["strategy_id"], "format_decision_id": fd["format_decision_id"],
            "files": {"strategy": f"step-05/posts/{s['post_id']}/content_strategy.json",
                      "claim_policy": f"step-05/posts/{s['post_id']}/claim_policy.json",
                      "format_decision": f"step-06/posts/{s['post_id']}/format_decision.json",
                      "asset_requirements": f"step-06/posts/{s['post_id']}/asset_requirements.json"},
            "creator": s["creator_context"],
            "strategy": {k: s[k] for k in STRATEGY_KEYS},
            "claim_policy_rules": claim_policy_rules(run_dir, s["post_id"]),
            "format": {k: fd.get(k) for k in FORMAT_KEYS},
            "content_to_write": FORMAT_CONTENT[pub],
            "platform_constraints": constraints, "outstanding_validation_requirements": outstanding,
            "freshness": fresh, "persistence": fd["persistence"]}


# --------------------------------------------------------------------------- prepare
def prepare(run_dir: Path, ctx: dict, policy: dict, *, runs_dir: Path = DEFAULT_RUNS_DIR, rerun: bool = False,
            now: datetime | None = None) -> dict:
    step_dir = step_data_dir(run_dir, STEP)
    report06, decisions, strategies = load_inputs(run_dir)
    if (step_dir / "writing_context.json").exists():
        if not rerun:
            raise FileExistsError("Step 07 was already prepared; pass --rerun to supersede it")
        archive(step_dir, PREPARE_FILES + FINALIZE_FILES + ("posts",), "prepare")
    now = now or utcnow()
    limit = int(ctx["selection"]["publishing"]["frequency"]["posts_per_run"])
    with step_log(step_dir):
        update_step_status(run_dir, STEP, "running", stage="prepare")
        posts, views = [], []
        not_processed = [{"post_id": n.get("post_id"), "reason": "Step 06 did not process it: " + n.get("reason", "")}
                         for n in report06.get("not_processed") or []]
        for pid in sorted(decisions):
            fd, s = decisions[pid], strategies[pid]
            base = {"post_id": pid, "event_id": fd["event_id"], "topic_id": fd["topic_id"],
                    "strategy_id": fd["strategy_id"], "format_decision_id": fd["format_decision_id"]}
            fresh = freshness(s, now)
            if fd["format_selection_status"] != "selected":
                not_processed.append({**base, "reason": f"format blocked in Step 06: {fd.get('blocked_reason')}"})
            elif s["strategy_status"] != "ready":
                not_processed.append({**base, "reason": f"strategy blocked in Step 05: {s.get('blocked_reason')}"})
            elif not fresh["usable"]:
                not_processed.append({**base, "reason": f"expired: use_by {fresh['use_by']} has passed"})
            elif len(posts) >= limit:
                not_processed.append({**base, "reason": f"deferred: this run prepares {limit} post(s) (posts_per_run)"})
            else:
                posts.append({**base, "publishing_format": fd["selected_publishing_format"],
                              "persistence": fd["persistence"], "freshness": fresh})
                views.append(post_view(run_dir, s, fd, policy, fresh))

        head = {"schema_version": SCHEMA_VERSION, "run_id": run_dir.name, "generated_at": iso(now)}
        history = history_block(runs_dir, run_dir.name, ctx)
        context = {**head, "writing_policy": policy,
                   "platform_constraints": {"caption_max_chars": policy["caption"]["max_chars"],
                                            "hashtags": policy["hashtags"]},
                   "location_ids": LOCATION_RULES, "history": history, "posts": views,
                   "not_processed": not_processed,
                   "limits": {"posts_per_run": limit,
                              "selected_formats_in_step06": sum(1 for fd in decisions.values()
                                                                if fd["format_selection_status"] == "selected")}}
        errors = validate_document(context, "writing_context", SCHEMA)
        if errors:
            raise RuntimeError(f"writing_context.json does not match its schema: {errors[0]}")
        finished = utcnow()
        state = {**head, "step": STEP, "previous_step_files": previous_step_hashes(run_dir), "posts": posts,
                 "not_processed": not_processed, "history_check_status": history["check_status"],
                 "phases": {"prepare": {"started_at": iso(now), "finished_at": iso(finished),
                                        "duration_seconds": round((finished - now).total_seconds(), 1)}}}
        write_json(step_dir / "writing_context.json", context)
        write_json(step_dir / "execution_state.json", state)
        status = "prepared" if posts else "no_work"
        if not posts:
            write_report(run_dir, state, outcome="no_work", posts_out=[], warnings=[], checks=[], now=finished)
        update_step_status(run_dir, STEP, status, posts=len(posts), not_processed=len(not_processed))
        log.info("step 07 prepared", extra={"posts": [p["post_id"] for p in posts]})
        return {"run_id": run_dir.name, "status": status,
                "posts": [{k: p[k] for k in ("post_id", "topic_id", "format_decision_id", "publishing_format")}
                          | {"hours_until_use_by": p["freshness"]["hours_until_use_by"]} for p in posts],
                "not_processed": not_processed, "history_check_status": history["check_status"],
                "step_dir": str(step_dir)}


# --------------------------------------------------------------------------- finalize
def content_id(run_id: str, post_id: str, format_decision_id: str) -> str:
    return "ct-" + hashlib.sha256(f"{run_id}|{post_id}|{format_decision_id}".encode()).hexdigest()[:12]


def post_documents(head: dict, post: dict, strategy: dict, fd: dict, draft: dict, policy: dict,
                   history_status: str, created_at: str) -> tuple[dict[str, dict], dict[str, str]]:
    """JSON documents and text files for one post."""
    ident = {"post_id": post["post_id"], "event_id": post["event_id"], "topic_id": post["topic_id"],
             "strategy_id": post["strategy_id"], "format_decision_id": post["format_decision_id"]}
    base = {**head, **ident}
    pub = fd["selected_publishing_format"]
    constraints, outstanding = platform_constraints(policy, pub)
    record = {"schema_version": SCHEMA_VERSION,
              "content_id": content_id(head["run_id"], post["post_id"], post["format_decision_id"]),
              "run_id": head["run_id"], **ident, "normalized_topic_title": strategy["normalized_topic_title"],
              "publishing_format": pub, "selected_format": fd.get("selected_format"),
              "creative_asset_subtype": fd.get("creative_asset_subtype"),
              "content_status": draft["content_status"], "blocked_reason": draft.get("blocked_reason"),
              "history_check_status": history_status, "history_assessment": draft["history_assessment"],
              "persistence": {**post["persistence"], "note": "content is part of this post's generation state in the "
                              "run directory; Step 07 writes nothing to Google Sheets or the publishing queue"},
              "generation_status": "content_written" if draft["content_status"] == "ready" else "content_blocked",
              "publishing_ready": False, "created_at": created_at}
    if draft["content_status"] != "ready":
        return {"content.json": record}, {}

    files = {"caption.md": "caption.md", "claim_mapping.json": "claim_mapping.json",
             "content_review.json": "content_review.json", "validation_report.json": "validation_report.json"}
    has_assets = bool(fd["required_assets"])
    if has_assets:
        files |= {n: n for n in ("visual_content.json", "creative_brief.json", "required_assets.json")}
    if pub == "document":
        files["carousel_content.json"] = "carousel_content.json"
    if pub == "video":
        files |= {n: n for n in ("video_script.json", "storyboard.json", "voiceover_script.txt",
                                 "subtitle_content.json")}
    record.update({k: draft[k] for k in ("content_title", "hook", "caption", "cta", "hashtags", "source_urls",
                                         "source_attributions", "claim_content_mapping", "visual_assets", "carousel",
                                         "video", "resource", "creative_briefs", "required_brand_assets",
                                         "fallback_requirements", "content_quality_review")})
    record.update({"approved_claim_references": fd["approved_claim_references"],
                   "factual_limitations": strategy["factual_limitations"],
                   "excluded_claims": strategy["excluded_claims"],
                   "required_attributions": strategy["required_attributions"],
                   "required_assets": fd["required_assets"], "platform_constraints": constraints,
                   "outstanding_validation_requirements": outstanding,
                   "files": {k: v for k, v in files.items() if k != "content.json"}})
    loc = locations(draft)
    docs = {
        "content.json": record,
        "claim_mapping.json": {**base, "mapping": draft["claim_content_mapping"],
                               "source_attributions": draft["source_attributions"],
                               "source_urls": draft["source_urls"],
                               "required_attributions": strategy["required_attributions"],
                               "factual_limitations": strategy["factual_limitations"],
                               "excluded_claims": strategy["excluded_claims"],
                               "note": "every mapped statement appears verbatim at its location; unmapped sentences "
                                       "are interpretation, explanation or advice, reviewed by Claude"},
        "content_review.json": {**base, **draft["content_quality_review"],
                                "note": "content-writing self-review by Claude; independent post and visual QA is "
                                        "Step 09, and no visual asset exists yet"},
    }
    if has_assets:
        docs["visual_content.json"] = {**base, "publishing_format": pub, "caption_location": "caption",
                                       "visual_text": {k: v for k, v in loc.items() if k not in ("caption",
                                                                                                "resource")},
                                       "visual_assets": draft["visual_assets"], "carousel": draft["carousel"],
                                       "video": draft["video"],
                                       "note": "the text that appears inside the assets, by location; the caption is "
                                               "separate (caption.md)"}
        docs["creative_brief.json"] = {**base, "publishing_format": pub,
                                       "creative_asset_subtype": fd["creative_asset_subtype"],
                                       "briefs": draft["creative_briefs"],
                                       "factual_constraints": fd["factual_constraints"],
                                       "accessibility_requirements": fd["accessibility_requirements"],
                                       "synthetic_imagery": fd["synthetic_imagery"],
                                       "generation_approach": fd["generation_approach"],
                                       "fallback_requirements": draft["fallback_requirements"],
                                       "note": "information, text and hierarchy only; Step 08 designs each asset and "
                                               "builds any provider-specific prompt"}
        docs["required_assets.json"] = {**base, "required_assets": fd["required_assets"],
                                        "required_source_assets": fd["required_source_assets"],
                                        "required_brand_assets": draft["required_brand_assets"],
                                        "note": "nothing is retrieved or generated in Step 07"}
    if pub == "document":
        docs["carousel_content.json"] = {**base, **draft["carousel"]}
    texts = {"caption.md": draft["caption"].rstrip() + "\n"}
    if pub == "video":
        v = draft["video"]
        docs["video_script.json"] = {**base, **{k: v[k] for k in ("asset_id", "video_title", "objective",
                                                                   "full_script", "closing_scene", "sound_direction",
                                                                   "alt_text")}}
        docs["storyboard.json"] = {**base, "asset_id": v["asset_id"], "scenes": v["scenes"],
                                   "total_duration_seconds": sum(s["duration_seconds"] for s in v["scenes"])}
        docs["subtitle_content.json"] = {**base, "asset_id": v["asset_id"], "subtitles": v["subtitles"]}
        texts["voiceover_script.txt"] = v["voiceover_script"].rstrip() + "\n"
    return docs, texts


def write_report(run_dir: Path, state: dict, *, outcome: str, posts_out: list[dict], warnings: list[str],
                 checks: list[dict], now: datetime) -> dict:
    step_dir = step_data_dir(run_dir, STEP)
    written = [p for p in posts_out if p["content_status"] == "ready"]
    report = {"schema_version": SCHEMA_VERSION, "run_id": run_dir.name, "step": STEP, "outcome": outcome,
              "started_at": state["phases"]["prepare"]["started_at"], "finished_at": iso(now),
              "duration_seconds": round(sum(ph.get("duration_seconds", 0) for ph in state["phases"].values()), 1),
              "duration_note": "script time of prepare and finalize; Claude's writing time between them is not "
                               "included",
              "phases": state["phases"],
              "counts": {"prepared_posts": len(state["posts"]), "written": len(written),
                         "blocked": len(posts_out) - len(written), "not_processed": len(state["not_processed"])},
              "posts": posts_out, "not_processed": state["not_processed"],
              "history_check_status": state["history_check_status"],
              "external_api_charges": {"estimated_usd": 0.0, "paid_providers_used": [],
                                       "note": "Step 07 calls no API and makes no network request. Claude execution "
                                               "costs are not included."},
              "warnings": warnings, "errors": []}
    report_errors = validate_document(report, "writing_report", SCHEMA)
    checks = checks + [check("schema:writing_report.json", report_errors)]
    if report_errors:
        report["outcome"] = outcome = "failed"
    validation = {"schema_version": SCHEMA_VERSION, "run_id": run_dir.name,
                  "stage": "finalized" if posts_out else "prepared", "validated_at": iso(utcnow()),
                  "outcome": outcome, "passed": all(c["passed"] for c in checks), "checks": checks,
                  "semantic_review": "required: Claude rereads caption.md and every brief as an editor; these checks "
                                     "do not establish that the writing is accurate in meaning, original or good"}
    write_json(step_dir / "writing_report.json", report)
    write_json(step_dir / "validation_report.json", validation)
    return report


def finalize(run_dir: Path, drafts: dict, ctx: dict, policy: dict, *, rerun: bool = False,
             now: datetime | None = None) -> dict:
    step_dir = step_data_dir(run_dir, STEP)
    try:
        state = read_json(step_dir / "execution_state.json")
    except FileNotFoundError:
        raise BlockedError("run `prepare` first (execution_state.json missing)")
    if not state["posts"]:
        raise BlockedError("prepare found no post to write (outcome no_work); there is nothing to finalize")
    changed = changed_files(run_dir, state["previous_step_files"])
    if changed:
        raise BlockedError(f"previous step outputs changed since prepare ({changed[0]}); rerun prepare")
    now = now or utcnow()
    _, decisions, strategies = load_inputs(run_dir)
    posts = {p["post_id"]: p for p in state["posts"]}
    results, checks = check_drafts(drafts, run_id=run_dir.name,
                                   posts={pid: {"strategy": strategies[pid], "format_decision": decisions[pid]}
                                          for pid in posts},
                                   policy=policy, history_status=state["history_check_status"])
    checks["freshness"] = [f"{pid}: use_by {strategies[pid]['freshness_constraints']['use_by']} passed after prepare"
                           for pid in posts if results.get(pid) and results[pid]["draft"]["content_status"] == "ready"
                           and not freshness(strategies[pid], now)["usable"]]
    if any(checks.values()):
        raise DraftError(checks)
    if (step_dir / "writing_report.json").exists() and (step_dir / "posts").exists():
        if not rerun:
            raise FileExistsError("Step 07 was already finalized; pass --rerun to supersede it")
        archive(step_dir, FINALIZE_FILES + ("posts",), "finalize")

    with step_log(step_dir):
        update_step_status(run_dir, STEP, "running", stage="finalize")
        created_at = iso(now)
        head = {"schema_version": SCHEMA_VERSION, "run_id": run_dir.name, "generated_at": created_at}
        write_json(step_dir / "content_drafts.json", drafts)
        posts_out, all_checks, warnings = [], [check(f"drafts:{k}", v) for k, v in checks.items()], []
        for pid, post in posts.items():
            strategy, fd, draft = strategies[pid], decisions[pid], results[pid]["draft"]
            docs, texts = post_documents(head, post, strategy, fd, draft, policy, state["history_check_status"],
                                         created_at)
            rec = docs["content.json"]
            post_checks = [check("schema:content.json", validate_document(rec, None, SCHEMA))]
            ids = (rec["post_id"], rec["event_id"], rec["topic_id"], rec["strategy_id"], rec["format_decision_id"])
            post_checks.append(check("identity_preserved", [] if ids == (
                pid, strategy["event_id"], strategy["topic_id"], strategy["strategy_id"], fd["format_decision_id"])
                else [f"identity changed: {ids}"]))
            if rec["content_status"] == "ready":
                post_checks.append(check("format_preserved", [] if (rec["publishing_format"],
                                                                    rec["creative_asset_subtype"]) ==
                                         (fd["selected_publishing_format"], fd["creative_asset_subtype"])
                                         else ["publishing format or subtype differs from Step 06"]))
                for key in ("required_attributions", "factual_limitations", "excluded_claims"):
                    post_checks.append(check(f"{key}_preserved", [] if rec[key] == strategy[key]
                                             else [f"{key} differ from Step 05"]))
                post_checks.append(check("caption_file_matches",
                                         [] if norm(texts["caption.md"]) == norm(rec["caption"])
                                         else ["caption.md differs from content.json"]))
            post_ok = all(c["passed"] for c in post_checks)
            post_dir = step_dir / "posts" / pid
            for name, doc in docs.items():
                write_json(post_dir / name, doc)
            for name, text in texts.items():
                (post_dir / name).write_text(text, encoding="utf-8")
            write_json(post_dir / "validation_report.json",
                       {**head, "post_id": pid, "passed": post_ok, "content_status": rec["content_status"],
                        "checks": post_checks, "warnings": results[pid]["warnings"]})
            all_checks += [{**c, "name": f"{pid}:{c['name']}"} for c in post_checks]
            warnings += results[pid]["warnings"]
            if rec["content_status"] == "ready" and rec["outstanding_validation_requirements"]:
                warnings.append(f"{pid}: {len(rec['outstanding_validation_requirements'])} platform requirements are "
                                "outstanding for Steps 08-11 (see content.json)")
            if post["persistence"].get("topic_id_source") == "derived_run_local":
                warnings.append(f"{pid}: run-local selection; topic_id is derived and no persistent reservation "
                                "exists")
            posts_out.append({"post_id": pid, "event_id": post["event_id"], "topic_id": post["topic_id"],
                              "strategy_id": post["strategy_id"], "format_decision_id": post["format_decision_id"],
                              "content_id": rec["content_id"], "content_status": rec["content_status"],
                              "blocked_reason": rec.get("blocked_reason"), "publishing_format": rec["publishing_format"],
                              "content_title": rec.get("content_title"),
                              "caption_chars": len(rec.get("caption") or ""),
                              "claim_mappings": len(rec.get("claim_content_mapping") or []),
                              "creative_briefs": len(rec.get("creative_briefs") or []),
                              "validation_passed": post_ok, "dir": f"step-07/posts/{pid}"})
        if state["history_check_status"] != "complete":
            warnings.append("history check is partial: no publishing history exists yet; only local Step 07 content "
                            "was inspected")
        all_checks.append(check("previous_steps_unchanged", changed_files(run_dir, state["previous_step_files"])))
        written = [p for p in posts_out if p["content_status"] == "ready"]
        passed = all(c["passed"] for c in all_checks)
        outcome = ("failed" if not passed else "no_content_written" if not written
                   else "success_with_warnings" if warnings else "success")
        finished = utcnow()
        state["phases"]["finalize"] = {"started_at": created_at, "finished_at": iso(finished),
                                       "duration_seconds": round((finished - now).total_seconds(), 1)}
        write_json(step_dir / "execution_state.json", state)
        report = write_report(run_dir, state, outcome=outcome, posts_out=posts_out, warnings=warnings,
                              checks=all_checks, now=finished)
        update_step_status(run_dir, STEP, report["outcome"], stage="finalize", written=len(written),
                           blocked=len(posts_out) - len(written))
        log.info("step 07 finished", extra={"outcome": report["outcome"], "written": len(written)})
        return report


# --------------------------------------------------------------------------- CLI
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["prepare", "finalize"])
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--drafts", type=Path, help="Claude's content drafts JSON (finalize)")
    ap.add_argument("--rerun", action="store_true", help="supersede earlier output of this command")
    ap.add_argument("--config-dir", type=Path, default=DEFAULT_CONFIG_DIR)
    ap.add_argument("--runs-dir", type=Path, default=DEFAULT_RUNS_DIR)
    args = ap.parse_args(argv)

    def emit(obj, code):
        print(json.dumps(obj, indent=2, ensure_ascii=False))
        return code

    try:
        ctx = build_selection_context(args.config_dir)
        policy = load_writing_policy(args.config_dir)
        run_dir = resolve_run(args.run_id, args.runs_dir)
    except (ConfigError, ValueError, FileNotFoundError) as e:
        return emit({"run_id": args.run_id, "outcome": "blocked", "error": str(e)}, 2)
    try:
        if args.command == "prepare":
            out = prepare(run_dir, ctx, policy, runs_dir=args.runs_dir, rerun=args.rerun)
            return emit(out, EXIT_CODES[out["status"]])
        if not args.drafts:
            raise ValueError("finalize needs --drafts")
        report = finalize(run_dir, json.loads(args.drafts.read_text()), ctx, policy, rerun=args.rerun)
        return emit({k: report[k] for k in ("run_id", "outcome", "counts", "posts", "not_processed",
                                            "duration_seconds", "external_api_charges", "warnings")}
                    | {"step_dir": str(step_data_dir(run_dir, STEP))}, EXIT_CODES[report["outcome"]])
    except BlockedError as e:
        update_step_status(run_dir, STEP, "blocked", error=str(e))
        return emit({"run_id": args.run_id, "outcome": "blocked", "error": str(e)}, 2)
    except DraftError as e:
        return emit({"run_id": args.run_id, "outcome": "failed", "draft_errors": e.checks}, 1)
    except (FileExistsError, ValueError, json.JSONDecodeError) as e:
        return emit({"run_id": args.run_id, "outcome": "failed", "error": str(e)}, 1)


if __name__ == "__main__":
    sys.exit(main())
