# Content Strategy Guidelines (Step 05)

Read before writing strategy decisions. A strategy tells Step 06 (format) and Step 07 (writing)
what to say, for whom, why, and within which factual limits. It is not the post.

## Start from the evidence, not the headline

1. Read the Step 04 handoff: supported claims, attributions, limitations, excluded claims,
   freshness constraints, content opportunity.
2. Open the Step 03 evidence documents listed in `strategy_context.json` when the angle needs
   detail the handoff does not carry. Note what is reported, by whom, and what is not known.
3. Write `topic_analysis`. Understand the news before planning anything; never just summarise the article:
   - `what_happened`: exactly what happened;
   - `what_changed`: what is different from before;
   - `why_it_matters` and `underlying_significance`;
   - `who_is_affected`;
   - `how_it_works`: how the technology, product or solution works, in plain words;
   - `benefits_and_limitations`: practical benefits and real limitations;
   - `value_for_audience`: what the audience should understand or learn;
   - `why_read_this`: why someone should spend time on this post;
   - `what_is_not_known`.

   When the article does not explain enough (how it works, what changed, limitations), use `collect` for
   authoritative sources. Keep verified facts, company claims (attributed: "GitHub says…"), predictions and
   professional opinion apart, using the statement types below.

## Information selection

Choose information by its importance, relevance and usefulness to the reader, not because it appears in the
article. Record it in `information_selection`:
- **`prioritized`:** the main announcement, important changes, meaningful statistics, practical use cases,
  technical explanation where relevant, real-world impact, important limitations and actionable takeaways.
- **`removed`** (each with a reason): unnecessary background, repetition, irrelevant statistics, marketing
  language, unverified claims, excessive jargon, and anything that does not improve understanding.
- **`qualifications_kept`:** context or qualifications that would change the meaning if dropped. These are never
  removed.

## Explain it simply

The post must work for technical and non-technical professionals alike, and the reader should not need the
original article to understand the development:
- simple, natural, professional English;
- explain unfamiliar terms;
- use examples, comparisons and analogies where they help;
- break complex ideas into small parts;
- explain how something works, not just its features;
- stay technically accurate while simplifying.

## Storytelling

Choose the shape that communicates this news best and record it in `content_structure.structure`. Useful shapes,
none of them mandatory:
- problem → solution → impact;
- before → after;
- announcement → explanation → practical implications;
- traditional approach → new approach;
- how it works → benefits → limitations;
- research finding → evidence → key takeaway.

They are options, not templates.

## Objective and audience

- Pick one primary objective that the topic naturally serves (inform, explain, teach, analyse
  business implications, support a decision, challenge a misconception, invite discussion). Add a
  secondary objective only when it changes what the post does.
- Do not force education, promotion or lead generation onto every post.
- Choose the primary audience from `creator.target_audience`. Name the problem they have, their
  likely knowledge level, why the topic matters to them and the useful outcome they should get.
  A secondary audience is optional; say who the post deliberately does not try to serve.

## Angles

Write at least three genuinely different angles (different approaches, not rewordings). Rate
each 1-5 on creator relevance, audience value, originality, evidence availability, practical
usefulness, professional suitability, timeliness and engagement potential, with a note per
rating. List the claims each angle needs and its evidence gaps.

Select the angle that is most useful *and* fully supportable. A sensational angle, or one that
needs speculation about causes, motives or people, loses to a well-evidenced practical one.
If the selected angle has evidence gaps, record how each is resolved:

| Resolution | Meaning |
|---|---|
| `resolved_with_additional_claim` | A new claim quotes a fetched document verbatim (below). |
| `angle_narrowed` | The post no longer says it, or says it as clearly labelled interpretation. |
| `left_out` | The point is dropped. |

## Additional evidence

Use Step 03 evidence documents first; they often contain detail that was not turned into claims.
When an authoritative page is still missing (an official notice, documentation), request at most
four URLs per post with `collect`. Never repeat research or verification.

An additional claim needs a verbatim excerpt from a document with usable text, an attribution
("as reported by ..."), an independence note (do sources repeat one origin?), and must be used
somewhere in the strategy. Never rebuild an excluded claim in different words.

## Statement types

Every point in `content_structure` declares what kind of statement it is:

| Type | Rule |
|---|---|
| `verified_fact` | Cites approved claim IDs. Keep qualifications and attributions. |
| `technical_explanation` | General, well-established knowledge; no news facts without claim IDs. |
| `professional_recommendation` | Advice framed as advice, not as something that happened. |
| `editorial_interpretation` | The creator's reading, phrased as a view. |
| `prediction_or_uncertainty` | Clearly uncertain; never a forecast stated as fact. |

The creator has supplied no experiences or opinions unless `creator.authenticity` says so.
Perspective comes from expertise-grounded analysis ("for teams building on X, the risk is ..."),
never from invented stories, clients, results or first-person claims.

## Message, structure, hook and CTA

- One primary message the reader can repeat in a sentence. Up to four supporting messages that
  serve it. One takeaway and concrete practical implications.
- Choose the structure the topic needs (event → lessons → actions, problem → explanation →
  solution, finding → interpretation → limits, ...). Each section has a purpose, the information
  it carries, its points and the value it gives the reader. Write instructions, not copy.
- Hook direction: anchored in an approved claim or a real professional problem. No fabricated
  statistics, fake urgency, fear, generic AI openers or claims the body does not support. A real,
  verified deadline is not fake urgency, but do not dramatise it.
- CTA only when it serves the objective: a practical action, a specific discussion question, or
  checking the source. No engagement bait, no "DM me", no service promotion unless configured.

## Tone, depth and visuals

- Tone comes from `content_preferences.voice` adjusted to the topic: e.g. respectful and
  practical for a company shutdown, explanatory for a technical concept. List what to avoid.
- Describe complexity and depth for Step 06: number of key concepts, logical stages, whether
  examples or visuals would help, whether it can be concise. Do not choose a format or length.
- Name information that would communicate better visually (timeline, checklist, decision
  framework, workflow, comparison) and the claims it would show. No layouts, sizes, colours,
  fonts or templates.

## History, safety and blocking

- Compare with `history.recent_strategies` to avoid repeating angles, hooks and lessons. When
  history is partial or unavailable, say so in `history_assessment`; never claim to have checked
  posts that were not accessible.
- Review for misleading interpretation, allegations, sensationalism, speculation, political
  controversy, exaggerated AI capability, incorrect technical advice, fake experiences and
  promotion. Record risks and their mitigations.
- High brand risk is never `ready`. If no responsible angle exists, write a `blocked` strategy
  with the reason. Never produce a strategy just to fill the daily slot.

## After finalize

Reread each `content_strategy.json` as an editor: does every verified fact trace to an approved
claim, does the angle say only what the evidence supports, and would a reader learn something
beyond the source? Correct the decisions and run `finalize --rerun` if not.
