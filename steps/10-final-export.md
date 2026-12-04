# Step 10 — Final Export

Upload the media Step 09 approved to Cloudinary, write the complete post to the local publishing queue (`.persistence/`) and fill its row in the Google Sheets **Content** tab. The run ends here: n8n publishes each exported row and sets Uploaded = Yes and Published Date. There is no approval column, so Step 09 is the last check before a post goes out. This step never schedules or publishes.

**Content tab** (see `references/persistent-storage.md`): the export fills Type, Post Title, Post URL (Cloudinary, one per line), and Post Description (the full post text: the whole text post, or the caption of a post with media). The tab is synced before the export, so a row n8n already marked Uploaded = Yes is never exported again, and after it. Uploaded and Published Date are never written by this step (beyond Uploaded = No on a new row). Post cells appear only once the post is fully exported (queue row past `draft`), so a partial export can never be published. Below, "Publishing Queue", "Topic Backlog" and "Execution Logs" are the local worksheets.

**Execution scope:** run level; each approved post is exported independently. **Dependencies:** Step 09, using only posts whose `final_qa_decision.json` status is `approved` or `approved_with_warnings` and the exact revisions in `approved_artifact_manifest.json`. Steps 03, 04 and 07 supply the topic, score, expiry and caption metadata.
**Script:** `scripts/export/execute_step10.py`. **Integrations:** `scripts/integrations/cloudinary_storage.py` (official Cloudinary SDK) and `scripts/integrations/google_sheets.py`. **Schemas:** `schemas/export.schema.json` and `schemas/persistence.schema.json` (sheet columns).

## 1. Prerequisites

Run `check`. It tests the real services and reports only the names of missing settings, never their values:

| Setting (`.env`) | Where to get it |
|---|---|
| `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, `CLOUDINARY_API_SECRET` | Cloudinary Console, Dashboard, Product Environment Credentials |
| `CLOUDINARY_FOLDER` | Optional; defaults to `linkedin-content-automation` |
| `GOOGLE_SHEETS_SPREADSHEET_ID` (or `GOOGLE_SPREADSHEET_ID`) | The spreadsheet URL, between `/d/` and `/edit` |
| `GOOGLE_APPLICATION_CREDENTIALS` | A service-account JSON key, for example `secrets/service-account.json` (git-ignored; a relative path is read from the skill folder). Share the spreadsheet with the key's `client_email` as Editor. |

The spreadsheet must be titled `LinkedIn Content Automation` (`config/persistence-rules.yaml`). This guards against writing to the wrong file. The Content tab is created on the first sync if it is missing.

Ask the user only for what `check` reports missing. Never ask again for a setting that works.

## 2. Running it

`export --run-id <id>`. For every approved post:

1. **Verify.**
   - The IDs (run, post, topic, content) agree across Step 07, the Step 09 decision and its manifest.
   - The caption and every approved media file match the approved SHA-256.
   - The topic has not expired. `expires_at` is the Step 04 `use_by`.

   Unapproved, incomplete or changed content is not exported.
2. **Duplicates.**
   - A row n8n has already moved past `ready_to_publish` (scheduled, publishing, published, failed, cancelled or uncertain) is left alone (`handed_to_n8n`).
   - A topic already in Published History, or queued under another post, is not exported again.
   - An identical earlier export returns the existing record (`already_exported`).
3. **Upload** (`<CLOUDINARY_FOLDER>/<run_id>_<post-id>/`):

   | Format | Files | Resource type |
   |---|---|---|
   | Text-only | none, empty manifest | n/a |
   | Infographic (image) | `image.png` or `infographic.png` | image |
   | Animated GIF | `image.gif` | image |
   | Multiple images | `image-01.png`, `image-02.png`, … in order | image |
   | PDF carousel | `carousel.pdf` | raw (delivered byte for byte) |
   | Video | `video.mp4` (chunked upload above 20 MB) | video |
   | External link | the verified URL in `external_link`, plus any approved media | — |

   - **No overwrite:**
     - An existing public ID with the same bytes is reused. Cloudinary's etag is the MD5; when the API omits it, as for raw PDFs, the delivered SHA-256 decides.
     - One with different bytes is kept as it is. This happens when Step 08 or 09 changed the approved file after an earlier export. The approved file then goes to the next versioned name (`image-v2.png`, `carousel-v2.pdf`, …), and the queue row, still Step 10's (not handed to n8n), is updated to it.
   - **No transformation:** files are uploaded exactly as approved.
   - **Delivery check:** every secure URL is downloaded anonymously, as n8n would, and its SHA-256 must equal the approved file's. On the Free plan, PDF delivery can need Settings → Security → "Allow delivery of PDF and ZIP files".
   - **Not uploaded:** approved alternatives (`variant_of`), drafts and older revisions.
4. **Store**: the operational tables below live in the local store (`.persistence/`, one JSON file per table;
   `PERSISTENCE_PROVIDER=google_sheets` would keep them as worksheets instead). People and n8n only see the
   Google Sheets **Content** tab, which is synced from them before and after the export:
   - **Publishing Queue:**
     - The row is written as `draft` and read back.
     - The Topic Backlog is updated and read back.
     - Only then is the row set to its final status and read back again.

     The final status is `awaiting_approval`, with `approval_status` `pending`, when `content-preferences.yaml` `quality_gates.require_human_approval_before_publishing` is true. Otherwise it is `ready_to_publish`, with `approval_status` `approved`.
   - **Topic Backlog:**
     - The status moves to `awaiting_approval` (never `published`), with `export_status: queued`, `qa_status`, `qa_score`, `generation_status`, `exported_at` and `queue_reference`.
     - The post itself is copied in too: `post_title`, `post_format`, `post_content` (the caption), `media_urls` (Cloudinary) and `publishing_status`. An `already_exported` rerun fills these fields if an earlier export left them empty.
     - If the topic has no row (Step 04 ran without Sheets), one is created from Steps 03 and 04.
   - **Execution Logs:** the run's row gets `export_status`, `exported_posts`, `uploaded_media_count`, `export_completed_at` and `export_errors`.

### Publishing Queue columns (local store)

Existing columns are reused, and missing ones are appended to the right of the existing header. Columns are matched by name, so columns added by n8n or people are kept.

| Spec field | Column |
|---|---|
| post_id | `post_id` (`<run_id>/<post-id>`, the key) |
| topic_id, run_id | `topic_id`, `run_id` (plus `content_id`) |
| topic_title, topic_category | `topic_title`, `topic_category` (`post_title` holds the post's own title) |
| caption, hashtags | `post_content` (literal text, written RAW so it is never a formula), `hashtags` (JSON) |
| post_format | `post_format` (selected format), `media_type` (LinkedIn format), `format_subtype` |
| media_count, media_urls, media_manifest | `media_count`, `media_urls`, `media_public_ids`, `media_manifest` (JSON) |
| source_urls, external_link, alt_text | `source_urls`, `external_link`, `alt_text` |
| topic_score, qa_score, qa_status | `topic_score`, `qa_score`, `quality_status` |
| expires_at | `content_expires_at` |
| created_at, exported_at | `created_at`, `exported_at` (`updated_at` too) |
| publishing_status, approval_status | `publishing_status`, `approval_status` |
| scheduled_at, published_at, linkedin_post_id, linkedin_post_url, retry_count, error_message | n8n-owned: `scheduled_at`, `timezone`, `published_at`, `linkedin_post_id`, `linkedin_post_url`, `publishing_attempts`, `last_attempt_at`, `error_message`. Left empty on insert and never replaced once set. A human's `approval_status` is kept too. |

### Media manifest

This is the JSON array in `media_manifest.json` and in the `media_manifest` column, in publishing order. Each entry has `order`, `media_type`, `resource_type`, `filename`, `public_id`, `secure_url`, `format`, `alt_text`, `bytes`, `width`, `height`, `pages`, `duration_seconds` and `sha256`. A text-only post has `[]`. n8n needs only these URLs, not this machine.

## 3. Failure handling and reruns

- Cloudinary and Google requests use bounded retries for rate limits, server errors and timeouts.
- Missing credentials, rejected credentials, missing permissions, refused uploads, size limits, inaccessible URLs and failed writes stop that post with a clear error. Its row is never marked ready.
- `posts/<post>/execution_state.json` records every verified upload and the sheet progress. Rerunning `export` resumes from the failed operation: verified uploads are not repeated, and rows are upserted by key.
- No paid service or plan upgrade is ever used or requested.

## 4. Outputs

Per post, in `step-10/data/posts/<post-id>/`:
- `final_post.json`: everything exported, plus the queue key and readiness.
- `caption.md`: the approved caption.
- `media_manifest.json`.
- `cloudinary_upload_report.json`: per file, the asset ID, public ID, secure URL, resource and delivery type, format, bytes, dimensions, pages, duration, order, original SHA-256, alt text, upload status and delivery check.
- `sheets_export_report.json`: the queue row as read back, and the backlog action.
- `validation_report.json`.
- `execution_state.json`.

Earlier copies move to `history/`.

At run level: `export_report.json`, `validation_report.json`, `execution_state.json` and `step-10/summary.md`.

| Post status | Meaning |
|---|---|
| `awaiting_approval` / `ready_to_publish` | Exported and verified, waiting for n8n |
| `already_exported` | An identical earlier export exists; it is returned unchanged |
| `handed_to_n8n` | n8n has taken the row over; nothing was changed |
| `not_eligible` | Step 09 did not approve the post |
| `failed` | See `error`; rerun `export` after fixing it |

Run outcome: `success`, `partial_failure`, `failed`, `no_work`, `blocked` (Step 09 output missing) or `needs_configuration`.

## Next Step

None. The run ends here. Scheduling and publishing to LinkedIn are handled by n8n from the Content tab; there is no approval step after export.
