# Persistent daily selection (experimental)

## The Google Sheet: one Content tab

People and n8n see one tab, **Content** (`content_sheet:` in `config/persistence-rules.yaml`,
`scripts/persistence/content_sheet.py`):

| Topic | News Date | Found On | Post Created On | Updated On | Update Reason | Score | Uploaded | Source | Type | Post Title | Post URL | Post Description | Published Date |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|

- **News Date**: when the news happened. **Found On**: when the skill first found it. **Post Created On**: when
  its post was researched and made (empty until then). **Updated On** / **Update Reason**: the latest change, a
  score going up or down ("Score up 72 → 90: …") or a status change (reserve, waiting, selected, post created,
  post exported, published). Times are local (`publishing-capacity.yaml` timezone). Older tabs are migrated on the
  next sync: columns are inserted, existing cells move with their values.

- One row per verified topic that is available, in reserve, in flight or published. Topics that closed without a
  post (expired, archived, rejected, superseded) are removed unless Uploaded is already Yes.
- Type is the post format (Text, Image, Infographic, Multi-image, PDF carousel, Video, Article link), empty for a
  topic with no post yet. Post URL is the Cloudinary URL(s), one per line.
- Post Description is the full post text of every post: the whole post of a text post, the caption of a post
  with media. There is no separate caption column; a tab that still has the old Post Caption column is migrated
  on the next sync (captions move into Post Description, the column is deleted).
- **Uploaded** and **Published Date** are set by n8n when LinkedIn accepts the post. The skill writes
  Uploaded = "No" when it adds a row and never writes either column again. There is no approval column: Step 09
  is the last check, and every exported post is published.
- A hidden `ID` column (the topic_id) matches rows; do not edit it.

n8n contract: each run publishes the first row from the top where Uploaded is not Yes and Post URL or Post
Description is filled, using Post URL and Post Description, then sets
Uploaded = Yes and Published Date (an ISO timestamp, e.g. `2026-12-02T10:00:03+05:30`). Post cells are filled only
once Step 10 has fully exported the post (never for a partial export).

The sync runs at the start of Step 04 `prepare` (Uploaded must be known before topics are reserved),
after `finalize`/`adopt`, and before and after Step 10 `export`; it can also be run on its own with
`.venv/bin/python scripts/persistence/content_sheet.py sync`. It pulls first: Uploaded = Yes marks the local
queue row published (dated by Published Date) and adds Published History, so the topic
is never selected or exported again. Then it pushes the local backlog to the tab, writing only the skill's columns.

## Local state

The storage contract has five worksheets: Topic Backlog, Publishing Queue, Published History,
Execution Logs, and Rejected and Archived. Their columns and row keys are defined in
`schemas/persistence.schema.json`. Local JSON and Google Sheets providers share this contract. The default provider is
`local` (`.persistence/`, git-ignored, one JSON file per worksheet); `PERSISTENCE_PROVIDER=google_sheets` would put
all five in the spreadsheet instead, which is not the normal setup.
Columns are matched by name: a missing schema column is appended to the right of the existing
header, and columns added by n8n or people are kept and never overwritten. Step 10 (Final Export)
writes the Publishing Queue (see `steps/10-final-export.md` for the column map and the fields n8n owns).
Only a publisher that has confirmed a LinkedIn publication may write Published History.

To configure Sheets, install `requirements.txt`, create a spreadsheet named `LinkedIn Content
Automation`, enable the Sheets API for a Google Cloud project, create a service account, and
share the spreadsheet with its service-account email as an editor. Set
`GOOGLE_SHEETS_SPREADSHEET_ID`, `GOOGLE_APPLICATION_CREDENTIALS` (the local path to its key),
and optionally `GOOGLE_SHEETS_TIMEOUT_SECONDS`. Store the key outside the repository: ignore
patterns cannot protect a credential file with an arbitrary name. These settings are used for the Content tab.
Run `.venv/bin/python scripts/selection/execute_daily.py init` to create the local worksheets and the Content tab
and sync it. If the Content tab cannot be read at `prepare`, the run blocks before reserving topics. This changes the designated spreadsheet, so use a test spreadsheet first.

For local development use `--persistence local --local-dir <directory>` with each command.
Run `init`, then `prepare --run-id <id>`, evaluate every item in
`step-04/eligible_topics.json` against the supplied context, and run
`finalize --run-id <id> --evaluations <file>`. Evaluations use the existing
`selection_evaluations` schema; significant changes to prior scores require `score_change_reason`.
No deterministic script produces editorial scores. The selected output appears only after the
backlog writes succeed. Use a fresh run: this path refuses to overwrite an existing Step 04.
`adopt --run-id <id>` stores a run whose Step 04 ran run-local (`execute_step04.py`), once:
- every ranked, verified topic goes to the Topic Backlog;
- picks that never became a post and reserves are kept as `available` or `reserve`;
- rejections are archived and copied to Rejected and Archived;
- the run's Execution Logs row is filled, and Step 10's export columns are kept.

Topics already further along (queued, published) are left unchanged. A marker, `step-04/data/sheets_adoption.json`, prevents a second adoption.
`sync --run-id <id>` can resume an interrupted staged write after checking
history and unrelated rows; reconcile any uncertain write or stale lock before retrying.

The scheduler must serialize the *whole* run for each creator. A local lock and version checks
are not distributed transactions; queue publishers must also coordinate externally. Do not
blindly retry an uncertain LinkedIn publication. Evidence references point to a run ID and
relative path under the configured evidence root; a multi-machine deployment must provide a
durable shared copy of those files. Sheet rows do not contain complete source evidence.

Freshness uses `research-sources.yaml`; rediscovery does not reset the original event date.
Stored topics that require reverification are held from selection. Active topics transition
through available/reserve, selected, generating, generated, awaiting approval, scheduled,
publishing and published; expired, rejected, archived and superseded topics are retained.
Generation and queue reconciliation need actual evidence before a reservation is released.

Limits: Step 02 does not consult the backlog before discovery, and Step 03 only reuses eligible cached articles
after explicit editorial decisions. Steps 05-10 generate and export posts. Scheduling and publishing belong to n8n.
The local simulation uses fixtures and does not establish real publication or a live Google Sheets connection.

## History and performance (Steps 04-07)

`scripts/persistence/content_history.py` gives Steps 05, 06 and 07 what was actually exported (title, format,
opening line, status) and published, for variety in topics, hooks, captions and formats. If n8n adds the optional
columns `Impressions`, `Reactions`, `Comments` and `Reposts` to the right of `ID` in the Content tab, the sync copies
those real numbers into Published History (`content_sheet.metrics_columns`). `history.performance` compares formats
and categories only once a group has `performance.min_posts_per_group` (5) measured posts. Nothing is estimated, a
single post never sets a trend, and performance only breaks ties between options of equal quality.

For a read-only comparison after Step 02, run
`.venv/bin/python scripts/persistence/research_context.py --run-id <id>` with the same provider
options. It reports candidate matches and the stored evidence references without suppressing
articles or asserting that old evidence still applies. Claude must inspect dates and changed
claims when planning Step 03. See Step 03 for the explicit evidence-reuse decision format.

## Scheduler and publisher interfaces

An external scheduler should start one content-intelligence run per creator at the configured
local research time, with a distributed or scheduler-level overlap guard. Load the queue and
history before making reservations; discover and verify new sources, prepare the combined pool,
obtain Claude's evaluations, and finalize. Later steps can consume the reserved topics; they are
not implemented here. A run prepares `days_per_run` publishing days of posts (3 by default, one post a day), minus the posts
already waiting to be published, and never more than the configured maximum per run. Each selected topic must stay
fresh until the day it is expected to go out. Publishing times are chosen by n8n, never by the skill.

n8n publishes from the Content tab: rows with Uploaded not Yes and a filled Post URL or Post
Description. It sets Uploaded = Yes and Published Date only after LinkedIn confirms the post. The skill never records a post as
published on its own. Post cells stay empty until Step 10 has fully exported the post, so a partial export cannot be
published. The n8n workflow is kept in `n8n/linkedin-publisher.workflow.json`; the skill itself never publishes.
