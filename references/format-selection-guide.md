# Format Selection Guide (Step 06)

Read before writing format decisions. Step 06 chooses how the Step 05 strategy is presented on
LinkedIn: one publishing format, one creative asset subtype, the assets Step 08 must produce and a
fallback. It does not write copy, prompts or designs.

## Publishing format vs. creative asset subtype

| Format (evaluated) | Publishing format(s) | Example subtypes |
|---|---|---|
| `text_post` | `text` | `text_only` |
| `infographic` | `image` (one graphic) or `document` (multi-page) | `timeline`, `checklist`, `decision_framework`, `process_workflow`, `architecture_diagram`, `layered_diagram`, `data_chart`, ... |
| `document_carousel` | `document` | `educational_carousel`, `step_by_step_guide`, `checklist_document`, ... |
| `video` | `video` | `kinetic_news_brief`, `motion_graphics_explainer`, `animated_workflow`, `animated_data_story` (all `hyperframes_render` motion design), `product_demonstration`, `generated_footage` |
| `article_link` | `article` | `link_preview` |

The publishing format is what the LinkedIn Posts API receives (`linkedin_content` in
`config/format-selection.yaml`). A visual style is a subtype, never a publishing format. The full
list, and how each subtype can be produced, lives in the config.

**Image posts are infographics only** (user's decision, 2026-12-02). `single_image` (editorial images,
illustrations, realistic or product images, announcement graphics) and `multi_image` are disabled in the config:
a decorative picture does not carry the news. When a still image is right, it is an `infographic` whose structure
(steps, comparison, timeline, numbers, architecture) teaches something. Finalize refuses an evaluation or
selection of a disabled format.

## Method

1. **Understand the strategy, not the headline.** Objective, audience and knowledge level, selected
   angle, primary and supporting messages, structure, depth, visual opportunities, hook and CTA,
   approved claims, attributions, limitations, exclusions, use_by. Write `strategy_understanding`.
2. **Content density.** Count supported claims, key concepts and process stages; judge technical
   depth, whether examples are needed, the reader's effort and the information hierarchy. A format
   must not stretch thin content (ten pages for two claims) or cram dense content.
3. **Visual necessity.** Answer each question honestly (relationships, diagram clarity, numeric
   comparison, timeline, realistic imagery, multiple stages, motion, does the visual just repeat
   the caption). Verdict: `visual_adds_value`, `visual_optional` or `text_sufficient`. Never add a
   visual to decorate.
4. **Evaluate every enabled format.** Score each 0..max on every criterion in `scoring.criteria`,
   with a note, propose its publishing format and subtype, and list strengths and weaknesses.
   Mark a format `eligible: false` (empty scores, a rejection reason) only when it cannot carry
   the strategy at all. The scores are editorial judgments, not engagement statistics.
5. **Check feasibility.** `format_context.json` → `capabilities.formats` shows which subtypes can be
   produced now. Only `available` routes (or `unverified` with an available fallback) can be used.
   Paid providers are blocked unless the policy allows them. Unknown means unusable.
   Judge each format by how clearly it communicates this information (see "Choosing the format" below),
   never by engagement or because a generator is available.
6. **Select** the highest-scoring feasible format (it must reach `minimum_selection_score`). If two
   are close, re-examine the scores rather than overriding them. Explain why it beats the others
   and record a concise rejection reason for every alternative.
7. **Define requirements** for Step 07 and Step 08 (below), the assets, source assets, counts, the
   claims the assets show, factual constraints and accessibility needs.
8. **Fallback.** A different format or subtype, eligible, scoring at least the minimum, with a route
   that is available now, that still serves the primary objective, and the conditions that trigger
   it (render failure, provider unavailable, QA failure, time). Text-only needs no fallback.

## Choosing the format

**The format follows the news; it is not a habit.** Infographic is not the default, and neither is any other
format. Choose the simplest format that communicates this information well; when two communicate equally well,
the simpler one wins.

| The news is mainly... | Usually best | Why |
|---|---|---|
| An opinion, insight, business move, funding round, policy or people change, or a simple announcement | **Text** (`text_post`) | The meaning is in the argument and the consequence; a visual would only repeat the caption. |
| A product or model launch with a real logo, a few headline numbers, or a before/after that moves | **Video** (`video` / `kinetic_news_brief`, `animated_data_story`) | Motion lands the name and the facts in rhythm and stops the scroll without a fake picture. |
| A workflow, pipeline, agent loop or interaction where movement is the point | **Video** (`animated_workflow`, `motion_graphics_explainer`) | A still cannot show the flow. |
| Statistics, a comparison on the same criteria, a dated sequence, an architecture or a decision framework | **Infographic** (`infographic`) | The structure itself is the explanation. |
| A detailed explanation, several distinct concepts, or a step-by-step guide | **Carousel** (`document_carousel`) | Page-by-page reading builds understanding. |
| A long report, paper or official resource the reader should open | **Article link** (`article_link`) | The resource is the value; the post adds context. |

Score each format against this post specifically. Every criterion note must say something about this format and
this story (finalize refuses an evaluation whose notes repeat one stock line), and two posts must never receive the
same totals. Record in `selection_reason` why the chosen format communicates this content better than a simpler one.

### Variety across a run

Every run makes 3 new posts, and a full run has **exactly one video** (HyperFrames
motion design, given to the story where motion helps most: a launch with a real logo and headline numbers, a workflow, a
data story) and **at most two infographics**; the remaining post is whatever fits its news (text, carousel, link). To meet
the mix a post may take a format that is not its top total, only with `mix_reason` and a total of at least
`minimum_selection_score`. Decide the three posts together: first which story gets the video, then the others.


Each run makes three new posts, and they should not all look the same. Outside the mix above (up to two
infographics, exactly one video), Finalize refuses a second post in one run in the same format, and a third
consecutive post (across runs) in one format, unless `repeat_format_reason` explains why this story genuinely needs
that format again. Ask for each post: "Is this one central message?" If so,
it is text (or a short kinetic video for a launch), not an infographic.

## Choosing the subtype

Record in `subtype_reason` why this subtype suits the story, the audience and the strategy better than the format's
other subtypes. Describe what the asset should convey, never its design: Step 08 chooses composition, colours and
typography, and posts should not converge on one look.

| Format | Subtype | Choose when |
|---|---|---|
| Infographic | `comparison_table`, `process_workflow`, `timeline`, `checklist`, `decision_framework` | Comparisons, workflows, dated sequences or criteria genuinely become clearer as structure. |
| Infographic | `architecture_diagram`, `layered_diagram`, `ecosystem_map` | Components and how they connect are the point. |
| Infographic | `data_chart` | Comparable verified numbers exist (`chart_data`). |
| Carousel | `educational_carousel`, `step_by_step_guide`, `checklist_document`, `framework_breakdown`, `comparison_document` | A sequence the reader works through page by page. |
| Video | `kinetic_news_brief`, `animated_data_story`, `animated_workflow`, `motion_graphics_explainer` | Motion explains or announces something a still cannot. |
| Text | `text_only` | No visual would add meaning. |

Infographics and carousel pages are produced in Step 08 through Codex ImageGen (`["codex_imagegen"]`) or drawn in
code (`["headless_browser_render"]`); video is `hyperframes_render` motion design, with optional Codex layers. Any
generated layer is `synthetic`: set `synthetic_imagery.used`.

## Format-specific requirements (`format_requirements`)

| Format | Required keys |
|---|---|
| text_post | `content_depth`, `structure`, `use_lists` |
| infographic | `information_hierarchy`, `concepts_and_relationships`, `diagram_types`, `factual_labels`, `visual_takeaways` |
| document_carousel | `sections` (purpose, content, claim_ids), `sequential_reading_benefit`; plus `suggested_document_page_count` |
| video | `video_objective`, `motion_essential`, `scenes`, `narration`, `captions_required`, `generated_footage_required`, `programmatic_animation_sufficient`; plus `suggested_duration_range` |
| article_link | `resource_url` (an approved evidence URL), `resource_value`, `added_context` |

Subtype rules the scripts enforce: a `timeline` lists `timeline_events`, each citing an approved
claim; a `data_chart` lists `chart_data`, each value appearing in the cited claim; an
`official_visual_asset` or `product_demonstration` needs a required authentic source asset.

Describe information and hierarchy, never layout, colours, pixel sizes or typography: Step 08
designs each asset from scratch. No fixed templates, no house style repeated across posts.

## Facts and visual integrity

- Every claim an asset shows is in `approved_claim_references` and is an approved claim of the
  strategy; excluded claims never appear, even as labels.
- No chart without comparable verified numbers; dates alone are a timeline, not a chart.
- No fabricated screenshots, logos, official photos, benchmarks or statistics. Real logos and
  screenshots are `required_source_assets` from official sources, with a usage note.
- AI imagery is for concepts and metaphors, never presented as documentation of a real event or
  product. When it is used set `synthetic_imagery.used` and say whether disclosure is needed.
- Attributions and limitations from Step 05 are carried unchanged; on visuals, attributed facts
  keep their attribution (e.g. "as reported").

## Accessibility and mobile

Record what later steps must deliver: alt text, legible text at phone size, limited text per
visual, sufficient contrast, captions for video, logical page order for documents, content that
does not depend on audio.

## Diversity and history

`history.recent_formats` lists formats chosen in earlier runs and `history.exported_content` what was actually
exported or published. Prefer variety only between formats that fit equally well; never trade suitability for
diversity. `history.performance` holds real LinkedIn measurements per format, reported only when a group has at
least `performance.min_posts_per_group` measured posts. Use it only as a tie-breaker, never from a single post, and
never invent numbers when it says `no_measurements`. State what history covered in `history_assessment`.

## Blocking

If no feasible format can communicate the strategy responsibly, write a `blocked` decision with
the reason. Never pick an unrelated format just to publish.

## After finalize

Reread `format_decision.json` as an editor: does the format serve this strategy's objective and
audience better than the alternatives, are the assets necessary, do they show only approved facts,
and is the fallback a real fallback? Correct and run `finalize --rerun` if not.
