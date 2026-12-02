"""Conservative reuse of unchanged educational source documents in Step 03."""
from __future__ import annotations

import copy
import hashlib
from datetime import timedelta

from scripts.persistence.identity import canonical_urls
from scripts.research.date_normalizer import parse_date
from scripts.verification.claim_validator import VERIFIED
from scripts.verification.evidence_collector import evidence_id
from scripts.verification.url_resolver import new_record


def approved_documents(decisions, candidates, snapshot, evidence, config, now):
    """Return candidate -> cached documents after explicit editorial confirmation.

    Decisions are hints, never claim verdicts. Only exact article URLs for eligible
    educational/evergreen records inside their reverification window can use old evidence.
    News, changed claims, and uncertain matches must be fetched and verified normally.
    """
    rows = {r["topic_id"]: r for r in snapshot["backlog"]}
    by_candidate = {c["candidate_id"]: c for c in candidates}
    out = {}
    seen = set()
    for choice in decisions:
        cid, tid = choice.get("candidate_id"), choice.get("topic_id")
        if cid in seen or cid not in by_candidate or tid not in rows:
            raise ValueError("reuse decisions contain an unknown or repeated candidate/topic")
        seen.add(cid)
        if choice.get("unchanged_claims") is not True or not (choice.get("reason") or "").strip():
            raise ValueError(f"{cid}: reuse needs an explicit unchanged-claims decision and reason")
        row = rows[tid]
        cls = row.get("freshness_class")
        if row.get("status") in ("awaiting_verification", "expired", "rejected", "archived", "superseded", "failed"):
            raise ValueError(f"{cid}: stored topic is not in a reusable state")
        if cls not in ("educational", "evergreen") or row.get("verification_status") not in VERIFIED:
            raise ValueError(f"{cid}: only previously verified educational or evergreen evidence can be reused")
        verified_at = parse_date(row.get("last_verified_at"), now=now) if row.get("last_verified_at") else None
        days = config["reverification_after_days"].get(cls)
        if verified_at is None or not days or now - verified_at > timedelta(days=days):
            raise ValueError(f"{cid}: prior verification has expired or has no valid timestamp")
        url = new_record(by_candidate[cid]).get("resolved_url")
        stored = [row.get("primary_source_url")] + list(row.get("supporting_source_urls") or [])
        if not url or not canonical_urls([url]) & canonical_urls(stored):
            raise ValueError(f"{cid}: candidate does not share an exact prior source URL")
        ref = row.get("evidence_reference") or {}
        doc = evidence._doc(f"{ref.get('run_id')}/{ref.get('evidence_file')}") if ref else None
        if not doc:
            raise ValueError(f"{cid}: prior evidence is unavailable")
        matches = [d for d in doc.get("documents", []) if d.get("evidence_id") == evidence_id("article", url)
                   and d.get("fetch_status") in ("success", "partial")]
        if not matches:
            raise ValueError(f"{cid}: prior evidence lacks the exact cached article")
        old = copy.deepcopy(matches[0])
        retrieved_at = parse_date(old.get("retrieved_at"), now=now) if old.get("retrieved_at") else None
        if retrieved_at is None or now - retrieved_at > timedelta(days=days):
            raise ValueError(f"{cid}: cached article retrieval is too old or undated")
        body = old.get("text") or ""
        expected_hash = "sha256:" + hashlib.sha256(body.encode()).hexdigest()
        if not body or old.get("text_sha256") != expected_hash:
            raise ValueError(f"{cid}: cached article text is empty or its integrity check failed")
        old["candidate_ids"] = [cid]
        old["notes"] = ((old.get("notes") or "") + f" Reused from {ref.get('run_id')}/{ref.get('evidence_file')}; "
                        f"last verified {row['last_verified_at']}. {choice['reason']}").strip()
        out[cid] = [old]
    return out
