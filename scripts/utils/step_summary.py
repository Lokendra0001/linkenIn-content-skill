"""Writes runs/<run-id>/step-NN/summary.md: the one human-readable file at a step's root.

It is rendered only from the step's own reports in data/ (never recomputed, never judged), so it
always says what the JSON says. update_step_status calls it after every phase; it can also be run
by hand:  .venv/bin/python scripts/utils/step_summary.py --run-id <id> [--step 06]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.utils.run_paths import (DEFAULT_RUNS_DIR, STEP_DATA_DIR, SUMMARY_FILE, resolve_run,  # noqa: E402
                                     step_data_dir, step_root)

TITLES = {"01": "Creator Profiling", "02": "Research", "03": "Verification", "04": "Topic Selection", "05": "Content Strategy",
          "06": "Format Selection", "07": "Content Writing", "08": "Asset Generation", "09": "Quality Assurance",
          "10": "Final Export"}
REPORTS = {"01": "creator_context.json", "02": "research_report.json", "03": "verification_report.json", "04": "selection_report.json",
           "05": "strategy_report.json", "06": "format_selection_report.json",
           "07": "writing_report.json", "08": "generation_report.json",
           "09": "qa_report.json", "10": "export_report.json"}


def _load(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _items(lines: list[str], values) -> None:
    lines.extend(f"- {v}" for v in values or [])


def _table(lines: list[str], header: list[str], rows: list[list]) -> None:
    lines.append("| " + " | ".join(header) + " |")
    lines.append("|" + "---|" * len(header))
    for r in rows:
        lines.append("| " + " | ".join(str(c).replace("|", "/").replace("\n", " ") for c in r) + " |")


def _counts(lines: list[str], counts: dict) -> None:
    _table(lines, ["Count", "Value"], [[k.replace("_", " "), v] for k, v in (counts or {}).items()
                                       if not isinstance(v, (dict, list))])


# --------------------------------------------------------------------------- per-step key results
def _step01(data: Path, r: dict, lines: list[str]) -> None:
    c = r.get("creator") or {}
    lines += ["## Key results", "", f"- Niche: {c.get('primary_niche')}",
              f"- Audience: {', '.join(map(str, c.get('target_audience') or []))}",
              f"- Verified expertise (may be claimed): {', '.join(map(str, c.get('verified_expertise') or []))}",
              f"- Interests (research only, never claimed): {', '.join(map(str, c.get('research_interests') or []))}",
              f"- Config fingerprint: `{r.get('config_fingerprint')}`", "", "**Categories**", ""]
    _table(lines, ["Category", "Weight"], [[k.get("name") or k.get("id"), k.get("weight")]
                                          for k in c.get("content_categories") or []])
    lines.append("")


def _step02(data: Path, r: dict, lines: list[str]) -> None:
    lines += ["## Key results", ""]
    _counts(lines, r.get("counts"))
    lines += ["", "**Providers**", ""]
    _table(lines, ["Provider", "Status", "Queries", "Candidates"],
           [[p.get("provider"), p.get("status"), p.get("queries_executed"), p.get("candidates")]
            for p in r.get("providers") or []])
    res = _load(data / "research_results.json") or {}
    cands = res.get("candidates") or []
    if cands:
        lines += ["", f"**Candidates** ({len(cands)})", ""]
        _items(lines, [c.get("title") or c.get("original_title") or c.get("candidate_id") for c in cands[:15]])
        if len(cands) > 15:
            lines.append(f"- … {len(cands) - 15} more in `data/research_results.json`")


def _step03(data: Path, r: dict, lines: list[str]) -> None:
    lines += ["## Key results", "", "**Events by status**", ""]
    _counts(lines, r.get("events_by_status"))
    lines += ["", "**Claims**", ""]
    _counts(lines, r.get("claims"))
    topics = (_load(data / "verified_topics.json") or {}).get("topics") or []
    if topics:
        lines += ["", f"**Verified topics** ({len(topics)})", ""]
        _table(lines, ["Event", "Title", "Status", "Confidence", "Eligible"],
               [[t.get("event_id"), t.get("normalized_title"), t.get("verification_status"),
                 t.get("verification_confidence"), t.get("eligible_for_topic_selection")] for t in topics])


def _step04(data: Path, r: dict, lines: list[str]) -> None:
    lines += ["## Key results", ""]
    _table(lines, ["Post", "Event", "Title", "Score", "Band"],
           [[s.get("post_id"), s.get("event_id"), s.get("title"), s.get("total_score"), s.get("priority_band")]
            for s in r.get("selected") or []])
    dist = r.get("score_distribution") or {}
    lines += ["", f"Minimum score {r.get('minimum_selection_score')}; scores ranged {dist.get('lowest')}–"
              f"{dist.get('highest')} (median {dist.get('median')}).", ""]
    if r.get("selection_reasoning"):
        lines += ["**Why**", "", r["selection_reasoning"], ""]
    _counts(lines, r.get("counts"))
    lines.append("")


def _step05(data: Path, r: dict, lines: list[str]) -> None:
    lines += ["## Key results", ""]
    for p in r.get("posts") or []:
        lines += [f"### {p.get('post_id')}: {p.get('title')}", "",
                  f"- Status: **{p.get('strategy_status')}**" + (f" ({p['blocked_reason']})"
                                                                  if p.get("blocked_reason") else "")]
        s = _load(data / "posts" / str(p.get("post_id")) / "content_strategy.json") or {}
        aud = (s.get("primary_audience") or {}).get("segments")
        for label, value in (("Objective", (s.get("primary_objective") or {}).get("objective")),
                             ("Audience", ", ".join(aud) if isinstance(aud, list) else aud),
                             ("Angle", p.get("selected_angle")), ("Primary message", p.get("primary_message")),
                             ("Takeaway", s.get("audience_takeaway")),
                             ("Approved claims", len(s.get("approved_claims") or [])),
                             ("Excluded claims", len(s.get("excluded_claims") or [])),
                             ("Use by", (s.get("freshness_constraints") or {}).get("use_by"))):
            if value not in (None, "", []):
                lines.append(f"- {label}: {value}")
        lines.append("")
    if r.get("not_processed"):
        lines += ["**Not processed**", ""]
        _items(lines, [f"{n.get('post_id')}: {n.get('normalized_title')} ({n.get('reason')})"
                       for n in r["not_processed"]])
        lines.append("")


def _step06(data: Path, r: dict, lines: list[str]) -> None:
    lines += ["## Key results", ""]
    for p in r.get("posts") or []:
        lines += [f"### {p.get('post_id')}: {p.get('format_selection_status')}", ""]
        d = _load(data / "posts" / str(p.get("post_id")) / "format_decision.json") or {}
        if p.get("blocked_reason"):
            lines += [f"Blocked: {p['blocked_reason']}", ""]
            continue
        lines += [f"- Format: **{p.get('selected_format')}** → LinkedIn `{p.get('selected_publishing_format')}`, "
                  f"subtype `{p.get('creative_asset_subtype')}`, score {p.get('total_score')}",
                  f"- Fallback: {p.get('fallback_format')}"]
        if d.get("selection_reason"):
            lines.append(f"- Why: {d['selection_reason']}")
        route = (d.get("generation_approach") or {}).get("route")
        if route is not None:
            lines.append(f"- Production route: {', '.join(route) or 'none needed'}")
        pages = d.get("suggested_document_page_count")
        if pages:
            lines.append(f"- Pages: {pages.get('min')}–{pages.get('max')}")
        lines.append("")
        totals = {b.get("format_id"): b.get("total") for b in d.get("format_score_breakdown") or []}
        reasons = {a.get("format_id"): a.get("reason") for a in d.get("rejected_alternatives") or []}
        if totals:
            lines += ["**Format comparison**", ""]
            _table(lines, ["Format", "Score", "Note"],
                   [[f, t, "selected" if f == p.get("selected_format") else reasons.get(f, "")]
                    for f, t in sorted(totals.items(), key=lambda kv: -(kv[1] or 0))])
            lines.append("")
    caps = r.get("capabilities") or {}
    if caps:
        lines += ["**Capabilities on this machine**", ""]
        _table(lines, ["Capability", "Status"], [[k, v if isinstance(v, str) else v.get("status")]
                                                 for k, v in caps.items()])
        lines.append("")


def _brief_lines(lines: list[str], b: dict) -> None:
    lines += [f"#### Brief {b.get('asset_id')}: {b.get('purpose')}", "",
              f"- Objective: {b.get('communication_objective')}",
              f"- Visual subject: {b.get('visual_subject')}",
              f"- Expected output: {(b.get('expected_output') or {}).get('type')} "
              f"({(b.get('expected_output') or {}).get('file_format')})",
              f"- Creative direction: {b.get('creative_direction')}"]
    for label, key in (("Information", "information_to_communicate"), ("Hierarchy", "visual_hierarchy"),
                       ("Relationships", "relationships"), ("Diagrams", "diagrams"), ("Labels", "important_labels"),
                       ("Brand assets", "brand_assets"), ("Authentic assets", "authentic_source_assets"),
                       ("Factual restrictions", "factual_restrictions"), ("Accessibility", "accessibility")):
        if b.get(key):
            lines.append(f"- {label}:")
            lines += [f"  - {v}" for v in b[key]]
    route = (b.get("generation_constraints") or {}).get("route")
    lines += [f"- Route: {', '.join(route or []) or 'none'}", ""]


def _step07(data: Path, r: dict, lines: list[str]) -> None:
    lines += ["## Key results", ""]
    for p in r.get("posts") or []:
        c = _load(data / "posts" / str(p.get("post_id")) / "content.json") or {}
        lines += [f"### {p.get('post_id')}: {c.get('content_title') or p.get('content_status')}", ""]
        if c.get("content_status") != "ready":
            lines += [f"Blocked: {c.get('blocked_reason')}", ""]
            continue
        cta = c.get("cta") or {}
        lines += [f"- Format: `{c.get('publishing_format')}` / `{c.get('creative_asset_subtype')}`",
                  f"- Hook ({(c.get('hook') or {}).get('approach')}): {(c.get('hook') or {}).get('text')}",
                  f"- CTA: {cta.get('text') if cta.get('used') else 'none'}",
                  f"- Hashtags: {' '.join(c.get('hashtags') or []) or 'none'}",
                  f"- Caption: {len(c.get('caption') or '')} characters; {len(c.get('claim_content_mapping') or [])}"
                  f" mapped factual statements", "", "**Caption** (exactly as it would be posted, also in "
                  f"`data/posts/{p.get('post_id')}/caption.md`)", ""]
        lines += ["> " + line if line else ">" for line in (c.get("caption") or "").split("\n")]
        lines.append("")
        car = c.get("carousel")
        if car:
            lines += [f"**Carousel: {car.get('document_title')}** ({len(car.get('pages') or [])} pages)", ""]
            for pg in car.get("pages") or []:
                lines += [f"{pg.get('page_number')}. **{pg.get('heading')}** ({pg.get('page_role')}): "
                          f"{pg.get('supporting_text')}"]
                lines += [f"   - data: {x}" for x in pg.get("required_data") or []]
                lines.append(f"   - visual: {pg.get('visual_concept')}"
                             + (f"; {pg['illustration_or_diagram']}" if pg.get("illustration_or_diagram") else ""))
            lines.append("")
        for a in c.get("visual_assets") or []:
            lines += [f"**Image {a.get('asset_id')}: {a.get('title')}**", ""]
            lines += [f"- {e.get('role')}: {e.get('text')}" for e in a.get("text_elements") or []]
            lines += [f"- alt text: {a.get('alt_text')}", ""]
        v = c.get("video")
        if v:
            lines += [f"**Video: {v.get('video_title')}**", ""]
            _table(lines, ["Scene", "Seconds", "Narration", "On screen", "Motion"],
                   [[s.get("scene_id"), s.get("duration_seconds"), s.get("narration"), s.get("on_screen_text"),
                     s.get("motion_description")] for s in v.get("scenes") or []])
            lines.append("")
        res = c.get("resource")
        if res:
            lines += [f"**Resource:** [{res.get('title')}]({res.get('url')})", "", res.get("why_it_matters", ""), ""]
        if c.get("creative_briefs"):
            lines += ["**Creative briefs for Step 08**", ""]
            for b in c["creative_briefs"]:
                _brief_lines(lines, b)
        if c.get("required_brand_assets"):
            lines += ["**Required brand assets**", ""]
            lines += [f"- {a.get('brand')} {a.get('asset_type')}: {a.get('purpose')}" for a in c["required_brand_assets"]]
            lines.append("")
        lines += ["**Sources**", ""]
        attributed = list(dict.fromkeys(f"- {a.get('source_name')}: {a.get('attribution')} ({a.get('url')})"
                                        for a in c.get("source_attributions") or []))
        cited = {a.get("url") for a in c.get("source_attributions") or []}
        lines += attributed + [f"- {u}" for u in c.get("source_urls") or [] if u not in cited]
        lines += ["", "**Self-review**", ""]
        review = c.get("content_quality_review") or {}
        lines += [f"- revised: {x.get('issue')} → {x.get('change')}" for x in review.get("revisions_made") or []]
        lines += [f"- residual: {x}" for x in review.get("residual_issues") or []]
        lines += [f"- outstanding platform check: {x}" for x in c.get("outstanding_validation_requirements") or []]
        lines.append("")
    if r.get("not_processed"):
        lines += ["**Not processed**", ""]
        _items(lines, [f"{n.get('post_id')}: {n.get('reason')}" for n in r["not_processed"]])
        lines.append("")


def _step08(data: Path, r: dict, lines: list[str]) -> None:
    lines += ["## Key results", ""]
    for p in r.get("posts") or []:
        pid = str(p.get("post_id"))
        post = data / "posts" / pid
        gen = _load(post / "generation_report.json") or {}
        rev = _load(post / "visual_review.json") or {}
        lines += [f"### {pid}: {p.get('production_status')} (`{p.get('publishing_format')}`)", ""]
        if p.get("blocked_reason"):
            lines += [f"Blocked: {p['blocked_reason']}", ""]
        lines += ["**Final media** (open these)", ""]
        _items(lines, [f"`data/posts/{pid}/{f.split(pid + '/', 1)[-1]}`" for f in p.get("final_files") or []])
        lines.append("")
        for a in gen.get("assets") or []:
            lines += [f"- {a.get('asset_id')}: **{a.get('approach')}** ({a.get('status')}). {a.get('approach_reason')}"]
            if a.get("fallback_used"):
                lines.append(f"  - fallback used: {a['fallback_used']}")
            if a.get("previews"):
                lines.append("  - previews: " + ", ".join(f"`data/posts/{pid}/{x}`" for x in a["previews"]))
        c, u = p.get("counts") or {}, p.get("ai_usage") or {}
        lines += ["", f"- AI images generated / reused / failed: {u.get('images_generated', 0)} / "
                      f"{u.get('images_reused', 0)} / {u.get('images_failed', 0)} "
                      f"(estimated {u.get('estimated_neurons', 0)} Neurons)",
                  f"- Retrieved official assets: {c.get('retrieved', 0)}; code renders: {c.get('code_generated', 0)}; "
                  f"previews: {c.get('previews', 0)}; produce iterations: {p.get('iterations')}", ""]
        for ra in rev.get("assets") or []:
            lines += [f"**Visual review of {ra.get('asset_id')}** ({'approved' if ra.get('approved') else 'not approved'})", ""]
            _items(lines, [f"iteration {f.get('iteration')}, {f.get('location')}: {f.get('issue')} -> "
                           f"{f.get('correction')} ({f.get('status')})" for f in ra.get("findings") or []])
            failed = [k for k, v in (ra.get("aspects") or {}).items() if not v.get("passed")]
            lines += [f"- aspects passed: {len(ra.get('aspects') or {}) - len(failed)}/{len(ra.get('aspects') or {})}", ""]
    if r.get("no_media_required"):
        lines += ["**No media required**", ""]
        _items(lines, [f"{n.get('post_id')}: {n.get('reason')}" for n in r["no_media_required"]])
        lines.append("")
    if r.get("not_processed"):
        lines += ["**Not processed**", ""]
        _items(lines, [f"{n.get('post_id')}: {n.get('reason')}" for n in r["not_processed"]])
        lines.append("")


def _step09(data: Path, r: dict, lines: list[str]) -> None:
    lines += ["## Key results", ""]
    for p in r.get("posts") or []:
        pid = str(p.get("post_id"))
        post = data / "posts" / pid
        d = _load(post / "final_qa_decision.json") or {}
        m = _load(post / "approved_artifact_manifest.json") or {}
        qs = _load(post / "quality_scores.json") or {}
        lines += [f"### {pid}: **{p.get('status')}** (score {p.get('score')}/100, round {p.get('round')})", ""]
        if qs.get("criteria"):
            _table(lines, ["Criterion", "Score", "Points", "Weight"],
                   [[c["criterion"], c["score"] if c["applies"] else "n/a", c["points"] if c["applies"] else "n/a",
                     c["weight"]] for c in qs["criteria"]])
            lines.append("")
        for label, key in (("Critical failures", "critical_failures"), ("Blocking issues", "blocking_issues"),
                           ("Warnings", "warnings")):
            if d.get(key):
                lines += [f"**{label}**", ""]
                _items(lines, d[key])
                lines.append("")
        hist = _load(post / "correction_history.json") or {}
        corr = [c for rnd in hist.get("rounds") or [] for c in rnd.get("corrections") or []]
        if corr:
            lines += ["**Corrections**", ""]
            _items(lines, [f"{c.get('kind')} {c.get('target_id') or ''}: {c.get('status')} ({c.get('reason')})"
                           for c in corr])
            lines.append("")
        if m.get("approved"):
            lines += ["**Approved artifacts** (Step 10 exports exactly these)", "",
                      f"- caption: `{(m.get('caption') or {}).get('file')}` (revision {(m.get('caption') or {}).get('revision')})"]
            _items(lines, [f"{a['asset_id']} ({a['kind']}, revision {a['revision']}): "
                           + ", ".join(f"`{f['file']}`" for f in a["files"]) for a in m.get("media") or []])
            _items(lines, [f"alternative {a['asset_id']} ({a['kind']}): " + ", ".join(f"`{f['file']}`" for f in a["files"])
                           for a in m.get("alternatives") or []])
            lines.append("")
    lines += ["Approval is not publication: n8n schedules and publishes from Google Sheets after Step 10.", ""]


def _step10(data: Path, r: dict, lines: list[str]) -> None:
    lines += ["## Key results", ""]
    if r.get("spreadsheet_url"):
        lines += [f"- Spreadsheet: {r['spreadsheet_url']} (tab: Publishing Queue)", ""]
    for p in r.get("posts") or []:
        pid = str(p.get("post_id"))
        fp = _load(data / "posts" / pid / "final_post.json") or {}
        lines += [f"### {pid}: **{p.get('status')}**", ""]
        if p.get("error") or p.get("reason"):
            lines += [f"- {p.get('error') or p.get('reason')}", ""]
        if fp:
            _items(lines, [f"Queue row: `{fp.get('queue_key')}`; publishing_status `{fp.get('publishing_status')}`, "
                           f"approval_status `{fp.get('approval_status')}`",
                           f"Format: {fp.get('selected_format')} ({fp.get('publishing_format')}); QA {fp.get('qa_status')} "
                           f"{fp.get('qa_score')}/100; expires {fp.get('expires_at')}"])
            _items(lines, [f"media {m['order']}: `{m['filename']}` {m['secure_url']}" for m in fp.get("media") or []])
            lines.append("")
    lines += ["Nothing is scheduled or published here: n8n reads the Publishing Queue and does both.", ""]


RENDERERS = {"01": _step01, "02": _step02, "03": _step03, "04": _step04, "05": _step05, "06": _step06, "07": _step07, "08": _step08, "09": _step09,
             "10": _step10}


# --------------------------------------------------------------------------- page
def _status(run_dir: Path, step: str) -> dict:
    return ((_load(run_dir / "run_status.json") or {}).get("steps") or {}).get(step) or {}


def _file_index(data: Path, root: Path) -> list[str]:
    out = []
    for p in sorted(data.iterdir()) if data.is_dir() else []:
        rel = p.relative_to(root).as_posix()
        if p.is_dir():
            n = sum(1 for f in p.rglob("*") if f.is_file())
            out.append(f"- `{rel}/` ({n} files)")
        else:
            out.append(f"- `{rel}`")
    return out


def render(run_dir: Path, step: str) -> str:
    data, root = step_data_dir(run_dir, step), step_root(run_dir, step)
    status = _status(run_dir, step)
    report_name = REPORTS.get(step)
    report = _load(data / report_name) if report_name else None
    lines = [f"# Step {step} — {TITLES.get(step, '')}", "", f"Run `{run_dir.name}`", ""]
    outcome = (report or {}).get("outcome") or status.get("status") or "unknown"
    lines.append(f"- **Outcome:** {outcome}")
    if status:
        lines.append(f"- Last status: {status.get('status')}" + (f" ({status['stage']})" if status.get("stage") else "")
                     + f" at {status.get('updated_at')}")
        if status.get("error"):
            lines.append(f"- Error: {status['error']}")
    if report:
        if report.get("started_at"):
            lines.append(f"- Ran {report.get('started_at')} → {report.get('finished_at')}"
                         + (f" ({report['duration_seconds']} s script time)" if report.get("duration_seconds")
                            is not None else ""))
        charges = next((v for k, v in report.items() if k.endswith("charges") and isinstance(v, dict)), None)
        if charges:
            lines.append(f"- External API cost: ${charges.get('estimated_usd', 0)}")
    validation = _load(data / "validation_report.json")
    if validation:
        checks = validation.get("checks") or []
        lines.append(f"- Validation: {'passed' if validation.get('passed') else 'FAILED'} "
                     f"({sum(1 for c in checks if c.get('passed'))}/{len(checks)} checks)")
        failed = [c for c in checks if not c.get("passed")]
        _items(lines, [f"failed check `{c.get('name')}`: {c.get('detail')}" for c in failed])
    lines.append("")
    if report and step in RENDERERS:
        RENDERERS[step](data, report, lines)
    elif not report:
        lines += ["No final report yet: the step has not finished.", ""]
    if report and (report.get("warnings") or report.get("errors")):
        lines += ["## Warnings and errors", ""]
        _items(lines, [f"warning: {w}" for w in report.get("warnings") or []])
        _items(lines, [f"error: {e}" for e in report.get("errors") or []])
        lines.append("")
    lines += ["## Files", "", f"Everything else is in `{STEP_DATA_DIR}/`:", ""]
    lines += _file_index(data, root) or ["- (none yet)"]
    return "\n".join(lines).rstrip() + "\n"


def write_summary(run_dir: Path, step: str) -> Path | None:
    """Writes step-NN/summary.md. Returns None (and writes nothing) for a step with no folder."""
    root = step_root(run_dir, step)
    if not root.is_dir():
        return None
    path = root / SUMMARY_FILE
    tmp = path.with_suffix(".md.tmp")
    tmp.write_text(render(Path(run_dir), step), encoding="utf-8")
    tmp.replace(path)
    return path


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="(Re)write step-NN/summary.md from a run's reports")
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--step", help="two-digit step, e.g. 06; default: every step folder in the run")
    ap.add_argument("--runs-dir", default=str(DEFAULT_RUNS_DIR))
    args = ap.parse_args(argv)
    run_dir = resolve_run(args.run_id, Path(args.runs_dir))
    steps = [args.step] if args.step else sorted(p.name[5:] for p in run_dir.glob("step-[0-9][0-9]") if p.is_dir())
    for step in steps:
        path = write_summary(run_dir, step)
        print(path or f"step-{step}: no folder")
    return 0


if __name__ == "__main__":
    sys.exit(main())
