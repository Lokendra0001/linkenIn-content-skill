# Step 04 — Topic Selection

Evaluate, score, rank and select the most valuable topics.

**Execution scope:** Run level — executes once per run.

## Objective

From the verified Step 03 topics, choose the few that give the configured creator's audience real
value and strengthen the creator's brand. This is a content strategist's decision, not a
popularity ranking:

- **Substance decides the score.** Weigh what actually happened, who benefits and whether the
  creator can add genuine insight. A famous company name earns nothing by itself.
- **Verification is a gate, not a score.** Verification confidence says how well a topic is
  evidenced. It says nothing about how useful the topic is.

Claude makes every judgment: criterion scores and their justifications, audience value, brand
suitability, originality, duplicates, the content opportunity and the final combination. Scripts
do the deterministic work: eligibility gates, history lookup, range checks, arithmetic,
thresholds, limits, ranking, traceability, outputs and the report.

The run-local path makes no network requests and calls no LLM APIs. The separate daily
persistence path accesses the configured storage provider; see `references/persistent-storage.md`.
The daily path is experimental until its cross-run research and verification integration and
complete multi-day validation are finished. Do not use it for production generation yet.

## Required Inputs

- `runs/<id>/step-03/verified_topics.json` and `validation_report.json`. Validation must have
  passed. Both are read only, and their hashes, with Step 02's, are checked again at finalize.
- `config/scoring-rules.yaml`: criteria, `max_score` per criterion, threshold bands,
  `minimum_selection_score`, hard rejections.
- `config/creator-profile.yaml`: identity, verified expertise, niche, audience, positioning,
  content categories and authenticity rules.
- `config/content-preferences.yaml`: value requirements, content mix, writing restrictions,
  `generation.max_posts_per_run`, `allow_fewer_posts`, `allow_skip_run`.
- `config/publishing-capacity.yaml`: publishing frequency and windows (capacity only; n8n
  assigns publishing times).
- `config/research-sources.yaml`: the freshness classes.
- `references/topic-selection-guidelines.md`: read it before evaluating.

Missing or invalid configuration blocks the step (exit 2) with the reason. Values are never
invented.

## Dependencies

Step 01 (config review) and Step 03 (finalized with a passing validation).

## Execution Instructions

For daily execution, use the separate persistent path in
[`references/persistent-storage.md`](../references/persistent-storage.md): load the backlog,
queue and published history; review the combined pool; and finalize only after checking the
available slot. Never use run-local selection output as proof of a persistent reservation.
The run-local commands below remain available for standalone analysis.

Run from the skill root. A normal run uses the persistent script. It keeps the state in the local store (Topic Backlog, Execution Logs, Rejected and Archived; duplicates checked against the publishing queue and published history), reads Uploaded from the Google Sheets Content tab before `prepare`, and updates the tab after `finalize`:
`.venv/bin/python scripts/selection/execute_daily.py <phase> --run-id <id>`.
`scripts/selection/execute_step04.py` takes the same phases but never touches Sheets. Use it only for tests or an explicit offline analysis.

1. **prepare** (script). This:
   - checks every Step 03 topic against the eligibility gates below;
   - recomputes freshness at the current time;
   - inspects local content history and flags duplicates and same-run related topics;
   - writes `selection_context.json`, `eligible_topics.json` and `execution_state.json`.
2. **Evaluate** (Claude). Read `selection_context.json`, `eligible_topics.json` and the
   guidelines. For each eligible topic, open its Step 03 evidence file when the claims or
   limitations need context. Write one evaluation per eligible topic that matches
   `#/$defs/selection_evaluations` in `schemas/topic.schema.json` (fields below). Evaluate each
   topic on its own first; choose the combination afterwards.
3. **finalize** (script):
   `finalize --run-id <id> --evaluations <file.json>`. This validates the evaluations; if any
   check fails, the evaluations are refused, nothing is written and every error is listed. Fix
   the evaluations and run it again. Once they pass, it calculates totals and bands, ranks the
   topics and builds the claims handoff from Step 03 records. It then writes the outputs, the
   report and the validation report.
4. **Semantic review** (Claude). Reread `ranked_topics.json` and `selected_topics.json` as an
   editor. Check that the scores match the justifications, the selection is the strongest
   distinct set, and every handoff says only what the evidence supports. If not, correct the
   evaluations and run `finalize --rerun`.

## Eligibility Requirements (prepare, deterministic)

A topic is evaluated only if **all** of these hold. Otherwise it is `ineligible`, with reasons:

- `verification_status` is `verified` or `verified_with_corrections`. `partially_verified`
  is excluded because no review policy permits it.
- `eligible_for_topic_selection` is true.
- At least one central claim is `supported`, and no central claim is unverified or
  contradicted.
- Every supported or partially supported claim cites evidence present in its Step 03
  evidence file.
- Freshness, recomputed now from the event date and its class, is `current` or `evergreen`.
- The topic has a title and an event summary.

A non-central unverified claim does not make a topic ineligible. It is excluded from the handoff
automatically.

## Topic Evaluation (Claude)

For each eligible topic, answer:

- What actually happened?
- Why does it matter?
- Who benefits: which of the configured audiences, and how?
- How close is it to the creator's verified expertise and positioning?
- Does it teach or enable something?
- Is there room for an original, honest perspective?
- Will it still matter at the next publishing opportunity? See `publishing.upcoming_windows`.
- Does it strengthen or weaken the creator's brand?

Base every answer on the claims and limitations, never on the headline. Never invent experiences
or opinions for the creator: `authenticity.creator_supplied_*` lists are the only source.

## Scoring Methodology

Score every criterion in `scoring.criteria` from 0 to its `max_score`. Give a justification of at
least 20 characters that explains the number. The script calculates the total and the band; never
write a total yourself. Use the configured criteria, which are currently:

| Criterion | What earns points |
|---|---|
| niche_relevance | Fit with verified expertise, niche and positioning, not general popularity. |
| audience_value | The configured audience learns, decides or acts better because of it. |
| freshness | Relevance at the expected publishing time, judged by content class. Evergreen education is not penalised for not being news. |
| engagement_potential | An editorial estimate of meaningful discussion, saves and shares. Never claim to know performance, and never reward fear or controversy. |
| educational_value | Actionable knowledge, technical explanation or real business implications. |
| source_reliability | Step 03 evidence quality: tiers, independent origins, confidence and limitations. A topic verified with one medium-confidence rewrite is not a 10. |
| originality_potential | Room for interpretation beyond restating the source, without fabricated experience. |

The config is authoritative. If its criteria differ from this table, follow the config and
mention the difference in the report.

## Brand Suitability Rules

Set `brand_risks.level` (`none`, `low`, `medium`, `high`, `unacceptable`) with factors and notes.
Apply extra scrutiny to:

- political controversy;
- personal allegations;
- unresolved legal matters;
- rumours;
- company controversies;
- speculative financial claims;
- overstated AI capability claims;
- confidential information.

The scripts enforce:

- `high` or `unacceptable` cannot be `selected`;
- `unacceptable` must be `rejected_brand_risk`;
- `rejected_brand_risk` needs `medium` or above, with factors;
- a topic with `review_flags` (allegation, prediction, opinion, legal, policy, financial) cannot
  be rated `none`.

A verified topic can still be wrong for the brand. Never use an allegation as engagement bait.

## Content Opportunity

Write one or two sentences, for example:

- explain an announcement;
- discuss business implications;
- teach a concept;
- highlight a tool;
- compare technologies;
- draw a startup lesson;
- explain a limitation.

Do not write the strategy, the post, or the format: those belong to Steps 05–07.

## Historical Duplicate Prevention

`prepare` reads history sources (`scripts/selection/history_checker.py`):

- **`local_runs`:** earlier runs' Step 04 selections (`selected`) and Step 03 verified topics
  (`discovered`). A discovery is **not** a publication.
- **`google_sheets`:** reports `unavailable` until Step 10 (Final Export) exists. It never connects. Scheduled
  and published history therefore cannot be checked yet, and the report says so.

Each eligible topic gets a `history.signal` and the matching records:

| Signal | Meaning |
|---|---|
| `covered_exact` | Shares a source URL with a selected, scheduled or published topic. |
| `covered_similar` | Has a similar title to one. |
| `discovered_before` | Matches only an earlier discovery. |
| `none` | No match. |

Event IDs are run-scoped, so cross-run matching uses URLs and titles.

Set `duplicate_assessment` yourself:

- **`not_duplicate`:** not allowed for `covered_exact`.
- **`duplicate`:** needs a history match or a `duplicate_of` pointing to another topic in this
  run. The topic cannot be selected or reserved.
- **`permitted_reuse`:** for a substantial new development or a genuinely different educational
  angle. Record the reason; it needs earlier coverage.

## Ranking and Selection Rules

- Bands come from `scoring.thresholds` and the minimum from `minimum_selection_score`:

  | Disposition | Score requirement |
  |---|---|
  | `selected` | At least the minimum |
  | `reserve` | Above the reject band |
  | `rejected_low_score` | Below the minimum |

- `ranked_topics.json` orders by total, then by each criterion from most to least heavily
  weighted, then by verification confidence, then by `event_id`. Nothing is random.
- Select **at most** `generation.max_posts_per_run`. Select fewer, or none, when fewer topics
  justify content. Do not fill capacity, and do not select every topic above the minimum.
- Choose the strongest **combination**: score, audience value, relevance, freshness, diversity,
  history, brand fit and originality.
- If you select a topic while a higher-ranked `reserve` topic also meets the minimum, you must
  give `override_reason`. The script records `passed_over`.
- Rejections:
  - `rejected_stale`: not relevant at the publishing opportunity (`relevant_at_publish: false`).
  - `rejected_insufficient_value`: genuine but not useful enough.
- A selected time-sensitive topic needs a future `use_by`.

## Content Diversity Rules

Category weights (`content_mix`, `content_categories`, `previous_selections_by_category`) are
long-term targets, not per-run quotas:

- Avoid selecting topics that say substantially the same thing. `related_topics` flags them, and
  finalize warns when two selected topics look related.
- Prefer balance between similarly strong topics.
- Never pick a weak topic to fill a category.
- Significant breaking news may override the mix.

## Supported Claims Handoff

For each selected topic, `handoff` lists:

- **`approved_claims`:** claim IDs. Each must be `supported`, or `partially_supported` with a
  `qualification`. At least one must be a supported central claim.
- **`required_attributions`:** one for every approved reported statement, company claim,
  prediction, opinion or allegation, naming who said it.
- **`factual_limitations`** and **`context_qualifications`:** for research findings, state the
  publication status (preprint, peer review). For pre-release software, state the release
  classification (RC, beta).
- **`excluded_claims`:** anything else that must not be used.

The script copies claim text, evidence, URLs and Step 03 corrections and limitations. It adds
every unverified, contradicted or unapproved partial claim, and every corrected original
headline, to `excluded_claims`, and sets `authoritative_title` to the Step 03 normalized title.
Later steps use only this handoff as their factual basis.

## Available Tools and Scripts

| Script | Role |
|---|---|
| `scripts/selection/execute_step04.py` | `prepare` and `finalize` entry point, reruns, report |
| `eligibility_validator.py` | Eligibility gates and brand-review flags |
| `history_checker.py` | History sources, duplicate signals, related topics |
| `topic_scorer.py` | Score ranges, totals, bands |
| `topic_ranker.py` | Deterministic ranking and the override rule |
| `evaluation_validator.py` | Checks Claude's evaluations; builds records and handoffs |
| `result_validator.py` | Output validation and the selection report |
| `scripts/research/config_loader.py` | `build_selection_context`: config loading and validation |

## Output Requirements

Written to `runs/<id>/step-04/data/`, with `step-04/summary.md` at the root:

Step folder rule: `step-04/` holds only `summary.md` (outcome, key results, warnings, file index; read this first) and `data/`, which holds every other output, log and `history/`. Paths written `step-04/<file>` in this document and inside the JSON mean `step-04/data/<file>`. See [SKILL.md](../SKILL.md#step-folder-layout).

| File | Content |
|---|---|
| `selection_context.json` | Creator, scoring policy, limits, publishing capacity, history coverage |
| `eligible_topics.json` | Eligible topic views, with claims, flags, history and related topics, plus ineligible topics with reasons |
| `topic_evaluations.json` | The accepted evaluations |
| `topic_scores.json` | Breakdown, justifications, total and band per topic |
| `ranked_topics.json` | Every evaluated topic in rank order, with the tie-break rule |
| `selected_topics.json` | **Only** the final selected topics, with post IDs and handoffs. This is Step 05's input. |
| `reserve_topics.json` | Suitable topics held back |
| `rejected_topics.json` | `rejected_*` and `ineligible` topics |
| `selection_report.json` | Measured counts, score distribution, history coverage, reasoning, warnings, charges (always $0), outcome |
| `validation_report.json` | Every check |
| `execution.log` | JSON-lines log |
| `execution_state.json` | Hashes, eligibility, history and phase timings |

Every input topic has exactly one disposition: `selected`, `reserve`, `rejected_low_score`,
`rejected_duplicate`, `rejected_brand_risk`, `rejected_insufficient_value`, `rejected_stale` or
`ineligible`.

## Output Schema

[`schemas/topic.schema.json`](../schemas/topic.schema.json): the root validates
`selected_topics.json`; `$defs` hold the evaluation input and every other output.

## Validation Rules

Finalize refuses evaluations that break any of these:

- every eligible topic is evaluated exactly once, and no ineligible topic is evaluated;
- categories are configured;
- scores are in range, with justifications;
- thresholds and the post limit are respected;
- duplicates, brand risk and staleness are handled consistently;
- overrides are documented;
- approved claims are supported and traceable, with attributions and preserved release or
  publication status;
- a selected time-sensitive topic has a future `use_by`.

The output checks then confirm:

- every topic has one disposition;
- `selected_topics.json` contains only selected topics, within the limit;
- no unsupported claim is handed off;
- history limitations are recorded;
- every file matches its schema;
- Step 02 and Step 03 files are unchanged.

Passing checks do not prove good judgment; the semantic review in step 4 above is required.

## Failure Handling

| Outcome | When | Exit |
|---|---|---|
| `success` | Topics selected, no warnings | 0 |
| `success_with_warnings` | Topics selected with warnings. Currently always, because publishing history is unavailable. | 0 |
| `no_suitable_topics` | A valid run selected nothing. Report it; never invent opportunities. | 0 |
| `failed` | Evaluations refused (nothing written), or an output check failed | 1 |
| `blocked` | Config invalid, Step 03 missing or failed, Step 02 or Step 03 changed since prepare, or prepare not run | 2 |

- **Reruns.** `prepare --rerun` archives every earlier Step 04 output to
  `step-04/history/prepare-<ts>/`. `finalize --rerun` archives finalize outputs to
  `step-04/history/finalize-<ts>/`. Earlier steps are never modified.

## Completion Criteria

- `validation_report.json` passed, and the outcome is `success`, `success_with_warnings` or
  `no_suitable_topics`.
- The semantic review is done.
- Report to the user:
  - the outcome, counts and score distribution;
  - a ranking table of every evaluated topic (rank, title, category, total, confidence, status,
    reason);
  - for each selected topic: why it was chosen, its relevance, audience value, why it beat the
    alternatives, the content opportunity and its factual limitations;
  - history limitations, warnings, duration and charges ($0).

Then stop for review.

## Next Step

[Step 05 — Content Strategy](05-content-strategy.md) reads `selected_topics.json`. Each selected
topic becomes `posts/<post-id>/`. Its `supported_claims`, `required_attributions`,
`factual_limitations` and `excluded_claims` are the only factual basis for later steps.
