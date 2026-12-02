"""Step 03 — News Verification entry point.

    prepare   --run-id ID [--rerun]              resolve publisher URLs, fetch each candidate's own
                                                 source, write the context Claude plans from
    collect   --run-id ID --plan FILE [--rerun]  run Claude's verification plan: URL hints and
                                                 evidence requests -> evidence/event-NNN.json
    finalize  --run-id ID --decisions FILE [--rerun]
                                                 validate Claude's verdicts against the stored
                                                 evidence and write the Step 03 outputs

Scripts never decide whether a claim is true. Claude extracts claims, clusters events,
assesses sources and decides verdicts; the scripts fetch, store, check and report.
Outputs go to runs/<run-id>/step-03/. Exit codes: 0 success / success_with_warnings /
no_verified_topics, 1 failed (including invalid plan or decisions), 2 blocked.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import logging
import shutil
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.research.article_extractor import RobotsPolicy  # noqa: E402
from scripts.research.config_loader import ConfigError, DEFAULT_CONFIG_DIR, build_research_context  # noqa: E402
from scripts.research.date_normalizer import iso, parse_date, utcnow  # noqa: E402
from scripts.research.plan import provider_authorized  # noqa: E402
from scripts.research.schema import validate_document  # noqa: E402
from scripts.utils.http_client import HttpClient  # noqa: E402
from scripts.utils.run_log import attach_log  # noqa: E402
from scripts.utils.run_paths import (DEFAULT_RUNS_DIR, read_json, resolve_run, step_data_dir,  # noqa: E402
                                     step_file_hashes, step_root, update_step_status, write_json)
from scripts.verification import claim_validator, result_validator  # noqa: E402
from scripts.verification.claim_validator import DecisionError, PlanError  # noqa: E402
from scripts.verification.evidence_collector import (ARXIV_ID, EvidenceCollector, article_document,  # noqa: E402
                                                     request_for_url, shared_origin_pairs)
from scripts.verification.source_validator import build_signals  # noqa: E402
from scripts.verification.url_resolver import PROVIDER as RESOLUTION, UrlResolver, new_record  # noqa: E402

STEP = "03"
SCHEMA_VERSION = "1.0"
EXIT_CODES = {"success": 0, "success_with_warnings": 0, "no_verified_topics": 0, "prepared": 0, "collected": 0,
              "failed": 1, "blocked": 2}
PREVIEW_CHARS = 1500
log = logging.getLogger("verification.step03")


class BlockedError(RuntimeError):
    pass


# --------------------------------------------------------------------------- files
def sha256_file(path: Path) -> str:
    return "sha256:" + hashlib.sha256(Path(path).read_bytes()).hexdigest()


def step02_hashes(run_dir: Path) -> dict[str, str]:
    return step_file_hashes(run_dir, ("02",))


def load_step02(run_dir: Path) -> dict:
    step02 = step_data_dir(run_dir, "02")
    try:
        results = read_json(step02 / "research_results.json")
        validation = read_json(step02 / "validation_report.json")
    except FileNotFoundError as e:
        raise BlockedError(f"Step 02 output missing: {e.filename}")
    if results.get("stage") != "reviewed":
        raise BlockedError("Step 02 relevance review has not been applied (stage is "
                           f"{results.get('stage')!r}); run execute_step02.py review first")
    if not validation.get("passed"):
        raise BlockedError("Step 02 validation report did not pass")
    return results


def archive(paths: list[Path], dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    for p in paths:
        if p.exists():
            shutil.move(str(p), str(dest / p.name))


def step_log(step_dir: Path):
    return attach_log(step_dir / "execution.log", "verification", "research")


def make_client(ctx: dict, state: dict | None = None, **kw) -> HttpClient:
    """HTTP client with the verification budgets, minus what earlier phases already used."""
    v = ctx["verification"]
    limits = (state or {}).get("effective_limits") or {}
    used_total, used_by = 0, {}
    for p in ((state or {}).get("phases") or {}).values():
        http = p.get("http") or {}
        used_total += http.get("requests_total", 0)
        for k, n in (http.get("requests_by_provider") or {}).items():
            used_by[k] = used_by.get(k, 0) + n
    budgets = {k: max(0, int(n) - used_by.get(k, 0)) for k, n in v["provider_budgets"].items()}
    run_limit = int(limits.get("max_requests_per_run", v["max_requests_per_run"]))
    return HttpClient(timeout=v["request_timeout_seconds"], max_retries=int(v["max_retries"]),
                      max_concurrency=int(v["max_concurrent_requests"]), max_requests=max(0, run_limit - used_total),
                      provider_budgets=budgets, max_bytes=int(v["max_response_bytes"]), **kw)


def network_unavailable(client: HttpClient) -> bool:
    """True when requests were attempted and not a single one got an HTTP response."""
    log_ = client.request_log
    return bool(log_) and all(e["status"] is None and e["error"] in ("network", "timeout") for e in log_)


def phase_record(started, client: HttpClient, errors: list[dict], **extra) -> dict:
    finished = utcnow()
    return {"started_at": iso(started), "finished_at": iso(finished),
            "duration_seconds": round((finished - started).total_seconds(), 1), "http": client.stats(),
            "errors": errors, **extra}


# --------------------------------------------------------------------------- prepare
def candidate_view(c: dict, record: dict, docs: list[dict]) -> dict:
    return {
        "candidate_id": c["candidate_id"], "title": c["title"], "source_name": c.get("source_name"),
        "source_type": c["source_type"], "discovery_provider": c["discovery_provider"], "category": c.get("category"),
        "relevance_reason": c.get("relevance_reason"), "description": c.get("description"),
        "dates": {k: c.get(k) for k in ("published_at", "event_at", "updated_at", "first_seen_at")}
        | {"date_sources": c.get("date_sources"), "date_confidence": c.get("date_confidence"),
           "date_flags": c.get("date_flags")},
        "step02_event_cluster_id": c.get("event_cluster_id"),
        "also_discovered_via": [v.get("provider") for v in c.get("also_discovered_via", [])],
        "engagement_signals": c.get("engagement_signals"),
        "urls": {"discovery_url": c["discovery_url"], "resolved_url": record["resolved_url"],
                 "resolution_status": record["resolution_status"], "resolution_method": record["resolution_method"]},
        "documents": [{"evidence_id": d["evidence_id"], "kind": d["kind"], "url": d["url"],
                       "fetch_status": d["fetch_status"], "notes": d["notes"], "title": d["title"],
                       "publisher": d["publisher"], "author": d["author"], "published_at": d["published_at"],
                       "updated_at": d["updated_at"], "structured": d["structured"],
                       "attribution_snippets": d["attribution_snippets"], "text_preview": d["text"][:PREVIEW_CHARS]}
                      for d in docs],
    }


async def prepare(run_dir: Path, ctx: dict, *, rerun: bool = False, transport=None, resolver=None,
                  sleep=asyncio.sleep, reused_documents: dict | None = None) -> dict:
    results = load_step02(run_dir)
    step_dir = step_data_dir(run_dir, "03")
    if step_dir.exists() and any(step_dir.iterdir()):
        if not rerun:
            raise FileExistsError(f"{step_dir} already exists; pass --rerun to supersede it")
        shutil.move(str(step_root(run_dir, "03")), str(run_dir / f"step-03.superseded-{utcnow():%Y%m%d%H%M%S}"))
        step_dir = step_data_dir(run_dir, "03")
    step_dir.mkdir(parents=True, exist_ok=True)
    with step_log(step_dir):
        update_step_status(run_dir, STEP, "running", stage="prepare")
        started = utcnow()
        candidates = {c["candidate_id"]: c for c in results["candidates"]}
        log.info("prepare started", extra={"run_id": run_dir.name, "candidates": len(candidates)})
        async with make_client(ctx, transport=transport, resolver=resolver, sleep=sleep) as client:
            robots = RobotsPolicy(client, provider=RESOLUTION)
            urls = UrlResolver(client, ctx, robots=robots)
            collector = EvidenceCollector(client, ctx, robots=robots, sleep=sleep)
            records = {cid: new_record(c) for cid, c in candidates.items()}
            for cid, docs in (reused_documents or {}).items():
                if cid not in candidates:
                    raise BlockedError(f"reused evidence refers to unknown candidate {cid}")
                for document in docs:
                    collector.keep(document, [cid])

            async def one(cid):
                c, rec = candidates[cid], records[cid]
                if rec["resolution_status"] == "unresolved":
                    page = await urls.resolve(c, rec)
                    if page is not None:
                        collector.keep(article_document(page, rec["resolved_url"], {"kind": "url",
                                        "url": rec["resolved_url"], "purpose": "resolved publisher article"},
                                                         collector.text_chars), [cid])
                    return
                req = request_for_url(rec["resolved_url"])
                if req["kind"] != "arxiv":      # arXiv IDs are fetched in one batched request below
                    await collector.fetch({**req, "purpose": "candidate source"}, [cid])

            arxiv = {cid: ARXIV_ID.search(r["resolved_url"]).group(1) for cid, r in records.items()
                     if r["resolved_url"] and ARXIV_ID.search(r["resolved_url"])}
            async def papers():
                if not arxiv:
                    return
                docs = await collector.arxiv_batch(list(arxiv.values()), {
                    "kind": "arxiv", "purpose": "candidate source", "arxiv_id": ",".join(arxiv.values())})
                for cid, doc in zip(arxiv, docs):     # one document per requested ID, in order
                    collector.keep(doc, [cid])

            await asyncio.gather(papers(), *(one(cid) for cid in candidates))
            blocked = network_unavailable(client)
            errors = urls.errors + collector.errors
            state = {"schema_version": SCHEMA_VERSION, "run_id": run_dir.name,
                     "step02_results_sha256": sha256_file(step_data_dir(run_dir, "02") / "research_results.json"),
                     "step02_files": step02_hashes(run_dir),
                     "step02_config_fingerprint": results.get("config_fingerprint"),
                     "phases": {"prepare": phase_record(started, client, errors, blocked=blocked)}}

        store = collector.store
        docs_by_candidate = {cid: [d for d in store.values() if cid in d["candidate_ids"]] for cid in candidates}
        for cid, rec in records.items():       # resolution facts available to later phases
            candidates[cid]["resolved_url"] = rec["resolved_url"]
        write_json(step_dir / "resolved_urls.json", {"schema_version": SCHEMA_VERSION, "run_id": run_dir.name,
                                                     "generated_at": iso(started), "updated_at": iso(utcnow()),
                                                     "candidates": list(records.values())})
        write_json(step_dir / "evidence_store.json", {"schema_version": SCHEMA_VERSION, "run_id": run_dir.name,
                                                      "documents": store})
        signals = build_signals(list(store.values()), list(candidates.values()), ctx)
        groups = {}
        for c in candidates.values():
            if c.get("event_cluster_id"):
                groups.setdefault(c["event_cluster_id"], []).append(c["candidate_id"])
        write_json(step_dir / "verification_context.json", {
            "schema_version": SCHEMA_VERSION, "run_id": run_dir.name, "now_utc": iso(utcnow()),
            "step02_results_sha256": state["step02_results_sha256"],
            "freshness_policy": {"classes": ctx["freshness"], "max_age_hours": ctx["freshness_caps"]},
            "verification_limits": {k: ctx["verification"][k] for k in claim_validator.LOWERABLE_LIMITS},
            "evidence_request_kinds": {k: ("available" if not p or provider_authorized(p, ctx)[0] else
                                           provider_authorized(p, ctx)[1])
                                       for k, p in claim_validator.REQUEST_PROVIDER.items()},
            "categories": [c["id"] for c in ctx["creator"]["content_categories"]],
            "step02_event_clusters": groups,
            "possible_shared_origins": shared_origin_pairs(list(store.values())),
            "source_signals": list(signals.values()),
            "candidates": [candidate_view(candidates[cid], records[cid], docs_by_candidate[cid]) for cid in candidates],
        })
        write_json(step_dir / "execution_state.json", state)
        status = "blocked" if blocked else "prepared"
        update_step_status(run_dir, STEP, status, stage="prepare")
        summary = {
            "run_id": run_dir.name, "step_dir": str(step_dir), "status": status,
            "candidates": len(candidates),
            "url_resolution": {s: sum(r["resolution_status"] == s for r in records.values())
                               for s in ("original_available", "resolved", "resolved_unconfirmed_domain", "unresolved")},
            "documents": len(store),
            "documents_ok": sum(d["fetch_status"] in ("success", "partial") for d in store.values()),
            "requests": state["phases"]["prepare"]["http"]["requests_total"], "errors": len(errors),
            "next": "write verification_plan.json (see steps/03-news-verification.md), then run collect",
        }
        log.info("prepare finished", extra=summary)
        return summary


# --------------------------------------------------------------------------- collect
def load_prepared(step_dir: Path) -> tuple[dict, dict, dict]:
    try:
        return (read_json(step_dir / "execution_state.json"), read_json(step_dir / "evidence_store.json"),
                read_json(step_dir / "resolved_urls.json"))
    except FileNotFoundError as e:
        raise BlockedError(f"run `prepare` first ({e.filename} missing)")


def candidates_with_resolution(results: dict, resolved: dict) -> dict[str, dict]:
    rec = {r["candidate_id"]: r for r in resolved["candidates"]}
    out = {}
    for c in results["candidates"]:
        r = rec.get(c["candidate_id"]) or {}
        out[c["candidate_id"]] = {**c, "resolved_url": r.get("resolved_url"),
                                  "resolution_status": r.get("resolution_status")}
    return out


async def collect(run_dir: Path, plan: dict, ctx: dict, *, rerun: bool = False, transport=None, resolver=None,
                  sleep=asyncio.sleep) -> dict:
    step_dir = step_data_dir(run_dir, "03")
    results = load_step02(run_dir)
    state, store_doc, resolved = load_prepared(step_dir)
    if state["phases"]["prepare"].get("blocked"):
        raise BlockedError("prepare was blocked (no network); rerun prepare")
    candidates = candidates_with_resolution(results, resolved)
    unresolved = {r["candidate_id"] for r in resolved["candidates"] if r["resolution_status"] == "unresolved"}
    plan, warnings = claim_validator.validate_plan(plan, ctx=ctx, run_id=run_dir.name, candidates=candidates,
                                                   step02_sha=state["step02_results_sha256"], unresolved=unresolved)
    previous = [step_dir / n for n in ("verification_plan.json", "extracted_claims.json", "evidence")]
    if (step_dir / "verification_plan.json").exists():
        if not rerun:
            raise FileExistsError("evidence was already collected; pass --rerun to supersede it")
        archive(previous + [step_dir / "resolved_urls.json"], step_dir / "history" / f"collect-{utcnow():%Y%m%d%H%M%S}")
        write_json(step_dir / "resolved_urls.json", resolved)
    with step_log(step_dir):
        update_step_status(run_dir, STEP, "running", stage="collect")
        started = utcnow()
        state["effective_limits"] = plan["effective_limits"]
        write_json(step_dir / "verification_plan.json", plan)
        log.info("collect started", extra={"events": len(plan["events"]), "hints": len(plan.get("url_hints") or [])})
        records = {r["candidate_id"]: r for r in resolved["candidates"]}
        async with make_client(ctx, state, transport=transport, resolver=resolver, sleep=sleep) as client:
            robots = RobotsPolicy(client, provider=RESOLUTION)
            urls = UrlResolver(client, ctx, robots=robots)
            collector = EvidenceCollector(client, ctx, store=store_doc["documents"], robots=robots, sleep=sleep)

            async def hint(h):
                cid = h["candidate_id"]
                if cid not in unresolved or records[cid]["resolution_status"] != "unresolved":
                    return
                page = await urls.try_hint(candidates[cid], records[cid], h["url"])
                if page is not None:
                    collector.keep(article_document(page, records[cid]["resolved_url"],
                                                     {"kind": "url", "url": h["url"], "purpose": "claude_url_hint"},
                                                     collector.text_chars), [cid])

            await asyncio.gather(*(hint(h) for h in plan.get("url_hints") or []))

            async def event(ev):
                outcomes = await asyncio.gather(*(collector.fetch(r, []) for r in ev["evidence_requests"]))
                return [{"request": r, "evidence_ids": [d["evidence_id"] for d in docs],
                         "fetch_status": [d["fetch_status"] for d in docs]}
                        for r, docs in zip(ev["evidence_requests"], outcomes)]

            request_results = await asyncio.gather(*(event(ev) for ev in plan["events"]))
            blocked = network_unavailable(client)
            errors = urls.errors + collector.errors
            state["phases"]["collect"] = phase_record(started, client, errors, blocked=blocked)

        store = collector.store
        evidence_dir = step_dir / "evidence"
        claims_out = []
        for ev, req_results in zip(plan["events"], request_results):
            ids = {i for rr in req_results for i in rr["evidence_ids"]}
            ids |= {d["evidence_id"] for d in store.values() if set(d["candidate_ids"]) & set(ev["candidate_ids"])}
            docs = [store[i] for i in sorted(ids)]
            write_json(evidence_dir / f"{ev['event_id']}.json", {
                "schema_version": SCHEMA_VERSION, "run_id": run_dir.name, "event_id": ev["event_id"],
                "working_title": ev["working_title"], "candidate_ids": ev["candidate_ids"],
                "generated_at": iso(utcnow()), "claims": ev["claims"], "documents": docs,
                "request_results": req_results, "possible_shared_origins": shared_origin_pairs(docs)})
            claims_out += [{**c, "event_id": ev["event_id"], "from_candidate_id": c.get("from_candidate_id"),
                            "status": "pending", "explanation": None, "contradiction_note": None, "evidence": []}
                           for c in ev["claims"]]
        write_json(step_dir / "extracted_claims.json", {"schema_version": SCHEMA_VERSION, "run_id": run_dir.name,
                                                        "stage": "planned", "generated_at": iso(utcnow()),
                                                        "claims": claims_out})
        resolved["updated_at"] = iso(utcnow())
        resolved["candidates"] = list(records.values())
        write_json(step_dir / "resolved_urls.json", resolved)
        write_json(step_dir / "evidence_store.json", {**store_doc, "documents": store})
        state["plan_warnings"] = warnings
        write_json(step_dir / "execution_state.json", state)
        status = "blocked" if blocked else "collected"
        update_step_status(run_dir, STEP, status, stage="collect")
        summary = {"run_id": run_dir.name, "status": status, "events": len(plan["events"]),
                   "evidence_requests": sum(len(e["evidence_requests"]) for e in plan["events"]),
                   "documents": len(store), "requests": state["phases"]["collect"]["http"]["requests_total"],
                   "errors": len(errors), "plan_warnings": warnings,
                   "url_resolution": {s: sum(r["resolution_status"] == s for r in records.values())
                                      for s in ("original_available", "resolved", "resolved_unconfirmed_domain",
                                                "unresolved")},
                   "next": "read evidence/event-*.json, write the decisions file, then run finalize"}
        log.info("collect finished", extra=summary)
        return summary


# --------------------------------------------------------------------------- finalize
OUTPUT_FILES = ("verification_results.json", "verified_topics.json", "rejected_topics.json", "event_clusters.json",
                "source_assessments.json", "verification_report.json", "validation_report.json")


def finalize(run_dir: Path, decisions: dict, ctx: dict, *, rerun: bool = False) -> dict:
    step_dir = step_data_dir(run_dir, "03")
    results = load_step02(run_dir)
    state, store_doc, resolved = load_prepared(step_dir)
    try:
        plan = read_json(step_dir / "verification_plan.json")
    except FileNotFoundError:
        raise BlockedError("run `collect` first (verification_plan.json missing)")
    candidates = candidates_with_resolution(results, resolved)
    evidence = {e["event_id"]: read_json(step_dir / "evidence" / f"{e['event_id']}.json") for e in plan["events"]}
    now = utcnow()
    verified_at = iso(now)
    records, assessments, decision_checks = claim_validator.check_decisions(
        decisions, plan=plan, evidence_files=evidence, candidates=candidates, ctx=ctx, now=now,
        verified_at=verified_at)
    if any(decision_checks.values()):
        raise DecisionError(decision_checks)

    if (step_dir / "verification_results.json").exists():
        if not rerun:
            raise FileExistsError("Step 03 was already finalized; pass --rerun to supersede it")
        archive([step_dir / n for n in OUTPUT_FILES] + [step_dir / "extracted_claims.json"],
                step_dir / "history" / f"finalize-{utcnow():%Y%m%d%H%M%S}")

    with step_log(step_dir):
        update_step_status(run_dir, STEP, "running", stage="finalize")
        started = now
        disp = claim_validator.dispositions(records, candidates)
        documents = list(store_doc["documents"].values())
        claims = [c for r in records for k in ("verified_claims", "partially_supported_claims", "unverified_claims",
                                               "contradicted_claims") for c in r[k]]
        claims.sort(key=lambda c: (c["event_id"], int(c["claim_id"].rsplit("-c", 1)[1])))
        head = {"schema_version": SCHEMA_VERSION, "run_id": run_dir.name, "generated_at": verified_at}
        signals = build_signals(documents, list(candidates.values()), ctx)
        rec_by_cid = {r["candidate_id"]: r for r in resolved["candidates"]}
        plan_by_id = {e["event_id"]: e for e in plan["events"]}
        outputs = {
            "verification_results.json": ({**head, "step": STEP, "step02_results_sha256": state["step02_results_sha256"],
                                           "events": records, "candidates": disp}, None),
            "verified_topics.json": ({**head, "topics": [r for r in records if r["eligible_for_topic_selection"]]},
                                     "verified_topics"),
            "rejected_topics.json": ({**head, "topics": [r for r in records if not r["eligible_for_topic_selection"]]},
                                     "rejected_topics"),
            "event_clusters.json": ({**head, "clusters": [{
                "event_id": r["event_id"], "normalized_title": r["normalized_title"],
                "lead_candidate_id": r["lead_candidate_id"],
                "members": [{"candidate_id": cid, "role": "lead" if cid == r["lead_candidate_id"] else "duplicate",
                             "title": candidates[cid]["title"], "source_name": candidates[cid].get("source_name"),
                             "discovery_provider": candidates[cid]["discovery_provider"],
                             "discovery_url": candidates[cid]["discovery_url"],
                             "resolved_url": rec_by_cid.get(cid, {}).get("resolved_url"),
                             "also_discovered_via": candidates[cid].get("also_discovered_via", [])}
                            for cid in r["candidate_ids"]],
                "clustering_reason": plan_by_id[r["event_id"]].get("clustering_reason"),
                "evidence_origins": r["evidence_origins"],
                "possible_shared_origins": evidence[r["event_id"]]["possible_shared_origins"]} for r in records]},
                "event_clusters"),
            "source_assessments.json": ({**head, "assessments": [
                {"source_key": k, "source_name": a.get("source_name"), "tier": a["tier"], "rationale": a["rationale"],
                 "assessed_by": decisions.get("reviewer") or "claude", "signals": signals.get(k, {})}
                for k, a in sorted(assessments.items())]}, "source_assessments"),
            "extracted_claims.json": ({**head, "stage": "decided", "claims": claims}, "extracted_claims"),
        }
        current = step02_hashes(run_dir)
        unchanged = [f"{name} changed since prepare" for name, h in state["step02_files"].items()
                     if current.get(name) != h]
        by_provider = {}
        for p in state["phases"].values():
            for k, n in ((p.get("http") or {}).get("requests_by_provider") or {}).items():
                by_provider[k] = by_provider.get(k, 0) + n
        checks = result_validator.validate_outputs(
            outputs=outputs, records=records, dispositions=disp, candidates=candidates,
            decision_checks=decision_checks, step02_unchanged=unchanged, requests_by_provider=by_provider, ctx=ctx)

        warnings = list(state.get("plan_warnings") or [])
        fingerprints = {"step02": state.get("step02_config_fingerprint"), "current": ctx["config_fingerprint"],
                        "changed_since_step02": state.get("step02_config_fingerprint") != ctx["config_fingerprint"]}
        if fingerprints["changed_since_step02"]:
            warnings.append("configuration changed since Step 02 ran (config_fingerprint differs)")
        unresolved = [r for r in resolved["candidates"] if r["resolution_status"] == "unresolved"]
        if unresolved:
            warnings.append(f"{len(unresolved)} publisher URLs remain unresolved")
        errors = [e for p in state["phases"].values() for e in p.get("errors", [])]
        if errors:
            warnings.append(f"{len(errors)} request failures across providers; see provider_failures")
        rate = [r for p in state["phases"].values() for r in (p.get("http") or {}).get("rate_limits", [])]
        if rate:
            warnings.append(f"rate limited {len(rate)} times")
        unavailable = sum(d["fetch_status"] not in ("success", "partial") for d in documents)
        if unavailable:
            warnings.append(f"{unavailable} evidence documents could not be retrieved (restricted, robots, failed)")
        eligible = sum(r["eligible_for_topic_selection"] for r in records)
        blocked = any(p.get("blocked") for p in state["phases"].values())
        outcome = result_validator.decide_outcome(checks=checks, eligible=eligible, warnings=warnings, blocked=blocked)

        finished = utcnow()
        state["phases"]["finalize"] = {"started_at": iso(started), "finished_at": iso(finished),
                                       "duration_seconds": round((finished - started).total_seconds(), 1),
                                       "http": {}, "errors": []}
        total = round((finished - parse_date(state["phases"]["prepare"]["started_at"])).total_seconds(), 1)
        report = result_validator.build_report(
            run_id=run_dir.name, outcome=outcome, state=state, records=records, dispositions=disp,
            resolved=resolved["candidates"], documents=documents, assessments=assessments, claims=claims,
            finished_at=iso(finished), duration=total, warnings=warnings,
            errors=[{k: e.get(k) for k in ("provider", "kind", "message", "url", "status")} for e in errors],
            fingerprints=fingerprints, ctx=ctx)
        report_errors = validate_document(report, "verification_report", "verification.schema.json")
        checks.append(result_validator.check("schema:verification_report.json", report_errors))
        if report_errors:
            report["outcome"] = outcome = "failed"
        validation = {"schema_version": SCHEMA_VERSION, "run_id": run_dir.name, "stage": "finalized",
                      "validated_at": iso(utcnow()), "outcome": outcome,
                      "passed": all(c["passed"] for c in checks), "checks": checks}
        for name, (doc, _) in outputs.items():
            write_json(step_dir / name, doc)
        write_json(step_dir / "verification_report.json", report)
        write_json(step_dir / "validation_report.json", validation)
        write_json(step_dir / "execution_state.json", state)
        update_step_status(run_dir, STEP, outcome, stage="finalize", eligible_topics=eligible, events=len(records))
        log.info("step 03 finished", extra={"outcome": outcome, "events": len(records), "eligible": eligible})
        return report


# --------------------------------------------------------------------------- CLI
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["prepare", "collect", "finalize"])
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--plan", type=Path, help="Claude's verification plan JSON (collect)")
    ap.add_argument("--decisions", type=Path, help="Claude's verification decisions JSON (finalize)")
    ap.add_argument("--rerun", action="store_true", help="supersede earlier output of this command")
    ap.add_argument("--config-dir", type=Path, default=DEFAULT_CONFIG_DIR)
    ap.add_argument("--runs-dir", type=Path, default=DEFAULT_RUNS_DIR)
    ap.add_argument("--reuse-decisions", type=Path, help="explicit reviewed evidence-reuse decisions (prepare only)")
    ap.add_argument("--persistence", choices=("local", "google_sheets"))
    ap.add_argument("--local-dir", type=Path)
    args = ap.parse_args(argv)

    def emit(obj, code):
        print(json.dumps(obj, indent=2, ensure_ascii=False))
        return code

    try:
        ctx = build_research_context(args.config_dir)
        run_dir = resolve_run(args.run_id, args.runs_dir)
    except (ConfigError, ValueError, FileNotFoundError) as e:
        return emit({"run_id": args.run_id, "outcome": "blocked", "error": str(e)}, 2)
    try:
        if args.command == "prepare":
            reused = None
            if args.reuse_decisions:
                from scripts.persistence import backlog, evidence_reuse
                from scripts.persistence.store import open_store
                from scripts.research.config_loader import build_selection_context
                selection_ctx = build_selection_context(args.config_dir)
                store = open_store(selection_ctx["persistence"], args.persistence, local_dir=args.local_dir)
                snapshot = backlog.load_snapshot(store, selection_ctx["persistence"]["creator_id"])
                root = Path(selection_ctx["persistence"]["evidence_storage"]["root"])
                root = args.runs_dir if root == Path("runs") else root
                reused = evidence_reuse.approved_documents(json.loads(args.reuse_decisions.read_text()),
                                                           load_step02(run_dir)["candidates"], snapshot,
                                                           backlog.EvidenceStore(root), selection_ctx["persistence"], utcnow())
            out = asyncio.run(prepare(run_dir, ctx, rerun=args.rerun, reused_documents=reused))
            return emit(out, EXIT_CODES[out["status"]])
        if args.command == "collect":
            if not args.plan:
                raise SystemExit("collect needs --plan")
            out = asyncio.run(collect(run_dir, json.loads(args.plan.read_text()), ctx, rerun=args.rerun))
            return emit(out, EXIT_CODES[out["status"]])
        if not args.decisions:
            raise SystemExit("finalize needs --decisions")
        report = finalize(run_dir, json.loads(args.decisions.read_text()), ctx, rerun=args.rerun)
        return emit({k: report[k] for k in ("run_id", "outcome", "counts", "claims", "events_by_status",
                                            "duration_seconds", "external_verification_api_charges", "warnings")}
                    | {"step_dir": str(step_data_dir(run_dir, "03"))}, EXIT_CODES[report["outcome"]])
    except BlockedError as e:
        update_step_status(run_dir, STEP, "blocked", error=str(e))
        return emit({"run_id": args.run_id, "outcome": "blocked", "error": str(e)}, 2)
    except PlanError as e:
        return emit({"run_id": args.run_id, "outcome": "failed", "plan_errors": e.errors}, 1)
    except DecisionError as e:
        return emit({"run_id": args.run_id, "outcome": "failed", "decision_errors": e.checks}, 1)
    except FileExistsError as e:
        return emit({"run_id": args.run_id, "outcome": "failed", "error": str(e)}, 1)
    except (ValueError, OSError, RuntimeError) as e:
        return emit({"run_id": args.run_id, "outcome": "blocked", "error": str(e)}, 2)


if __name__ == "__main__":
    sys.exit(main())
