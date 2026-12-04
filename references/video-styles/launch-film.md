# Video style: "Launch Film" (dark green, glowing lines, light UI cards)

The video style (`"style": "launch-film"` in `media.json`). It is one of eight video styles: `photo`, `editorial-chapters`, `comic-timeline`, `blueprint-storybook`, `motion-reel`, `launch-film`, `saas-promo` and `signal-hud`. Step 08 section 4a says how to pick the
best fit for each story. This file defines only how the video looks, moves and
sounds. The Step 07 content decides the words, the UI content and the timing. The original was a web page filmed
frame by frame in headless Chrome; HyperFrames already works that way, so the film is one HyperFrames composition
driven by one paused GSAP timeline (deterministic, frame 0 is the thumbnail).

## When to use it
- **Use it for** product, feature and tool launches, where the news is what the product does: a SaaS release, a new
  AI feature, an open-source tool, an app update.
- **Not for** disputes (`editorial-chapters`), histories (`comic-timeline`), concept explainers
  (`blueprint-storybook`), one-number punches (`motion-reel`) or stories carried by real photos (`photo`).
- **Rotate:** never use the same style for three videos in a row.
- **Photos:** none needed; `video-media` accepts `"photos": []`. The product's real logo goes on the end card, from
  the logo providers only (never drawn).
- **The UI cards are illustrations, not screenshots.** Rebuild the product's screens in the card style using only
  features, labels and steps the Step 07 claims support (official announcement or docs). Never invent a feature,
  number, customer name or result. If the source shows real screens, follow their structure; otherwise keep the
  cards generic, and add a small mono "ILLUSTRATIVE" label on the first card.
- **The creator is not the maker.** This is news about someone else's product: no "we", no "our product", no
  "coming soon" of our own. The end card names the product and its maker, then the creator end card follows.

## 1. Story arc (six scenes)
`HOOK → PROBLEM → FEATURE 1 → FEATURE 2 → OUTCOME → END CARD`

| Scene | Ask yourself |
|---|---|
| Hook | what does it do, in about 5 words? |
| Problem | what is broken today? 4–5 short lines, ending in the product's name |
| Feature 1 | where does the user live in the product? (a UI card that builds) |
| Feature 2 | what is the "wow" action? (a UI card that works: typing, check steps) |
| Outcome | what does done look like? (a UI card that resolves: a status flip) |
| End card | product logo + name + status ("Available today", "Open source", "In beta") + URL pill |

Each is one Step 07 scene. For a short post, drop Feature 2 (five scenes); for a long one, add Feature 3 with the
same structure.

## 2. Format and timing
- **Size:** the plan's `render.size`. 1080×1350 (4:5) for the LinkedIn feed, 1920×1080 (16:9) and 1080×1920 (9:16)
  also work. 30 fps. Write one composition per size with the same element ids and the same timeline.
- **100 BPM:** one beat = 0.6 s, one bar = 2.4 s. Scene changes land on beats; round Step 07's `duration_seconds`
  to whole beats.
- **Reference lengths (42 s film):** hook 5.4 s (9 beats), problem 6.0 (10), feature 1 10.2 (17), feature 2 9.0
  (15), outcome 6.0 (10), end card 5.4 (9). For about 30 s, cut Feature 2 or shorten each UI scene to about 7 s.
- **Inside a UI scene (10.2 s example):** label rises 0.1 s → headline blurs in 0.25 s → card rises 0.6 s → rows and
  header build 1.15–1.6 s (0.1 s apart) → content items 2.0–3.9 s (about 0.6 s apart) → secondary panels 4.3–5.6 s
  → highlight tags pop 6.3 / 6.9 / 7.5 s → hold with a slow camera push (scale 1 → 1.035) → blur-out at 9.75 s.
- **Rules:** hold at least 2 s after the last tag pops; every scene exits with a 0.45 s blur-out (opacity 1 → 0, blur
  0 → 16 px, scale → 0.985); one focus at a time (a new element starts when the previous one is about 60% done).
- The creator end card is mounted after the film's end card as usual. Voiceover captions, if any, use the house
  caption band in Plus Jakarta Sans on a dark green pill, inside the safe zone.

## 3. Tokens
| Token | Value | Role |
|---|---|---|
| Background | `#06140F` | near-black green, every frame |
| Line glow | `#1F6B4A` | diagonal line pattern; brand green for UI buttons and agent bubbles |
| Glow highlight | `#4CD08F` | tag dots, logo dot, sparkle icon; tiny only |
| Text | `#FFFFFF` | headlines on the dark background |
| Dim text | `rgba(255,255,255,0.4)` | story lines before they light up |
| Label text | `rgba(255,255,255,0.62)` | mono labels |
| Card surface / ink / secondary / rule | `#F7F9F8` / `#0E1C16` / `#5F6F68` / `#E2E9E5` | UI cards |
| Success green | `#1E9E62` | checkmarks, "Resolved", "Done" |
| Warning | `#FCEBD9` / `#A85A16` | "Open" status pill |

To fit the product's brand, change the background, line glow, glow highlight and success green to its colours,
keeping the dark background with light cards.

**Typography:** Plus Jakarta Sans (`assets/fonts/PlusJakartaSans-Variable.ttf`, OFL) and JetBrains Mono (bundled).
| Role | Style | 16:9 | 9:16 and 4:5 |
|---|---|---|---|
| Hero headline | ExtraBold 800, tracking −0.045em, line-height 0.98 | 150 px | 138 px (4:5: 120) |
| Scene headline | Bold 750, tracking −0.04em | 66–86 px | 76–92 px |
| Story lines | SemiBold 650, tracking −0.03em | 34–76 px | 36–64 px |
| Labels | JetBrains Mono 500, UPPER CASE, tracking 0.18em | 18 px | 18 px |
| Highlight tags | JetBrains Mono, UPPER CASE, tracking 0.14em | 17 px | 19 px |
| UI text in cards | Plus Jakarta Sans 500–800 | 15–24 px | 17–26 px |

UI text in cards is the one place below the 28 px body minimum; keep it to short labels and make the important line
of each card at least 28 px on 4:5 and 9:16.

**Label pattern:** `01 — INBOX`, `02 — ASK AGENT`, `03 — CLOSE THE LOOP.`: the number in glow green, the rest grey,
always directly above the headline it introduces.

**Background (drawn on a canvas from the timeline time):** diagonal lines at about −35°, every 26 px, 1.2 px wide,
12% opacity, as long dashes (140 on, 40 off) drifting along their length; two bright bands sweeping across at
150 px/s and 95 px/s that brighten the lines to 100% with a soft glow; a large soft green radial glow drifting
behind; a vignette to `rgba(3,10,7,0.85)` at the edges; on the end card the centre lines brighten for a final lift.

**Components:**
| Component | Spec |
|---|---|
| UI card | `#F7F9F8`, radius 26 px, shadow `0 40px 90px rgba(0,0,0,.55), 0 8px 24px rgba(0,0,0,.35)`, 1 px inner top highlight |
| Highlight tag | pill, background `#06140F`, 1.5 px border `#2E8F63`, green glowing dot, mono upper-case white text, outer ring `rgba(31,107,74,.18)` 6 px + soft glow |
| Status pill | rounded-full, 13–18 px text, tinted background with darker same-hue text |
| Avatar | circle with initials, muted solid colour (generic names only, never real customers unless the source names them) |
| Chat bubble | radius 20 px, one corner 6 px (customer grey `#E9EFEC`; agent brand green, white text) |
| Check step | 30 px circle: grey spinner ring → solid green with white tick |
| URL pill | glass pill: 6% white fill, 22% white border, green dot, the product's real URL, arrow at 60% |
| Logo lockup | real logo mark (about 120 px) + wordmark in Plus Jakarta Sans ExtraBold (108–112 px), 30–34 px gap, centred |

## 4. Layouts
- **16:9:** hook and end card centred (headline around y 400–700); problem lines left at x 200, 100 px apart; wide UI
  with label + headline across the top (y 110–220) and the card full width below (x 180–1740, y 290–980); panel UI
  with text on the left (x 170–760) and the card on the right (x 960–1760).
- **9:16:** hook and end card centred around y 640–1250, headline on 3 lines; problem lines at x 96, 64 px, long lines
  split; every UI scene stacks label + headline + story lines at the top (y 230–720) and the card full width below
  (x 60–1020); tags on card edges or just below. Keep content between y 230 and 1660; no line wider than 900 px.
- **4:5 (1080×1350):** as 9:16 but compressed: label + headline in y 90–330, card x 60–1020 from y 360 to 1260;
  hook and end card centred around y 420–900.
- **Converting 16:9 → vertical:** side-by-side becomes stacked; three-column UI becomes rows (list → avatar strip,
  thread full width, details side by side underneath); headlines get more, shorter lines.

## 5. Motion vocabulary
All motion eases out: quint `1 − (1 − u)^5` (GSAP `power4.out`) by default, cubic for fades, a gentle back-out
(overshoot 1.6) for tags.

| Move | Used for | From → to | Duration |
|---|---|---|---|
| Blur-in | headlines | opacity 0, blur 26 px, y +14, scale 1.02 → clear | 1.0–1.2 s |
| Rise | labels, UI items, rows, bubbles | opacity 0, y +14 to +40 → rest | 0.5–0.8 s |
| Card rise | whole UI cards | opacity 0, y +90, scale 0.97 → rest | 1.1 s |
| Pop | tags, status pills, URL pill | opacity 0, scale 0.55, y +10 → rest, slight overshoot | 0.55 s |
| Dim-in → whiten | story lines | appear at 40% white, then whiten one line at a time | 0.6 s in; 0.7 s whiten, 0.85 s apart |
| Scene-out | end of every scene | → opacity 0, blur 16 px, scale 0.985 | 0.45 s |

Special moves: typing at about 30 characters per second with a green caret (text must be deterministic per frame);
check steps (row rises, spinner 0.5 s, green check pops, 0.72 s apart); status flip (old pill shrinks 0.45 s, new
pill pops 0.1 s later); a timeline line growing from the top over 1.8 s; logo draw (a loop stroke to 86% over 1.3 s,
or the real logo scaling 0.6 → 1 and rotating −90° → 0 when it has no stroke form); a slow 3.5% camera push across
each UI scene.

## 6. Sound
- **Music:** `render.music = {"mood": "calm", "bpm": 100}`. The local synthesizer gives a soft four-chord bed with a
  kick, hats and an arpeggio at 100 BPM. It does not build the template's intro/build/full/end sections or the
  ping-pong delay; treat it as an approximation.
- **UI sound effects** from the bundled library (`video.sfx_library`), placed on the frames of their animations:
  - label appears, line lights up: `click-soft.mp3`, quiet;
  - UI item or card builds: `click.mp3`;
  - tag or pill pops: `pop.mp3`;
  - typing: `typing.mp3` (or `key-press.mp3` every few characters);
  - check step completes: `ping.mp3`, quiet;
  - big moment ("Resolved", the brand line): `chime.mp3`;
  - scene change: `whoosh.mp3` peaking on the cut; card entrance: `whoosh-short.mp3`;
  - logo: `impact-bass-2.mp3` with `chime.mp3`.

## 7. Content
- Only the Step 07 facts; never invent features, numbers, quotes, customers or availability.
- Hook about 5 words; problem lines under 6 words each; headlines 2–3 short lines; highlight tags 2–3 words, at most
  3 per scene, never covering text the viewer needs.

## 8. Pre-render checklist
- Every headline enters with a blur-in; nothing just appears.
- Story lines go from dim to white one at a time.
- UI builds in reading order: frame → header → items → side panels → tags.
- No tag covers text the viewer needs to read.
- Each scene holds at least 2 s after its last move.
- Vertical and 4:5: all content inside the safe zone; no line wider than 900 px.
- Busiest moment of each scene checked as a still.
- Product name, logo and URL are the real ones; UI cards show only sourced features.

## Reference
`launch-film-reference/`: the post-quantum news video made in this style at 4:5 (`index.html`, `build.py`, `reference-video.mp4`), with the arc mapped to a news story instead of a product (hook = the deadline, problem = the agencies, features = the risk and the standards, outcome = the first step, then the company lockup). The glowing line background is slow to render (about 10 min for a 53 s film).
