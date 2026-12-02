"""Step 10 Final Export: isolated fixtures only (a temporary run, a fake Cloudinary, the local Sheets provider)."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest
from PIL import Image

from scripts.export import execute_step10 as s10
from scripts.integrations.cloudinary_storage import CloudinaryUnavailable
from scripts.persistence.store import StorageUnavailable, open_store
from scripts.utils.run_paths import write_json

NOW = datetime(2026, 12, 1, 6, 0, tzinfo=timezone.utc)
RUN = "2026-11-30-000000-test01"


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


class FakeCloud:
    """Same methods as CloudinaryClient; stores bytes so fetch can return them."""

    def __init__(self):
        self.objects, self.uploads, self.fail_on = {}, [], set()
        self.find_without_etag = False   # the real Admin API omits the etag for raw files such as PDFs

    def check(self):
        return {"cloud_name": "test", "plan": "Free", "credits_used_percent": 0}

    def _url(self, pid, rtype, fmt):
        return f"https://res.cloudinary.test/{rtype}/upload/v1/{pid}" + ("" if rtype == "raw" else f".{fmt}")

    def find(self, public_id, resource_type):
        res = self.objects.get((public_id, resource_type), {}).get("res")
        if res and self.find_without_etag:
            res = {k: v for k, v in res.items() if k != "etag"}
        return res

    def upload(self, path, public_id, resource_type):
        if any(f in public_id for f in self.fail_on):
            raise CloudinaryUnavailable("Cloudinary request failed after 3 attempts (GeneralError)")
        data = Path(path).read_bytes()
        fmt = Path(path).suffix.lstrip(".")
        res = {"asset_id": f"a-{len(self.uploads)}", "public_id": public_id, "resource_type": resource_type,
               "type": "upload", "format": fmt, "bytes": len(data), "version": 1,
               "etag": hashlib.md5(data).hexdigest(), "secure_url": self._url(public_id, resource_type, fmt)}
        self.objects[(public_id, resource_type)] = {"res": res, "data": data}
        self.uploads.append(public_id)
        return res

    def fetcher(self, status=200):
        def fetch(url):
            if status != 200:
                return {"ok": False, "http_status": status, "error": f"HTTP {status}"}
            for o in self.objects.values():
                if o["res"]["secure_url"] == url:
                    return {"ok": True, "http_status": 200, "sha256": hashlib.sha256(o["data"]).hexdigest(),
                            "bytes": len(o["data"]), "content_type": "application/octet-stream"}
            return {"ok": False, "http_status": 404, "error": "HTTP 404"}
        return fetch


def png(path: Path, color=(20, 40, 90), mode="RGB", fmt=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new(mode, (1080, 1350), color).save(path, format=fmt)
    return path


def make_run(tmp: Path, kind: str, *, status="approved", topic_id="tp-aaaaaaaaaaaa", use_by="2026-12-03T23:59:00+05:30"):
    run = tmp / "runs" / RUN
    d7 = run / "step-07" / "data" / "posts" / "post-001"
    d7.mkdir(parents=True)
    caption = "A short, real caption about an event.\n\n#Startups #ProductEngineering"
    (d7 / "caption.md").write_text(caption, encoding="utf-8")
    fmt = {"pdf": ("document", "document_carousel", "educational_carousel"),
           "image": ("image", "infographic", "infographic"), "gif": ("image", "animated_gif", "animated_gif"),
           "multi": ("multi_image", "image_series", "image_series"), "video": ("video", "short_video", "explainer"),
           "text": ("text", "text_post", None)}[kind]
    content = {"content_id": "ct-000000000001", "post_id": "post-001", "event_id": "event-001", "topic_id": topic_id,
               "content_title": "A title", "publishing_format": fmt[0], "selected_format": fmt[1],
               "creative_asset_subtype": fmt[2], "generation_status": "content_written",
               "hashtags": ["#Startups", "#ProductEngineering"], "resource": None}
    write_json(d7 / "content.json", content)
    d8 = run / "step-08" / "data" / "posts" / "post-001" / "final"
    files = []
    if kind == "pdf":
        p = d8 / "asset-01.pdf"
        p.parent.mkdir(parents=True)
        pages = [Image.new("RGB", (1080, 1350), (i * 30, 40, 90)) for i in range(3)]
        pages[0].save(p, save_all=True, append_images=pages[1:])
        files, akind = [p], "document"
    elif kind == "image":
        files, akind = [png(d8 / "asset-01.png")], "image"
    elif kind == "gif":
        files, akind = [png(d8 / "asset-01.gif", mode="P", fmt="GIF")], "image"
    elif kind == "multi":
        files, akind = [png(d8 / "asset-01-1.png"), png(d8 / "asset-01-2.png", (90, 20, 20))], "multi_image"
    elif kind == "video":
        p = d8 / "asset-01.mp4"
        p.parent.mkdir(parents=True)
        p.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"x" * 90000)
        files, akind = [p], "video"
    media = [] if kind == "text" else [{
        "asset_id": "asset-01", "kind": akind, "revision": 0, "alt_text": "Alt text for the media",
        "files": [{"order": i, "file": str(f.relative_to(run)), "sha256": sha(f), "file_size_bytes": f.stat().st_size,
                   "pages": 3 if kind == "pdf" else None} for i, f in enumerate(files, start=1)]}]
    approved = status in ("approved", "approved_with_warnings")
    ids = {"schema_version": "1.0", "run_id": RUN, "post_id": "post-001", "topic_id": topic_id,
           "content_id": "ct-000000000001"}
    d9 = run / "step-09" / "data"
    write_json(d9 / "qa_report.json", {"outcome": status})
    write_json(d9 / "posts" / "post-001" / "final_qa_decision.json",
               {**ids, "status": status, "approved": approved, "score": 94.5, "warnings": [], "published": False,
                "scheduled": False})
    write_json(d9 / "posts" / "post-001" / "approved_artifact_manifest.json",
               {**ids, "approved": approved, "status": status, "score": 94.5,
                "caption": {"file": "step-07/data/posts/post-001/caption.md", "revision": 0,
                            "sha256": sha(d7 / "caption.md")} if approved else None,
                "media": media if approved else [], "alternatives": [],
                "source_urls": ["https://example.com/news"], "published": False, "scheduled": False})
    write_json(run / "step-03" / "data" / "verified_topics.json", {"topics": [{
        "event_id": "event-001", "normalized_title": "Example event", "category": "technology",
        "original_event_date": {"value": "2026-11-29"}, "verification_status": "verified",
        "verification_confidence": "high", "verified_at": "2026-11-30T06:00:00Z",
        "supporting_sources": [{"url": "https://example.com/news"}], "freshness_status": {"freshness_class": "recent_news"}}]})
    write_json(run / "step-04" / "data" / "selected_topics.json", {"topics": [{
        "event_id": "event-001", "topic_id": topic_id, "authoritative_title": "Example event", "category": "technology",
        "total_score": 86, "selection_priority": 1,
        "freshness_constraints": {"use_by": use_by, "time_sensitivity": "time_sensitive"}}]})
    return run


@pytest.fixture
def env(tmp_path):
    cfg = s10.load_export_config()
    store = open_store(cfg["persistence"], "local", local_dir=tmp_path / "sheets")
    return cfg, store, FakeCloud()


def export(run, cfg, store, cloud, **kw):
    fetch = kw.pop("fetch", None) or cloud.fetcher()
    return s10.export_run(run, cfg, store=store, cloud=cloud, folder="lca-test", fetch=fetch, now=NOW, **kw)


def queue(store):
    return {r["post_id"]: r for r in store.read("publishing_queue")}


# --------------------------------------------------------------------------- prerequisites
def test_missing_credentials_are_named_with_where_to_get_them(env):
    cfg, store, _ = env
    secret = "do-not-print-me"

    def no_sheets():
        raise StorageUnavailable("Google Sheets is not configured: set GOOGLE_SHEETS_SPREADSHEET_ID, "
                                 "GOOGLE_APPLICATION_CREDENTIALS")
    out = s10.check_prerequisites(cfg, {"CLOUDINARY_API_SECRET": secret}, store_factory=lambda: store,
                                  content_factory=no_sheets)
    assert not out["ok"]
    assert set(out["missing"]) == {"CLOUDINARY_CLOUD_NAME", "CLOUDINARY_API_KEY", "GOOGLE_SHEETS_SPREADSHEET_ID",
                                   "GOOGLE_APPLICATION_CREDENTIALS"}
    assert all(out["how_to_fix"][n] for n in out["missing"])
    assert secret not in json.dumps(out)


def test_authentication_failures_are_reported(env):
    cfg, store, _ = env

    def bad_cloud():
        raise CloudinaryUnavailable("Cloudinary rejected the credentials (check the API key and secret)")

    def no_access():
        raise StorageUnavailable("Google Sheets denied access (403): share the spreadsheet with the service account")
    out = s10.check_prerequisites(cfg, {"CLOUDINARY_CLOUD_NAME": "c", "CLOUDINARY_API_KEY": "k",
                                        "CLOUDINARY_API_SECRET": "s"}, cloud_factory=bad_cloud, store_factory=lambda: store,
                                  content_factory=no_access)
    assert not out["ok"] and not out["missing"]
    assert any("rejected the credentials" in p for p in out["problems"])
    assert any("denied access" in p for p in out["problems"])
    ok = s10.check_prerequisites(cfg, {"CLOUDINARY_CLOUD_NAME": "c", "CLOUDINARY_API_KEY": "k",
                                       "CLOUDINARY_API_SECRET": "s"}, cloud_factory=FakeCloud, store_factory=lambda: store,
                                 content_factory=lambda: (None, None))
    assert ok["ok"] and ok["cloudinary"]["plan"] == "Free"


# --------------------------------------------------------------------------- formats
@pytest.mark.parametrize("kind, names, rtype, mtype", [
    ("pdf", ["carousel.pdf"], "raw", "document"),
    ("image", ["infographic.png"], "image", "image"),
    ("gif", ["image.gif"], "image", "gif"),
    ("multi", ["image-01.png", "image-02.png"], "image", "image"),
    ("video", ["video.mp4"], "video", "video"),
    ("text", [], None, None),
])
def test_every_format_exports_and_verifies(env, tmp_path, kind, names, rtype, mtype):
    cfg, store, cloud = env
    run = make_run(tmp_path, kind)
    out = export(run, cfg, store, cloud)
    assert out["status"] == "success", out
    row = queue(store)[f"{RUN}/post-001"]
    assert row["publishing_status"] == "ready_to_publish" and row["approval_status"] == "approved"
    assert [m["filename"] for m in row["media_manifest"]] == names
    assert [m["order"] for m in row["media_manifest"]] == list(range(1, len(names) + 1))
    assert row["media_count"] == len(names) and len(row["media_urls"]) == len(names)
    assert all(m["resource_type"] == rtype and m["media_type"] == mtype for m in row["media_manifest"])
    assert all(m["public_id"].startswith(f"lca-test/{RUN}_post-001/") for m in row["media_manifest"])
    for k in ("scheduled_at", "published_at", "linkedin_post_id", "linkedin_post_url", "last_attempt_at"):
        assert row[k] is None
    assert row["post_content"].startswith("A short, real caption") and row["hashtags"] == ["#Startups", "#ProductEngineering"]
    assert row["topic_title"] == "Example event" and row["topic_score"] == 86 and row["qa_score"] == 94.5
    assert row["content_expires_at"] == "2026-12-03T23:59:00+05:30" and row["exported_at"]
    pd = run / "step-10" / "data" / "posts" / "post-001"
    for f in s10.POST_OUTPUTS + ("execution_state.json",):
        assert (pd / f).is_file(), f
    assert json.loads((pd / "media_manifest.json").read_text()) == row["media_manifest"]
    topic = store.read("topic_backlog")[0]
    assert topic["status"] == "awaiting_approval" and topic["export_status"] == "queued"
    assert topic["queue_reference"] == f"Publishing Queue!{RUN}/post-001" and topic["status"] != "published"
    log = store.read("execution_logs")[0]
    assert log["export_status"] == "success" and log["uploaded_media_count"] == len(names)


def test_awaiting_approval_when_human_approval_is_required(env, tmp_path):
    cfg, store, cloud = env
    run = make_run(tmp_path, "image")
    out = export(run, {**cfg, "require_human_approval": True}, store, cloud)
    row = queue(store)[f"{RUN}/post-001"]
    assert out["status"] == "success" and row["publishing_status"] == "awaiting_approval"
    assert row["approval_status"] == "pending"


# --------------------------------------------------------------------------- eligibility and integrity
def test_unapproved_posts_are_not_exported(env, tmp_path):
    cfg, store, cloud = env
    run = make_run(tmp_path, "image", status="rejected")
    out = export(run, cfg, store, cloud)
    assert out["status"] == "no_work" and out["posts"][0]["status"] == "not_eligible"
    assert cloud.uploads == [] and not (tmp_path / "sheets" / "publishing_queue.json").exists()


def test_changed_media_after_approval_blocks_export(env, tmp_path):
    cfg, store, cloud = env
    run = make_run(tmp_path, "image")
    png(run / "step-08" / "data" / "posts" / "post-001" / "final" / "asset-01.png", (200, 0, 0))
    out = export(run, cfg, store, cloud)
    assert out["status"] == "failed" and "does not match the approved hash" in out["posts"][0]["error"]
    assert cloud.uploads == [] and store.read("publishing_queue") == []


def test_expired_topic_is_not_exported(env, tmp_path):
    cfg, store, cloud = env
    run = make_run(tmp_path, "image", use_by="2026-11-30T10:00:00Z")
    out = export(run, cfg, store, cloud)
    assert out["status"] == "failed" and "expired" in out["posts"][0]["error"]


def test_inaccessible_media_url_keeps_post_out_of_the_queue(env, tmp_path):
    cfg, store, cloud = env
    run = make_run(tmp_path, "pdf")
    out = export(run, cfg, store, cloud, fetch=cloud.fetcher(status=401))
    err = out["posts"][0]["error"]
    assert out["status"] == "failed" and "could not download" in err and "Allow delivery of PDF" in err
    assert store.read("publishing_queue") == []


# --------------------------------------------------------------------------- duplicates and reruns
def test_rerun_returns_existing_export_without_duplicates(env, tmp_path):
    cfg, store, cloud = env
    run = make_run(tmp_path, "multi")
    assert export(run, cfg, store, cloud)["status"] == "success"
    uploads = list(cloud.uploads)
    again = export(run, cfg, store, cloud)
    assert again["status"] == "success" and again["posts"][0]["status"] == "already_exported"
    assert cloud.uploads == uploads and len(store.read("publishing_queue")) == 1
    assert len(store.read("topic_backlog")) == 1 and len(store.read("execution_logs")) == 1


def test_existing_cloudinary_asset_is_reused_or_never_overwritten(env, tmp_path):
    cfg, store, cloud = env
    run = make_run(tmp_path, "image")
    other = png(tmp_path / "other.png", (1, 2, 3))
    pid = f"lca-test/{RUN}_post-001/infographic"
    cloud.upload(other, pid, "image")
    out = export(run, cfg, store, cloud)
    # different bytes under the name: never overwritten; the approved file goes to the next versioned name
    assert out["status"] == "success" and cloud.objects[(pid, "image")]["data"] == other.read_bytes()
    assert queue(store)[f"{RUN}/post-001"]["media_public_ids"] == [f"{pid}-v2"]
    assert cloud.objects[(f"{pid}-v2", "image")]["data"] == (run / "step-08/data/posts/post-001/final/asset-01.png").read_bytes()
    # identical bytes already uploaded (e.g. a lost state file) are reused, not uploaded again
    cloud2 = FakeCloud()
    cloud2.upload(run / "step-08/data/posts/post-001/final/asset-01.png", pid, "image")
    out = export(run, cfg, store, cloud2)
    assert out["status"] == "success" and cloud2.uploads == [pid]


def test_pdf_blocked_then_allowed_resumes_without_etag_from_lookup(env, tmp_path):
    cfg, store, cloud = env
    run = make_run(tmp_path, "pdf")
    assert export(run, cfg, store, cloud, fetch=cloud.fetcher(status=401))["status"] == "failed"
    cloud.find_without_etag = True
    out = export(run, cfg, store, cloud)
    assert out["status"] == "success" and len(cloud.uploads) == 1        # reused by SHA-256, not re-uploaded
    assert store.read("publishing_queue")[0]["publishing_status"] == "ready_to_publish"
    # without an etag, different delivered bytes are detected too: the approved file takes a versioned name
    cloud2 = FakeCloud()
    cloud2.find_without_etag = True
    cloud2.upload(png(tmp_path / "x.png"), f"lca-test/{RUN}_post-001/carousel.pdf", "raw")
    store2 = open_store(cfg["persistence"], "local", local_dir=tmp_path / "b" / "sheets")
    out2 = export(make_run(tmp_path / "b", "pdf"), cfg, store2, cloud2)
    assert out2["status"] == "success"
    assert queue(store2)[f"{RUN}/post-001"]["media_public_ids"] == [f"lca-test/{RUN}_post-001/carousel-v2.pdf"]


def test_partial_failure_resumes_from_the_failed_upload(env, tmp_path):
    cfg, store, cloud = env
    run = make_run(tmp_path, "multi")
    cloud.fail_on = {"image-02"}
    first = export(run, cfg, store, cloud)
    assert first["status"] == "failed" and store.read("publishing_queue") == []
    assert [u.rsplit("/", 1)[1] for u in cloud.uploads] == ["image-01"]
    cloud.fail_on = set()
    second = export(run, cfg, store, cloud)
    assert second["status"] == "success"
    assert [u.rsplit("/", 1)[1] for u in cloud.uploads] == ["image-01", "image-02"]   # image-01 not uploaded again


def test_same_topic_queued_under_another_post_is_a_duplicate(env, tmp_path):
    cfg, store, cloud = env
    store.ensure_worksheets()
    store.upsert("publishing_queue", [{"post_id": "older-run/post-002", "topic_id": "tp-aaaaaaaaaaaa",
                                       "publishing_status": "scheduled"}])
    out = export(make_run(tmp_path, "image"), cfg, store, cloud)
    assert out["status"] == "failed" and "already queued" in out["posts"][0]["error"]
    assert cloud.uploads == []


# --------------------------------------------------------------------------- n8n ownership
def test_rows_n8n_has_taken_over_are_not_touched(env, tmp_path):
    cfg, store, cloud = env
    run = make_run(tmp_path, "image")
    export(run, cfg, store, cloud)
    row = queue(store)[f"{RUN}/post-001"]
    store.upsert("publishing_queue", [{**row, "publishing_status": "scheduled", "scheduled_at": "2026-12-02T04:30:00Z"}])
    out = export(run, cfg, store, cloud)
    assert out["posts"][0]["status"] == "handed_to_n8n"
    after = queue(store)[f"{RUN}/post-001"]
    assert after["publishing_status"] == "scheduled" and after["scheduled_at"] == "2026-12-02T04:30:00Z"


def test_reexport_keeps_n8n_fields_human_approval_and_extra_columns(env, tmp_path):
    cfg, store, cloud = env
    run = make_run(tmp_path, "image")
    export(run, cfg, store, cloud)
    row = queue(store)[f"{RUN}/post-001"]
    store.upsert("publishing_queue", [{**row, "approval_status": "approved", "error_message": "n8n: token expired",
                                       "publishing_attempts": 2, "exported_at": None}])
    # n8n adds its own column to the tab
    path = tmp_path / "sheets" / "publishing_queue.json"
    doc = json.loads(path.read_text())
    doc["values"][0].append("n8n_run_url")
    doc["values"][1].append("https://n8n.example/run/1")
    path.write_text(json.dumps(doc))
    assert export(run, cfg, store, cloud)["status"] == "success"
    after = queue(store)[f"{RUN}/post-001"]
    assert after["approval_status"] == "approved" and after["error_message"] == "n8n: token expired"
    assert after["publishing_attempts"] == 2 and after["exported_at"]
    doc = json.loads(path.read_text())
    assert doc["values"][1][doc["values"][0].index("n8n_run_url")] == "https://n8n.example/run/1"


def test_new_schema_columns_are_appended_without_losing_data(env, tmp_path):
    cfg, store, _ = env
    store.ensure_worksheets()
    path = tmp_path / "sheets" / "publishing_queue.json"
    doc = json.loads(path.read_text())
    old_cols = doc["values"][0][:25]                         # an older header, before the Step 10 columns
    doc["values"] = [old_cols + ["owner_note"], ["old/post-001"] + [""] * 24 + ["keep me"]]
    path.write_text(json.dumps(doc))
    result = store.ensure_worksheets()
    assert "Publishing Queue" in result["headers_extended"]
    doc = json.loads(path.read_text())
    assert doc["values"][0][:26] == old_cols + ["owner_note"] and "media_manifest" in doc["values"][0]
    assert doc["values"][1][25] == "keep me"
