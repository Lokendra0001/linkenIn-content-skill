"""Deterministic Step 06 fixtures: a finalized Step 05 run produced by the real Step 04 and Step 05
code, a format configuration whose capabilities are detected from a fake environment (so tests do
not depend on the machine's tools), and Claude-style format decisions for every format.
Nothing here reads runs/ or the network."""

from __future__ import annotations

import copy

from selection_scenario import RUN_ID
from strategy_scenario import build_step04, decisions as strategy_decisions, ready_decision

from scripts.generation.format.format_config import load_format_config
from scripts.generation.strategy.execute_step05 import finalize as finalize05, prepare as prepare05

# Capabilities that exist in the default test environment (no AI image provider, no Remotion).
LOCAL = ("headless_browser_render", "ffmpeg_encode", "hyperframes_render", "authentic_asset_retrieval")

PROPOSALS = {
    "text_post": ("text", "text_only"),
    "infographic": ("image", "decision_framework"),
    "document_carousel": ("document", "checklist_document"),
    "video": ("video", "animated_workflow"),
    "article_link": ("article", "link_preview"),
}
ROUTES = {"text_only": [], "code_generated_visual": ["headless_browser_render"],
          "decision_framework": ["headless_browser_render"], "image_series": ["headless_browser_render"],
          "checklist_document": ["headless_browser_render"],
          "animated_workflow": ["hyperframes_render"], "link_preview": [],
          "product_demonstration": ["authentic_asset_retrieval", "ffmpeg_encode"],
          "timeline": ["headless_browser_render"], "data_chart": ["headless_browser_render"],
          "checklist": ["headless_browser_render"], "official_visual_asset": ["authentic_asset_retrieval"],
          "photorealistic_editorial_image": ["hf_inference_image"],
          "editorial_image": ["codex_imagegen"],
          "generated_footage": ["hosted_video_generation"]}


def fcfg_for_tests():
    """The real config, with each capability detected from an env var CAP_<ID> instead of the machine."""
    f = load_format_config()
    f = copy.deepcopy(f)
    for c in f["generation_capabilities"]:
        c["requires"] = [{"env": f"CAP_{c['id'].upper()}"}]
    return f


def env_with(*caps: str) -> dict:
    return {f"CAP_{c.upper()}": "1" for c in caps}


def build_step05(tmp_path, now, sctx, *, strategy=None, n_selected: int = 2, selected: bool = True):
    runs, run_dir = build_step04(tmp_path, now, sctx, n_selected=n_selected, selected=selected)
    prepared = prepare05(run_dir, sctx, runs_dir=runs, now=now)
    if prepared["status"] == "prepared":
        finalize05(run_dir, strategy_decisions(strategy or ready_decision()), sctx, now=now)
    return runs, run_dir


def _scores(total: int, criteria: list[dict], fmt: str = "") -> dict:
    """Spread `total` over the criteria in proportion to their maximum."""
    max_total = sum(c["max_score"] for c in criteria)
    scores = {c["id"]: min(c["max_score"], total * c["max_score"] // max_total) for c in criteria}
    rest = total - sum(scores.values())
    for c in criteria:
        add = min(rest, c["max_score"] - scores[c["id"]])
        scores[c["id"]] += add
        rest -= add
    return {k: {"score": v, "note": f"test: {fmt} {k}"} for k, v in scores.items()}


def evaluations(selected: str, fcfg, totals: dict | None = None, proposals: dict | None = None) -> list[dict]:
    props = {**PROPOSALS, **(proposals or {})}
    totals = {**{f: 60 for f in PROPOSALS}, selected: 85, **(totals or {})}
    out = []
    for f, (pub, sub) in props.items():
        out.append({"format_id": f, "eligible": True, "proposed_publishing_format": pub, "proposed_subtype": sub,
                    "scores": _scores(totals[f], fcfg["scoring"]["criteria"], f), "strengths": ["test"],
                    "weaknesses": [], "rejection_reason": None if f == selected else f"{f} fits less well"})
    return out


REQUIREMENTS = {
    "text_post": {"content_depth": "moderate", "structure": "event -> checklist", "use_lists": True},
    "single_image": {"visual_objective": "Show the evaluation question", "main_subject": "An edge database",
                     "information": ["The launch"], "generated_imagery_appropriate": False,
                     "authentic_assets_needed": False},
    "infographic": {"information_hierarchy": ["question", "criteria"], "concepts_and_relationships": ["criteria"],
                    "diagram_types": ["decision framework"], "factual_labels": ["Launched"],
                    "visual_takeaways": ["Check exit paths"]},
    "multi_image": {"images": [{"purpose": "The launch", "independent_value": "Context"},
                               {"purpose": "The checklist", "independent_value": "Action"}],
                    "relationship": "context then action"},
    "document_carousel": {"sections": [{"purpose": "Context", "content": "The launch", "claim_ids": ["event-001-c1"]},
                                       {"purpose": "Checklist", "content": "Criteria"}],
                          "sequential_reading_benefit": "Builds from fact to action"},
    "video": {"video_objective": "Show the data flow", "motion_essential": True,
              "scenes": [{"purpose": "Data moves to the edge"}], "narration": False, "captions_required": True,
              "generated_footage_required": False, "programmatic_animation_sufficient": True},
    "article_link": {"resource_url": "https://example1.com/story-1", "resource_value": "The original report",
                     "added_context": "A checklist"},
}
ASSETS = {
    "text": [], "article": [],
    "image": [{"asset_id": "asset-01", "asset_type": "graphic", "purpose": "Visualise the criteria",
               "information": ["Exit paths"], "claim_ids": ["event-001-c1"], "generation": "code_generated"}],
    "multi_image": [{"asset_id": f"asset-0{i}", "asset_type": "graphic", "purpose": f"Image {i}",
                     "information": ["x"], "claim_ids": [], "generation": "code_generated"} for i in (1, 2)],
    "document": [{"asset_id": "asset-01", "asset_type": "document", "purpose": "The checklist",
                  "information": ["Criteria"], "claim_ids": [], "generation": "code_generated"}],
    "video": [{"asset_id": "asset-01", "asset_type": "video", "purpose": "Animate the flow",
               "information": ["Flow"], "claim_ids": [], "generation": "programmatic_animation"}],
}


def decision(fcfg, selected: str = "infographic", *, post_id="post-001", strategy_id=None, totals=None,
             proposals=None, **overrides) -> dict:
    pub, sub = {**PROPOSALS, **(proposals or {})}[selected]
    fallback = None if pub == "text" else {
        "format_id": "text_post", "publishing_format": "text", "asset_subtype": "text_only", "route": [],
        "conditions": ["the asset cannot be rendered or fails QA"],
        "preserves_objective": "The checklist still works as a short list in text"}
    d = {
        "post_id": post_id, "strategy_id": strategy_id, "format_selection_status": "selected", "blocked_reason": None,
        "strategy_understanding": "A decision guide built on a verified launch.",
        "content_density": {"supported_claims": 2, "key_concepts": 2, "process_stages": 3, "technical_depth": "moderate",
                            "examples_needed": True, "reading_effort": "moderate",
                            "information_hierarchy": ["question", "criteria"], "assessment": "Compact."},
        "visual_necessity": {k: {"applies": k == "multiple_stages", "note": "test"} for k in (
            "relationships", "diagram_clarity", "numeric_comparison", "timeline", "realistic_imagery",
            "multiple_stages", "motion", "repeats_caption")} | {
            "verdict": "visual_adds_value", "information_to_visualize": ["criteria"], "rationale": "Scannable."},
        "evaluations": evaluations(selected, fcfg, totals, proposals),
        "selected_format": selected, "selected_publishing_format": pub, "creative_asset_subtype": sub,
        "selection_reason": "Highest scoring feasible format.",
        "subtype_reason": "The subtype that carries this story best.", "communication_benefits": ["Scannable"],
        "generation_approach": {"route": ROUTES[sub], "description": "Rendered locally.", "rationale": "Free."},
        "production_complexity": {"level": "low", "note": "One asset."},
        "format_requirements": copy.deepcopy(REQUIREMENTS[selected]),
        "required_assets": copy.deepcopy(ASSETS[pub]), "required_source_assets": [],
        "suggested_asset_count": len(ASSETS[pub]),
        "suggested_duration_range": {"min_seconds": 20, "max_seconds": 45} if pub == "video" else None,
        "suggested_document_page_count": {"min": 4, "max": 6} if pub == "document" else None,
        "approved_claim_references": ["event-001-c1"],
        "factual_constraints": ["Attribute the speed claim to Acme"],
        "accessibility_requirements": ["Alt text describing the content"],
        "synthetic_imagery": {"used": False, "disclosure_required": False, "note": "No generated imagery."},
        "fallback": fallback,
        "history_assessment": "History is partial: no published posts were available.",
    }
    d.update(overrides)
    return d


def decisions(*items, run_id: str = RUN_ID) -> dict:
    return {"schema_version": "1.0", "run_id": run_id, "decided_by": "test", "decisions": [copy.deepcopy(i)
                                                                                         for i in items]}
