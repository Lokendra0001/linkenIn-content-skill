"""Validation of Claude's verification plan and decisions, and derivation of event records.

Claude does the semantic work (clustering, claim extraction, evidence interpretation, source
credibility, verdicts). This module enforces that the verdicts are *grounded*: every cited
excerpt exists in a stored evidence document, every event date has a basis, every source is
assessed, and every status follows from its claims and evidence under fixed rules. Derived
fields (freshness, independent source counts, confidence, eligibility) are computed here,
never taken from the decision file.
"""

from __future__ import annotations

import re
from datetime import timedelta

from scripts.research.date_normalizer import parse_date
from scripts.research.duplicate_detector import is_valid_url
from scripts.research.plan import provider_authorized
from scripts.research.schema import validate_document
from scripts.verification import freshness_checker
from scripts.verification.evidence_collector import excerpt_found
from scripts.verification.source_validator import TIER_RANK

SCHEMA = "verification.schema.json"
VERIFIED = ("verified", "verified_with_corrections")
CREDIBLE = ("primary", "credible_secondary")
USABLE_FETCH = ("success", "partial")
REQUEST_PROVIDER = {"google_news": "google_news", "hacker_news": "hacker_news", "github_release": "github",
                    "github_releases": "github", "github_repository": "github", "arxiv": "research_publications",
                    "url": None}
LOWERABLE_LIMITS = ("max_evidence_requests_per_event", "max_evidence_requests_total", "max_url_hints",
                    "max_requests_per_run")
PRERELEASE_WORDS = re.compile(r"\b(rc\d*|release candidate|pre-?release|beta|alpha|canary|preview|nightly)\b|"
                              r"-rc\.?\d", re.I)
DATEISH = re.compile(r"\d|\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b|\b(yesterday|today|"
                     r"monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", re.I)
DATE_MATCH_TOLERANCE = timedelta(hours=36)

DECISION_CHECKS = (
    "decisions_schema", "events_decided", "claims_decided", "evidence_traceable", "excerpts_match_evidence",
    "sources_assessed", "dates_not_fabricated", "independence_recorded", "primary_source_valid",
    "contradictions_recorded", "corrections_documented", "release_status_accurate",
    "research_findings_not_presented_as_fact", "status_consistent_with_evidence",
)


class PlanError(ValueError):
    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors[:10]))
        self.errors = errors


class DecisionError(ValueError):
    def __init__(self, checks: dict[str, list[str]]):
        failed = {k: v for k, v in checks.items() if v}
        super().__init__("; ".join(f"{k}: {v[0]}" for k, v in failed.items()))
        self.checks = failed


# --------------------------------------------------------------------------- plan
def validate_plan(plan: dict, *, ctx: dict, run_id: str, candidates: dict[str, dict], step02_sha: str,
                  unresolved: set[str]) -> tuple[dict, list[str]]:
    errors = [f"schema: {e}" for e in validate_document(plan, "verification_plan", SCHEMA)]
    if errors:
        raise PlanError(errors)
    warnings = []
    if plan["run_id"] != run_id:
        errors.append(f"run_id {plan['run_id']!r} does not match {run_id!r}")
    if plan["step02_results_sha256"] != step02_sha:
        errors.append("step02_results_sha256 does not match the current Step 02 research_results.json")

    configured = ctx["verification"]
    effective = {k: configured[k] for k in LOWERABLE_LIMITS}
    for k, v in (plan.get("limits") or {}).items():
        if k not in effective:
            errors.append(f"limits.{k}: not a lowerable verification limit")
        elif v > effective[k]:
            errors.append(f"limits.{k}={v} exceeds the configured {effective[k]}; plans may only lower limits")
        else:
            effective[k] = v

    categories = {c["id"] for c in ctx["creator"]["content_categories"]}
    seen_events, assigned, claim_ids, total_requests = set(), {}, set(), 0
    for ev in plan["events"]:
        eid = ev["event_id"]
        if eid in seen_events:
            errors.append(f"duplicate event_id {eid}")
        seen_events.add(eid)
        for cid in ev["candidate_ids"]:
            if cid not in candidates:
                errors.append(f"{eid}: unknown candidate {cid}")
            elif cid in assigned:
                errors.append(f"{cid} is assigned to both {assigned[cid]} and {eid}")
            else:
                assigned[cid] = eid
        if ev["lead_candidate_id"] not in ev["candidate_ids"]:
            errors.append(f"{eid}: lead_candidate_id is not one of its candidates")
        if ev["category"] not in categories:
            errors.append(f"{eid}: category {ev['category']!r} is not a configured category id")
        if ev["freshness_class"] not in ctx["freshness"]:
            errors.append(f"{eid}: freshness_class {ev['freshness_class']!r} is not configured")
        if not any(c["central"] for c in ev["claims"]):
            errors.append(f"{eid}: at least one claim must be central")
        for c in ev["claims"]:
            if not c["claim_id"].startswith(eid + "-c"):
                errors.append(f"{eid}: claim id {c['claim_id']} must start with '{eid}-c'")
            if c["claim_id"] in claim_ids:
                errors.append(f"duplicate claim id {c['claim_id']}")
            claim_ids.add(c["claim_id"])
            if c.get("from_candidate_id") and c["from_candidate_id"] not in ev["candidate_ids"]:
                errors.append(f"{c['claim_id']}: from_candidate_id is not in {eid}")
        if len(ev["evidence_requests"]) > effective["max_evidence_requests_per_event"]:
            errors.append(f"{eid}: {len(ev['evidence_requests'])} evidence requests exceed "
                          f"{effective['max_evidence_requests_per_event']}")
        total_requests += len(ev["evidence_requests"])
        for r in ev["evidence_requests"]:
            provider = REQUEST_PROVIDER[r["kind"]]
            if provider:
                ok, reason = provider_authorized(provider, ctx)
                if not ok:
                    errors.append(f"{eid}: {r['kind']} request needs provider {provider}, which is {reason}")
            if r["kind"] == "url" and not is_valid_url(r["url"]):
                errors.append(f"{eid}: invalid URL {r['url']!r}")
    missing = set(candidates) - set(assigned)
    if missing:
        errors.append(f"{len(missing)} candidates are not assigned to any event, e.g. {sorted(missing)[:3]}")
    if total_requests > effective["max_evidence_requests_total"]:
        errors.append(f"{total_requests} evidence requests exceed {effective['max_evidence_requests_total']}")
    hints = plan.get("url_hints") or []
    if len(hints) > effective["max_url_hints"]:
        errors.append(f"{len(hints)} URL hints exceed {effective['max_url_hints']}")
    for h in hints:
        if h["candidate_id"] not in candidates:
            errors.append(f"url hint for unknown candidate {h['candidate_id']}")
        elif h["candidate_id"] not in unresolved:
            warnings.append(f"url hint for {h['candidate_id']} ignored: its publisher URL is already known")
        if not is_valid_url(h["url"]):
            errors.append(f"invalid url hint {h['url']!r}")
    if errors:
        raise PlanError(errors)
    return {**plan, "effective_limits": effective, "validation_warnings": warnings}, warnings


# --------------------------------------------------------------------------- decisions
def _date_basis_ok(od: dict, docs: dict, now) -> str | None:
    """None when the event date is grounded in evidence, else the reason it is not."""
    value = od.get("value")
    if value is None:
        if od["date_type"] != "unknown" or od["basis"] != "none":
            return "a null event date needs date_type 'unknown' and basis 'none'"
        return None
    dt = parse_date(value, now=now)
    if dt is None:
        return f"event date {value!r} is unparseable or in the future"
    doc = docs.get(od.get("evidence_id"))
    if doc is None:
        return f"event date {value!r} cites evidence {od.get('evidence_id')!r} not in this event's evidence"
    if od["basis"] == "none":
        return f"event date {value!r} has basis 'none'"
    if od["basis"] == "metadata":
        stated = [doc.get("published_at"), doc.get("updated_at")]
        stated += [r.get("published_at") for r in (doc.get("structured") or {}).get("releases", [])]
        stated += [(doc.get("structured") or {}).get("created_at")]
        parsed = [parse_date(s, now=now) for s in stated if s]
        if not any(p and abs(p - dt) <= DATE_MATCH_TOLERANCE for p in parsed):
            return f"event date {value!r} does not match any date in {doc['evidence_id']}'s metadata"
        return None
    excerpt = od.get("excerpt") or ""
    if not excerpt or not excerpt_found(excerpt, doc.get("text") or ""):
        return f"event date excerpt is not found in {doc['evidence_id']}"
    if not DATEISH.search(excerpt):
        return "event date excerpt contains no date expression"
    return None


def check_decisions(decisions: dict, *, plan: dict, evidence_files: dict[str, dict], candidates: dict[str, dict],
                    ctx: dict, now, verified_at: str) -> tuple[list[dict], dict[str, dict], dict[str, list[str]]]:
    """Returns (event records, source assessments by key, check name -> errors)."""
    checks = {name: [] for name in DECISION_CHECKS}
    checks["decisions_schema"] = validate_document(decisions, "verification_decisions", SCHEMA)
    if checks["decisions_schema"]:
        return [], {}, checks
    if decisions["run_id"] != plan["run_id"]:
        checks["decisions_schema"].append("run_id does not match the verification plan")

    assessments: dict[str, dict] = {}
    for a in decisions["source_assessments"]:
        if a["source_key"] in assessments:
            checks["sources_assessed"].append(f"duplicate source assessment for {a['source_key']}")
        assessments[a["source_key"]] = a
    tier_of = lambda doc: (assessments.get(doc["source_key"]) or {}).get("tier")  # noqa: E731

    planned = {e["event_id"]: e for e in plan["events"]}
    decided = {}
    for ed in decisions["events"]:
        if ed["event_id"] in decided:
            checks["events_decided"].append(f"{ed['event_id']} decided twice")
        decided[ed["event_id"]] = ed
    for eid in set(planned) - set(decided):
        checks["events_decided"].append(f"{eid} has no decision")
    for eid in set(decided) - set(planned):
        checks["events_decided"].append(f"{eid} is not in the verification plan")

    categories = {c["id"] for c in ctx["creator"]["content_categories"]}
    records = []
    for eid in [e["event_id"] for e in plan["events"] if e["event_id"] in decided]:
        ed, pe = decided[eid], planned[eid]
        docs = {d["evidence_id"]: d for d in evidence_files[eid]["documents"]}
        err = lambda name, msg: checks[name].append(f"{eid}: {msg}")  # noqa: E731
        if ed["category"] not in categories:
            err("decisions_schema", f"category {ed['category']!r} is not configured")

        # ---- claims
        planned_claims = {c["claim_id"]: c for c in pe["claims"]}
        claims, seen = [], set()
        for cd in ed["claims"]:
            cid = cd["claim_id"]
            if cid in seen:
                err("claims_decided", f"claim {cid} decided twice")
            seen.add(cid)
            base = planned_claims.get(cid)
            if base is None:
                if not cid.startswith(eid + "-c") or not all(k in cd for k in ("text", "claim_type",
                                                                                "assertion_type", "central")):
                    err("claims_decided", f"new claim {cid} needs an '{eid}-c' id, text, claim_type, "
                                          "assertion_type and central")
                    continue
                base = {"from_candidate_id": None}
            claims.append({**base, **cd})
        for cid in set(planned_claims) - seen:
            err("claims_decided", f"planned claim {cid} has no decision")

        for c in claims:
            cites = c["evidence"]
            for cite in cites:
                doc = docs.get(cite["evidence_id"])
                if doc is None:
                    err("evidence_traceable", f"{c['claim_id']} cites {cite['evidence_id']}, which is not in "
                                              "this event's evidence file")
                    continue
                if doc["fetch_status"] not in USABLE_FETCH or not doc.get("text"):
                    err("evidence_traceable", f"{c['claim_id']} cites {doc['evidence_id']}, which has no retrieved "
                                              f"content ({doc['fetch_status']})")
                    continue
                if not excerpt_found(cite["excerpt"], doc["text"]):
                    err("excerpts_match_evidence", f"{c['claim_id']}: excerpt not found in {doc['evidence_id']}: "
                                                   f"{cite['excerpt'][:80]!r}")
                if doc["source_key"] not in assessments:
                    err("sources_assessed", f"{doc['source_key']} (cited by {c['claim_id']}) has no source assessment")
                if (doc["kind"] == "arxiv_paper" and not (doc.get("structured") or {}).get("journal_ref")
                        and cite["stance"] == "supports" and c["claim_type"] == "research_finding"
                        and c["assertion_type"] == "fact"):
                    err("research_findings_not_presented_as_fact",
                        f"{c['claim_id']} presents a preprint finding as fact; use assertion_type research_finding")
            supports = [docs[x["evidence_id"]] for x in cites if x["stance"] == "supports" and x["evidence_id"] in docs]
            contradicts = [x for x in cites if x["stance"] == "contradicts" and x["evidence_id"] in docs]
            c["_support_tiers"] = [tier_of(d) for d in supports]
            c["_support_ids"] = [d["evidence_id"] for d in supports]
            if c["status"] in ("supported", "partially_supported") and not supports:
                err("status_consistent_with_evidence", f"{c['claim_id']} is {c['status']} but cites no supporting "
                                                       "evidence")
            if c["status"] == "contradicted" and not contradicts:
                err("status_consistent_with_evidence", f"{c['claim_id']} is contradicted but cites no "
                                                       "contradicting evidence")
            if contradicts and c["status"] in ("supported", "partially_supported") and not c.get("contradiction_note"):
                err("contradictions_recorded", f"{c['claim_id']} has contradicting evidence but no contradiction_note")
            if c["claim_type"] == "software_release" and c["status"] in ("supported", "partially_supported"):
                for d in supports:
                    vc = (d.get("structured") or {}).get("version_class")
                    if vc and vc != "stable" and not PRERELEASE_WORDS.search(
                            ed["normalized_title"] + " " + ed["event_summary"]):
                        err("release_status_accurate", f"{d['evidence_id']} is a {vc} release; the normalized title "
                                                       "or summary must say so")

        # ---- dates and freshness
        od = ed["original_event_date"]
        problem = _date_basis_ok(od, docs, now)
        if problem:
            err("dates_not_fabricated", problem)
        if od.get("evidence_id") and od["evidence_id"] in docs and docs[od["evidence_id"]]["source_key"] not in assessments:
            err("sources_assessed", f"{docs[od['evidence_id']]['source_key']} (event date source) is not assessed")
        freshness = freshness_checker.assess(od.get("value") if not problem else None, pe["freshness_class"], now, ctx)
        pub_dates = []
        for cid in pe["candidate_ids"]:
            c = candidates[cid]
            if c.get("published_at"):
                pub_dates.append({"source": c.get("source_name") or cid, "url": c.get("resolved_url")
                                  or c.get("original_url") or c["discovery_url"], "published_at": c["published_at"],
                                  "basis": f"step02:{(c.get('date_sources') or {}).get('published_at', 'unknown')}"})
        for d in docs.values():
            if d.get("published_at") and d["kind"] == "article":
                pub_dates.append({"source": d["source_key"], "url": d["url"], "published_at": d["published_at"],
                                  "basis": f"{d['evidence_id']}:{d['date_sources'].get('published_at', 'metadata')}"})
        notes = freshness_checker.date_notes(od.get("value"), [p["published_at"] for p in pub_dates], now)

        # ---- origins and independence
        support_ids = {i for c in claims for i in c.get("_support_ids", [])}
        origin_of, origin_ids = {}, set()
        for o in ed["evidence_origins"]:
            if o["origin_id"] in origin_ids:
                err("independence_recorded", f"duplicate origin_id {o['origin_id']}")
            origin_ids.add(o["origin_id"])
            for x in o["evidence_ids"]:
                if x not in docs:
                    err("independence_recorded", f"origin {o['origin_id']} lists unknown evidence {x}")
                elif x in origin_of:
                    err("independence_recorded", f"{x} is in two evidence origins")
                origin_of[x] = o["origin_id"]
        for x in support_ids - set(origin_of):
            err("independence_recorded", f"supporting evidence {x} is not assigned to an evidence origin")
        supporting_origins = {origin_of[x] for x in support_ids if x in origin_of}
        credible_origins = {origin_of[x] for x in support_ids if x in origin_of and tier_of(docs[x]) in CREDIBLE}

        # ---- primary source and corrections
        primary = ed.get("primary_source_evidence_id")
        if primary:
            if primary not in docs:
                err("primary_source_valid", f"primary source {primary} is not in this event's evidence")
            elif tier_of(docs[primary]) != "primary":
                err("primary_source_valid", f"{primary} ({docs[primary]['source_key']}) is not assessed as primary")
        for corr in ed["corrections"]:
            if corr["evidence_id"] not in docs:
                err("corrections_documented", f"correction cites {corr['evidence_id']}, not in this event's evidence")
        if ed["headline_accuracy"] == "corrected" and not any(c["field"] == "headline" for c in ed["corrections"]):
            err("corrections_documented", "headline_accuracy 'corrected' needs a headline correction")

        # ---- status rules
        status = ed["verification_status"]
        central = [c for c in claims if c["central"]]
        credible = lambda c: any(t in CREDIBLE for t in c.get("_support_tiers", []))  # noqa: E731
        all_central = bool(central) and all(c["status"] == "supported" and credible(c) for c in central)
        any_contra = any(c["status"] == "contradicted" for c in claims)
        central_contra = any(c["status"] == "contradicted" for c in central)
        nd = ed.get("new_development")
        nd_ok = bool(nd) and any(c["claim_id"] == nd["claim_id"] and c["status"] == "supported" and credible(c)
                                 for c in claims)
        if nd and not nd_ok:
            err("status_consistent_with_evidence", "new_development must name a supported, credibly sourced claim")
        fresh_ok = freshness["status"] in ("current", "evergreen") or (freshness["status"] == "stale" and nd_ok)
        bad = None
        if status in VERIFIED:
            if not all_central:
                bad = "every central claim must be supported by a primary or credible secondary source"
            elif not fresh_ok:
                bad = (f"freshness is {freshness['status']}: a stale event needs a supported new_development, and "
                       "an unknown event date cannot be verified as current news")
            elif ed["headline_accuracy"] not in ("accurate", "corrected"):
                bad = f"headline_accuracy {ed['headline_accuracy']!r} cannot be verified"
            elif status == "verified" and (ed["corrections"] or any_contra or ed["headline_accuracy"] != "accurate"):
                bad = "corrections, contradicted claims or a corrected headline require verified_with_corrections"
            elif status == "verified_with_corrections" and not ed["corrections"]:
                bad = "verified_with_corrections needs at least one documented correction"
        elif status == "contradicted" and not central_contra:
            bad = "contradicted needs a contradicted central claim"
        elif status == "outdated" and freshness["status"] != "stale":
            bad = f"outdated needs a stale event date under the {pe['freshness_class']} policy (it is " \
                  f"{freshness['status']})"
        elif status == "outdated" and nd_ok:
            bad = "an event with a supported new development is not outdated"
        elif status in ("partially_verified", "unverified") and central_contra:
            bad = "a contradicted central claim makes the event contradicted"
        elif status == "partially_verified" and (all_central and fresh_ok or not any(
                c["status"] in ("supported", "partially_supported") for c in claims)):
            bad = "partially_verified needs some supported information and an unresolved central claim"
        if bad:
            err("status_consistent_with_evidence", f"{status}: {bad}")
        if status not in VERIFIED and not ed["limitations"]:
            err("status_consistent_with_evidence", f"{status}: a rejected event must record limitations stating "
                                                   "what evidence is missing or why it fails the policy")

        # ---- derived confidence
        primary_backed = bool(central) and all("primary" in c.get("_support_tiers", []) for c in central)
        if primary_backed:
            confidence, basis = "high", "every central claim is supported by a primary source"
        elif all_central and len(credible_origins) >= 2:
            confidence, basis = "high", f"central claims supported by {len(credible_origins)} independent credible origins"
        elif all_central:
            confidence, basis = "medium", "central claims supported by a single credible secondary origin"
        else:
            confidence, basis = "low", "not every central claim has primary or credible secondary support"

        def claim_out(c):
            return {"claim_id": c["claim_id"], "event_id": eid, "text": c["text"], "claim_type": c["claim_type"],
                    "assertion_type": c["assertion_type"], "central": c["central"],
                    "from_candidate_id": c.get("from_candidate_id"), "status": c["status"],
                    "explanation": c["explanation"], "contradiction_note": c.get("contradiction_note"),
                    "evidence": [{**x, "url": docs[x["evidence_id"]]["url"],
                                  "source_key": docs[x["evidence_id"]]["source_key"],
                                  "tier": tier_of(docs[x["evidence_id"]])}
                                 for x in c["evidence"] if x["evidence_id"] in docs]}

        def src(x):
            d = docs[x]
            url = (d.get("canonical_url") or d.get("final_url") or d["url"]) if d["kind"] == "article" else d["url"]
            return {"evidence_id": x, "url": url, "source_key": d["source_key"],
                    "source_name": (assessments.get(d["source_key"]) or {}).get("source_name") or d.get("publisher"),
                    "tier": tier_of(d) or "low_confidence", "origin_id": origin_of.get(x), "kind": d["kind"]}

        by_tier = {}
        for x in support_ids:
            if x in docs:
                t = tier_of(docs[x]) or "unassessed"
                by_tier[t] = by_tier.get(t, 0) + 1
        best = min((t for t in by_tier if t in TIER_RANK), key=TIER_RANK.get, default=None)
        out_claims = [claim_out(c) for c in claims]
        records.append({
            "event_id": eid, "candidate_ids": pe["candidate_ids"], "lead_candidate_id": pe["lead_candidate_id"],
            "original_titles": [{"candidate_id": cid, "title": candidates[cid]["title"],
                                 "source_name": candidates[cid].get("source_name")} for cid in pe["candidate_ids"]],
            "normalized_title": ed["normalized_title"], "headline_accuracy": ed["headline_accuracy"],
            "category": ed["category"], "event_summary": ed["event_summary"], "original_event_date": od,
            "publication_dates": pub_dates, "date_notes": notes, "freshness_status": freshness,
            "primary_source": src(primary) if primary in docs else None,
            "supporting_sources": [src(x) for x in sorted(support_ids) if x in docs],
            "independent_source_count": len(supporting_origins),
            "independent_credible_source_count": len(credible_origins),
            "evidence_origins": ed["evidence_origins"],
            "source_credibility": {"best_supporting_tier": best, "supporting_by_tier": by_tier},
            "verified_claims": [c for c in out_claims if c["status"] == "supported"],
            "partially_supported_claims": [c for c in out_claims if c["status"] == "partially_supported"],
            "unverified_claims": [c for c in out_claims if c["status"] == "unverified"],
            "contradicted_claims": [c for c in out_claims if c["status"] == "contradicted"],
            "corrections": ed["corrections"], "new_development": nd,
            "verification_status": status, "verification_confidence": confidence, "confidence_basis": basis,
            "verification_reason": ed["verification_reason"], "limitations": ed["limitations"],
            "verified_at": verified_at, "eligible_for_topic_selection": status in VERIFIED,
            "evidence_file": f"evidence/{eid}.json",
        })
    return records, assessments, checks


def dispositions(records: list[dict], candidates: dict[str, dict]) -> list[dict]:
    out = []
    for r in records:
        for cid in r["candidate_ids"]:
            c = candidates[cid]
            lead = cid == r["lead_candidate_id"]
            out.append({"candidate_id": cid, "title": c["title"], "source_name": c.get("source_name"),
                        "event_id": r["event_id"], "role": "lead" if lead else "duplicate",
                        "disposition": r["verification_status"] if lead else "duplicate",
                        "event_verification_status": r["verification_status"],
                        "discovery_url": c["discovery_url"], "resolved_url": c.get("resolved_url"),
                        "resolution_status": c.get("resolution_status") or "unknown"})
    return out
