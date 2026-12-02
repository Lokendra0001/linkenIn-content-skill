# Step 07 — Content Writing

Write the LinkedIn post for the approved strategy and format: the caption, the exact text of every
visual, page or scene, and the creative briefs Step 08 produces the assets from.

**Execution scope:** Post level. Only the post(s) with a selected Step 06 format, under
`step-07/posts/<post-id>/`. Under the default configuration that is three posts per run (one a day for three days).

## Objective

Original, evidence-supported content in the creator's voice that keeps every fact, attribution and
limitation of the strategy. The topic, the Step 05 strategy and the Step 06 format are fixed
inputs: Step 07 writes them well and never replaces them.

Claude writes everything: hook, caption, CTA, hashtags, visual text, carousel pages, video script,
claim mapping, creative briefs, fallback adaptation and the self-review. Scripts load inputs,
check the drafts, write the artifacts and report. No LLM, generation API or network request is
used by the scripts; no image, video or PDF is produced.

## Required Inputs

- `runs/<id>/step-06/format_selection_report.json`, `validation_report.json` (passed) and
  `posts/<post-id>/format_decision.json`. Read only.
- `runs/<id>/step-05/posts/<post-id>/content_strategy.json` (and its `claim_policy.json`); its
  `strategy_id`, `topic_id` and `event_id` must match the format decision.
- `config/content-preferences.yaml` (`writing:`: caption limit and its source, hashtag policy,
  generic phrases, engagement bait, style thresholds, video pace), `config/creator-profile.yaml`,
  `config/publishing-capacity.yaml`.
- `references/writing-guidelines.md`: read it before writing.

## Dependencies

Step 06 finalized with a passing validation, and the Step 05 strategy it was built from. If either
is missing or failed, Step 07 is `blocked`; never invent a strategy or a format.

## Execution Instructions

Run from the skill root:
`.venv/bin/python scripts/generation/writing/execute_step07.py <phase> --run-id <id>`.

1. **prepare** (script): loads Step 05 and 06, takes posts with a selected format up to
   the posts per run (`default_posts_per_day` × `days_per_run`), skips topics past `use_by`, loads the writing policy and platform
   constraints, collects local Step 07 history and the exported or published posts from the state store (opening
   lines, titles, formats: never reuse a hook, CTA or structure pattern), records hashes of Steps 02-06 and writes
   `writing_context.json` and `execution_state.json`. Nothing to write: `no_work`.
2. **Write** (Claude). Read `writing_context.json` and the guide. Write the drafts
   (`#/$defs/content_drafts`), one per prepared post: `ready` with all content, or `blocked` with
   the reason (for example when the strategy cannot be written without evidence Step 07 does not
   have).
3. **finalize** (script): `finalize --run-id <id> --drafts <drafts.json>`. Every check must pass or
   nothing is written and every error is listed.
4. **Semantic review** (Claude). Read `summary.md` and `caption.md` as a reader. If the post is
   unclear, inaccurate in meaning or generic, fix the drafts and run `finalize --rerun`.

## Writing Rules

- **Facts:** only approved claims, with their qualification; predictions are never facts; excluded
  claims never appear; limitations are stated where they matter.
- **Traceability:** every factual statement, wherever it appears, has a `claim_content_mapping`
  entry: location (`caption`, `<asset>/<element>`, `<asset>/page-<n>`, `<asset>/scene-NN`,
  `resource`), the verbatim statement, its type, claim, evidence and URLs, required attribution and
  the words used for it.
- **Voice:** the creator's verified expertise only; no invented experiences, clients, results,
  opinions or product use; no services or offers. finalize refuses first-person experience ("in my experience",
  "our clients", "we built") anywhere in the post unless the creator supplied experiences in config.
- **Statement types:** facts, company statements (attributed), research findings and benchmarks (each with its
  limitation, such as test conditions, sample or who measured), illustrative examples (never presented as reported
  facts), technical explanations, recommendations, interpretations and predictions stay distinguishable.
- **Generic AI writing:** listed phrases, bait and style thresholds are flagged as warnings, not
  refused; Claude reviews them.
- **Understanding and simplicity:** explain what happened, what changed, why it matters and how it works in
  simple, accurate English that a non-technical professional can follow without the original article. Use only the
  Step 05 `information_selection.prioritized` information; keep every `qualifications_kept` item.
- **Caption = Post Description:** always the full, detailed description of the news, written as a description
  (not a blog, not a short opinion or checklist): what happened, who and when, every key detail from the evidence
  (features, how it works, numbers, pricing, availability, audience), a brief factual line on why it matters,
  limitations and the source. Plain paragraphs and simple bullets; every detail attributed and backed by an
  approved claim (add claims in Step 05 when needed). See `references/writing-guidelines.md`.
- **Text posts are the exception:** a text post is a short news flash, the whole news in 2–4 lines and nothing
  else (`writing.text_post` in `config/content-preferences.yaml`; finalize refuses longer ones).
- **Separation:** caption (stands alone as the full description above), visual text (exact, short: the central message, essential statistics, comparisons, processes) and
  creative brief (how to communicate; no colours, pixel sizes, fonts or templates). The media never copies the
  caption; the two complement each other.
- **Briefs:** one per required asset, covering all of its text locations, with the Step 06 route
  and AI-imagery decision. Each brief carries `reader_takeaway`, `caption_only_information` and
  `excluded_information`, so it is a complete content brief (see the guide's table).
- **Information sufficiency (infographics):** the infographic's brief carries an `information_plan`
  (`references/visual-quality-standards.md`, sections 1–2): the `story_type`, the `central_message`, the seven
  questions (what, why, how, who, impact, action, evidence), each placed on the `visual`, in the `caption` or
  `omitted` with a reason, the `structure` (primary, secondary and supporting sections, each with its purpose, the
  visual that explains it and its text locations) and a `standalone_test`. Write the infographic's text from it.
  Plan for detail (standards section 4): at least three content sections under the headline, each with the
  numbers, names, dates and parts its approved claims hold, and labels for every part of each diagram. A plan of
  a headline plus one-word steps is too thin for an infographic.
  finalize refuses a plan that leaves what happened or why it matters off the image, points at text the asset does
  not have, leaves any text outside the structure, or has no primary section with the headline. Other assets set
  `information_plan` to null. `image_content_brief` only when Step 06 approved AI imagery; no provider
  prompt.
- **Instructions follow the visual subtype** (Step 06 `creative_asset_subtype`), and each brief states
  `text_in_visual`:
  - Image posts are infographics only (editorial images, illustrations and announcement graphics are disabled in
    Step 06), so a still image's brief is always `structured`. `none` and `minimal` remain for textless video
    layers only.
  - `structured`: an infographic, technical diagram, data visualization or carousel page, with the labels and
    exact figures it needs. Infographics and carousels must be `structured`.

  finalize refuses a brief whose `text_in_visual` does not match the asset's text. Never put the news explanation,
  statistics or caption into an image whose subtype doesn't need them.
- **Brand assets:** every real logo, product image or screenshot in `required_brand_assets`;
  never an invented source URL; retrieval is Step 08. **News about a brand lists that brand's logo**
  (`asset_type: "logo"`); Step 08 must then use the authentic file (see the guide, "Brand assets").
- **CTA and hashtags:** no bait; hashtags per policy (default 0-3, zero allowed).
- **Fallback:** how the content adapts to the Step 06 fallback; `caption_revalidation_required`
  when the publishing format changes.
- **Self-review:** all twenty aspects, including the content understanding check (`why_it_matters_explained`,
  `non_technical_clarity`, `information_usefulness`, `reader_takeaway`); a failed aspect is refused. Rewrite
  confusing or overcomplicated content before finalize. Record only real revisions.

## Platform Constraints

Read from config with their source. Unknown limits are not guessed: they are listed in
`content.json` `outstanding_validation_requirements` for Steps 08-11. The 3000-character caption
limit comes from LinkedIn's legacy UGC Post API documentation and is unconfirmed for the current
Posts API (see [`references/linkedin-requirements.md`](../references/linkedin-requirements.md)).

## Available Tools and Scripts

| Script | Role |
|---|---|
| `scripts/generation/writing/execute_step07.py` | Entry point: prepare, finalize, reports |
| `scripts/generation/writing/content_validator.py` | Deterministic checks of Claude's drafts |

## Output Requirements

Step folder rule: `step-07/` holds only `summary.md` (outcome, the full caption, pages or scenes,
briefs, sources, self-review, warnings; read this first) and `data/`, which holds every other
output, log and `history/`. Paths written `step-07/<file>` in this document and inside the JSON
mean `step-07/data/<file>`. See [SKILL.md](../SKILL.md#step-folder-layout).

```text
runs/<run-id>/step-07/
├── summary.md
└── data/
    ├── writing_context.json         prepare: what Claude writes from
    ├── content_drafts.json          Claude's validated drafts
    ├── posts/<post-id>/
    │   ├── content.json             the record Step 08 consumes (identities, caption, all content)
    │   ├── caption.md               the caption exactly as it would be posted
    │   ├── claim_mapping.json       statement → claim → evidence → attribution, per location
    │   ├── content_review.json      the twenty-aspect self-review, revisions and residual issues
    │   ├── validation_report.json
    │   ├── visual_content.json      assets only: visual text, pages or scenes
    │   ├── creative_brief.json      assets only: one brief per asset
    │   ├── required_assets.json     assets only: assets, brand and source assets
    │   ├── carousel_content.json    document only
    │   └── video_script.json, storyboard.json, voiceover_script.txt, subtitle_content.json  (video only)
    ├── writing_report.json
    ├── validation_report.json
    ├── execution_state.json
    ├── execution.log
    └── history/                     earlier versions moved here by --rerun
```

`content.json` keeps `post_id`, `event_id`, `topic_id`, `strategy_id` and `format_decision_id`
unchanged, carries a `content_id`, `generation_status: content_written` and
`publishing_ready: false`. Step 07 writes nothing to Google Sheets and never marks a post
published or ready to publish.

## Output Schema

[`schemas/content.schema.json`](../schemas/content.schema.json): root `content.json`; `$defs`
include `content_drafts`, `draft`, `creative_brief`, `carousel`, `video`, `mapping_entry`,
`writing_context`, `writing_report`. Per-format conditions: text has no assets; image exactly one
visual and a brief; document a carousel; video a video; article
a resource and no brief.

## Validation Rules

finalize refuses the drafts unless:

- they match the schema and cover exactly the prepared posts with the right `format_decision_id`
  and publishing format;
- the caption fits the limit; the hook and CTA appear in it verbatim; hashtags fit the policy;
- every referenced claim is approved; mapped statements appear verbatim at their location with the
  claim's evidence and URLs, the required attribution and its words, and a limitation where needed;
- excluded claims appear nowhere;
- assets match the Step 06 required assets; carousel pages are numbered with a cover, within the
  page range or explained; video duration, pace, subtitles and footage rules hold; article URLs
  are evidence URLs;
- each asset has one brief covering exactly its text, with the Step 06 route and AI-imagery
  decision; no colours, pixel sizes or fonts; no fabricated authentic assets; brand assets listed;
- the fallback matches Step 06; every review aspect passed; a partial history is acknowledged;
- the topic's `use_by` has not passed.

After writing, it checks the schema, unchanged identities and format, preserved attributions,
limitations and exclusions, that `caption.md` matches `content.json`, and that Steps 02-06 are
byte-for-byte unchanged.

## Error Handling

| Situation | Result |
|---|---|
| Step 06 or the Step 05 strategy missing, failed or inconsistent | `blocked` (exit 2) |
| No selected format, or its topic expired | `no_work` (exit 0) |
| Drafts refused | `failed` (exit 1), nothing written |
| Earlier steps changed after prepare | `blocked`; rerun prepare |
| Every draft blocked | `no_content_written` (exit 0) |
| Existing output | refused without `--rerun`; with it, moved to `history/` |

## Completion Criteria

`validation_report.json` passed, outcome `success` or `success_with_warnings`, and Claude's
semantic review is done. Stop and present the content and creative briefs for review before
Step 08.

## Handoff to Step 08

Step 08 reads `content.json`, `visual_content.json` (or `carousel_content.json` / the video files),
`creative_brief.json` and `required_assets.json`. It renders the exact text, designs each asset
from scratch along the brief, retrieves authentic brand assets only from official sources, and
writes any image-provider prompt itself.

## Next Step

[Step 08 — Asset Generation](08-asset-generation.md)
