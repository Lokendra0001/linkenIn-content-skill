# LinkedIn Content Automation

A Claude Code skill that finds today's relevant tech news, checks it, picks the best stories, writes the posts,
makes the media (infographics, PDF carousels, motion-design videos) and quality-checks everything. Finished posts
land in a Google Sheet. A separate **n8n** workflow then publishes one post a day to LinkedIn.

The skill never posts to LinkedIn itself and never picks a publishing time.

---

## How it works

```mermaid
flowchart LR
    A[You run the skill<br/>every 3 days] --> B[01-04<br/>Find, verify and<br/>select news]
    B --> C[05-07<br/>Plan, choose format,<br/>write]
    C --> D[08<br/>Make media]
    D --> E[09<br/>Quality check]
    E --> F[10<br/>Upload media +<br/>write Google Sheet]
    F --> G[n8n, every day 08:00 IST<br/>publishes the next post<br/>and marks it Uploaded]
```

Each run makes **3 new posts**, which n8n then publishes one a day.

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

One row per story. The skill fills it; n8n only writes **Uploaded** and **Published Date**.

| Column | Meaning |
|---|---|
| Topic, News Date, Source, Score | The story, when it happened, where it came from, how strong it is |
| Found On / Post Created On / Updated On | When the skill found it, made the post, and last changed the row |
| Update Reason | Why the row changed (e.g. "Score up 72 → 90: …", "Post exported") |
| Type, Post Title, Post URL, Post Description | The format, the media link(s) and the full post text |
| Uploaded, Published Date | Set by n8n when it publishes |

Rows are coloured automatically: **light green** = published, **light yellow** = post ready and waiting, white = no
post yet. Published rows stay on top; waiting rows are sorted by score.

---

## Prerequisites

| What | Needed for | How to get it | Check |
|---|---|---|---|
| **Claude Code** | Everything: Claude does the research, writing and review | <https://claude.com/claude-code> | — |
| **Python 3.12+** | All scripts | <https://python.org> | `python3 --version` |
| **Node.js 18+** (with `npx`) | Image plugin and video rendering | <https://nodejs.org> | `node --version` |
| **ffmpeg** (with `ffprobe`) | Video, music bed, previews, checks | `brew install ffmpeg` | `ffmpeg -version` |
| **Codex CLI**, signed in with a ChatGPT account | Image generation (uses your ChatGPT plan, no API key) | `npm install -g @openai/codex`, then `codex login` | Step 08 `check` |
| **codex-imagegen** Claude Code plugin | Image generation | In Claude Code: `/plugin marketplace add <marketplace URL from config/asset-generation.yaml>`, then `/plugin install codex-imagegen@codex-imagegen` | Step 08 `check` |
| **HyperFrames** (CLI and skills) | Motion-design video | The CLI runs through `npx` automatically (version pinned in `config/asset-generation.yaml`). Install the HyperFrames skills into `~/.claude/skills/` (they include the sound-effect library) | Step 08 `check` |
| **Cloudinary** account (free plan) | Hosting the approved media for n8n | <https://cloudinary.com>. In Settings → Security, turn on **"Allow delivery of PDF and ZIP files"** (needed for PDF carousels) | Step 10 `check` |
| **Google Sheet + service account** | The Content tab that n8n reads | Create a Google Cloud service account, download its JSON key into `secrets/`, share the spreadsheet with the service account's email (Editor) | Step 10 `check` |
| **n8n** with a LinkedIn OAuth2 credential | Publishing (outside this skill) | Import `n8n/linkedin-publisher.workflow.json`, attach the Google and LinkedIn credentials, publish it | Run it once by hand |
| **Kokoro voice** (open source, local) | Video voiceover | Installed by `setup.py install` (needs Python 3.10–3.13) | `setup.py check` |
| *Optional:* `GITHUB_TOKEN` | Higher GitHub rate limits in research | A GitHub personal access token | — |

Everything is free: no paid APIs are used, and the skill never falls back to a paid service.

### Setup

**The easy way: let Claude install it.** Open Claude Code anywhere and paste:

> Install this skill: `<GitHub URL of this repository>`

Claude follows the *First-time setup* section of `SKILL.md`: it clones the skill into `~/.claude/skills/`, runs
`python3 scripts/setup.py install` (Python packages, Node and ffmpeg via Homebrew, Codex CLI, the codex-imagegen
plugin, HyperFrames skills, Kokoro voice), opens the ChatGPT sign-in page for Codex, asks about you for the creator
profile, and checks everything. You only do two things yourself:

1. **Sign in** to ChatGPT in the browser window that `codex login` opens.
2. **Type your credentials** in a Terminal window (they never go into the chat):

   ```bash
   cd ~/.claude/skills/linkedin-content-automation
   python3 scripts/setup.py env
   ```

   It asks for each key below with hidden input, copies your Google service-account JSON into `secrets/`, and saves
   `.env` readable only by you. (An `export KEY=value` would vanish when the terminal closes and could end up in your
   shell history, so the skill uses `.env` instead.)

Then start a new Claude Code session and type `/linkedin-content-automation`.

**By hand:**

```bash
python3 scripts/setup.py install   # everything that can be installed automatically (safe to rerun)
codex login                        # ChatGPT sign-in for images
python3 scripts/setup.py env       # credentials, hidden input
python3 scripts/setup.py check     # every prerequisite with its fix
```

The credentials `env` asks for:

| Key | Value |
|---|---|
| `GOOGLE_SHEETS_SPREADSHEET_ID` | The ID from the spreadsheet URL |
| `GOOGLE_APPLICATION_CREDENTIALS` | Path to the service-account JSON key (copied to `secrets/service-account.json`) |
| `PERSISTENCE_PROVIDER` | Keep the default |
| `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, `CLOUDINARY_API_SECRET`, `CLOUDINARY_FOLDER` | From the Cloudinary dashboard |
| `GITHUB_TOKEN` | Optional |

Describe yourself in `config/creator-profile.yaml` and `config/content-preferences.yaml` (Claude asks and fills them
in during setup) and put your own footer artwork in `assets/branding/footer/`.

`python3 scripts/setup.py check` prints ✓ or ✗ for every prerequisite, each ✗ with its fix (`--offline` skips the
Cloudinary and Google Sheets connection test). `.env`, `secrets/`, `runs/`, `.persistence/` and the virtualenvs are
git-ignored; credentials are never printed in logs, reports or the Sheet.

---

## Running the skill

### Option A: let Claude do it (recommended)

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

### Option B: run the steps yourself

The scripts do the mechanical work; the steps marked *Claude* need a JSON file of decisions that you (or Claude)
write, following the step's file in `steps/`. Use the same run ID throughout (Step 02 prints it).

```bash
P=.venv/bin/python

# 01–02  open the run, research
$P scripts/research/execute_step02.py context --new-run                      # prints the run ID
$P scripts/research/execute_step02.py collect --run-id <id> --plan plan.json  # Claude: plan.json
$P scripts/research/execute_step02.py review  --run-id <id> --relevance review.json

# 03  verify
$P scripts/verification/execute_step03.py prepare  --run-id <id>
$P scripts/verification/execute_step03.py collect  --run-id <id> --plan verify-plan.json
$P scripts/verification/execute_step03.py finalize --run-id <id> --decisions verify.json

# 04  select (persistent backlog)
$P scripts/selection/execute_daily.py prepare  --run-id <id>
$P scripts/selection/execute_daily.py finalize --run-id <id> --evaluations evaluations.json

# 05–07  strategy, format, writing
$P scripts/generation/strategy/execute_step05.py prepare  --run-id <id>
$P scripts/generation/strategy/execute_step05.py finalize --run-id <id> --decisions strategy.json
$P scripts/generation/format/execute_step06.py   prepare  --run-id <id>
$P scripts/generation/format/execute_step06.py   finalize --run-id <id> --decisions formats.json
$P scripts/generation/writing/execute_step07.py  prepare  --run-id <id>
$P scripts/generation/writing/execute_step07.py  finalize --run-id <id> --drafts drafts.json

# 08  media
$P scripts/generation/assets/execute_step08.py check
$P scripts/generation/assets/execute_step08.py prepare  --run-id <id>
$P scripts/generation/assets/execute_step08.py produce  --run-id <id> --plan media-plan.json
$P scripts/generation/assets/execute_step08.py generate --run-id <id>
$P scripts/generation/assets/execute_step08.py select   --run-id <id> --scores scores.json   # infographics

# 09  quality assurance
$P scripts/validation/execute_step09.py prepare --run-id <id>
$P scripts/validation/execute_step09.py review  --run-id <id> --review review.json

# 10  export
$P scripts/export/execute_step10.py check
$P scripts/export/execute_step10.py export --run-id <id>
```

Every command can be rerun safely: finished work is reused, and `--rerun` replaces a step's earlier output (the old
one is archived, never overwritten). Only Option A is practical day to day; Option B is for debugging one step.

### After the run

- Look at `runs/<run-id>/step-10/summary.md` and the Google Sheet: the 3 new posts are yellow.
- n8n publishes the next waiting row every day at 08:00 IST and turns it green.
- Run the skill again after 3 days. To refresh the Sheet by hand: `.venv/bin/python scripts/persistence/content_sheet.py sync`.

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
| `n8n/` | The publishing workflow to import into n8n |
| `tests/` | Unit and integration tests |
| `runs/` | One folder per run (git-ignored) |
| `.persistence/` | The topic backlog and history between runs (git-ignored) |

## Troubleshooting

| Problem | Fix |
|---|---|
| Step 08 `check` fails on Codex | `codex login` with your ChatGPT account, then rerun the check |
| Step 10 upload works but the PDF link returns 401 | Turn on "Allow delivery of PDF and ZIP files" in Cloudinary Settings → Security |
| Step 10 cannot open the Sheet | Share the spreadsheet with the service account's email as Editor |
| n8n stops with "Type not supported yet" | The row's Type has no publishing path in n8n; check the Type cell |
| A post was rejected in Step 09 | Read `runs/<run-id>/step-09/summary.md`: it names each problem |
