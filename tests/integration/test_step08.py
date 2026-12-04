"""Step 08 on runs built by the real Steps 04-07 code. Claude writes the prompts and generates the images through
codex-imagegen; the Codex call is replaced here by a fake that writes Pillow images, and Step 08 checks and packs
them into a PDF."""

from __future__ import annotations

import json

import copy

import pytest
from PIL import Image
from writing_scenario import build_step06, draft, drafts, format_decision_of

from scripts.generation.assets import execute_step08
from scripts.generation.assets.execute_step08 import (BlockedError, PlanError, finalize, generate, select,
                                                      load_asset_config, prepare, produce)
from scripts.generation.writing.execute_step07 import finalize as finalize07
from scripts.generation.writing.execute_step07 import load_writing_policy
from scripts.research.config_loader import build_selection_context
from scripts.utils.run_paths import read_json, step_data_dir

PROMPT = ("Create a professional LinkedIn carousel page {i} of 7, square 1:1, for founders who build apps on AI "
          "app builders. Topic: a no-code platform is shutting down. Headline: \"The wind-down, date by date\". Facts "
          "to show, worded exactly: \"Until 5 Dec 2026: keep building\"; \"From 6 Dec 2026: building off, downloads "
          "still available\"; \"31 Dec 2026: platform closes, hosted sites offline\". Source line: \"Sources: "
          "example documentation\". Design the layout, colours, typography and illustrations yourself.")


class FakeCodex:
    """Stands in for imagegen.mjs: writes a plain image of the given size and reports it like the script does."""
    def __init__(self, size=(1080, 1350), fail=None):
        self.size, self.fail, self.calls = size, fail or {}, []

    def __call__(self, prompt_file, out, log_file, cfg, refs=()):
        iid = prompt_file.stem
        self.calls.append(iid)
        self.refs = getattr(self, "refs", {}) | {iid: [r.name for r in refs]}
        code = self.fail.get(iid)
        if code:
            return {"ok": False, "code": code, "error": "Codex refused the prompt" if code == 4 else "timed out"}
        Image.new("RGB", self.size, (40 + len(self.calls) * 10, 90, 160)).save(out)
        return {"ok": True, "out": str(out), "width": self.size[0], "height": self.size[1], "seconds": 1.0,
                "codex_version": "test", "thread_id": f"t-{len(self.calls)}"}


@pytest.fixture(autouse=True)
def ready(monkeypatch):
    monkeypatch.setattr(execute_step08, "require_prerequisites", lambda cfg: {"ready": True, "checks": []})


@pytest.fixture
def cfg():
    return load_asset_config()


def step07(tmp_path, now, fmt="document_carousel"):
    sctx = build_selection_context()
    runs, run_dir = build_step06(tmp_path, now, sctx, fmt)
    from scripts.generation.writing.execute_step07 import prepare as prepare07
    prepare07(run_dir, sctx, load_writing_policy(), runs_dir=runs, now=now)
    finalize07(run_dir, drafts(draft(format_decision_of(run_dir))), sctx, load_writing_policy(), now=now)
    return runs, run_dir


def snapshot(run_dir):
    return {p: p.read_bytes() for d in ("step-02", "step-03", "step-04", "step-05", "step-06", "step-07")
            for p in (run_dir / d).rglob("*") if p.is_file()}


def pages_of(run_dir):
    return read_json(step_data_dir(run_dir, "07") / "posts" / "post-001" / "carousel_content.json")["pages"]


def img(i, **kw):
    return {"image_id": f"page-{i}", "scene_id": None, "purpose": f"page {i}",
            "prompt": PROMPT.format(i=i), "aspect_ratio": "4:5"} | kw


def plan_for(run_dir, n, **asset):
    content = read_json(step_data_dir(run_dir, "07") / "posts" / "post-001" / "content.json")
    a = {"asset_id": "asset-01", "approach": "ai_generated", "user_allows_synthetic_imagery": True,
         "approach_reason": "every page is generated in ChatGPT from a full prompt, as the user asked",
         "images": [img(i) for i in range(1, n + 1)],
         "render": {"kind": "document", "file_format": "pdf", "pages": n}} | asset
    return {"schema_version": "1.0", "run_id": run_dir.name, "written_by": "test",
            "posts": [{"post_id": "post-001", "content_id": content["content_id"], "approach_summary": "test",
                       "assets": [a]}]}


def test_prepare_lists_the_step07_asset_and_capabilities(tmp_path, now, cfg):
    runs, run_dir = step07(tmp_path, now)
    ctx = prepare(run_dir, cfg, runs_dir=runs, now=now)
    view = read_json(step_data_dir(run_dir, "08") / "asset_generation_context.json")
    assert ctx["status"] == "prepared"
    assert view["posts"][0]["assets"][0]["asset_id"] == "asset-01"
    assert view["capabilities"]["image_generation"]["method"] == "codex_imagegen"


def test_plan_rules(tmp_path, now, cfg):
    runs, run_dir = step07(tmp_path, now)
    prepare(run_dir, cfg, runs_dir=runs, now=now)
    n = len(pages_of(run_dir))

    def refused(plan):
        with pytest.raises(PlanError) as e:
            produce(run_dir, plan, cfg, now=now)
        return e.value.errors

    p = plan_for(run_dir, n)
    del p["posts"][0]["assets"][0]["user_allows_synthetic_imagery"]   # Step 06 approved no synthetic imagery
    assert any("synthetic imagery" in x for x in refused(p))
    assert any("one generated image per page" in x for x in refused(plan_for(run_dir, n, images=[img(1)])))
    assert any("schema" in x for x in refused(plan_for(run_dir, n, approach="code_generated")))
    assert any("schema" in x for x in refused(plan_for(run_dir, n, images=[img(i, prompt="a laptop " * 10)
                                                                        for i in range(1, n + 1)])))
    p = plan_for(run_dir, n)
    p["posts"][0]["assets"].append({**copy.deepcopy(p["posts"][0]["assets"][0]), "asset_id": "asset-09",
                                    "variant_of": "asset-01", "variant_reason": "too short",
                                    "images": [img(99)]})
    errs = refused(p)
    assert any("variant_reason" in x for x in errs) and any("single image" in x for x in errs)
    assert any("candidate designs" in x for x in refused(plan_for(run_dir, n, infographic=True)))
    assert not (step_data_dir(run_dir, "08") / "generation_plan.json").exists()


def test_generate_blocks_with_the_exact_fix_when_codex_is_missing(tmp_path, now, cfg, monkeypatch):
    runs, run_dir = step07(tmp_path, now)
    prepare(run_dir, cfg, runs_dir=runs, now=now)
    produce(run_dir, plan_for(run_dir, len(pages_of(run_dir))), cfg, now=now)
    monkeypatch.undo()                                                   # the real prerequisite check
    monkeypatch.setattr(execute_step08.shutil, "which", lambda name: None)
    with pytest.raises(BlockedError) as e:
        generate(run_dir, cfg, now=now)
    assert "node" in str(e.value) and "nodejs.org" in str(e.value)


def test_generate_packs_and_hands_to_step09(tmp_path, now, cfg, monkeypatch):
    runs, run_dir = step07(tmp_path, now)
    before = snapshot(run_dir)
    prepare(run_dir, cfg, runs_dir=runs, now=now)
    n = len(pages_of(run_dir))
    step = step_data_dir(run_dir, "08")
    post = step / "posts" / "post-001"
    assert produce(run_dir, plan_for(run_dir, n), cfg, now=now)["status"] == "prompts_ready"
    assert (post / "prompts" / "page-1.txt").read_text().strip() == PROMPT.format(i=1)
    with pytest.raises(BlockedError):                                    # nothing generated yet
        finalize(run_dir, cfg, now=now)

    fake = FakeCodex(fail={"page-2": 4, "page-3": 5})
    monkeypatch.setattr(execute_step08, "run_codex", fake)
    first = generate(run_dir, cfg, now=now)
    assert first["status"] == "produced_with_errors"
    assert first["posts"][0]["assets"][0]["status"] == "generation_failed"
    assert fake.calls.count("page-3") == 2 and fake.calls.count("page-2") == 1   # only timeouts are retried
    state = read_json(post / "production_state.json")
    assert "refused" in state["images"]["page-2"]["errors"][0]
    assert not (step / "generation_report.json").exists()               # not handed to Step 09

    fake2 = FakeCodex()
    monkeypatch.setattr(execute_step08, "run_codex", fake2)
    done = generate(run_dir, cfg, now=now)
    assert sorted(fake2.calls) == ["page-2", "page-3"]                   # unchanged, valid images are reused
    assert fake2.refs["page-2"] == ["page-1.png"]                        # later pages follow page 1's style
    assert done["status"] in ("success", "success_with_warnings")
    state = read_json(post / "production_state.json")
    assert state["assets"][0]["pdf"]["pages"] == n and state["images"]["page-1"]["status"] == "reused"
    assert state["images"]["page-2"]["prompt_file"] == "prompts/page-2.txt"
    manifest = read_json(post / "asset_manifest.json")
    finals = [r for r in manifest["assets"] if r["asset_role"] == "final_publishing_asset"]
    assert [f["file_path"] for f in finals] == ["final/asset-01.pdf"] and manifest["publishing_ready"] is False
    assert finals[0]["page_count"] == n
    gen = [r for r in manifest["assets"] if r["asset_role"] == "intermediate_ai_asset"]
    assert len(gen) == n and {r["provider"] for r in gen} == {"codex_imagegen_chatgpt"}
    for name in ("generation_report.json", "validation_report.json"):
        assert (post / name).exists()

    bad = FakeCodex(size=(1200, 600))                                    # wrong aspect ratio is refused
    monkeypatch.setattr(execute_step08, "run_codex", bad)
    p2 = plan_for(run_dir, n)
    p2["posts"][0]["assets"][0]["images"][0]["prompt"] += " Use a calm mood."
    produce(run_dir, p2, cfg, rerun=True, now=now)
    again = generate(run_dir, cfg, now=now)
    assert bad.calls == ["page-1"] and again["posts"][0]["assets"][0]["status"] == "generation_failed"
    assert any((post / "history").rglob("page-1.png"))                  # the replaced image is kept, not overwritten
    assert snapshot(run_dir) == before                                   # Steps 02-07 untouched


CRITERIA = ("factual_accuracy", "information_completeness", "visual_communication", "readability",
            "visual_hierarchy", "layout_and_space", "practical_value")
FLAGS = ("unsupported_or_incorrect_fact", "missing_essential_information", "unreadable_text", "overlapping_or_clipped",
         "misleading_visual", "incorrect_logo", "excessive_decoration", "ai_generated_look", "text_only_layout", "thin_detail", "off_style",
         "differs_from_plan")


def scores_for(run_dir, table):
    """table: image_id -> (score for every criterion, {criterion: score} overrides, [raised reject flags])."""
    def entry(iid, v, extra=None, flags=()):
        return {"image_id": iid, "inspected": True, "notes": "checked every word",
                "scores": {k: v for k in CRITERIA} | (extra or {}),
                "reject_flags": {f: f in flags for f in FLAGS}}
    return {"run_id": run_dir.name, "scored_by": "test",
            "posts": [{"post_id": "post-001", "assets": [{"asset_id": "asset-09", "candidates": [
                entry(iid, *spec) for iid, spec in table.items()]}]}]}


def test_infographic_candidates_are_scored_best_selected_rest_drafts(tmp_path, now, cfg, monkeypatch):
    runs, run_dir = step07(tmp_path, now)
    prepare(run_dir, cfg, runs_dir=runs, now=now)
    n = len(pages_of(run_dir))
    post = step_data_dir(run_dir, "08") / "posts" / "post-001"
    cand = [img(f"c{k}", aspect_ratio="4:5", direction=d) for k, d in enumerate(("grid", "flow", "comparison"), 1)]
    p = plan_for(run_dir, n)
    p["posts"][0]["assets"].append({**copy.deepcopy(p["posts"][0]["assets"][0]), "asset_id": "asset-09",
                                    "variant_of": "asset-01", "variant_reason": "the user asked for an infographic",
                                    "infographic": True, "images": cand[:2],
                                    "render": {"kind": "image", "file_format": "png", "pages": 1}})
    with pytest.raises(PlanError) as e:                                  # fewer than 3 candidates is refused
        produce(run_dir, p, cfg, now=now)
    assert any("at least 3 candidate" in x for x in e.value.errors)
    p["posts"][0]["assets"][1]["images"] = cand
    produce(run_dir, p, cfg, now=now)
    monkeypatch.setattr(execute_step08, "run_codex", FakeCodex())
    out = generate(run_dir, cfg, now=now)
    assert out["status"] == "awaiting_selection"
    assert not (step_data_dir(run_dir, "08") / "generation_report.json").exists()

    with pytest.raises(PlanError):                                       # every candidate must be scored
        select(run_dir, scores_for(run_dir, {"page-c1": (9, {})}), cfg, now=now)
    # c1 scores highest but a label is clipped (a reject flag); c2 is below 85; c3 passes and wins
    table = {"page-c1": (10, {}, ["overlapping_or_clipped"]), "page-c2": (8, {}), "page-c3": (9, {})}
    with pytest.raises(PlanError) as e:                                  # nothing passes: specific problems named
        select(run_dir, scores_for(run_dir, {"page-c1": (10, {}, ["overlapping_or_clipped"]), "page-c2": (8, {}),
                                             "page-c3": (9, {"information_completeness": 4})}), cfg, now=now)
    msg = " ".join(e.value.errors)
    assert "rejected: overlapping_or_clipped" in msg and "score 80.0 is below 85" in msg
    done = select(run_dir, scores_for(run_dir, table), cfg, now=now)
    assert done["status"] in ("success", "success_with_warnings")
    sel = read_json(post / "candidate_selection.json")["assets"]["asset-09"]
    assert sel["selected"] == "page-c3" and sel["drafts"] == ["page-c1", "page-c2"]
    manifest = read_json(post / "asset_manifest.json")
    roles = {(r["asset_id"], r["asset_role"]) for r in manifest["assets"]}
    assert ("asset-09", "final_publishing_asset") in roles and manifest["counts"]["drafts"] == 2
    assert sorted(f.name for f in (post / "drafts").iterdir()) == ["asset-09-page-c1.png", "asset-09-page-c2.png"]
    # the fixed creator footer sits below the selected infographic; the generated image above is untouched
    final = next(r for r in manifest["assets"] if r["asset_id"] == "asset-09" and r["asset_role"] == "final_publishing_asset")
    assert final["footer"]["source"] == "generated_images/page-c3.png" and final["footer"]["tone"] == "dark"
    with Image.open(post / final["file_path"]) as fin, Image.open(post / "generated_images/page-c3.png") as gen:
        assert fin.width == gen.width and fin.height == gen.height + final["footer"]["height"]
        assert fin.crop((0, 0, gen.width, gen.height)).tobytes() == gen.convert("RGB").tobytes()
    assert not any(r.get("footer") for r in manifest["assets"] if r["asset_id"] == "asset-01")   # not the carousel

    again = generate(run_dir, cfg, now=now)                              # unchanged images keep the selection
    assert again["status"] in ("success", "success_with_warnings")


def test_code_renderer_is_the_backup_for_infographics_without_codex(tmp_path, now, cfg, monkeypatch):
    """A candidate with a code_spec is drawn in code; Codex is never called for it."""
    runs, run_dir = step07(tmp_path, now)
    prepare(run_dir, cfg, runs_dir=runs, now=now)
    n = len(pages_of(run_dir))
    post = step_data_dir(run_dir, "08") / "posts" / "post-001"
    spec = {"headline": "Patching is only *step one.*", "sections": [{"layout": "strip", "label": "A", "text": "b"}]}
    cand = [img(f"c{k}", direction=d, code_spec=spec | {"look": d}) for k, d in enumerate(("soft3d", "panel", "plain"), 1)]
    p = plan_for(run_dir, n)
    p["posts"][0]["assets"][0]["images"][0]["code_spec"] = spec          # a carousel page cannot be code-drawn
    with pytest.raises(PlanError) as e:
        produce(run_dir, p, cfg, now=now)
    assert any("4:5 image posts only" in x for x in e.value.errors)
    del p["posts"][0]["assets"][0]["images"][0]["code_spec"]
    p["posts"][0]["assets"].append({**copy.deepcopy(p["posts"][0]["assets"][0]), "asset_id": "asset-09",
                                    "variant_of": "asset-01", "variant_reason": "the user asked for an infographic",
                                    "infographic": True, "images": cand,
                                    "render": {"kind": "image", "file_format": "png", "pages": 1}})
    produce(run_dir, p, cfg, now=now)

    def fake_code(spec, out, spec_file):
        spec_file.write_text("{}")
        Image.new("RGB", (2160, 2700), (240, 244, 255)).save(out)
        return {"ok": True, "out": str(out), "width": 2160, "height": 2700, "attempts": 1,
                "code_assets": [{"ref": "icons8:key", "source": "https://img.icons8.com/3d-fluency/375/key.png"}]}

    codex = FakeCodex()
    monkeypatch.setattr(execute_step08, "run_codex", codex)
    monkeypatch.setattr(execute_step08, "run_code_renderer", fake_code)
    monkeypatch.setattr(execute_step08, "use_codex", lambda env=None: False)   # USE_CODEX_FOR_VISUALS=false
    monkeypatch.setattr(execute_step08, "require_prerequisites", lambda cfg: pytest.fail("Codex checked while switched off"))
    out = generate(run_dir, cfg, now=now)
    assert "needs a code_spec" in json.dumps(out)                        # the carousel cannot be drawn in code
    images = read_json(post / "production_state.json")["images"]
    assert {images[f"page-c{k}"]["tool"] for k in (1, 2, 3)} == {"code_renderer"}
    assert images["page-c1"]["code_assets"][0]["ref"] == "icons8:key"
    assert codex.calls == []                                             # Codex never called while switched off


def test_the_env_switch_reads_true_or_false():
    assert execute_step08.use_codex({}) is True                         # default: Codex
    assert execute_step08.use_codex({"USE_CODEX_FOR_VISUALS": "false"}) is False
    assert execute_step08.use_codex({"USE_CODEX_FOR_VISUALS": "ON"}) is True
    with pytest.raises(execute_step08.BlockedError):
        execute_step08.use_codex({"USE_CODEX_FOR_VISUALS": "maybe"})
