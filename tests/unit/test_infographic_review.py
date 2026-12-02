"""The infographic rubric (weights, the 85 minimum, hard reject flags) and how Step 09 applies it."""
import pytest

from scripts.validation import infographic_rubric as ir
from scripts.validation.execute_step09 import decide, load_qa_config

RUBRIC = ir.load()


def review(score=10, flags=(), **scores):
    return {"scores": {k: scores.get(k, score) for k in RUBRIC["criteria"]},
            "reject_flags": {f: f in flags for f in RUBRIC["reject_if"]}, "notes": "opened the final image"}


def test_weights_and_threshold_come_from_config():
    assert RUBRIC["criteria"] == {"factual_accuracy": 20, "information_completeness": 20, "visual_communication": 15,
                                  "readability": 15, "visual_hierarchy": 10, "layout_and_space": 10,
                                  "practical_value": 10}
    assert RUBRIC["min_score"] == 85


def test_weighted_score_and_threshold():
    assert ir.evaluate(review(9), RUBRIC)["total"] == 90.0 and ir.evaluate(review(9), RUBRIC)["passed"]
    # beautiful but thin: top visual scores cannot hide a weak information score
    thin = ir.evaluate(review(10, information_completeness=3, practical_value=5), RUBRIC)
    assert thin["total"] == 81.0 and not thin["passed"] and thin["reasons"] == ["score 81.0 is below 85"]


@pytest.mark.parametrize("flag", ["unsupported_or_incorrect_fact", "overlapping_or_clipped", "incorrect_logo",
                                  "differs_from_plan", "excessive_decoration", "ai_generated_look", "text_only_layout",
                                  "thin_detail", "off_style"])
def test_a_reject_flag_fails_whatever_the_score(flag):
    ev = ir.evaluate(review(10, flags=[flag]), RUBRIC)
    assert ev["total"] == 100.0 and not ev["passed"] and ev["reasons"] == [f"rejected: {flag}"]


def test_every_flag_must_be_answered():
    r = review(9)
    del r["reject_flags"]["unreadable_text"]
    r["scores"]["readability"] = 11
    found = ir.problems(r, RUBRIC)
    assert any("readability" in m for m in found) and any("unreadable_text" in m for m in found)


def _decide(entry, variant=False):
    cfg = load_qa_config()
    rv = {"issues": [], "caption_checks": {}, "visual_checks": {}, "factual_checks": [], "coverage": [],
          "freshness": {"still_relevant": True}, "duplicate_assessment": None, "infographic_reviews": {"asset-01": entry}}
    state = {"media": {"asset-01": {"infographic": True, "variant_of": "asset-00" if variant else None}}}
    hist = {"blocking_duplicates": [], "publishing_store": {"status": "available"}}
    return decide(rv, state, [], hist, {"total": 96.0, "min_approval_score": 90}, cfg)


def test_step09_blocks_a_weak_infographic_even_when_the_post_scores_high():
    v = _decide(review(10, information_completeness=2, visual_communication=4))
    assert v["blocking"] == ["asset-01: infographic score 75.0 is below 85"] and not v["critical"]
    assert v["infographic_reviews"]["asset-01"]["total"] == 75.0


def test_step09_treats_a_reject_flag_as_critical():
    v = _decide(review(10, flags=["missing_essential_information"]))
    assert v["critical"] == ["asset-01: infographic rejected: missing_essential_information"]


def test_a_failing_alternative_is_dropped_not_blocking():
    v = _decide(review(10, flags=["overlapping_or_clipped"]), variant=True)
    assert not v["critical"] and not v["blocking"] and "asset-01" in v["dropped_alternatives"]
