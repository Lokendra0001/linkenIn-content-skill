"""Step 09 on runs built by the real Steps 04-08 code (Step 08's Codex call replaced by a Pillow fake). Claude's review is
written here by hand; the tests check that code never approves without inspections at the current hashes, that
critical findings override the score, that corrections become new revisions, and that duplicates, outdated news
and corrupted media are caught."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest
from PIL import Image

from scripts.generation.assets import execute_step08
from scripts.generation.assets.execute_step08 import generate, load_asset_config, produce
from scripts.generation.assets.execute_step08 import prepare as prepare08
from scripts.persistence.store import open_store
from scripts.utils.run_paths import SKILL_ROOT, read_json, step_data_dir
from scripts.validation import execute_step09
from scripts.validation.execute_step09 import (BlockedError, ReviewError, load_qa_config, prepare, review)

from test_step08 import FakeCodex, pages_of, plan_for, step07  # noqa: E402  (same directory)


@pytest.fixture(autouse=True)
def ready(monkeypatch):
    ok = lambda cfg: {"ready": True, "checks": []}  # noqa: E731
    monkeypatch.setattr(execute_step08, "require_prerequisites", ok)
    monkeypatch.setattr(execute_step09, "require_prerequisites", ok)


@pytest.fixture
def cfg():
    return load_qa_config()


def store_opener(cfg, tmp_path, queue=(), published=()):
    d = tmp_path / "persist"

    def opener():
        s = open_store(cfg["selection"]["persistence"], "local", local_dir=d, env={})
        s.ensure_worksheets()
        if queue:
            s.upsert("publishing_queue", list(queue))
        if published:
            s.upsert("published_history", list(published))
        return s
    return opener


def document_run(tmp_path, now, monkeypatch):
    runs, run_dir = step07(tmp_path, now)
    acfg = load_asset_config()
    prepare08(run_dir, acfg, runs_dir=runs, now=now)
    produce(run_dir, plan_for(run_dir, len(pages_of(run_dir))), acfg, now=now)
    monkeypatch.setattr(execute_step08, "run_codex", FakeCodex())
    assert generate(run_dir, acfg, now=now)["status"] in ("success", "success_with_warnings")
    return runs, run_dir


def snapshot(run_dir):
    return {p: p.read_bytes() for d in ("step-02", "step-03", "step-04", "step-05", "step-06", "step-07", "step-08")
            for p in (run_dir / d).rglob("*") if p.is_file()}


def ctx_of(run_dir, pid="post-001"):
    return read_json(step_data_dir(run_dir, "09") / "posts" / pid / "qa_context.json")


def good_review(run_dir, ctx, **over):
    """A complete review of the current round: every target opened, every check answered."""
    req = ctx["review_requirements"]
    insp = [{"target_id": t["target_id"], "sha256": t["sha256"], "inspected": True, "method": "opened with Read",
             "observed_text": ["Check the exit before you adopt"], "notes": "text correct, layout clear"}
            for t in ctx["inspection_targets"]]
    post = {"post_id": ctx["post_id"], "caption_sha256": ctx["caption"]["sha256"],
            "caption_checks": {c: {"passed": True, "note": "checked against Step 03"} for c in req["caption_checks"]},
            "inspections": insp,
            "visual_checks": {m["asset_id"]: {c: {"passed": True, "note": "looked at every page"}
                                              for c in req["visual_checks"]} for m in ctx["media"]},
            "factual_checks": [{"segment_id": s, "statement": s, "status": "supported", "evidence": "matches the claim"}
                               for s in req["factual_segments"]],
            "coverage": [{"item": "the launch fact", "essential": True, "status": "covered", "where": ["caption"]}],
            "freshness": {"still_relevant": True, "checked_at": "2026-11-30", "method": "Step 03 window",
                          "invalidating_developments": [], "note": "within its window"},
            "duplicate_assessment": None,
            "issues": [],
            "scores": {k: {"score": 10, "note": "strong"} for k in req["criteria"]},
            "infographic_reviews": {aid: {"scores": {k: 10 for k in req["infographic_review"]["criteria"]},
                                          "reject_flags": {f: False for f in req["infographic_review"]["reject_if"]},
                                          "notes": "read every label; matches the plan"}
                                    for aid in req["infographic_review"]["assets"]},
            "corrections": None, "decision_note": "ready"} | over
    return {"schema_version": "1.0", "run_id": run_dir.name, "reviewed_by": "test", "posts": [post]}


def run_prepare(run_dir, runs, cfg, tmp_path, **kw):
    return prepare(run_dir, cfg, runs_dir=runs, store_opener=store_opener(cfg, tmp_path, **kw))


def test_correct_content_is_approved_with_exact_revisions(tmp_path, now, cfg, monkeypatch):
    runs, run_dir = document_run(tmp_path, now, monkeypatch)
    before = snapshot(run_dir)
    out = run_prepare(run_dir, runs, cfg, tmp_path)
    assert out["status"] == "awaiting_review"
    ctx = ctx_of(run_dir)
    kinds = [t["kind"] for t in ctx["inspection_targets"]]
    assert kinds.count("pdf") == 1 and kinds.count("page") == len(pages_of(run_dir))   # pages come from the PDF
    done = review(run_dir, good_review(run_dir, ctx), cfg, runs_dir=runs)
    assert done["posts"][0]["status"] == "approved" and done["posts"][0]["score"] == 100.0
    post = step_data_dir(run_dir, "09") / "posts" / "post-001"
    for name in execute_step09.POST_OUTPUTS:
        assert (post / name).is_file(), name
    m = read_json(post / "approved_artifact_manifest.json")
    assert m["approved"] and m["caption"]["revision"] == 0 and m["media"][0]["files"][0]["file"].endswith("final/asset-01.pdf")
    assert m["published"] is False and m["scheduled"] is False
    assert read_json(post / "final_qa_decision.json")["eligible_for_final_export"] is True
    assert snapshot(run_dir) == before                                   # Steps 02-08 untouched


def test_never_approves_without_inspection_at_current_hash(tmp_path, now, cfg, monkeypatch):
    runs, run_dir = document_run(tmp_path, now, monkeypatch)
    run_prepare(run_dir, runs, cfg, tmp_path)
    ctx = ctx_of(run_dir)
    r = good_review(run_dir, ctx)
    r["posts"][0]["inspections"] = r["posts"][0]["inspections"][:1]        # opened only the PDF
    with pytest.raises(ReviewError) as e:
        review(run_dir, r, cfg, runs_dir=runs)
    assert any("was not inspected" in x for x in e.value.errors)
    r = good_review(run_dir, ctx)
    r["posts"][0]["inspections"][1]["sha256"] = "0" * 64                    # claims to have seen another file
    with pytest.raises(ReviewError):
        review(run_dir, r, cfg, runs_dir=runs)
    r = good_review(run_dir, ctx)
    del r["posts"][0]["scores"]["visual_quality"]
    with pytest.raises(ReviewError):
        review(run_dir, r, cfg, runs_dir=runs)
    assert read_json(step_data_dir(run_dir, "09") / "posts" / "post-001" / "qa_state.json")["status"] == "awaiting_review"


def test_wrong_date_in_caption_is_corrected_then_reinspected(tmp_path, now, cfg, monkeypatch):
    runs, run_dir = document_run(tmp_path, now, monkeypatch)
    run_prepare(run_dir, runs, cfg, tmp_path)
    ctx = ctx_of(run_dir)
    seg = ctx["review_requirements"]["factual_segments"][0]
    fixed = ctx["caption"]["text"].replace("this week", "on 28 November") + "\n"
    r = good_review(run_dir, ctx, issues=[{"issue_id": "i1", "type": "wrong_date", "severity": "critical",
                                           "location": "caption", "description": "date differs from Step 03"}],
                    corrections={"caption": {"text": fixed, "reason": "use the verified date", "resolves": ["i1"]}})
    r["posts"][0]["factual_checks"][0] |= {"status": "incorrect"}
    out = review(run_dir, r, cfg, runs_dir=runs)
    p = out["posts"][0]
    assert p["status"] == "revision_required" and p["critical"]
    post = step_data_dir(run_dir, "09") / "posts" / "post-001"
    assert (post / "revisions" / "caption-r1.md").read_text().strip() == fixed.strip()
    assert (step_data_dir(run_dir, "07") / "posts" / "post-001" / "caption.md").read_text() != fixed  # Step 07 kept
    stale = good_review(run_dir, ctx)                                    # round-1 caption hash is now stale
    with pytest.raises(ReviewError):
        review(run_dir, stale, cfg, runs_dir=runs)
    done = review(run_dir, good_review(run_dir, ctx_of(run_dir)), cfg, runs_dir=runs)
    assert done["posts"][0]["status"] == "approved"
    m = read_json(post / "approved_artifact_manifest.json")
    assert m["caption"]["revision"] == 1 and m["caption"]["file"].endswith("revisions/caption-r1.md")
    hist = read_json(post / "correction_history.json")["rounds"]
    assert [r["round"] for r in hist] == [1, 2] and hist[0]["corrections"][0]["kind"] == "caption"


def test_poor_visual_page_is_corrected_through_codex_as_new_revision(tmp_path, now, cfg, monkeypatch):
    runs, run_dir = document_run(tmp_path, now, monkeypatch)
    run_prepare(run_dir, runs, cfg, tmp_path)
    ctx = ctx_of(run_dir)
    old_pdf = next(t for t in ctx["inspection_targets"] if t["kind"] == "pdf")
    r = good_review(run_dir, ctx, issues=[
        {"issue_id": "v1", "type": "excessive_text", "severity": "major", "location": "asset-01/page-2",
         "description": "a paragraph block, reads like a document"},
        {"issue_id": "v2", "type": "poor_visual_quality", "severity": "major", "location": "asset-01/page-2",
         "description": "flat and generic"}],
        corrections={"images": [{"target_id": "asset-01/page-2", "mode": "edit", "reason": "too much text",
                                 "resolves": ["v1", "v2"],
                                 "prompt": "Keep the headline and the three dated labels exactly; replace the paragraph "
                                           "with a visual timeline. Change nothing else."}]})
    r["posts"][0]["visual_checks"]["asset-01"]["concise_text"] = {"passed": False, "note": "page 2 is a paragraph"}
    fake = FakeCodex()
    out = review(run_dir, r, cfg, runs_dir=runs, generator=fake)
    assert out["posts"][0]["status"] == "revision_required"
    assert fake.calls == ["asset-01-page-2-r1"] and fake.refs["asset-01-page-2-r1"] == ["page-2.png"]  # edits the original
    post = step_data_dir(run_dir, "09") / "posts" / "post-001"
    assert (post / "revisions" / "asset-01-r1.pdf").is_file()
    assert (step_data_dir(run_dir, "08") / "posts" / "post-001" / "final" / "asset-01.pdf").is_file()  # previous kept
    new = ctx_of(run_dir)
    new_pdf = next(t for t in new["inspection_targets"] if t["kind"] == "pdf")
    assert new_pdf["sha256"] != old_pdf["sha256"] and new["round"] == 2
    done = review(run_dir, good_review(run_dir, new), cfg, runs_dir=runs)
    assert done["posts"][0]["status"] == "approved"
    m = read_json(post / "approved_artifact_manifest.json")
    assert m["media"][0]["revision"] == 1 and m["media"][0]["files"][0]["file"].endswith("revisions/asset-01-r1.pdf")


@pytest.mark.parametrize("issue", [
    {"issue_id": "x", "type": "prompt_leakage", "severity": "major", "location": "asset-01/page-3",
     "description": "the words 'portrait 2:3' are drawn on the page"},
    {"issue_id": "x", "type": "fake_logo", "severity": "minor", "location": "asset-01/page-1",
     "description": "an invented company logo"},
    {"issue_id": "x", "type": "misspelling", "severity": "major", "location": "asset-01/page-2",
     "description": "'Decmber'"}])
def test_blocking_issues_override_a_perfect_score(tmp_path, now, cfg, monkeypatch, issue):
    runs, run_dir = document_run(tmp_path, now, monkeypatch)
    run_prepare(run_dir, runs, cfg, tmp_path)
    out = review(run_dir, good_review(run_dir, ctx_of(run_dir), issues=[issue], give_up=True), cfg, runs_dir=runs)
    p = out["posts"][0]
    assert p["score"] == 100.0 and p["status"] == "rejected"
    m = read_json(step_data_dir(run_dir, "09") / "posts" / "post-001" / "approved_artifact_manifest.json")
    assert m["approved"] is False and m["caption"] is None and m["media"] == []


def test_missing_essential_information_and_low_score_are_not_approved(tmp_path, now, cfg, monkeypatch):
    runs, run_dir = document_run(tmp_path, now, monkeypatch)
    run_prepare(run_dir, runs, cfg, tmp_path)
    ctx = ctx_of(run_dir)
    r = good_review(run_dir, ctx, coverage=[{"item": "closing date", "essential": True, "status": "missing",
                                             "where": []}])
    out = review(run_dir, r, cfg, runs_dir=runs)
    assert out["posts"][0]["status"] == "revision_required"                 # rounds remain; Claude must correct
    assert any("missing essential" in c for c in out["posts"][0]["critical"])
    r2 = good_review(run_dir, ctx_of(run_dir), scores={k: {"score": 8, "note": "fine"}
                                                       for k in ctx["review_requirements"]["criteria"]})
    out = review(run_dir, r2, cfg, runs_dir=runs)
    assert out["posts"][0]["score"] == 80.0 and out["posts"][0]["status"] == "revision_required"


def test_unresolved_after_max_rounds_is_rejected(tmp_path, now, cfg, monkeypatch):
    runs, run_dir = document_run(tmp_path, now, monkeypatch)
    cfg = copy.deepcopy(cfg)
    cfg["qa"]["corrections"]["max_rounds"] = 1
    run_prepare(run_dir, runs, cfg, tmp_path)
    bad = {"issue_id": "m", "type": "weak_hook", "severity": "major", "location": "caption", "description": "flat"}
    out = review(run_dir, good_review(run_dir, ctx_of(run_dir), issues=[bad]), cfg, runs_dir=runs)
    assert out["posts"][0]["status"] == "rejected"


def test_corrupted_media_is_critical(tmp_path, now, cfg, monkeypatch):
    runs, run_dir = document_run(tmp_path, now, monkeypatch)
    pdf = step_data_dir(run_dir, "08") / "posts" / "post-001" / "final" / "asset-01.pdf"
    pdf.write_bytes(b"%PDF-1.4 truncated")
    out = run_prepare(run_dir, runs, cfg, tmp_path)
    assert "media: asset-01" in out["posts"][0]["technical_failures"]
    checks = {c["name"]: c for c in ctx_of(run_dir)["technical_checks"]}
    assert any("hash differs" in e or "corrupted" in e for e in checks["media: asset-01"]["errors"])


def test_duplicate_in_queue_and_outdated_news_are_rejected(tmp_path, now, cfg, monkeypatch):
    runs, run_dir = document_run(tmp_path, now, monkeypatch)
    content = read_json(step_data_dir(run_dir, "07") / "posts" / "post-001" / "content.json")
    queued = {"post_id": "2026-01-01-000000-aaaaaa/post-001", "topic_id": content["topic_id"],
              "post_title": "an earlier post", "publishing_status": "queued"}
    run_prepare(run_dir, runs, cfg, tmp_path, queue=[queued])
    ctx = ctx_of(run_dir)
    assert ctx["history"]["blocking_duplicates"] and ctx["review_requirements"]["duplicate_assessment_required"]
    out = review(run_dir, good_review(run_dir, ctx, duplicate_assessment={"is_duplicate": True,
                                                                          "note": "same topic already queued"}),
                 cfg, runs_dir=runs)
    assert out["posts"][0]["status"] == "rejected"

    (tmp_path / "b").mkdir()
    runs2, run2 = document_run(tmp_path / "b", now, monkeypatch)
    prepare(run2, cfg, runs_dir=runs2, store_opener=store_opener(cfg, tmp_path / "b"))
    old = good_review(run2, ctx_of(run2), freshness={"still_relevant": False, "checked_at": "2026-11-30",
                                                     "method": "web search", "note": "superseded by a reversal",
                                                     "invalidating_developments": ["the shutdown was cancelled"]})
    assert review(run2, old, cfg, runs_dir=runs2)["posts"][0]["status"] == "rejected"


def test_sheets_unavailable_is_reported_not_faked(tmp_path, now, cfg, monkeypatch):
    runs, run_dir = document_run(tmp_path, now, monkeypatch)

    def down():
        raise RuntimeError("Google Sheets is not configured")
    prepare(run_dir, cfg, runs_dir=runs, store_opener=down)
    ctx = ctx_of(run_dir)
    assert ctx["history"]["publishing_store"]["status"] == "unavailable"
    out = review(run_dir, good_review(run_dir, ctx), cfg, runs_dir=runs)
    assert out["posts"][0]["status"] == "approved_with_warnings"
    assert any("could not be read" in w for w in out["posts"][0]["warnings"])


def test_text_only_post_normalises_without_visual_criteria(tmp_path, now, cfg, monkeypatch):
    runs, run_dir = step07(tmp_path, now, fmt="text_post")
    acfg = load_asset_config()
    assert prepare08(run_dir, acfg, runs_dir=runs, now=now)["status"] == "no_media_required"
    run_prepare(run_dir, runs, cfg, tmp_path)
    ctx = ctx_of(run_dir)
    assert ctx["text_only"] and not ctx["inspection_targets"] and "visual_quality" not in ctx["review_requirements"]["criteria"]
    scores = {k: {"score": 9, "note": "good"} for k in ctx["review_requirements"]["criteria"]}
    scores["factual_accuracy"]["score"] = 10
    out = review(run_dir, good_review(run_dir, ctx, scores=scores, visual_checks={}), cfg, runs_dir=runs)
    qs = read_json(step_data_dir(run_dir, "09") / "posts" / "post-001" / "quality_scores.json")
    assert qs["applicable_weight"] == 75 and qs["normalized"] and out["posts"][0]["score"] == round(
        (25 + 0.9 * 50) / 75 * 100, 1)


def test_review_refuses_when_step08_is_missing(tmp_path, now, cfg):
    runs, run_dir = step07(tmp_path, now)
    with pytest.raises(BlockedError):
        prepare(run_dir, cfg, runs_dir=runs, store_opener=store_opener(cfg, tmp_path))


def test_scheduling_step_is_removed():
    steps = sorted(p.name for p in (SKILL_ROOT / "steps").glob("*.md"))
    assert len(steps) == 10 and steps[-1] == "10-final-export.md"
    assert not (SKILL_ROOT / "config" / "scheduling-rules.yaml").exists()
    assert not (SKILL_ROOT / "schemas" / "schedule.schema.json").exists()
    assert not (SKILL_ROOT / "scripts" / "scheduling").exists()
    skill = (SKILL_ROOT / "SKILL.md").read_text()
    assert "10-scheduling" not in skill and "11-final-export" not in skill
    from scripts.research.config_loader import build_selection_context
    pub = build_selection_context()["selection"]["publishing"]
    assert "min_hours_between_posts" not in pub["frequency"] and "content_priority" not in pub
    assert pub["publishing_windows"] and pub["frequency"]["default_posts_per_day"] >= 1


def test_infographic_correction_edits_the_image_and_reattaches_the_exact_footer(tmp_path, now, cfg, monkeypatch):
    from test_step08 import img, scores_for
    from scripts.generation.assets.execute_step08 import select
    runs, run_dir = step07(tmp_path, now)
    acfg = load_asset_config()
    prepare08(run_dir, acfg, runs_dir=runs, now=now)
    p = plan_for(run_dir, len(pages_of(run_dir)))
    cand = [img(f"c{k}", aspect_ratio="4:5", direction=d) for k, d in enumerate(("3d", "editorial", "diagram"), 1)]
    p["posts"][0]["assets"].append({**copy.deepcopy(p["posts"][0]["assets"][0]), "asset_id": "asset-09",
                                    "variant_of": "asset-01", "variant_reason": "the user asked for an infographic",
                                    "infographic": True, "images": cand,
                                    "render": {"kind": "image", "file_format": "png", "pages": 1}})
    produce(run_dir, p, acfg, now=now)
    monkeypatch.setattr(execute_step08, "run_codex", FakeCodex())
    generate(run_dir, acfg, now=now)
    select(run_dir, scores_for(run_dir, {"page-c1": (10, {}), "page-c2": (9, {}), "page-c3": (9, {})}), acfg, now=now)
    run_prepare(run_dir, runs, cfg, tmp_path)
    r = good_review(run_dir, ctx_of(run_dir), issues=[
        {"issue_id": "v1", "type": "misspelling", "severity": "major", "location": "asset-09",
         "description": "'Decmber'"}],
        corrections={"images": [{"target_id": "asset-09", "mode": "edit", "reason": "misspelling", "resolves": ["v1"],
                                 "prompt": "Correct 'Decmber' to 'December'. Change nothing else in the image."}]})
    fake = FakeCodex()
    out = review(run_dir, r, cfg, runs_dir=runs, generator=fake)
    assert out["posts"][0]["status"] == "revision_required"
    assert fake.refs["asset-09-r1"] == ["page-c1.png"]               # the footerless image, not the final one
    rev = step_data_dir(run_dir, "09") / "posts" / "post-001" / "revisions"
    with Image.open(rev / "asset-09-r1.png") as body, Image.open(rev / "asset-09-r1-final.png") as fin:
        assert fin.width == body.width and fin.height > body.height    # the exact footer, re-attached below
    target = next(t for t in ctx_of(run_dir)["inspection_targets"] if t["target_id"] == "asset-09")
    assert target["file"].endswith("revisions/asset-09-r1-final.png")
