# Video style: "Blueprint × Storybook" hand-drawn explainer

The video style (`"style": "blueprint-storybook"` in `media.json`). It is one of eight video styles: `photo`, `editorial-chapters`, `comic-timeline`, `blueprint-storybook`, `motion-reel`, `launch-film`, `saas-promo` and `signal-hud`. Step 08 section 4a says how to pick the
best fit for each story. This file defines only how the video looks, moves and sounds. The Step 07 content decides how
many scenes there are, what each says and which look each scene uses. Everything here is drawn in code
(HTML/SVG/canvas + GSAP in the HyperFrames composition), and the usual HyperFrames contract still applies:
deterministic, one paused timeline, frame 0 is the thumbnail.

## When to use it
- **Use it for** explainers, "why it matters" stories, standards, timelines, cause and effect, and stories with
  little to photograph (a protocol, a policy, a concept).
- **Use `photo` for** product launches, people, places and hardware: stories where real photos carry the news.
- **Rotate:** never use the same style for three videos in a row.
- **Photos:** this style needs no photos. The `photo` style's minimum does not apply, and `video-media` accepts
  `"photos": []`.

## 1. Format
- **Size:** the plan's `render.size` (1080×1350 by default; 1080×1920 vertical and 1920×1080 horizontal also work). 30 fps.
- **Scene length:** 5–8 s each (Step 07's `duration_seconds`).
- **Safe area:** keep key content inside 64 px margins. On 1080×1920, keep the main message in the central 4:5
  area so it survives feed cropping.
- **Captions and end card:** the creator end card is mounted as usual. If there is a voiceover, its captions use
  the house caption band, restyled in Space Mono (lowercase, cream on ink or navy).

## 2. Two looks: pick one per scene from its content
- **Storybook (A):** human moments, metaphors, cause and effect, "why it matters", anything with a character doing something.
- **Blueprint (B):** data, numbers, quotes, standards, timelines, comparisons, structures, summaries.
- **Order:** looks may repeat (A→A, B→B) or alternate. Never mix both looks inside one scene.
- **Plan:** write each scene's look in the composition plan.

### Look A: Storybook
| Element | Spec |
|---|---|
| Background | Cream paper `#F3EBD9` with grain and fine paper fibres |
| Wall | Pastel stripes at 45° in `#C9D6E0`, `#F2D9B8` and `#D6E8D0` (about 58 px stripe, 38 px gap), slightly uneven edges |
| Ground | Wooden plank floor `#7A5A3A`, plank lines `#5F4329`, a light skirting strip; floor line at about 78% of the height |
| Ink | `#3B2A20`, 3–4 px, round joins, slightly wobbly |
| Accent | Mascot red `#E5523F` (shade `#9C2E22`, blush `#F7A08E`); success green `#4E8A55` / `#7FB77E`; paper white `#FBF6EA` |
| Text | Headlines in **Caveat**, lowercase, on torn-edge paper labels; labels and captions in **Space Mono**, lowercase |

### Look B: Blueprint
| Element | Spec |
|---|---|
| Background | Navy `#0F1640` |
| Grid | `#1C2A6B`, fine lines every 40 px, bold lines every 200 px |
| Border | Hand-drawn frame inset 40 px, `#E8ECFF` at about 55% opacity |
| Linework | `#E8ECFF`, 1.5–3 px, always drawn on as if traced by a pen |
| Accent | Coral `#E0645A` for key words, connectors, stamps and the current or active item |
| Text | **Space Mono** only: bold headlines, regular labels, mostly lowercase; quotes keep their original case |

Load the fonts from Google Fonts (Caveat, Space Mono) in the composition.

## 3. Scene frame (every scene, both looks)
- **Scene tag, top left:** "01 · short lowercase title" in Space Mono 26 px, with a wobbly accent underline
  (mascot red on storybook, coral on blueprint).
- **Progress badge, top right:** a 34 px ring with a faint track. An accent arc fills clockwise over the scene,
  with "n/total" in bold mono in the centre.
- **Source credit:** small Space Mono, lowercase, "source: …".
  - Storybook: bottom left, on the floor, in cream.
  - Blueprint: inside the title block.
  - Every scene that states a fact shows its source.

## 4. Components (use what the content needs)
**Storybook**
- **Paper label:** a cream torn-edge card with a soft offset shadow, optionally taped (a pale tape strip) or pinned
  (a wooden clothespin on twine).
- **Mascot:** an original, simple character in mascot red that suits the topic (a padlock for security, a
  lightbulb for ideas, a coin for finance). It has dot eyes with a white glint, pink blush, a tiny smile and stubby
  ink arms and legs.
  - Actions: walk, hop, hold a prop, point, look at things, blink, breathe.
  - Expressions: normal, wide eyes (surprise), closed arcs (happy or sleepy).
  - Never a copy of an existing character or brand mascot.
- **Props:** flag, magnifier, pencil, wrench, clipboard, key, envelope, calendar, chest or box, ruler, signpost,
  plant, all in the same ink style.
- **Hand annotations:** Caveat notes with hand-drawn arrows, cross-out strokes, dashed "was" circles, and small
  motion and impact lines.
- **Checkmark:** a green hand-drawn tick that draws on.

**Blueprint**
- **Spec sheet:** a rectangle with a header divider and faint placeholder lines.
- **Document:** a sheet with a folded corner.
- **Node:** a circle with a bold mono label inside or beside it.
- **Connector:** an orthogonal or elbow line in coral that draws from source to target and ends in a dot.
- **Dimension line:** a line with end ticks and a mono note centred under it.
- **Timeline:** a straight line with ring nodes, the date in bold and the description in regular weight; the
  current point is coral.
- **Stamp:** a double-ring coral oval, rotated about −10°, with bold mono text; it presses in (scale 1.25 → 1.0).
- **Title block:** a small two-row box at bottom right with "sheet 0n · topic" and the source.
- **Mini sketch:** the mascot as outline-only blueprint lines, a cameo that ties the two looks together.

Brand logos: when a story needs one, show the approved file from `logos` on a taped paper label (storybook) or
inside a spec sheet (blueprint). Never redraw it.

## 5. Hand-made feel (required)
- **Wobble:** every shape and line gets a small random wobble (about 1 px on blueprint, 1–1.5 px on storybook).
  - Recompute the wobble every 4 frames so lines "boil" like hand-drawn animation.
  - Keep it deterministic: derive it from the frame number with a seeded noise function, or step the `seed` of an
    SVG `feTurbulence` + `feDisplacementMap` filter from the timeline. Never use `Math.random()` at render time.
  - Text stays crisp: don't put the wobble filter on text.
- **Curves:** draw curves through points with smooth splines (Catmull-Rom), not perfect geometry.
- **Texture:** on every frame, paper grain and fibres for storybook, soft mottling for blueprint, plus light film
  grain on top (a static noise image whose position steps every few frames).
- **Avoid:** gradients, glows, glassmorphism, drop-shadow UI cards, neon, emoji, stock icons, perfectly round
  corners, centred-everything layouts, Title Case.

## 6. Motion
- **Easing:** only sine ease-in-out (`sine.inOut`) on every move. No bounce, overshoot or elastic.
- **One thing at a time,** 0.2–0.5 s apart:
  - Lines draw on (stroke-dashoffset).
  - Handwritten text writes left to right (a clip-path wipe).
  - Mono text types or wipes in.
  - Cards slide 40–60 px and fade in.
- **Idle life, always on:** the mascot breathes and blinks, paper sways slightly, flags wave, steam drifts. This
  idle motion is also what keeps the scene clear of the still-picture check.
- **Hold:** keep the final state on screen for at least 1 s before the scene ends.

## 7. Transitions
- **Look change (A→B or B→A):** a diagonal wipe of about 0.7 s, left to right, with a 6–8 px line in the incoming
  scene's accent colour riding the edge.
- **Same look:** a hard cut, or a 0.3 s crossfade.
- **No exit animations:** elements of the outgoing scene never animate out; the transition does the work.
- **Before the end card:** the last scene fades to dark `#0A0E2C` over 1 s, then the end card plays.

## 8. Layout
- **Vertical and 4:5:**
  - Tag and badge in the top 140 px, the headline band in the upper third, the main visual in the middle.
  - On storybook, the mascot and floor take the bottom 22%, and the caption label sits on the floor.
- **Horizontal:**
  - The headline label is centred at the top.
  - The visual is split: actors or sources on the left, the object or result on the right.
  - On storybook, the mascot stays on the floor line.
- **Text sizes on a 1080 px width:** handwritten headline 76–90, mono headline 64–80, body or caption 28–36,
  labels 22–26. The 28 px HyperFrames minimum applies to body text; 22–26 px is only for short labels.

## 9. Sound
- **Music:** `render.music = {"mood": "lofi", "bpm": 85-95}`. It is synthesized locally by `video.music_bed`:
  - warm ii–V–I–vi electric-piano-like chords with a gentle tremolo;
  - soft kick and hats;
  - vinyl crackle;
  - low-passed at 3.5 kHz, fading in and out.
- **Sound effects** from the bundled library (`video.sfx_library`), kept quiet under the music:
  - a light click when text or an element appears;
  - a small blip on key moments (checkmarks, nodes lighting up, something landing);
  - a soft paper swish on wipes;
  - a gentle wooden thunk when a stamp lands or an object is placed.

## 10. Content
- Use only the Step 07 facts. Never invent numbers, dates or quotes. Keep quotes word for word.
- One idea per scene and at most about 12 words of headline per scene. The headline is the scene's
  `on_screen_text`, lowercased (except quotes and names).

## Reference
`blueprint-storybook-reference/`: the post-quantum news video made in this style (`index.html` composition, `build.py` that writes it, `reference-video.mp4`). Read it before building a new one.
