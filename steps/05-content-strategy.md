# Step 05 — Content Strategy

Turn the selected, verified topic into an evidence-bound, creator-aligned content strategy: what
to communicate, to whom, why, from which angle, in what structure, and which facts may and may not
be used.

**Execution scope:** Post level. One strategy per topic reserved for generation, under
`step-05/posts/<post-id>/`. Under the default configuration that is one topic per day.

## Objective

Give Step 06 (format) and Step 07 (writing) a clear plan: objective, audience, angle, primary and
supporting messages, takeaway, structure, hook and CTA directions, tone, depth, visual
opportunities, and a claim policy that authorizes only verified facts. Step 05 never writes the
post, chooses the format, or generates assets.

Claude makes every judgment: topic understanding, audience, objective, angles, originality,
messages, structure, hook, CTA, tone and risk. Scripts load inputs, check identities, freshness,
evidence and claim references, validate schemas, write outputs and report. No LLM API is called.

## Required Inputs

- `runs/<id>/step-04/selected_topics.json` and `validation_report.json` (passed). Read only.
- `step-04/topic_reservations.json` when Step 04 ran on the persistent backlog (daily path).
- The Step 03 record and evidence file of each processed topic. Read only.
- `config/creator-profile.yaml`, `config/content-preferences.yaml`,
  `config/publishing-capacity.yaml` (`frequency.default_posts_per_day` × `days_per_run` = posts per run), `config/persistence-rules.yaml`
  (`creator_id`), `config/research-sources.yaml` (freshness classes, verification budgets).
- `references/content-strategy-guidelines.md`: read it before writing decisions.

## Dependencies

Step 01 (config review) and Step 04 (finalized with a passing validation).

## Execution Instructions

Run from the skill root:
`.venv/bin/python scripts/generation/strategy/execute_step05.py <phase> --run-id <id>`.

1. **prepare** (script). This:
   - orders selected topics by `selection_priority` and processes at most
     the posts per run (`default_posts_per_day` × `days_per_run`) of them; the rest are recorded as deferred;
   - with a persistent backlog, processes only topics with an active reservation
     (`status: selected`, not expired);
   - recomputes freshness and checks `use_by`; expired topics are skipped, never planned;
   - resolves the stable `topic_id` (persistent backlog, or derived with the backlog's identity
     rule and labelled `derived_run_local`);
   - collects local Step 05 history (earlier strategies) and, from the state store, what was actually exported or
     published and any real performance (`history.exported_content`, `history.performance`); records what it
     could not check. Avoid repeating angles, structures and topic coverage; performance is a tie-breaker only;
   - writes `strategy_context.json` and `execution_state.json`. With nothing to process the
     outcome is `no_work` and the step ends successfully.

   For a historical replay pass `--as-of <ISO time with offset>`: freshness is evaluated at that
   time and live eligibility is reported separately.
2. **Plan** (Claude). Read `strategy_context.json`, the guidelines and, where needed, the Step 03
   evidence documents. Decide each post's strategy (fields below).
3. **collect** (script, optional). When the chosen angle needs a fact the evidence does not
   contain, request at most four authoritative URLs per post:
   `collect --run-id <id> --requests <requests.json>` (`#/$defs/evidence_requests`). Pages are
   fetched through the Step 03 evidence collector, its free providers and budgets, into
   `step-05/evidence/<post-id>.json`.
4. **finalize** (script): `finalize --run-id <id> --decisions <decisions.json>`
   (`#/$defs/strategy_decisions`). Every check must pass or nothing is written and every error is
   listed. It then builds the claim policy and writes all artifacts and reports.
5. **Semantic review** (Claude). Reread `content_strategy.json` as an editor; correct the decisions
   and run `finalize --rerun` if anything overstates the evidence or reads as a paraphrase.

## Decision Fields (Claude)

| Field | Content |
|---|---|
| `topic_analysis` | What happened, what changed, why it matters, underlying significance, who is affected, how it works, benefits and limitations, value for the audience, why read this, what is not known. Understand the news; never just summarise it. |
| `information_selection` | `prioritized` information, `removed` information with reasons, and `qualifications_kept` (never dropped). Chosen by usefulness to the reader, not by presence in the article. |
| `primary_objective`, `secondary_objective` | Objective and rationale; secondary may be null |
| `primary_audience`, `secondary_audience` | Configured segments, problem, knowledge level, why it matters, useful outcome |
| `audience_focus_note` | Who the post deliberately does not serve |
| `candidate_angles` | ≥ 3 different approaches, each rated 1-5 on eight criteria, with needed claims, gaps, risks |
| `selected_angle_id`, `angle_selection_reason` | The chosen angle and why it beats the others |
| `originality_strategy` | Value added beyond the source; how it stays honest without creator experiences |
| `primary_message`, `supporting_messages` (≤ 4), `audience_takeaway`, `practical_implications`, `desired_response` | The focused message |
| `content_structure` | Structure, rationale and sections; every point has a statement type and claim IDs |
| `hook_strategy`, `cta_strategy` | Directions only; the CTA is optional |
| `tone_direction`, `technical_complexity`, `content_depth` | Observations for Steps 06 and 07 |
| `visual_opportunities` | Information that could be shown visually; no format or design |
| `claim_usage` | Additional claims (quoted evidence), extra exclusions, how evidence gaps were resolved |
| `brand_risks`, `history_assessment` | Risks with mitigations; what history could and could not be checked |

A `blocked` strategy needs only `post_id`, `event_id`, `strategy_status` and `blocked_reason`.

## Decision-Making Rules

- Base everything on the handoff claims and evidence, never on the headline. Research further (`collect`) when the
  article does not explain what changed, how it works or its limitations.
- Plan for technical and non-technical readers: simple language, explained terms, examples and analogies, how it
  works, not just features. Choose the storytelling shape that fits (`content_structure.structure`, see the
  guidelines); none is a template.
- `verified_fact` points cite approved claim IDs. Other statement types are the creator's framing
  and must read as such.
- Excluded, unverified and contradicted claims are never used, rephrased or hinted at.
- No creator experiences, clients, results or opinions unless supplied in config.
- No sensational, fear-based, promotional or engagement-bait directions.
- High brand risk is never `ready`; if no responsible angle exists, block the strategy.

## Available Tools and Scripts

| Script | Role |
|---|---|
| `scripts/generation/strategy/execute_step05.py` | Entry point: prepare, collect, finalize, reports |
| `scripts/generation/strategy/claim_policy.py` | Approved and excluded claims, excerpt verification for additional claims |
| `scripts/generation/strategy/decision_validator.py` | Deterministic checks of Claude's decisions |

## Output Requirements

Step folder rule: `step-05/` holds only `summary.md` (outcome, key results, warnings, file index; read this first) and `data/`, which holds every other output, log and `history/`. Paths written `step-05/<file>` in this document and inside the JSON mean `step-05/data/<file>`. See [SKILL.md](../SKILL.md#step-folder-layout).

```text
runs/<run-id>/step-05/
├── summary.md                   read this first: outcome, key results, warnings, files
└── data/
    ├── strategy_context.json        prepare: what Claude plans from
    ├── strategy_decisions.json      Claude's validated decisions
    ├── evidence/<post-id>.json      only when collect ran
    ├── posts/<post-id>/
    │   ├── topic_analysis.json
    │   ├── audience_analysis.json
    │   ├── angle_evaluation.json
    │   ├── claim_policy.json        every approved and excluded claim, attributions, limitations
    │   ├── content_strategy.json    the record Steps 06 and 07 consume
    │   └── validation_report.json
    ├── strategy_report.json
    ├── validation_report.json
    ├── execution_state.json
    ├── execution.log
    └── history/                     earlier versions moved here by --rerun
```

`content_strategy.json` keeps `post_id`, `event_id` and `topic_id` from Step 04 unchanged, and
records the persistence reference (topic ID source, source run, reservation). Step 05 writes
nothing to Google Sheets, never marks a topic published and never touches the publishing queue.

## Output Schema

[`schemas/strategy.schema.json`](../schemas/strategy.schema.json): root `content_strategy`;
`$defs` `strategy_decisions`, `evidence_requests`, `claim_policy`, `strategy_context`,
`strategy_report`.

## Validation Rules

finalize refuses the decisions unless:

- they match the schema and cover exactly the prepared posts;
- ready strategies have every field, configured audience segments, ≥ 3 distinct angles and a
  selected angle that is one of them;
- every referenced claim is approved; no excluded claim is used; every `verified_fact` cites one;
- additional claims quote usable evidence verbatim, are attributed, do not overlap exclusions,
  and are used;
- evidence gaps of the selected angle are resolved;
- there is no first-person experience (none supplied) and no promotional or bait direction;
- brand risk is not high and every risk factor has a mitigation;
- a partial or unavailable history is acknowledged;
- in live mode, the topic is still fresh at finalize.

After writing, it checks schema validity, unchanged identities, preserved attributions and
limitations, and that Steps 02-04 are byte-for-byte unchanged.

## Failure Handling

| Situation | Result |
|---|---|
| Step 04 missing, failed or invalid; a non-selected topic in the selection | `blocked` (exit 2) |
| No selected or reserved topic, or all expired | `no_work` (exit 0) |
| Decisions refused | `failed` (exit 1), nothing written |
| Earlier steps changed after prepare | `blocked`; rerun prepare |
| Every strategy blocked | `no_ready_strategy` (exit 0) |
| Existing output | refused without `--rerun`; with it, moved to `history/` |

## Completion Criteria

`validation_report.json` passed, outcome `success` or `success_with_warnings`, and Claude's
semantic review is done. Stop and present the strategy for review before Step 06.

## Next Step

[Step 06 — Format Selection](06-format-selection.md)
