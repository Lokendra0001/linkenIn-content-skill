"""Validate Claude's Step 06 format decisions before anything is written.

Claude evaluates formats, judges visual necessity and content density, chooses the format, subtype,
production approach and fallback. This module checks only what a script can check: identities,
coverage of every enabled format, score ranges and totals, format/publishing/subtype mapping,
capability feasibility and the free-first policy, format-specific fields, asset counts, claim
references, chart and timeline data, synthetic imagery, design prescriptions and history. Any
failed check refuses the whole set of decisions.
"""

from __future__ import annotations

import re

from scripts.research.schema import validate_document

SCHEMA = "format.schema.json"
CHECKS = ("decisions_schema", "posts_covered", "selected_fields", "formats_evaluated", "scores", "format_mapping",
          "selection_rank", "feasibility", "asset_counts", "claim_references", "chart_data", "timeline",
          "resource_url", "synthetic_imagery", "design_prescription", "fallback", "history", "format_bias")
# Visual-necessity answers that show real structure. An infographic or carousel needs at least one of them.
STRUCTURE_SIGNALS = ("relationships", "diagram_clarity", "numeric_comparison", "timeline", "multiple_stages")
STRUCTURED_FORMATS = ("infographic", "document_carousel")
SELECTED_FIELDS = ("strategy_understanding", "content_density", "visual_necessity", "evaluations", "selected_format",
                   "selected_publishing_format", "creative_asset_subtype", "selection_reason", "subtype_reason",
                   "communication_benefits", "generation_approach", "production_complexity", "format_requirements",
                   "required_assets", "required_source_assets", "suggested_asset_count", "suggested_duration_range",
                   "suggested_document_page_count", "approved_claim_references", "factual_constraints",
                   "accessibility_requirements", "synthetic_imagery", "fallback", "history_assessment")
ASSET_TYPES = {"text": set(), "article": set(), "image": {"image", "graphic"}, "multi_image": {"image", "graphic"},
               "document": {"document"}, "video": {"video"}}
# Generated imagery must never stand in for a real logo, screenshot or photograph.
FAKE_AUTHENTIC = re.compile(r"\b(logo|screenshot|official (photo|image|product)|product photo|press photo)\b", re.I)
# Step 06 sets the medium, not the design: no colours, pixel sizes or typography.
DESIGN = re.compile(r"(#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b|\brgba?\(|\b\d+\s?px\b|\bfont[- ](family|size|weight)\b|"
                    r"\bhex (colou?r|code)\b)", re.I)


class DecisionError(ValueError):
    def __init__(self, checks: dict[str, list[str]]):
        self.checks = {k: v for k, v in checks.items() if v}
        super().__init__("; ".join(f"{k}: {v[0]}" for k, v in self.checks.items()))


def _texts(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, list):
        for v in obj:
            yield from _texts(v)
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _texts(v)


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def score_totals(evaluations: list[dict], criteria: list[dict]) -> dict[str, int | None]:
    """Sum of criterion scores per eligible format; None for formats ruled out."""
    ids = [c["id"] for c in criteria]
    return {e["format_id"]: (sum(e["scores"][i]["score"] for i in ids if i in e["scores"]) if e["eligible"] else None)
            for e in evaluations}


def subtype_feasibility(cap: dict, format_id: str, subtype: str | None) -> str:
    return ((cap["formats"].get(format_id) or {}).get("subtypes", {}).get(subtype) or {}).get("status", "unavailable")


def route_of(cap: dict, format_id: str, subtype: str, route: list[str]) -> str | None:
    """Status of `route` if it is one of the subtype's configured routes, else None."""
    routes = ((cap["formats"].get(format_id) or {}).get("subtypes", {}).get(subtype) or {}).get("routes", [])
    return next((r["status"] for r in routes if sorted(r["route"]) == sorted(route)), None)


def referenced_claim_ids(d: dict) -> set[str]:
    req = d["format_requirements"]
    ids = set(d["approved_claim_references"])
    for a in d["required_assets"]:
        ids |= set(a["claim_ids"])
    for t in req.get("timeline_events") or []:
        ids |= set(t["claim_ids"])
    for s in req.get("sections") or []:
        ids |= set(s.get("claim_ids") or [])
    ids |= {c["claim_id"] for c in req.get("chart_data") or []}
    return ids


def check_decisions(decisions: dict, *, run_id: str, posts: dict[str, dict], fcfg: dict, cap: dict,
                    history_status: str, recent_formats: list[dict] | None = None
                    ) -> tuple[dict[str, dict], dict[str, list[str]]]:
    """posts: {post_id: {"strategy": content_strategy}}. recent_formats: earlier runs' selections, oldest first.
    Returns ({post_id: result}, checks)."""
    recent = sorted(recent_formats or [], key=lambda r: r.get("created_at") or "")
    checks = {k: [] for k in CHECKS}
    checks["decisions_schema"] = validate_document(decisions, "format_decisions", SCHEMA)
    if checks["decisions_schema"]:
        return {}, checks
    if decisions["run_id"] != run_id:
        checks["decisions_schema"].append("run_id does not match the prepared run")
    by_post = {}
    for d in decisions["decisions"]:
        if d["post_id"] in by_post:
            checks["posts_covered"].append(f"{d['post_id']}: more than one format decision")
        by_post[d["post_id"]] = d
    for pid, post in posts.items():
        d = by_post.get(pid)
        if not d:
            checks["posts_covered"].append(f"{pid}: no format decision (every prepared post needs one)")
        elif d["strategy_id"] != post["strategy"]["strategy_id"]:
            checks["posts_covered"].append(f"{pid}: strategy_id {d['strategy_id']} does not match "
                                           f"{post['strategy']['strategy_id']}")
    for pid in sorted(set(by_post) - set(posts)):
        checks["posts_covered"].append(f"{pid}: not a prepared post (only the post reserved for generation)")

    formats = {f["id"]: f for f in fcfg["formats"]}
    enabled = [f["id"] for f in fcfg["formats"] if f["enabled"]]
    subtypes = fcfg["asset_subtypes"]
    media = fcfg["publishing_media_types"]
    criteria = fcfg["scoring"]["criteria"]
    minimum = fcfg["scoring"]["minimum_selection_score"]
    results = {}
    for pid, post in posts.items():
        d = by_post.get(pid)
        if not d or d["strategy_id"] != post["strategy"]["strategy_id"]:
            continue
        if d["format_selection_status"] == "blocked":
            results[pid] = {"decision": d, "totals": {}, "route_status": None}
            continue
        missing = [f for f in SELECTED_FIELDS if f not in d]
        if missing:
            checks["selected_fields"].append(f"{pid}: a selected format needs {', '.join(missing)}")
            continue
        if d.get("blocked_reason"):
            checks["selected_fields"].append(f"{pid}: a selected format must not have blocked_reason")

        # every enabled format evaluated once; nothing unknown
        evals = d["evaluations"]
        seen = [e["format_id"] for e in evals]
        for f in sorted(set(seen)):
            if seen.count(f) > 1:
                checks["formats_evaluated"].append(f"{pid}: {f} evaluated more than once")
            if f not in formats:
                checks["formats_evaluated"].append(f"{pid}: {f} is not a supported format")
            elif not formats[f]["enabled"]:
                checks["formats_evaluated"].append(f"{pid}: {f} is disabled in format-selection.yaml")
        for f in enabled:
            if f not in seen:
                checks["formats_evaluated"].append(f"{pid}: enabled format {f} was not evaluated")

        # scores: every criterion, within range; ruled-out formats need a reason
        crit = {c["id"]: c["max_score"] for c in criteria}
        for e in evals:
            if e["eligible"]:
                if set(e["scores"]) != set(crit):
                    checks["scores"].append(f"{pid}: {e['format_id']} must score exactly {sorted(crit)}")
                for k, v in e["scores"].items():
                    if k in crit and not 0 <= v["score"] <= crit[k]:
                        checks["scores"].append(f"{pid}: {e['format_id']} {k} score {v['score']} is outside "
                                                f"0..{crit[k]}")
                f = formats.get(e["format_id"])
                if f and (e["proposed_subtype"] not in f["asset_subtypes"]
                          or e["proposed_publishing_format"] not in f["media_types"]):
                    checks["format_mapping"].append(f"{pid}: {e['format_id']} proposes "
                                                    f"{e['proposed_publishing_format']}/{e['proposed_subtype']}, "
                                                    "which the format does not allow")
            elif e["scores"]:
                checks["scores"].append(f"{pid}: {e['format_id']} is ruled out (eligible false); leave scores empty")
            if e["format_id"] != d["selected_format"] and not e["rejection_reason"]:
                checks["scores"].append(f"{pid}: {e['format_id']} was not selected; give a rejection_reason")
        if checks["scores"] or checks["formats_evaluated"]:
            continue
        totals = score_totals(evals, criteria)

        # selected format, publishing format and subtype
        sel, pub, sub = d["selected_format"], d["selected_publishing_format"], d["creative_asset_subtype"]
        f = formats.get(sel)
        chosen = next((e for e in evals if e["format_id"] == sel), None)
        if not f or not f["enabled"]:
            checks["format_mapping"].append(f"{pid}: selected format {sel!r} is not an enabled format")
            continue
        if pub not in f["media_types"]:
            checks["format_mapping"].append(f"{pid}: {sel} cannot publish as {pub!r} (allowed {f['media_types']})")
        if sub not in f["asset_subtypes"]:
            checks["format_mapping"].append(f"{pid}: {sel} does not allow asset subtype {sub!r}")
        if not chosen or not chosen["eligible"]:
            checks["format_mapping"].append(f"{pid}: the selected format must be evaluated as eligible")
            continue
        if (chosen["proposed_subtype"], chosen["proposed_publishing_format"]) != (sub, pub):
            checks["format_mapping"].append(f"{pid}: the selected format's evaluation proposed "
                                            f"{chosen['proposed_publishing_format']}/{chosen['proposed_subtype']}")
        if checks["format_mapping"]:
            continue
        flags = subtypes[sub]

        # feasibility under the free-first policy
        approach = d["generation_approach"]["route"]
        status = route_of(cap, sel, sub, approach)
        if status is None:
            checks["feasibility"].append(f"{pid}: generation route {approach} is not a configured route for {sub}")
        elif status == "unavailable":
            checks["feasibility"].append(f"{pid}: route {approach} for {sub} is not usable (capability missing, "
                                         "disabled, unknown or paid and not allowed)")

        # rank: highest total among eligible formats whose proposal can be produced
        feasible = {e["format_id"]: totals[e["format_id"]] for e in evals
                    if e["eligible"] and subtype_feasibility(cap, e["format_id"], e["proposed_subtype"]) != "unavailable"}
        if totals[sel] < minimum:
            checks["selection_rank"].append(f"{pid}: {sel} totals {totals[sel]}, below minimum_selection_score "
                                            f"{minimum}")
        best = max(feasible.values(), default=None)
        mix = fcfg.get("format_mix") or {}
        mixed = set(mix.get("exactly") or {}) | set(mix.get("at_most") or {})
        applies = len(decisions["decisions"]) >= int(mix.get("applies_from_posts") or 10 ** 6)
        # the mix may move a post off its top format: onto a required format (video), or away from formats whose
        # run quota the mix limits; never below the minimum, and always with mix_reason
        mix_move = applies and d.get("mix_reason") and (
            sel in (mix.get("exactly") or {}) or all(k in mixed for k, v in feasible.items() if v > totals[sel]))
        if best is not None and totals[sel] < best and not mix_move:
            top = [k for k, v in feasible.items() if v == best]
            checks["selection_rank"].append(f"{pid}: {sel} totals {totals[sel]} but {top} total {best}; select the "
                                            "highest-scoring feasible format or revise the scores")

        # asset counts and conditional fields
        count = media[pub]["asset_count"]
        n = d["suggested_asset_count"]
        if n != len(d["required_assets"]):
            checks["asset_counts"].append(f"{pid}: suggested_asset_count {n} but {len(d['required_assets'])} "
                                          "required_assets")
        if not count["min"] <= n <= count["max"]:
            checks["asset_counts"].append(f"{pid}: {pub} takes {count['min']}..{count['max']} assets, not {n}")
        bad = [a["asset_id"] for a in d["required_assets"] if a["asset_type"] not in ASSET_TYPES.get(pub, set())]
        if bad:
            checks["asset_counts"].append(f"{pid}: assets {bad} do not match publishing format {pub}")
        dur, pages = d["suggested_duration_range"], d["suggested_document_page_count"]
        if (dur is None) != (pub != "video"):
            checks["asset_counts"].append(f"{pid}: suggested_duration_range is for video only (and required there)")
        elif dur and dur["min_seconds"] > dur["max_seconds"]:
            checks["asset_counts"].append(f"{pid}: suggested_duration_range min exceeds max")
        if (pages is None) != (pub != "document"):
            checks["asset_counts"].append(f"{pid}: suggested_document_page_count is for documents only (and "
                                          "required there)")
        elif pages and pages["min"] > pages["max"]:
            checks["asset_counts"].append(f"{pid}: suggested_document_page_count min exceeds max")
        if sel == "multi_image" and len(d["format_requirements"]["images"]) != n:
            checks["asset_counts"].append(f"{pid}: format_requirements.images must describe each of the {n} images")

        # claims
        strategy = post["strategy"]
        approved = {c["claim_id"]: c for c in strategy["approved_claims"]}
        excluded = {e["claim_id"] for e in strategy["excluded_claims"] if e.get("claim_id")}
        if not d["approved_claim_references"]:
            checks["claim_references"].append(f"{pid}: approved_claim_references is empty")
        for cid in sorted(referenced_claim_ids(d)):
            if cid in excluded:
                checks["claim_references"].append(f"{pid}: excluded claim {cid} referenced")
            elif cid not in approved:
                checks["claim_references"].append(f"{pid}: {cid} is not an approved claim of the strategy")
        req = d["format_requirements"]
        if flags["requires_verified_data"] and not req.get("chart_data"):
            checks["chart_data"].append(f"{pid}: {sub} needs format_requirements.chart_data citing approved claims")
        for v in req.get("chart_data") or []:
            claim = approved.get(v["claim_id"])
            if claim and _norm(v["value"]) not in _norm(claim["text"]):
                checks["chart_data"].append(f"{pid}: chart value {v['value']!r} ({v['label']}) does not appear in "
                                            f"{v['claim_id']}")
        if flags["requires_dated_claims"] and not req.get("timeline_events"):
            checks["timeline"].append(f"{pid}: {sub} needs format_requirements.timeline_events")
        for t in req.get("timeline_events") or []:
            if not t["claim_ids"]:
                checks["timeline"].append(f"{pid}: timeline event {t['date_label']!r} cites no approved claim")
        if flags["requires_resource_url"]:
            urls = {e["url"] for e in strategy["supporting_evidence"]}
            if req.get("resource_url") not in urls:
                checks["resource_url"].append(f"{pid}: resource_url must be one of the strategy's evidence URLs")
        if flags["requires_authentic_source"] and not any(s["required"] for s in d["required_source_assets"]):
            checks["synthetic_imagery"].append(f"{pid}: {sub} needs a required authentic source asset")

        # synthetic imagery and fabricated authentic assets
        ai_assets = [a for a in d["required_assets"] if a["generation"] == "ai_generated"]
        synthetic = flags["synthetic"] or bool(ai_assets)
        if synthetic != d["synthetic_imagery"]["used"]:
            checks["synthetic_imagery"].append(f"{pid}: synthetic_imagery.used must be {synthetic}")
        for a in ai_assets:
            m = FAKE_AUTHENTIC.search(" ".join([a["purpose"], *a["information"]]))
            if m:
                checks["synthetic_imagery"].append(f"{pid}: {a['asset_id']} would generate a {m.group(0)!r}; use an "
                                                   "authentic source asset instead")

        # no design prescription at this step
        for t in _texts({k: d[k] for k in ("format_requirements", "required_assets", "generation_approach")}):
            m = DESIGN.search(t)
            if m:
                checks["design_prescription"].append(f"{pid}: {m.group(0)!r} prescribes design; Step 06 sets the "
                                                     "medium and content, Step 08 designs")
                break

        # fallback
        fb = d["fallback"]
        if fb is None:
            if pub != "text":
                checks["fallback"].append(f"{pid}: a format that needs assets requires a fallback")
        else:
            ff = formats.get(fb["format_id"])
            fe = next((e for e in evals if e["format_id"] == fb["format_id"]), None)
            fb_status = route_of(cap, fb["format_id"], fb["asset_subtype"], fb["route"]) if ff else None
            if (fb["format_id"], fb["asset_subtype"]) == (sel, sub):
                checks["fallback"].append(f"{pid}: the fallback repeats the primary format and subtype")
            elif not ff or not ff["enabled"] or fb["publishing_format"] not in ff["media_types"] \
                    or fb["asset_subtype"] not in ff["asset_subtypes"]:
                checks["fallback"].append(f"{pid}: fallback {fb['format_id']}/{fb['publishing_format']}/"
                                          f"{fb['asset_subtype']} is not a valid format mapping")
            elif not fe or not fe["eligible"] or totals[fb["format_id"]] < minimum:
                checks["fallback"].append(f"{pid}: the fallback must be an eligible format scoring at least {minimum}")
            elif fb_status != "available":
                checks["fallback"].append(f"{pid}: fallback route {fb['route']} must be a configured route that is "
                                          f"available now (is {fb_status or 'not configured for the subtype'})")
        if status == "unverified" and fcfg["production_policy"]["unverified_primary_needs_available_fallback"] \
                and not fb:
            checks["feasibility"].append(f"{pid}: an unverified primary route needs an available fallback")

        if history_status != "complete" and not re.search(r"partial|unavailable|not available",
                                                          d["history_assessment"], re.I):
            checks["history"].append(f"{pid}: history is {history_status}; history_assessment must say so")
        # guards against defaulting to the same structured format
        bias = fcfg.get("format_bias") or {}
        vn = d["visual_necessity"]
        if sel in STRUCTURED_FORMATS and not any(vn[k]["applies"] for k in STRUCTURE_SIGNALS):
            checks["format_bias"].append(
                f"{pid}: {sel} needs real structure (one of {', '.join(STRUCTURE_SIGNALS)} must apply in "
                "visual_necessity); one central message is a single image or a text post")
        streak = int(bias.get("max_consecutive_same_format") or 0)
        last = [r.get("selected_format") for r in recent[-streak:]] if streak else []
        if streak and len(last) == streak and all(f == sel for f in last) and not d.get("repeat_format_reason"):
            checks["format_bias"].append(
                f"{pid}: the last {streak} posts were all {sel}; choose another format or explain in "
                "repeat_format_reason why no other format communicates this post as well")
        min_notes = int(bias.get("min_distinct_score_notes") or 0)
        for e in d["evaluations"]:
            notes = {(v.get("note") or "").strip().lower() for v in (e.get("scores") or {}).values()}
            if min_notes and e.get("eligible", True) and len(notes - {""}) < min_notes:
                checks["format_bias"].append(
                    f"{pid}: the {e['format_id']} scores reuse one stock note; give each criterion a reason specific "
                    "to this format and this post (what it would show, what it would miss)")
                break
        same_run = [q for q, r in results.items() if r["decision"].get("format_selection_status") == "selected"
                    and r["decision"].get("selected_format") == sel]
        cap_mix = {**(mix.get("at_most") or {}), **(mix.get("exactly") or {})} if applies else {}
        if sel in cap_mix and len(same_run) >= cap_mix[sel]:
            checks["format_bias"].append(f"{pid}: {', '.join(same_run)} in this run already use {sel}; format_mix "
                                         f"allows {cap_mix[sel]} {sel} post(s) per run")
        per_run = int(bias.get("max_same_format_per_run") or 0)
        if sel not in cap_mix and per_run and len(same_run) >= per_run and not d.get("repeat_format_reason"):
            checks["format_bias"].append(
                f"{pid}: {', '.join(same_run)} in this run already use {sel}; the news differs, so pick the format "
                "that fits this story (text, infographic, carousel, video or article link) or explain in "
                "repeat_format_reason why this one is still best")
        if any(r["totals"] == totals for r in results.values() if r.get("totals")):
            checks["format_bias"].append(f"{pid}: the format totals are identical to another post's in this run; "
                                         "score every format afresh for this post")
        if any(r.get("format_totals") == totals for r in recent if r.get("format_totals")):
            checks["format_bias"].append(f"{pid}: the format totals are identical to an earlier run's decision; "
                                         "score every format afresh for this strategy")
        results[pid] = {"decision": d, "totals": totals, "route_status": status}
    mix = fcfg.get("format_mix") or {}
    selected = [r["decision"].get("selected_format") for r in results.values()
                if r["decision"].get("format_selection_status") == "selected"]
    if len(decisions["decisions"]) >= int(mix.get("applies_from_posts") or 10 ** 6):
        for fid, n in (mix.get("exactly") or {}).items():
            if selected.count(fid) != n:
                checks["format_bias"].append(
                    f"run: format_mix needs exactly {n} {fid} post(s) per run, found {selected.count(fid)}; give "
                    f"{fid} to the story it suits best (with mix_reason if it is not that post's top total)")
    return results, checks

