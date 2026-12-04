# Video style: "Problem → Product → Promise" SaaS promo (glassy, punchy, 10–20 s)

The video style (`"style": "saas-promo"` in `media.json`). It is one of eight video styles: `photo`, `editorial-chapters`, `comic-timeline`, `blueprint-storybook`, `motion-reel`, `launch-film`, `saas-promo` and `signal-hud`. Step 08 section 4a says how to pick the
best fit for each story. This file defines only how the video
looks, moves and sounds. The Step 07 content decides the product, the "pain" items, the features and the brand.
Colours are **roles**: use the product's brand colours or pick a palette that suits it, and write it in the
composition plan. Built as one HyperFrames composition on one paused GSAP timeline (deterministic, frame 0 is the
thumbnail).

## When to use it
- **Use it for** short, punchy news about a product's offer or pricing: a bundle, a price cut, a free tier, a
  one-time licence, "replaces N tools", a consolidation story.
- **Prefer `launch-film`** when the news is what the product does (features in action), and the other styles for
  disputes, histories, explainers and photo stories.
- **Rotate:** never use the same style for three videos in a row.
- **Photos:** none needed; `video-media` accepts `"photos": []`.
- **The product is someone else's.** This is news, not our ad: no "we", no "our", no "buy now" of our own. The
  sign-off shows the product's real logo (from the logo providers only, never drawn) and its real URL, then the
  creator end card follows. If no approved logo exists, use the wordmark in type, never a drawn mark pretending to
  be the logo; the geometric brand mark in beats 2 and 6 is then a neutral symbol, not a fake logo.

## 1. Format
- **Size:** the plan's `render.size`. 1080×1920 (9:16) is this style's natural size; 1080×1350 (4:5) for the feed
  and 1920×1080 (16:9) also work. 30 fps.
- **Length:** 10–20 s (default 15 s) before the creator end card.
- **Safe area (9:16):** text and key visuals inside the central 1080×1500 zone (about 210 px clear top and bottom);
  headlines at most 2–3 short lines, elements stacked. On 4:5, keep 90 px clear top and bottom.
- Voiceover captions, if any, use the house caption band in Space Mono uppercase inside the safe area.

## 2. Structure (6 beats, 2–3.5 s each; drop or merge beats for shorter cuts)
Each beat is one Step 07 scene.
1. **The pain:** dark background. Headline naming the problem ("Another subscription."), the pain word in
   ACCENT-HOT. Glass item cards float around it, each with a coloured icon and a red cost. A running cost pill counts
   up to a total.
2. **The turn:** a brand mark glowing in PRIMARY over a perspective grid with drifting particles, plus a small mono
   label ("MEET THE BUNDLE").
3. **The product:** a white product card on a vivid 3-stop GRADIENT: logo tile, product name, tagline, a small info
   row ("BILLING · ONE-TIME").
4. **The proof:** "All the [audience] essentials." with the key word in PRIMARY, over blurred, tilted generic UI
   mockups. Feature chips pop in, staggered.
5. **The promise:** light background, big serif two-liner ("Pay once. Use forever."), the promise word in PRIMARY
   italic over a faint outline symbol (∞, checkmark, shield…), plus a small mono sub-line.
6. **The sign-off:** the logo assembles on white, with the wordmark and tagline, and the real URL in small mono.

## 3. Colour roles
| Role | Default | Use |
|---|---|---|
| DARK-BG | `#0A0D1A` | pain and turn scenes |
| LIGHT-BG | `#F3F1FB` (pure white for the sign-off) | promise scene |
| PRIMARY | `#2F6BFF` | logo glow, grid, key words, progress bar (the product's brand colour when known) |
| ACCENT-HOT | `#F0346E` | the pain word; cost numbers in warning red `#FF4D5E` |
| GRADIENT | `#F59A3C → #EC4B8C → #A35BE0` | product scene |
| INK | `#0E1230` | dark text on light scenes |
| MUTED | `#8C93B8` on dark, `#6A6F8C` on light | labels |
| ICON SET | 6–8 distinct bright colours | item icons and chip dots |

Corner labels switch to white on the gradient scene. Strong contrast on every headline. One accent word per headline.

## 4. Typography
- **Headlines:** Inter (bundled), bold geometric. Vertical 110–150 px on 2–3 lines; horizontal 100–130 px on 1 line;
  4:5 about 100–130 px.
- **Promise line:** Lora (`assets/fonts/Lora-Variable.ttf` and `Lora-Italic-Variable.ttf`), bold, key word in bold
  italic.
- **UI text** (cards and chips): Inter bold or regular, 26–34 px (28 px minimum for anything the viewer must read).
- **Labels, prices, counters:** Space Mono (bundled), uppercase, letter-spaced 1–6 px.

## 5. Fixed frame (every scene)
- Four small mono corner labels: top left "PRODUCT / NEWS_01"; top right the running timecode "00:07 / 00:15";
  bottom left the offer ("ONE-TIME PURCHASE", "FREE TRIAL"…, only as the source states it); bottom right
  "SCENE 03/06".
- A 3 px progress bar along the bottom in PRIMARY over a faint track, filling over the whole video.
- On 9:16 the labels sit about 150 px from the top and bottom edges, the progress bar just under the bottom labels.

## 6. Components
- **Glass card:** radius 22 px, white gradient fill at 5–16% opacity, 1.5 px white edge at about 22%, a soft top
  sheen and a dark drop shadow; inside a coloured rounded-square icon, the name (bold) and a red mono price ("$89/mo").
- **Cost pill:** dark capsule with an ACCENT-HOT outline, mono label left, counting value right, a glow pulse at the total.
- **Brand mark:** simple geometry (chevrons, stacked layers, rings) with a soft outer glow and a bright inner core;
  a neutral symbol unless it is the product's real logo.
- **Perspective grid:** lines converging to a horizon, scrolling toward the viewer, fading at the horizon; particles
  drifting upward (seeded, deterministic).
- **Product card:** white, radius 36 px, logo tile, name, tagline, info row, floating gently.
- **UI mockups:** generic app mockups (sidebar, stat tiles, line chart), heavily blurred, tilted ±0.1 rad, drifting
  slowly. Never real third-party product screens.
- **Feature chips:** dark capsules with a coloured outline and dot; 2 rows on 16:9, 3–4 rows of 2–3 on 9:16 and 4:5.
- **Outline symbol:** a faint thick stroke at about 10% opacity behind the promise line, with a fine line on top.

## 7. Layout
- **Vertical (9:16 and 4:5):** pain cards float in the top and bottom thirds around a centred headline, the cost pill
  just under it; the product card full width minus 80 px margins, content stacked (logo tile above the name); chips
  in a centred grid below the headline; the logo at about 40% of the height with wordmark and tagline below.
- **Horizontal:** cards ring the headline on all sides; chips 2 rows of 4; the product card a wide horizontal layout.

## 8. Motion
- Ease-out cubic for fades and moves; ease-out-back (slight overshoot) for pops.
- **Cards:** staggered 0.12 s apart, scaling from 60% with an overshoot, then a gentle float (±10 px bob, small rotation).
- **Headlines:** fade plus a 30 px rise; the accent word arrives 0.3 s after the rest.
- **Counter:** eases from 0 to the total over about 1.8 s, then pulses.
- **Brand mark:** scales from 40% with an overshoot and a soft breathing pulse.
- **Chips:** pop from 30% scale with a strong overshoot, 0.12 s apart.
- **Logo assembly:** layers start spread apart and settle together (for a real logo image: split it into a few
  masked slices that slide together, never redraw it).
- **Transitions:** alternate quick crossfades and blur transitions (outgoing blurs out as incoming sharpens),
  0.35–0.45 s, a new scene every 2–3.5 s.

## 9. Sound
- **Music:** `render.music = {"mood": "bright", "bpm": 120}`. The local synthesizer gives an upbeat four-chord bed
  with a kick on every beat, off-beat hats and a plucked arpeggio. It has no claps, supersaw stabs, filtered intro or
  breakdown; treat it as an approximation.
- **Sound effects** from the bundled library (`video.sfx_library`), punchy but under the music:
  - `pop.mp3` on card and chip entrances;
  - `click-soft.mp3` ticks while the counter climbs;
  - `riser.mp3` into the brand reveal, then `impact-bass-1.mp3`;
  - `whoosh-short.mp3` on every transition;
  - `impact-bass-2.mp3` (soft) and `sparkle.mp3` on the final logo.
- Fade out over the last 0.5 s.

## 10. Content
- **Pain items:** 4–8 tools or costs, only as the Step 07 claims support them (e.g. the tools and prices the
  announcement says it replaces). The prices must add up exactly to the counter total. If the source gives no
  itemised costs, drop the counter and use cards without prices rather than invent numbers.
- **No real third-party logos or screenshots** in the pain cards or mockups: generic names and icons, unless the
  source names the tools, in which case write the names in plain type.
- Keep every claim (price, "lifetime", "no fees") exactly as the source states it.
- One idea per beat. Headlines 2–5 words.
