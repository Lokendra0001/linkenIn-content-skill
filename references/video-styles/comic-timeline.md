# Video style: "Comic Timeline" (hand-drawn, bouncy, year-by-year story)

The video style (`"style": "comic-timeline"` in `media.json`). It is one of eight video styles: `photo`, `editorial-chapters`, `comic-timeline`, `blueprint-storybook`, `motion-reel`, `launch-film`, `saas-promo` and `signal-hud`. Step 08 section 4a says how to pick the
best fit for each story. This file defines only how the video looks, moves and sounds. The Step 07 content
decides the subject, the years, the number of scenes and what happens in each. Colours are **roles**, not fixed
values: pick a palette preset below or one that suits the topic, and write it in the composition plan.

## When to use it
- **Use it for** stories that unfold over years: a company's rise, a product's history, how a technology got here,
  an anniversary, a milestone that caps a long road.
- **Not for** a single-day announcement with no history (use `photo`), a two-sided dispute (use
  `editorial-chapters`) or a concept explainer (use `blueprint-storybook`).
- **Rotate:** never use the same style for three videos in a row.
- **Photos:** none. The `photo` style's minimum does not apply, and `video-media` accepts `"photos": []`.
- **Real brands, people and films:** plain lettering and generic art only. Never real logos, mascots, characters or
  likenesses in this style (this overrides the usual "brand news carries its logo" rule for this style only).

## 1. Format
- **Size:** the plan's `render.size`. 1080×1920 (9:16) is this style's natural size; 1080×1350 (4:5) and
  1920×1080 (16:9) also work. 30 fps.
- **Drawing:** frame by frame on one HTML `<canvas>` from a single `render(t)` function, inside the HyperFrames
  composition. `render(t)` must be deterministic: the line "boil" and every random value come from a seeded
  generator keyed on the frame number, never `Math.random()`. GSAP drives `t` on the paused timeline.
- **Scenes:** 4–8 scenes, about 8–11 s each (Step 07's `duration_seconds`), within the platform limits in
  `config/format-selection.yaml`.
- **Deliverables:** the MP4 is the post. The composition's `index.html` stays in
  `posts/<post>/compositions/<asset_id>/` and plays live in a browser.
- **End card:** the creator end card is mounted after the payoff scene as usual. Voiceover captions, if any, use the
  house caption band restyled in Permanent Marker on the CAPTION-BOX colour.

## 2. Colour roles
| Role | Use |
|---|---|
| PAPER | default background: a light warm or neutral tint, never pure white |
| INK | outlines and dark text: near-black or a very dark palette hue |
| SHADOW | headline drop shadows and hard box shadows: a dark warm or cool version of INK |
| HEAD-1, HEAD-2, HEAD-3 | three bold saturated headline colours; rotate them, at most two per scene; HEAD-1 is also the "active" colour (current year, stamps) |
| MOOD-DARK | deep background for night or "wow" scenes |
| MOOD-BRIGHT | vivid background for celebration or finale scenes (sunburst rays in two close shades) |
| MOOD-EARTH | textured ground or material for origin or building scenes |
| ACCENTS | 3–5 extra colours for props, tickets, confetti and glows |
| CAPTION-BOX | light box colour (white or a paper tint), with INK text |

- Headline colours contrast strongly with PAPER and with the mood backgrounds (the thick INK outline helps).
- At least 1 dark, 1 light and 3 bold colours, so the comic punch survives.
- A brand palette goes into HEAD-1/2/3 and ACCENTS; PAPER and INK stay neutral.
- Glows and gradients only on the hero object of each scene. Everything else is flat fills.

### Palette presets
| Preset | PAPER | INK | SHADOW | HEAD-1 / 2 / 3 | DARK | BRIGHT | EARTH |
|---|---|---|---|---|---|---|---|
| Classic comic (default) | `#F3EDE0` | `#141010` | `#2B1B12` | `#E8A524` / `#D93A2B` / `#3DBE5A` | `#2A2D4A` | `#F5B921` | `#B98A5C` |
| Retro pop | `#FFF4E6` | `#1A1423` | `#3B1F4A` | `#FF4F79` / `#2EC4B6` / `#FFBF1F` | `#1F1A4D` | `#FF8FAB` | `#C97B4A` |
| Ocean / tech | `#EEF6F8` | `#0E1A24` | `#13324A` | `#00A6FB` / `#FF6B35` / `#7BD389` | `#0B2545` | `#48CAE4` | `#6C757D` |
| Earthy / heritage | `#F5EBDC` | `#2A1E14` | `#4A2E1C` | `#C8553D` / `#F2A541` / `#588B8B` | `#2F3E46` | `#F6BD60` | `#8D6E4F` |
| Neon night | `#F1F0FF` | `#0D0B1A` | `#2A1B4D` | `#FF2E93` / `#00F0B5` / `#FFE14D` | `#120E2B` | `#B14CFF` | `#5A4A7A` |

Tech news usually suits Ocean / tech or Neon night; don't reuse the previous comic video's preset.

## 3. Typography
- **Headlines: Luckiest Guy** (`assets/fonts/LuckiestGuy-Regular.ttf`, Apache 2.0), chunky bubbly caps, 100–190 px.
  - Thick INK outline (about 15% of the size), an offset SHADOW drop, and a soft white shine band across the upper third.
  - Slight alternating tilts. Short, punchy and conversational; exclamation marks welcome.
- **Textured headline (optional, once per video):** letters filled with a material pattern (dirt, brick, metal,
  grass…) in MOOD-EARTH tones.
- **Captions: Permanent Marker** (`assets/fonts/PermanentMarker-Regular.ttf`, Apache 2.0), 44–50 px, 1–2 lines, in
  a CAPTION-BOX with a 7 px wobbly INK outline, a hard SHADOW offset and a slight tilt. Captions carry the facts.
- **Small tags** (dates, labels): Luckiest Guy at 54–60 px, in a HEAD colour or white.
- Load both fonts with `@font-face` and wait for `document.fonts.ready` before the first `render(t)`.

## 4. Fixed frame
- **Timeline bar at the top:** a rounded strip (CAPTION-BOX colour on light scenes, a dark tint of MOOD-DARK on dark
  scenes) with a wobbly INK outline.
  - Year dots and short labels ('18 … '26); the active year is in HEAD-1.
  - A small topic-matched icon (globe, rocket, car, chip…) hops along the line to the active year at each cut, with
    an overshoot bounce.
- Headline zone just below the timeline, hero art in the middle, caption in the bottom 15%.

## 5. Illustration style
- **Boiling lines:** smooth curves through points with about 2 px random wobble that changes about 8 times per second
  (seeded per frame group), so lines "boil" like a cartoon.
- Thick INK outlines: 7–9 px on main objects, 4–6 px on details. Flat fills plus one glow or gradient on the hero
  object. Halftone dot patches in a slightly darker tint of PAPER. Light paper grain over everything.
- **Recurring props:** crane, wireframe or shovel (building); fireworks, confetti and sunburst (celebration); ticket
  stubs; posters; rainbows; roads; skylines; stars.
- **Stamp:** a double-bordered rounded rectangle in HEAD-1 with bold display text and a sub-line, a semi-opaque
  PAPER backing and a tilt of about −10°.
- **Card stack:** 3–5 wide cards, each in a different ACCENT or HEAD colour.

## 6. Motion (bouncy and punchy)
- Overshoot (back-out) easing on almost everything.
- **Headlines pop:** scale 0 → overshoot → 1 over 0.45 s with an untilt, staggered 0.4–0.5 s apart.
- **Big beats stamp:** scale 2.4 → 1 plus a quick shake.
- **Cards slide** in from off-screen, staggered about 0.55 s apart.
- **Hero objects** grow, build or light up over 1–2 s.
- **Ambient life throughout:** twinkles, swings, drifting confetti, rotating rays, pulsing glows.
- **Captions** pop up from below 2–4 s into each scene.
- **Quick cuts between scenes:** a 2-frame white flash plus a 108% → 100% punch-in. Fade to black only over the last
  0.8 s before the end card.

## 7. Sound
- **Music:** `render.music = {"mood": "bright", "bpm": 140}` (or `"confident"` for a tense middle). The local
  synthesizer makes an upbeat electronic bed, not a real rock band: it has no guitars or crash cymbals. Shape the
  story with the sound effects and the cuts instead.
- **Sound effects** from the bundled library (`video.sfx_library`), synced to the visuals:
  - `whoosh-short.mp3` on headline pops and card slides;
  - `impact-bass-1.mp3` (thump) on stamps;
  - `riser.mp3` into `impact-bass-2.mp3` for fireworks (the library has no whistle);
  - `pop.mp3` on captions;
  - `click-soft.mp3` or `ping.mp3` on timeline hops (the library has no "boing");
  - `sparkle.mp3` and `pop.mp3` for the finale confetti.
- Music fades out with the final frame.

## 8. Content
- One scene per milestone, in chronological order, each tied to a timeline year.
- **Headline = the emotion of the moment. Caption = the verified fact** (from Step 07's claims).
- Only the Step 07 facts. Never invent dates, numbers or quotes.
- **The last scene is the payoff:** MOOD-BRIGHT background, confetti, the biggest headline.

## Reference
`comic-timeline-reference/`: the post-quantum news video made in this style at 4:5, Ocean / tech preset (`index.html`, `build.py`, `reference-video.mp4`). Read it before building a new one.
