# Step 06 — Format Selection

Choose the most effective LinkedIn format for the Step 05 content strategy: one publishing format,
one creative asset subtype, the assets later steps must produce, and a feasible fallback.

**Execution scope:** Post level. Only the post(s) with a `ready` Step 05 strategy, under
`step-06/posts/<post-id>/`. Under the default configuration that is three posts per run (one a day for three days).

## Objective

Maximise audience understanding, communication effectiveness, practical value, visual clarity,
accessibility, production feasibility and factual accuracy. A format is chosen because it improves
how the audience takes in this strategy, never because it looks attractive or is common.

Claude makes every judgment: strategy understanding, content density, visual necessity, format
scores, selection, asset requirements, production approach and fallback. Scripts load inputs,
inspect capabilities, check ranges, mappings, feasibility, claims and identities, add the totals,
write outputs and report. No LLM, generation API or network request is used.

## Required Inputs

- `runs/<id>/step-05/strategy_report.json`, `validation_report.json` (passed) and
  `posts/<post-id>/content_strategy.json`. Read only.
- `config/format-selection.yaml`: formats, publishing formats, asset subtypes and their production
  routes, scoring criteria, generation capabilities, production policy, creative freedom.
- `config/publishing-capacity.yaml` (`frequency.default_posts_per_day` × `days_per_run` = posts per run),
  `config/persistence-rules.yaml`.
- `references/format-selection-guide.md`: read it before writing decisions.

## Dependencies

Step 05 finalized with a passing validation. If it is missing or failed, Step 06 is `blocked`;
never invent a strategy.

## Supported Formats

`text_post`, `infographic`, `document_carousel`, `video`, `article_link`. Each maps to LinkedIn
publishing formats (`text`, `image`, `document`, `video`, `article`) and to creative asset subtypes.
See the guide for the table.

**Image posts are infographics only.** `single_image` (editorial images, illustrations, realistic or
product images, announcement graphics) and `multi_image` are disabled in `config/format-selection.yaml`
(user's decision, 2026-12-02): a decorative picture does not carry the news. Do not evaluate or select them.

## Execution Instructions

Run from the skill root:
`.venv/bin/python scripts/generation/format/execute_step06.py <phase> --run-id <id>`.

1. **prepare** (script):
   - loads and validates the Step 05 strategies;
   - takes `ready` strategies up to the posts per run (`default_posts_per_day` × `days_per_run`); skips blocked strategies and topics
     past `use_by`;
   - inspects generation capabilities (local tools found, credentials set or not, never their
     values; no provider is called) and derives which subtypes can be produced;
   - collects local Step 06 history;
   - writes `format_context.json` and `execution_state.json`.
   With nothing to process the outcome is `no_work`.
2. **Decide** (Claude). Read `format_context.json`, the guide and the strategy file. Write the
   decisions (`#/$defs/format_decisions`), one per prepared post.
3. **finalize** (script): `finalize --run-id <id> --decisions <decisions.json>`. Every check must
   pass or nothing is written and every error is listed. It computes totals and ranks and writes
   all artifacts and reports.
4. **Semantic review** (Claude). Reread `format_decision.json` as an editor; correct the decisions
   and run `finalize --rerun` if the format does not truly serve the strategy.

## Format Decision Methodology

Follow the guide: strategy understanding, content density, visual necessity, evaluation of every
enabled format against `scoring.criteria` (communication 25, audience 15, structure 15, visual or
multimedia value 15, production feasibility 15, factual clarity 10, originality and diversity 5),
feasibility, selection of the highest-scoring feasible format, requirements, fallback.

**The format follows the news; it varies from post to post.** Choose the simplest format that communicates the
information well: text for opinions, insights, business news and simple announcements; a short kinetic video for a
launch with a real logo and headline numbers, or for a workflow whose movement is the point; an infographic for
statistics, comparisons, timelines, architectures and processes; a carousel for detailed, multi-concept
explanations; an article link for a resource the reader should open. The mapping is in the guide ("Choosing the
format"). `selection_reason` says why this format beats a simpler one.

**Subtype.** `subtype_reason` (required) explains why the subtype suits this post; each subtype's `purpose` is in
`format_context.json`. When the news is about a brand, list its logo in `required_source_assets` (authentic, from
the brand); Step 08 retrieves the real file and never has it drawn.

**Format mix of a run (`format_mix`).** Every run makes 3 new posts, and a full run has **exactly one video** (HyperFrames
motion design, given to the story where motion helps most: a launch with a real logo and headline numbers, a workflow, a
data story) and **at most two infographics**; the remaining post is whatever fits its news (text, carousel, link). To meet
the mix a post may take a format that is not its top total, only with `mix_reason` and a total of at least
`minimum_selection_score`. Decide the three posts together: first which story gets the video, then the others.

**Guards against defaulting to one format** (finalize refuses, `format_bias` in `config/format-selection.yaml`):
- an `infographic` or `document_carousel` needs real structure: at least one of `relationships`, `diagram_clarity`,
  `numeric_comparison`, `timeline` or `multiple_stages` must apply in `visual_necessity`;
- posts of one run use different formats (`max_same_format_per_run: 1`) unless `repeat_format_reason` explains;
  the mix overrides this for infographics (up to two) and fixes video at exactly one;
- when the last two posts used the same format, choosing it again needs `repeat_format_reason`;
- every eligible evaluation needs at least `min_distinct_score_notes` different notes: say something about this
  format and this story for each criterion, never one stock line;
- format totals identical to an earlier run's, or to another post's in this run, are refused. Score every format
  afresh from this strategy.

Score honestly by the criteria notes: a single central message is fully served by a text post (high
`structure_compatibility`), and facts carried by the caption count fully for `factual_clarity`. `visual_value` is
real only when the visual teaches or shows something the caption cannot.

## Production Feasibility and Capabilities

| Capability status | Meaning |
|---|---|
| `available` | local requirement detected (not test-rendered) |
| `configured_unverified` | hosted credentials present, never called; quota unknown |
| `not_configured` / `disabled` / `unknown` | not usable |
| `blocked_by_policy` | paid; `production_policy.allow_paid_providers` is false |

A subtype is producible when one of its `production_routes` has only usable capabilities. Step 08 generates every
image and page through Codex ImageGen, so generated image and document subtypes list `codex_imagegen` as their first
route. Video subtypes (`kinetic_news_brief`, `motion_graphics_explainer`, `animated_workflow`,
`animated_data_story`) use `hyperframes_render`: motion design coded in HyperFrames, available when `npx` and
`ffmpeg` are found (Step 08 section 4a). `codex_imagegen` is `available` when Node and the codex-imagegen plugin are found (Step 08 `check` verifies the sign-in). A
primary route that is only `unverified` needs a fallback that is `available`. Installing or
integrating providers is outside this step.

## Factual Restrictions

Assets may show only approved claims of the strategy; excluded claims never appear. Timelines cite
a claim per dated item, charts cite a claim containing each value, article links use an approved
evidence URL. No fabricated logos, screenshots, official photos, benchmarks or statistics; AI
imagery is never presented as documentation. Attributions, limitations and exclusions are carried
unchanged from Step 05.

## Format Diversity

`history.recent_formats` (earlier runs) and `history.exported_content` (what Step 10 actually exported or n8n
published) show recent formats. Diversity is a secondary preference only. `history.performance` compares formats
only when enough real measurements exist; treat it as a tie-breaker, never as a reason to pick a format that
communicates worse.

## Fallback Policy

Every format that needs assets has a fallback: another eligible format or subtype, scoring at
least `minimum_selection_score`, with an available route, serving the same objective, with the
conditions that activate it. If no feasible format is responsible, block the decision.

## Available Tools and Scripts

| Script | Role |
|---|---|
| `scripts/generation/format/execute_step06.py` | Entry point: prepare, finalize, reports |
| `scripts/generation/format/format_config.py` | Loads and validates `format-selection.yaml` |
| `scripts/generation/format/capability_checker.py` | Local capability detection and subtype feasibility |
| `scripts/generation/format/result_validator.py` | Deterministic checks of Claude's decisions |

## Output Requirements

Step folder rule: `step-06/` holds only `summary.md` (outcome, key results, warnings, file index; read this first) and `data/`, which holds every other output, log and `history/`. Paths written `step-06/<file>` in this document and inside the JSON mean `step-06/data/<file>`. See [SKILL.md](../SKILL.md#step-folder-layout).

```text
runs/<run-id>/step-06/
├── summary.md                   read this first: outcome, key results, warnings, files
└── data/
    ├── format_context.json          prepare: what Claude decides from
    ├── format_decisions.json        Claude's validated decisions
    ├── posts/<post-id>/
    │   ├── format_evaluation.json   density, visual necessity, scores, totals, ranking, rejections
    │   ├── capability_assessment.json  capability statuses, subtype feasibility, chosen routes
    │   ├── asset_requirements.json  assets, source assets, counts, claims, accessibility (Step 08)
    │   ├── format_decision.json     the record Steps 07 and 08 consume
    │   └── validation_report.json
    ├── format_selection_report.json
    ├── validation_report.json
    ├── execution_state.json
    ├── execution.log
    └── history/                     earlier versions moved here by --rerun
```

`format_decision.json` keeps `post_id`, `event_id`, `topic_id` and `strategy_id` unchanged and
carries the persistence reference. The format becomes part of the post's generation state in the
run directory; Step 06 writes nothing to Google Sheets, never touches the publishing queue and
never marks a topic published.

## Output Schema

[`schemas/format.schema.json`](../schemas/format.schema.json): root `format_decision`; `$defs`
`format_decisions`, `format_context`, `format_selection_report`.

## Validation Rules

finalize refuses the decisions unless:

- they match the schema and cover exactly the prepared posts with the right `strategy_id`;
- every enabled format is evaluated once, no unknown format appears, eligible formats score every
  criterion within range, and every alternative has a rejection reason;
- the selected format, publishing format and subtype map onto each other in the config;
- the selected format is the highest-scoring feasible one and reaches the minimum;
- the generation route is a configured route for the subtype and usable under the free-first policy;
- format-specific fields are present; asset counts fit the publishing format; duration only for
  video, page count only for documents;
- every referenced claim is approved, none is excluded; chart, timeline and link rules hold;
- synthetic imagery is declared and never fakes a logo, screenshot or official photo;
- no colours, pixel sizes or typography are prescribed;
- the fallback is valid and available; a partial history is acknowledged;
- the topic's `use_by` has not passed.

After writing, it checks the schema, unchanged identities, preserved attributions, limitations and
exclusions, and that Steps 02-05 are byte-for-byte unchanged.

## Error Handling

| Situation | Result |
|---|---|
| Step 05 missing, failed or invalid | `blocked` (exit 2) |
| No ready strategy, or its topic expired | `no_work` (exit 0) |
| Decisions refused | `failed` (exit 1), nothing written |
| Earlier steps changed after prepare | `blocked`; rerun prepare |
| Every decision blocked | `no_format_selected` (exit 0) |
| Existing output | refused without `--rerun`; with it, moved to `history/` |

## Completion Criteria

`validation_report.json` passed, outcome `success` or `success_with_warnings`, and Claude's
semantic review is done. Stop and present the format decision for review before Step 07.

## Handoff to Steps 07 and 08

- **Step 07 (writing)** reads the publishing format, `content_structure_requirements`, the
  approved claims, attributions and limitations: the caption carries the message the asset does
  not, and never repeats an asset verbatim.
- **Step 08 (assets)** reads `asset_requirements.json`: assets, source assets, counts, claims,
  accessibility, generation route and fallback. It designs each asset from scratch.

## Next Step

[Step 07 — Content Writing](07-content-writing.md)
