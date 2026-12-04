# LinkedIn Content Skill

A Claude Code skill that finds today's relevant news in your field, verifies it claim by claim, picks the best
stories and writes the LinkedIn posts. It makes the media too (infographics, PDF carousels, motion-design videos),
quality-checks every post and saves the finished posts in a Google Sheet.

That is where the skill ends: it never posts to LinkedIn and never picks a publishing time. Publishing is a separate,
optional flow (see [Publishing](#publishing-separate-and-optional)).

## Examples

Infographics and videos made by the skill. Every infographic gets its own look, format, palette and background
canvas, and every video gets the style that fits its story best.

**Infographics** (code-drawn looks with different canvases; each one carries the Tech Samrajya footer):

| | | |
|---|---|---|
| ![Pastel look, numbers format, dotted canvas](docs/examples/infographic-pastel-3-numbers-dots.jpg) | ![Soft 3D look, timeline format, graph-paper canvas](docs/examples/infographic-soft3d-1-timeline-graph.jpg) | ![Editorial look, comparison format, paper canvas](docs/examples/infographic-editorial-2-comparison-paper.jpg) |
| Pastel · numbers · `dots` | Soft 3D · timeline · `graph` | Editorial · comparison · `paper` |
| ![Whiteboard look, steps format, grid canvas](docs/examples/infographic-whiteboard-4-steps-path-grid.jpg) | ![Magazine look, cheat sheet format, halftone canvas](docs/examples/infographic-magazine-5-cheat-sheet-halftone.jpg) | ![Pastel look, cause and effect format, diagonal canvas](docs/examples/infographic-pastel-6-cause-effect-diagonal.jpg) |
| Whiteboard · steps · `grid` | Magazine · cheat sheet · `halftone` | Pastel · cause and effect · `diagonal` |

**Videos.** The same news story (Cloudflare moving its post-quantum deadline from 2029 to 2027) in each video
style. Click a preview for the full video with sound:

| | | |
|---|---|---|
| [![photo style](docs/examples/video-photo.gif)](docs/examples/video-photo.mp4) | [![blueprint-storybook style](docs/examples/video-blueprint-storybook.gif)](docs/examples/video-blueprint-storybook.mp4) | [![editorial-chapters style](docs/examples/video-editorial-chapters.gif)](docs/examples/video-editorial-chapters.mp4) |
| `photo`: motion kit + real photos | `blueprint-storybook`: hand-drawn explainer | `editorial-chapters`: two-sided story in chapters |
| [![comic-timeline style](docs/examples/video-comic-timeline.gif)](docs/examples/video-comic-timeline.mp4) | [![motion-reel style](docs/examples/video-motion-reel.gif)](docs/examples/video-motion-reel.mp4) | [![launch-film style](docs/examples/video-launch-film.gif)](docs/examples/video-launch-film.mp4) |
| `comic-timeline`: bouncy year-by-year comic | `motion-reel`: beat-cut studio reel | `launch-film`: product launch with UI cards |
| [![signal-hud style](docs/examples/video-signal-hud.gif)](docs/examples/video-signal-hud.mp4) | | |
| `signal-hud`: typographic lab-instrument film (9:16) | | |

---

## Setup

**With Claude Code (easiest).** Open Claude Code anywhere and paste:

> Install this skill: https://github.com/Lokendra0001/linkenIn-content-skill

Claude clones the skill, installs what it needs, asks who you are and what you want to post about, and checks that
everything works.

**Or clone it yourself:**

```bash
git clone https://github.com/Lokendra0001/linkenIn-content-skill.git ~/.claude/skills/linkedin-content-automation
cd ~/.claude/skills/linkedin-content-automation && python3 scripts/setup.py install
```

Then open Claude Code and type `/linkedin-content-automation`.

Either way, two things are yours to do:

1. **Sign in to ChatGPT** in the browser window that `codex login` opens (images are made with your ChatGPT plan).
2. **Type your credentials** in a Terminal window, so they never go into the chat:

   ```bash
   cd ~/.claude/skills/linkedin-content-automation && python3 scripts/setup.py env
   ```

| Key | Value |
|---|---|
| `GOOGLE_SHEETS_SPREADSHEET_ID` | The ID from the spreadsheet URL |
| `GOOGLE_APPLICATION_CREDENTIALS` | Path to the service-account JSON key (copied to `secrets/service-account.json`) |
| `PERSISTENCE_PROVIDER` | Keep the default |
| `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, `CLOUDINARY_API_SECRET`, `CLOUDINARY_FOLDER` | From the Cloudinary dashboard |
| `GITHUB_TOKEN` | Optional |

`python3 scripts/setup.py check` prints ✓ or ✗ for every prerequisite, each ✗ with its fix. Credentials stay in
`.env` (git-ignored) and are never printed in logs, reports or the Sheet.

**Your brand.** The name, LinkedIn URL and tagline on the video end card come from `creator` in
`config/creator-profile.yaml`, and the logo from `video.end_card.portrait` in `config/asset-generation.yaml`. The
infographic footer is built from `assets/branding/footer/footer.html`. It is set up for **Tech Samrajya**: the
company logo and name, the Tech Samrajya mark and techsamrajya.com, and
[linkedin.com/company/tech-samrajya](https://www.linkedin.com/company/tech-samrajya/). To use your own brand, change
those values and the files in `assets/branding/footer/`, then rebuild the footer strips (see
`assets/branding/footer/SOURCES.md`).

---

## Codex or code for the visuals

`USE_CODEX_FOR_VISUALS` in `.env` picks how images are made: `true` uses Codex ImageGen with your ChatGPT plan,
`false` draws every infographic in code, with no Codex needed (carousels and video image layers still need Codex).

- **Looks:** code-drawn infographics take turns between a hand-drawn whiteboard sketch and four designed looks
  (pastel, magazine, soft 3D and editorial, each with a hero illustration). The same look never runs twice in a row.
- **Formats:** the format comes from the news (timeline, comparison, numbers, steps, cheat sheet, cause and effect),
  starting from the templates in `references/infographic-templates/<look>/`. A design never repeats one from the
  last two runs.
- **Canvases:** each infographic also gets a background canvas that suits the story: `dots`, `grid`, `graph`,
  `ruled`, `diagonal`, `cross`, `isometric`, `halftone`, `paper` or `plain`. Two infographics in one run never share
  a canvas.
- **Footer:** every infographic gets the brand footer, added in code. The strip is transparent and sits on the
  image's own bottom colour, so it never adds a white band. Its text turns white on dark images.

## Videos

Every video is coded motion design (HyperFrames, rendered frame by frame), never AI footage and never a slideshow.
For each story Claude picks the best-fitting of eight styles. The guides are in `references/video-styles/`, and
each style that has a sample also has a reference video (the `photo` style is built on `scripts/generation/assets/motion_kit/`):

| Style | Best for |
|---|---|
| `photo` | launches, companies, people, places, hardware: at least 3 real photos (press, Wikimedia Commons, Unsplash, Pexels) plus real logos and seals |
| `editorial-chapters` | two sides: rivalries, lawsuits, deals, company vs regulator |
| `comic-timeline` | a road over years: a company's rise, a product's history |
| `blueprint-storybook` | explainers, standards, cause and effect |
| `motion-reel` | one punchy number, trend or new mark |
| `launch-film` | a product or feature launch, shown with UI cards |
| `saas-promo` | offers and pricing: bundles, price cuts, free tiers |
| `signal-hud` | cold, technical AI, security and policy stories: a risk, a deadline, a warning |

The plan records why the style fits (`style_reason`), and the same style is never used three videos in a row.
Videos have an optional voiceover (Kokoro, local), captions timed to it, a synthesized music bed, sound effects, and
the brand end card (Follow → Following). A video is rejected if its picture stands still for 2.5 s or more.

---

## Tell Claude what to post about

The skill has no fixed topic. It researches whatever your content preferences say, picks the stories that fit your
niche and audience best, and writes the posts for those readers.

**During setup**, Claude asks for your niche, topics, audience and tone and saves them.

**Any time after**, just say what you want in Claude Code, in plain words:

> Cover fintech and payments instead of web development, and write for product managers.

> Add cybersecurity as a topic, about a fifth of my posts.

> Less news, more how-to posts. And make it 2 posts per run.

Claude updates your preferences, also switches the official blogs and projects it follows to match, checks the
result and shows it to you. The next run fetches news for the new topics.

| You can set | Example |
|---|---|
| Your niche and the topics to research | "AI agents, developer tools, SaaS" |
| How much of each subject | "40% AI, 30% mobile, 30% startups" |
| Who you write for | "founders and CTOs" |
| The kind of posts | news, educational, tool comparisons, business insights |
| Tone and things to avoid | "conversational, no hype, no emojis" |
| Posts per run | "2 posts per run" (3 by default) |

To see what is set right now:

```bash
.venv/bin/python scripts/research/execute_step02.py preferences
```

Prefer editing files? Topics and weights are in `config/creator-profile.yaml`, the kind of posts in
`config/content-preferences.yaml` and the sources in `config/research-sources.yaml`. Weights in each list must
total 100; the command above tells you if something is off.

---

## Running the skill

Open Claude Code in the `linkedin-content-automation` folder and ask:

> Read SKILL.md and run a full batch: find today's news and produce 3 posts through Step 10.

Claude runs every step, makes the decisions each step asks for, shows you each step's result and stops if something
needs you (a missing setting, a failed check). Other useful requests:

> Run Steps 02–04 only and show me the selected topics.
>
> Continue run `<run-id>` from Step 08.
>
> Step 09 rejected post-002, fix it and review again.

`setup.py install` links the skill into `~/.claude/skills/`, so you can also type `/linkedin-content-automation`
from any folder.

### After the run

- Look at `runs/<run-id>/step-10/summary.md` and the Google Sheet: the 3 new posts are yellow.
- Publish them yourself from the Sheet, or let the optional publishing flow do it. A published row turns green.
- Run the skill again when you need more posts (every 3 days suits one post a day). To refresh the Sheet by hand: `.venv/bin/python scripts/persistence/content_sheet.py sync`.

---

## How it works

```mermaid
flowchart LR
    A[You run the skill<br/>every 3 days] --> B[01-04<br/>Find, verify and<br/>select news]
    B --> C[05-07<br/>Plan, choose format,<br/>write]
    C --> D[08<br/>Make media]
    D --> E[09<br/>Quality check]
    E --> F[10<br/>Upload media +<br/>write Google Sheet]
```

Each run makes **3 new posts**, ready in the Google Sheet.

| Step | What happens | Who does the thinking |
|---|---|---|
| 01 Creator profile | Loads who you are, your audience and preferences from `config/`. | Claude reviews |
| 02 Market research | Searches news sources, releases and trends; drops irrelevant results. | Claude plans and reviews; scripts collect |
| 03 News verification | Checks sources, dates, facts and duplicates, claim by claim. | Claude decides; scripts collect evidence |
| 04 Topic selection | Scores every verified story and keeps it in the backlog. The best ones (score 75+) are selected; the rest wait as reserves. | Claude scores; scripts rank and store |
| 05 Content strategy | The angle, the message, what the reader should take away. | Claude |
| 06 Format selection | Text, infographic, PDF carousel or video, chosen per story. Each run has exactly **1 video** and at most **2 infographics**. | Claude; scripts enforce the rules |
| 07 Content writing | The post text, the text on the media, and a brief for each asset. An infographic also gets an *information plan*: what the reader must understand from the image alone. | Claude; scripts check |
| 08 Asset generation | Infographics through Codex ImageGen (3 candidates, the best is kept) or drawn in code (5 looks, 6 formats, 10 canvases); PDF carousels; videos as HyperFrames motion design in the best-fitting of 8 styles; authentic brand logos; the brand footer and end card. | Claude designs; tools render |
| 09 Quality assurance | Claude opens every real file and reads every word. Facts, writing, design, readability. Infographics must score 85/100 on their own rubric. Problems are corrected (up to 3 rounds) or the post is rejected. | Claude reviews; scripts score |
| 10 Final export | Uploads the approved media to Cloudinary, checks each link, writes the post to the Google Sheet. | Scripts |

Every step writes a readable `summary.md` in `runs/<run-id>/step-NN/`, so you can see what it did without opening JSON.

### The Google Sheet (Content tab)

One row per story, filled by the skill. **Uploaded** and **Published Date** are left for whoever publishes the post.

| Column | Meaning |
|---|---|
| Topic, News Date, Source, Score | The story, when it happened, where it came from, how strong it is |
| Found On / Post Created On / Updated On | When the skill found it, made the post, and last changed the row |
| Update Reason | Why the row changed (e.g. "Score up 72 → 90: …", "Post exported") |
| Type, Post Title, Post URL, Post Description | The format, the media link(s) and the full post text |
| Uploaded, Published Date | Set when the post is published (by you or by the optional publishing flow) |

Rows are coloured automatically: **light green** = published, **light yellow** = post ready and waiting, white = no
post yet. Published rows stay on top; waiting rows are sorted by score.

---

## What you need

Claude installs the tools for you during setup. The accounts are yours to create.

| What | Needed for | How to get it | Check |
|---|---|---|---|
| **Claude Code** | Everything: Claude does the research, writing and review | <https://claude.com/claude-code> | — |
| **Python 3.12+** | All scripts | <https://python.org> | `python3 --version` |
| **Node.js 18+** (with `npx`) | Image plugin and video rendering | <https://nodejs.org> | `node --version` |
| **ffmpeg** (with `ffprobe`) | Video, music bed, previews, checks | `brew install ffmpeg` | `ffmpeg -version` |
| **Codex CLI**, signed in with a ChatGPT account | Image generation (uses your ChatGPT plan, no API key) | `npm install -g @openai/codex`, then `codex login` | Step 08 `check` |
| **codex-imagegen** Claude Code plugin | Image generation | In Claude Code: `/plugin marketplace add <marketplace URL from config/asset-generation.yaml>`, then `/plugin install codex-imagegen@codex-imagegen` | Step 08 `check` |
| **HyperFrames** (CLI and skills) | Motion-design video | The CLI runs through `npx` automatically (version pinned in `config/asset-generation.yaml`). Install the HyperFrames skills into `~/.claude/skills/` (they include the sound-effect library) | Step 08 `check` |
| **Cloudinary** account (free plan) | Hosting the approved media, so the Sheet can link to it | <https://cloudinary.com>. In Settings → Security, turn on **"Allow delivery of PDF and ZIP files"** (needed for PDF carousels) | Step 10 `check` |
| **Google Sheet + service account** | The Content tab where the posts are saved | Create a Google Cloud service account, download its JSON key into `secrets/`, share the spreadsheet with the service account's email (Editor) | Step 10 `check` |
| **Kokoro voice** (open source, local) | Video voiceover | Installed by `setup.py install` (needs Python 3.10–3.13) | `setup.py check` |
| *Optional:* `GITHUB_TOKEN` | Higher GitHub rate limits in research | A GitHub personal access token | — |

Everything is free: no paid APIs are used, and the skill never falls back to a paid service.

---

## Publishing (separate and optional)

The skill's job ends when the posts are in the Google Sheet. To publish them automatically, the [`n8n/`](n8n/)
folder holds a ready-made n8n workflow that posts one waiting row a day to LinkedIn and marks it as uploaded. It is
its own flow with its own setup: see [n8n/README.md](n8n/README.md). The skill works the same with or without it.

---

## Quality rules the skill enforces

- **Facts:** every statement comes from a verified claim; nothing invented, no fake experience, sources attributed.
- **Freshness:** a story that would be stale by its publishing day is not used; old news is expired automatically.
- **Format mix:** each run has exactly 1 video, at most 2 infographics; images are infographics only.
- **Infographics:** a soft 3D look (a composed 3D hero, glossy 3D icons, soft-shadow cards) or a code-drawn look, alternating between a hand-drawn whiteboard sketch and designed pastel, magazine, soft 3D and editorial looks (its format picked from the news: timeline, comparison, numbers, steps, cheat sheet or cause and effect), with real detail, no painted AI look and no text slides; a background canvas chosen per story. Soft 3D is made with Codex ImageGen; without Codex every infographic is drawn in code; information and visuals in balance; the reader understands the story from the image alone;
  scored on the real image (85/100 minimum, hard rejection for wrong facts, clipped text, fake logos and so on).
- **Logos:** the brand's real logo from a free source, never drawn by a model.
- **Video:** professional motion design in the style that fits the story, never the same style three times in a row; `photo`-style videos show at least 3 real photos; no picture stands still for 2.5 s or more.
- **Duplicates:** a story already published or already in the queue is skipped.

Details are in `SKILL.md`, the `steps/` files and `references/`.

---

## Folder layout

| Path | Contents |
|---|---|
| `SKILL.md` | The skill's entry point: workflow and rules Claude follows |
| `steps/` | Instructions per step (01–10) |
| `references/` | Writing, design, verification and storage guidelines; `infographic-templates/` (5 looks × 6 formats) and `video-styles/` (8 style guides with reference videos) |
| `config/` | Your profile, preferences, scoring, formats, QA thresholds, publishing window |
| `scripts/` | The deterministic code for each step |
| `schemas/` | The contract every step output is validated against |
| `assets/` | Branding (Tech Samrajya footer and logo), fonts, icons, logos |
| `n8n/` | The optional, separate publishing workflow for n8n |
| `docs/examples/` | Sample infographics and videos made by the skill |
| `tests/` | Unit and integration tests |
| `runs/` | One folder per run (git-ignored) |
| `.persistence/` | The topic backlog and history between runs (git-ignored) |

## Troubleshooting

| Problem | Fix |
|---|---|
| Step 08 `check` fails on Codex | `codex login` with your ChatGPT account, then rerun the check |
| Step 10 upload works but the PDF link returns 401 | Turn on "Allow delivery of PDF and ZIP files" in Cloudinary Settings → Security |
| Step 10 cannot open the Sheet | Share the spreadsheet with the service account's email as Editor |
| A post was rejected in Step 09 | Read `runs/<run-id>/step-09/summary.md`: it names each problem |
