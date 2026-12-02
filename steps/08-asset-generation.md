# Step 08 — Asset Generation (Claude generates images through codex-imagegen)

Turn the approved Step 07 content into the post's media. Claude writes one prompt per image and generates it directly through the **codex-imagegen** Claude Code plugin, which uses the user's own ChatGPT account through the Codex CLI. Images are saved in the run, checked, packed and handed to Step 09.

There is:
- no browser and no manual download;
- no API key and no paid API;
- no template;
- no code-drawn image or page: Pillow only packs page images into a PDF.

A **video** is the exception, by design: motion design Claude composes in code and renders with **HyperFrames** (GSAP animation, story pictures, ffmpeg music bed, bundled sound effects, authentic logos, a voiceover when the story needs one, and the creator end card; no AI video footage). The full toolchain is in section 4a.

**Execution scope:** post level (`step-08/data/posts/<post-id>/`). **Dependencies:** Steps 06 and 07.
**Script:** `scripts/generation/assets/execute_step08.py`. **Config:** `config/asset-generation.yaml` (`generation:`).

## 1. Prerequisites (checked every time)

`execute_step08.py check` verifies seven things:
- Node;
- the plugin is installed;
- the plugin is enabled;
- the plugin script is present;
- the Codex CLI is installed;
- Codex is signed in with ChatGPT;
- image generation is usable (the plugin's `--doctor`).

`generate` runs the same check first and stops as `blocked` with the exact reason. Never report image generation as available without a passing check.

When a check fails, apply its fix. Do the parts Claude can do; ask the user only for the parts that need them:

| Failed check | Fix |
|---|---|
| `codex_cli` | Offer to run `npm install -g @openai/codex`. |
| `codex_chatgpt_login` | Run `codex login`. The user signs in with ChatGPT in the browser window it opens. |
| `plugin_installed` | The user runs `/plugin marketplace add https://github.com/Adamdesgns/codex-imagegen.git`, then `/plugin install codex-imagegen@codex-imagegen`, then `/reload-plugins` or restarts Claude Code. |
| `plugin_enabled` | The user runs `/plugin` and enables `codex-imagegen`, then `/reload-plugins`. |
| `image_generation_available` | Follow the doctor's hint. A usage limit means wait. |

For a video, `check` also reports the video toolchain under `video` (section 4a).

Run `check` again after each fix and continue once it passes. On a configured machine, `check` passes silently, so never ask the user to repeat setup.

## 2. What gets made

Media follows the Step 06 publishing format and the Step 07 required assets. Text and article posts get none (`no_media_required`).

| Asset | Images | Output |
|---|---|---|
| image: infographic, technical diagram, data visualization (images are infographics only; no editorial or decorative pictures) | exactly 1 | PNG or JPEG |
| document (carousel) | one per Step 07 page | PDF of the page images |
| video | optional Codex layers; free web photos through `video-media` | MP4 rendered by HyperFrames from Claude's composition (section 4a): kinetic captions, music bed and sound effects, a voiceover when chosen, the end card last. |

For a carousel, the first image is passed to the later pages as a style reference so the series matches.

**Infographic design guidelines.** Every infographic follows `references/visual-quality-standards.md`: it carries
the information its Step 07 `information_plan` puts on the visual (what happened, why it matters, and every other
planned answer), in the planned primary, secondary and supporting order, with visuals that explain relationships
rather than decorate, the canvas used well, every word readable on a phone, authentic logos, a source line, exact
facts and no leaked instructions. Balance matters: neither a pretty image that is too thin nor a page of text.
4:5 portrait by default. The look is always **clean vector information design with a little depth** (section 8 of the
standards): the kind of infographic people post on LinkedIn, built on a grid on a plain background, with labelled
diagrams and polished illustrations that have a light 3D or isometric feel, text and visuals sharing the canvas
about equally (text half or a little more), and at least three detailed sections. Never a painted or photoreal
scene, and never a bare list of text with small icons. Typography is chosen per post from `references/typography-library.md` and written into the prompt as a plan, colour is an
accent on a neutral ground, a few key elements get a neubrutalist outline and hard shadow, and whitespace rather
than boxes separates sections. Claude picks the layout archetype, typography, palette and illustration flavour
for the story, different from the previous two infographics (standards section 8, Variety). These rules apply to infographics only; other formats are unchanged.

**Infographics: at least 3 candidates, scored and compared.** Mark the asset `"infographic": true`; this is required when the Step 06 format is `infographic`. Plan at least `candidates.min_per_infographic` (3) images for it, each with its own `direction`. Each direction is a different layout archetype or arrangement of the same content (standards section 8), for example a numbered-steps list, a flow diagram and a cheat sheet grid, and each may also try its own typography direction, palette and illustration flavour. All of them share the same clean vector look with light depth, the balance of visuals and text and the full detail; a candidate never differs by rendering style (no painted, photoreal or scene versions). After `generate`, the asset waits as `awaiting_selection`. Then:
1. **Open every candidate and read all of its text.**
2. Raise `ai_generated_look` on any candidate that shows something from the Never list (standards section 8),
   `text_only_layout` on one that is mostly text with small icons, `thin_detail` on one that dropped sections
   or specifics and `off_style` on one whose typography fails the library's review (section 7), or with a saturated full-canvas colour or boxes
   around most sections, however good the rest is. Score each one with the infographic rubric (`references/visual-quality-standards.md` section 9): 0–10 for each
   criterion in `quality-assurance.yaml` `infographic_review`, every reject flag answered `true` or `false`, and notes.
   Check it against the brief's `information_plan`.
3. Run `select --run-id <id> --scores scores.json`.

A candidate can be selected only with a weighted score of 85 or more and no reject flag; the highest score wins. When
none passes, `select` lists each candidate's problems: fix the plan (Step 07) or the prompts and generate again. The winner becomes the post's asset in `final/`. The others are kept as drafts in `drafts/`, and the manifest records them as `draft_candidate`. `candidate_selection.json` records every score, the rank and the reason. Regenerating a candidate invalidates the selection, so it must be scored again.

### Fixed creator footer on every infographic

Every infographic (an asset with `"infographic": true`) gets the creator footer appended below the selected image when it is packed. It follows the T01 footer of transcript-to-visual:
- a full-width band with a thin grey rule on top;
- on the left, Parth Patil's circular portrait and name;
- on the right, the Tech Samrajya mark and wordmark (taken from techsamrajya.com) and `techsamrajya.com`.

How it is applied:
- **Exact artwork.** The footer is a prebuilt strip (`assets/branding/footer/`, see `SOURCES.md` there), never drawn by the image model, so the name and logo are always exact.
- **Image kept intact.** The generated image stays pixel for pixel above it. The canvas grows by the footer's height; nothing is cropped or scaled.
- **Tone follows the image.** The light (white) band is used when the image's bottom edge is light, and the dark (black) band when it is dark (`config/asset-generation.yaml` `footer`).
- **Recorded.** The manifest's final entry carries `footer`: the footerless `source` image, the tone, and the strip and its SHA-256.

Candidates are scored without the footer. Never ask the image model to draw the creator's name, photo or logo.

## 3. Brand logos

When the news is about a brand (a company, product or platform), the post uses that brand's **authentic** logo.
Step 07 lists it in `required_brand_assets` (`asset_type: "logo"`), and `produce` refuses a plan that leaves a
retrieved, required logo unused.

1. **Retrieve.** Write `brands.json`: `{"posts": [{"post_id": "post-001", "brands": [{"brand_id": "github", "name":
   "GitHub", "domain": "github.com"}]}]}`, using the brand's official domain (check it is the right company, not a
   namesake). Run `logos --run-id <id> --brands brands.json`. Each brand goes through the same free, keyless ladder
   used by transcript-to-visual, stopping at the first file that passes:
   1. Hunter Logos (`logos.hunter.io/<domain>`);
   2. lndev Logos (`logos.lndev.me/logos/<slug>.svg`);
   3. theSVG (registry match by website domain, then exact name).

   There is no API key, no Logo.dev and no generated stand-in. Invalid or unsafe files, favicons that are too small,
   social-preview banners and a file identical to another brand's logo (an acquired domain serving its parent's
   mark) are rejected automatically and the ladder moves on. SVGs are rendered with the installed headless Chrome.
   Results go to `posts/<post>/brand_assets/` (`<brand_id>.png`, `originals/`, `brand_assets.json`,
   `contact_sheet.png`).
2. **Inspect and approve.** Open `contact_sheet.png` (each logo on a checkerboard, white and black). If a logo is
   right, run `logos --run-id <id> --approve post-001:github,openai`. If it is wrong, add `"reject_providers":
   ["hunter"]` to that brand and run `logos --brands … --rerun`. A brand with no authentic logo is `not_found`: leave
   the logo out (the brand name in plain type is fine). Never ask the image model to draw a logo.
3. **Use it in the plan** (`images[].logos`):
   - `overlay` (default, exact): the logo file is composited onto the generated image by code, at a corner you choose
     (`top_left`, `top_right`, `bottom_left`, `bottom_right`) and `size` (fraction of the image width, 0.06–0.3,
     default 0.14), on a soft white plate (`chip`, forced when the logo has an opaque background). On an infographic
     use a transparent logo with `"chip": false` at about 0.08–0.10, so it sits on the plain background like part
     of the design. Pick the corner
     that suits the composition, and in the prompt ask to keep that area calm and free of text, and to draw no logos.
   - `reference`: the logo file is given to Codex ImageGen to integrate into the design (for example a product
     showcase or a comparison with several brands). Say in the prompt "use the attached logo exactly as provided".
     The model can still distort it, so Step 09 compares it with the original, and a wrong logo is a critical
     `fake_logo` issue.

   Infographics get the footer after the logos. Step 09 corrections re-apply both to the corrected image.

## 4. Writing the prompt

**Image posts are infographics only.** Never generate an editorial image, illustration, realistic or cinematic scene,
product showcase or announcement graphic as a post asset: those formats are disabled because a decorative picture does
not carry the news. The Step 06 subtype (`creative_asset_subtype`) decides what the prompt asks for:

| Subtype | The prompt asks for |
|---|---|
| Infographic, technical diagram or data visualization (`structured`) | The infographic prompt below, with `references/visual-quality-standards.md`. |
| Carousel pages | One image per page, with that page's text only. |
| Video layers (optional) | A textless background or illustration a scene animates over; the composition sets every word. |

Claude names the layout archetype, the typography plan (`references/typography-library.md`), the palette and the illustration flavour (standards
section 8, Variety) and the design bar; Codex ImageGen arranges within them. Never repeat the previous two
infographics' look, and never add text the brief
doesn't ask for. Only infographics
get the candidate comparison and the creator footer.

Follow the Step 07 brief: put `information_to_communicate` and the visual text in the asset, leave
`caption_only_information` and `excluded_information` out, aim at `reader_takeaway`, and keep every fact and
qualification exact. Never copy the caption into the media.

For an infographic, the prompt carries the content and the image model owns the design. Include:
- **What it is and who it is for:** "Create a clean vector LinkedIn infographic, vertical 4:5 portrait, for …". Leave out style words that invite a painted render ("premium", "stunning", "cinematic", "illustrated scene", "realistic", "textured").
- **The layout archetype** (standards section 8) in one sentence: "Layout: a numbered-steps list: …". Describe structure (columns, rows, cards, arrows), never a scene to paint.
- **The visuals, named one by one:** the labelled hero diagram or illustration near the top and what it shows, then the illustration, mini-diagram or chart inside each section, with the label on each of its parts. Say how big they are ("the hero diagram takes about a quarter of the page", "each card's illustration is as tall as its text"). A prompt that only lists text and icons produces a text slide. Plan `aspect_ratio: "4:5"` unless another format clearly suits the content better (for example 1:1 or 16:9). codex-imagegen produces true 4:5 (for example 1122×1402).
- **The topic in one sentence**, and the `central_message`.
- **The structure, from the brief's `information_plan`, in reading order.** For each section: its level (make the
  primary one the focal point, the secondary ones clearly next, the supporting ones smallest), what it must make the
  reader understand (`purpose`), the visual that explains it (`visual`: the diagram, flow, comparison, chart or
  icon and what it shows), and its exact text from Step 07 (`Section "How the exposure happens", secondary:
  a flow from … to …; labels "…", "…"`). Every text element of the asset appears once, spelled exactly.

  Keep essential facts, dates, figures and qualifications, hedged exactly as Step 07 hedges them. Labels and short
  lines, no paragraphs. Say what to keep small: no oversized numbers or headings, no large decorative art, no empty
  areas; give the space to the explanation. Quote only what the image needs, not the caption.
- **Footer:** `Source: …` with the source names only (no dates, no URLs), small.
- **The typography plan** (`references/typography-library.md`, sections 1–6), decided before the prompt is written and included as a block: "Typography: <direction>. Headline in <font, weight, style>: <what it looks like>, with <the key phrase treatment>. Section headings in <font, weight>. Body lines and labels in <font, weight>: <what it looks like>. Statistics in <treatment>. <Technical labels or annotations, if any>. <Colours, relative sizes, line spacing, phone readability>." Name each font and describe its appearance; never "professional" or "modern" fonts. First read the `Typography:` block in the previous two infographics' prompt files and choose a different direction unless the topics are related.
- **The rest of the look** (standards section 8, Variety): "Colour: <neutral ground>, <ink>, <accent> used only as an accent on about a fifth of the page. Illustration style: <one flavour>."
- **Close with the design bar:** "Design: clean modern editorial information design with a restrained neubrutalist finish, the kind a designer builds in Figma. A plain neutral background; the bright colour is an accent, never the background. A clear grid with equal margins. Only a few key elements (name them: for example the stat tiles, the number badges and one callout) have a solid dark outline and a hard offset shadow with no blur; every other section sits open on the background, separated by whitespace and at most a thin hairline. Do not box every section and do not draw a border around the page. Illustrations in the one style named above, flat fills with a clean dark outline and a light 3D feel. Visuals and text share the page about equally. Dense and detailed but tidy, no large empty areas. Strictly no photorealism, no painted or cinematic scenes, no people or characters, no metallic, chrome or glass materials, no glow, neon or light effects, no gradients, no texture or grain, no decorative props. Short labels and lines only, no paragraphs. The only text in the image is the text quoted above, each piece once, spelled exactly. No other words, numbers or facts, and no logos."

Never repeat the previous two infographics' combination of typography, palette, illustration flavour and archetype. Never put instructions that could be drawn as text inside quotes. When a candidate comes back painted or rendered, rewrite the prompt and generate fresh; don't ask the model to repair that image.

## 4a. Video: motion design with HyperFrames

A LinkedIn video is **professional motion design**, never a slideshow of stills with a camera move and never AI
footage. Claude designs and codes every video as a HyperFrames composition; the toolchain is free, local and needs
no account or API key.

### The video toolchain

| Job | Tool | Where it comes from |
|---|---|---|
| Video engine: renders the HTML composition to MP4 frame by frame (deterministic) | **HyperFrames CLI** (`hyperframes`, pinned in `video.package`, currently `hyperframes@0.10.4`) | npm, run through `npx`; telemetry and update checks off (`HYPERFRAMES_NO_TELEMETRY=1`, `HYPERFRAMES_NO_UPDATE_CHECK=1`, set by `video.py`) |
| How to write a composition (contract, timing, captions, motion, review) | **HyperFrames skills**: `hyperframes`, `hyperframes-core`, `hyperframes-animation`, `hyperframes-keyframes`, `hyperframes-creative`, `hyperframes-registry` | `~/.claude/skills/` (read `hyperframes/SKILL.md` first) |
| Animation | **GSAP** (one paused timeline); **three.js** only where 3D helps | loaded in the composition from jsdelivr |
| Layout, kinetic type, icons, diagrams, charts, counters, captions | HTML, CSS and inline SVG written by Claude | the composition itself |
| Style ideas for scenes (charts that draw, flat vector explainers, exploded views, maps, line art) | **claude-animation-skills**: `graph`, `kurzgesagt`, `breakdown`, `map-route`, `minimalistic-graphics`, `dan-koe`, `low-poly`, `minecraft`, `stick-figure`, `zach-d-films` | `~/claude-animation-skills` (MIT), linked into `~/.claude/skills/`; borrow techniques, don't copy their 9:16 templates |
| Brand logos | the approved authentic files from `logos` (Hunter → lndev → theSVG) | `posts/<post>/brand_assets/`, staged as `assets/logos/<brand_id>.png` |
| Story pictures: free web photos (official press images, product shots, Unsplash, Pexels, Pixabay, Wikimedia Commons and similar free-to-use sources) | downloaded by `video-media` (https only, checked to be a real image, resized) | `assets/photos/<photo_id>.jpg`; the URL is kept in `media.json`, no on-screen credit needed |
| Generated pictures (a scene, illustration or background no free photo shows) | **Codex ImageGen** (codex-imagegen plugin) | `images[]` in the plan, staged as `assets/images/<image_id>.png` |
| Voiceover, when the story is better told with a voice | **Kokoro** (open source, local; voice `am_michael`, the user-approved "after-natural" settings in `voice.py`) | made by `video-media` as `assets/audio/voice.wav`, each scene spoken inside its own window, with caption timings |
| Creator end card (LinkedIn-style profile card: cover band, photo, name, headline, brand, profile URL, a cursor clicking **Follow** → **Following**; no follower count) | `end_card.py`, data from `config/creator-profile.yaml` and `video.end_card` | made by `video-media` as `compositions/end-card.html`, mounted as the last clip |
| Music bed | **ffmpeg** synthesis (`video.music_bed`: pad, kick, hats, arpeggio; moods `bright`, `confident`, `calm`, `tense`) | made at render time as `assets/audio/music.wav`; royalty-free |
| Sound effects (whoosh, pop, click, chime, impact, typing, riser…) | bundled **Pixabay-licensed** library of the `media-use` skill | `~/.claude/skills/media-use/audio/assets/sfx/` (`video.sfx_library`), staged as `assets/sfx/<name>.mp3` |
| Probe, contact sheet, review frames, loudness | **ffmpeg / ffprobe** | system install |

**Not used:** AI video generators (Veo, Runway,
Sora and similar: paid, blocked by policy), HeyGen sign-in or its music catalog, the drawing skill, Remotion, and
the old "one Codex image per scene + ffmpeg zoom" route (removed).

`check` reports the video toolchain under `video` (npx, ffmpeg/ffprobe, the pinned package, the sound-effect
library) and `generate` stops as `blocked` with the fix when one is missing. To install from scratch:
Node.js 18+ and ffmpeg; the HyperFrames skills (they include `media-use`); optionally
`git clone https://github.com/artemnovitckii/claude-animation-skills ~/claude-animation-skills && ./install.sh`
(without `--voice`). The CLI itself is fetched by `npx` on first use.

### Voiceover, pictures and end card (`video-media`)

Before writing the composition, decide two things per video and write `media.json` (any path):

```json
{"videos": [{"post_id": "post-001", "asset_id": "asset-01", "size": "1080x1350",
  "voiceover": {"use": true, "reason": "a product walkthrough is easier to follow when it is spoken"},
  "photos": [{"photo_id": "launch-stage", "url": "https://…/press/keynote.jpg", "scene_id": "scene-02",
              "purpose": "the launch keynote the news is about"}]}]}
```

- **Voiceover, decided per story.** Use it when a voice makes the story easier to follow: walkthroughs, launches
  with several steps, explainers, anything where reading captions at speed would be tiring. Leave it out for a
  punchy stat, a short visual reveal or a story the motion and captions carry alone (music and sound effects only).
  The `reason` names why for this story.
- **Pictures.** Real photos make news concrete: the product, the people on stage, the place. Prefer the official
  press image; otherwise a free-to-use photo (Unsplash, Pexels, Pixabay, Wikimedia Commons). Never a stand-in that
  pretends to be the real thing, never a logo from a photo (logos come from `logos`). When no free photo shows what
  the scene needs, plan a Codex-generated picture in `images[]` instead (never of a real, named person).

`video-media --run-id <id> --media media.json` then writes into `compositions/<asset_id>/`: `assets/audio/voice.wav`
(when used), `assets/photos/*.jpg`, the end card (`compositions/end-card.html`, `assets/end-card/`) and
`media.json`, which holds the caption chunks with their start and end times on the spoken words, the picture sizes,
the root `data-duration` (Step 07 scenes + the end card) and the exact end-card host HTML. A scene whose spoken
narration does not fit is refused: shorten the narration or lengthen the scene in Step 07. Rerun `video-media`
whenever Step 07's scenes or the size change; `generate` refuses a stale `media.json`.

### Writing the composition

Claude writes `posts/<post>/compositions/<asset_id>/index.html` from Step 07's scenes and its `media.json`:

- **Structure:** the root `data-duration` equals the sum of Step 07's scene durations. One element per scene has
  `id="scene-NN"`, timed with `class="clip"`, `data-start` and `data-duration`. One paused timeline is
  registered as `window.__timelines["main"]`. Use `fromTo`, no runtime randomness, timers or network data, and
  no CSS `transform` on GSAP-animated elements.
- **Content:** each scene's `on_screen_text` appears verbatim as its headline. The narration runs as kinetic
  captions (short chunks inside the title-safe area). With a voiceover, show each caption chunk exactly from its
  `start` to its `end` in `media.json` (the active word group highlighted), and add
  `<audio id="voice" src="assets/audio/voice.wav" data-start="0">`; keep the music around `data-volume` 0.12–0.18
  under the voice. Pictures sit in their scene as designed elements (masked, framed, parallax, slow push, split
  screen), never as a full-screen slideshow. Diagrams, counters, charts and flows are drawn and animated
  in code; only what has no authentic source is drawn.
- **Source, once:** show the source name once, small (for example `Source: OpenAI`), in the scene where its fact
  first appears, for about 2–3 s, then fade it out. The name only: no date, no URL, no "as of". It never stays
  on screen and never takes a band of its own.
- **Animation everywhere:** every scene moves: kinetic type, elements that build, diagrams that draw, counters,
  masks, camera pushes and transitions with purpose. Nothing sits still for more than about 2 s, and no scene is a
  static card with a fade. Read `hyperframes-animation` and use its blueprints.
- **Design:** a fresh look per topic (palette, type, motion language); strong hierarchy, readable on a phone, a
  hook in the first second, a new beat every 2–4 s, transitions with purpose.
- **Typography that changes per video:** pick an attractive pairing for this topic (a display face for headlines,
  a clean face for captions and labels) and don't reuse the previous video's pairing. Bundled families: Inter,
  Poppins, Montserrat, Outfit, Nunito, Oswald, League Gothic, Archivo Black, Playfair Display, EB Garamond,
  Roboto, Open Sans, Lato, Space Mono, IBM Plex Mono, JetBrains Mono, Source Code Pro. For example: League Gothic
  + Inter for punchy news, Playfair Display + Lato for business stories, Archivo Black + Outfit for launches,
  Space Mono + Inter for developer tools. Any other family needs its font file in `assets/fonts/` with
  `@font-face`. `generate` records the families used (`video.fonts`).
- **Colour, used with restraint:** one dark or light base, one accent and at most one supporting colour, chosen
  for the topic (a brand's own colour when it is about that brand). Text always has strong contrast with what is
  behind it (at least 4.5:1); no neon-on-neon, no clashing complementary pairs, no rainbow of colours per scene.
  Keep the palette the same across all scenes of one video.
- **Borders and lines:** hairlines only (1–2 px at 1080 wide), low contrast (white or black at 10–25 %
  opacity). Separate elements with spacing, a soft shadow or a fill tone rather than outlines; never thick or
  bright borders, and one corner radius throughout. Bundled fonts only (Inter, JetBrains
  Mono, Montserrat and the others in `hyperframes/references/format.md`).
- **Brand logos:** list approved logos in `render.logos`; animate them as the exact files, never redrawn. A logo
  with dark ink goes on a light card.
- **Audio:** `render.music: {mood, bpm}` adds the bed (keep it around `data-volume` 0.3); sound effects sit on the
  visible actions they accent. Every `<audio>` has an `id`. `render.music: null` gives silence.
- **End card:** paste `end_card.host_html` from `media.json` as the last children of the root (the card's clip and
  its two sound effects) and set the root `data-duration` to `total_seconds`. Don't restyle or recreate the card;
  change the creator's data in `config/creator-profile.yaml` (`name`, `headline`, `linkedin_url`) and the photo
  and brand in `video.end_card`.
- **Size:** `render.size` is one of `video.sizes`: 1080x1350 (4:5) first for the feed, then 1080x1080, 1920x1080,
  1080x1920.
- **Plan asset:** `{"approach": "motion_graphics", "images": [], "render": {"kind": "video", "file_format": "mp4",
  "engine": "hyperframes", "composition": "compositions/<asset_id>", "size": "1080x1350", "music": {"mood":
  "confident", "bpm": 104}, "logos": ["<brand_id>"]}}`.

### Rendering and review

`generate` stages the media into the composition's `assets/`, runs `hyperframes check`, renders with
`--quality delivery --strict`, then verifies the duration (Step 07 scenes + end card; the content alone within
Step 06's range), size, the end card mount, the voiceover track and audio, and writes
`previews/<asset>-contact-sheet.png` plus one frame per scene (60% into each scene) and one of the end card after
the click, for Step 09.

**Look at the contact sheet and every scene frame.** Check for overlaps (text under captions), anything parked
mid-frame, unreadable text, stray highlights and logo accuracy. Fix the composition, render just that window as a
draft (`npx -y hyperframes@<pin> render . --start A --end B --quality draft -o draft.mp4`, with the telemetry
variables set), then rerun `generate`. A full 60 s render takes about 6 minutes.

## 5. Running it

1. Run `check`, and fix anything that fails (section 1).
2. Run `prepare --run-id <id>`, then read `step-08/data/asset_generation_context.json`. It holds the Step 07 content, briefs and exact text per asset.
   If the post names brands (`required_brand_assets`), retrieve and approve their logos (section 3).
   For a video: write `media.json`, run `video-media --run-id <id> --media media.json`, then write the composition
   (section 4a). `produce` checks the composition, so it comes first.
3. Claude writes the plan (`generation_plan` in `schemas/assets.schema.json`). Per asset:
   - `approach`, `approach_reason`;
   - `render` (`kind`, `file_format`, `pages`; for video `engine`, `composition`, `size`, `music`, `logos`, see 4a);
   - `images`: `image_id`, `purpose`, `prompt`, `aspect_ratio` (and an optional `scene_id` for a video layer).
4. Run `produce --run-id <id> --plan plan.json`. It validates the plan and writes `posts/<post>/prompts/<image_id>.txt`.
5. Run `generate --run-id <id>`. It:
   - generates every image into `posts/<post>/generated_images/<image_id>.png`;
   - checks that each file is a valid image, at least `min_side_pixels`, with the planned aspect ratio;
   - packs each asset;
   - infographics wait for `select` (see section 2);
   - once every asset is rendered, writes `final/`, `asset_manifest.json`, `generation_report.json` and `validation_report.json`, marking the media ready for Step 09.
6. **Open and look at every generated image.** Show it to the user, and read every word for misspellings or added facts. To fix one, edit its prompt, run `produce --rerun`, then `generate` again. Unchanged images are reused, and replaced ones move to `history/`.

**Failures.**
- A timeout is retried `max_retries` times.
- A refusal (exit 4), a sign-in or usage-limit error (exit 3) or a missing Codex (exit 2) is not retried. It is recorded on the image with Codex's message, and the asset is left `generation_failed`, not handed to Step 09.
- Find the cause:
  - run `check`;
  - read the error;
  - for a refusal, change one thing in the prompt.

  Ask the user only for what Claude cannot fix. Never fall back to another provider, Cloudflare or code-drawn images.

**User-requested variants.** A new `asset_id` with `variant_of` and `variant_reason`. It is one image.

## 6. Outputs (`posts/<post-id>/`)

- `brand_assets/`: the retrieved logos, their provenance (`brand_assets.json`) and the contact sheet;
- `prompts/`: the prompt per image, plus `SOURCES.md`, the plugin's log of prompt, Codex version and thread;
- `generated_images/`, `rendered_assets/`, `previews/`, `final/`, `drafts/` (infographic candidates not selected), `candidate_selection.json`;
- `production_state.json`: per image, the status, file, size, SHA-256, prompt file, provider, Codex version, attempts and errors;
- `asset_manifest.json`, `generation_report.json`, `validation_report.json`.

`execution_state.json` records the prerequisite check and each generate run. Nothing is published or written to Sheets, and `publishing_ready` stays false until Step 09.
