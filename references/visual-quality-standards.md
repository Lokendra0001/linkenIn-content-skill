# Visual Quality Standards: Infographics

Every image post is an infographic (technical diagrams and data visualizations included). Editorial images,
illustrations, realistic or product pictures and announcement graphics are not produced: a decorative picture does
not carry the news. When structure would not teach anything, the post is text, video, a carousel or a link instead.

This is the permanent bar for every infographic (an asset with `"infographic": true`). Step 07 plans the information
against it (`information_plan` in the creative brief), Step 08 writes the prompt from that plan and picks the best
candidate, and Step 09 inspects the actual image against it. Other formats (text, PDF carousel, video, article link)
keep their own rules in Steps 08 and 09.

The goal is the most meaningful information with the least necessary text. **Minimal is not the same as
insufficient**: an attractive image that leaves the reader asking "so what happened?" has failed, and so has a
complete one that reads like a document.

## 1. Information sufficiency (Step 07, `information_plan`)

Before anything is designed, decide what a reader needs to understand the story from the image alone. Answer each
question for this topic, then place the answer on the image, in the caption, or nowhere:

| Question | Ask |
|---|---|
| `what` | What happened, or what is introduced? |
| `why` | Why does it matter? |
| `how` | How does it work, or how did it happen? |
| `who` | Who is affected or benefits? |
| `impact` | Consequences, opportunities or risks. |
| `action` | What should the reader do? |
| `evidence` | Which verified statistic, example or fact supports it? |

These are analysis, not mandatory sections: a question that doesn't matter for the topic is `omitted` with a
reason. Two things are always on the image: **what** happened, and **why it matters** (`why` or `impact`). The
`standalone_test` states what a reader understands without the caption; if that is thin, the plan is thin.

Answers come only from approved claims (Step 05 `information_selection.prioritized`, Step 07 claim mapping). A
question that has no verified answer is `omitted`, never filled with a guess.

## 2. Structure chosen per story (Step 07 → Step 08)

`story_type` names the kind of story, and the structure follows from it. Typical shapes, adapted, never copied:

| Story | Often needs |
|---|---|
| Technology announcement | What is new, the capabilities, what improved, the practical impact |
| Security incident | The incident, how exposure happens, what is affected, impact, what to do |
| Technical concept | Architecture, how it works, an example, where it applies |
| Product comparison | Capabilities side by side, differences, use cases, trade-offs |
| Research report | Key findings, a chart, the evidence and its limits, implications |
| Tutorial | Steps in order, what each looks like, the expected result |
| Industry trend | Figures, a timeline or comparison, what comes next |
| Product launch | The product, its capabilities, what sets it apart, availability |

The `structure` lists the sections in reading order, each with a **level**:

- **primary:** the main message: the headline and, if there is one, the key finding. One focal point.
- **secondary:** explanation, mechanism, important figures, impact.
- **supporting:** examples, context, recommendations, the source line.

Every section states its `purpose` (what the reader understands from it). Every piece of text on the image belongs
to exactly one section: text that has no place is filler and is removed. A section with neither text nor a meaningful
visual is dropped.

## 3. Visuals explain, they don't decorate

Each major visual has a stated job (`visual` in its section): a workflow or architecture diagram, a process, a
before/after, a timeline, a chart of verified figures, a comparison, a relationship map, an authentic logo or product
screenshot, or a simple flat icon that stands for a real element of the story.

Show the relationship, not just the topic. A security story draws the vulnerable application, the exposed
credentials and the path to unauthorized access, not a padlock beside a paragraph. If removing a visual would not
change what the reader understands, it is decoration: replace it with one that explains, or give the space to
information.

## 4. Density and detail

An infographic is worth saving because it holds the details. Thin is the more common failure than crowded.

- **At least three content sections under the headline**, each answering a different question (for example what
  happened, how it works, what to do), each with its own kind of visual.
- **Specifics in every section:** the numbers, names, dates, versions, parts and steps from the approved claims.
  A section is never just a one-word heading and a short note when the claims hold more. As a guide, a news or
  technical story carries about 15–25 separate labelled facts on the image.
- **Diagrams are labelled:** every node, arrow, bar and stop says what it is, so the visual itself carries detail.
- Use the whole canvas: no oversized headline or number crowding out the explanation, no big empty areas, no
  repeated information, no generic statements, nothing invented to fill space.
- Still scannable: groups are clearly separated, the primary message reads in two seconds, and the detail rewards
  a closer look. When the claims hold less than three sections of substance, the story is not an infographic
  (Step 06: text or video).

## 5. Text

- Short headings, meaningful labels, one or two short lines where a label is not enough; no paragraphs.
- Concrete words, no marketing language; explain an unfamiliar term in a few words.
- Not everything equally prominent: a quick scan gets the primary message, a closer read gets the rest.
- Readable on a phone in the feed (judged on the actual image, Step 09).
- Shorter never at the cost of accuracy: qualifications and hedges stay exactly as Step 07 wrote them.

## 6. Image and caption

| The infographic | The caption (Post Description) |
|---|---|
| The central story and the key facts | The full description: deeper context and every detail |
| Relationships and mechanisms, drawn | Implications and perspectives |
| The practical takeaway | Source links, discussion |
| Understandable on its own | Never needed to decode the image |

Never paste the caption into the image; never make the image so minimal that only the caption explains it.

## 7. Accuracy, logos and attribution

- Every fact, date, figure, capability and recommendation is a verified claim, worded and hedged as in Step 07. No
  invented statistics or capabilities. Simplifying a visual must never change the meaning.
- A chart shows only verified numbers, with honest scales; a diagram shows only relationships the sources support.
- **Authentic logos.** News about a brand carries that brand's real logo, retrieved and approved in Step 08 and
  composited exactly or given to the model as a reference. The model never draws a logo from memory. A brand with
  no authentic logo is shown by name in plain type. A wrong or invented logo is a critical `fake_logo` issue.
- News and research infographics carry a small, readable `Source: …` line with the source names only (no dates,
  no URLs). In a video the source shows once, briefly, then fades out.
- No leaked instructions: prompt words, ratios, section names or directions never appear as text in the image.

## 8. Design: it must look designer-made, not generated

The infographics that do well on LinkedIn (system-design diagrams, cheat sheets, X-vs-Y comparisons, roadmaps,
tool-stack maps) are **clean vector information design with a little depth**: built on a grid, on a plain
background, with polished illustrations that have a light 3D or isometric feel. Two failures sit on either side:
the painted scene (looks generated) and the flat text slide (looks like a document). The target is between them.

**Always**

- **A neutral ground.** White, off-white, a very pale tint or a single dark neutral, and a visible grid: aligned
  columns and rows, equal margins and gutters, one corner radius.
- **Colour as accent, never as the canvas.** One bright accent (plus at most one supporting colour) on about
  10–20 % of the page: the highlight word, badges, the key tile, parts of illustrations. A saturated colour never
  fills the whole background (a full yellow page tires the eye, even for a security warning).
- **Typography chosen per post** from `references/typography-library.md`: the story, layout, audience and tone
  decide the faces (editorial italic, elegant serif, modern sans, light, handwritten, technical), and each role
  (headline, key phrase, section headings, body, statistics, labels) gets its own treatment. Never a bold black
  sans headline by default, never a condensed poster face, never one heavy weight for everything.
- **A restrained neubrutalist finish.** A few key elements (the hero card, the stat tiles, number badges, one
  callout: about three to six per page) get a solid dark outline about 2 px wide, a flat accent or white fill and
  a hard offset shadow with no blur. Everything else stays open. This gives the page its punch.
- **Whitespace separates sections, not boxes.** Most sections sit directly on the ground, divided by spacing, a
  heading and at most a hairline. Never box every section, never nest boxes, never a border around the page.
- **Illustrations with light depth, in one consistent style:** clean vector objects with a soft 3D or isometric
  feel (a server, a laptop, a key, a document, a stack of layers), flat fills in two or three tones, a clean dark
  outline that matches the neubrutalist elements. Lively, never photoreal.
- Small touches of life: arrows that show flow, a tilted hero object, layered cards, a marker underline on one
  headline word. A few, placed where they point at meaning.
- Authentic logos, small and inline (beside the headline or inside their tile). A transparent logo is overlaid
  with `"chip": false` at about 0.08–0.10 of the width; a large white plate in a corner looks pasted on.
- 4:5 portrait by default (`aspect_ratio: "4:5"`; codex-imagegen makes a true 4:5, for example 1122×1402). The
  creator footer is added below it in Step 08.

**Never** (each one is the reject flag `ai_generated_look`)

- A painted, photoreal or cinematic scene: landscapes, rooms, skies, a full-bleed picture behind the content.
- Photoreal or heavily rendered objects (metallic gold, chrome, glass, realistic materials), people, characters
  or mascots.
- Glow, light streaks, lens effects, neon, glossy or glass surfaces, embossed lettering, blurry dark shadows.
- Gradient or textured backgrounds, paper grain, noise, fine detail spread across the whole image.
- Decorative props that explain nothing: plants, coffee cups, sparkles, robots, rockets, glowing brains.
- Mixed illustration styles on one page, ornate lettering, text on ribbons or brushstroke banners.
- A picture that carries the story with labels stuck on top. The structure carries it.

**Never a text slide either** (`text_only_layout`). A headline over rows of text with a small icon each is not an
infographic.

- **Balance.** Text and visuals share the canvas about equally. Text takes half or a little more (roughly 50–60 %),
  visuals the rest (roughly 40–50 %). Visuals never drop below about a third, and they never crowd the text out.
- **A hero visual.** One main labelled diagram or illustration near the top shows the story's central idea (the
  system, the flow, the before and after, the chart).
- **Every section has its own visual:** an illustration, mini-diagram or chart sized to be seen, next to its
  heading and lines.
- **Several kinds of visual on one page:** for example a labelled flow diagram, a row of stat tiles, illustrated
  step cards, a timeline. Sections are visibly distinct, not identical rows.
- **Enough words to teach** (section 4): headings, one or two short lines, and labels on the diagram parts.

**Variety: no two infographics look alike.** The bar above is fixed; the look inside it changes every time. For
each infographic Claude chooses four things for the topic, and the combination differs from the previous two
infographics (open their final images in the earlier runs first):

- **Typography.** A direction and pairing from the typography library, chosen for this story and different from
  the previous two infographics unless the topics are related.
- **Palette and ground.** A light or dark neutral ground; the accent taken from the topic (a brand's own colour
  when the story is about that brand). Not the same blue-on-white each time.
- **Illustration flavour.** Soft 3D objects, isometric blocks, line art with one fill colour, cut-paper shapes,
  blueprint or schematic lines, a whiteboard sketch. One flavour per image.
- **Layout archetype** (below), and its arrangement: stacked sections, a centre hub with spokes, two columns, a
  winding path, a big chart with side notes.

Variety never loosens the rest: the detail (section 4), the balance of text and visuals, and the Never list hold
for every look.

**Layout archetypes.** Pick the one the story needs (Step 07 `story_type`). They are structures, not templates:

| Archetype | Use for | Looks like |
|---|---|---|
| Cheat sheet grid | A concept with several parts, a framework | Title, a hero diagram, then 4–9 cells, each a flat illustration or mini-diagram, a label and a line |
| System or flow diagram | How it works, how it happened | Labelled boxes joined by arrows, numbered steps, small logos on the nodes |
| X vs Y comparison | Two products, before and after | Two columns with the same rows, differences marked in the accent |
| Numbered steps or checklist | What to do, a tutorial | A labelled diagram of the situation, the key figures, then numbered illustrated cards joined by a path: illustration, heading, one or two lines |
| Timeline or roadmap | Dated events, a rollout | One line with dated stops, a short label at each |
| Stack or ecosystem map | Tools, a market, layers | Grouped tiles of logos and names under headed bands |
| Chart-led stat | Verified comparable numbers | One honest bar or line chart, the key figure called out |
| Whiteboard sketch | An idea or mental model | Hand-drawn marker lines on white, two or three marker colours |

Prompts describe the content, the archetype and this bar. The Step 08 candidates are different archetypes or
arrangements of the same content, never different rendering styles.

## 9. Review rubric (Step 08 candidates and Step 09)

Every infographic is scored on the actual image, never on its prompt or plan. Each criterion is scored 0–10 and
weighted (`config/quality-assurance.yaml`, `infographic_review`):

| Criterion | Weight | Asks |
|---|---:|---|
| `factual_accuracy` | 20 | Every fact, figure, date and qualification exactly as verified? |
| `information_completeness` | 20 | Does the image deliver the plan: what, why it matters, and the planned answers? |
| `visual_communication` | 15 | Do the visuals explain relationships and mechanisms rather than decorate? |
| `readability` | 15 | Every word legible on a phone, plain language? |
| `visual_hierarchy` | 10 | Primary, secondary and supporting levels clear; a natural reading path? |
| `layout_and_space` | 10 | Canvas used well, no wasted or cramped areas, nothing oversized for its value? |
| `practical_value` | 10 | Would a professional find it worth reading, saving or sharing? |

The weighted score must reach **85/100**. Regardless of score, the image is rejected when any of these is true:
`unsupported_or_incorrect_fact`, `missing_essential_information`, `unreadable_text`, `overlapping_or_clipped`,
`misleading_visual`, `incorrect_logo`, `excessive_decoration`, `ai_generated_look` (anything on the Never list in
section 8), `text_only_layout` (mostly text with small icons: no hero visual, visuals under about a third of the
canvas), `thin_detail` (fewer than three content sections, or sections without the specifics the claims hold),
`off_style` (typography that fails the review in `references/typography-library.md` section 7: a condensed
poster face, everything in one heavy weight, script or handwriting on dense text, type that ignores the plan; a
saturated colour filling the canvas; most sections boxed or heavy borders everywhere), `differs_from_plan` (the image does not show what the plan and brief intended). A rejected image is revised: name the specific problems, fix the content or the visual
structure (Step 07 plan, Step 08 prompt), and generate again. `ai_generated_look` is fixed by a fresh generation
from a corrected prompt, never by editing the painted image.
