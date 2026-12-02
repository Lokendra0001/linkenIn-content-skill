"""Step 06 deterministic rules: configuration, capability detection and decision validation."""

import copy
import shutil

import pytest
import yaml
from format_scenario import LOCAL, ROUTES, build_step05, decision, decisions, env_with, evaluations, fcfg_for_tests

from scripts.generation.format import capability_checker
from scripts.generation.format.execute_step06 import prepare
from scripts.generation.format.format_config import load_format_config
from scripts.generation.format.result_validator import check_decisions, score_totals
from scripts.research.config_loader import DEFAULT_CONFIG_DIR, ConfigError, build_selection_context
from scripts.utils.run_paths import read_json


@pytest.fixture
def sctx():
    return build_selection_context()


@pytest.fixture
def fcfg():
    return fcfg_for_tests()


@pytest.fixture
def ready(tmp_path, now, sctx, fcfg):
    """(strategy posts, strategy_id) for a prepared run with the default local capabilities."""
    runs, run_dir = build_step05(tmp_path, now, sctx, n_selected=1)
    prepare(run_dir, sctx, fcfg, runs_dir=runs, now=now, env=env_with(*LOCAL), root=tmp_path)
    strategy = read_json(run_dir / "step-05" / "data" / "posts" / "post-001" / "content_strategy.json")
    return run_dir, {"post-001": {"strategy": strategy}}, strategy["strategy_id"]


def run_checks(ready, fcfg, d, *caps, history="partial"):
    run_dir, posts, _ = ready
    cap = capability_checker.assessment(fcfg, env=env_with(*(caps or LOCAL)))
    return check_decisions(decisions(d, run_id=run_dir.name), run_id=run_dir.name, posts=posts, fcfg=fcfg, cap=cap,
                           history_status=history)


def failed(ready, fcfg, d, check, *caps):
    _, checks = run_checks(ready, fcfg, d, *caps)
    assert checks[check], {k: v for k, v in checks.items() if v}
    return checks[check]


def ok(ready, fcfg, d, *caps):
    results, checks = run_checks(ready, fcfg, d, *caps)
    assert not any(checks.values()), {k: v for k, v in checks.items() if v}
    return results


# --------------------------------------------------------------------------- configuration
def test_real_config_loads():
    f = load_format_config()
    assert {x["id"] for x in f["formats"] if x["enabled"]} == {"text_post", "infographic", "document_carousel",
                                                                "video", "article_link"}
    assert sum(c["max_score"] for c in f["scoring"]["criteria"]) == f["scoring"]["max_total_score"] == 100
    assert f["asset_subtypes"]["timeline"]["format"] == "infographic"
    assert f["asset_subtypes"]["data_chart"]["requires_verified_data"]
    assert f["production_policy"]["allow_paid_providers"] is False


@pytest.mark.parametrize("mutate, message", [
    (lambda c: c["scoring"]["criteria"][0].update(max_score=30), "must total max_total_score"),
    (lambda c: c["asset_subtypes"]["timeline"].update(production_routes=[["no_such_tool"]]), "unknown capability"),
    (lambda c: c["formats"][0]["asset_subtypes"].append("timeline"), "more than one format"),
    (lambda c: c["formats"][0].update(media_types=["hologram"]), "unknown publishing media type"),
    (lambda c: c["generation_capabilities"][0].update(cost_class="cheap"), "cost_class"),
])
def test_invalid_config_is_refused(tmp_path, mutate, message):
    cfg = yaml.safe_load((DEFAULT_CONFIG_DIR / "format-selection.yaml").read_text())
    mutate(cfg)
    (tmp_path / "format-selection.yaml").write_text(yaml.safe_dump(cfg))
    with pytest.raises(ConfigError, match=message):
        load_format_config(tmp_path)


# --------------------------------------------------------------------------- capabilities
def test_capability_statuses(fcfg, tmp_path):
    caps = {c["capability_id"]: c for c in capability_checker.inspect_capabilities(
        fcfg, env=env_with("headless_browser_render", "hf_inference_image", "hosted_video_generation",
                           "pollinations_image"))}
    assert caps["headless_browser_render"]["status"] == "available"
    assert caps["hf_inference_image"]["status"] == "configured_unverified"   # hosted: never called
    assert caps["hf_inference_image"]["quota"] == "unknown"
    assert caps["self_hosted_image"]["status"] == "not_configured"
    assert caps["pollinations_image"]["status"] == "disabled"
    assert caps["hosted_video_generation"]["status"] == "blocked_by_policy"           # free-first
    paid_ok = copy.deepcopy(fcfg)
    paid_ok["production_policy"]["allow_paid_providers"] = True
    caps = {c["capability_id"]: c["status"] for c in capability_checker.inspect_capabilities(
        paid_ok, env=env_with("hosted_video_generation"))}
    assert caps["hosted_video_generation"] == "configured_unverified"


def test_unknown_provider_and_any_of(fcfg, tmp_path):
    f = copy.deepcopy(fcfg)
    cap = {c["id"]: c for c in f["generation_capabilities"]}
    cap["headless_browser_render"]["requires"] = []
    cap["ffmpeg_encode"]["requires"] = [{"any_of": [{"env": "NOPE"}, {"path": "tool.bin"}]}]
    (tmp_path / "tool.bin").write_text("x")
    caps = {c["capability_id"]: c for c in capability_checker.inspect_capabilities(f, env={}, root=tmp_path)}
    assert caps["headless_browser_render"]["status"] == "unknown"
    assert caps["ffmpeg_encode"]["status"] == "available" and caps["ffmpeg_encode"]["detected"] == ["path tool.bin"]
    feas = capability_checker.feasibility(f, list(caps.values()))
    assert feas["infographic"]["status"] == "unavailable"     # unknown is never usable
    assert feas["text_post"]["status"] == "available"         # no assets needed


def test_real_machine_detection_is_read_only():
    """Detection on the real machine runs without calling anything and reports every capability."""
    cap = capability_checker.assessment(load_format_config())
    assert {c["capability_id"] for c in cap["capabilities"]} >= {"headless_browser_render", "ffmpeg_encode"}
    if shutil.which("ffmpeg"):
        assert next(c for c in cap["capabilities"] if c["capability_id"] == "ffmpeg_encode")["status"] == "available"


# --------------------------------------------------------------------------- decisions: structure and scoring
def test_valid_decision_and_totals(ready, fcfg):
    results = ok(ready, fcfg, decision(fcfg, strategy_id=ready[2]))
    totals = results["post-001"]["totals"]
    assert totals["infographic"] == 85 and totals["text_post"] == 60
    assert score_totals([{"format_id": "x", "eligible": False, "scores": {}}], fcfg["scoring"]["criteria"]) == {
        "x": None}


def test_unsupported_format_rejected(ready, fcfg):
    d = decision(fcfg, strategy_id=ready[2])
    d["evaluations"].append({**d["evaluations"][0], "format_id": "animated_gif", "rejection_reason": "x"})
    assert "not a supported format" in failed(ready, fcfg, d, "formats_evaluated")[0]
    d = decision(fcfg, strategy_id=ready[2])
    d["evaluations"] = [e for e in d["evaluations"] if e["format_id"] != "video"]
    assert "video was not evaluated" in failed(ready, fcfg, d, "formats_evaluated")[0]


def test_publishing_format_and_subtype_mapping(ready, fcfg):
    # infographic may publish as a document (multi-page) with page count
    d = decision(fcfg, "infographic", strategy_id=ready[2], proposals={"infographic": ("document", "checklist")},
                 suggested_document_page_count={"min": 3, "max": 5})
    d["required_assets"][0]["asset_type"] = "document"
    ok(ready, fcfg, d)
    # a creative style is not a publishing format; subtypes cannot cross formats
    d = decision(fcfg, "infographic", strategy_id=ready[2], selected_publishing_format="infographic")
    assert "cannot publish as" in failed(ready, fcfg, d, "format_mapping")[0]
    d = decision(fcfg, "video", strategy_id=ready[2], creative_asset_subtype="timeline")
    assert "does not allow asset subtype" in failed(ready, fcfg, d, "format_mapping")[0]


def test_score_ranges(ready, fcfg):
    d = decision(fcfg, strategy_id=ready[2])
    d["evaluations"][0]["scores"]["factual_clarity"]["score"] = 11
    assert "outside 0..10" in failed(ready, fcfg, d, "scores")[0]
    d = decision(fcfg, strategy_id=ready[2])
    del d["evaluations"][0]["scores"]["visual_value"]
    assert "must score exactly" in failed(ready, fcfg, d, "scores")[0]
    d = decision(fcfg, strategy_id=ready[2])
    d["evaluations"][0]["rejection_reason"] = None
    assert "rejection_reason" in failed(ready, fcfg, d, "scores")[0]
    d = decision(fcfg, strategy_id=ready[2])
    d["evaluations"][-1].update(eligible=False, proposed_subtype=None, proposed_publishing_format=None)
    assert "leave scores empty" in failed(ready, fcfg, d, "scores")[0]
    d["evaluations"][-1]["scores"] = {}
    ok(ready, fcfg, d)


def test_selection_must_be_highest_feasible(ready, fcfg):
    d = decision(fcfg, "infographic", strategy_id=ready[2], totals={"document_carousel": 90})
    assert "select the highest-scoring" in failed(ready, fcfg, d, "selection_rank")[0]
    d = decision(fcfg, "infographic", strategy_id=ready[2], totals={"infographic": 55, **{
        f: 50 for f in ("text_post", "document_carousel", "video", "article_link")}})
    assert "below minimum_selection_score" in failed(ready, fcfg, d, "selection_rank")[0]
    # an infeasible format scoring higher does not block the best feasible one
    d = decision(fcfg, "infographic", strategy_id=ready[2], totals={"video": 95},
                 proposals={"video": ("video", "generated_footage")})
    ok(ready, fcfg, d)


def test_visual_necessity_structure(ready, fcfg):
    d = decision(fcfg, strategy_id=ready[2])
    del d["visual_necessity"]["motion"]
    assert failed(ready, fcfg, d, "decisions_schema")
    d = decision(fcfg, strategy_id=ready[2])
    d["visual_necessity"]["verdict"] = "pretty"
    assert failed(ready, fcfg, d, "decisions_schema")


@pytest.mark.parametrize("fmt, key", [("video", "scenes"), ("document_carousel", "sections"),
                                      ("article_link", "resource_url"),
                                      ("infographic", "factual_labels"),
                                      ("text_post", "use_lists")])
def test_format_specific_fields_required(ready, fcfg, fmt, key):
    d = decision(fcfg, fmt, strategy_id=ready[2])
    del d["format_requirements"][key]
    assert failed(ready, fcfg, d, "decisions_schema")


def test_conditional_counts(ready, fcfg):
    d = decision(fcfg, "video", strategy_id=ready[2], suggested_duration_range=None)
    assert "video only" in failed(ready, fcfg, d, "asset_counts")[0]
    d = decision(fcfg, "infographic", strategy_id=ready[2], suggested_duration_range={"min_seconds": 5,
                                                                                       "max_seconds": 9})
    assert "video only" in failed(ready, fcfg, d, "asset_counts")[0]
    d = decision(fcfg, "document_carousel", strategy_id=ready[2], suggested_document_page_count=None)
    assert "documents only" in failed(ready, fcfg, d, "asset_counts")[0]


# --------------------------------------------------------------------------- feasibility, fallback
def test_unavailable_capability_and_free_first(ready, fcfg):
    d = decision(fcfg, "infographic", strategy_id=ready[2])
    assert "not usable" in failed(ready, fcfg, d, "feasibility", "ffmpeg_encode")[0]   # no renderer
    gen = decision(fcfg, "video", strategy_id=ready[2], proposals={"video": ("video", "generated_footage")},
                   totals={"video": 90},
                   synthetic_imagery={"used": True, "disclosure_required": True, "note": "AI video"})
    gen["generation_approach"]["route"] = ROUTES["generated_footage"]
    gen["required_assets"][0]["generation"] = "ai_generated"
    # paid hosted video is blocked by policy even with credentials present
    assert "not usable" in failed(ready, fcfg, gen, "feasibility", *LOCAL, "hosted_video_generation")[0]
    d = decision(fcfg, "infographic", strategy_id=ready[2])
    d["generation_approach"]["route"] = ["ffmpeg_encode"]
    assert "not a configured route" in failed(ready, fcfg, d, "feasibility")[0]


def test_fallback_rules(ready, fcfg):
    sid = ready[2]
    assert "requires a fallback" in failed(ready, fcfg, decision(fcfg, "infographic", strategy_id=sid,
                                                                 fallback=None), "fallback")[0]
    ok(ready, fcfg, decision(fcfg, "text_post", strategy_id=sid))          # text needs no fallback
    same = decision(fcfg, "infographic", strategy_id=sid)
    same["fallback"].update(format_id="infographic", publishing_format="image", asset_subtype="decision_framework",
                            route=["headless_browser_render"])
    assert "repeats the primary" in failed(ready, fcfg, same, "fallback")[0]
    video_fb = decision(fcfg, "infographic", strategy_id=sid)
    video_fb["fallback"].update(format_id="video", publishing_format="video", asset_subtype="animated_workflow",
                                route=["hyperframes_render"])
    ok(ready, fcfg, video_fb)
    assert "available now" in failed(ready, fcfg, video_fb, "fallback", "headless_browser_render")[0]
    weak = decision(fcfg, "infographic", strategy_id=sid, totals={"text_post": 40})
    assert "scoring at least" in failed(ready, fcfg, weak, "fallback")[0]


# --------------------------------------------------------------------------- facts
def test_claim_references(ready, fcfg):
    sid = ready[2]
    assert "not an approved claim" in failed(ready, fcfg, decision(
        fcfg, strategy_id=sid, approved_claim_references=["event-001-c9"]), "claim_references")[0]
    d = decision(fcfg, strategy_id=sid)
    d["required_assets"][0]["claim_ids"] = ["event-001-c3"]             # unverified, excluded in Step 04/05
    assert "excluded claim event-001-c3" in failed(ready, fcfg, d, "claim_references")[0]
    assert "is empty" in failed(ready, fcfg, decision(fcfg, strategy_id=sid, approved_claim_references=[]),
                                "claim_references")[0]


def test_chart_data_must_be_supported(ready, fcfg):
    chart = {"infographic": ("image", "data_chart")}
    d = decision(fcfg, "infographic", strategy_id=ready[2], proposals=chart)
    assert "chart_data" in failed(ready, fcfg, d, "chart_data")[0]
    d["format_requirements"]["chart_data"] = [{"label": "Speed vs rivals", "value": "10x", "claim_id": "event-001-c2"}]
    assert "does not appear" in failed(ready, fcfg, d, "chart_data")[0]
    d["format_requirements"]["chart_data"] = [{"label": "Speed", "value": "ten times", "claim_id": "event-001-c2"}]
    ok(ready, fcfg, d)


def test_timeline_and_resource_url(ready, fcfg):
    d = decision(fcfg, "infographic", strategy_id=ready[2], proposals={"infographic": ("image", "timeline")})
    assert failed(ready, fcfg, d, "timeline")
    d["format_requirements"]["timeline_events"] = [{"date_label": "Monday", "event": "Launch",
                                                    "claim_ids": ["event-001-c1"]}]
    ok(ready, fcfg, d)
    link = decision(fcfg, "article_link", strategy_id=ready[2])
    link["format_requirements"]["resource_url"] = "https://elsewhere.example/post"
    assert failed(ready, fcfg, link, "resource_url")


def test_synthetic_imagery_and_fake_assets(ready, fcfg):
    d = decision(fcfg, "infographic", strategy_id=ready[2])
    d["required_assets"][0]["generation"] = "ai_generated"
    assert "must be True" in failed(ready, fcfg, d, "synthetic_imagery")[0]
    d["synthetic_imagery"]["used"] = True
    d["required_assets"][0]["purpose"] = "Generate the Acme logo on a server rack"
    assert "logo" in failed(ready, fcfg, d, "synthetic_imagery")[0]
    official = decision(fcfg, "video", strategy_id=ready[2],
                        proposals={"video": ("video", "product_demonstration")})
    official["generation_approach"]["route"] = ["authentic_asset_retrieval", "ffmpeg_encode"]
    assert "authentic source" in failed(ready, fcfg, official, "synthetic_imagery")[0]


def test_no_design_prescription_and_history(ready, fcfg):
    d = decision(fcfg, strategy_id=ready[2])
    d["format_requirements"]["visual_takeaways"] = ["Headline at 48px in #1A73E8"]
    assert failed(ready, fcfg, d, "design_prescription")
    d = decision(fcfg, strategy_id=ready[2], history_assessment="Checked all recent posts.")
    assert failed(ready, fcfg, d, "history")


def test_identity_must_match(ready, fcfg):
    assert failed(ready, fcfg, decision(fcfg, strategy_id="st-000000000000"), "posts_covered")
    assert failed(ready, fcfg, decision(fcfg, post_id="post-002", strategy_id=ready[2]), "posts_covered")


# --------------------------------------------------------------------------- visual subtypes
def test_glob_requirement_finds_a_versioned_plugin(fcfg, tmp_path):
    f = copy.deepcopy(fcfg)
    cap = next(c for c in f["generation_capabilities"] if c["id"] == "codex_imagegen")
    cap["requires"] = [{"glob": str(tmp_path / "*" / "imagegen.mjs")}]
    status = lambda: next(c["status"] for c in capability_checker.inspect_capabilities(f, env={}, root=tmp_path)
                          if c["capability_id"] == "codex_imagegen")
    assert status() == "not_configured"
    (tmp_path / "0.1.0").mkdir()
    (tmp_path / "0.1.0" / "imagegen.mjs").write_text("x")
    assert status() == "available"


def test_images_are_infographics_only(ready, fcfg):
    """User's decision 2026-12-02: a picture post is always an infographic; editorial images, illustrations and
    image series are disabled and can be neither evaluated nor selected."""
    f = load_format_config()
    assert not any(x["enabled"] for x in f["formats"] if x["id"] in ("single_image", "multi_image"))
    assert [x["id"] for x in f["formats"] if x["enabled"] and "image" in x["media_types"]] == ["infographic"]
    d = decision(fcfg, strategy_id=ready[2])
    d["evaluations"].append({**d["evaluations"][0], "format_id": "single_image",
                             "proposed_publishing_format": "image", "proposed_subtype": "editorial_image"})
    assert "single_image is disabled" in " ".join(failed(ready, fcfg, d, "formats_evaluated"))


# --------------------------------------------------------------------------- format bias guards
def _bias(ready, fcfg, d, recent=()):
    run_dir, posts, _ = ready
    cap = capability_checker.assessment(fcfg, env=env_with(*LOCAL))
    _, checks = check_decisions(decisions(d, run_id=run_dir.name), run_id=run_dir.name, posts=posts, fcfg=fcfg,
                                cap=cap, history_status="partial", recent_formats=list(recent))
    return checks["format_bias"]


def test_an_infographic_needs_real_structure(ready, fcfg):
    d = decision(fcfg, "infographic", strategy_id=ready[2])
    assert not _bias(ready, fcfg, d)
    d["visual_necessity"]["multiple_stages"]["applies"] = False      # one central message only
    assert "needs real structure" in _bias(ready, fcfg, d)[0]


def test_a_third_infographic_in_a_row_needs_a_reason(ready, fcfg):
    d = decision(fcfg, "infographic", strategy_id=ready[2])
    recent = [{"selected_format": "infographic", "created_at": f"2026-11-2{i}T00:00:00Z"} for i in (1, 2)]
    assert "last 2 posts were all infographic" in _bias(ready, fcfg, d, recent)[0]
    assert not _bias(ready, fcfg, d, [{"selected_format": "text_post", "created_at": "2026-11-23T00:00:00Z"},
                                      *recent][:2])        # only the latest two count; here they differ
    d["repeat_format_reason"] = "Three verified benchmarks across four vendors: only a comparison shows them."
    assert not _bias(ready, fcfg, d, recent)


def test_scores_copied_from_an_earlier_run_are_refused(ready, fcfg):
    d = decision(fcfg, "infographic", strategy_id=ready[2])
    totals = score_totals(d["evaluations"], fcfg["scoring"]["criteria"])
    recent = [{"selected_format": "text_post", "created_at": "2026-11-20T00:00:00Z", "format_totals": totals}]
    assert "identical to an earlier run" in _bias(ready, fcfg, d, recent)[0]


@pytest.fixture
def ready2(ready):
    """Two posts in one run: the prepared strategy, and a copy of it standing in as post-002."""
    run_dir, posts, sid = ready
    second = {**posts["post-001"]["strategy"], "post_id": "post-002"}
    return run_dir, {**posts, "post-002": {"strategy": second}}


def _bias2(ready2, fcfg, *ds):
    run_dir, posts = ready2
    cap = capability_checker.assessment(fcfg, env=env_with(*LOCAL))
    _, checks = check_decisions(decisions(*ds, run_id=run_dir.name), run_id=run_dir.name, posts=posts, fcfg=fcfg,
                                cap=cap, history_status="partial", recent_formats=[])
    return checks["format_bias"]


def _pair(ready2, fcfg, first, second, totals2=None):
    _, posts = ready2
    return (decision(fcfg, first, strategy_id=posts["post-001"]["strategy"]["strategy_id"]),
            decision(fcfg, second, post_id="post-002", strategy_id=posts["post-002"]["strategy"]["strategy_id"],
                     totals=totals2))


def test_one_run_mixes_formats_unless_a_reason_is_given(ready2, fcfg):
    a, b = _pair(ready2, fcfg, "infographic", "text_post")
    assert not _bias2(ready2, fcfg, a, b)
    a, b = _pair(ready2, fcfg, "infographic", "infographic", totals2={"infographic": 88})
    assert any("already use infographic" in e for e in _bias2(ready2, fcfg, a, b))
    b["repeat_format_reason"] = "Both stories are dated release sequences: only a timeline shows either."
    assert not _bias2(ready2, fcfg, a, b)


def test_identical_totals_within_a_run_are_refused(ready2, fcfg):
    a, b = _pair(ready2, fcfg, "infographic", "infographic")
    b["repeat_format_reason"] = "Both are workflows."
    assert any("identical to another post's" in e for e in _bias2(ready2, fcfg, a, b))


def test_stock_score_notes_are_refused(ready, fcfg):
    d = decision(fcfg, "infographic", strategy_id=ready[2])
    for v in d["evaluations"][1]["scores"].values():
        v["note"] = "Judged against the strategy."
    assert "reuse one stock note" in _bias(ready, fcfg, d)[0]


@pytest.fixture
def ready3(ready):
    """A full run of three posts (copies of the prepared strategy as post-002 and post-003)."""
    run_dir, posts, _ = ready
    more = {p: {"strategy": {**posts["post-001"]["strategy"], "post_id": p}} for p in ("post-002", "post-003")}
    return run_dir, {**posts, **more}


def _run3(ready3, fcfg, plan):
    """plan: [(selected, totals, extra)] for post-001..003."""
    _, posts = ready3
    ds = []
    for i, (sel, totals, extra) in enumerate(plan, start=1):
        pid = f"post-00{i}"
        d = decision(fcfg, sel, post_id=pid, strategy_id=posts[pid]["strategy"]["strategy_id"], totals=totals)
        d.update(extra)
        ds.append(d)
    return _bias2(ready3, fcfg, *ds), ds


def test_a_full_run_has_exactly_one_video(ready3, fcfg):
    two_info = "Both stories are structured: a benchmark comparison and a dated rollout."
    ok_plan = [("video", {"video": 88}, {}), ("infographic", {"infographic": 86}, {"repeat_format_reason": two_info}),
               ("text_post", {"text_post": 84}, {})]
    errs, _ = _run3(ready3, fcfg, ok_plan)
    assert not errs
    errs, _ = _run3(ready3, fcfg, [("infographic", {"infographic": 88}, {}), ("text_post", {"text_post": 86}, {}),
                                   ("document_carousel", {"document_carousel": 84}, {})])
    assert any("exactly 1 video" in e for e in errs)
    errs, _ = _run3(ready3, fcfg, [("video", {"video": 88}, {}), ("video", {"video": 86}, {}),
                                   ("text_post", {"text_post": 84}, {})])
    assert any("allows 1 video" in e for e in errs)


def test_at_most_two_infographics_per_run(ready3, fcfg):
    errs, _ = _run3(ready3, fcfg, [("video", {"video": 88}, {}), ("infographic", {"infographic": 86}, {}),
                                   ("infographic", {"infographic": 84}, {})])
    assert not any("allows" in e for e in errs)                     # two are allowed
    run_dir, posts = ready3
    four = {**posts, "post-004": {"strategy": {**posts["post-001"]["strategy"], "post_id": "post-004"}}}
    errs, _ = _run3((run_dir, four), fcfg, [("video", {"video": 88}, {}), ("infographic", {"infographic": 86}, {}),
                                            ("infographic", {"infographic": 84}, {}),
                                            ("infographic", {"infographic": 82}, {})])
    assert any("allows 2 infographic" in e for e in errs)


def test_the_video_may_go_to_a_post_where_it_is_not_the_top_total_only_with_mix_reason(ready3, fcfg):
    _, posts = ready3
    cap = capability_checker.assessment(fcfg, env=env_with(*LOCAL))
    ds = [decision(fcfg, "infographic", strategy_id=posts["post-001"]["strategy"]["strategy_id"],
                   totals={"infographic": 90}),
          decision(fcfg, "video", post_id="post-002", strategy_id=posts["post-002"]["strategy"]["strategy_id"],
                   totals={"video": 80, "text_post": 86}),
          decision(fcfg, "text_post", post_id="post-003", strategy_id=posts["post-003"]["strategy"]["strategy_id"],
                   totals={"text_post": 84})]
    run = lambda: check_decisions(decisions(*ds, run_id=ready3[0].name), run_id=ready3[0].name, posts=posts,
                                  fcfg=fcfg, cap=cap, history_status="partial", recent_formats=[])[1]
    assert any("select the highest-scoring" in e for e in run()["selection_rank"])
    ds[1]["mix_reason"] = "A launch with a real logo and three headline numbers: motion lands them in rhythm."
    assert not run()["selection_rank"]
    ds[1]["evaluations"] = evaluations("video", fcfg, {"video": 50, "text_post": 86})   # below the minimum (60)
    assert any("below minimum_selection_score" in e for e in run()["selection_rank"])
