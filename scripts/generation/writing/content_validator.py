"""Deterministic checks of Claude's Step 07 content drafts.

Claude writes every word: hook, caption, page and scene text, creative briefs, the claim mapping
and the self-review. These checks only establish what a script can establish: the draft matches
the schema and the Step 06 decision, every claim reference is approved and traceable to its
evidence (each mapped statement appears verbatim where the mapping says), attributions and
limitations are carried, excluded claims are absent, limits hold, and every required asset has a
complete brief. They cannot tell whether the writing is good: that is Claude's semantic review.
"""

from __future__ import annotations

import re
import unicodedata

from scripts.generation.format.result_validator import DESIGN, FAKE_AUTHENTIC, _texts
from scripts.generation.strategy.decision_validator import FIRST_PERSON
from scripts.research.schema import validate_document

SCHEMA = "content.schema.json"
CHECKS = ("drafts_schema", "posts_covered", "identity", "caption", "claim_references", "claim_mapping",
          "attributions", "source_urls", "excluded_content", "visual_content", "creative_briefs", "brand_assets",
          "design_prescription", "fallback", "quality_review", "history", "authenticity")
EMOJI = re.compile("[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F1E6-\U0001F1FF]")


class DraftError(ValueError):
    def __init__(self, checks: dict[str, list[str]]):
        self.checks = {k: v for k, v in checks.items() if v}
        super().__init__("; ".join(f"{k}: {v[0]}" for k, v in self.checks.items()))


def norm(s: str) -> str:
    """Whitespace, case and typographic quotes/dashes folded, so 'appears in' is not defeated by typography."""
    s = unicodedata.normalize("NFKC", s or "")
    s = s.translate(str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-",
                                   " ": " "}))
    return re.sub(r"\s+", " ", s).strip().casefold()


# --------------------------------------------------------------------------- content locations
def asset_ids(d: dict) -> list[str]:
    ids = [a["asset_id"] for a in d.get("visual_assets") or []]
    for key in ("carousel", "video"):
        if d.get(key):
            ids.append(d[key]["asset_id"])
    return ids


def locations(d: dict) -> dict[str, str]:
    """Every place a reader sees text, by location id. Claim mappings point at these ids."""
    loc = {"caption": d.get("caption") or ""}
    for a in d.get("visual_assets") or []:
        for e in a["text_elements"]:
            loc[f"{a['asset_id']}/{e['element_id']}"] = e["text"]
    if d.get("carousel"):
        c = d["carousel"]
        for p in c["pages"]:
            loc[f"{c['asset_id']}/page-{p['page_number']}"] = "\n".join(
                [p["heading"], p["supporting_text"], *p["required_data"]])
    if d.get("video"):
        v = d["video"]
        for s in v["scenes"]:
            loc[f"{v['asset_id']}/{s['scene_id']}"] = f"{s['narration']}\n{s['on_screen_text']}"
    if d.get("resource"):
        r = d["resource"]
        loc["resource"] = "\n".join([r["title"], r["why_it_matters"], *r["insights"], r["takeaway"]])
    return loc


def visual_claim_refs(d: dict) -> list[tuple[str, str]]:
    """(location, claim_id) pairs that visual content declares it shows."""
    refs = []
    for a in d.get("visual_assets") or []:
        refs += [(f"{a['asset_id']}/{e['element_id']}", c) for e in a["text_elements"] for c in e["claim_ids"]]
    if d.get("carousel"):
        c = d["carousel"]
        refs += [(f"{c['asset_id']}/page-{p['page_number']}", cid) for p in c["pages"] for cid in p["claim_ids"]]
    if d.get("video"):
        v = d["video"]
        refs += [(f"{v['asset_id']}/{s['scene_id']}", cid) for s in v["scenes"] for cid in s["claim_ids"]]
    return refs


def referenced_claim_ids(d: dict) -> set[str]:
    ids = set((d.get("hook") or {}).get("claim_ids") or [])
    ids |= {m["claim_id"] for m in d.get("claim_content_mapping") or []}
    ids |= {c for _, c in visual_claim_refs(d)}
    ids |= {a["claim_id"] for a in d.get("source_attributions") or [] if a.get("claim_id")}
    return ids


QUESTIONS = ("what", "why", "how", "who", "impact", "action", "evidence")


def information_plan_errors(where: str, plan: dict | None, own: set[str], d: dict) -> list[str]:
    """Information sufficiency of an infographic, checked before any image is made: the reader must get what
    happened and why it matters from the image alone, every planned answer must be on the image, and every piece of
    text must belong to a section of the three-level structure (no filler, no orphan text). Which questions matter
    is Claude's call per topic; none of them is a mandatory section."""
    if not plan:
        return [f"{where}: an infographic needs an information_plan (the information sufficiency check)"]
    errs, q = [], plan["questions"]
    if not (q["what"]["relevant"] and q["what"]["placement"] == "visual"):
        errs.append(f"{where}: the image must say what happened or what is introduced (questions.what on the visual)")
    if not any(q[k]["relevant"] and q[k]["placement"] == "visual" for k in ("why", "impact")):
        errs.append(f"{where}: the image must say why it matters (questions.why or questions.impact on the visual); "
                    "a reader should not need the caption for that")
    for k in QUESTIONS:
        a = q[k]
        if not a["relevant"] and a["placement"] != "omitted":
            errs.append(f"{where}: questions.{k} is not relevant, so its placement is 'omitted'")
        if a["placement"] == "visual":
            if not (a["answer"] or "").strip() or not a["text_locations"]:
                errs.append(f"{where}: questions.{k} is on the visual; give the answer and the text locations that carry it")
            bad = [t for t in a["text_locations"] if t not in own]
            if bad:
                errs.append(f"{where}: questions.{k} points at {bad}, which are not text of this asset")
        elif a["text_locations"]:
            errs.append(f"{where}: questions.{k} is not on the visual, so it has no text locations")
        if a["placement"] == "caption" and not (a["answer"] or "").strip():
            errs.append(f"{where}: questions.{k} goes to the caption; give the answer the caption carries")
    levels = [s["level"] for s in plan["structure"]]
    if "primary" not in levels or "secondary" not in levels:
        errs.append(f"{where}: the structure needs a primary section (the main message) and at least one secondary "
                    "section (explanation, mechanism, impact or evidence)")
    placed = [t for s in plan["structure"] for t in s["text_locations"]]
    for s in plan["structure"]:
        if not s["text_locations"] and not s["visual"]:
            errs.append(f"{where}: section {s['section']!r} has neither text nor a visual; drop it")
        bad = [t for t in s["text_locations"] if t not in own]
        if bad:
            errs.append(f"{where}: section {s['section']!r} points at {bad}, which are not text of this asset")
    dup = sorted({t for t in placed if placed.count(t) > 1})
    if dup:
        errs.append(f"{where}: {dup} appear in more than one section")
    orphan = sorted(own - set(placed))
    if orphan:
        errs.append(f"{where}: text {orphan} belongs to no section; give it a place in the structure or remove it")
    roles = {f"{a['asset_id']}/{e['element_id']}": e["role"] for a in d.get("visual_assets") or []
             for e in a["text_elements"]}
    primary = [t for s in plan["structure"] if s["level"] == "primary" for t in s["text_locations"]]
    if primary and not any(roles.get(t) == "headline" for t in primary):
        errs.append(f"{where}: the primary section carries the headline")
    return errs


def style_warnings(pid: str, d: dict, policy: dict) -> list[str]:
    """Writing-quality signals for Claude's review. Never a rejection."""
    out, caption = [], d.get("caption") or ""
    texts = [norm(t) for t in locations(d).values()]
    for phrase in policy["generic_phrases"]:
        if any(norm(phrase) in t for t in texts):
            out.append(f"{pid}: generic phrase {phrase!r} appears; check it is deliberate")
    for bait in policy["engagement_bait"]:
        if norm(bait) in norm(caption):
            out.append(f"{pid}: engagement-bait wording {bait!r} in the caption")
    sw = policy["style_warnings"]
    if caption.count("—") > sw["max_em_dashes"]:
        out.append(f"{pid}: {caption.count('—')} em dashes in the caption (guideline {sw['max_em_dashes']})")
    if caption.count("?") > sw["max_question_marks"]:
        out.append(f"{pid}: {caption.count('?')} questions in the caption (guideline {sw['max_question_marks']})")
    emojis = len(EMOJI.findall(caption))
    if emojis > sw["max_emojis"]:
        out.append(f"{pid}: {emojis} emojis in the caption (guideline {sw['max_emojis']})")
    return out


# --------------------------------------------------------------------------- per-draft checks
def _check_ready(pid: str, d: dict, strategy: dict, fd: dict, policy: dict, checks: dict, warnings: list[str],
                 history_status: str) -> None:
    claims = {c["claim_id"]: c for c in strategy["approved_claims"]}
    ev_url = {e["evidence_id"]: e["url"] for c in claims.values() for e in c["evidence"]}
    ev_url |= {e["evidence_id"]: e["url"] for e in strategy["supporting_evidence"]}
    urls = set(ev_url.values())
    required_attr = {a["claim_id"]: a["attribution"] for a in strategy["required_attributions"]}
    excluded = [e for e in strategy["excluded_claims"]]
    excluded_ids = {e["claim_id"] for e in excluded if e.get("claim_id")}
    loc = locations(d)
    nloc = {k: norm(v) for k, v in loc.items()}
    pub = fd["selected_publishing_format"]
    cap = policy["caption"]

    # authenticity: no invented first-person experience, clients, results or product use anywhere in the post
    supplied = ((strategy.get("creator_context") or {}).get("authenticity") or {}).get("creator_supplied_experiences")
    if not supplied:
        for where, text in loc.items():
            m = FIRST_PERSON.search(text or "")
            if m:
                checks["authenticity"].append(f"{pid}: {where} claims first-person experience {m.group(0)!r}, but the "
                                              "creator supplied none; never invent experiences, clients or results")

    # caption, hook, CTA, hashtags
    caption = d["caption"]
    if len(caption) > cap["max_chars"]:
        checks["caption"].append(f"{pid}: caption is {len(caption)} characters; the configured limit is "
                                 f"{cap['max_chars']}")
    if norm(d["hook"]["text"]) not in nloc["caption"]:
        checks["caption"].append(f"{pid}: hook.text does not appear in the caption")
    cta = d["cta"]
    if cta["used"] and not (cta.get("text") and norm(cta["text"]) in nloc["caption"]):
        checks["caption"].append(f"{pid}: cta.used is true but cta.text is missing or not in the caption")
    if not cta["used"] and cta.get("text"):
        checks["caption"].append(f"{pid}: cta.used is false but cta.text is set")
    tp = policy.get("text_post")
    if pub == "text" and tp:
        lines = [ln for ln in caption.splitlines() if ln.strip() and not re.fullmatch(r"(\s*#\w+)+\s*", ln)]
        if not tp["min_lines"] <= len(lines) <= tp["max_lines"] or len(caption) > tp["max_chars"]:
            checks["caption"].append(f"{pid}: a text post is the news in {tp['min_lines']}-{tp['max_lines']} lines "
                                     f"(at most {tp['max_chars']} characters); this one has {len(lines)} lines and "
                                     f"{len(caption)} characters")
    tags, hp = d["hashtags"], policy["hashtags"]
    if not hp["min"] <= len(tags) <= hp["max"]:
        checks["caption"].append(f"{pid}: {len(tags)} hashtags; policy allows {hp['min']}..{hp['max']}")
    if len({t.lower() for t in tags}) != len(tags):
        checks["caption"].append(f"{pid}: duplicate hashtags")
    for t in tags:
        if t.lower() not in caption.lower():
            checks["caption"].append(f"{pid}: hashtag {t} is listed but not in the caption")

    # claim references
    for cid in sorted(referenced_claim_ids(d)):
        if cid in excluded_ids:
            checks["claim_references"].append(f"{pid}: {cid} is an excluded claim")
        elif cid not in claims:
            checks["claim_references"].append(f"{pid}: {cid} is not an approved claim of the strategy")

    # claim mapping: every mapped statement appears where it says, with its evidence and attribution
    seen = set()
    for m in d["claim_content_mapping"]:
        sid, where = m["segment_id"], f"{pid}/{m['segment_id']}"
        if sid in seen:
            checks["claim_mapping"].append(f"{where}: duplicate segment_id")
        seen.add(sid)
        if m["location"] not in loc:
            checks["claim_mapping"].append(f"{where}: unknown location {m['location']!r}")
            continue
        if norm(m["statement"]) not in nloc[m["location"]]:
            checks["claim_mapping"].append(f"{where}: statement does not appear verbatim in {m['location']}")
        if m["statement_type"] == "allegation":
            checks["claim_mapping"].append(f"{where}: allegations are not publishable statements")
        c = claims.get(m["claim_id"])
        if not c:
            continue                                  # reported under claim_references
        claim_ev = {e["evidence_id"]: e["url"] for e in c["evidence"]}
        for eid in m["evidence_ids"]:
            if eid not in claim_ev:
                checks["claim_mapping"].append(f"{where}: evidence {eid} does not support {m['claim_id']}")
        allowed = {claim_ev[e] for e in m["evidence_ids"] if e in claim_ev}
        for u in m["source_urls"]:
            if u not in allowed:
                checks["claim_mapping"].append(f"{where}: {u} is not the URL of the cited evidence")
        need = required_attr.get(m["claim_id"]) or c.get("attribution")
        if need:
            if m.get("attribution") != need:
                checks["attributions"].append(f"{where}: {m['claim_id']} requires the attribution {need!r}")
            if not m.get("attribution_text") or norm(m["attribution_text"]) not in nloc[m["location"]]:
                checks["attributions"].append(f"{where}: {m['claim_id']} needs its attribution written in "
                                              f"{m['location']} (attribution_text)")
        if (c.get("qualification") or m["statement_type"] in ("research_finding", "benchmark")) \
                and not m.get("limitation"):
            checks["claim_mapping"].append(f"{where}: {m['claim_id']} carries a qualification or is a research "
                                           "finding or benchmark; record its limitation")
    mapped = {(m["location"], m["claim_id"]) for m in d["claim_content_mapping"]}
    for where, cid in visual_claim_refs(d):
        if (where, cid) not in mapped:
            checks["claim_mapping"].append(f"{pid}: {where} shows {cid} but no mapping entry traces it")
    for cid in d["hook"]["claim_ids"]:
        if ("caption", cid) not in mapped:
            checks["claim_mapping"].append(f"{pid}: the hook rests on {cid}; map it in the caption")
    if claims and not d["claim_content_mapping"]:
        checks["claim_mapping"].append(f"{pid}: no claim mapping; every factual statement must be traceable")

    # attributions listed for the post
    listed = {(a.get("claim_id"), a["attribution"]) for a in d["source_attributions"]}
    for cid in sorted({m["claim_id"] for m in d["claim_content_mapping"]} & set(required_attr)):
        if (cid, required_attr[cid]) not in listed:
            checks["attributions"].append(f"{pid}: source_attributions lacks {cid}: {required_attr[cid]!r}")

    # URLs
    all_urls = set(d["source_urls"]) | {a["url"] for a in d["source_attributions"]} | \
        {u for m in d["claim_content_mapping"] for u in m["source_urls"]}
    for u in sorted(all_urls - urls):
        checks["source_urls"].append(f"{pid}: {u} is not an evidence URL of the strategy")
    for u in sorted({u for m in d["claim_content_mapping"] for u in m["source_urls"]} - set(d["source_urls"])):
        checks["source_urls"].append(f"{pid}: mapped URL {u} is missing from source_urls")

    # excluded claims never appear
    for e in excluded:
        t = norm(e["text"])
        hits = [k for k, v in nloc.items() if t and t in v]
        if hits:
            checks["excluded_content"].append(f"{pid}: excluded claim {e['text']!r} appears in {hits}")

    # visual content against the Step 06 decision
    wanted = [a["asset_id"] for a in fd["required_assets"]]
    have = asset_ids(d)
    if sorted(have) != sorted(wanted):
        checks["visual_content"].append(f"{pid}: visual assets {sorted(have)} do not match the Step 06 required "
                                        f"assets {sorted(wanted)}")
    if pub == "multi_image":
        for a in d["visual_assets"]:
            if not a.get("independent_value"):
                checks["visual_content"].append(f"{pid}/{a['asset_id']}: each image needs its independent_value")
    for a in d["visual_assets"]:
        ids = [e["element_id"] for e in a["text_elements"]]
        if len(set(ids)) != len(ids):
            checks["visual_content"].append(f"{pid}/{a['asset_id']}: duplicate element_id")
    if pub == "document":
        c = d["carousel"]
        numbers = [p["page_number"] for p in c["pages"]]
        if numbers != list(range(1, len(numbers) + 1)):
            checks["visual_content"].append(f"{pid}: carousel pages must be numbered 1..{len(numbers)} in order")
        if c["pages"][0]["page_role"] != "cover":
            checks["visual_content"].append(f"{pid}: page 1 must be the cover")
        heads = [norm(p["heading"]) for p in c["pages"]]
        if len(set(heads)) != len(heads):
            checks["visual_content"].append(f"{pid}: carousel page headings repeat")
        rng = fd.get("suggested_document_page_count") or {}
        if rng and not rng["min"] <= len(numbers) <= rng["max"]:
            if c.get("page_count_note"):
                warnings.append(f"{pid}: {len(numbers)} pages, outside Step 06's {rng['min']}-{rng['max']}: "
                                f"{c['page_count_note']}")
            else:
                checks["visual_content"].append(f"{pid}: {len(numbers)} pages, outside Step 06's "
                                                f"{rng['min']}-{rng['max']}; explain in page_count_note")
    if pub == "video":
        v = d["video"]
        ids = [s["scene_id"] for s in v["scenes"]]
        if len(set(ids)) != len(ids):
            checks["visual_content"].append(f"{pid}: duplicate scene_id")
        total = sum(s["duration_seconds"] for s in v["scenes"])
        rng = fd.get("suggested_duration_range") or {}
        if rng and not rng["min_seconds"] <= total <= rng["max_seconds"]:
            checks["visual_content"].append(f"{pid}: scenes last {total:g} s; Step 06 range is "
                                            f"{rng['min_seconds']}-{rng['max_seconds']} s")
        pace = policy["video"]["max_words_per_second"]
        subs = {s["scene_id"] for s in v["subtitles"]}
        for s in v["scenes"]:
            words = len(s["narration"].split())
            if words / s["duration_seconds"] > pace:
                checks["visual_content"].append(f"{pid}/{s['scene_id']}: {words} words in {s['duration_seconds']:g} s "
                                                f"exceeds {pace} words per second")
            if s["narration"].strip():
                if s["scene_id"] not in subs:
                    checks["visual_content"].append(f"{pid}/{s['scene_id']}: narrated scene has no subtitles")
                if norm(s["narration"]) not in norm(v["voiceover_script"]):
                    checks["visual_content"].append(f"{pid}/{s['scene_id']}: narration missing from voiceover_script")
            if s["motion_type"] == "ai_generated_footage" and not fd["synthetic_imagery"]["used"]:
                checks["visual_content"].append(f"{pid}/{s['scene_id']}: AI footage was not approved in Step 06")
            if s["motion_type"] in ("authentic_product_demo", "sourced_footage") and not s["required_assets"]:
                checks["visual_content"].append(f"{pid}/{s['scene_id']}: {s['motion_type']} needs its authentic "
                                                "source in required_assets")
        if subs - set(ids):
            checks["visual_content"].append(f"{pid}: subtitles for unknown scenes {sorted(subs - set(ids))}")
    if pub == "article":
        if d["resource"]["url"] not in urls:
            checks["source_urls"].append(f"{pid}: resource.url is not an approved evidence URL")

    # creative briefs: one complete brief per required asset
    briefs = {}
    for b in d["creative_briefs"]:
        if b["asset_id"] in briefs:
            checks["creative_briefs"].append(f"{pid}: two briefs for {b['asset_id']}")
        briefs[b["asset_id"]] = b
    route = fd["generation_approach"]["route"]
    visual_ids = {a["asset_id"] for a in d.get("visual_assets") or []}
    synthetic = fd["synthetic_imagery"]["used"]
    brands = {norm(a["brand"]) for a in d["required_brand_assets"]}
    for aid in have:
        b = briefs.get(aid)
        if not b:
            checks["creative_briefs"].append(f"{pid}: no creative brief for {aid}")
            continue
        own = {k for k in loc if k.startswith(f"{aid}/")}
        for t in b["text_locations"]:
            if t not in own:
                checks["creative_briefs"].append(f"{pid}/{aid}: text_location {t!r} is not text of this asset")
        level = b["text_in_visual"]
        if (level == "none") != (not own):
            checks["creative_briefs"].append(
                f"{pid}/{aid}: text_in_visual is {level!r} but the asset has "
                f"{len(own)} text element(s); 'none' means exactly no text in the visual")
        if level != "structured" and fd["selected_format"] in ("infographic", "document_carousel"):
            checks["creative_briefs"].append(f"{pid}/{aid}: an {fd['selected_format']} needs structured labels "
                                             "(text_in_visual 'structured')")
        missing = sorted(own - set(b["text_locations"]))
        if missing:
            checks["creative_briefs"].append(f"{pid}/{aid}: brief omits text locations {missing}")
        if b["generation_constraints"]["route"] != route:
            checks["creative_briefs"].append(f"{pid}/{aid}: route {b['generation_constraints']['route']} differs "
                                             f"from the Step 06 route {route}")
        if b["generation_constraints"]["synthetic_imagery_allowed"] != synthetic:
            checks["creative_briefs"].append(f"{pid}/{aid}: synthetic_imagery_allowed must be {synthetic} "
                                             "(Step 06 decision)")
        icb = b.get("image_content_brief")
        if synthetic and not icb:
            checks["creative_briefs"].append(f"{pid}/{aid}: AI imagery is approved; write the image_content_brief")
        if not synthetic and icb:
            checks["creative_briefs"].append(f"{pid}/{aid}: image_content_brief given but Step 06 approved no "
                                             "AI imagery")
        if icb:
            for t in [icb["main_subject"], icb["visual_concept"], *icb["objects"]]:
                if FAKE_AUTHENTIC.search(t):
                    checks["creative_briefs"].append(f"{pid}/{aid}: generated imagery may not depict "
                                                     f"{FAKE_AUTHENTIC.search(t).group(0)!r}; use an authentic asset")
        for brand in b["brand_assets"]:
            if norm(brand) not in brands:
                checks["brand_assets"].append(f"{pid}/{aid}: brief uses {brand!r}, not listed in "
                                              "required_brand_assets")
        infographic = fd["selected_format"] == "infographic" and aid in visual_ids
        if infographic:
            checks["creative_briefs"] += information_plan_errors(f"{pid}/{aid}", b.get("information_plan"), own, d)
        elif b.get("information_plan"):
            checks["creative_briefs"].append(f"{pid}/{aid}: information_plan is for infographics only; set it null")
    for aid in sorted(set(briefs) - set(have)):
        checks["creative_briefs"].append(f"{pid}: brief for unknown asset {aid}")

    # authentic source assets required by Step 06
    for sa in fd["required_source_assets"]:
        if not sa["required"]:
            continue
        subject = norm(sa["subject"])
        if not any(norm(a["brand"]) in subject or subject in norm(a["brand"]) for a in d["required_brand_assets"]):
            checks["brand_assets"].append(f"{pid}: Step 06 requires {sa['kind']} of {sa['subject']!r}; list it in "
                                          "required_brand_assets")
    for a in d["required_brand_assets"]:
        if a["asset_type"] in ("official_logo", "logo", "product_screenshot", "screenshot") and \
                not a["authenticity_required"]:
            checks["brand_assets"].append(f"{pid}: {a['brand']} {a['asset_type']} must be authentic")

    # no design prescriptions in briefs or visual content
    for t in _texts([d["creative_briefs"], d["visual_assets"], d.get("carousel"), d.get("video")]):
        m = DESIGN.search(t)
        if m:
            checks["design_prescription"].append(f"{pid}: {m.group(0)!r} prescribes design; describe information "
                                                 "and hierarchy, Step 08 designs")
            break

    # fallback
    fb, fr = fd.get("fallback_format"), d["fallback_requirements"]
    if fb and not fr:
        checks["fallback"].append(f"{pid}: Step 06 has a fallback ({fb['format_id']}); describe how the content "
                                  "adapts to it")
    if fr and not fb:
        checks["fallback"].append(f"{pid}: fallback_requirements given but Step 06 defined no fallback")
    if fb and fr:
        if (fr["format_id"], fr["publishing_format"]) != (fb["format_id"], fb["publishing_format"]):
            checks["fallback"].append(f"{pid}: fallback must be Step 06's {fb['format_id']} / "
                                      f"{fb['publishing_format']}")
        if fb["publishing_format"] != pub and not fr["caption_revalidation_required"]:
            checks["fallback"].append(f"{pid}: the fallback changes the publishing format; the caption must be "
                                      "revalidated (caption_revalidation_required true)")

    # self-review
    failed = [k for k, v in d["content_quality_review"]["checks"].items() if not v["passed"]]
    if failed:
        checks["quality_review"].append(f"{pid}: self-review failed {failed}; revise before finalize")

    if history_status != "complete" and not re.search(r"partial|unavailable|not available",
                                                      d["history_assessment"], re.I):
        checks["history"].append(f"{pid}: history is {history_status}; history_assessment must say so")
    warnings += style_warnings(pid, d, policy)


def check_drafts(drafts: dict, *, run_id: str, posts: dict[str, dict], policy: dict,
                 history_status: str) -> tuple[dict[str, dict], dict[str, list[str]]]:
    """posts: {post_id: {"strategy": content_strategy, "format_decision": format_decision}}.
    Returns ({post_id: {"draft", "locations", "warnings"}}, {check: [errors]})."""
    checks: dict[str, list[str]] = {k: [] for k in CHECKS}
    checks["drafts_schema"] = validate_document(drafts, "content_drafts", SCHEMA)
    if checks["drafts_schema"]:
        return {}, checks
    if drafts["run_id"] != run_id:
        checks["posts_covered"].append(f"drafts are for run {drafts['run_id']}, not {run_id}")
    by_post: dict[str, dict] = {}
    for d in drafts["drafts"]:
        if d["post_id"] in by_post:
            checks["posts_covered"].append(f"{d['post_id']}: more than one draft")
        by_post[d["post_id"]] = d
    for pid in sorted(set(posts) - set(by_post)):
        checks["posts_covered"].append(f"{pid}: prepared but has no draft")
    for pid in sorted(set(by_post) - set(posts)):
        checks["posts_covered"].append(f"{pid}: was not prepared in this run")

    results = {}
    for pid, d in by_post.items():
        if pid not in posts:
            continue
        strategy, fd = posts[pid]["strategy"], posts[pid]["format_decision"]
        if d["format_decision_id"] != fd["format_decision_id"]:
            checks["identity"].append(f"{pid}: format_decision_id must be {fd['format_decision_id']}")
        if d["publishing_format"] != fd.get("selected_publishing_format"):
            checks["identity"].append(f"{pid}: publishing_format must be Step 06's "
                                      f"{fd.get('selected_publishing_format')!r}")
        warnings: list[str] = []
        if d["content_status"] == "ready":
            _check_ready(pid, d, strategy, fd, policy, checks, warnings, history_status)
        results[pid] = {"draft": d, "locations": locations(d) if d["content_status"] == "ready" else {},
                        "warnings": warnings}
    return results, checks
