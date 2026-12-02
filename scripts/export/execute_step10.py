"""Step 10 — Final Export entry point. Uploads the exact media Step 09 approved to Cloudinary and writes the
complete post to the Google Sheets Publishing Queue, where n8n takes over (scheduling, LinkedIn publishing,
retries, Published History). Nothing is scheduled or published here.

    check   [--persistence P]          prerequisite check: Cloudinary credentials and login, Google Sheets
                                       credentials, spreadsheet access and tabs. Never prints a secret.
    export  --run-id ID [--persistence P] [--local-dir DIR]
                                       export every Step 09-approved post of the run. Safe to rerun: finished
                                       work is reused, a partial export resumes at the failed operation, and
                                       nothing is overwritten (Cloudinary assets or n8n-owned Sheets fields).

Post statuses: awaiting_approval or ready_to_publish (exported and verified), already_exported, handed_to_n8n,
not_eligible, failed, blocked. Run outcomes: success, partial_failure, failed, blocked, needs_configuration,
no_work. Exit codes: 0 success / no_work; 1 failed or partial_failure; 2 blocked or needs_configuration.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.generation.assets.media_check import sha256  # noqa: E402
from scripts.generation.strategy.execute_step05 import archive  # noqa: E402
from scripts.integrations.cloudinary_storage import (CloudinaryClient, CloudinaryConflict,  # noqa: E402
                                                     CloudinaryUnavailable, fetch_sha256, md5, missing_env)
from scripts.persistence import content_sheet, identity  # noqa: E402
from scripts.persistence.lifecycle import LifecycleError, transition  # noqa: E402
from scripts.persistence.store import StorageConflict, StorageUnavailable, open_store  # noqa: E402
from scripts.persistence.rows import RowError  # noqa: E402
from scripts.research.config_loader import ConfigError, DEFAULT_CONFIG_DIR, load_yaml  # noqa: E402
from scripts.research.date_normalizer import iso, utcnow  # noqa: E402
from scripts.research.schema import validate_document  # noqa: E402
from scripts.selection.evaluation_validator import parse_instant  # noqa: E402
from scripts.utils.env_file import runtime_env  # noqa: E402
from scripts.utils.run_paths import (DEFAULT_RUNS_DIR, read_json, resolve_run, step_data_dir,  # noqa: E402
                                     update_step_status, write_json)

STEP = "10"
SCHEMA = "export.schema.json"
SCHEMA_VERSION = "1.0"
EXIT_CODES = {"success": 0, "no_work": 0, "partial_failure": 1, "failed": 1, "blocked": 2, "needs_configuration": 2}
APPROVED = ("approved", "approved_with_warnings")
EXPORTED = ("awaiting_approval", "ready_to_publish", "already_exported")
# Queue values Step 10 may set or replace. Any other value means n8n owns the row.
STEP10_PUBLISHING = (None, "draft", "awaiting_approval", "ready_to_publish")
# Fields n8n maintains; an existing value is never replaced.
N8N_FIELDS = ("scheduled_at", "timezone", "publishing_attempts", "last_attempt_at", "linkedin_post_id",
              "linkedin_post_url", "published_at", "error_message")
ACTIVE_ELSEWHERE = ("awaiting_approval", "ready_to_publish", "queued", "scheduled", "publishing", "published",
                    "uncertain")
POST_OUTPUTS = ("final_post.json", "caption.md", "media_manifest.json", "cloudinary_upload_report.json",
                "sheets_export_report.json", "validation_report.json")
WHERE_TO_GET = {
    "CLOUDINARY_CLOUD_NAME": "Cloudinary Console > Dashboard > Product Environment Credentials (Cloud name)",
    "CLOUDINARY_API_KEY": "Cloudinary Console > Dashboard > Product Environment Credentials (API Key)",
    "CLOUDINARY_API_SECRET": "Cloudinary Console > Dashboard > Product Environment Credentials (API Secret)",
    "GOOGLE_SHEETS_SPREADSHEET_ID": "the spreadsheet URL, between /d/ and /edit (GOOGLE_SPREADSHEET_ID also works)",
    "GOOGLE_APPLICATION_CREDENTIALS": ("path to a service-account JSON key (Google Cloud Console > IAM > Service "
                                       "Accounts > Keys); share the spreadsheet with its client_email as Editor"),
}


class BlockedError(Exception):
    pass


class ExportError(Exception):
    """One post could not be exported; the run continues with the next post."""


# --------------------------------------------------------------------------- configuration
def load_export_config(config_dir: Path = DEFAULT_CONFIG_DIR) -> dict:
    persistence = load_yaml(config_dir / "persistence-rules.yaml")
    prefs = load_yaml(config_dir / "content-preferences.yaml")
    gates = prefs.get("quality_gates") or {}
    if "require_human_approval_before_publishing" not in gates:
        raise ConfigError("content-preferences.yaml quality_gates.require_human_approval_before_publishing is missing")
    return {"persistence": persistence,
            "require_human_approval": bool(gates["require_human_approval_before_publishing"])}


def cloud_folder(env) -> str:
    return (env.get("CLOUDINARY_FOLDER") or "linkedin-content-automation").strip().strip("/")


def check_prerequisites(cfg: dict, env, *, provider: str | None = None, local_dir: Path | None = None,
                        cloud_factory=None, store_factory=None, content_factory=None) -> dict:
    """Every prerequisite, checked against the real services. Returns names of missing settings, never values."""
    cloud_factory = cloud_factory or (lambda: CloudinaryClient.from_env(env))
    store_factory = store_factory or (lambda: open_store(cfg["persistence"], provider, env=env, local_dir=local_dir))
    content_factory = content_factory or (lambda: content_sheet.open_content_table(cfg["persistence"], env=env))
    result = {"cloudinary": {"ok": False}, "state_store": {"ok": False}, "google_sheets": {"ok": False},
              "missing": [], "problems": []}
    missing = missing_env(env)
    if missing:
        result["missing"] += missing
    else:
        try:
            result["cloudinary"] = {"ok": True, **cloud_factory().check(), "folder": cloud_folder(env)}
        except CloudinaryUnavailable as e:
            result["problems"].append(f"Cloudinary: {e}")

    def sheets_problem(where, e):
        msg = str(e)
        names = [n for n in ("GOOGLE_SHEETS_SPREADSHEET_ID", "GOOGLE_APPLICATION_CREDENTIALS") if n in msg]
        if names and "not configured" in msg:
            result["missing"] += [n for n in names if n not in result["missing"]]
        else:
            result["problems"].append(f"{where}: {msg}")
    try:
        store = store_factory()
        result["state_store"] = {"ok": True, "provider": store.provider}
    except StorageUnavailable as e:
        sheets_problem("State store", e)
    try:
        table, title = content_factory()
        if table is None:
            result["google_sheets"] = {"ok": True, "content_tab": None, "note": "content_sheet is disabled"}
        else:
            result["google_sheets"] = {"ok": True, "content_tab": title,
                                       "spreadsheet_url": f"https://docs.google.com/spreadsheets/d/{table.gs.spreadsheet_id}",
                                       "note": "the Content tab is created on first sync if it is missing"}
    except StorageUnavailable as e:
        sheets_problem("Google Sheets", e)
    result["ok"] = not result["missing"] and not result["problems"]
    result["how_to_fix"] = {n: WHERE_TO_GET[n] for n in result["missing"]}
    return result


# --------------------------------------------------------------------------- Step 09 input
def rel(run_dir: Path, p: Path) -> str:
    return str(p.relative_to(run_dir))


def approved_posts(run_dir: Path) -> tuple[list[dict], list[dict]]:
    """(eligible, not_eligible). Eligible posts have an approved Step 09 decision and manifest."""
    d9 = step_data_dir(run_dir, "09")
    if not (d9 / "qa_report.json").is_file():
        raise BlockedError("Step 09 output missing (qa_report.json); run Step 09 first")
    eligible, skipped = [], []
    for pd in sorted((d9 / "posts").glob("post-*")):
        dec_p, man_p = pd / "final_qa_decision.json", pd / "approved_artifact_manifest.json"
        if not dec_p.is_file():
            skipped.append({"post_id": pd.name, "reason": "Step 09 has no final decision (review not finished)"})
            continue
        decision = read_json(dec_p)
        if decision.get("status") not in APPROVED or not decision.get("approved"):
            skipped.append({"post_id": pd.name, "reason": f"Step 09 status is {decision.get('status')}; only approved "
                                                          "posts are exported"})
            continue
        if not man_p.is_file():
            skipped.append({"post_id": pd.name, "reason": "approved_artifact_manifest.json is missing"})
            continue
        eligible.append({"post_id": pd.name, "decision": decision, "manifest": read_json(man_p)})
    return eligible, skipped


def verify_artifacts(run_dir: Path, post: dict) -> tuple[str, dict]:
    """The approved caption text and the Step 07 content, after checking every hash and ID."""
    m, d = post["manifest"], post["decision"]
    pid = post["post_id"]
    content = read_json(step_data_dir(run_dir, "07") / "posts" / pid / "content.json")
    errors = []
    for k in ("run_id", "post_id", "topic_id", "content_id"):
        want = run_dir.name if k == "run_id" else content.get(k)
        if m.get(k) != want or d.get(k) != want:
            errors.append(f"{k} differs between Step 07, the Step 09 decision and its manifest")
    if not m.get("approved") or m.get("status") not in APPROVED or m.get("published") or m.get("scheduled"):
        errors.append("the manifest is not an approved, unpublished Step 09 manifest")
    cap = m.get("caption") or {}
    cap_path = run_dir / cap.get("file", "")
    if not cap.get("file") or not cap_path.is_file():
        errors.append("approved caption file is missing")
    elif sha256(cap_path) != cap.get("sha256"):
        errors.append(f"caption {cap['file']} does not match the approved hash")
    for a in m.get("media") or []:
        for f in a["files"]:
            p = run_dir / f["file"]
            if not p.is_file():
                errors.append(f"{a['asset_id']}: approved file {f['file']} is missing")
            elif sha256(p) != f["sha256"]:
                errors.append(f"{a['asset_id']}: {f['file']} does not match the approved hash")
    if errors:
        raise ExportError("approved artifacts failed verification: " + "; ".join(errors))
    caption = cap_path.read_text(encoding="utf-8").strip()
    return caption, content


def topic_info(run_dir: Path, content: dict) -> dict:
    """Step 03 verified topic and Step 04 selection for the post's event."""
    eid = content.get("event_id")
    t3 = next((t for t in read_json(step_data_dir(run_dir, "03") / "verified_topics.json")["topics"]
               if t.get("event_id") == eid), {})
    s4p = step_data_dir(run_dir, "04") / "selected_topics.json"
    t4 = next((t for t in (read_json(s4p).get("topics") or []) if t.get("event_id") == eid), {}) if s4p.is_file() else {}
    fresh = t4.get("freshness_constraints") or t4.get("freshness_assessment") or {}
    return {"topic3": t3, "topic4": t4, "title": t4.get("authoritative_title") or t3.get("normalized_title")
            or content.get("normalized_topic_title"), "category": t4.get("category") or t3.get("category"),
            "score": t4.get("total_score"), "expires_at": fresh.get("use_by")}


# --------------------------------------------------------------------------- media plan
def media_plan(run_dir: Path, post_key: str, folder: str, manifest: dict, content: dict) -> list[dict]:
    """Every file to upload, in publishing order, with its stable Cloudinary public ID."""
    items, media = [], manifest.get("media") or []
    for a in media:
        files = [f for f in a["files"] if f.get("order", 1) > 0]        # order 0 = subtitles sidecar
        for f in files:
            ext = Path(f["file"]).suffix.lower().lstrip(".")
            ext = "jpg" if ext == "jpeg" else ext
            if a["kind"] == "document":
                name, rtype, mtype = "carousel.pdf", "raw", "document"
            elif a["kind"] == "video":
                name, rtype, mtype = "video.mp4", "video", "video"
            elif a["kind"] == "multi_image" or len(files) > 1:
                name, rtype, mtype = f"image-{f['order']:02d}.{ext}", "image", "image"
            else:
                sub = (content.get("creative_asset_subtype") or content.get("selected_format") or "")
                stem = "infographic" if "infographic" in sub else "image"
                name, rtype, mtype = f"{stem}.{ext}", "image", ("gif" if ext == "gif" else "image")
            # raw keeps the extension in the public ID; image and video IDs carry no extension
            public_id = f"{folder}/{post_key}/{name if rtype == 'raw' else Path(name).stem}"
            items.append({"order": len(items) + 1, "asset_id": a["asset_id"], "kind": a["kind"], "media_type": mtype,
                          "resource_type": rtype, "filename": name, "public_id": public_id, "file": f["file"],
                          "format": ext, "sha256": f["sha256"], "bytes": f.get("file_size_bytes"),
                          "width": f.get("width"), "height": f.get("height"), "pages": f.get("pages"),
                          "duration_seconds": f.get("duration_seconds"), "alt_text": a.get("alt_text"),
                          "revision": a.get("revision")})
    names = [i["public_id"] for i in items]
    if len(names) != len(set(names)):
        raise ExportError("two approved files map to the same Cloudinary public ID")
    return items


MAX_VERSIONS = 20


def versioned_ids(public_id: str):
    """`.../image`, `.../image-v2`, ... (`carousel.pdf` -> `carousel-v2.pdf`): a changed approved file gets a new
    name instead of overwriting the one an earlier export (and maybe the queue) points to."""
    stem, dot, ext = public_id.rpartition(".") if "." in public_id.rsplit("/", 1)[-1] else (public_id, "", "")
    yield public_id
    for n in range(2, MAX_VERSIONS + 1):
        yield f"{stem}-v{n}{dot}{ext}"


def upload_media(run_dir: Path, items: list[dict], state: dict, cloud, fetch) -> list[dict]:
    """Upload, or reuse an identical existing upload; then prove n8n can download the exact bytes."""
    done = state.setdefault("uploads", {})
    report = []
    for it in items:
        path = run_dir / it["file"]
        local_md5 = md5(path)
        res = how = got = None
        for pid in versioned_ids(it["public_id"]):
            prev = done.get(pid)
            if prev and prev.get("status") == "verified" and prev.get("sha256") == it["sha256"]:
                res, how = prev, "reused_verified"
                break
            existing = cloud.find(pid, it["resource_type"])
            if not existing:
                res, how = cloud.upload(path, pid, it["resource_type"]), "uploaded"
                if res.get("etag") and res["etag"] != local_md5:
                    raise ExportError(f"{pid}: Cloudinary stored different bytes (etag mismatch)")
                break
            # The Admin API omits the etag for some resources (raw files such as PDFs); then the delivered bytes
            # decide. A failed download is a delivery failure, not a difference.
            if existing.get("etag"):
                differs = existing["etag"] != local_md5
                got = None
            else:
                got = fetch(existing["secure_url"]) if existing.get("secure_url") else {"ok": False, "error": "no secure_url"}
                differs = bool(got.get("ok")) and got.get("sha256") != it["sha256"]
            if not differs:
                res, how = existing, "reused_existing"
                break
            # Different bytes under this name (the approved file changed since an earlier export): never
            # overwrite; try the next versioned name.
            got = None
        if res is None:
            raise CloudinaryConflict(f"{it['public_id']}: every versioned name up to -v{MAX_VERSIONS} holds different "
                                     "bytes; nothing was overwritten")
        if it["public_id"] != pid:
            it["superseded_public_id"] = it["public_id"]
            it["public_id"] = pid
        if how == "reused_verified":
            report.append({**res, "upload_status": how})
            continue
        url = res.get("secure_url")
        if got is None:
            got = fetch(url) if url else {"ok": False, "error": "no secure_url"}
        entry = {"order": it["order"], "asset_id": it["asset_id"], "filename": it["filename"],
                 "cloudinary_asset_id": res.get("asset_id"), "public_id": res.get("public_id", it["public_id"]),
                 "secure_url": url, "resource_type": res.get("resource_type", it["resource_type"]),
                 "delivery_type": res.get("type", "upload"), "format": res.get("format") or it["format"],
                 "bytes": res.get("bytes"), "width": res.get("width"), "height": res.get("height"),
                 "pages": res.get("pages") or it["pages"], "duration_seconds": res.get("duration") or it["duration_seconds"],
                 "version": res.get("version"), "sha256": it["sha256"], "local_file": it["file"],
                 "alt_text": it["alt_text"], "upload_status": how,
                 "delivery_check": {k: got.get(k) for k in ("ok", "http_status", "bytes", "content_type", "error")}}
        if not got.get("ok") or got.get("sha256") != it["sha256"]:
            entry["status"] = "delivery_failed"
            done[it["public_id"]] = entry
            hint = (" (Cloudinary free accounts block PDF delivery until Settings > Security > 'Allow delivery of "
                    "PDF and ZIP files' is enabled)") if it["format"] == "pdf" and got.get("http_status") in (401, 403) else ""
            reason = got.get("error") or "downloaded bytes differ from the approved file"
            raise ExportError(f"{it['public_id']}: n8n could not download the exact file ({reason}){hint}")
        entry["status"] = "verified"
        done[it["public_id"]] = entry
        report.append(entry)
    return report


def manifest_entries(uploads: list[dict], items: list[dict]) -> list[dict]:
    by_id = {i["public_id"]: i for i in items}
    out = []
    for u in sorted(uploads, key=lambda x: x["order"]):
        i = by_id[u["public_id"]]
        out.append({"order": u["order"], "media_type": i["media_type"], "resource_type": u["resource_type"],
                    "filename": i["filename"], "public_id": u["public_id"], "secure_url": u["secure_url"],
                    "format": u["format"], "alt_text": u["alt_text"], "bytes": u["bytes"], "width": u["width"],
                    "height": u["height"], "pages": u["pages"], "duration_seconds": u["duration_seconds"],
                    "sha256": u["sha256"]})
    return out


# --------------------------------------------------------------------------- Sheets
def queue_row(run_dir: Path, post: dict, content: dict, caption: str, topic: dict, manifest_json: list[dict],
              cfg: dict, now: datetime, existing: dict | None, publishing_status: str) -> dict:
    d = post["decision"]
    approval = "pending" if cfg["require_human_approval"] else "approved"
    row = {"post_id": f"{run_dir.name}/{post['post_id']}", "topic_id": content.get("topic_id"),
           "creator_id": cfg["persistence"]["creator_id"], "run_id": run_dir.name,
           "post_title": content.get("content_title"), "post_content": caption, "post_format": content.get("selected_format"),
           "hashtags": content.get("hashtags") or [], "source_urls": post["manifest"].get("source_urls") or [],
           "media_urls": [m["secure_url"] for m in manifest_json], "media_type": content.get("publishing_format"),
           "scheduled_at": None, "timezone": None, "content_expires_at": topic["expires_at"],
           "quality_status": d["status"], "approval_status": approval, "publishing_status": publishing_status,
           "publishing_attempts": 0, "last_attempt_at": None, "linkedin_post_id": None, "linkedin_post_url": None,
           "published_at": None, "error_message": None, "created_at": iso(now), "updated_at": iso(now),
           "content_id": content.get("content_id"), "topic_title": topic["title"], "topic_category": topic["category"],
           "format_subtype": content.get("creative_asset_subtype"), "media_count": len(manifest_json),
           "media_public_ids": [m["public_id"] for m in manifest_json], "media_manifest": manifest_json,
           "alt_text": next((m["alt_text"] for m in manifest_json if m.get("alt_text")), None),
           "external_link": (content.get("resource") or {}).get("url"), "topic_score": topic["score"],
           "qa_score": d.get("score"), "exported_at": iso(now) if publishing_status != "draft" else None}
    if existing:                                    # keep what n8n or a person already set
        for k in N8N_FIELDS:
            if existing.get(k) not in (None, ""):
                row[k] = existing[k]
        if existing.get("approval_status") not in (None, "pending"):
            row["approval_status"] = existing["approval_status"]
        row["created_at"] = existing.get("created_at") or row["created_at"]
    return row


def backlog_row(run_dir: Path, post: dict, content: dict, topic: dict, existing: dict | None, cfg: dict,
                now: datetime, queue_key: str, queue: dict | None = None) -> dict:
    run_id = run_dir.name
    queue = queue or {}
    fields = {"related_post_id": queue_key, "generation_status": content.get("generation_status"),
              "post_title": queue.get("post_title"), "post_format": queue.get("post_format"),
              "post_content": queue.get("post_content"), "media_urls": queue.get("media_urls"),
              "publishing_status": cfg_final_status(cfg),
              "qa_status": post["decision"]["status"], "qa_score": post["decision"].get("score"),
              "export_status": "queued", "exported_at": iso(now), "queue_reference": f"Publishing Queue!{queue_key}",
              "last_run_id": run_id, "updated_at": iso(now), "expires_at": topic["expires_at"]}
    reason = "exported to the Publishing Queue by Step 10 (not published)"
    if existing:
        row = {**existing, **fields}
        status = existing.get("status")
        path = {"selected": ["generating", "generated", "awaiting_approval"], "generating": ["generated", "awaiting_approval"],
                "generated": ["awaiting_approval"], "failed": ["generating", "generated", "awaiting_approval"]}.get(status, [])
        for to in path:
            row = transition(row, to, reason=reason, now=now, run_id=run_id)
        return row
    t3 = topic["topic3"]
    date = (t3.get("original_event_date") or {}).get("value")
    sources = [s.get("url") for s in t3.get("supporting_sources") or [] if s.get("url")]
    primary = (t3.get("primary_source") or {}).get("url") or (sources[0] if sources else None)
    row = {"topic_id": content["topic_id"], "creator_id": cfg["persistence"]["creator_id"],
           "event_fingerprint": identity.event_fingerprint(topic["title"] or "", date, topic["category"]),
           "normalized_title": topic["title"], "event_summary": (topic["topic4"].get("content_opportunity") or None),
           "category": topic["category"], "freshness_class": (t3.get("freshness_status") or {}).get("freshness_class"),
           "event_date": date, "first_discovered_at": t3.get("verified_at"), "last_verified_at": t3.get("verified_at"),
           "verification_status": t3.get("verification_status"), "verification_confidence": t3.get("verification_confidence"),
           "primary_source_url": primary, "supporting_source_urls": [u for u in sources if u != primary],
           "latest_score": topic["score"], "selection_priority": topic["topic4"].get("selection_priority"),
           "content_opportunity": topic["topic4"].get("content_opportunity"), "status": "awaiting_approval",
           "status_reason": reason, "source_run_id": run_id, "created_at": iso(now),
           "time_sensitivity": (topic["topic4"].get("freshness_constraints") or {}).get("time_sensitivity"),
           "discovery_run_ids": [run_id],
           "status_history": [{"from": None, "to": "awaiting_approval", "at": iso(now), "run_id": run_id,
                               "reason": "topic row created at export (Step 04 ran without Google Sheets)"}],
           **fields}
    return row


def cfg_final_status(cfg: dict) -> str:
    return "awaiting_approval" if cfg["require_human_approval"] else "ready_to_publish"


BACKLOG_POST_FIELDS = ("post_title", "post_format", "post_content", "media_urls", "publishing_status")


def written_ok(row: dict, stored: dict | None, keys: tuple[str, ...]) -> list[str]:
    if not stored:
        return ["row not found after writing"]
    return [k for k in keys if stored.get(k) != row.get(k)]


VERIFY_QUEUE = ("post_content", "media_manifest", "media_urls", "publishing_status", "approval_status", "hashtags",
                "content_expires_at", "qa_score")


def export_post(run_dir: Path, post: dict, cfg: dict, *, store, cloud, fetch, folder: str, now: datetime) -> dict:
    pid = post["post_id"]
    pd = step_data_dir(run_dir, STEP) / "posts" / pid
    state_p = pd / "execution_state.json"
    state = read_json(state_p) if state_p.is_file() else {"post_id": pid, "attempts": []}
    state["attempts"].append({"at": iso(now), "result": "running"})
    queue_key = f"{run_dir.name}/{pid}"
    result = {"post_id": pid, "queue_key": queue_key, "status": "failed"}

    def save(status: str, error: str | None = None):
        state["status"] = status
        state["attempts"][-1].update({"result": status, **({"error": error} if error else {})})
        state["updated_at"] = iso(utcnow())
        write_json(state_p, state)

    try:
        caption, content = verify_artifacts(run_dir, post)
        topic = topic_info(run_dir, content)
        exp = parse_instant(topic["expires_at"])
        if exp and exp <= now:
            raise ExportError(f"the topic expired at {topic['expires_at']}; an expired post is not exported")
        snap = store.read_many(["publishing_queue", "published_history", "topic_backlog"])
        existing = next((r for r in snap["publishing_queue"] if r["post_id"] == queue_key), None)
        if existing and existing.get("publishing_status") not in STEP10_PUBLISHING:
            save("handed_to_n8n")
            return {**result, "status": "handed_to_n8n", "queue_row": existing,
                    "note": f"n8n already moved this row to {existing['publishing_status']}; nothing was changed"}
        if any(h.get("topic_id") == content.get("topic_id") for h in snap["published_history"]):
            raise ExportError("this topic is already in Published History; it is not exported again")
        others = [r for r in snap["publishing_queue"] if r["post_id"] != queue_key
                  and r.get("topic_id") == content.get("topic_id") and r.get("publishing_status") in ACTIVE_ELSEWHERE]
        if others:
            raise ExportError(f"the topic is already queued as {others[0]['post_id']} "
                              f"({others[0]['publishing_status']}); not exported twice")

        items = media_plan(run_dir, f"{run_dir.name}_{pid}", folder, post["manifest"], content)
        uploads = upload_media(run_dir, items, state, cloud, fetch) if items else []
        man = manifest_entries(uploads, items)
        final_status = cfg_final_status(cfg)

        if (existing and existing.get("publishing_status") == final_status and existing.get("exported_at")
                and existing.get("media_manifest") == man and existing.get("post_content") == caption):
            b_old = next((r for r in snap["topic_backlog"] if r["topic_id"] == content.get("topic_id")), None)
            if b_old and any(b_old.get(k) in (None, "", []) for k in BACKLOG_POST_FIELDS):
                b_new = {**b_old, **{k: v for k, v in backlog_row(run_dir, post, content, topic, b_old, cfg, now,
                                                                     queue_key, existing).items()
                                     if k in BACKLOG_POST_FIELDS}, "updated_at": iso(now)}
                store.upsert("topic_backlog", [b_new], expected={b_new["topic_id"]: b_old.get("updated_at")})
                state["backlog"] = {**(state.get("backlog") or {}), "post_details": "filled"}
            save("already_exported")
            outputs = write_post_outputs(run_dir, pd, post, content, caption, topic, man, uploads, existing,
                                         {"queue": "already_exported", "backlog": state.get("backlog")}, now,
                                         "already_exported")
            return {**result, "status": "already_exported", "queue_row": existing, **outputs}

        # 1. write the row as a draft and read it back; 2. update the Topic Backlog; 3. only then mark it ready
        draft = queue_row(run_dir, post, content, caption, topic, man, cfg, now, existing, "draft")
        store.upsert("publishing_queue", [draft])
        bad = written_ok(draft, next((r for r in store.read("publishing_queue") if r["post_id"] == queue_key), None),
                         VERIFY_QUEUE)
        if bad:
            raise ExportError(f"the Publishing Queue row did not read back correctly ({', '.join(bad)})")
        state["queue"] = "draft_verified"

        backlog = store.read("topic_backlog")
        b_old = next((r for r in backlog if r["topic_id"] == content.get("topic_id")), None)
        b_new = backlog_row(run_dir, post, content, topic, b_old, cfg, now, queue_key, draft)
        store.upsert("topic_backlog", [b_new], expected={b_new["topic_id"]: (b_old or {}).get("updated_at")})
        b_stored = next((r for r in store.read("topic_backlog") if r["topic_id"] == b_new["topic_id"]), None)
        bad = written_ok(b_new, b_stored, ("status", "export_status", "queue_reference", "qa_status") + BACKLOG_POST_FIELDS)
        if bad:
            raise ExportError(f"the Topic Backlog row did not read back correctly ({', '.join(bad)})")
        state["backlog"] = {"topic_id": b_new["topic_id"], "status": b_new["status"], "created": b_old is None}

        final = {**draft, "publishing_status": final_status, "exported_at": iso(now), "updated_at": iso(now)}
        store.upsert("publishing_queue", [final])
        stored = next((r for r in store.read("publishing_queue") if r["post_id"] == queue_key), None)
        bad = written_ok(final, stored, VERIFY_QUEUE + ("exported_at",))
        if bad:
            raise ExportError(f"the final Publishing Queue row did not read back correctly ({', '.join(bad)})")
        state["queue"] = final_status
        save(final_status)
        outputs = write_post_outputs(run_dir, pd, post, content, caption, topic, man, uploads, stored,
                                     {"queue": "updated" if existing else "inserted", "backlog": state["backlog"]},
                                     now, final_status)
        return {**result, "status": final_status, "queue_row": stored, **outputs}
    except (ExportError, CloudinaryConflict, CloudinaryUnavailable, StorageUnavailable, StorageConflict, RowError,
            LifecycleError, FileNotFoundError) as e:
        save("failed", f"{type(e).__name__}: {e}")
        return {**result, "status": "failed", "error": f"{type(e).__name__}: {e}",
                "resume": "rerun export: verified uploads and written rows are reused"}


def write_post_outputs(run_dir, pd, post, content, caption, topic, man, uploads, stored_row, sheets_info, now,
                       status) -> dict:
    archive(pd, POST_OUTPUTS, "export")
    ids = {"run_id": run_dir.name, "post_id": post["post_id"], "topic_id": content.get("topic_id"),
           "content_id": content.get("content_id")}
    head = {"schema_version": SCHEMA_VERSION, **ids, "written_at": iso(now)}
    final_post = {**head, "queue_key": stored_row["post_id"], "status": status,
                  "topic_title": topic["title"], "topic_category": topic["category"], "post_title": content.get("content_title"),
                  "caption": caption, "caption_file": post["manifest"]["caption"]["file"],
                  "caption_revision": post["manifest"]["caption"]["revision"], "hashtags": content.get("hashtags") or [],
                  "publishing_format": content.get("publishing_format"), "selected_format": content.get("selected_format"),
                  "format_subtype": content.get("creative_asset_subtype"), "media_count": len(man), "media": man,
                  "source_urls": post["manifest"].get("source_urls") or [],
                  "external_link": (content.get("resource") or {}).get("url"),
                  "topic_score": topic["score"], "qa_status": post["decision"]["status"],
                  "qa_score": post["decision"].get("score"), "qa_warnings": post["decision"].get("warnings") or [],
                  "expires_at": topic["expires_at"], "publishing_status": stored_row.get("publishing_status"),
                  "approval_status": stored_row.get("approval_status"), "exported_at": stored_row.get("exported_at"),
                  "published": False, "scheduled": False,
                  "note": "n8n schedules and publishes from the Publishing Queue; this skill never does"}
    for e in validate_document(final_post, "final_post", SCHEMA):
        raise ExportError(f"final_post.json: {e}")
    for e in validate_document({"media": man}, "media_manifest_doc", SCHEMA):
        raise ExportError(f"media_manifest.json: {e}")
    write_json(pd / "final_post.json", final_post)
    (pd / "caption.md").write_text(caption + "\n", encoding="utf-8")
    write_json(pd / "media_manifest.json", man)
    write_json(pd / "cloudinary_upload_report.json", {**head, "uploads": uploads,
                                                      "not_exported": [{"asset_id": a["asset_id"],
                                                                        "reason": "approved alternative, not attached to the post"}
                                                                       for a in post["manifest"].get("alternatives") or []]})
    write_json(pd / "sheets_export_report.json", {**head, "publishing_queue": {"key": stored_row["post_id"],
                                                                                "action": sheets_info["queue"],
                                                                                "row": stored_row},
                                                  "topic_backlog": sheets_info["backlog"]})
    checks = [{"name": "approved artifacts match Step 09 hashes", "passed": True},
              {"name": "every upload downloaded and matched its SHA-256", "passed": all(u.get("delivery_check", {}).get("ok")
                                                                                        for u in uploads)},
              {"name": "Publishing Queue row read back", "passed": True},
              {"name": "not published or scheduled by this step", "passed": not stored_row.get("published_at")}]
    write_json(pd / "validation_report.json", {**head, "passed": all(c["passed"] for c in checks), "checks": checks})
    return {"outputs": rel(run_dir, pd)}


# --------------------------------------------------------------------------- run
def execution_log(store, run_dir: Path, cfg: dict, outcome: str, posts: list[dict], now: datetime) -> dict:
    rows = store.read("execution_logs")
    old = next((r for r in rows if r["run_id"] == run_dir.name), None)
    uploaded = sum(len((p.get("queue_row") or {}).get("media_public_ids") or []) for p in posts
                   if p["status"] in EXPORTED)
    row = {**(old or {"run_id": run_dir.name, "creator_id": cfg["persistence"]["creator_id"],
                      "execution_date": now.date().isoformat(), "run_reference": run_dir.name}),
           "export_status": outcome, "exported_posts": sum(p["status"] in EXPORTED for p in posts),
           "uploaded_media_count": uploaded, "export_completed_at": iso(now),
           "export_errors": [f"{p['post_id']}: {p['error']}"[:300] for p in posts if p.get("error")]}
    store.upsert("execution_logs", [row], expected={row["run_id"]: (old or {}).get("updated_at")})
    return {"run_id": row["run_id"], "export_status": outcome}


def export_run(run_dir: Path, cfg: dict, *, store, cloud, folder: str, fetch=fetch_sha256, now: datetime | None = None,
               spreadsheet_url: str | None = None, content: tuple | None = None) -> dict:
    """`content` is (table, title) of the Google Sheets Content tab, or None to leave it alone."""
    now = now or utcnow()
    sd = step_data_dir(run_dir, STEP)
    sd.mkdir(parents=True, exist_ok=True)
    eligible, skipped = approved_posts(run_dir)
    sync = (lambda: content_sheet.sync(content[0], content[1], store, cfg["persistence"]["creator_id"], now=utcnow(),
                                          metrics_columns=(cfg["persistence"].get("content_sheet") or {}).get("metrics_columns"))) \
        if content and content[0] is not None else None
    content_report = {"before": sync() if sync and eligible else None}   # Uploaded first: never re-export
    sheets_setup = store.ensure_worksheets() if eligible else None     # adds missing tabs and columns only
    results = [export_post(run_dir, p, cfg, store=store, cloud=cloud, fetch=fetch, folder=folder, now=now)
               for p in eligible]
    results += [{"post_id": s["post_id"], "status": "not_eligible", "reason": s["reason"]} for s in skipped]
    ok = [r for r in results if r["status"] in EXPORTED + ("handed_to_n8n",)]
    failed = [r for r in results if r["status"] == "failed"]
    outcome = ("no_work" if not eligible else "success" if not failed
               else "partial_failure" if ok else "failed")
    log = None
    try:                                     # a run with nothing eligible writes nothing
        log = execution_log(store, run_dir, cfg, outcome, results, now) if eligible else None
    except (StorageUnavailable, StorageConflict, RowError) as e:
        log = {"error": f"Execution Logs not updated: {e}"}
    if sync and eligible:
        try:
            content_report["after"] = sync()
        except (StorageUnavailable, StorageConflict) as e:
            content_report["after"] = {"status": "failed", "error": str(e),
                                       "retry": "python scripts/persistence/content_sheet.py sync"}
            if outcome == "success":
                outcome = "partial_failure"
    report = {"schema_version": SCHEMA_VERSION, "run_id": run_dir.name, "step": STEP, "outcome": outcome,
              "finished_at": iso(utcnow()), "spreadsheet_url": spreadsheet_url, "cloudinary_folder": folder,
              "posts": [{k: r.get(k) for k in ("post_id", "queue_key", "status", "error", "reason", "outputs")}
                        | {"publishing_status": (r.get("queue_row") or {}).get("publishing_status"),
                           "media_urls": (r.get("queue_row") or {}).get("media_urls")} for r in results],
              "sheets_setup": sheets_setup, "content_sheet": content_report, "execution_log": log, "external_api_charges": {"estimated_usd": 0.0, "paid_providers_used": [],
                                                             "note": "Cloudinary free plan and the Google Sheets API"},
              "published": False, "scheduled": False}
    write_json(sd / "export_report.json", report)
    write_json(sd / "validation_report.json", {"schema_version": SCHEMA_VERSION, "run_id": run_dir.name,
                                               "validated_at": iso(utcnow()), "outcome": outcome,
                                               "passed": outcome in ("success", "no_work"),
                                               "checks": [{"name": f"post {r['post_id']}: {r['status']}",
                                                           "passed": r["status"] != "failed",
                                                           "errors": [r["error"]] if r.get("error") else []}
                                                          for r in results]})
    write_json(sd / "execution_state.json", {"run_id": run_dir.name, "outcome": outcome, "updated_at": iso(utcnow()),
                                             "posts": {r["post_id"]: r["status"] for r in results}})
    update_step_status(run_dir, STEP, outcome)
    return {"run_id": run_dir.name, "status": outcome, "posts": report["posts"], "spreadsheet_url": spreadsheet_url}


# --------------------------------------------------------------------------- CLI
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["check", "export"])
    ap.add_argument("--run-id")
    ap.add_argument("--persistence", choices=["google_sheets", "local"])
    ap.add_argument("--local-dir", type=Path)
    ap.add_argument("--config-dir", type=Path, default=DEFAULT_CONFIG_DIR)
    ap.add_argument("--runs-dir", type=Path, default=DEFAULT_RUNS_DIR)
    args = ap.parse_args(argv)

    def emit(obj, code):
        print(json.dumps(obj, indent=2, ensure_ascii=False))
        return code

    env = runtime_env()
    try:
        cfg = load_export_config(args.config_dir)
    except (ConfigError, FileNotFoundError) as e:
        return emit({"status": "blocked", "error": str(e)}, 2)
    pre = check_prerequisites(cfg, env, provider=args.persistence, local_dir=args.local_dir)
    if args.command == "check" or not pre["ok"]:
        status = "ok" if pre["ok"] else "needs_configuration"
        if args.command == "export" and args.run_id and not pre["ok"]:
            try:
                update_step_status(resolve_run(args.run_id, args.runs_dir), STEP, "needs_configuration",
                                   missing=pre["missing"], problems=pre["problems"])
            except (ValueError, FileNotFoundError):
                pass
        return emit({"status": status, **pre}, 0 if pre["ok"] else 2)
    if not args.run_id:
        return emit({"status": "failed", "error": "export needs --run-id"}, 1)
    try:
        run_dir = resolve_run(args.run_id, args.runs_dir)
        store = open_store(cfg["persistence"], args.persistence, env=env, local_dir=args.local_dir)
        cloud = CloudinaryClient.from_env(env)
        out = export_run(run_dir, cfg, store=store, cloud=cloud, folder=cloud_folder(env),
                         spreadsheet_url=pre["google_sheets"].get("spreadsheet_url"),
                         content=content_sheet.open_content_table(cfg["persistence"], env=env))
        return emit(out, EXIT_CODES[out["status"]])
    except BlockedError as e:
        update_step_status(run_dir, STEP, "blocked", error=str(e))
        return emit({"run_id": args.run_id, "status": "blocked", "error": str(e)}, 2)
    except (ValueError, FileNotFoundError, StorageUnavailable, CloudinaryUnavailable) as e:
        return emit({"run_id": args.run_id, "status": "failed", "error": f"{type(e).__name__}: {e}"}, 1)


if __name__ == "__main__":
    sys.exit(main())
