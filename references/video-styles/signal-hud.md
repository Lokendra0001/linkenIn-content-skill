# Video style: "Signal HUD" (typographic lab-instrument film, from the P(DOOM) template)

The `"style": "signal-hud"` video look. It is one of eight video styles: `photo`, `editorial-chapters`, `comic-timeline`, `blueprint-storybook`, `motion-reel`, `launch-film`, `saas-promo` and `signal-hud`. Step 08 section 4a says how to pick the
best fit for each story. This file defines only how the video looks,
moves and sounds. The Step 07 content decides the scenes and the words.

The source template was a 157-second film about AI risk, drawn in Python + Skia with a NumPy score. Here it is built
the house way: one HyperFrames composition, one `<canvas>` drawn by a deterministic `render(t)` driven by the paused
GSAP timeline, the local music bed and the bundled sound effects. Frame 0 is the thumbnail.

## When to use it
- **Use it for** AI, security, research and policy stories with a cold, technical edge: a risk, a deadline, a
  benchmark, a model or standard release, a warning from an agency or lab. It reads like readouts on a lab
  instrument, with terminal text and charts next to poetic serif lines.
- **Not for** product walkthroughs (`launch-film`), offers (`saas-promo`), two-sided disputes
  (`editorial-chapters`), histories (`comic-timeline`), friendly explainers (`blueprint-storybook`) or stories
  carried by real photos (`photo`).
- **Rotate:** never the same style three videos in a row (`video-media` checks it).
- **Photos and logos:** none. The style is pure type and linework.

## 1. The idea
Each scene is a **single typographic idea**: one phrase, one diagram or one readout. All of them sit inside a fixed
HUD frame.

The rules that make it one piece:
1. **Hard cuts only,** on a beat. No crossfades.
2. **Ease-out motion:** things arrive fast and settle slowly.
3. **Typewriter reveals** for every terminal or serif line, with an orange block caret.
4. **One signal colour.** Orange marks the one thing that matters in each scene. Everything else is off-white or grey.
5. **The HUD never moves.**

## 2. Format and timing
- **Size:** 1080×1920 (9:16) is native. 1080×1350 (4:5) works with the same layout compressed: safe zone y 220–1180.
- **Frame rate and tempo:** 30 fps at 120 BPM, so one beat is 0.5 s (15 frames). Round Step 07's `duration_seconds`
  to whole beats; the cut frame is the start beat × 15.
- **Scenes:** 4–8 scenes of 8–16 s each. Alternate loud and quiet scenes, building to one lock or reveal moment.
- **End card:** the creator end card is mounted after the last scene as usual.
- **Captions:** voiceover captions use JetBrains Mono upper case on a dark plate with a 1 px grey border, centred
  just below the safe zone (9:16: y 1630–1700).

## 3. Tokens
| Token | Hex | Role |
|---|---|---|
| `BG` | `#0B0B0B` | background, every frame |
| `TXT` | `#EDEAE4` | headlines, serif lines, terminal text |
| `ORG` | `#FF5A1F` | signal: paths, waves, carets, key numbers, selection |
| `GRY` | `#6E6E6E` | grids, contours, rays, ticks, secondary readouts |

- **Glow** only on orange: a blurred copy underneath (8–26 px, 35–60% opacity).
- **Highlight fill:** orange at 16–32% opacity. **Ghost type:** off-white at 6%, or a 2 px grey outline at 45%.

**Typography** (Google Fonts, OFL; load them and wait for `document.fonts` before the first `render(t)`):
| Role | Font | Use | Size at 9:16 |
|---|---|---|---|
| Heavy condensed | **Anton**, upper case | headlines, big numbers | 120–420 px |
| Serif | **Instrument Serif**: first line Regular, second line Italic | poetic lines | 84–120 px |
| Mono | **JetBrains Mono** | HUD, terminal (lower case), readouts and labels (upper case, +1.5 to +3 px tracking) | 14–56 px |

**Texture:**
- Film grain on every frame (seeded per frame).
- A vignette from transparent at 50% radius to 63% black at the edges.
- A **glitch** on cuts and key beats, decaying over 0.2 s:
  - 4–12 horizontal bands shifted up to ±80 px;
  - a red/blue channel split of up to 10 px;
  - always paired with a glitch sound.

## 4. The HUD frame (identical on every frame)
| Element | 9:16 position | Style |
|---|---|---|
| Title (the story's short name, e.g. `POST-QUANTUM — A DEADLINE`) | top-left x 56, y 70 | mono 14 px, 62% off-white, tracking 1.6 |
| Scene label `SC 03/05 · THE RISK` | top-right x 1024, y 96 | same |
| Timecode `MM:SS:FF` | bottom-left x 56, y 1790 | same |
| Beat light | right of the timecode | 8 px square, orange on the first quarter of each beat |
| Hex + spec `0x3F2A1C · 120 BPM · 30 FPS` | bottom-right, y 1816 | the hex changes every beat (decorative) |
| Crop marks | 28 px in from each corner, 26 px long | 1.2 px, 45% off-white |
| Edge ticks | centre of each edge, 12 px | grey |

**Readout blocks:**
- Two columns (key, value), mono 15 px, 22 px line height.
- Keys in off-white or orange, values in grey; each row fades in 0.08 s after the previous one.
- In vertical, one block goes above the content (y 170–260) and one below it (y 1450–1560).
- **Readouts carry real facts or obviously decorative values** (a hex, a timecode, `METHOD VIBES`-style jokes only
  when the story's tone allows). A readout must never pass an invented number off as news.

## 5. Scene archetypes (choose per idea)
| Archetype | What happens |
|---|---|
| Boot / terminal | a command and status lines type out (`[ok]` grey, `[!!]` or `[??]` orange); the last line's dots animate; a glitch leads into the cut |
| Title | an Anton headline rises letter by letter (0.06 s apart); a grey rule draws from the centre; an italic serif subtitle types underneath |
| Counter lock | a big Anton number jitters, with the noise shrinking, then locks to the real value with a hard hit, turns orange and glows; a number line with a riding marker under it |
| Oscilloscope | a portrait grid (8 × 12); an orange glowing sine wave breathes; Anton text typed and warped in vertical strips by the same sine |
| Note | two typed serif lines (Regular / Italic) with a blinking caret, and a grey mono footnote; a quiet beat |
| Rays / point | about 200 thin rays converge on a point that lights up and pulses on the beat; a typed serif line on a dark plate |
| Chart | Anton headline + a chart that draws, with points popping; **labelled ILLUSTRATIVE unless every value is sourced** |
| Terminal + dropdown | a prompt types; a next-token style dropdown opens and an orange highlight hops between rows before picking one |
| Stack / grid | a grid of mono terms; one lights up orange in [brackets] on each beat; an Anton headline rises over a dark band |
| Kinetic headline | Anton words slide in letter by letter, one letter flashes orange, then the letters fly off-frame after a glitch |
| Gauge | a semicircle gauge with a settling orange needle; both views get equal space |
| Timeline | time runs down the frame; an orange marker and a distribution only when the data supports it |
| End | typed serif closing line, then a glitch cut to `END OF TRANSMISSION` and a grey sign-off; fade to black over 1.2 s |

**Vertical layout rules:**
- Side-by-side becomes stacked.
- No text line wider than 920 px; split long lines.
- All content stays between y 300 and 1600, with the HUD outside it.

## 6. Motion
- **Curves:** out-quint `1 − (1 − u)^5` by default; out-cubic for fades, readouts and exits.
- **Typewriter:**
  - Speeds: terminal about 70 characters a second, command lines 34, headline terminal 9, serif 11–16.
  - ±25% seeded jitter per key, and a ×2.2 pause after `.` `,` `—`.
  - The orange block caret blinks at 2.4 Hz.
  - Compute the key times once (in the build script) and use the same list for the picture and the key-click
    sounds, so every click lands on its letter.
- **Masked rise:** letters 0.06 s apart, 0.8–0.9 s each. **Draw-on:** 0.8–2.2 s. **Pop:** 0.4 s.
- **Settle:** needles and numbers overshoot, then ease to the final value.
- **Every scene** has something moving on its first frame and holds at least 1.5 s after its last reveal. Ambient
  motion (wave, caret, grain, a slow drift) keeps the still-picture check satisfied.

## 7. Sound
- **Music:** `render.music = {"mood": "tense", "bpm": 120}`. The local synthesizer gives a minor four-chord bed with a
  kick on every beat. It approximates the template's D-minor pulsing score, without its per-scene energy map or
  sidechain.
- **Sound effects** from the bundled library (`video.sfx_library`):
  - `key-press.mp3`: on typed characters (every 2–4 keys, softer on serif lines);
  - `glitch-1/2/3.mp3`: on every glitch frame;
  - `click-soft.mp3` / `click.mp3`: on cuts and UI ticks (a term lighting up, a needle swing, a point popping);
  - `impact-bass-1/2.mp3`: on headline hits and the lock;
  - `riser.mp3`: into the lock;
  - `chime.mp3`: as the bell on the lock.

## 8. Content
- Only the Step 07 facts; never invent numbers, dates or quotes. Quotes stay word for word.
- One idea per scene; headlines of at most about 8 words.
- Charts and forecasts are labelled ILLUSTRATIVE unless every value is sourced.
- Any balanced question gives both views equal space.

## 9. Pre-render checklist
- All content inside the safe zone; no line wider than 920 px.
- Cuts land on beats.
- Every text line is typed, with a caret, and holds for 1.5 s.
- Orange marks one thing per scene.
- Glitch visuals and glitch sounds land on the same frames.
- The busiest moment of each scene has been checked as a still.

## Reference
`signal-hud-reference/`: the post-quantum news video made in this style at 9:16 (`index.html`, `build.py`, `reference-video.mp4`): boot terminal + counter lock, oscilloscope, record terminal, standards stack, end transmission. Key times are computed in `build.py` and shared by picture and sound. Holds need ambient motion (a faint counter jitter, a beat highlight) to pass the still-picture check.
