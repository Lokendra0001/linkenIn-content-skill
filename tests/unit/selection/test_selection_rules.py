"""Step 04 deterministic rules: config, eligibility, scoring, ranking and history signals."""

import shutil

import pytest
import yaml
from selection_scenario import build_run, claim, scores_for, topic

from scripts.research.config_loader import DEFAULT_CONFIG_DIR, ConfigError, build_selection_context
from scripts.selection import eligibility_validator, history_checker, topic_ranker, topic_scorer
from scripts.utils.run_paths import write_json


@pytest.fixture
def sctx():
    return build_selection_context()


def config_copy(tmp_path):
    dest = tmp_path / "config"
    shutil.copytree(DEFAULT_CONFIG_DIR, dest)
    return dest


def edit_yaml(path, fn):
    data = yaml.safe_load(path.read_text())
    fn(data)
    path.write_text(yaml.safe_dump(data))


# --------------------------------------------------------------------------- configuration
def test_selection_config_comes_from_yaml(sctx):
    scoring = yaml.safe_load((DEFAULT_CONFIG_DIR / "scoring-rules.yaml").read_text())
    prefs = yaml.safe_load((DEFAULT_CONFIG_DIR / "content-preferences.yaml").read_text())
    sel = sctx["selection"]
    assert [(c["id"], c["max_score"]) for c in sel["criteria"]] == [(c["id"], c["max_score"])
                                                                    for c in scoring["criteria"]]
    assert sel["minimum_selection_score"] == scoring["minimum_selection_score"]
    assert sel["generation"]["max_posts_per_run"] == prefs["generation"]["max_posts_per_run"]
    assert sum(c["max_score"] for c in sel["criteria"]) == sel["max_total_score"]
    assert sel["config_fingerprint"].startswith("sha256:")


@pytest.mark.parametrize("mutate, message", [
    (lambda d: d["criteria"][0].update(max_score=99), "must total max_total_score"),
    (lambda d: d.update(minimum_selection_score=150), "minimum_selection_score"),
    (lambda d: d["thresholds"].pop(1), "contiguous"),
    (lambda d: d["criteria"][0].update(max_score="ten"), "positive integer max_score"),
])
def test_invalid_scoring_config_is_reported(tmp_path, mutate, message):
    cfg = config_copy(tmp_path)
    edit_yaml(cfg / "scoring-rules.yaml", mutate)
    with pytest.raises(ConfigError, match=message):
        build_selection_context(cfg)


def test_missing_generation_limit_is_reported_not_defaulted(tmp_path):
    cfg = config_copy(tmp_path)
    edit_yaml(cfg / "content-preferences.yaml", lambda d: d["generation"].pop("max_posts_per_run"))
    with pytest.raises(ConfigError, match="max_posts_per_run"):
        build_selection_context(cfg)


def test_missing_scoring_file_is_reported(tmp_path):
    cfg = config_copy(tmp_path)
    (cfg / "scoring-rules.yaml").unlink()
    with pytest.raises(ConfigError, match="missing configuration file"):
        build_selection_context(cfg)


# --------------------------------------------------------------------------- eligibility
def ids_of(t):
    return {e["evidence_id"] for c in t["verified_claims"] + t["partially_supported_claims"] for e in c["evidence"]}


def test_verified_topic_is_eligible(sctx, now):
    t = topic(1, now)
    r = eligibility_validator.check_topic(t, ids_of(t), now, sctx)
    assert r["eligibility_status"] == "eligible" and r["reasons"] == []
    assert r["freshness_now"]["status"] == "current"


@pytest.mark.parametrize("kw, reason", [
    ({"status": "partially_verified"}, "verification_status"),
    ({"status": "outdated"}, "verification_status"),
    ({"eligible": False}, "did not mark the topic eligible"),
    ({"age_hours": 200}, "freshness is 'stale'"),
])
def test_ineligible_topics(sctx, now, kw, reason):
    t = topic(1, now, **kw)
    r = eligibility_validator.check_topic(t, ids_of(t), now, sctx)
    assert r["eligibility_status"] == "ineligible"
    assert any(reason in m for m in r["reasons"])


def test_missing_evidence_makes_topic_ineligible(sctx, now):
    t = topic(1, now)
    assert "missing" in eligibility_validator.check_topic(t, None, now, sctx)["reasons"][0]
    r = eligibility_validator.check_topic(t, {"ev-999999999999"}, now, sctx)
    assert any("not in the evidence file" in m for m in r["reasons"])


def test_no_supported_central_claim_is_ineligible(sctx, now):
    t = topic(1, now, claims=[claim(1, 1, central=False), claim(1, 2, status="unverified")])
    reasons = eligibility_validator.check_topic(t, ids_of(t), now, sctx)["reasons"]
    assert "no supported central claim" in reasons
    assert any("central claim event-001-c2 is unverified" in m for m in reasons)


def test_non_central_unverified_claim_does_not_reject(sctx, now):
    t = topic(1, now, claims=[claim(1, 1), claim(1, 2, status="unverified", central=False)])
    assert eligibility_validator.check_topic(t, ids_of(t), now, sctx)["eligibility_status"] == "eligible"


def test_evergreen_topic_is_not_stale(sctx, now):
    t = topic(1, now, freshness_class="evergreen", age_hours=24 * 300)
    r = eligibility_validator.check_topic(t, ids_of(t), now, sctx)
    assert r["eligibility_status"] == "eligible" and r["freshness_now"]["status"] == "evergreen"


def test_review_flags_mark_sensitive_topics(now):
    t = topic(1, now, claims=[claim(1, 1, assertion_type="allegation", claim_type="legal_investigation")])
    assert eligibility_validator.review_flags(t) == ["contains an allegation", "legal or investigative matter"]
    assert eligibility_validator.review_flags(topic(2, now)) == []


# --------------------------------------------------------------------------- scoring
def test_score_validation(sctx):
    criteria = sctx["selection"]["criteria"]
    good = scores_for(sctx, 80)
    assert topic_scorer.score_errors(good, criteria) == ([], [])
    assert topic_scorer.total_score(good, criteria) == 80

    bad = {**good, criteria[0]["id"]: {"score": criteria[0]["max_score"] + 1, "justification": "x" * 30}}
    assert "outside" in topic_scorer.score_errors(bad, criteria)[0][0]
    neg = {**good, criteria[0]["id"]: {"score": -1, "justification": "x" * 30}}
    assert topic_scorer.score_errors(neg, criteria)[0]
    boolean = {**good, criteria[0]["id"]: {"score": True, "justification": "x" * 30}}
    assert topic_scorer.score_errors(boolean, criteria)[0]
    missing = {k: v for k, v in good.items() if k != criteria[1]["id"]}
    assert f"missing score for {criteria[1]['id']}" in topic_scorer.score_errors(missing, criteria)[0]
    extra = {**good, "virality": {"score": 1, "justification": "x" * 30}}
    assert "not a configured criterion" in topic_scorer.score_errors(extra, criteria)[0][0]
    terse = {**good, criteria[0]["id"]: {"score": 1, "justification": "ok"}}
    assert topic_scorer.score_errors(terse, criteria)[1]


def test_bands_follow_configured_thresholds(sctx):
    thresholds = sctx["selection"]["thresholds"]
    for band in thresholds:
        assert topic_scorer.score_band(band["min"], thresholds) == band["band"]
        assert topic_scorer.score_band(band["max"], thresholds) == band["band"]
    assert topic_scorer.reject_ceiling(thresholds) == next(b["max"] for b in thresholds if b["band"] == "reject")


# --------------------------------------------------------------------------- ranking
def scored(eid, sctx, total, confidence="high", overrides=None, status="reserve"):
    breakdown, _ = topic_scorer.breakdown(scores_for(sctx, total, overrides), sctx["selection"]["criteria"])
    return {"event_id": eid, "total_score": total, "scoring_breakdown": breakdown,
            "verification_confidence": confidence, "selection_status": status}


def test_ranking_and_tie_breaks(sctx):
    criteria = sctx["selection"]["criteria"]
    heaviest = topic_ranker.tie_break_order(criteria)[0]
    top = next(c["max_score"] for c in criteria if c["id"] == heaviest)
    topics = [
        scored("event-004", sctx, 70),
        scored("event-003", sctx, 80, overrides={heaviest: top - 5}),
        scored("event-002", sctx, 80, overrides={heaviest: top}),
        scored("event-001", sctx, 90),
        scored("event-006", sctx, 70, confidence="medium"),
        scored("event-005", sctx, 70),
    ]
    ranked = topic_ranker.rank(topics, criteria)
    assert [t["event_id"] for t in ranked] == ["event-001", "event-002", "event-003", "event-004", "event-005",
                                               "event-006"]
    assert [t["rank"] for t in ranked] == [1, 2, 3, 4, 5, 6]
    assert "total_score desc" in topic_ranker.tie_break_rule(criteria)


def test_passed_over_detects_ranking_override(sctx):
    ranked = topic_ranker.rank([scored("event-001", sctx, 90), scored("event-002", sctx, 80, status="selected"),
                                scored("event-003", sctx, 60)], sctx["selection"]["criteria"])
    assert topic_ranker.passed_over(ranked, 75) == {"event-002": ["event-001"]}


# --------------------------------------------------------------------------- history
def previous_run(runs_dir, run_id, *, selected=None, verified=None):
    run_dir = runs_dir / run_id
    if selected is not None:
        write_json(run_dir / "step-04" / "data" / "selected_topics.json", {"generated_at": "2026-11-29T00:00:00Z",
                                                                  "topics": selected})
    if verified is not None:
        write_json(run_dir / "step-03" / "data" / "verified_topics.json", {"generated_at": "2026-11-29T00:00:00Z",
                                                                  "topics": verified})


def test_history_distinguishes_selection_from_discovery(tmp_path, now):
    runs = tmp_path / "runs"
    current = topic(1, now, url="https://example.com/launch")
    build_run(runs, [current])
    previous_run(runs, "2026-11-29-100000-aaaaaa",
                 selected=[{"event_id": "event-007", "normalized_title": "Something else entirely",
                            "source_urls": ["https://www.example.com/launch/?utm_source=x"],
                            "content_category": "ai_automation"}])
    previous_run(runs, "2026-11-28-100000-bbbbbb", verified=[topic(3, now, url="https://other.com/a")])
    records, coverage = history_checker.collect_history(runs, "2026-11-30-120000-abc123")
    kinds = sorted(r["kind"] for r in records)
    assert kinds == ["discovered", "selected"]
    assert all(r["run_id"] != "2026-11-30-120000-abc123" for r in records)
    matches = history_checker.match_history(current, records)
    assert matches[0]["strength"] == "exact" and matches[0]["kind"] == "selected"
    assert history_checker.duplicate_signal(matches) == "covered_exact"
    assert history_checker.category_history(records) == {"ai_automation": 1}
    assert history_checker.history_check_status(coverage) == "partial"
    sheets = next(c for c in coverage if c["source"] == "google_sheets")
    assert sheets["status"] == "unavailable" and sheets["limitations"]


def test_discovery_alone_is_not_coverage(tmp_path, now):
    runs = tmp_path / "runs"
    current = topic(1, now, url="https://example.com/launch")
    previous_run(runs, "2026-11-28-100000-bbbbbb", verified=[topic(9, now, url="https://example.com/launch")])
    records, _ = history_checker.collect_history(runs, "2026-11-30-120000-abc123")
    assert history_checker.duplicate_signal(history_checker.match_history(current, records)) == "discovered_before"


def test_similar_title_is_a_similar_match(tmp_path, now):
    runs = tmp_path / "runs"
    title = "Vercel releases Next.js 16.5 release candidate with new caching"
    current = topic(1, now, title=title)
    previous_run(runs, "2026-11-29-100000-aaaaaa",
                 selected=[{"event_id": "event-002", "normalized_title": title + " (preview)",
                            "source_urls": ["https://unrelated.example.org/x"]}])
    records, _ = history_checker.collect_history(runs, "2026-11-30-120000-abc123")
    matches = history_checker.match_history(current, records)
    assert matches[0]["strength"] == "similar"
    assert history_checker.duplicate_signal(matches) == "covered_similar"


def test_missing_and_unreadable_history(tmp_path, now):
    records, coverage = history_checker.collect_history(tmp_path / "no-runs", "2026-11-30-120000-abc123")
    assert records == [] and coverage[0]["runs_inspected"] == 0
    runs = tmp_path / "runs"
    bad = runs / "2026-11-29-100000-aaaaaa" / "step-04" / "data" / "selected_topics.json"
    bad.parent.mkdir(parents=True)
    bad.write_text("{not json")
    _, coverage = history_checker.collect_history(runs, "2026-11-30-120000-abc123")
    assert "unreadable" in coverage[0]["errors"][0]


def test_related_topics_within_run(now):
    a = topic(1, now, title="Argus kernel eBPF runtime defense for LLM agents against prompt injection")
    b = topic(2, now, title="Argus kernel eBPF runtime defense for LLM agents (preprint)")
    c = topic(3, now, title="Rocket shuts down its vibe coding platform")
    related = history_checker.related_topics([a, b, c])
    assert [r["event_id"] for r in related["event-001"]] == ["event-002"]
    assert related["event-003"] == []
