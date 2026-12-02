"""Each deterministic Step 07 rule, against strategies and format decisions from real Step 05/06 runs."""

from __future__ import annotations

import copy

import pytest
from writing_scenario import C1, build_step06, draft, drafts, format_decision_of, m

from scripts.generation.writing.content_validator import check_drafts
from scripts.generation.writing.execute_step07 import load_writing_policy
from scripts.research.config_loader import build_selection_context
from scripts.utils.run_paths import read_json, step_data_dir

CACHE: dict[str, tuple] = {}


@pytest.fixture
def policy():
    return load_writing_policy()


@pytest.fixture
def run(tmp_path_factory, now):
    """(strategy, format_decision) for a format, built once per format."""
    def get(fmt="document_carousel"):
        if fmt not in CACHE:
            _, run_dir = build_step06(tmp_path_factory.mktemp(fmt), now, build_selection_context(), fmt)
            strategy = read_json(step_data_dir(run_dir, "05") / "posts" / "post-001" / "content_strategy.json")
            CACHE[fmt] = (run_dir.name, strategy, format_decision_of(run_dir))
        run_id, strategy, fd = CACHE[fmt]
        return run_id, copy.deepcopy(strategy), copy.deepcopy(fd)
    return get


def errors(run, policy, fmt="document_carousel", *, edit_strategy=None, edit_fd=None, history="partial", **over):
    run_id, strategy, fd = run(fmt)
    if edit_strategy:
        edit_strategy(strategy)
    if edit_fd:
        edit_fd(fd)
    d = draft(fd)
    for k, v in over.items():
        if getattr(v, "field_edit", False):        # edit a copy of that field in place
            x = copy.deepcopy(d[k])
            v(x)
            d[k] = x
        else:
            d[k] = v(d) if callable(v) else v
    results, checks = check_drafts(drafts(d, run_id=run_id), run_id=run_id,
                                   posts={"post-001": {"strategy": strategy, "format_decision": fd}}, policy=policy,
                                   history_status=history)
    return {k: v for k, v in checks.items() if v}, results


def with_draft(fn):
    """An override that edits a copy of the field it is passed for."""
    fn.field_edit = True
    return fn


# --------------------------------------------------------------------------- valid drafts
@pytest.mark.parametrize("fmt", ["text_post", "infographic", "document_carousel",
                                 "video", "article_link"])
def test_valid_draft_passes_for_every_format(run, policy, fmt):
    found, results = errors(run, policy, fmt)
    assert found == {}
    assert results["post-001"]["warnings"] == []


# --------------------------------------------------------------------------- identity and format
def test_format_cannot_change(run, policy):
    found, _ = errors(run, policy, publishing_format="image")
    assert "identity" in found or "drafts_schema" in found


def test_wrong_format_decision_id(run, policy):
    assert "identity" in errors(run, policy, format_decision_id="fd-000000000000")[0]


def test_text_post_cannot_carry_visual_assets(run, policy):
    _, _, fd_img = run("infographic")
    found, _ = errors(run, policy, "text_post", visual_assets=draft(fd_img)["visual_assets"])
    assert "drafts_schema" in found


def test_video_requires_scenes(run, policy):
    assert "drafts_schema" in errors(run, policy, "video", video=None)[0]


def test_document_requires_pages(run, policy):
    assert "drafts_schema" in errors(run, policy, "document_carousel", carousel=None)[0]


def test_article_requires_resource(run, policy):
    assert "drafts_schema" in errors(run, policy, "article_link", resource=None)[0]


# --------------------------------------------------------------------------- caption
def test_caption_length_limit(run, policy):
    long = draft(run()[2])["caption"] + " filler" * 500
    assert any("characters" in e for e in errors(run, policy, caption=long)[0]["caption"])


def test_a_text_post_is_two_to_four_lines(run, policy):
    longer = lambda d: d["caption"].replace("#Databases", "Second detail line.\n\nThird detail line.\n\n#Databases")
    found = errors(run, policy, "text_post", caption=longer)[0]
    assert any("2-4 lines" in e for e in found["caption"])
    assert "caption" not in errors(run, policy, "infographic", caption=longer)[0]
    one = lambda d: "Acme launched an orbital database this week. Which exit criterion do you check first when you evaluate a database? #Databases"
    assert any("2-4 lines" in e for e in errors(run, policy, "text_post", caption=one)[0]["caption"])


def test_hashtag_limits(run, policy):
    tags = ["#A", "#B", "#C", "#D"]
    found = errors(run, policy, hashtags=tags, caption=lambda d: d["caption"] + " " + " ".join(tags[1:]))[0]
    assert any("hashtags" in e for e in found["caption"])
    assert "not in the caption" in errors(run, policy, hashtags=["#Elsewhere"])[0]["caption"][0]


def test_hook_and_cta_must_be_in_caption(run, policy):
    found = errors(run, policy, hook={"text": "Not in the caption.", "approach": "x", "claim_ids": []})[0]
    assert any("hook" in e for e in found["caption"])
    found = errors(run, policy, cta={"used": True, "text": "Missing CTA?", "approach": "question"})[0]
    assert any("cta" in e for e in found["caption"])


def test_zero_hashtags_allowed(run, policy):
    assert errors(run, policy, hashtags=[], caption=lambda d: d["caption"].replace("\n\n#Databases", ""))[0] == {}


# --------------------------------------------------------------------------- claims and evidence
def test_unknown_claim_reference(run, policy):
    found = errors(run, policy, hook={"text": "Acme launched an orbital database this week.", "approach": "x",
                                      "claim_ids": ["event-009-c9"]})[0]
    assert "not an approved claim" in found["claim_references"][0]


def test_excluded_claim_reference_and_text(run, policy):
    found = errors(run, policy, claim_content_mapping=with_draft(
        lambda d: d.append(m("seg-x", "caption", "Topic 1 fact number 1", "event-001-c3"))))[0]
    assert "excluded claim" in found["claim_references"][0]
    found = errors(run, policy, caption=lambda d: d["caption"] + "\nAcme's founder is under investigation.")[0]
    assert "excluded_content" in found


def test_statement_must_appear_where_mapped(run, policy):
    found = errors(run, policy, claim_content_mapping=with_draft(
        lambda d: d.__setitem__(0, {**d[0], "statement": "A sentence that is not in the caption"})))[0]
    assert "verbatim" in found["claim_mapping"][0]


def test_evidence_must_support_the_claim(run, policy):
    found = errors(run, policy, claim_content_mapping=with_draft(
        lambda d: d.__setitem__(0, {**d[0], "evidence_ids": ["ev-000001000002"]})))[0]
    assert "does not support" in found["claim_mapping"][0]


def test_mapped_url_must_be_evidence_url(run, policy):
    found = errors(run, policy, claim_content_mapping=with_draft(
        lambda d: d.__setitem__(0, {**d[0], "source_urls": ["https://elsewhere.example/x"]})))[0]
    assert "claim_mapping" in found and "source_urls" in found


def test_visual_claims_must_be_traced(run, policy):
    found = errors(run, policy, claim_content_mapping=with_draft(
        lambda d: d.__setitem__(slice(None), [x for x in d if x["location"] == "caption"])))[0]
    assert any("no mapping entry traces it" in e for e in found["claim_mapping"])


def test_allegations_are_refused(run, policy):
    found = errors(run, policy, claim_content_mapping=with_draft(
        lambda d: d.__setitem__(0, {**d[0], "statement_type": "allegation"})))[0]
    assert "allegations" in found["claim_mapping"][0]


def test_required_attribution_is_preserved(run, policy):
    found = errors(run, policy, claim_content_mapping=with_draft(
        lambda d: d.__setitem__(1, {**d[1], "attribution_text": None})))[0]
    assert "attribution" in found["attributions"][0]
    found = errors(run, policy, source_attributions=[])[0]
    assert "source_attributions lacks" in found["attributions"][0]


def test_research_limitation_is_preserved(run, policy):
    def qualify(s):
        s["approved_claims"][0]["qualification"] = "preprint, not peer reviewed"
    found = errors(run, policy, edit_strategy=qualify)[0]
    assert any("limitation" in e for e in found["claim_mapping"])
    ok = errors(run, policy, edit_strategy=qualify, claim_content_mapping=with_draft(
        lambda d: [x.__setitem__("limitation", "preprint, not peer reviewed") for x in d if x["claim_id"] == C1]))[0]
    assert ok == {}


# --------------------------------------------------------------------------- briefs and assets
def test_missing_creative_brief(run, policy):
    assert "drafts_schema" in errors(run, policy, creative_briefs=[])[0]          # a document needs a brief
    found = errors(run, policy, "infographic", creative_briefs=with_draft(
        lambda d: d[0].__setitem__("asset_id", "asset-99")))[0]
    assert any("no creative brief for asset-01" in e for e in found["creative_briefs"])


def test_brief_must_cover_all_asset_text(run, policy):
    found = errors(run, policy, creative_briefs=with_draft(
        lambda d: d[0].__setitem__("text_locations", d[0]["text_locations"][:1])))[0]
    assert "omits text locations" in found["creative_briefs"][0]


def test_brief_route_follows_step06(run, policy):
    found = errors(run, policy, creative_briefs=with_draft(
        lambda d: d[0]["generation_constraints"].__setitem__("route", ["hf_inference_image"])))[0]
    assert "route" in found["creative_briefs"][0]


def test_image_content_brief_only_when_ai_imagery_approved(run, policy):
    icb = {"main_subject": "A server room", "environment": "x", "visual_concept": "x", "objects": [],
           "actions_or_relationships": [], "audience_response": "x", "rendering": "illustration",
           "factual_restrictions": ["x"], "text_exclusions": ["no text"], "brand_asset_requirements": []}
    found = errors(run, policy, "infographic", creative_briefs=with_draft(
        lambda d: d[0].__setitem__("image_content_brief", icb)))[0]
    assert "approved no AI imagery" in found["creative_briefs"][0]


def test_missing_brand_asset_requirement(run, policy):
    def needs_logo(fd):
        fd["required_source_assets"] = [{"kind": "official_logo", "subject": "Acme", "purpose": "identify",
                                         "required": True, "usage_note": "official press kit"}]
    found = errors(run, policy, "infographic", edit_fd=needs_logo)[0]
    assert "Acme" in found["brand_assets"][0]
    logo = {"brand": "Acme", "asset_type": "official_logo", "purpose": "identify", "authenticity_required": True,
            "preferred_source": "Acme press kit", "usage_restrictions": None}
    assert errors(run, policy, "infographic", edit_fd=needs_logo, required_brand_assets=[logo])[0] == {}
    found = errors(run, policy, "infographic", edit_fd=needs_logo,
                   required_brand_assets=[{**logo, "authenticity_required": False}])[0]
    assert "must be authentic" in found["brand_assets"][0]


def test_design_is_not_prescribed(run, policy):
    found = errors(run, policy, creative_briefs=with_draft(
        lambda d: d[0].__setitem__("creative_direction", "Use #1a73e8 and 48px headings")))[0]
    assert "design_prescription" in found


# --------------------------------------------------------------------------- format-specific
def test_carousel_pages_numbered_and_counted(run, policy):
    found = errors(run, policy, carousel=with_draft(lambda c: c["pages"][1].__setitem__("page_number", 7)))[0]
    assert any("numbered" in e for e in found["visual_content"])
    one_page = with_draft(lambda c: c.__setitem__("pages", c["pages"][:1]))
    found = errors(run, policy, carousel=one_page, creative_briefs=with_draft(
        lambda d: d[0].__setitem__("text_locations", ["asset-01/page-1"])), claim_content_mapping=with_draft(
        lambda d: d.__setitem__(slice(None), [x for x in d if x["location"] == "caption"])))[0]
    assert any("outside Step 06" in e for e in found["visual_content"])


def test_video_duration_pace_and_subtitles(run, policy):
    found = errors(run, policy, "video", video=with_draft(
        lambda v: [s.__setitem__("duration_seconds", 30) for s in v["scenes"]]))[0]
    assert any("Step 06 range" in e for e in found["visual_content"])
    found = errors(run, policy, "video", video=with_draft(
        lambda v: v["scenes"][1].__setitem__("narration", " ".join(["word"] * 40))))[0]
    assert any("words per second" in e for e in found["visual_content"])
    found = errors(run, policy, "video", video=with_draft(lambda v: v.__setitem__("subtitles", [])))[0]
    assert any("no subtitles" in e for e in found["visual_content"])
    found = errors(run, policy, "video", video=with_draft(
        lambda v: v["scenes"][1].__setitem__("motion_type", "ai_generated_footage")))[0]
    assert any("AI footage" in e for e in found["visual_content"])


def test_article_link_uses_verified_url(run, policy):
    found = errors(run, policy, "article_link", resource=with_draft(
        lambda r: r.__setitem__("url", "https://unverified.example/article")))[0]
    assert "resource.url" in found["source_urls"][0]


# --------------------------------------------------------------------------- fallback, review, history
def test_fallback_compatibility(run, policy):
    found = errors(run, policy, fallback_requirements=None)[0]
    assert "fallback" in found
    found = errors(run, policy, fallback_requirements=with_draft(
        lambda f: f.__setitem__("caption_revalidation_required", False)))[0]
    assert "revalidated" in found["fallback"][0]
    found = errors(run, policy, fallback_requirements=with_draft(lambda f: f.__setitem__("format_id", "video")))[0]
    assert "fallback" in found


def test_failed_self_review_is_refused(run, policy):
    found = errors(run, policy, content_quality_review=with_draft(
        lambda r: r["checks"]["generic_ai_patterns"].__setitem__("passed", False)))[0]
    assert "generic_ai_patterns" in found["quality_review"][0]


def test_partial_history_must_be_acknowledged(run, policy):
    assert "history" in errors(run, policy, history_assessment="No concerns.")[0]


def test_generic_phrases_are_warnings_not_errors(run, policy):
    found, results = errors(run, policy, caption=lambda d: d["caption"] + "\nThis is a game changer. Thoughts?")
    assert found == {}
    warnings = results["post-001"]["warnings"]
    assert any("game changer" in w for w in warnings) and any("thoughts?" in w for w in warnings)


def test_blocked_draft_needs_only_a_reason(run, policy):
    run_id, strategy, fd = run()
    blocked = {"post_id": "post-001", "format_decision_id": fd["format_decision_id"], "publishing_format": "document",
               "content_status": "blocked", "blocked_reason": "Evidence insufficient",
               "history_assessment": "partial"}
    _, checks = check_drafts(drafts(blocked, run_id=run_id), run_id=run_id,
                             posts={"post-001": {"strategy": strategy, "format_decision": fd}}, policy=policy,
                             history_status="partial")
    assert not any(checks.values())


def test_drafts_must_cover_prepared_posts(run, policy):
    run_id, strategy, fd = run()
    _, checks = check_drafts(drafts(draft(fd), draft(fd, post_id="post-009"), run_id=run_id), run_id=run_id,
                             posts={"post-001": {"strategy": strategy, "format_decision": fd}}, policy=policy,
                             history_status="partial")
    assert any("not prepared" in e for e in checks["posts_covered"])




def test_invented_first_person_experience_is_refused(run, policy):
    found = errors(run, policy, caption=lambda d: d["caption"] + "\n\nIn my experience, our clients saw this too.")[0]
    assert any("first-person experience" in e for e in found["authenticity"])


def test_first_person_experience_is_allowed_when_the_creator_supplied_it(run, policy):
    def supplied(s):
        s["creator_context"]["authenticity"]["creator_supplied_experiences"] = 1
    found = errors(run, policy, edit_strategy=supplied,
                   caption=lambda d: d["caption"] + "\n\nIn my experience, this holds.")[0]
    assert "authenticity" not in found


def test_an_infographic_needs_structured_labels(run, policy):
    checks, _ = errors(run, policy, "infographic",
                       creative_briefs=lambda d: [{**d["creative_briefs"][0], "text_in_visual": "minimal"}])
    assert "structured labels" in checks["creative_briefs"][0]


# --------------------------------------------------------------------------- information sufficiency (infographics)
def _plan_edit(fn):
    return with_draft(lambda briefs: fn(briefs[0]["information_plan"]))


def brief_errors(run, policy, fn):
    checks, _ = errors(run, policy, "infographic", creative_briefs=_plan_edit(fn))
    return checks.get("creative_briefs") or []


def test_a_sufficient_information_plan_passes(run, policy):
    assert brief_errors(run, policy, lambda p: None) == []


def test_an_infographic_without_an_information_plan_is_refused(run, policy):
    checks, _ = errors(run, policy, "infographic", creative_briefs=with_draft(
        lambda b: b[0].__setitem__("information_plan", None)))
    assert any("needs an information_plan" in e for e in checks["creative_briefs"])


def test_recommendations_only_infographic_is_refused_for_missing_why(run, policy):
    """The 'four recovery steps and nothing else' case: the image says what to do but never why it matters."""
    def actions_only(p):
        p["questions"]["impact"] = {"relevant": True, "placement": "caption", "answer": "Credentials exposed",
                                    "text_locations": [], "reason": "moved to the caption"}
    found = brief_errors(run, policy, actions_only)
    assert any("why it matters" in e for e in found)


def test_text_outside_the_structure_is_refused_as_filler(run, policy):
    def drop_section(p):
        p["structure"][1]["text_locations"] = []
        p["structure"].append({"level": "secondary", "section": "flow", "purpose": "Show the exit path visually",
                               "visual": "flow diagram", "text_locations": []})
    found = brief_errors(run, policy, drop_section)
    assert any("belongs to no section" in e for e in found)


def test_planned_answers_must_be_on_the_image(run, policy):
    def phantom(p):
        p["questions"]["what"]["text_locations"] = ["asset-01/missing"]
    found = brief_errors(run, policy, phantom)
    assert any("not text of this asset" in e for e in found)


def test_the_headline_leads_the_primary_section(run, policy):
    def swap(p):
        p["structure"][0]["level"], p["structure"][1]["level"] = "secondary", "primary"
    found = brief_errors(run, policy, swap)
    assert any("primary section carries the headline" in e for e in found)


def test_information_plan_only_on_infographics(run, policy):
    from writing_scenario import information_plan
    checks, _ = errors(run, policy, "document_carousel", creative_briefs=with_draft(
        lambda b: b[0].__setitem__("information_plan", information_plan("asset-01"))))
    assert any("for infographics only" in e for e in checks["creative_briefs"])
