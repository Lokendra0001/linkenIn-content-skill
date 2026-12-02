from scripts.persistence.identity import compare, event_fingerprint, new_topic_id, strong
from scripts.persistence.research_context import compare_research


def item(title, date, urls=()):
    return {"title": title, "event_date": date, "category": "ai_automation", "urls": set(urls),
            "fingerprint": event_fingerprint(title, date, "ai_automation")}


def test_exact_event_has_stable_identity():
    first = item("Example product launch", "2026-11-30")
    same = item("Example product launch", "2026-11-30")
    assert compare(first, same)["signal"] == "same_fingerprint"
    assert new_topic_id("creator", first["fingerprint"], None) == new_topic_id("creator", same["fingerprint"], None)


def test_similar_new_development_requires_editorial_review():
    first = item("Example product launches new agent platform", "2026-11-30")
    other = item("Example product launches new agent security platform", "2026-12-01")
    match = compare(first, other)
    assert match and match["signal"] == "possible"
    assert not strong([match])


def test_old_shared_page_with_changed_story_is_not_automatically_merged():
    first = item("Example platform launches", "2026-11-01", ["https://example.test/news"])
    other = item("Example platform faces security breach", "2026-11-30", ["https://example.test/news"])
    assert compare(first, other)["signal"] == "possible"


def test_research_match_preserves_verification_reference_without_treating_discovery_as_publication():
    snapshot = {"backlog": [{"topic_id": "tp-123456789abc", "normalized_title": "Example product launch",
                             "category": "ai_automation", "primary_source_url": "https://example.test/news",
                             "verification_status": "verified", "last_verified_at": "2026-11-30T00:00:00Z",
                             "evidence_reference": {"run_id": "earlier"}}]}
    candidate = {"candidate_id": "candidate", "title": "Example product launch", "category": "ai_automation",
                 "canonical_url": "https://example.test/news", "published_at": "2026-12-01T00:00:00Z"}
    match = compare_research([candidate], snapshot)[0]["matches"][0]
    assert match["signal"] == "shared_url"
    assert match["evidence_reference"]["run_id"] == "earlier"
