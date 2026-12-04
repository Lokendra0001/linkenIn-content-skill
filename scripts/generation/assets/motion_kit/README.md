# Motion kit (Step 08 videos)

Professional motion for every LinkedIn video, so no video comes out as a slideshow. Include it in the
composition and build each scene from its layouts and helpers:

```html
<link rel="stylesheet" href="assets/kit/kit.css">
<script src="https://cdn.jsdelivr.net/npm/gsap@3.14.2/dist/gsap.min.js"></script>
<script src="assets/kit/kit.js"></script>
```

`generate` copies the current kit into the composition's `assets/kit/` whenever the HTML references it.

## Layouts (`kit.css`)

Set the palette and fonts on `#root` (`--k-bg`, `--k-bg2`, `--k-ink`, `--k-muted`, `--k-faint`, `--k-accent`,
`--k-accent2`, `--k-display`, `--k-body`).

| Class | What it is |
|---|---|
| `.k-world` with `.k-blob.b1/.b2/.b3`, `.k-grid`, `.k-vignette` | the living background behind every scene |
| `.k-scene > .k-inner` (+ `.k-wipe` for a wipe entrance) | one scene; `.k-inner` holds kicker, title and stage |
| `.k-kicker`, `.k-title` (`.xl`, `.md`), `.k-mark` + `.k-mark-bar`, `.k-lede` | label pill, big headline, highlighted phrase, a lede line |
| `.k-stage` | the visual area under the title (fills the rest of the scene) |
| `.k-photo > img` (+ `.k-tagchip`) | a framed photo or generated picture |
| `.k-backdrop > img` | a real photo filling the scene behind the content (first child of `.k-inner`), with a readability scrim |
| `.k-seals > .k-seal > img` | round white tiles for official seals and emblems |
| `.k-device` (`.bar` + `.body`) | a browser/app window showing a product UI built in HTML |
| `.k-stat` (`.n`, `.l`) | one huge number with its label |
| `.k-bars > .k-bar` (`b` value, `span` label) | a bar chart |
| `.k-cards > .k-card` (`.ico`, `.num`, `h3`, `p`), `.k-vs` | step cards, feature cards, a comparison |
| `.k-logo > img` + `.k-shine` | an approved brand logo on a white tile |
| `.k-progress`, `.k-source`, `.k-caps` | progress line, the one-time source line, the caption box |

## Helpers (`kit.js`, all add tweens to the paused timeline at absolute seconds)

| Helper | Use |
|---|---|
| `K.background(tl, 0, total)` | drift the colour fields and grid for the whole film (the continuous motion) |
| `K.enter(tl, scene, t, "rise"/"push"/"zoom"/"iris"/"wipe")`, `K.exit(tl, scene, t, "up"/"left"/"zoom"/"fade")` | scene transitions; vary them, 3–5 kinds per film |
| `K.camera(tl, stage, t, dur)` | slow push-in and drift on a scene's stage |
| `K.title(tl, el, t, "blur"/"ink"/"slot")` | kinetic headline per word; the `.k-mark` highlighter sweeps in after |
| `K.stagger(tl, targets, t, "rise"/"pop"/"left"/"right"/"fade", gap)` | elements build one after another |
| `K.picture(tl, frame, t, dur, {from: "left"/"up"/"circle"})` | mask reveal plus a slow push on a photo |
| `K.backdrop(tl, el, t, dur)` | fades a scene photo in and keeps it drifting (zoom plus pan) for the whole scene |
| `K.count(tl, el, t, to, {prefix, suffix, decimals})` | a number counts to its value |
| `K.draw(tl, paths, t, dur)`, `K.bars(tl, bars, t)` | strokes draw, bars grow |
| `K.logo(tl, card, t)`, `K.punch(tl, el, t)` | logo lands with a light sweep; a punch-in on one element |
| `K.captions(tl, box, chunks)` | big captions from `media.json`, the spoken word lit in the accent colour |
| `K.progress(tl, bar, 0, content)`, `K.source(tl, el, t)` | progress line; the source shown once |

## Reference

`reference/index.html` (rendered: `reference/reference-video.mp4`; the old way, for contrast: `reference/before-old-way.mp4`) is a 49 s news video (Cloudflare's post-quantum deadline) built with the kit: a
numbers hook with a drawn timeline, a shield that draws its tick, packets dropping into storage with a running
clock, standards dealt in with a stamp, step cards building with the voice. Its voice, music and end card come
from the run's `video-media`; read it for structure, timing and the kinds of moves, not for its colours or layout.
