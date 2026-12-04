---
name: linkedin-content-automation
description: Research, verify and select timely topics for a LinkedIn creator, then plan, write, generate media for and quality-check publishing-ready posts and save them in a Google Sheet. Use when asked to create or batch-produce LinkedIn content. Never schedules or publishes to LinkedIn.
---

# LinkedIn Content Automation

An intelligent content engine that turns current news, releases and trends into original,
publishing-ready LinkedIn posts (text, image, infographic, video, PDF document or article-link)
tailored to the creator in `config/`.

## Scope

- **In scope:** research, verification, topic selection, strategy, format choice, writing, media
  generation, QA, asset upload and Google Sheets export.
- **Out of scope:** scheduling and publishing. **Never post to LinkedIn**, and never choose a publishing
  date or time. A separate publishing flow (optional, see `n8n/README.md`) or the user reads the Google Sheet
  and publishes. Never mark content as published.

## First-time setup (Claude does this)

When a user gives you this repository's URL, or asks to install or set up the skill, do the setup yourself; the user
should only have to sign in and type their own credentials.

1. **Get the skill.** If it is not on disk, clone it straight into the skills folder so it works as a slash command:
   `git clone <url> ~/.claude/skills/linkedin-content-automation`, then work from that folder.
2. **Install everything:** `python3 scripts/setup.py install`. It is safe to rerun. It links the skill into
   `~/.claude/skills/`, creates `.venv` with the packages, installs Node and ffmpeg through Homebrew when missing, the
   Codex CLI, the codex-imagegen plugin, the HyperFrames skills and the Kokoro voice. Fix any ✗ line it prints, using
   its fix text; ask the user only for things that need them (for example installing Homebrew or Python 3.12).
3. **ChatGPT sign-in for images.** If `codex login status` is not signed in, run `codex login`: it opens the browser,
   and the user signs in there. Never ask for, or type, their password.
4. **Creator profile.** Ask the user who they are (name, LinkedIn URL, expertise, audience, topics, voice) and write
   `config/creator-profile.yaml` and `config/content-preferences.yaml`, and match the official sources and release
   repositories in `config/research-sources.yaml` to their topics (see *Changing content preferences*). Ask for footer artwork for
   `assets/branding/footer/`, or tell them the current one belongs to the original creator and must be replaced.
5. **Credentials.** Never ask the user to paste keys into the chat, and never print `.env` values. Tell them to open a
   Terminal window and run `cd <skill folder> && python3 scripts/setup.py env`: it asks for each key with hidden input,
   copies the Google service-account JSON into `secrets/` and saves `.env` (mode 600). Explain where each value comes
   from (Cloudinary dashboard; Google Cloud service account, shared as Editor on the spreadsheet; the spreadsheet ID
   from its URL) and that Cloudinary's Settings → Security → "Allow delivery of PDF and ZIP files" must be on.
6. **Verify:** `python3 scripts/setup.py check`. Repeat until it says "Ready to run the skill." Then tell the user to
   start a new Claude Code session and type `/linkedin-content-automation`.

## Changing content preferences (any time)

What the skill researches is not fixed: it follows the preferences in `config/`, and every run reads them fresh.
When the user asks to change what they post about ("cover fintech instead", "add cybersecurity", "less AI, more
mobile", "stop startup news", "write for marketers", "make it 2 posts a run"), make the change yourself:

1. Show what is set now: `.venv/bin/python scripts/research/execute_step02.py preferences`.
2. Edit only the keys the request touches:

   | The user wants to change | Edit |
   |---|---|
   | The niche in one line | `creator-profile.yaml`: `primary_niche` |
   | Topics to cover or drop | `creator-profile.yaml`: `research_interests` |
   | How much of each subject | `creator-profile.yaml`: `content_categories` (ids unique, weights total 100) |
   | Who the posts are for | `creator-profile.yaml`: `target_audience` |
   | News against education, tools and business posts | `content-preferences.yaml`: `content_mix` (weights total 100) |
   | Tone, language, things to avoid | `content-preferences.yaml`: `voice`, `language`, `writing_restrictions` |
   | Posts per run | `content-preferences.yaml`: `generation.max_posts_per_run` |
   | Official blogs to follow | `research-sources.yaml`: `primary_sources.organizations` |
   | GitHub projects whose releases matter | `research-sources.yaml`: `providers.github.release_repositories` |

3. **Keep the sources in step with the topics.** When subjects are added or dropped, add or remove the matching
   official organizations (name and official blog URL, checked to be the real channel) and release repositories.
   A new niche with the old source list would keep fetching the old news.
4. Never present a new topic as the creator's skill: `verified_expertise` changes only when the user says they have
   that experience. Leave budgets, limits, scoring and thresholds alone unless asked.
5. Run the `preferences` command again. It validates the edit (missing topics, weights not totalling 100, duplicate
   ids) and prints the result: show that to the user. An invalid edit blocks the next run at Step 01 with the file
   and key to fix.

The change applies from the next run: the configuration fingerprint changes, so Step 02 plans new queries from the
new topics and refuses a plan made from the old ones. Topics already waiting in the backlog keep the score they
got under the old preferences and can still be picked: tell the user this when the niche changes a lot.

## Operating principles

The skill works as a content strategist, researcher, writer and designer, not a news summariser. Each principle is
enforced in an existing step:

| Principle | Where |
|---|---|
| Select only valuable topics; skip the day when none qualifies (minimum score, an empty selection is valid) | Step 04 |
| Understand the news (what happened, changed, why it matters, who is affected, how it works, benefits and limits) and select information by usefulness | Step 05 (`topic_analysis`, `information_selection`) |
| Simple language with technical accuracy; insight, not repetition of the source | Steps 05 and 07; checked in Step 09 |
| The caption (Post Description) is always the full, detailed description of the news, written as a description, not a blog or short take | Steps 05 (claims for every detail), 07; checked in Step 09 |
| Facts, company statements, research findings, benchmarks (with their limitations), examples, predictions and opinions kept apart; nothing unsupported | Steps 05 and 07 statement types and claim mapping; Step 09 |
| Prefer original announcements, official docs and primary research | Step 03 source tiers |
| No repetition of topics, angles, hooks, CTAs or formats (earlier runs plus exported and published posts) | Steps 04 to 07 history |
| Creator identity only; no invented experiences, opinions, achievements or product use; no clickbait or generic AI writing | Steps 05 and 07 validators; Step 09 |
| The simplest effective format, not infographic by default; caption and media complement each other | Step 06; Steps 07 and 09 |
| News about a brand carries the brand's authentic logo, retrieved from free keyless providers (Hunter, lndev, theSVG; no API key), inspected, approved and composited exactly or given as a reference; never drawn by the model | Step 07 `required_brand_assets`; Step 08 `logos`; Step 09 |
| The format follows the news and varies: text for opinions and business news, kinetic video for launches and workflows, infographic for structure, carousel for depth. The posts of one run use different formats, a third same-format post in a row needs a reason, stock score notes and repeated totals are refused | Step 06 `format_bias` |
| Image posts are infographics only: no editorial images, illustrations, realistic or product pictures, announcement graphics or image series (`single_image` and `multi_image` are disabled). A still visual must teach through structure; otherwise the post is text, video, carousel or a link | `config/format-selection.yaml`; Steps 06 and 08 |
| Video is professional motion design, not a slideshow: Claude codes a HyperFrames composition on the motion kit (`scripts/generation/assets/motion_kit/`; GSAP, HTML/SVG, three.js where useful; ideas from claude-animation-skills) with verbatim scene headlines, kinetic captions, authentic logos, one of eight styles per story: `photo` (at least 3 real photos as full-scene backdrops or framed pictures), `editorial-chapters` (the dark serif two-sided story in chapters with a relationship meter, `references/video-styles/editorial-chapters.md`, ambient score), `comic-timeline` (the bouncy hand-drawn year-by-year comic, `references/video-styles/comic-timeline.md`), `motion-reel` (the beat-cut studio reel with a corner HUD, `references/video-styles/motion-reel.md`), `launch-film` (the product launch film with light UI cards, `references/video-styles/launch-film.md`), `saas-promo` (the glassy problem → product → promise promo, `references/video-styles/saas-promo.md`) `signal-hud` (the typographic lab-instrument film with typed terminals, glitch cuts and a fixed HUD, `references/video-styles/signal-hud.md`) or `blueprint-storybook` (the hand-drawn storybook and blueprint explainer, `references/video-styles/blueprint-storybook.md`, lo-fi bed), an ffmpeg-synthesized music bed and bundled sound effects, a voiceover only when the story is better told with a voice (Kokoro, captions timed to it), and the LinkedIn-style creator end card (Follow → Following) on every video; every scene animated, no AI video footage, HyperFrames telemetry off | Step 08 section 4a; Step 09 |
| Designer-made infographics (the soft 3D house look with real detail: a composed 3D hero, glossy 3D icons, soft-shadow cards; or a code-drawn look: the hand-drawn whiteboard sketch or the designed pastel, magazine, soft 3D and editorial looks, used in turn; never a generated-looking scene, never a text slide; when Codex is off (`USE_CODEX_FOR_VISUALS=false`) or unavailable, every infographic is drawn in code from `references/infographic-templates/<look>/`) that balance information and visuals: an information sufficiency plan before design, a story-driven structure with primary, secondary and supporting levels, visuals that explain; scored with a weighted rubric (85+, hard reject flags) on the actual image; inaccurate logos are omitted | Step 07 `information_plan`, Step 08 candidates, Step 09, `references/visual-quality-standards.md` |
| Typography is part of each infographic's identity: chosen per story from a font library (editorial italic, elegant serif, modern sans, light, handwritten, script, technical), mixed by text role, written into the prompt as a plan and reviewed on the real image; never a bold black sans headline by default, never repeated across unrelated posts | Step 08 prompt, Step 09, `references/typography-library.md` |
| Time-sensitive news rechecked: stale news needs a fresh check in Step 09; an expired topic is never exported | Steps 09 and 10 |
| Past performance is a secondary signal: real numbers only, 5 or more measured posts per group, never one post | `history.performance`, Steps 04 to 06 |
| Resumable and idempotent: completed outputs kept, no duplicate generation, uploads or sheet rows, prerequisites checked first, credentials asked for only when missing, no invented results | All steps; Step 10 `check` |
| Only fully exported, approved posts can be published; scheduling, publishing and publication status belong to the separate publishing flow | Step 10 and the Content tab |

## Architecture

| Path | Role |
|---|---|
| `config/` | Creator profile and configurable behavior |
| `steps/` | Detailed per-step instructions — load only the current step |
| `scripts/` | Deterministic operations: fetching, rendering, validation, storage, APIs |
| `references/` | Guidelines and standards — load only when the current step needs them |
| `schemas/` | JSON Schema contract for every step output |
| `assets/` | Reusable fonts, logos, icons and branding (never fixed layouts) |
| `runs/` | One directory per execution |

**Reasoning vs. scripts:** Claude makes every judgment call — topic value, angle, format, creative
concept, layout, typography, palette, copy. Scripts only perform deterministic work. Do not encode
creative decisions in scripts, and do not use fixed design templates.

## Workflow

| Step | Instructions | Level | Responsibility |
|---|---|---|---|
| 01 | [Creator Profiling](steps/01-creator-profiling.md) | Run | Understand the creator's identity, expertise, audience, interests and preferences. |
| 02 | [Market Research](steps/02-market-research.md) | Run | Research the internet and discover relevant news, releases and trending topics. |
| 03 | [News Verification](steps/03-news-verification.md) | Run | Verify information, sources, freshness, factual accuracy and duplication. |
| 04 | [Topic Selection](steps/04-topic-selection.md) | Run | Evaluate, score, rank and select the most valuable topics. |
| 05 | [Content Strategy](steps/05-content-strategy.md) | Per post | Determine the content angle, objectives, audience value and creative direction. |
| 06 | [Format Selection](steps/06-format-selection.md) | Per post | Independently select the most suitable LinkedIn content format. |
| 07 | [Content Writing](steps/07-content-writing.md) | Per post | Generate original, professional and publishing-ready written content. |
| 08 | [Asset Generation](steps/08-asset-generation.md) | Per post | Generate the required visual, document or video assets. |
| 09 | [Quality Assurance](steps/09-quality-assurance.md) | Per post | Validate factual accuracy, written content, media quality and publishing readiness. |
| 10 | [Final Export](steps/10-final-export.md) | Run | Upload the approved media and export each Step 09-approved post to the Google Sheets publishing queue. |

Read the step file before executing each step. Every step output must validate against its
schema in `schemas/` before the next step starts.

## Implementation Status

| Step | Status |
|---|---|
| 01 Creator Profiling | **Implemented**: `scripts/profiling/execute_step01.py` checks the configuration and writes `creator_context.json` |
| 02 Market Research | **Implemented**: plan, collect, relevance review, report, validation |
| 03 News Verification | **Implemented**: URL resolution, evidence collection, claim-level decisions, validation |
| 04 Topic Selection | **Implemented**: persistent daily selection (`execute_daily.py`: local store `.persistence/` synced to the Google Sheets Content tab) and the run-local path (`execute_step04.py`); see `references/persistent-storage.md` |
| 05 Content Strategy | **Implemented**: prepare, optional evidence collect, Claude's strategy decisions, claim policy, validation |
| 06 Format Selection | **Implemented**: prepare with capability inspection (including Codex ImageGen), Claude's format and visual subtype decisions with reasons, score totals, asset requirements, validation |
| 07 Content Writing | **Implemented**: prepare, Claude's drafts (caption, visual text, claim mapping, creative briefs, self-review), validation |
| 08 Asset Generation | **Implemented**: prerequisite check, then Claude generates every image through the codex-imagegen plugin (user's ChatGPT account), checks and packs them (PNG/JPEG, PDF, MP4) and writes the manifest for Step 09. `USE_CODEX_FOR_VISUALS=false` (or Codex unavailable) draws every infographic in code as a whiteboard from `references/infographic-templates/<look>/` |
| 09 Quality Assurance | **Implemented**: prepare (hashes, technical and LinkedIn checks, PDF pages and video frames extracted for inspection, duplicate and freshness checks), Claude's review of the real caption and media, corrections as new revisions (caption, or images through codex-imagegen), score, status and approved-artifact manifest |
| 10 Final Export | **Implemented**: prerequisite check (Cloudinary, Google Sheets), hash-verified approved artifacts, Cloudinary upload with download verification, the local Publishing Queue, Topic Backlog and Execution Logs, the Google Sheets Content tab row, safe reruns. The run ends here; the optional n8n flow (`n8n/`) publishes |

## Running Steps 01–10

Run from the skill root with the project virtualenv (`.venv/bin/python`; install with
`pip install -r requirements.txt`). Use one run ID throughout.

1. **Step 01: profile and open the run.**
   `scripts/profiling/execute_step01.py --new-run` (or `--run-id <id>`): it checks `config/` against
   `steps/01-creator-profiling.md` and writes `step-01/data/creator_context.json`. Stop on `blocked` and show the
   fields to fix. Note the `run_id` and `config_fingerprint`; `scripts/research/execute_step02.py context
   --run-id <id>` prints the full research context for planning.
2. **Step 02a: plan** (Claude). Read `steps/02-market-research.md` and
   `references/research-guidelines.md`. Write a research plan for today's date and the creator's
   niche: 10–15 queries with categories, freshness windows and providers. Never reuse a fixed
   query list.
3. **Step 02b: collect** (script).
   `scripts/research/execute_step02.py collect --run-id <id> --plan <plan.json>`. This queries
   Google News RSS, official feeds, Hacker News, GitHub and arXiv concurrently, all free. It then
   normalizes, de-duplicates, filters stale items, extracts article metadata and validates.
4. **Step 02c: review relevance** (Claude). Decide every candidate in
   `step-02/research_results.json` (relevant or not, with a category and reason), then run
   `scripts/research/execute_step02.py review --run-id <id> --relevance <review.json>`.
   For a persistent daily execution, run `scripts/persistence/research_context.py --run-id <id>`
   against the configured provider and inspect matching earlier events and evidence before
   planning verification. Matches are hints, not automatic claims or proof of publication.
5. **Report.** Give the outcome from `step-02/validation_report.json`, provider results, counts,
   sample candidates with URLs and dates, and warnings. Say whether any paid API was used.
6. **Step 03: verify.** Read `steps/03-news-verification.md` and
   `references/verification-guidelines.md`. Then run the phases in order:
   - `scripts/verification/execute_step03.py prepare --run-id <id>`;
   - write the plan (Claude: events, claims, evidence requests);
   - `collect --run-id <id> --plan <plan.json>`;
   - write the decisions (Claude: evidence-grounded claim statuses, sources, dates, corrections);
   - `finalize --run-id <id> --decisions <decisions.json>`.

   The Step 03 instructions describe explicit, age-limited reuse of reviewed educational
   evidence. Do not reuse time-sensitive or changed claims without fresh verification.

   Report the outcome and the verified and rejected topics from `step-03/`.
7. **Step 04: select.** Read `steps/04-topic-selection.md` and
   `references/topic-selection-guidelines.md`. A normal run uses the **persistent** Step 04,
   which keeps the full state in the local store (`.persistence/`) and syncs the Google Sheets Content tab
   (see `references/persistent-storage.md`):
   - `scripts/selection/execute_daily.py prepare --run-id <id>`;
   - write the evaluations (Claude: criterion scores with justifications, brand risk, duplicates,
     dispositions, and the claims handoff for selected topics);
   - `scripts/selection/execute_daily.py finalize --run-id <id> --evaluations <evaluations.json>`;
   - review the selection as an editor.

   This is what fills the backlog (shown in the Content tab), execution logs and archive, and what checks the
   publishing queue and published history for duplicates. `prepare` first reads Uploaded from the Content
   tab; if the tab is unreachable it blocks. `scripts/selection/execute_step04.py
   prepare|finalize` is run-local analysis only (tests or an explicit offline request). It never
   reads or writes Sheets and does not reserve a publishing opportunity.

   Report the ranking table and the selected topics from `step-04/`.
8. **Step 05: plan the content.** Read `steps/05-content-strategy.md` and
   `references/content-strategy-guidelines.md`. Only topics reserved for generation are planned
   (by default one per day):
   - `scripts/generation/strategy/execute_step05.py prepare --run-id <id>`;
   - optionally `collect --run-id <id> --requests <requests.json>` for at most four
     authoritative pages per post when the angle has an evidence gap or the article does not
     explain enough (what changed, how it works, limitations);
   - write the strategy decisions (Claude: understand the news first, covering what happened, what
     changed, why it matters, who is affected, how it works, benefits and limitations, and why read
     it; then information selection (prioritized, removed with reasons, qualifications kept),
     objective, audience, angles, messages, a storytelling structure that fits (not a template),
     hook, CTA, tone, visual opportunities, claim usage and risks). Keep facts, company claims,
     predictions and opinion apart; plan for non-technical readers too;
   - `finalize --run-id <id> --decisions <decisions.json>`;
   - review each `step-05/data/posts/<post-id>/content_strategy.json` as an editor.

   Report the strategy and its factual boundaries.
9. **Step 06: choose the format.** Read `steps/06-format-selection.md` and
   `references/format-selection-guide.md`. Only the post with a ready strategy is formatted:
   - `scripts/generation/format/execute_step06.py prepare --run-id <id>` (also inspects the
     generation capabilities that exist locally; no provider is called);
   - write the format decisions (Claude: content density, visual necessity, scores for every
     format, selection, asset requirements, generation route, fallback). The format follows the
     news: text for opinions, business news and simple announcements; kinetic video for launches with
     a real logo and headline numbers, or workflows whose movement is the point; infographic for
     statistics, comparisons, timelines and architectures; carousel for detailed multi-concept
     explanations; article link for a resource to open. Image posts are infographics only. The posts
     of one run use different formats unless `repeat_format_reason` explains, and every score note is
     specific to the format and the story. A full run (3 posts) has exactly one video and at most two
     infographics (`format_mix`); a post moved off its top format for the mix needs `mix_reason`;
   - choose the subtype too, with `subtype_reason`. Infographics and carousels use the route
     `["codex_imagegen"]`; video uses `["hyperframes_render"]`;
   - `finalize --run-id <id> --decisions <decisions.json>`;
   - review `step-06/data/posts/<post-id>/format_decision.json` as an editor.

   Report the format comparison table and the decision.
10. **Step 07: write the content.** Read `steps/07-content-writing.md` and
    `references/writing-guidelines.md`. Only the post with a selected format is written:
    - `scripts/generation/writing/execute_step07.py prepare --run-id <id>`;
    - write the drafts (Claude: hook, caption, CTA, hashtags, visual text, pages or scenes, claim
      mapping, creative briefs, fallback adaptation, twenty-aspect self-review). Explain it simply
      and accurately. The caption carries context, why it matters, implications and limitations;
      the media carries the central message, statistics, comparisons and processes, with no copied
      caption. Each brief adds `reader_takeaway`, `caption_only_information` and
      `excluded_information`, and `text_in_visual` (`structured` for infographics and carousels); an
      infographic's brief adds the `information_plan` (information sufficiency and structure). Run the
      content understanding check and rewrite anything confusing;
    - `finalize --run-id <id> --drafts <drafts.json>`;
    - read `step-07/summary.md` and `caption.md` as a reader; fix and `finalize --rerun` if needed.

    Report the full caption, every page or scene, and the creative briefs.
11. **Step 08: generate the assets.** Read `steps/08-asset-generation.md`:
    - `scripts/generation/assets/execute_step08.py check`: verifies Node, Codex CLI, its ChatGPT sign-in and
      the codex-imagegen plugin. If anything fails, apply the printed fix (`npm install -g @openai/codex`,
      `codex login`, `/plugin marketplace add https://github.com/Adamdesgns/codex-imagegen.git` +
      `/plugin install codex-imagegen@codex-imagegen`) and rerun `check`;
    - `prepare --run-id <id>`;
    - brand news: write `brands.json` (brand_id, name, official domain) for every brand in
      `required_brand_assets`, run `logos --run-id <id> --brands brands.json`, open each
      `brand_assets/contact_sheet.png`, and `logos --run-id <id> --approve post-001:<ids>` (or rerun with
      `reject_providers`). Use every approved logo in the plan (`images[].logos`, `overlay` by default);
    - video: decide the voiceover and the pictures, run `video-media --run-id <id> --media media.json` (voice,
      photos, end card into the composition folder), then write the HyperFrames composition with the motion kit
      (`scripts/generation/assets/motion_kit/`: read its README and `reference/index.html` first; steps/08 section 4a:
      a hook at 0 s, a living background, a different stage-filling visual per scene, real pictures or product UI,
      big kinetic titles, transitions with a cause, big captions; `generate` rejects still stretches of 2.5 s+;
      every scene animated, verbatim scene headlines, captions on the spoken words from `media.json`, approved
      logos, pictures, music bed + SFX, the end card mounted last), then plan it as `motion_graphics`;
    - write the plan: one concise prompt per infographic or page for the **Step 06 subtype** (exact facts,
      short labels and sources). Claude names the layout archetype, a typography plan chosen for the story from
      `references/typography-library.md` (fonts named and described, a treatment per text role), the palette (accent on a neutral ground) and the illustration flavour, different from the previous
      two infographics, plus the design bar (for the soft 3D look: composed 3D hero, glossy 3D icons, soft-shadow cards); no browser or API keys.
      Code-drawn looks: the hand-drawn `whiteboard` sketch and the designed `pastel`, `magazine`, `soft3d` and `editorial` looks, used in turn (never the same look twice in a row; the sketch every other or third time), each designed look led by a composed hero illustration of drawn icons; start from the template in `references/infographic-templates/<look>/` that matches the news (timeline, comparison, numbers, steps path, cheat sheet, cause → effect; steps/08 section 4b).
      Backup: when Codex is not available, infographics are drawn in code from a `code_spec` (steps/08 section 4b); say so, never switch silently. Never plan a decorative or editorial picture;
    - `produce --run-id <id> --plan <plan.json>`, then `generate --run-id <id>`. Claude generates every
      image through codex-imagegen, saves it in the run, packs it and writes the manifest for Step 09;
    - infographics follow `references/visual-quality-standards.md` (information and visuals in balance; the
      prompt is built from the Step 07 `information_plan`, section by section; 4:5 by default, authentic logos,
      source line; one of the two approved looks (standards section 8): whiteboard (reference `docs/examples/infographic-whiteboard.jpg`) or the soft 3D house look (light ground, a composed 3D hero, glossy 3D icons in every section,
      soft-shadow cards; reference `docs/examples/infographic-house-look.jpg`), at least three detailed sections, text and visuals about
      equal; never a painted or photoreal scene, never a bare text list);
    - infographics: plan at least 3 candidates in different layout archetypes (code-drawn candidates may also try different looks); after `generate`, open
      and score each with the infographic rubric (7 weighted criteria, reject flags incl. `ai_generated_look`, `text_only_layout`, `thin_detail` and `off_style`) and run
      `select --run-id <id> --scores <scores.json>`. The best one that scores 85+ with no flag becomes the post
      asset; the others are kept in `drafts/`;
    - open every generated image, read all of its text, and fix prompts with `produce --rerun` + `generate`.

    Show the final media and previews.
12. **Step 09: quality assurance.** Read `steps/09-quality-assurance.md`:
    - `scripts/validation/execute_step09.py prepare --run-id <id>`; read `step-09/data/posts/<post>/qa_context.json`;
    - open the caption and **every** inspection target (the PDF and each page image extracted from it, every
      image, every video frame and the subtitles) with Read, and read every word in them. Compare against the
      Step 03 verified news, the Step 07 claim map and the strategy; check duplicates and freshness;
    - judge the content understanding checks on the final caption and media together (central
      message, why it matters, non-technical clarity, useful details only, right format, caption and
      media complement each other, takeaway); a wrong format is rejected back to Step 06;
    - judge each visual by its intended purpose (`intended_visual`, check `fits_intended_purpose`);
    - score every infographic's final image with the infographic rubric (`infographic_reviews`, against its
      `information_plan`): below 85 blocks, a reject flag is critical; too thin and too text-heavy both fail,
      corrected with a targeted codex-imagegen prompt (or a Step 07 plan fix);
    - write the review (checks, inspections with the hashes you opened, factual checks, coverage, issues,
      scores 0-10, and corrections) and run `review --run-id <id> --review <review.json>`;
    - after corrections (`revision_required`), open the new revisions in the refreshed `qa_context.json` and
      review again, at most `corrections.max_rounds` (3) rounds.

    Show the media reviewed, the issues, corrections, score and status.
13. **Step 10: final export.** Read `steps/10-final-export.md`:
    - `scripts/export/execute_step10.py check`: checks Cloudinary and Google Sheets against the real services
      and names any missing setting with where to get it. Ask the user only for what it reports missing;
    - `export --run-id <id>`: uploads the approved media to Cloudinary, proves every URL downloads the exact
      approved bytes, writes the local Publishing Queue row (`awaiting_approval`, or `ready_to_publish` when no
      human approval is configured), updates the Topic Backlog and Execution Logs, and fills the post's row in the
      Google Sheets Content tab. Rerun after any failure: it resumes.

    Show the caption, format, QA status, Cloudinary URLs, spreadsheet link, queue row and readiness. Then stop:
    publishing happens outside this skill.

Unattended runs (a scheduler without Claude planning) use `collect --auto-plan`. The relevance
review is still required before Step 03. Step 03 always needs Claude's plan and decisions; Step 04 always needs Claude's evaluations; Step 05 always needs Claude's strategy decisions; Step 06 always needs Claude's format decisions; Step 07 always needs Claude's drafts; Step 08 always needs Claude's prompt plan and a passing codex-imagegen check; Step 09 always needs Claude's inspection of the actual media and never approves without it.

Outcomes: `success`, `success_with_warnings`, `no_relevant_results`, `blocked` and `failed`. An
empty result is never reported as success.

## Execution Runs

- Each execution creates a new `runs/YYYY-MM-DD-HHMMSS-<run-id>/`; never write into a previous run.
- Steps 01–04 run once per run. Steps 05–09 run independently per selected topic under
  `step-NN/data/posts/<post-id>/`. Step 10 processes only posts that Step 09 approved.
- `run_manifest.json` and `run_status.json` track inputs, dependencies and per-step / per-post
  status so individual steps can be rerun and failed runs resumed.
- Final outputs go to `final/`; logs to `logs/execution.log`.

### Step folder layout

Every step folder follows one rule, so a person can see what a step produced without opening JSON:

```text
runs/<run-id>/step-NN/
├── summary.md     the one file at the root: outcome, validation, key results, warnings, file index
└── data/          everything else: reports, posts/<post-id>/, evidence, execution.log, history/
```

- `summary.md` is rendered from the step's own reports by `scripts/utils/step_summary.py`; it is
  refreshed automatically whenever a step updates its status, and it never adds judgments of its
  own. Regenerate by hand: `.venv/bin/python scripts/utils/step_summary.py --run-id <id> [--step NN]`.
- Nothing else is ever written at a step root. Scripts locate step files only through
  `step_data_dir`, `resolve_step_path` and `step_file_hashes` in `scripts/utils/run_paths.py`.
- References stored inside JSON stay logical (`step-03/verified_topics.json`, meaning
  `step-03/data/verified_topics.json`), and integrity hashes are keyed the same way, so they do not
  depend on the layout.
- Runs written before this rule (files directly in `step-NN/`) are still read as they are.
- Steps 08–10 follow the same rule.

## Media Generation

Generate media only when the Step 06 format plan requires it. Text and article-link posts need no
generated assets. Creative direction is decided per topic using `references/creative-guidelines.md`
`references/visual-quality-standards.md` and `references/typography-library.md`.

## Quality Assurance

No post reaches export unless Step 09 approves it (`approved` or `approved_with_warnings`) after inspecting
the actual caption and media. Approval is not publication: it only makes the post eligible for Step 10.

## Export

Step 10 uploads the approved media to Cloudinary, records each approved post in the local publishing queue and
fills its row in the Google Sheets **Content** tab (Type, Post Title, Post URL, Post Description).
Whoever publishes a row (the user, or the optional n8n flow in `n8n/`) sets Uploaded = Yes and Published Date, which the next sync records as
published; there is no approval column, so Step 09 is the last check. This skill never schedules or publishes. Exports are idempotent (keyed by `<run_id>/<post-id>` and the artifact hashes): reruns reuse
verified uploads, never overwrite a Cloudinary asset, never duplicate a row and never replace the fields the publisher owns.
Credentials come only from environment variables (`.env`, see `.env.example`) and are never logged.
