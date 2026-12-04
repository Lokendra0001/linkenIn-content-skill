# Video style: "Motion Reel" (studio HUD, beat-cut chapters)

The video style (`"style": "motion-reel"` in `media.json`). It is one of eight video styles: `photo`, `editorial-chapters`, `comic-timeline`, `blueprint-storybook`, `motion-reel`, `launch-film`, `saas-promo` and `signal-hud`. Step 08 section 4a says how to pick the
best fit for each story. This file defines only how the video looks, moves and sounds. The
Step 07 content decides what each chapter says. The original template was drawn in Python + Skia; here it is built
the house way, as a HyperFrames composition (HTML/CSS/SVG/canvas + GSAP, three.js for the 3D hero), with the same
tokens, frame and timing. The usual contract applies: deterministic, one paused timeline, frame 0 is the thumbnail.

## When to use it
- **Use it for** punchy, short news with one strong idea: a launch number, a trend line, a "X × Y" partnership, a
  new standard or product mark. It reads as engineered and premium.
- **Not for** two-sided disputes (`editorial-chapters`), year-by-year histories (`comic-timeline`), concept
  explainers (`blueprint-storybook`) or stories carried by real photos (`photo`).
- **Rotate:** never use the same style for three videos in a row.
- **Photos:** none needed; `video-media` accepts `"photos": []`. A real logo may be the 3D/2D hero of archetype 04,
  from the logo providers only.

## 1. How it works
Every video is a **stack of numbered chapters, hard-cut on the music beat**, under one fixed **HUD frame**, styled by
one set of **tokens** and moved by one **motion rulebook**. Each Step 07 scene is one chapter.

## 2. Tokens
| Token | Hex | Role | Rule |
|---|---|---|---|
| `BG` | `#0C0B0E` | background of every frame | never pure black; the faint violet keeps it filmic |
| `INK` | `#F1ECE4` | all type, lines, particles | warm off-white; 40–90% opacity for secondary text |
| `RED` | `#E4361F` | accent: playhead, ball, ×, diamond, chapter square | one red thing per frame, never more than three |
| `NAVY` | `#1B1D3A` | 3D stage, image blocks | a radial glow behind 3D, fading into `BG` |

To fit a brand story, swap the four values (a brand's own colour as the accent), keeping the structure: one dark
base, one light ink, one loud accent, one deep support colour.

**Typography** (all bundled):
| Role | Font | Used for | Size at 1080 px width |
|---|---|---|---|
| Display serif | Playfair Display Italic | the emotional word (*Motion*, *curve*, *Order*) | 150–260 px (×0.6 on 9:16 and 4:5) |
| Heavy grotesk | Archivo Black, UPPER CASE | the statement word (REEL, PURPOSE, CODE × CRAFT) | 86–255 px (×0.6 on 9:16 and 4:5) |
| Mono HUD | JetBrains Mono, UPPER CASE, tracking +1.6 to +6 px | corner HUD, callouts, counters, readouts | 15–24 px |

**Pair rule:** every headline mixes one serif-italic word with grotesk words ("IT STARTS WITH A *curve*").

**Texture:** moving film grain (seeded noise plates cycled every 2 frames); a vignette from transparent at 45%
radius to about 59% black at the corners; 1–2 px strokes for lines and frames, 4 px round-cap for hero curves;
sharp corners (only dots, balls and particles are round).

## 3. Frame layout (HUD)
The HUD owns the four corners; scene content never enters them.

| Corner | Line 1 | Line 2 |
|---|---|---|
| Top left | creator name — role | — |
| Top right | series name — year (e.g. `TECH SAMRAJYA — 2026`) | — |
| Bottom left | running timecode `HH:MM:SS:FF` | red square + chapter label `CH 03/07 PURPOSE` |
| Bottom right | 4-step beat meter, first beat of each bar in red | spec line `1080×1350 · 30 FPS · 120 BPM` |

- HUD margin 60 px; mono 15 px at 72% opacity. Crop marks: L-shapes 30 px in from each corner, 22 px long, 35% opacity.
- Layer order: scene → vignette → HUD → grain (the HUD stays sharp inside the film texture).
- **Safe zones:** 16:9 x 200–1720, y 180–900. 9:16 x 90–990, y 260–1600. 4:5 (1080×1350) x 90–990, y 180–1170.
- On 9:16 and 4:5, headlines stack one word per line, and wide scenes (graph, grid) go visual-on-top, headline below.
- The creator end card is mounted after archetype 07 as usual; voiceover captions, if any, use the house caption
  band in JetBrains Mono uppercase, kept inside the safe zone.

## 4. Timing: beats, not seconds
- Pick the BPM, give each chapter a whole number of beats; `cut_frame = round(start_beat × 60 / BPM × fps)`.
  Length = total beats × 60 / BPM (32 beats at 120 BPM = 16 s; 64 = 32 s).
- **Minimum chapter 3 beats.** Hero chapters (3D, particles) 5–6 beats, type-only 3–4, end chapter at least 4.
- **Settle rule:** every move finishes by 70% of the chapter; the last 30% holds with ambient motion only, then the
  hard cut lands.
- **Hard cuts only**, no crossfades; the whoosh carries the transition.
- BPM: 120–128 energetic, 100–110 explainers, 90 calm or premium.
- Step 07's `duration_seconds` per scene are rounded to whole beats; write the beat plan in the composition plan.

## 5. Motion rules
Every move eases out; nothing eases in except gravity. Default `out-quint` (`cubic-bezier(.16,1,.3,1)`, GSAP
`expo.out`/`power4.out`), `out-cubic` for fades and labels, `out-expo` for rare snappy hits, `u²` for drops.

The five moves:
1. **Masked rise:** text slides up from behind a clip line at its baseline, 0.5–0.6 s. Every headline enters this way.
2. **Stagger:** words or letters 0.035–0.12 s apart, left to right; particles stagger by x over 0.35 s.
3. **Draw-on:** lines, rules and curves grow from 0, 0.6–1.1 s.
4. **Spin-settle:** shapes arrive rotated 45–180° and scaled 0–0.7×, easing to rest over 0.8–1.2 s.
5. **Squash and recoil:** on impact 1.35× wide, 0.7× tall for 0.12 s; the surface dips 16 px and recovers over 0.4 s.

Inside a chapter: something is already moving on the cut frame; hero enters 0–0.6 s; supporting text 0.3–1.0 s;
everything landed by 70%; the hold keeps slow rotation (6–12°/s), drift and shimmer. One hero move at a time.

## 6. Scene archetypes
| # | Archetype | What happens | Beats |
|---|---|---|---|
| 01 | Title open | serif word + grotesk word rise; red rule draws under; mono subtitle | 3 |
| 02 | Graph + statement | axes + curve draw on; red playhead rides the curve with a live readout; 3-line headline | 5 |
| 03 | Kinetic word | one huge grotesk word; a red object interacts with it (bounces, lands, pushes letters) | 5 |
| 04 | 3D hero | low-poly object (or the brand mark) on a navy stage inside rotating square frames, debris drifting, mono callouts with leader lines | 5–6 |
| 05 | Particle type | thousands of particles swirl in and settle into a phrase; a counter shows how many have landed | 5 |
| 06 | Layout grid | 12 columns rise then fade; an editorial layout snaps into the grid | 4 |
| 07 | Closing title | the key takeaway (serif + grotesk), red diamond spins in, mono source/CTA line | 4 |

- One idea per chapter, at most 6 headline words. One red element per chapter, and it is the thing that moves.
- Each chapter has at least one mono data readout (counter, angle, value, coordinates), using only real numbers
  from Step 07; a decorative readout (angle, coordinates) must not look like a news fact.
- Alternate dense and calm chapters.
- **LinkedIn recipe:** 4:5, about 16–20 s, 32–40 beats at 110–120 BPM, chapters 01 → 02 → 05 (or 04) → 07.
- **Reference values:** graph 4×4 grid at 7% opacity, 4 px curve, 12 px Bézier handles, 2 px red playhead + 22 px dot;
  kinetic word 255 px (×0.6 on vertical), ball radius 34 px, impacts on beats; 3D icosphere subdivided once with
  jittered radius, top-left light, faces navy → lavender with 3 red faces, frames rotating 9°/s and −6°/s; particles
  sampled from an offscreen text mask, starting on a ring, out-quint plus a fading swirl, 2.3 px points (keep the
  count low enough to render: canvas, seeded positions); grid 12 columns, 24 px gutter.

## 7. Sound
- **Music:** `render.music = {"mood": "confident", "bpm": 120}` (110–128). The local synthesizer gives a four-chord bed
  with a kick on every beat and off-beat hats, so cuts land on a kick. It does not have the template's claps,
  rolling sidechained bass or stabs; treat it as an approximation.
- **Transition and event sounds** from the bundled library (`video.sfx_library`):
  - `whoosh-short.mp3` ending exactly on every cut (alternate pan);
  - `click-soft.mp3` (tick) on every cut frame, quieter `click.mp3` on small in-scene events;
  - `impact-bass-1.mp3`/`impact-bass-2.mp3` (thumps) on physical impacts;
  - `whoosh-cinematic.mp3` reversed or as-is under particles swirling in;
  - `impact-bass-2.mp3` as the end hit on the first frame of the closing title.
- Music fades out with the picture.

## 8. Content
- Only the Step 07 facts; never invent numbers, dates or quotes. Headline words come from the scene's
  `on_screen_text`.

## 9. Pre-render checklist
- Beats add up to the target length; every chapter has at least 3 beats and settles by 70%.
- Every headline mixes one serif-italic word with grotesk words.
- One red element per chapter, and it moves.
- Nothing enters the HUD corners or leaves the safe zone.
- Every move eases out; no linear slides.
- The busiest frame of each chapter checked as a still (contact sheet + scene frames).
- Each whoosh ends on its cut; the tick lands on the cut frame.

## Reference
`motion-reel-reference/`: the post-quantum news video made in this style at 4:5, 120 BPM (`index.html`, `build.py`, `reference-video.mp4`). It adds a slow push and drift (about 8% per chapter) through each hold, which the still-picture check needs on a dark frame. Read it before building a new one.
