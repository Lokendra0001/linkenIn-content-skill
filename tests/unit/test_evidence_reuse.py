from datetime import datetime, timedelta, timezone
import hashlib

import pytest

from scripts.persistence.evidence_reuse import approved_documents
from scripts.research.config_loader import build_selection_context
from scripts.verification.evidence_collector import evidence_id

NOW = datetime(2026, 11, 30, tzinfo=timezone.utc)
URL = "https://example.test/guide"


class Evidence:
    def _doc(self, path):
        return {"documents": [{"evidence_id": evidence_id("article", URL), "fetch_status": "success",
                               "notes": None, "candidate_ids": ["old"], "text": "Fixture text",
                               "retrieved_at": (NOW - timedelta(days=1)).isoformat(),
                               "text_sha256": "sha256:" + hashlib.sha256(b"Fixture text").hexdigest()}]}


def inputs():
    candidate = {"candidate_id": "new", "title": "Guide", "discovery_provider": "official_feeds",
                 "discovery_url": URL, "original_url": URL}
    row = {"topic_id": "tp-123456789abc", "freshness_class": "educational", "verification_status": "verified",
           "last_verified_at": (NOW - timedelta(days=1)).isoformat(), "primary_source_url": URL,
           "evidence_reference": {"run_id": "earlier", "evidence_file": "step-03/evidence/event-001.json"}}
    decision = {"candidate_id": "new", "topic_id": row["topic_id"], "unchanged_claims": True,
                "reason": "Fixture reviews the unchanged claim."}
    return candidate, row, decision, build_selection_context()["persistence"]


def test_approved_current_educational_evidence_retains_provenance():
    candidate, row, decision, cfg = inputs()
    docs = approved_documents([decision], [candidate], {"backlog": [row]}, Evidence(), cfg, NOW)
    assert docs["new"][0]["candidate_ids"] == ["new"]
    assert "earlier/step-03/evidence" in docs["new"][0]["notes"]


@pytest.mark.parametrize("change", ["stale", "news", "unconfirmed", "different_url"])
def test_evidence_reuse_rejects_unsafe_cases(change):
    candidate, row, decision, cfg = inputs()
    if change == "stale":
        row["last_verified_at"] = (NOW - timedelta(days=100)).isoformat()
    elif change == "news":
        row["freshness_class"] = "recent_news"
    elif change == "unconfirmed":
        decision["unchanged_claims"] = False
    else:
        candidate["original_url"] = "https://example.test/another"
    with pytest.raises(ValueError):
        approved_documents([decision], [candidate], {"backlog": [row]}, Evidence(), cfg, NOW)
