# Step 09 — Quality Assurance

Review the real Step 07 caption and the real Step 08 media independently, correct what can be corrected, and decide whether each post may go to Step 10 (Final Export).

**Execution scope:** post level (`step-09/data/posts/<post-id>/`). **Dependencies:** Step 03 (verified news), Step 05 (strategy), Step 07 (content), Step 08 (media).
**Script:** `scripts/validation/execute_step09.py`. **Config:** `config/quality-assurance.yaml`. **Schema:** `schemas/validation.schema.json`.

Never approve a post because the earlier steps succeeded. Never rely on a prompt, a file's existence or a generation report. Approval needs a review in which Claude opened every current file. Never claim an inspection that did not happen, and never invent a score.

## 1. Who does what

| Code (deterministic) | Claude (judgement) |
|---|---|
| Hashes and identity: the files belong to this run, post, topic and content. Earlier steps unchanged. | Opens the caption and every inspection target with Read, and reads every word. |
| Technical and LinkedIn checks: format, integrity, size, dimensions, pages, duration, codec, caption length, hashtags, one media set per post. | Checks the facts, dates, statistics and attribution against Step 03 and the claim map. |
| Extracts every PDF page (the embedded page images, the exact pixels) and video frames for inspection. | Judges the writing, hook, insight, CTA, creator and audience fit, and visual quality. |
| Duplicate signals (local runs, Publishing Queue, Published History) and freshness age. | Judges duplicates and freshness, and re-checks the news when the topic is past its window. |
| Score arithmetic, normalisation, critical overrides, status. | Scores each criterion 0–10 with a note. |
| Applies corrections as new revisions and regenerates images through codex-imagegen. | Writes the corrected caption or the image correction prompt. |

## 2. Running it

1. `prepare --run-id <id>`. This:
   - verifies the Step 08 manifest hashes and ids;
   - runs the technical checks;
   - extracts the pages and frames to `posts/<post>/inspection/`;
   - checks history;
   - writes `posts/<post>/qa_context.json`.

   `qa_context.json` holds the caption, the Step 07 claim map, sources and excluded claims, the Step 03 verified news, the strategy, the creator voice, the media, `inspection_targets` (each with its file and SHA-256), `technical_checks`, `history` and `review_requirements`.
2. **Inspect.**
   - Open the caption.
   - Open every target in `inspection_targets`:
     - a document: the PDF itself, to check page order and that every page renders, and each extracted page image;
     - images: every image;
     - a video: the review frame of every scene (and the contact sheet). Check on-screen text against Step 07, the burned-in captions, logos, overlaps, transitions and the audio from the technical probe.
       Also check: every scene is animated (the contact sheet shows change inside each scene, not a static card);
       with a voiceover (`video.voiceover.use` in the Step 08 result), listen to `assets/audio/voice.wav` or the MP4
       and compare the caption frames with `video.captions` (each chunk on screen while its words are spoken);
       pictures are relevant to their scene and not a stand-in for the real thing; the end-card frame shows the
       creator's real name, headline and profile URL, "Following" after the click, and no follower count.
       Design: the source appears once (name only, no date) and then disappears; the fonts suit the topic and differ
       from the previous video (`video.fonts`); the palette is restrained with readable contrast; borders are thin
       and subtle. A clashing palette, heavy borders or a source line that stays on screen is a visual issue.
   - Read all visible text, and record it in `observed_text`, or set `no_text: true`.
3. **Write the review** (`qa_review` in the schema), per post:
   - `caption_sha256`;
   - `caption_checks`: every check in `review_requirements.caption_checks`, each `passed` with a note;
   - `inspections`: one per target, with the SHA-256 you opened;
   - `visual_checks`: per asset, every check in `review_requirements.visual_checks`. These describe quality, never a palette, font or template;
   - `factual_checks`: one per Step 07 claim-map segment in `factual_segments`, plus any fact you saw in an image that has no segment. The status is `supported`, `corrected`, `unsupported`, `incorrect` or `not_present`;
   - `coverage`: the essential information (headline, names, dates, figures, technical relations, qualifications, source attribution), each `covered`, `partial` or `missing`, and where. The image need not repeat the whole caption;
   - `freshness` and, when `review_requirements.duplicate_assessment_required`, `duplicate_assessment`;
   - `issues`: each with a type from the config, a severity and a location (`caption` or a target id such as `asset-01/page-3`);
   - `scores`: 0–10 per applicable criterion;
   - `infographic_reviews`: for every asset in `review_requirements.infographic_review.assets`, the infographic
     rubric scored on its **current final image** (0–10 per criterion, every reject flag answered `true`/`false`, notes
     naming what you checked). Compare the image with the brief's `information_plan` in `intended_visual`;
   - optional `corrections`.
4. Run `review --run-id <id> --review review.json`.

### What to look for

- **Caption:**
  - facts, dates and statistics against Step 03;
  - every attribution kept;
  - a human tone, not generic AI writing, and no repetition;
  - a hook that earns the read;
  - an audience-relevant insight;
  - a specific CTA, and at most 3 hashtags;
  - the creator's voice;
  - no invented experience and no unsupported claim.
- **Judge each visual by its intended purpose** (`intended_visual` in the context: the Step 06 subtype and each
  brief's purpose and `text_in_visual`), answered in `fits_intended_purpose`:
  - Image posts are infographics only: diagrams and charts meet the infographic design bar below. A decorative,
    editorial or illustrative picture as a post asset is `wrong_format`.
  - Textless video layers pass when they are relevant and carry no stray text.
  - Wrong for its purpose (an infographic whose structure teaches nothing and should have been text, an image that
    fakes a product UI or a real event) is an issue; when the format itself was wrong, use `wrong_format`.
- **Visuals:**
  - a professional, designer-made look (infographics: the look chosen for the post: soft 3D or whiteboard for Codex, or one of the code-drawn looks (whiteboard, pastel, magazine, soft3d, editorial), standards section 8);
  - visuals that carry the story (diagrams, charts, icons; in a video, pictures too);
  - concise text, not a document;
  - clear hierarchy and composition;
  - readable on a phone;
  - not generic AI art, and right for the topic.
- **Content understanding** (`caption_checks`), judged on the final caption and media together, independently of
  Step 07's self-review:
  - `central_message_clear`;
  - `explains_why_it_matters`;
  - `understandable_to_non_technical_readers`;
  - `every_detail_useful`;
  - `format_appropriate`: the simplest format that communicates well;
  - `caption_and_media_complement`: they complement each other, with no copied caption;
  - `meaningful_takeaway`.

  Use the issue types `confusing_explanation`, `unnecessary_information`, `wrong_format`, `caption_media_duplication`
  and `text_heavy_visual`. A confusing or overcomplicated caption is corrected; a wrong format cannot be fixed in
  Step 09, so the post is rejected with the reason and Step 06 is rerun.
- **Infographic review** (infographics, diagrams and data visualizations only): score the actual image with the
  rubric in `references/visual-quality-standards.md` section 9 (`infographic_reviews`). Read every word, then ask:
  - Does it deliver the `information_plan`: what happened and why it matters, every answer placed on the visual, in
    the planned primary, secondary and supporting order? Anything planned but missing or changed is
    `differs_from_plan` (or `missing_essential_information` when it is essential).
  - Do the visuals explain the relationships and mechanisms, or only decorate (`excessive_decoration`)?
  - Does it look designer-made: on a grid, a plain background, one illustration style with light depth? Anything
    on the Never list of the standards' section 8 (painted or photoreal scenes and objects, people, glow,
    background gradients, texture, decorative props) is `ai_generated_look`, corrected with `regenerate`, never `edit`.
  - Is it still an infographic: a hero visual, a visual in every section, text and visuals about equal (text half
    or a little more)? Mostly text with small icons is `text_only_layout`.
  - Typography: run the review in `references/typography-library.md` section 7 against the prompt's typography
    plan (direction matched, faces that complement each other, balanced weights, script and italic used
    suitably, phone-readable, nothing clipped or distorted, not a repeat of recent posts). Unsuitable type is
    `off_style`: revise the plan and `regenerate`.
  - Is the rest of the style on the bar: colour as an accent on a
    neutral ground, few borders with whitespace between sections, no neubrutalist outlines or hard offset
    shadows? Otherwise `off_style`.
  - Does the look (typography, palette, illustration flavour,
    layout) differ from the previous two infographics? A repeat is a `generic_ai_look` issue to regenerate.
  - Is it detailed enough to save: at least three content sections, the specifics from the claims, labelled
    diagram parts? Otherwise `thin_detail`.
  - Is the canvas used well: no oversized numbers or headings crowding out information, no big empty areas, nothing
    cramped, clipped or overlapping?
  - Is every word readable on a phone, every logo authentic, the source attributed?

  Code weights the scores and blocks an infographic below 85; a raised reject flag is a critical failure, whatever
  the score. Both an attractive image that is too thin and a complete one that is text-heavy or poorly composed
  fail. Name the specific problems as issues and correct them (`edit` for a local fix, `regenerate` with a full
  improved prompt when the content or composition is wrong); when the plan itself is wrong, go back to Step 07.
- **Brand logos:** `brand_logos` in the context lists the authentic logos Step 08 approved. Every logo in the media
  must match its file exactly (shape, colours, wordmark spelling). An overlaid logo is exact by construction; check
  only that it is legible and well placed. A logo the model drew or distorted (a `reference` logo or one it added on
  its own) is a critical `fake_logo` issue, corrected with a targeted prompt. A brand the news is about, with an
  approved logo, but no logo in the media, is a `major` issue.
- **Infographic footer:** the creator footer is present at the bottom, complete, uncropped and legible, with a tone that suits the image. It is fixed artwork; check it, never correct it through the image model.
- **Visual accuracy:** wrong dates, misspellings, meaningless or garbled text, hallucinated facts, invented or wrong logos, missing essentials, misleading illustrations, wrong technical relations (arrows, layers, order), and prompt leakage (instructions or ratios drawn as text).
- **Formats:**
  - text: caption only;
  - image or infographic: the image;
  - multi-image: each image plus consistency across the set;
  - PDF carousel: every page, the order, readability and coverage;
  - video: the frames, transitions, on-screen text, subtitles and audio.

## 3. Corrections

In `corrections` (at most `corrections.max_rounds`, 3, rounds):
- `caption`: the full corrected caption, with `reason`, `changes` and the issue ids it `resolves`. It keeps every verified fact and source. A source can only be dropped through `removed_sources`, with the reason. It is saved as `revisions/caption-r<N>.md`; Step 07 is never edited.
- `images`: `target_id` (an image, or a page such as `asset-01/page-2`), `mode` and `prompt`:
  - `edit` passes the current image to codex-imagegen and asks for the targeted change ("keep everything else");
  - `regenerate` writes a full improved prompt for poor overall quality.

  The result is saved as `revisions/<target>-r<N>.png`. A corrected page repacks the PDF as `revisions/<asset>-r<N>.pdf`.

  An infographic is corrected on its footerless image (the Step 08 manifest's `footer.source`). The exact creator footer is then attached again as `revisions/<target>-r<N>-final.png`, which becomes the asset. The image model never redraws the footer.

A video is corrected by editing its HyperFrames composition and rerunning Step 08 `generate`, then `prepare --rerun`. There is no Cloudflare, code, browser or template fallback. A Codex refusal or failure is recorded on the correction, and the issue stays open. Earlier versions are never overwritten.

After corrections, the status is `revision_required` and `qa_context.json` lists the new targets with their new hashes. Open them and review again. Unchanged targets keep their earlier inspection.

## 4. Score and status

- **Weights** (`scoring.criteria`), which Claude scores 0–10 and code converts to points:

  | Criterion | Points |
  |---|---|
  | Factual accuracy | 25 |
  | Content quality and originality | 20 |
  | Visual quality and storytelling | 25 |
  | Information coverage | 10 |
  | Creator and audience alignment | 10 |
  | Technical validity and readability | 10 |

- **Text-only posts** drop the visual criterion and are normalised to 100.
- **Minimum:** 90.
- **Infographics** must also pass their own rubric: 85 or more, no reject flag (`infographic_review`).
- **Critical failures override any score:**
  - wrong fact, date or statistic;
  - missing essential information;
  - fake logo;
  - corrupted media;
  - misleading content or illustration;
  - wrong technical relation;
  - hallucination;
  - unsupported claim;
  - fabricated experience;
  - prompt leakage;
  - outdated news;
  - duplicate.

  The same applies to an `unsupported` or `incorrect` fact and to an essential item marked `missing`.

| Status | When |
|---|---|
| `approved` | No critical, major or failed check, score ≥ 90, every target inspected at its current hash, and every technical check passes. |
| `approved_with_warnings` | As approved, with minor issues, partial coverage, a dropped alternative, or history that could not be fully read. |
| `revision_required` | Corrections were applied (review the new revisions), or blocking issues remain with rounds left. |
| `rejected` | Duplicate or outdated news, rounds exhausted, or blocking issues with `give_up`. |
| `blocked` | Inputs missing, inputs changed since prepare, or codex-imagegen unavailable for a correction. |
| `no_work` | No post to review. |

**Alternatives:** an asset with `variant_of` (for example, an infographic beside a PDF carousel) is not attached to the post. A LinkedIn post carries one media set. The alternative is reviewed; if it fails, it is left out of the manifest with a warning and does not block the primary media.

Only `approved` and `approved_with_warnings` posts are eligible for Step 10. Approval is not scheduling or publishing: `published` and `scheduled` are always false here.

## 5. Outputs (`posts/<post-id>/`)

- `content_review.json`: caption checks and issues, with the reviewed and current caption revision.
- `visual_review.json`: every inspection (file, hash, text read), visual check and infographic review (weighted score, flags, verdict).
- `factual_review.json` and `information_coverage.json`.
- `quality_scores.json`: per criterion score, weight and points; the normalised total; the critical override.
- `correction_history.json`: every round with every correction (from and to hashes, prompt file, Codex thread).
- `validation_report.json`: technical and LinkedIn checks, duplicate and freshness results.
- `final_qa_decision.json`: the status, score, critical failures, blocking issues and warnings.
- `approved_artifact_manifest.json`: the exact caption revision and media revisions approved, with paths, hashes, sizes, alt text and source URLs.

These sit alongside `qa_context.json`, `qa_state.json`, `reviews/round-N.json`, `revisions/` and `inspection/`. Run level: `qa_report.json`, `validation_report.json`, `execution_state.json`, and `step-09/summary.md`.

## Next Step

[Step 10 — Final Export](10-final-export.md), only for posts whose `final_qa_decision.json` status is `approved` or `approved_with_warnings`.
