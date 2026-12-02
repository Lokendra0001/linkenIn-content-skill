# LinkedIn Content Skill

A Claude Code skill that finds today's relevant news in your field, verifies it claim by claim, picks the best
stories and writes the LinkedIn posts. It makes the media too (infographics, PDF carousels, motion-design videos),
quality-checks every post and saves the finished posts in a Google Sheet.

That is where the skill ends: it never posts to LinkedIn and never picks a publishing time. Publishing is a separate,
optional flow (see [Publishing](#publishing-separate-and-optional)).

## Examples

Infographics and videos made by the skill. Every infographic gets its own layout, typography and palette.

| | | |
|---|---|---|
| ![n8n self-healing workflows](docs/examples/infographic-n8n-self-healing.jpg) | ![React2Keys security report](docs/examples/infographic-react2keys.jpg) | ![Editorial style](docs/examples/infographic-editorial.jpg) |
| ![Neubrutalist style](docs/examples/infographic-neubrutal.jpg) | ![Soft 3D style](docs/examples/infographic-soft-3d.jpg) | |

Motion-design videos (click a preview for the full video with sound):

| | |
|---|---|
| [![Search Console video preview](docs/examples/video-search-console.gif)](docs/examples/video-search-console.mp4) | [![AWS Ergo video preview](docs/examples/video-aws-ergo.gif)](docs/examples/video-aws-ergo.mp4) |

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
`.env` (git-ignored) and are never printed in logs, reports or the Sheet. Put your own footer artwork in
`assets/branding/footer/`.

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
| 08 Asset generation | Infographics through Codex ImageGen (3 candidates, the best is kept); PDF carousels; videos as HyperFrames motion design; authentic brand logos; your creator footer. | Claude designs; tools render |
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
- **Infographics:** designer-made vector information design with light depth and real detail (no painted AI look, no text slides); information and visuals in balance; the reader understands the story from the image alone;
  scored on the real image (85/100 minimum, hard rejection for wrong facts, clipped text, fake logos and so on).
- **Logos:** the brand's real logo from a free source, never drawn by a model.
- **Video:** professional motion design, not a slideshow.
- **Duplicates:** a story already published or already in the queue is skipped.

Details are in `SKILL.md`, the `steps/` files and `references/`.

---

## Folder layout

| Path | Contents |
|---|---|
| `SKILL.md` | The skill's entry point: workflow and rules Claude follows |
| `steps/` | Instructions per step (01–10) |
| `references/` | Writing, design, verification and storage guidelines |
| `config/` | Your profile, preferences, scoring, formats, QA thresholds, publishing window |
| `scripts/` | The deterministic code for each step |
| `schemas/` | The contract every step output is validated against |
| `assets/` | Branding (footer), fonts, icons, logos |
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
