"""Deterministic Step 07 fixtures: a finalized Step 06 run produced by the real Step 04-06 code for a
chosen format, and Claude-style content drafts for every publishing format, built from that run's
own format decision. Nothing here reads runs/ or the network."""

from __future__ import annotations

import copy

from format_scenario import LOCAL, build_step05, decision as format_decision, decisions as format_decisions, \
    env_with, fcfg_for_tests
from selection_scenario import RUN_ID

from scripts.generation.format.execute_step06 import finalize as finalize06, prepare as prepare06
from scripts.utils.run_paths import read_json, step_data_dir

C1, C2 = "event-001-c1", "event-001-c2"
URL = "https://example1.com/story-1"
ATTR = "Attributed to the named source."
REVIEW_ASPECTS = ("factual_accuracy", "claim_attribution", "originality", "audience_relevance", "professional_tone",
                  "readability", "hook_effectiveness", "message_clarity", "content_structure",
                  "caption_visual_consistency", "format_compatibility", "unnecessary_repetition", "unsupported_claims",
                  "generic_ai_patterns", "creative_brief_completeness", "brand_safety",
                  "why_it_matters_explained", "non_technical_clarity", "information_usefulness", "reader_takeaway")
CAPTION = ("Acme launched an orbital database this week. Topic 1 fact number 1.\n\n"
           "Acme says the database is ten times faster, according to the named source. Pricing is not known yet, "
           "so treat the speed figure as the company's own.\n\n"
           "Before adopting it, check how you would move your data out again.\n\n"
           "Which exit criterion do you check first when you evaluate a database?\n\n#Databases")


def build_step06(tmp_path, now, sctx, fmt: str = "document_carousel", **kw):
    """Steps 04-06 for real; Step 06 selects `fmt` (one of the seven formats)."""
    runs, run_dir = build_step05(tmp_path, now, sctx, **kw)
    fcfg = fcfg_for_tests()
    prepared = prepare06(run_dir, sctx, fcfg, runs_dir=runs, now=now, env=env_with(*LOCAL), root=tmp_path)
    if prepared["status"] == "prepared":
        sid = read_json(step_data_dir(run_dir, "05") / "posts" / "post-001" / "content_strategy.json")["strategy_id"]
        finalize06(run_dir, format_decisions(format_decision(fcfg, fmt, strategy_id=sid)), sctx, fcfg, now=now)
    return runs, run_dir


def format_decision_of(run_dir, post_id="post-001") -> dict:
    return read_json(step_data_dir(run_dir, "06") / "posts" / post_id / "format_decision.json")


def m(seg, location, statement, claim, *, stype="verified_fact", attribution=None, attribution_text=None,
      limitation=None, evidence=None):
    ev = evidence or ("ev-000001000001" if claim == C1 else "ev-000001000002")
    return {"segment_id": seg, "location": location, "statement": statement, "statement_type": stype,
            "claim_id": claim, "evidence_ids": [ev], "source_urls": [URL], "attribution": attribution,
            "attribution_text": attribution_text, "limitation": limitation}


CAPTION_MAPPING = [
    m("seg-01", "caption", "Topic 1 fact number 1", C1),
    m("seg-02", "caption", "Acme says the database is ten times faster", C2, stype="company_statement",
      attribution=ATTR, attribution_text="according to the named source"),
]


def _brief(fd: dict, asset_id: str, locations: list[str]) -> dict:
    return {"asset_id": asset_id, "asset_type": "graphic",
            "expected_output": {"type": "image", "file_format": "png", "count": 1, "notes": None},
            "purpose": "Make the exit question scannable", "communication_objective": "Readers see what to check", "reader_takeaway": "Know what to check before the shutdown",
            "caption_only_information": ["Why the shutdown matters"], "excluded_information": ["Company history"],
            "visual_subject": "The relationship between a database and its exit path",
            "information_to_communicate": ["The launch", "The exit check"], "text_locations": locations,
            "text_in_visual": "structured" if locations else "none",
            "important_labels": ["Exit path"], "visual_hierarchy": ["question first", "then the fact"],
            "relationships": ["database -> export -> new host"], "diagrams": ["a simple flow"],
            "brand_assets": [], "illustrations": [], "authentic_source_assets": [], "visual_references": [],
            "creative_direction": "Calm and explanatory; the flow carries the meaning, not decoration.",
            "factual_restrictions": ["Show only the approved fact; the speed claim stays attributed"],
            "accessibility": ["Alt text", "Legible on a phone"],
            "generation_constraints": {"route": list(fd["generation_approach"]["route"]),
                                       "synthetic_imagery_allowed": fd["synthetic_imagery"]["used"],
                                       "notes": ["Text rendered in code, not by an image model"]},
            "image_content_brief": None,
            "information_plan": information_plan(asset_id) if fd["selected_format"] == "infographic" else None}


def information_plan(aid: str) -> dict:
    """A sufficient plan for the scenario infographic: what happened and why it matters are on the image."""
    def q(placement, answer=None, locs=(), reason="decided for this topic"):
        return {"relevant": placement != "omitted", "placement": placement, "answer": answer,
                "text_locations": list(locs), "reason": reason}
    return {"story_type": "product launch", "central_message": "Acme launched an orbital database; check the exit first",
            "questions": {"what": q("visual", "Acme launched an orbital database", [f"{aid}/headline"]),
                          "why": q("caption", "Lock-in risk for early adopters"),
                          "how": q("omitted", reason="the mechanism is not public"),
                          "who": q("caption", "Teams evaluating databases"),
                          "impact": q("visual", "Topic 1 fact number 1", [f"{aid}/fact"]),
                          "action": q("caption", "Check export before adopting"),
                          "evidence": q("omitted", reason="no verified statistic")},
            "structure": [{"level": "primary", "section": "headline", "purpose": "State the launch and the question",
                           "visual": None, "text_locations": [f"{aid}/headline"]},
                          {"level": "secondary", "section": "exit flow", "purpose": "Show how data leaves the database",
                           "visual": "database -> export -> new host flow, explaining the exit path",
                           "text_locations": [f"{aid}/fact"]}],
            "standalone_test": "A reader sees what launched and that the exit path is the thing to check."}


def _image(asset_id: str, n: int) -> dict:
    return {"asset_id": asset_id, "title": f"Exit check {n}", "purpose": f"Image {n}",
            "independent_value": f"Stands alone as point {n}", "subjects": ["a database"],
            "alt_text": f"Diagram {n}: Topic 1 fact number 1 and the exit question.",
            "text_elements": [{"element_id": "headline", "role": "headline", "text": f"Check the exit path ({n})",
                               "claim_ids": []},
                              {"element_id": "fact", "role": "label", "text": "Topic 1 fact number 1",
                               "claim_ids": [C1]}]}


def draft(fd: dict, **overrides) -> dict:
    """A valid ready draft for the publishing format Step 06 chose."""
    pub = fd["selected_publishing_format"]
    d = {"post_id": fd["post_id"], "format_decision_id": fd["format_decision_id"], "publishing_format": pub,
         "content_status": "ready", "blocked_reason": None, "content_title": "Check the exit before you adopt",
         "hook": {"text": "Acme launched an orbital database this week.", "approach": "verified announcement",
                  "claim_ids": [C1]},
         "caption": CAPTION,
         "cta": {"used": True, "text": "Which exit criterion do you check first when you evaluate a database?",
                 "approach": "relevant technical question"},
         "hashtags": ["#Databases"], "source_urls": [URL],
         "source_attributions": [{"claim_id": C2, "attribution": ATTR, "source_name": "Example 1", "url": URL}],
         "claim_content_mapping": copy.deepcopy(CAPTION_MAPPING),
         "visual_assets": [], "carousel": None, "video": None, "resource": None, "creative_briefs": [],
         "required_brand_assets": [], "fallback_requirements": None,
         "content_quality_review": {"checks": {a: {"passed": True, "note": "checked"} for a in REVIEW_ASPECTS},
                                    "revisions_made": [{"issue": "hook too long", "change": "shortened"}],
                                    "residual_issues": []},
         "history_assessment": "History is partial: no published posts are available."}
    mapping = d["claim_content_mapping"]
    if pub in ("image", "multi_image"):
        ids = [a["asset_id"] for a in fd["required_assets"]]
        d["visual_assets"] = [_image(aid, i + 1) for i, aid in enumerate(ids)]
        d["creative_briefs"] = [_brief(fd, aid, [f"{aid}/headline", f"{aid}/fact"]) for aid in ids]
        mapping += [m(f"seg-{aid}", f"{aid}/fact", "Topic 1 fact number 1", C1) for aid in ids]
    elif pub == "document":
        aid = fd["required_assets"][0]["asset_id"]
        pages = [("cover", "Could you leave?", "A launch is a good moment to check the exit.", []),
                 ("content", "What launched", "Topic 1 fact number 1, according to the coverage.", [C1]),
                 ("content", "The speed claim", "Acme says the database is ten times faster (the named source).",
                  [C2]),
                 ("close", "Check your exit", "Export, run elsewhere, own your accounts.", [])]
        d["carousel"] = {"asset_id": aid, "document_title": "Check the exit before you adopt",
                         "alt_text": "A four-page guide to checking a database's exit path.", "page_count_note": None,
                         "pages": [{"page_number": i + 1, "page_role": role, "objective": head, "heading": head,
                                    "supporting_text": text, "required_data": [], "visual_concept": "a simple flow",
                                    "illustration_or_diagram": None, "claim_ids": claims, "authentic_assets": []}
                                   for i, (role, head, text, claims) in enumerate(pages)]}
        d["creative_briefs"] = [_brief(fd, aid, [f"{aid}/page-{n}" for n in range(1, 5)])]
        d["creative_briefs"][0]["expected_output"] = {"type": "document", "file_format": "pdf", "count": 1,
                                                      "notes": "4 pages"}
        mapping += [m("seg-p2", f"{aid}/page-2", "Topic 1 fact number 1", C1),
                    m("seg-p3", f"{aid}/page-3", "Acme says the database is ten times faster", C2,
                      stype="company_statement", attribution=ATTR, attribution_text="the named source")]
    elif pub == "video":
        aid = fd["required_assets"][0]["asset_id"]
        scenes = [("scene-01", "Topic 1 fact number 1.", [C1]), ("scene-02", "Data moves out through an export.", []),
                  ("scene-03", "Check your exit before you adopt.", [])]
        d["video"] = {"asset_id": aid, "video_title": "The exit path", "objective": "Show how data leaves",
                      "full_script": " ".join(n for _, n, _ in scenes),
                      "scenes": [{"scene_id": sid, "objective": "explain", "duration_seconds": 10, "narration": n,
                                  "on_screen_text": n, "visual_content": "a database and an arrow",
                                  "motion_type": "programmatic_motion_graphics",
                                  "motion_description": "the arrow carries the data to a new host",
                                  "transition": "cut", "required_assets": [], "claim_ids": c} for sid, n, c in scenes],
                      "voiceover_script": "\n".join(n for _, n, _ in scenes),
                      "subtitles": [{"scene_id": sid, "text": n} for sid, n, _ in scenes],
                      "sound_direction": None, "closing_scene": "The exit check", "alt_text": "An animated flow."}
        d["creative_briefs"] = [_brief(fd, aid, [f"{aid}/{sid}" for sid, _, _ in scenes])]
        mapping.append(m("seg-v1", f"{aid}/scene-01", "Topic 1 fact number 1", C1))
    elif pub == "article":
        d["resource"] = {"url": URL, "title": "The original report", "why_it_matters": "It has the details.",
                         "insights": ["The exit path matters more than the speed claim"],
                         "takeaway": "Read it with your exit criteria in mind."}
    fb = fd.get("fallback_format")
    if fb:
        d["fallback_requirements"] = {"format_id": fb["format_id"], "publishing_format": fb["publishing_format"],
                                      "adaptation": "The caption carries the message alone",
                                      "reusable_elements": ["caption"],
                                      "caption_revalidation_required": fb["publishing_format"] != pub}
    d.update(overrides)
    return d


def drafts(*items, run_id: str = RUN_ID) -> dict:
    return {"schema_version": "1.0", "run_id": run_id, "written_by": "test",
            "drafts": [copy.deepcopy(i) for i in items]}
