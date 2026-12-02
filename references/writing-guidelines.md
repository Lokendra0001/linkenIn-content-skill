# Writing Guidelines (Step 07)

Read before writing content drafts. Step 07 turns the Step 05 strategy into the words of one post
and, for the Step 06 format, into the exact text and creative briefs Step 08 produces assets from.
The topic, strategy and format are fixed inputs: write them well, never replace them.

## What to read first

From `writing_context.json` → `posts[]`:

- `strategy`: objective, audience, angle, primary and supporting messages, structure, hook and CTA
  direction, tone, approved claims (with evidence and excerpts), attributions, limitations,
  exclusions.
- `claim_policy_rules`: the claim rules from Step 05.
- `format`: publishing format, subtype, `content_structure_requirements`, required assets, source
  assets, factual constraints, accessibility, synthetic imagery decision, route, fallback.
- `creator`: identity and verified expertise. Interests are not expertise.
- `writing_policy`: voice, value requirements, restrictions, caption limit, hashtag policy.
- `history.recent_content`: earlier hooks, CTAs and titles; `history.exported_content`: the opening lines, titles
  and formats actually exported or published. Do not reuse a hook pattern, opening, CTA or structure that appears
  there; a reader who saw the last posts should not recognise a formula.

## Voice

Write as a hands-on technology founder explaining something useful to peers: plain, specific,
calm, confident without hype. Adapt depth to the audience in the strategy (mixed audiences get
plain language with precise terms explained once).

- No invented experiences, clients, results, products or opinions. `creator_supplied_experiences`
  and `creator_supplied_opinions` are the only first-person sources; while they are empty, first
  person is limited to neutral framing ("If I were evaluating a builder, I would check…" is still
  an implied opinion: prefer "Worth checking:").
- Recommendations read as advice, interpretation as interpretation, never as findings.
- No services, availability or offers.

## Avoid generic AI writing

Guidelines, not a blacklist; the script flags matches as warnings for your review:

- Stock openers and closers ("In today's rapidly evolving…", "Let's dive in", "This changes
  everything", "The future is here", "game changer", "It's not just about X, it's about Y").
- Every paragraph one sentence; the same sentence shape repeated; three rhetorical questions in a row.
- Artificial excitement, drama or urgency beyond the verified dates.
- Emojis as decoration; more than a couple of em dashes; hashtag clutter.
- Forced motivational endings and engagement bait ("Agree?", "Thoughts?", "Follow for more").

Vary rhythm: mix short and longer sentences, use a list only where items are truly parallel.

## Hook

Follow `hook_strategy.direction`. The opening states why the topic matters in one or two lines:
a verified consequence, date, finding or misconception. It must be true, supported and consistent
with the rest of the post; no fabricated numbers, no false urgency, no dramatic reading the
evidence does not support. The hook must appear verbatim in the caption.

## Body

Context, what happened or what the concept is, why it matters, the creator's interpretation, the
practical implication, limitations, the takeaway. Add explanation or analysis beyond the sources;
do not paraphrase an article paragraph by paragraph and do not pad.

## Facts, attribution, limitations

- State as fact only approved claims, with their qualification. Use the claim's wording in
  meaning; numbers and dates exactly.
- Every claim in `required_attributions` carries its attribution where it appears (caption, page
  or scene); the words you use go in the mapping's `attribution_text` and must appear there.
- Distinguish verified facts, company statements, reported statements, research findings,
  explanations, recommendations, interpretations and predictions. Predictions are never confirmed
  developments; a preprint is not consensus; a release candidate is not a stable release.
- Excluded claims never appear, not even as a question or a hint. Factual limitations are stated
  when they matter to the reader ("not reported", "unclear whether").
- Need a fact you do not have? Leave it out. Step 07 has no evidence retrieval of its own; if the
  strategy cannot be written without new evidence, block the draft with the reason.

## Claim mapping

For every important factual statement, wherever it appears, add a `claim_content_mapping` entry:
`segment_id`, `location` (`caption`, `<asset>/<element>`, `<asset>/page-<n>`, `<asset>/scene-NN`,
`resource`), the `statement` exactly as written there (a verbatim substring), `statement_type`,
`claim_id`, `evidence_ids` and `source_urls` from that claim's evidence, `attribution` (the
required text, unchanged) and `attribution_text` (your words in the content), `limitation`.
Every claim a page, element or scene lists in `claim_ids` must be mapped at that location. The
hook's claims are mapped in the caption. Unmapped sentences must be explanation, advice or
interpretation, never a fact.

## Caption and visual separation

When there are assets, three layers complement each other:

- **Caption (the Post Description):** what people read on LinkedIn. It is always the **full, detailed
  description of the news**, written as a description, not as a blog post and not as a short opinion or checklist:
  - what was announced or happened, by whom and when;
  - every key detail from the evidence: features, how it works, numbers, pricing, availability, who it is for;
  - a brief line on why it matters, kept factual;
  - limitations, qualifications and sources.

  Plain paragraphs and simple bullet lists; no essay sections, headings or long personal commentary. Every detail
  comes from approved claims with its attribution, so Step 05 should add the needed claims. It does not repeat
  the asset word for word.
- **Visual text:** the exact words inside images, pages or scenes: short, one idea each.
  - An infographic shows the central message, essential statistics, meaningful comparisons, and processes as
    diagrams, with short labels.
  - A video tells a clear narrative in meaningful scenes, uses motion to show relationships or change, keeps
    on-screen text concise (each scene's `on_screen_text` becomes its animated headline, verbatim). The
    narration is always shown as kinetic captions; Step 08 may also speak it (a voiceover) when the story is better
    told with a voice. So write it as short, natural spoken sentences that read well too: about 2.5 words per
    second, so it fits its scene when spoken (Step 08 refuses a scene whose spoken narration overruns it).
  - Every video ends with the creator end card that Step 08 adds (4 s, after the last scene); don't write a
    "follow me" scene or count the card in the scene durations.
  - Never copy the caption into the media. The caption and media complement each other; they do not repeat each
    other.
- **Creative brief:** how the visual should communicate: subject, hierarchy, relationships,
  diagrams, assets, restrictions. Not a container for paragraphs.

## Format-specific content

Write only what the Step 06 publishing format needs (`content_to_write` in the context).

- **text:** a short news flash: the whole news in 2–4 lines (`writing.text_post`), and nothing else. No essay, no
  background paragraphs, no visual brief. This is the one exception to the full-description caption.
- **image (always an infographic):** one `visual_assets` entry: title, purpose, subjects,
  text elements (role, exact text, claims), alt text, plus its brief. Infographics: information
  hierarchy, sections, concise headings, labels, relationships, diagrams; for workflows the
  components, connections, flow direction, inputs, outputs, stages and decision points, never
  invented. Verified numbers only, each mapped.
- **document (carousel):** document title, alt text (a description of the document) and every
  page: number, role (cover, content, close), objective, exact heading, exact supporting text,
  required data, visual concept, illustration or diagram, claims, authentic assets. One idea per
  page; page count from Step 06's range and the content, explained in `page_count_note` if
  outside it.
- **video:** title, objective, full script, scenes (objective, duration, narration, on-screen
  text, visual content, motion type and description, transition, assets, claims), voiceover,
  subtitles for every narrated scene, sound direction, closing scene. Narration pace stays under
  the configured words per second; total duration within Step 06's range. Motion must explain
  something. Never present AI footage or a mock demo as real.
- **article:** the approved evidence URL, its title as published, why it matters, insights and
  the takeaway. No invented preview metadata.

## Creative briefs (Step 08)

One per required asset. Enough for Step 08 to produce the asset without redoing this reasoning:
purpose, communication objective, visual subject, information, the text locations it renders (all
of the asset's text), labels, hierarchy, relationships, diagrams, brand assets, illustrations,
authentic source assets, references, creative direction, factual restrictions, accessibility,
generation constraints (Step 06 route, whether AI imagery is allowed) and expected output.

Each brief is also the content brief for its asset. Together with the Step 05 strategy and the Step 06 decision, it
gives Step 08 the following:

| Brief element | Where it comes from |
|---|---|
| Main message | `communication_objective` |
| Audience | Step 05 |
| Format and the reason for it | Step 06 |
| Essential information | `information_to_communicate` |
| Supporting information for the caption | `caption_only_information` |
| Visual approach | `creative_direction` |
| Facts that must stay exact | `factual_restrictions` and claim mapping |
| Qualifications | Step 05 `information_selection.qualifications_kept` |
| What to leave out | `excluded_information` |
| Intended takeaway | `reader_takeaway` |

- Describe information and relationships, never colours, pixel sizes, fonts or templates ("four
  connected stages", not "four blue cards"). Step 08 designs each asset from scratch.
- `image_content_brief` only when Step 06 approved AI imagery: subject, environment, concept,
  objects, relationships, intended response, rendering, factual restrictions, text exclusions,
  brand asset requirements. No provider prompt: Step 08 writes that for the provider it uses.
  Never use generated imagery for logos, screenshots or real people and events.
- Give content direction, not design: Step 08 picks the layout archetype and Codex ImageGen the typography and
  colours. Describe structure (parts, steps, comparisons), never a scene or metaphor to illustrate.
- Image and carousel briefs are `structured` (`text_in_visual`): labels and exact figures for infographics,
  diagrams, charts and carousel pages. There are no editorial or decorative image briefs.
- An infographic brief also carries the `information_plan`: decide what the reader needs from the image alone
  before writing its text. The questions, the story-driven structure and the levels are in
  `references/visual-quality-standards.md` (sections 1–2); the image and caption split is in its section 6.

## Brand assets

List every real logo, product image or screenshot the content needs in `required_brand_assets`
(brand, type, purpose, authenticity required, preferred official source if known, restrictions if
known). Never invent a source URL. Retrieval is Step 08. When none are needed, say so in the brief.

**News about a brand uses its logo.** When the post is about a company, product or platform (a launch, update,
acquisition, outage, result), list that brand's logo with `asset_type: "logo"`, and the logos of other brands the
media names when they matter (for example both sides of a comparison). The parent brand is listed only when the post
is about it; a product with its own mark gets its own entry. Step 08 retrieves the authentic file from free keyless
providers and must use it; it is never drawn by the image model.

## CTA and hashtags

- CTA only when it helps, following `cta_strategy`: a practical action, a specific practitioner
  question or a pointer to the source. No bait, no promotion, no services.
- Hashtags per `writing_policy.hashtags` (currently a default of 0-3, not creator-supplied):
  specific to the topic and audience, none trending-but-unrelated. Zero is fine. Never claim a
  hashtag count improves reach.

## Sources

Keep the evidence URLs in `source_urls` and each required attribution in `source_attributions`.
Named sources are named in the content where their claim appears. Do not copy passages.

## Fallback

When Step 06 defined a fallback, describe in `fallback_requirements` how this content adapts to it
and which elements are reused. If the fallback changes the publishing format, set
`caption_revalidation_required: true`: the caption must be rechecked before publishing. Do not
write a second complete post.

## Self-review

Before finalize, review the draft as an editor against all twenty aspects in
`content_quality_review.checks` and revise what fails. They include a final content understanding check:
- Is the central message immediately clear (`message_clarity`)?
- Does it explain why the news matters (`why_it_matters_explained`)?
- Can a non-technical reader follow the main idea (`non_technical_clarity`)?
- Is it accurate (`factual_accuracy`)?
- Is every piece of information useful, with nothing left that could be removed (`information_usefulness`)?
- Is the format right (`format_compatibility`)?
- Do the caption and media work together (`caption_visual_consistency`)?
- Does the reader get a meaningful takeaway (`reader_takeaway`)?

If the content is confusing, overcomplicated or poorly structured, rewrite it before finalize. Record real revisions in `revisions_made`
and anything left in `residual_issues`. A failed aspect is refused by finalize: fix it, or block
the draft. This is the writing review only; Step 09 reviews the post and the produced assets.

## After finalize

Read `caption.md` and `summary.md` as a reader would. If the post is unclear, inaccurate in
meaning or generic, fix the draft and run `finalize --rerun`.
