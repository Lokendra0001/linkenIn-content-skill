# Video style: "Editorial Chapters" (dark, serif, two-sided story)

The video style (`"style": "editorial-chapters"` in `media.json`). It is one of eight video styles: `photo`, `editorial-chapters`, `comic-timeline`, `blueprint-storybook`, `motion-reel`, `launch-film`, `saas-promo` and `signal-hud`. Step 08 section 4a says how to pick the
best fit for each story. This file defines only how the video looks,
moves and sounds. The Step 07 content decides the topic, how many chapters there are, what each card says and how
long each chapter runs. Everything is built in code (HTML/CSS/SVG + GSAP in the HyperFrames composition), and the
usual HyperFrames contract still applies: deterministic, one paused timeline, frame 0 is the thumbnail.

## When to use it
- **Use it for** stories with two sides: a rivalry, a lawsuit, a deal that changed hands, a company against a
  regulator, before/after, promise/reality, two products, two countries. Also for stories that unfold in dated
  steps (a timeline of decisions).
- **Use `photo` for** launches, products, people and places where real photos carry the news; use
  `blueprint-storybook` for explainers of a concept.
- **Rotate:** never use the same style for three videos in a row.
- **Photos:** this style needs no photos. The `photo` style's minimum does not apply, and `video-media` accepts
  `"photos": []`. Real logos may still appear small in the prologue key, from the logo providers only.

## 1. Format
- **Size:** the plan's `render.size`. 1080×1920 (9:16) is this style's natural size; 1080×1350 (4:5) and
  1920×1080 (16:9) also work. On 4:5, scale the y positions below by 1350/1920. 30 fps.
- **Structure:** Prologue → Chapter 01…N → Epilogue (closing card). Usually 3–6 chapters, as the content needs.
  Each chapter is one Step 07 scene; the prologue and the epilogue are scenes too.
- **Length:** about 15–20 s per chapter, 5–8 s for the prologue, 15–20 s for the closing card (Step 07's
  `duration_seconds`). Keep the whole video within the platform limits in `config/format-selection.yaml`; if the
  story needs more chapters than fit, merge chapters rather than rushing the cards.
- **End card:** the creator end card is mounted after the epilogue as usual. If there is a voiceover, its captions
  use the house caption band restyled in Space Mono (uppercase, off-white on the card fill).

## 2. Colour system
| Element | Value |
|---|---|
| Background | near-black `#0B0F0E` |
| Atmosphere | a soft radial glow at top-left in Side A's colour (about 16% opacity, slowly breathing); a warm brown `#3A2418` gradient rising from the bottom 40% of the frame |
| Text | off-white `#ECE8E1`; muted labels `#8C948F`; faint labels `#4A524E` |
| Cards | fill `#121816` at about 92% opacity, 1.5 px border `#232D2A` |
| Side A | teal `#4FD1A5` |
| Side B | orange `#E9845A` |
| Neutral tags | `#B9B3A8` |

- **Two-sided colour coding is the heart of the format.** Any name, company or thing belonging to a side is always
  written in that side's colour, in italics, wherever it appears. Neutral parties stay off-white.
- **Not a rivalry?** The two sides can be any pair: before/after, us/them, theory/reality, two products, two
  countries. Name the pair in the composition plan.

## 3. Typography
- **Serif: Lora** for all headlines and body text, loaded with `@font-face` from `assets/fonts/Lora-Variable.ttf`
  and `assets/fonts/Lora-Italic-Variable.ttf` (OFL). Italics carry the emphasis: the twist word, the key verb, the
  side names.
  - Chapter headline: 76 px, short (3–6 words), ending in a full stop, with one italic phrase
    ("One win, *one loss.*").
  - Card body: 36 px, line height 50, 1–3 sentences.
  - Closing line: 100–110 px.
- **Monospace: Space Mono** for all labels: ALL CAPS, letter-spaced about 2 px, 16–22 px. Used for the series
  header, chapter number, chapter name, date range, tag badges, sources and the meter label.
- The 28 px HyperFrames minimum applies to body text; 16–22 px is only for these short mono labels.

## 4. Fixed frame (on screen the whole time)
- **Top left:** series header in mono (e.g. "A × B"), with a smaller, fainter subtitle under it
  (e.g. "A RIVALRY IN CHAPTERS").
- **Top right:** the chapter counter, "01 / 04" (or "END" on the closing card).
- A 1 px hairline divider under the header row.
- **Bottom:** the relationship meter (section 6).
- **Above the meter:** one line of sources in small mono, "SOURCES · OUTLET · OUTLET · OUTLET".

## 5. Chapter layout (top to bottom, 1080×1920)
- Mono "CHAPTER 0N — NAME" (bold, muted) at y ≈ 280.
- Mono date range under it ("MAR 26 — SEP 25, 2026").
- Serif headline (1–2 lines) at y ≈ 420.
- 2–4 content cards stacked under it, full width minus 64 px margins, 22 px gaps between them:
  - 22 px rounded corners and 36 px padding;
  - at the top left of each card, an outlined pill tag badge: mono bold 17 px, 1.6 px outline, no fill;
  - the tag names who or what the card is about (SIDE A, SIDE B, BOARD, COURT, WHY, NOTE, REAL, AI-GENERATED…),
    in the side's colour or neutral;
  - card text starts with a date or anchor when relevant ("Nov 17: …").
- The sources line appears last.
- **Prologue:** a large serif two-line opener (e.g. "Two founders. *One widening gap.*"), then a key with a coloured
  dot and serif name for each side, plus a mono label (organisation or role) in that side's colour.
- **Epilogue (closing card):** one setup question in serif, 1–2 context cards, then a big closing statement with
  the key word in italics.

## 6. Relationship meter (signature element)
- Two glowing dots, Side A's colour on the left and Side B's on the right, about 13 px radius with a soft halo.
  They pulse gently and out of sync.
- A dotted line joins them (off-white at about 35%, 2 px dots).
- A centred mono label above it ("THE GAP", or whatever fits: "THE DISTANCE", "THE DEBT", "THE LEAD", "TRUST").
- Small mono name labels under each dot, in its colour.
- Each chapter sets a meter value from 0 to 1, written in the composition plan per scene. At chapter start the dots
  ease to their new spread over about 2 s. The spread can grow, shrink or snap back as the story says.
  **Never jump it; always glide.**

## 7. Motion
- Everything appears one line or card at a time: an ease-out (cubic) fade plus a 16–26 px upward drift over
  0.8–1 s, then it holds still. Nothing loops except the ambient glow, the meter pulse and the grain.
- **Rhythm inside a chapter:** label at 0.1 s, headline at 0.5 s, cards at about 1.6 s, 4.4 s, 7.2 s and 10 s
  (about 2.8 s apart, for reading time), sources after the last card.
- **Chapter exit:** the whole chapter fades out over 0.7 s (ease-in-out), with no slides or wipes. The next one fades
  in on the same background.
- **Finish:** fade to black over the last 1.5 s before the end card.
- Very light film grain (about 2–3% noise) for texture. No other effects: no zooms, shakes, glitches or particle
  bursts.
- **This style is the exception to "nothing still for more than about 2 s".** Cards hold so they can be read, but
  the frame is never dead: the glow breathes, the meter pulses and the grain moves, and a new card lands about every
  2.8 s. The still-picture check still applies to the whole frame.

## 8. Sound
- **Score:** `render.music = {"mood": "ambient", "bpm": 70}` (bpm is ignored for this mood). It is synthesized
  locally by `video.music_bed`, at about −20 dB average:
  - slow, warm pad chords (8 s each, long attack and release, low-passed);
  - a soft felt-piano note every 3.5 s, alternating channels;
  - gentle reverb and a faint air hiss;
  - a 2.5 s fade in and out.
- **Chapter changes:** a soft low swell under each one, from the bundled library (`impact-bass-1.mp3` or
  `impact-bass-2.mp3`, low-passed and at a low volume so it reads as a swell, not a hit).
- No drums, no risers and no sound effects on text.
- **Voiceover:** if the story gets one (`voiceover.use`), duck the score under it as usual.

## 9. Content
- Use only the Step 07 facts. Never invent dates, numbers or quotes.
- Quotes stay word for word, short (under 15 words) and in quotation marks inside cards.
- Every chapter lists its sources (the outlets behind its claims, from Step 07's claim mapping).
- For real people or contested topics: present each side's position in its own words, include outcomes that cut
  both ways, and keep headlines factual rather than mocking.
- One idea per card and 1–3 sentences per card. Headlines stay short; detail goes in the cards.

## Reference
`editorial-chapters-reference/`: the post-quantum news video made in this style at 4:5 (`index.html`, `build.py`, `reference-video.mp4`). Read it before building a new one.
