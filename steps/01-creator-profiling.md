# Step 01 — Creator Profiling

Understand the creator's identity, expertise, audience, interests and preferences.

**Execution scope:** Run level — executes once per run.

**Script:** `scripts/profiling/execute_step01.py` loads the configuration through
`scripts/research/config_loader.py` (the same loader Step 02 uses), runs every validation rule below and writes
`step-01/data/creator_context.json`.

## Objective

Build an accurate understanding of who the content is for and how the creator may be
represented. Every later step relies on it:

- Step 02 uses the niche, interests and categories to plan research.
- Step 04 uses the category weights.
- Steps 05 and 07 use the voice, audience and positioning.
- Step 09 uses the authenticity rules.

The most important outcome is a clear line between what the creator **is** (verified expertise)
and what the creator **writes about** (research interests).

## Required Inputs

| File | Provides |
|---|---|
| `config/creator-profile.yaml` | Identity, companies, verified expertise, niche, content categories and weights, research interests, target audience, positioning, brand objectives, authenticity rules |
| `config/content-preferences.yaml` | Language, voice, value requirements, content mix, writing restrictions, posts per run, quality gates |
| `config/research-sources.yaml` | Source tiers, freshness windows, providers, limits (read here for consistency only; applied in Step 02) |
| `config/publishing-capacity.yaml` | Timezone (used for every date and freshness calculation) |

## Dependencies

None (first step).

## Execution Instructions

1. Create the run (or use the one you were given) and check the configuration:
   ```bash
   .venv/bin/python scripts/profiling/execute_step01.py --new-run      # or --run-id <id>
   ```
   It prints the run ID, the outcome and the `config_fingerprint` (which identifies exactly which configuration
   this run uses), and writes `creator_context.json` and `step-01/summary.md`. Outcome `blocked` (exit 2) lists
   each file and field to fix. For the full normalized research context, run
   `.venv/bin/python scripts/research/execute_step02.py context --run-id <id>`.
2. Read `config/creator-profile.yaml` and `config/content-preferences.yaml` in full.
3. The script runs the checks under Validation Rules. Stop and report any failure. Do not continue with
   guessed values.
4. Summarize the profile for the user (it is also in `step-01/summary.md`):
   - the niche and target audience;
   - the content categories with their weights;
   - which topics count as verified expertise and which as interests only;
   - the voice and restrictions;
   - the authenticity limits: what must never be fabricated, and which supplied experiences and
     opinions exist (currently none).
5. Continue to [Step 02](02-market-research.md) with the same run ID.

To see or check the preferences without creating a run:
`.venv/bin/python scripts/research/execute_step02.py preferences`. To change them, follow *Changing content
preferences* in `SKILL.md`.

## Decision-Making Rules

- **Expertise vs interests.** Only `verified_expertise` may be presented as the creator's own
  skills or experience. `research_interests` are topics to research and discuss, never claimed
  skills (`present_interests_as_expertise: false`).
- **Companies.** Name only the companies listed. Their roles, products, clients or results have
  not been supplied and must not be stated.
- **First-person content.** Personal stories, client work, achievements, revenue, opinions,
  testimonials and case studies may come only from `creator_supplied_experiences` and
  `creator_supplied_opinions`. Both are empty, so no first-person claims are available.
- **Category weights** are distribution targets across the publishing queue, not daily quotas. A
  highly relevant development may override them.
- **Configuration is the only source of truth.** Never hardcode or remember creator details in
  scripts or prompts. A change to `config/` must change behavior, and it does: the fingerprint
  changes and Step 02 rejects plans made from an older configuration.

## Available Tools and Scripts

| Script | Role |
|---|---|
| `scripts/profiling/execute_step01.py` | Creates or opens the run, runs the validation rules, writes `creator_context.json` |
| `scripts/research/config_loader.py` | Loads and normalizes the four config files; computes `config_fingerprint`; validates categories and provider names |
| `scripts/research/execute_step02.py context` | Creates or opens the run and prints the normalized context |
| `scripts/utils/run_paths.py` | Run directory creation, lookup and `run_status.json` updates |

## Output Requirements

`runs/<run-id>/step-01/data/creator_context.json` (the checked identity, niche, audience, expertise, interests,
categories, content mix, voice, restrictions, authenticity limits, `config_fingerprint` and the check results),
with `step-01/summary.md` at the root.

## Output Schema

[`schemas/creator-profile.schema.json`](../schemas/creator-profile.schema.json).

## Validation Rules

- All four config files exist and parse as YAML mappings. `config_loader` enforces this.
- `content_categories` and `content_mix` exist, each entry with a unique `id`, and each list's weights
  total 100. `config_loader` enforces this (`preference_errors`).
- `research_interests`, `target_audience` and `primary_niche` are non-empty. `config_loader` enforces this.
- `verified_expertise` is non-empty. `execute_step01.py` checks this and the rules below.
- `authenticity.present_interests_as_expertise` is `false`. `never_fabricate` is present.
- `publishing-capacity.yaml` names a valid IANA timezone.

## Failure Handling

- A missing or malformed config file is a **blocked** run. Report which file and field, and do
  not proceed.
- Inconsistent values, such as weights that do not total 100, are reported back to the user for
  correction. Never silently "fix" the creator's configuration.

## Completion Criteria

- The configuration loads without errors and every validation rule above holds.
- The run ID and `config_fingerprint` are known and will be used by Step 02.
- The expertise vs interests distinction and the authenticity limits have been stated
  explicitly.

## Next Step

[Step 02 — Market Research](02-market-research.md)
